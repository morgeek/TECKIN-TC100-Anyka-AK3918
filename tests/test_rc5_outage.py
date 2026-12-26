"""3.5.1-rc5: room in the settings slot, events kept over a restart, one restart per Wi-Fi outage."""
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SH = ['busybox', 'sh'] if shutil.which('busybox') else ['sh']
OTHERS = 'bssid / frequency / signal level / flags / ssid\n02:00:00:00:00:01\t2412\t-60\t[WPA2]\tneighbour\n'
MINE = '02:00:00:00:00:02\t2437\t-50\t[WPA2]\tmy home\n'
MIN = 60


class NetGuardHold(unittest.TestCase):
    def setUp(self):
        self.d = d = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, d, True)
        (d / 'sys/class/net/wlan0').mkdir(parents=True)
        self.conf('')
        (d / 'route').write_text('0.0.0.0 192.0.2.1 0.0.0.0 UG 0 0 0 wlan0\n')
        for n, body in (('ping', '[ -f %s/net_ok ]' % d), ('reboot', 'echo reboot >> %s/actions' % d), ('killwd', ':'),
                        ('logger', 'echo "$*" >> %s/log' % d),
                        ('wpa_cli', 'case "$*" in *scan_results) cat %s/air ;; *reassociate) echo reassociate >> %s/soft ;; esac' % (d, d))):
            (d / n).write_text('#!/bin/sh\n%s\n' % body); (d / n).chmod(0o755)
        (d / 'tracker').write_text('')
        (d / 'recover').write_text('echo "recover $1" >> %s/soft\n' % d)
        (d / 'wpa.conf').write_text('network={\n\tssid="my home"\n\tscan_ssid=1\n\tpsk="made-up"\n}\n')
        self.env = dict(os.environ, PATH='%s:%s' % (d, os.environ['PATH']), NG_BOOT_CONF=str(d / 'boot.conf'), NG_STATE=str(d / 'st'),
                        NG_PERSIST=str(d / 'persist'), NG_WR_RUN=str(d / 'wr'), NG_WR_PID=str(d / 'nopid'), NG_ROUTE_FILE=str(d / 'route'),
                        NG_PING=str(d / 'ping'), NG_REBOOT=str(d / 'reboot'), NG_KILLWD=str(d / 'killwd'), NG_FORCE_S='0', NG_RETRY_S='0',
                        NG_TRACKER=str(d / 'tracker'), NG_SYS=str(d / 'sys'), NG_WPA_CLI=str(d / 'wpa_cli'), NG_SCAN_S='0',
                        NG_WPA_CONF=str(d / 'wpa.conf'), NG_WIFI_RECOVER=str(d / 'recover'), NG_FAILOVER=str(d / 'none'),
                        NG_PEERS_LIB=str(d / 'none'))

    def conf(self, more):
        (self.d / 'boot.conf').write_text('NET_GUARD=1\nNET_GUARD_MIN=15\nNET_GUARD_SOFT=1\n' + more)

    def air(self, s): (self.d / 'air').write_text(s)

    def run_to(self, start, end, step=5 * MIN):
        for t in range(start, end + 1, step):
            r = subprocess.run(SH + [str(ROOT / 'scripts/net-guard.sh'), 'once'], env=dict(self.env, NG_UPTIME=str(t)),
                               capture_output=True, text=True, timeout=20)
            self.assertEqual(r.stderr, '')
        time.sleep(0.15)

    def lines(self, n):
        p = self.d / n
        return p.read_text().splitlines() if p.exists() else []

    def test_no_saved_network_on_the_air_no_restart_then_one_more_look_when_it_is_back(self):
        self.air(OTHERS)
        self.run_to(0, 8 * 3600)
        self.assertEqual(self.lines('actions'), [])
        self.assertTrue((self.d / 'st/absent').exists())
        if self.lines('log'):       # a busybox with its own logger applet does not call ours
            self.assertEqual(len([l for l in self.lines('log') if 'no saved Wi-Fi network on the air' in l]), 1)
        self.air(OTHERS + MINE)                             # back on the air but no way through
        self.run_to(8 * 3600 + 5 * MIN, 8 * 3600 + 20 * MIN)
        self.assertEqual(self.lines('actions'), [])
        self.run_to(8 * 3600 + 25 * MIN, 8 * 3600 + 40 * MIN)
        self.assertEqual(self.lines('actions')[:1], ['reboot'])

    def test_network_there_without_a_way_through_one_restart_then_a_day(self):
        self.air(OTHERS + MINE)
        self.run_to(0, 15 * MIN)
        self.assertEqual(self.lines('actions'), ['reboot'])
        shutil.rmtree(self.d / 'st'); (self.d / 'actions').unlink()      # the next boot
        self.run_to(0, 86400 - 20 * MIN, 20 * MIN)
        self.assertEqual(self.lines('actions'), [])
        self.run_to(86400, 86400)
        self.assertEqual(self.lines('actions'), ['reboot'])

    def test_a_deaf_chip_or_an_unreadable_name_restarts(self):
        for air, name in (('bssid / frequency / signal level / flags / ssid\n', '"my home"'), (OTHERS, '6d79'), (OTHERS, '"caf\u00e9"')):
            (self.d / 'wpa.conf').write_text('network={\n\tssid=%s\n}\n' % name)
            self.air(air); shutil.rmtree(self.d / 'st', True)
            for n in ('actions', 'persist'): (self.d / n).unlink(missing_ok=True)
            self.run_to(0, 15 * MIN)
            self.assertEqual(self.lines('actions'), ['reboot'], name)

    def test_switch_and_missing_interface_keep_the_doubling(self):
        for case in ('switch', 'no wlan0'):
            self.air(OTHERS); shutil.rmtree(self.d / 'st', True)
            for n in ('actions', 'persist'): (self.d / n).unlink(missing_ok=True)
            if case == 'switch': self.conf('NET_GUARD_BLIND_REBOOT=1\n')
            else: self.conf(''); (self.d / 'sys/class/net/wlan0').rmdir()
            self.run_to(0, 15 * MIN)
            self.assertEqual(self.lines('actions'), ['reboot'], case)
            shutil.rmtree(self.d / 'st'); (self.d / 'actions').unlink()
            self.run_to(0, 30 * MIN)
            self.assertEqual(self.lines('actions'), ['reboot'], case)

    def test_soft_repairs_again_at_growing_intervals_and_all_cleared_when_back(self):
        self.air(OTHERS)
        self.run_to(0, 25 * MIN)
        self.assertEqual(self.lines('soft').count('recover reprobe'), 1)
        self.run_to(30 * MIN, 85 * MIN)
        self.assertEqual(self.lines('soft').count('recover reprobe'), 2)
        self.run_to(90 * MIN, 10 * 3600)
        self.assertEqual(self.lines('soft').count('recover reprobe'), 7)       # 0.5, 1.5, 3.5, 5.5, 7.5, 9.5 h
        (self.d / 'net_ok').write_text(''); self.run_to(10 * 3600 + 60, 10 * 3600 + 60)
        self.assertEqual(sorted(p.name for p in (self.d / 'st').iterdir()), ['up_since'])


class Events(unittest.TestCase):
    def setUp(self):
        self.d = d = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, d, True)
        (d / 'boot.conf').write_text('')
        self.env = dict(os.environ, REBOOT_TRACKER_DIR=str(d / 'keep'), REBOOT_TRACKER_FASTDIR=str(d / 'fast'),
                        REBOOT_TRACKER_LAST=str(d / 'last'), REBOOT_TRACKER_MARK=str(d / 'ram/important.last'),
                        REBOOT_TRACKER_SYSLOG=str(d / 'messages'), REBOOT_TRACKER_BOOTCONF=str(d / 'boot.conf'),
                        REBOOT_TRACKER_FLASHMODE=str(d / 'no'), CFG_PERSIST_SH=str(d / 'no'), LOG_PERSIST_SH=str(d / 'no'),
                        DAYNIGHT_LOG=str(d / 'no'), BOOT_GUARD_SH=str(d / 'no'))
        self.keep = d / 'keep/events-last.log'

    def rt(self, *a, up=100):
        r = subprocess.run(SH + [str(ROOT / 'scripts/reboot-tracker.sh'), *a], env=dict(self.env, REBOOT_TRACKER_UPTIME=str(up)),
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(r.stderr, '')

    def log(self, msg, t='Dec 24 12:00:00'):
        with open(self.d / 'messages', 'a') as f: f.write('%s cam user.notice tc100-event: %s\n' % (t, msg))

    def test_kept_over_a_restart_with_the_reason(self):
        self.rt('boot'); self.log('net-guard: gateway unreachable, reboot in 15 min if it stays so')
        self.log('net-guard: network back after 1680 s'); self.log('wifi-failover: network changed: now on "b"')
        self.rt('intent', 'web UI: restart')
        shutil.rmtree(self.d / 'ram'); (self.d / 'messages').unlink()
        self.rt('boot')
        k = self.keep.read_text().splitlines()
        self.assertIn('== started, previous run: unknown', k[0])
        self.assertEqual(k[1], 'Dec 24 12:00:00 net-guard: network back after 1680 s')
        self.assertEqual(k[2], 'Dec 24 12:00:00 wifi-failover: network changed: now on "b"')
        self.assertIn('web UI: restart', k[3])
        self.assertEqual(len(k), 4)

    def test_at_most_one_copy_an_hour_and_nothing_when_nothing_happened(self):
        self.rt('boot'); self.log('a1'); self.rt('hk', up=1000)
        self.assertNotIn('a1', self.keep.read_text())
        self.rt('hk', up=3800); self.assertIn('a1', self.keep.read_text())
        i = self.keep.stat().st_ino
        self.rt('hk', up=9000); self.assertEqual(self.keep.stat().st_ino, i)

    def test_a_long_day_night_copy_is_cut_at_the_start(self):
        (self.d / 'keep').mkdir(); f = self.d / 'keep/daynight-last.log'
        f.write_text(''.join('l%d\n' % n for n in range(154)))
        self.rt('boot')
        self.assertEqual(f.read_text().splitlines(), ['l%d' % n for n in range(94, 154)])

    def test_forty_short_lines_and_the_switch(self):
        self.rt('boot')
        for n in range(90): self.log('e%d ' % n + 'x' * 300)
        self.rt('intent', 'x')
        k = self.keep.read_text().splitlines()
        self.assertEqual(len(k), 40); self.assertLess(max(map(len, k)), 171)
        shutil.rmtree(self.d / 'keep'); shutil.rmtree(self.d / 'ram')
        (self.d / 'boot.conf').write_text('EVENT_LOG=0\n')
        self.rt('boot'); self.rt('intent', 'x'); self.assertFalse(self.keep.exists())


class SlotRoom(unittest.TestCase):
    def files(self, conf):
        d = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, d, True)
        c = d / 'config'; (c / 'presets').mkdir(parents=True); (c / 'backup-parity-1').mkdir()
        for n in ('boot.conf', 'boot.conf.bak-x', 'rtsp.env.bak', 'mqtt.conf', 'presets/my.bak', 'backup-parity-1/boot.conf'):
            (c / n).write_text(conf if n == 'boot.conf' else n)
        src = (ROOT / 'v3/linux66-sd/cfg-persist').read_text()
        head = src[src.index('SLOT_WARN='):src.index('# secret files')]
        fn = src[src.index('list() {'):src.index('# sync live SSH')]
        sig = src[src.index('_sig_files() {'):src.index('signature() {')]
        run = lambda what: subprocess.run(SH + ['-c', 'CFG=%s; DEFAULTS=/none\n%s\n%s\n%s\n%s' % (c, head, fn, sig, what)],
                                          capture_output=True, text=True, cwd=d).stdout.split()
        self.assertEqual(run('list'), run('cd %s; _sig_files config' % d))       # what is stored is what counts as a change
        return run('list'), run('KEEP_BAK=1; list')

    def test_copies_are_left_out_unless_asked_and_always_in_the_full_backup(self):
        out, full = self.files('A=1\n')
        self.assertEqual(out, ['config/boot.conf', 'config/mqtt.conf', 'config/presets/my.bak'])
        self.assertEqual(len(full), 6)
        self.assertEqual(self.files('CFG_KEEP_BACKUPS=1\n')[0], full)
        src = (ROOT / 'v3/linux66-sd/cfg-persist').read_text()
        self.assertIn('KEEP_BAK=1; sync_ssh; T=/tmp/cfgarch', src)

    def test_the_page_warns_before_a_save_is_refused(self):
        js = (ROOT / 'src/webui/index/10-status.js').read_text()
        self.assertIn('almost_full', js); self.assertIn('set_status almost_full', (ROOT / 'v3/linux66-sd/cfg-persist').read_text())


if __name__ == '__main__':
    unittest.main()
