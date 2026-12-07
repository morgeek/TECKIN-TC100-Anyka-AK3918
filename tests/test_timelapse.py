"""[timelapse-3.5] Timelapse (roadmap 3.5.0 R3): scripts/timelapse.sh (window, card, free space, copy, cleanup),
www/cgi-bin/timelapse.cgi (listing, path checks), scripts/action.d/timelapse.sh and the config validation, run in
busybox ash when installed (the camera's shell). Run: python3 -m unittest tests/test_timelapse.py
"""
import json
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SH = ['busybox', 'ash'] if shutil.which('busybox') else ['/bin/sh']
EPOCH = 1796000000


def run(args, env=None, timeout=30, **kw):
    e = dict(os.environ)
    e.update(env or {})
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout, env=e, **kw)


class Capture(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.d = Path(self.t.name)
        self.mnt = self.d / 'sd'
        self.mnt.mkdir()
        self.src = self.d / 'stream.jpg'
        self.src.write_bytes(b'\xff\xd8jpeg\xff\xd9')
        os.utime(self.src, (EPOCH - 5, EPOCH - 5))
        self.conf = self.d / 'timelapse.conf'
        self.conf.write_text('')
        self.mounts = self.d / 'mounts'
        self.set_mounts('rw')
        self.date(14, 1)

    def tearDown(self):
        self.t.cleanup()

    def set_mounts(self, opt):
        self.mounts.write_text('/dev/mmcblk0p1 %s vfat %s,relatime 0 0\n' % (self.mnt, opt) if opt else '')

    def date(self, hour, dow, day='2026-12-07', epoch=EPOCH, hms=None):
        """the clock of scripts/timelapse.sh (TL_NOW: busybox ash runs its own date applet, a PATH shim is not used)"""
        self.now = '%s %02d %d %d %s' % (day, hour, dow, epoch, hms or '%02d0000' % hour)

    def tl(self, cmd='once', **env):
        e = dict(TL_CONF=str(self.conf), TL_SRC=str(self.src), TL_MNT=str(self.mnt), TL_MOUNTS=str(self.mounts),
                 TL_STATUS=str(self.d / 'status'), TL_MINFREE_KB='0', TL_NOW=self.now)
        e.update(env)
        return run(SH + [str(ROOT / 'scripts/timelapse.sh'), cmd], e)

    def state(self):
        return (self.d / 'status').read_text().split()

    def pics(self, day='2026-12-07'):
        p = self.mnt / 'timelapse' / day
        return sorted(x.name for x in p.glob('*.jpg')) if p.exists() else []

    def test_copy_into_a_dated_folder_on_the_card(self):
        self.assertEqual(self.tl().returncode, 0)
        self.assertEqual(self.pics(), ['140000.jpg'])
        self.assertEqual((self.mnt / 'timelapse/2026-12-07/140000.jpg').read_bytes(), self.src.read_bytes())
        self.assertEqual(self.state(), ['ok', '2026-12-07', '1', '140000'])
        self.date(14, 1, hms='140010')
        self.tl()
        self.assertEqual(self.state()[2], '2')
        self.assertEqual(len(self.pics()), 2)

    def test_refuses_without_a_card_and_writes_nothing(self):
        for opt in (None, 'ro'):
            self.set_mounts(opt)
            self.assertNotEqual(self.tl().returncode, 0)
            self.assertEqual(self.state()[0], 'no_card')
            self.assertFalse((self.mnt / 'timelapse').exists())
            self.assertFalse((self.d / 'timelapse').exists())

    def test_window_and_days(self):
        self.conf.write_text('TIMELAPSE_START_HOUR=8\nTIMELAPSE_END_HOUR=18\nTIMELAPSE_DAYS=12345\n')
        cases = [(7, 1, False), (8, 1, True), (17, 1, True), (18, 1, False), (12, 6, False), (12, 7, False)]
        for hour, dow, due in cases:
            self.date(hour, dow, hms='%02d1500' % hour)
            self.tl()
            self.assertEqual(self.state()[0], 'ok' if due else 'idle', (hour, dow))
        self.assertEqual(self.pics(), ['081500.jpg', '171500.jpg'])

    def test_window_over_midnight_and_whole_day(self):
        self.conf.write_text('TIMELAPSE_START_HOUR=22\nTIMELAPSE_END_HOUR=6\n')
        for hour, due in [(21, False), (22, True), (23, True), (0, True), (5, True), (6, False), (12, False)]:
            self.date(hour, 3)
            self.tl()
            self.assertEqual(self.state()[0], 'ok' if due else 'idle', hour)
        for conf in ('TIMELAPSE_START_HOUR=0\nTIMELAPSE_END_HOUR=24\n', 'TIMELAPSE_START_HOUR=5\nTIMELAPSE_END_HOUR=5\n'):
            self.conf.write_text(conf)
            self.date(3, 3)
            self.tl()
            self.assertEqual(self.state()[0], 'ok', conf)

    def test_bad_settings_fall_back_to_the_defaults(self):
        self.conf.write_text('TIMELAPSE_START_HOUR=abc\nTIMELAPSE_END_HOUR=99\nTIMELAPSE_DAYS=8x\nTIMELAPSE_KEEP_DAYS=0\n')
        self.date(3, 7)
        self.tl()
        self.assertEqual(self.state()[0], 'ok')

    def test_no_picture_when_the_live_file_is_missing_or_stale(self):
        os.utime(self.src, (EPOCH - 120, EPOCH - 120))
        self.tl()
        self.assertEqual(self.state()[0], 'no_picture')
        self.src.unlink()
        self.tl()
        self.assertEqual(self.state()[0], 'no_picture')
        self.assertEqual(self.pics(), [])

    def test_no_capture_before_the_clock_is_set(self):
        self.date(14, 4, day='1970-01-01', epoch=40000)
        self.assertNotEqual(self.tl().returncode, 0)
        self.assertEqual(self.state()[0], 'no_time')
        self.assertFalse((self.mnt / 'timelapse').exists())

    def test_prune_keeps_today_and_ignores_future_folders(self):
        self.conf.write_text('TIMELAPSE_KEEP_DAYS=1\n')
        self.make_days(['2026-12-05', '2026-12-06', '2026-12-07', '2027-03-01'])
        self.tl('prune')
        self.assertEqual(self.days(), ['2026-12-07', '2027-03-01'])
        # the day being written is never deleted, even when it sorts first among many
        self.make_days(['2026-12-20'])
        self.tl('prune')
        self.assertIn('2026-12-07', self.days())
        self.assertIn('2027-03-01', self.days())

    def test_prune_ignores_the_free_space(self):
        self.conf.write_text('TIMELAPSE_KEEP_DAYS=30\n')
        self.make_days(['2026-12-04', '2026-12-05', '2026-12-06'])
        r = self.tl('prune', TL_MINFREE_KB='999999999999')
        self.assertEqual(r.returncode, 0)
        self.assertEqual(len(self.days()), 3)
        self.tl(TL_MINFREE_KB='999999999999')           # a capture below the floor deletes nothing either
        self.assertEqual(self.state()[0], 'disk_full')
        self.assertEqual(len(self.days()), 3)

    def test_disk_full_stops_the_capture(self):
        r = self.tl(TL_MINFREE_KB='999999999999')
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(self.state()[0], 'disk_full')
        self.assertEqual(self.pics(), [])

    def make_days(self, names, size=0):
        for n in names:
            p = self.mnt / 'timelapse' / n
            p.mkdir(parents=True)
            for i in range(3):
                (p / ('10%02d00.jpg' % i)).write_bytes(b'x' * size)

    def days(self):
        return sorted(p.name for p in (self.mnt / 'timelapse').iterdir())

    def test_prune_keeps_the_newest_days(self):
        self.conf.write_text('TIMELAPSE_KEEP_DAYS=3\n')
        self.make_days(['2026-12-01', '2026-12-02', '2026-12-03', '2026-12-04', '2026-12-05'])
        (self.mnt / 'timelapse' / 'notes').mkdir()      # not a day folder: left alone
        self.assertEqual(self.tl('prune').returncode, 0)
        self.assertEqual(self.days(), ['2026-12-03', '2026-12-04', '2026-12-05', 'notes'])

    def test_prune_size_cap_never_removes_the_last_day(self):
        self.conf.write_text('TIMELAPSE_KEEP_DAYS=30\nTIMELAPSE_MAX_MB=16\n')
        self.make_days(['2026-12-01', '2026-12-02', '2026-12-03'], size=2 * 1024 * 1024)   # 6 MB a day
        self.tl('prune')
        self.assertEqual(self.days(), ['2026-12-02', '2026-12-03'])
        self.conf.write_text('TIMELAPSE_KEEP_DAYS=30\nTIMELAPSE_MAX_MB=16\n')
        self.make_days(['2026-12-04'], size=20 * 1024 * 1024)
        self.tl('prune')
        self.assertEqual(self.days(), ['2026-12-04'])

    def test_a_new_day_prunes(self):
        self.conf.write_text('TIMELAPSE_KEEP_DAYS=2\n')
        self.make_days(['2026-12-04', '2026-12-05', '2026-12-06'])
        self.tl()
        self.assertEqual(self.days(), ['2026-12-06', '2026-12-07'])

    def test_usage_and_status(self):
        self.assertNotEqual(self.tl('bogus').returncode, 0)
        self.tl()
        self.assertTrue(self.tl('status').stdout.startswith('ok 2026-12-07 1'))

    def test_the_script_writes_only_to_the_card_and_ram(self):
        s = (ROOT / 'scripts/timelapse.sh').read_text(encoding='utf-8')
        self.assertNotIn('/mnt/config', s.replace('TL_CONF=${TL_CONF:-/mnt/config/timelapse.conf}', ''))
        self.assertIn('TL_ROOT=${TL_ROOT:-$TL_MNT/timelapse}', s)
        self.assertIn('TL_STATUS=${TL_STATUS:-/tmp/timelapse.status}', s)


class Cgi(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.d = Path(self.t.name)
        self.root = self.d / 'timelapse'
        for day, names in (('2026-12-06', ['090000', '090010']), ('2026-12-07', ['100000', '100010', '100020'])):
            (self.root / day).mkdir(parents=True)
            for n in names:
                (self.root / day / (n + '.jpg')).write_bytes(b'JPEG' + n.encode())
        (self.root / 'secret.txt').write_text('no')
        (self.d / 'outside.jpg').write_bytes(b'out')
        code = (ROOT / 'www/cgi-bin/timelapse.cgi').read_text(encoding='utf-8')
        code = code.replace('. /mnt/www/cgi-bin/func.cgi', '. ' + shlex.quote((ROOT / 'www/cgi-bin/func.cgi').as_posix()))
        (self.d / 't.cgi').write_text(code)

    def tearDown(self):
        self.t.cleanup()

    def get(self, query, method='GET'):
        r = run(SH + [str(self.d / 't.cgi')], dict(QUERY_STRING=query, REQUEST_METHOD=method, TL_ROOT=str(self.root),
                                                  HOME=str(self.d)))
        head, _, body = r.stdout.replace('\r\n', '\n').partition('\n\n')
        return head, body

    def test_list_days(self):
        _, body = self.get('cmd=list_days')
        d = json.loads(body)
        self.assertEqual(d['days'], [{'date': '2026-12-07', 'n': 3}, {'date': '2026-12-06', 'n': 2}])

    def test_list_day(self):
        _, body = self.get('cmd=list&date=2026-12-07')
        self.assertEqual(json.loads(body), {'date': '2026-12-07', 'files': ['100000', '100010', '100020']})
        _, body = self.get('cmd=list&date=2026-12-01')
        self.assertEqual(json.loads(body), {'date': '', 'files': []})

    def test_image(self):
        head, body = self.get('cmd=img&date=2026-12-07&t=100010')
        self.assertIn('image/jpeg', head)
        self.assertEqual(body.strip(), 'JPEG100010')

    def test_traversal_and_odd_names_are_refused(self):
        for q in ('cmd=img&date=../timelapse&t=100010', 'cmd=img&date=2026-12-07&t=../../outside',
                  'cmd=img&date=2026-12-07&t=100010.jpg',
                  'cmd=img&date=%2e%2e%2f&t=100010', 'cmd=img&date=2026-12-07&t=1000100', 'cmd=img&date=2026-12-07',
                  'cmd=img&date=2026-12-0%3b&t=100010', 'cmd=img&date=..&t=secret'):
            head, body = self.get(q)
            self.assertIn('404', head, q)
            self.assertNotIn('out', body, q)
        _, body = self.get('cmd=list&date=..')
        self.assertEqual(json.loads(body)['files'], [])
        _, body = self.get('cmd=list&date=../../etc')
        self.assertEqual(json.loads(body)['files'], [])

    def test_delete_needs_post_and_a_token(self):
        head, _ = self.get('cmd=delete_day&date=2026-12-06', 'GET')
        self.assertIn('405', head)
        head, body = self.get('cmd=delete_day&date=2026-12-06', 'POST')
        self.assertTrue((self.root / '2026-12-06').exists())
        self.assertFalse('"ok":true' in body)

    def test_unknown_command(self):
        _, body = self.get('cmd=rm')
        self.assertFalse(json.loads(body)['ok'])


def function(path, name):
    m = re.search(r'^' + re.escape(name) + r'\(\)\s*\{.*?^}', (ROOT / path).read_text(encoding='utf-8'), re.M | re.S)
    assert m, (path, name)
    return m.group(0)


class Config(unittest.TestCase):
    def validate(self, text):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t, 'timelapse.conf')
            p.write_text(text)
            code = '. %s; tc_validate_candidate timelapse.conf %s' % (
                shlex.quote((ROOT / 'scripts/config-transaction.sh').as_posix()), shlex.quote(p.as_posix()))
            return run(SH + ['-c', code]).returncode

    def test_dist_is_valid_and_off_by_default(self):
        dist = (ROOT / 'config/timelapse.conf.dist').read_text(encoding='utf-8')
        self.assertEqual(self.validate(dist), 0)
        self.assertNotRegex(dist, r'(?m)^(TIMELAPSE_)?ENABLE')   # the Services page switch is the one on/off
        self.assertTrue((ROOT / 'config/autostart/timelapse').exists() is False)

    def test_ranges(self):
        ok = ['TIMELAPSE_INTERVAL=2', 'TIMELAPSE_INTERVAL=3600', 'TIMELAPSE_START_HOUR=23', 'TIMELAPSE_END_HOUR=24',
              'TIMELAPSE_END_HOUR=0', 'TIMELAPSE_DAYS=67', 'TIMELAPSE_KEEP_DAYS=365', 'TIMELAPSE_MAX_MB=16',
              'TIMELAPSE_MAX_MB=65535']
        bad = ['TIMELAPSE_INTERVAL=1', 'TIMELAPSE_INTERVAL=3601', 'TIMELAPSE_INTERVAL=x', 'TIMELAPSE_START_HOUR=24',
               'TIMELAPSE_END_HOUR=25', 'TIMELAPSE_DAYS=0', 'TIMELAPSE_DAYS=8', 'TIMELAPSE_DAYS=', 'TIMELAPSE_DAYS=1 2',
               'TIMELAPSE_KEEP_DAYS=0', 'TIMELAPSE_KEEP_DAYS=366', 'TIMELAPSE_MAX_MB=15', 'TIMELAPSE_MAX_MB=65536']
        for line in ok:
            self.assertEqual(self.validate(line + '\n'), 0, line)
        for line in bad:
            self.assertNotEqual(self.validate(line + '\n'), 0, line)

    def test_config_editor_accepts_the_file(self):
        self.assertIn('timelapse.conf)', (ROOT / 'www/cgi-bin/configeditor.cgi').read_text(encoding='utf-8').replace('|', ')\n'))


class Action(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.d = Path(self.t.name)
        (self.d / 'timelapse.conf').write_text((ROOT / 'config/timelapse.conf.dist').read_text(encoding='utf-8'))

    def tearDown(self):
        self.t.cleanup()

    def cmd(self, cmd, **fields):
        helpers = '\n'.join([function('scripts/common_functions.sh', 'rewrite_config'),
                             function('scripts/common_functions.sh', 'read_kv_config_value'),
                             function('www/cgi-bin/action.cgi', 'normalize_bool'),
                             function('www/cgi-bin/action.cgi', 'sanitize_int_range'),
                             function('www/cgi-bin/func.cgi', 'json_escape')])
        helpers += '\ninstall_config() { :; }\njson_body_ok() { echo "OK $1"; }\njson_body_err() { echo "ERR $2"; }\n'
        body = (ROOT / 'scripts/action.d/timelapse.sh').read_text(encoding='utf-8') \
            .replace('/mnt/config', self.d.as_posix()).replace('/var/run/timelapse.pid', (self.d / 'pid').as_posix()) \
            .replace('/tmp/timelapse.status', (self.d / 'status').as_posix())
        env = {'F_cmd': cmd}
        env.update({'F_' + k: v for k, v in fields.items()})
        return run(SH + ['-c', helpers + '\n' + body], env).stdout

    def test_save_and_info(self):
        out = self.cmd('set_timelapse_config', tl_interval='30', tl_start='8', tl_end='20', tl_day_1='on', tl_day_2='on',
                       tl_day_6='1', tl_keep='14', tl_max_mb='512')
        self.assertIn('OK', out)
        r = run(SH + ['-c', '. %s; echo "$TIMELAPSE_INTERVAL|$TIMELAPSE_START_HOUR|$TIMELAPSE_END_HOUR|$TIMELAPSE_DAYS|'
                      '$TIMELAPSE_KEEP_DAYS|$TIMELAPSE_MAX_MB"' % shlex.quote((self.d / 'timelapse.conf').as_posix())])
        self.assertEqual(r.stdout.strip(), '30|8|20|126|14|512')
        (self.d / 'status').write_text('ok 2026-12-07 42 101500\n')
        info = json.loads(self.cmd('timelapse_info'))['timelapse']
        self.assertEqual((info['interval'], info['start'], info['end'], info['days'], info['keep'], info['max_mb'],
                          info['state'], info['day'], info['frames'], info['running']),
                         (30, 8, 20, '126', 14, 512, 'ok', '2026-12-07', 42, 0))

    def test_values_are_clamped_and_a_day_is_required(self):
        self.cmd('set_timelapse_config', tl_interval='1', tl_start='99', tl_end='99', tl_day_3='on', tl_keep='9999',
                 tl_max_mb='1')
        r = run(SH + ['-c', '. %s; echo "$TIMELAPSE_INTERVAL|$TIMELAPSE_START_HOUR|$TIMELAPSE_END_HOUR|$TIMELAPSE_KEEP_DAYS|'
                      '$TIMELAPSE_MAX_MB"' % shlex.quote((self.d / 'timelapse.conf').as_posix())])
        self.assertEqual(r.stdout.strip(), '2|23|24|365|16')
        before = (self.d / 'timelapse.conf').read_text()
        self.assertIn('ERR', self.cmd('set_timelapse_config', tl_interval='5'))
        self.assertEqual((self.d / 'timelapse.conf').read_text(), before)

    def test_wiring(self):
        a = (ROOT / 'www/cgi-bin/action.cgi').read_text(encoding='utf-8')
        self.assertIn('timelapse_info|set_timelapse_config)\n      _action_group=timelapse ;;', a)
        self.assertIn(' timelapse_info ', a)       # a read: no CSRF token needed, not audited
        self.assertTrue(os.access(ROOT / 'scripts/action.d/timelapse.sh', os.R_OK))


class Wiring(unittest.TestCase):
    def test_service_and_pages(self):
        cs = (ROOT / 'controlscripts/timelapse').read_text(encoding='utf-8')
        self.assertIn('housekeeper.sh job add timelapse bg', cs)
        self.assertIn('timelapse.sh run', cs)           # HOUSEKEEPER=0
        self.assertIn(' timelapse ', (ROOT / 'www/cgi-bin/scripts.cgi').read_text(encoding='utf-8'))
        st = (ROOT / 'www/settings.html').read_text(encoding='utf-8')
        self.assertIn('data-service="timelapse"', st)
        self.assertIn('cmd=set_timelapse_config', st)
        self.assertIn('cgi-bin/timelapse.cgi?cmd=list_days', (ROOT / 'www/view_records.html').read_text(encoding='utf-8'))
        state = (ROOT / 'www/cgi-bin/state.cgi').read_text(encoding='utf-8')
        self.assertIn('cfg_int _fc_tli TIMELAPSE_INTERVAL 10', state)
        self.assertNotIn('tlinterval', state)
        self.assertIn('/mnt/config/timelapse.conf', state)


if __name__ == '__main__':
    unittest.main()
