"""[p36-02] Schedules: scripts/schedules.sh (strict table, crontab block, the profile in force now), the strict check of
scripts/config-transaction.sh, scripts/action.d/schedules.sh and the wiring of the card, in busybox ash when installed
(the camera's shell). Run: python3 -m unittest tests/test_schedules.py
"""
import json
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SH = ['busybox', 'ash'] if shutil.which('busybox') else ['/bin/sh']
SCRIPT = (ROOT / 'scripts/schedules.sh').as_posix()

TABLE = ('SCHEDULES_ENABLE=1\n'
         'SCHEDULE_1="mon,tue,wed,thu,fri 08:30 away"\n'
         'SCHEDULE_2="1,2,3,4,5 18:00 present"\n'
         'SCHEDULE_3="all 23:00 night"\n')

OTHER = ('# min   hour    day     month   weekday command\n'
         '*/15    *       *       *       *       busybox run-parts /mnt/config/cron/periodic/15min\n'
         '# BEGIN TC100 MANAGED REBOOT\n'
         '0 4 * * 0 /sbin/reboot\n'
         '# END TC100 MANAGED REBOOT\n')

FAKE_PRESENCE = ('#!/bin/sh\nd=$(dirname "$0")\n'
                 'case "$1" in\n'
                 '  current) cat "$d/mode" 2>/dev/null || echo custom ;;\n'
                 '  apply) echo "$2" > "$d/mode"; echo "$2" >> "$d/calls"; echo "{\\"ok\\":true,\\"mode\\":\\"$2\\"}" ;;\n'
                 'esac\n')


def run(args, env=None, timeout=30):
    e = dict(os.environ)
    e.update(env or {})
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout, env=e)


class Base(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.d = Path(self.t.name)
        self.conf = self.d / 'schedules.conf'
        self.cron = self.d / 'crontabs' / 'root'
        self.cron.parent.mkdir()
        (self.d / 'presence.sh').write_text(FAKE_PRESENCE)
        self.now = '2026 3 12 00'          # Wednesday noon

    def tearDown(self):
        # the save action starts "schedules.sh now" in the background (the answer does not wait for the presence
        # script): on a busy runner it can still be writing the log / status here when the test ends (CI DEV
        # 5ea12f91, 2026-12-09: "Directory not empty"); give it up to 5 s before removing the folder
        for _ in range(50):
            try:
                self.t.cleanup()
                return
            except OSError:
                time.sleep(0.1)
        self.t.cleanup()

    def sch(self, *args, now=None, **env):
        e = dict(SCHED_CONF=str(self.conf), SCHED_CRON=str(self.cron), SCHED_PRESENCE=str(self.d / 'presence.sh'),
                 SCHED_LOG=str(self.d / 'log'), SCHED_STATUS=str(self.d / 'status'), SCHED_TMP=str(self.d),
                 SCHED_NOW=now or self.now, SCHED_CROND_START=':', SCHED_SELF='/mnt/scripts/schedules.sh')
        e.update(env)
        return run(SH + [SCRIPT] + list(args), e)

    def calls(self):
        p = self.d / 'calls'
        return p.read_text().split() if p.exists() else []

    def mode(self):
        p = self.d / 'mode'
        return p.read_text().strip() if p.exists() else 'custom'

    def at(self, dow, hh, mm):
        return '2026 %d %02d %02d' % (dow, hh, mm)


class Crontab(Base):
    def test_block_written_idempotent_and_other_lines_kept(self):
        self.conf.write_text(TABLE)
        self.cron.write_text(OTHER)
        self.assertEqual(self.sch('apply').returncode, 0)
        text = self.cron.read_text()
        self.assertTrue(text.startswith(OTHER))          # the other lines are untouched, byte for byte
        self.assertIn('# BEGIN TC100 SCHEDULES\n', text)
        self.assertIn('30 8 * * 1,2,3,4,5 /bin/sh /mnt/scripts/schedules.sh fire away >/dev/null 2>&1\n', text)
        self.assertIn('0 18 * * 1,2,3,4,5 /bin/sh /mnt/scripts/schedules.sh fire present', text)
        self.assertIn('0 23 * * 1,2,3,4,5,6,0 /bin/sh /mnt/scripts/schedules.sh fire night', text)   # Sunday is 0 for cron
        self.assertEqual(text.count('TC100 SCHEDULES'), 2)
        mtime = self.cron.stat().st_mtime_ns
        self.sch('apply')
        self.assertEqual(self.cron.read_text(), text)    # idempotent
        self.assertEqual(self.cron.stat().st_mtime_ns, mtime)   # and not even rewritten

    def test_changed_table_replaces_the_block_in_place(self):
        self.conf.write_text(TABLE)
        self.cron.write_text(OTHER)
        self.sch('apply')
        with open(self.cron, 'a') as f:
            f.write('5 5 * * * echo after\n')          # a line a user added after the block
        self.conf.write_text('SCHEDULES_ENABLE=1\nSCHEDULE_1="sat,sun 10:05 present"\n')
        self.sch('apply')
        text = self.cron.read_text()
        self.assertEqual(text.count('# BEGIN TC100 SCHEDULES'), 1)
        self.assertIn('5 10 * * 6,0 /bin/sh /mnt/scripts/schedules.sh fire present', text)
        self.assertNotIn('fire away', text)
        self.assertTrue(text.startswith(OTHER))
        self.assertTrue(text.endswith('5 5 * * * echo after\n'))      # a line that followed the block is still after it

    def test_disabled_or_empty_leaves_no_lines_and_nothing_is_applied(self):
        self.conf.write_text(TABLE)
        self.cron.write_text(OTHER)
        self.sch('apply')
        self.conf.write_text(TABLE.replace('ENABLE=1', 'ENABLE=0'))
        self.sch('apply')
        self.assertEqual(self.cron.read_text(), OTHER)    # the block is gone, the rest is as it was
        self.assertEqual(self.sch('now').returncode, 0)
        self.assertEqual(self.sch('fire', 'away').returncode, 0)
        self.assertEqual(self.calls(), [])
        self.conf.write_text('SCHEDULES_ENABLE=1\n')       # enabled and empty
        self.sch('apply')
        self.assertEqual(self.cron.read_text(), OTHER)
        self.assertEqual(self.sch('enabled').returncode, 1)

    def test_no_crontab_is_created_when_disabled(self):
        self.conf.write_text('SCHEDULES_ENABLE=0\n')
        self.assertEqual(self.sch('apply').returncode, 0)
        self.assertFalse(self.cron.exists())
        self.conf.unlink()                                  # no file at all: the same
        self.assertEqual(self.sch('apply').returncode, 0)
        self.assertFalse(self.cron.exists())

    def test_enabled_without_crontab_creates_it_and_starts_crond(self):
        self.conf.write_text(TABLE)
        self.sch('apply', SCHED_CROND_START='echo started > %s' % (self.d / 'crond'))
        self.assertIn('fire away', self.cron.read_text())
        self.assertTrue((self.d / 'crond').exists())

    def test_invalid_table_leaves_the_crontab_alone(self):
        self.cron.write_text(OTHER)
        self.conf.write_text('SCHEDULES_ENABLE=1\nSCHEDULE_1="mon 25:00 away"\n')
        self.assertEqual(self.sch('apply').returncode, 1)
        self.assertEqual(self.cron.read_text(), OTHER)

    def test_damaged_markers_are_refused(self):
        self.conf.write_text(TABLE)
        damaged = OTHER + '# BEGIN TC100 SCHEDULES\n1 1 * * * x\n'
        self.cron.write_text(damaged)
        self.assertEqual(self.sch('apply').returncode, 1)
        self.assertEqual(self.cron.read_text(), damaged)

    def test_no_stray_file_in_the_crontab_directory(self):
        self.conf.write_text(TABLE)
        self.sch('apply')
        self.assertEqual([p.name for p in self.cron.parent.iterdir()], ['root'])


class Now(Base):
    def prof(self, dow, hh, mm):
        (self.d / 'mode').unlink(missing_ok=True)
        (self.d / 'calls').unlink(missing_ok=True)
        r = self.sch('now', now=self.at(dow, hh, mm))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return self.mode()

    def test_profile_in_force_across_days_midnight_and_week_end(self):
        self.conf.write_text(TABLE)
        cases = [
            (3, 12, 0, 'away'),       # Wednesday noon
            (3, 8, 30, 'away'),       # exactly at the start
            (3, 8, 29, 'night'),      # one minute before: Tuesday 23:00 is still in force
            (3, 18, 0, 'present'),
            (3, 22, 59, 'present'),
            (3, 23, 30, 'night'),
            (4, 0, 30, 'night'),      # after midnight: Wednesday's 23:00
            (4, 8, 29, 'night'),
            (6, 10, 0, 'night'),      # Saturday: no weekday row, Friday 23:00 holds
            (7, 23, 30, 'night'),
            (1, 0, 5, 'night'),       # Monday just after midnight: Sunday 23:00 (the week end wraps)
            (1, 8, 30, 'away'),
        ]
        for dow, hh, mm, want in cases:
            self.assertEqual(self.prof(dow, hh, mm), want, (dow, hh, mm))

    def test_a_week_with_one_entry_wraps(self):
        self.conf.write_text('SCHEDULES_ENABLE=1\nSCHEDULE_1="mon 08:00 away"\n')
        for dow, hh in ((7, 12), (3, 5), (1, 7), (1, 9)):
            self.assertEqual(self.prof(dow, hh, 0), 'away', (dow, hh))

    def test_same_minute_later_entry_wins(self):
        self.conf.write_text('SCHEDULES_ENABLE=1\nSCHEDULE_1="all 09:00 away"\nSCHEDULE_2="all 09:00 night"\n')
        self.assertEqual(self.prof(2, 9, 0), 'night')

    def test_already_active_is_not_applied_again(self):
        self.conf.write_text(TABLE)
        (self.d / 'mode').write_text('away\n')
        self.sch('now', now=self.at(3, 12, 0))
        self.assertEqual(self.calls(), [])

    def test_clock_not_set_skips_with_a_log_line(self):
        self.conf.write_text(TABLE)
        r = self.sch('now', now='1970 4 00 03')
        self.assertEqual(r.returncode, 2)
        self.assertEqual(self.calls(), [])
        self.assertIn('clock not set', (self.d / 'log').read_text())
        r = self.sch('boot', now='1970 4 00 03', SCHEDULES_WAIT='0')
        self.assertEqual(r.returncode, 2)
        self.assertEqual(self.calls(), [])
        self.assertIn('clock still not set', (self.d / 'log').read_text())

    def test_boot_with_a_valid_clock_applies_the_period(self):
        self.conf.write_text(TABLE)
        self.sch('boot', now=self.at(3, 19, 0), SCHEDULES_WAIT='0')
        self.assertEqual(self.mode(), 'present')

    def test_fire_applies_its_profile_and_is_inert_when_disabled_or_unknown(self):
        self.conf.write_text(TABLE)
        self.sch('fire', 'night')
        self.assertEqual(self.mode(), 'night')
        self.assertNotEqual(self.sch('fire', 'custom').returncode, 0)
        self.assertNotEqual(self.sch('fire', 'x; reboot').returncode, 0)
        self.assertEqual(self.calls(), ['night'])
        self.sch('fire', 'away', now='1970 4 00 03')
        self.assertEqual(self.calls(), ['night'])

    def test_refused_profile_is_logged_and_reported(self):
        self.conf.write_text(TABLE)
        (self.d / 'presence.sh').write_text('#!/bin/sh\n[ "$1" = current ] && echo custom\n'
                                            '[ "$1" = apply ] && echo \'{"ok":false,"error":"profile_not_configured"}\'\nexit 0\n')
        self.assertEqual(self.sch('now').returncode, 1)
        self.assertIn('refused', (self.d / 'log').read_text())

    def test_info(self):
        self.conf.write_text(TABLE)
        info = json.loads(self.sch('info').stdout)
        self.assertEqual(info['enabled'], 1)
        self.assertEqual(info['entries'][0], {'days': '12345', 'time': '08:30', 'profile': 'away'})
        self.assertEqual(info['entries'][2]['days'], '1234567')
        self.assertEqual(info['active'], {'entry': 1, 'time': '08:30', 'profile': 'away'})
        self.conf.write_text('SCHEDULES_ENABLE=0\n')
        self.assertIsNone(json.loads(self.sch('info').stdout)['active'])
        self.conf.write_text('junk\n')
        self.assertFalse(json.loads(self.sch('info').stdout)['valid'])


class Validation(Base):
    def check(self, text):
        self.conf.write_text(text)
        return self.sch('check', str(self.conf)).returncode

    def test_good_tables(self):
        for text in ('', 'SCHEDULES_ENABLE=0\n', TABLE, '# c\n\nSCHEDULES_ENABLE="1"\nSCHEDULE_16="sun 00:00 night"\n',
                     'SCHEDULE_1="mon,mon,tue 23:59 present"\n', 'SCHEDULE_1="7 07:07 away"\n',
                     (ROOT / 'config/schedules.conf.dist').read_text(encoding='utf-8')):
            self.assertEqual(self.check(text), 0, text)

    def test_bad_lines(self):
        bad = ['SCHEDULES_ENABLE=2', 'SCHEDULES_ENABLE=yes', 'SCHEDULES_ENABLE=1\nSCHEDULES_ENABLE=0',
               'SCHEDULE_1="mon 24:00 away"', 'SCHEDULE_1="mon 8:30 away"', 'SCHEDULE_1="mon 08:60 away"',
               'SCHEDULE_1="mon 08:30 vacation"', 'SCHEDULE_1="mon 08:30 custom"', 'SCHEDULE_1="funday 08:30 away"',
               'SCHEDULE_1="8 08:30 away"', 'SCHEDULE_1="0 08:30 away"', 'SCHEDULE_1="mon,, 08:30 away"',
               'SCHEDULE_1=" 08:30 away"', 'SCHEDULE_1="mon 08:30"', 'SCHEDULE_1="mon 08:30 away now"',
               'SCHEDULE_1=mon 08:30 away', 'SCHEDULE_1="MON 08:30 away"', 'SCHEDULE_1="mon 08:30 away; reboot"',
               'SCHEDULE_1="mon 08:30 $(reboot)"', 'SCHEDULE_0="mon 08:30 away"', 'SCHEDULE_17="mon 08:30 away"',
               'SCHEDULE_01="mon 08:30 away"', 'SCHEDULE_1="mon 08:30 away"\nSCHEDULE_1="tue 08:30 away"',
               'SCHEDULE_1="mon,tue,wed,thu,fri,sat,sun,mon 08:30 away"', 'OTHER=1', 'SCHEDULE_1="mon 08:30 away',
               'SCHEDULE_1="mon\t08:30 away"x']
        for text in bad:
            self.assertEqual(self.check(text + '\n'), 1, text)
        self.assertEqual(self.check('SCHEDULE_1="all 01:00 away"\r\n'), 1)

    def test_sixteen_entries_at_most(self):
        sixteen = ''.join('SCHEDULE_%d="mon %02d:00 away"\n' % (i, i) for i in range(1, 17))
        self.assertEqual(self.check(sixteen), 0)
        self.assertEqual(self.check(sixteen + 'SCHEDULE_17="mon 17:00 away"\n'), 1)

    def test_config_transaction_uses_the_same_check(self):
        def validate(text):
            p = self.d / 'cand.conf'
            p.write_text(text)
            code = '. %s; tc_validate_candidate schedules.conf %s' % (
                shlex.quote((ROOT / 'scripts/config-transaction.sh').as_posix()), shlex.quote(p.as_posix()))
            return run(SH + ['-c', code], {'TC100_SCHEDULES_SH': SCRIPT}).returncode
        self.assertEqual(validate(TABLE), 0)
        self.assertEqual(validate((ROOT / 'config/schedules.conf.dist').read_text(encoding='utf-8')), 0)
        self.assertNotEqual(validate('SCHEDULE_1="mon 25:00 away"\n'), 0)
        self.assertNotEqual(validate('SCHEDULE_1=$(reboot)\n'), 0)


class Dist(unittest.TestCase):
    def test_off_by_default_and_empty(self):
        dist = (ROOT / 'config/schedules.conf.dist').read_text(encoding='utf-8')
        self.assertRegex(dist, r'(?m)^SCHEDULES_ENABLE=0$')
        self.assertNotRegex(dist, r'(?m)^SCHEDULE_\d')       # the examples are comments


class Action(Base):
    def cmd(self, cmd, **fields):
        helpers = 'json_body_ok() { echo "OK $1"; }\njson_body_err() { echo "ERR $2"; }\n'
        body = (ROOT / 'scripts/action.d/schedules.sh').read_text(encoding='utf-8') \
            .replace('/mnt/config', self.d.as_posix()).replace('/mnt/scripts/schedules.sh', SCRIPT)
        env = dict(F_cmd=cmd, SCHED_CONF=str(self.d / 'schedules.conf'), SCHED_CRON=str(self.cron),
                   SCHED_PRESENCE=str(self.d / 'presence.sh'), SCHED_LOG=str(self.d / 'log'),
                   SCHED_STATUS=str(self.d / 'status'), SCHED_TMP=str(self.d), SCHED_NOW=self.at(3, 12, 0),
                   SCHED_CROND_START=':', SCHED_SELF='/mnt/scripts/schedules.sh')
        env.update({'F_' + k: v for k, v in fields.items()})
        return run(SH + ['-c', helpers + body], env).stdout

    def test_profile_not_set_up_refused(self):
        """[rc12] a row for a profile never set up is refused at save time (it was saved, then refused at its time)"""
        (self.d / 'presence.conf').write_text('PRESENCE_PRESENT_CONFIGURED=1\nPRESENCE_AWAY_CONFIGURED=0\n'
                                              'PRESENCE_NIGHT_CONFIGURED="1"\n', encoding='utf-8')
        self.assertIn('ERR A schedule uses a presence profile that is not set up yet', self.cmd('schedules_save', sch_enable='1', sch_1='1 08:00 away'))
        self.assertFalse((self.d / 'schedules.conf').exists() and 'away' in (self.d / 'schedules.conf').read_text())
        self.assertIn('OK', self.cmd('schedules_save', sch_enable='1', sch_1='1 08:00 present', sch_2='67 22:00 night'))
        (self.d / 'presence.conf').write_text('PRESENCE_AWAY_CONFIGURED=1\n', encoding='utf-8')
        self.assertIn('OK', self.cmd('schedules_save', sch_enable='1', sch_1='1 08:00 away'))

    def test_save_and_info(self):
        out = self.cmd('schedules_save', sch_enable='1', sch_1='12345 08:30 away', sch_2='', sch_3='67 10:00 night',
                       sch_4='mon,wed 18:15 present')
        self.assertIn('OK', out)
        text = self.conf.read_text()
        self.assertIn('SCHEDULES_ENABLE=1\n', text)
        self.assertIn('SCHEDULE_1="1,2,3,4,5 08:30 away"\n', text)
        self.assertIn('SCHEDULE_2="6,7 10:00 night"\n', text)      # the empty row is dropped, the numbers stay consecutive
        self.assertIn('SCHEDULE_3="mon,wed 18:15 present"\n', text)
        self.assertIn('fire away', self.cron.read_text())          # the crontab block follows the save
        info = json.loads(self.cmd('schedules_info'))
        self.assertEqual(info['enabled'], 1)
        self.assertEqual(len(info['entries']), 3)

    def test_bad_rows_refuse_the_whole_save(self):
        self.cmd('schedules_save', sch_enable='1', sch_1='1 08:00 away')
        before = self.conf.read_text()
        for row in ('1 25:00 away', '1 08:00 holiday', '8 08:00 away', '1 08:00 away extra', '1 08:00 away;reboot',
                    '1 08:00 $(id)', 'x'):
            self.assertIn('ERR', self.cmd('schedules_save', sch_enable='1', sch_1='1 07:00 night', sch_2=row), row)
            self.assertEqual(self.conf.read_text(), before, row)
        self.assertEqual([p.name for p in self.d.glob('schedules.conf.tmp*')], [])

    def test_disabling_removes_the_crontab_lines(self):
        self.cmd('schedules_save', sch_enable='1', sch_1='1 08:00 away')
        self.assertIn('fire away', self.cron.read_text())
        self.cmd('schedules_save', sch_enable='0', sch_1='1 08:00 away')
        self.assertNotIn('TC100 SCHEDULES', self.cron.read_text())

    def test_wiring(self):
        a = (ROOT / 'www/cgi-bin/action.cgi').read_text(encoding='utf-8')
        self.assertIn('schedules_info|schedules_save)\n      _action_group=schedules ;;', a)
        self.assertIn(' schedules_info ', a)                                  # a read: not audited
        self.assertIn('|timelapse_info|schedules_info|wireguard_info|fleet_info) ;;', a)                 # a read: no CSRF token


class Wiring(unittest.TestCase):
    def test_card_and_script(self):
        st = (ROOT / 'www/settings.html').read_text(encoding='utf-8')
        for ident in ('id="schedules_card"', 'id="schedules_enable"', 'id="schedules_rows"', 'id="schedules_add"',
                      'id="schedules_save"'):
            self.assertIn(ident, st)
        self.assertLess(st.index('id="presence_modes"'), st.index('id="schedules_card"'))
        js_main = (ROOT / 'src/webui/index/95-settings-page.js').read_text(encoding='utf-8')
        js = (ROOT / 'src/webui/index/96-settings-presence-schedules.js').read_text(encoding='utf-8')
        self.assertIn('initSchedules(dash);', js_main)
        self.assertIn('cmd=schedules_info', js)
        self.assertIn('cmd=schedules_save', js)
        self.assertIn('csrfFetch("cgi-bin/action.cgi?cmd=schedules_save', js)   # a write: the CSRF token goes with it
        self.assertIn('cmd=schedules_save', (ROOT / 'www/scripts/index.bundle.min.js').read_text(encoding='utf-8'))
        for lang in ('fr', 'es', 'de', 'pt', 'zh'):
            self.assertIn('"Save schedules"', (ROOT / ('www/i18n/%s.js' % lang)).read_text(encoding='utf-8'))

    def test_boot_and_editor(self):
        boot = (ROOT / 'v3/autorun-linux66.sh').read_text(encoding='utf-8')
        self.assertIn('sh /mnt/scripts/schedules.sh apply', boot)
        self.assertIn('sh /mnt/scripts/schedules.sh boot', boot)
        self.assertLess(boot.index('schedules.sh apply'), boot.index('crond -c /mnt/config/cron/crontabs </dev/null'))
        ce = (ROOT / 'www/cgi-bin/configeditor.cgi').read_text(encoding='utf-8')
        self.assertIn('|schedules.conf)', ce)
        self.assertIn('schedules.sh apply', ce)
        self.assertTrue(re.search(r'schedules\.conf\)', (ROOT / 'scripts/config-transaction.sh').read_text(encoding='utf-8')))


if __name__ == '__main__':
    unittest.main()
