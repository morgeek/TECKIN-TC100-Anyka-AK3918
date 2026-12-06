"""[boot-1204] boot-time and script cleanups from the audit of 2026-12-03 (AU-19 a, AU-21, AU-27, AU-44, AU-49).

- AU-21: autorun takes PRIVACY_SCREEN and IRCUT_REASSERT_MIN from the BC_<KEY> variables it already parsed, and
  svc_on (scripts/service-switch.sh) reads a boot.conf key from BC_<KEY> when autorun set SW_BC=1 (other callers
  still read the file).
- AU-27: rtsp-launch.sh never runs isp-from-stock.sh in flash mode (/tmp/flashmode).
- AU-44: the isp.conf choice and the vendor mount are done by rtsp-launch.sh only, in the order autorun used.
- AU-49: scripts/wifi-stall-watch.sh is left out of the flash image; /tmp/linux66 is written once by autorun.
- AU-19 (a): update66.sh puts the reset button back after a failed run only if it ran before.
Run: python3 -m unittest tests.test_boot_1204 -v
"""
from pathlib import Path
import os
import shutil
import subprocess
import tempfile
import unittest

from tests.test_flash_image import excluded, runtime_files
from tests.test_rtsp_launch_run import ASH, Launcher

ROOT = Path(__file__).resolve().parents[1]
SHELL = ['busybox', 'ash'] if shutil.which('busybox') else ['sh']
AUTORUN = ROOT / 'v3/autorun-linux66.sh'


def text(rel):
    return (ROOT / rel).read_text(encoding='utf-8')


def bc_parse_snippet(conf):
    """autorun's one parse of boot.conf (step 1d, up to SW_BC=1), reading conf"""
    s = AUTORUN.read_text(encoding='utf-8')
    i = s.index('if [ -r /mnt/config/boot.conf ]; then\n  while IFS= read -r _l')
    j = s.index('SW_BC=1\n', i) + len('SW_BC=1\n')
    return s[i:j].replace('/mnt/config/boot.conf', conf)


def sh(script, env=None):
    e = dict(os.environ)
    e.update(env or {})
    return subprocess.run(SHELL + ['-c', script], capture_output=True, text=True, env=e, timeout=30)


class Au21BootConfOnce(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.conf = self.d / 'boot.conf'

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def autorun_value(self, content, expr):
        self.conf.write_text(content)
        r = sh(bc_parse_snippet(str(self.conf)) + expr)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.strip()

    def test_ircut_reassert_min_from_the_parsed_value(self):
        line = next(l for l in AUTORUN.read_text(encoding="utf-8").splitlines() if l.startswith('_ira='))
        self.assertEqual(line, '_ira=$BC_IRCUT_REASSERT_MIN')
        expr = line + '\ncase "${_ira:=30}" in \'\'|*[!0-9]*) _ira=30 ;; esac\necho "$_ira"\n'
        for content, want in (('', '30'), ('IRCUT_REASSERT_MIN=15\n', '15'), ('IRCUT_REASSERT_MIN="20"\n', '20'),
                              ('IRCUT_REASSERT_MIN=0\n', '0'), ('IRCUT_REASSERT_MIN=\n', '30'),
                              ('IRCUT_REASSERT_MIN=5\nIRCUT_REASSERT_MIN=45\n', '45'), ('#IRCUT_REASSERT_MIN=5\n', '30')):
            self.assertEqual(self.autorun_value(content, expr), want, content)

    def test_privacy_screen_from_the_parsed_value(self):
        a = AUTORUN.read_text(encoding="utf-8")
        self.assertNotIn("grep -q '^PRIVACY_SCREEN=1'", a)
        self.assertIn('[ "$BC_PRIVACY_SCREEN" = 1 ] && : > /tmp/tc100_privacy', a)
        expr = '[ "$BC_PRIVACY_SCREEN" = 1 ] && echo on || echo off\n'
        for content, want in (('', 'off'), ('PRIVACY_SCREEN=1\n', 'on'), ('PRIVACY_SCREEN=0\n', 'off'),
                              ('A=1\nPRIVACY_SCREEN=1\nB=2\n', 'on')):
            self.assertEqual(self.autorun_value(content, expr), want, content)

    def test_no_sed_rereads_after_the_parse(self):
        a = AUTORUN.read_text(encoding="utf-8")
        tail = a[a.index('SW_BC=1\n'):]
        self.assertNotIn("sed -n 's/^IRCUT_REASSERT_MIN", tail)
        self.assertNotIn('/mnt/config/boot.conf 2>/dev/null | tail', tail)

    def svc(self, script, sw_bc, files=None):
        for name, content in (files or {}).items():
            (self.d / name).write_text(content)
        pre = '. %s/scripts/service-switch.sh\n' % ROOT.as_posix()
        if sw_bc:
            pre += bc_parse_snippet(str(self.conf))
        return sh(pre + script, {'SW_CONF_DIR': str(self.d)}).returncode

    def test_svc_on_uses_the_parsed_boot_conf(self):
        # SW_BC=1: the variable decides, even when the file now says otherwise
        self.conf.write_text('HTTPS=0\nWIFI_RESCUE=0\n')
        self.assertEqual(self.svc('svc_on https-server', False), 1)
        self.assertEqual(self.svc('svc_on https-server', True), 1)
        self.assertEqual(self.svc('BC_HTTPS=1; svc_on https-server', True), 0)
        self.assertEqual(self.svc('BC_HTTPS=1; svc_on https-server', False), 1)      # no SW_BC: the file
        self.assertEqual(self.svc('unset BC_HTTPS; svc_on https-server', True), 1)   # empty BC_: the file (HTTPS=0)
        self.assertEqual(self.svc("BC_HTTPS=\"'0'\"; svc_on https-server", True), 1)  # quotes removed as svc_kv does
        # a key of another file is always read from that file
        self.assertEqual(self.svc('BC_MQTT_ENABLE=1; svc_on mqtt-bridge', True, {'mqtt.conf': 'MQTT_ENABLE=0\n'}), 1)
        self.assertEqual(self.svc('svc_on mqtt-bridge', True, {'mqtt.conf': 'MQTT_ENABLE=1\n'}), 0)

    def test_svc_on_same_answer_with_and_without_the_parse(self):
        names = ('syslog-forward', 'memory-guard', 'wifi-rescue', 'https-server', 'recording', 'whep')
        for content in ('', 'SYSLOG_ENABLE=1\nMEM_GUARD_ENABLE=0\n', 'WIFI_RESCUE=0\nHTTPS="0"\nREC_LOCAL=yes\n',
                        'WIFI_RESCUE=\nHTTPS=1\nHTTPS=0\nWHEP=off\n', 'SYSLOG_ENABLE="1"\nMEM_GUARD_ENABLE=on\n',
                        'HTTPS="0" # off\nWHEP="0" # hand edit\n'):
            self.conf.write_text(content)
            for n in names:
                self.assertEqual(self.svc('svc_on %s' % n, True), self.svc('svc_on %s' % n, False), (content, n))

    def test_autorun_sets_sw_bc_after_the_parse_and_before_svc_on(self):
        a = AUTORUN.read_text(encoding="utf-8")
        self.assertLess(a.index('done < /mnt/config/boot.conf'), a.index('SW_BC=1'))
        self.assertLess(a.index('SW_BC=1'), a.index('svc_on mqtt-bridge'))
        self.assertNotIn('export SW_BC', a)   # never seen by the scripts autorun starts


class Au44IspConfOnce(unittest.TestCase):
    def test_autorun_leaves_the_choice_to_rtsp_launch(self):
        a = AUTORUN.read_text(encoding="utf-8")
        self.assertNotIn('mount -t squashfs', a)
        code = [l for l in a[:a.index('sh $TB/rtsp-launch.sh')].splitlines() if not l.lstrip().startswith('#')]
        self.assertEqual([l for l in code if 'isp.conf' in l or 'ISP_CONF' in l], [])
        self.assertNotIn('BC_SD_FLASH_VENDOR', a)
        self.assertIn('sh $TB/rtsp-launch.sh', a)


@unittest.skipUnless(ASH, 'needs a POSIX shell')
class RtspLaunchIsp(unittest.TestCase):
    def setUp(self):
        self.l = Launcher()
        self.r = self.l.root
        (self.r / 'lib/firmware/anyka/isp.conf').unlink()
        self.l.rtspserver(s0={'codec': '2'})
        st = self.r / 'mnt/v3/install/isp-from-stock.sh'
        st.parent.mkdir(parents=True)
        # stand-in for the flash scan: leaves a mark and writes the file it was asked for
        st.write_text('echo scanned > %s/scan.mark\necho stock > "$1"\n' % self.r.as_posix())

    def tearDown(self):
        self.l.close()

    def put(self, rel, content):
        p = self.r / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content)

    def isp(self):
        self.l.run()
        p = self.r / 'lib/firmware/anyka/isp.conf'
        return p.read_text(encoding="utf-8").strip() if p.exists() else None

    def test_card_copy_before_the_firmware_folder(self):
        self.put('mnt/sd/config/isp_f23_mipi_2lane.conf', 'sd\n')
        self.put('mnt/tc100test/isp_f23_mipi_2lane.conf', 'tb\n')
        self.put('mnt/config/isp.conf', 'generic\n')
        self.assertEqual(self.isp(), 'sd')
        self.assertFalse((self.r / 'scan.mark').exists())

    def test_board_profile_name_first(self):
        self.put('tmp/board.conf', 'ISP_CONF=isp_other.conf\n')
        self.put('mnt/sd/config/isp_other.conf', 'board\n')
        self.put('mnt/config/isp_f23_mipi_2lane.conf', 'f23\n')
        self.assertEqual(self.isp(), 'board')

    def test_vendor_file_first(self):
        self.put('vendor/isp.conf', 'vendor\n')
        self.put('mnt/config/isp_f23_mipi_2lane.conf', 'f23\n')
        self.assertEqual(self.isp(), 'vendor')

    def test_no_flash_scan_in_flash_mode(self):
        self.put('tmp/flashmode', '')
        self.assertIsNone(self.isp())
        self.assertFalse((self.r / 'scan.mark').exists())
        self.assertFalse((self.r / 'tmp/isp-from-stock.tried').exists())

    def test_flash_scan_on_an_sd_trial(self):
        self.assertEqual(self.isp(), 'stock')
        self.assertTrue((self.r / 'scan.mark').exists())


class Au49(unittest.TestCase):
    def test_wifi_stall_watch_not_in_the_flash_image(self):
        self.assertIn('scripts/wifi-stall-watch.sh', excluded())
        self.assertTrue((ROOT / 'scripts/wifi-stall-watch.sh').is_file())     # kept for the SD card package
        users = [str(f.relative_to(ROOT)) for f, t in runtime_files() if 'wifi-stall-watch' in t]
        self.assertEqual(users, [])

    def test_linux66_marker_written_once_at_the_top(self):
        a = AUTORUN.read_text(encoding="utf-8")
        self.assertEqual(a.count(': > /tmp/linux66'), 1)
        self.assertLess(a.index(': > /tmp/linux66'), a.index('wifi-country.sh'))


class Au19UpdateButton(unittest.TestCase):
    """update66.sh: the guards block (button state, restore_guards, trap) run from its own text with stubs"""

    def run_guards(self, status, ps_out, done=''):
        s = text('v3/install/update66.sh')
        i = s.index('CROND_WAS=$(pidof crond)')
        j = s.index('trap restore_guards EXIT\n', i) + len('trap restore_guards EXIT\n')
        d = Path(tempfile.mkdtemp())
        try:
            log = d / 'log'
            stubs = ('pidof() { :; }\ncrond() { :; }\n'
                     'sh() { case "$2" in status) printf "%%s" "$BTN_STATUS" ;; start) echo start >> %s ;; esac; }\n'
                     'ps() { printf "%%s\\n" "$PS_OUT"; }\n' % log.as_posix())
            r = sh(stubs + s[i:j] + 'UPDATE_DONE=%s\nexit 3\n' % done, {'BTN_STATUS': status, 'PS_OUT': ps_out})
            self.assertEqual(r.returncode, 3, r.stderr)     # the trap keeps the exit status
            return log.read_text(encoding="utf-8").split() if log.exists() else []
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_button_back_only_if_it_ran(self):
        self.assertEqual(self.run_guards('123', ''), ['start'])
        self.assertEqual(self.run_guards('', '  77 root  sh /mnt/scripts/button-watch.sh'), ['start'])
        self.assertEqual(self.run_guards('', '  12 root  sh /mnt/scripts/other.sh'), [])
        self.assertEqual(self.run_guards('123', '', done='1'), [])        # the final restart: nothing put back

    def test_same_pattern_as_install_and_restore(self):
        line = "BUTTON_WAS=$(sh /mnt/controlscripts/button-actions status 2>/dev/null)"
        for f in ('v3/install/update66.sh', 'v3/install/install66.sh', 'v3/install/restore-stock.sh'):
            self.assertIn(line, text(f), f)
        u = text('v3/install/update66.sh')
        self.assertLess(u.index(line), u.index('sh /mnt/controlscripts/button-actions stop'))


if __name__ == '__main__':
    unittest.main()
