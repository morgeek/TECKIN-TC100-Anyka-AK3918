"""[qrwifi-3.5] Wi-Fi by QR code (roadmap 3.5.0 R3, docs/linux-port/upgrade-3.5/qr-wifi.md): scripts/qr-wifi.sh, its hooks
and the tc100_rtsp dump.

scripts/qr-wifi.sh runs under busybox ash (as on the camera) when busybox is installed, else sh, with stubs for the
decoder (tc100-qrscan), wifi-apply, the link check, logger, the speaker, notify.sh and the MQTT bridge; the real
scripts/wifi-txt.sh writes the settings. Checked: a code is applied as the web page does and kept when the link comes,
rolled back byte for byte (or removed again) when it does not, a refused code changes nothing, the notification only
when a working network was replaced, the gates (QR_WIFI=0, update, safe mode, a configured network at boot), the
privilege drop option, and that the password never reaches a log, a notification, an argument or the private directory
after the window. Made-up networks only.
"""
from pathlib import Path
import os
import shutil
import stat
import subprocess
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts/qr-wifi.sh'
SHELL = ['busybox', 'sh'] if shutil.which('busybox') else ['sh']
SECRET = 'not-a-real-secret-123'
OLD = 'ctrl_interface=/var/run/wpa_supplicant\nnetwork={\n\tssid="old-test-net"\n\tscan_ssid=1\n\tkey_mgmt=WPA-PSK\n\tpsk="old-made-up-pass"\n\tpriority=2\n}\n'


def text(p):
    return (ROOT / p).read_text(encoding='utf-8')


class QrWifiScript(unittest.TestCase):
    def setUp(self):
        self.t = Path(tempfile.mkdtemp())
        t = self.t
        (t / 'config').mkdir()
        (t / 'leds/blue_led').mkdir(parents=True)
        (t / 'leds/blue_led/brightness').write_text('0\n')
        (t / 'sounds').mkdir()
        for s in ('listen', 'ok', 'fail'):
            (t / 'sounds' / ('qr-%s.alaw' % s)).write_bytes(b'\xd5' * 16)
        self.calls = t / 'calls'
        self.stub('scan', '#!/bin/sh\necho "scan $*" >> "$OUT/calls"\nf=$(cat)\n'
                  'case "$f" in\n'
                  '  OK*) printf "SSID=qr-test-net\\nPASSWORD=%s\\n" "$SECRET"; echo ok >&2; exit 0 ;;\n'
                  '  OPEN*) echo "refused: open network (no password) refused" >&2; exit 4 ;;\n'
                  '  URL*) echo not-wifi >&2; exit 3 ;;\n'
                  '  *) echo none >&2; exit 2 ;;\nesac\n')
        # wifi-apply: records its signal mask (SigIgn) and, like the real one, makes the running copy from the settings
        self.stub('wifi-apply', '#!/bin/sh\necho "wifi-apply $* sigign=$(sed -n \'s/^SigIgn:[[:space:]]*//p\' /proc/$$/status)" >> "$OUT/calls"\n'
                  '[ "$1" = 2 ] && [ -f "$OUT/websave" ] && echo "# another save" >> "$QR_WPA_CONF"\n'
                  '[ -f "$QR_WPA_CONF" ] && cp "$QR_WPA_CONF" "$QR_ETC_WPA"\nexit 0\n')
        self.stub('rescue', '#!/bin/sh\necho "rescue $*" >> "$OUT/calls"\n')
        self.stub('link', '#!/bin/sh\n[ -f "$OUT/link-up" ]\n')
        self.stub('logger', '#!/bin/sh\necho "$*" >> "$OUT/log"\n')
        self.stub('speaker', '#!/bin/sh\necho "speaker $*" >> "$OUT/calls"\n')
        self.stub('notify', '#!/bin/sh\necho "notify $*" >> "$OUT/calls"\n')
        self.stub('mqtt', '#!/bin/sh\necho "mqtt $*" >> "$OUT/calls"\n')
        self.stub('sta-stop', '#!/bin/sh\necho "sta-stop" >> "$OUT/calls"\n')
        (t / 'secret-modes.sh').write_text('privdrop_opt() { printf "%s" "-D 1002:1002"; }\n')
        (t / 'config/boot.conf').write_text('QR_WIFI=1\n')
        self.env = dict(os.environ, OUT=str(t), SECRET=SECRET,
                        QR_BOOT_CONF=str(t / 'config/boot.conf'), QR_WPA_CONF=str(t / 'config/wpa_supplicant.conf'),
                        QR_ETC_WPA=str(t / 'etc-wpa.conf'), QR_ANYKA_INI=str(t / 'none.ini'), QR_DIR=str(t / 'qr-scan'),
                        QR_FLAG=str(t / 'qr_scan'), QR_LUMA=str(t / 'qr-luma.y'), QR_WIFI_TXT=str(ROOT / 'scripts/wifi-txt.sh'),
                        QR_WIFI_APPLY=str(t / 'wifi-apply'), QR_SECRET_MODES=str(t / 'secret-modes.sh'),
                        QR_SPEAKER=str(t / 'speaker'), QR_SOUNDS=str(t / 'sounds'), QR_NOTIFY=str(t / 'notify'),
                        QR_MQTT=str(t / 'mqtt'), QR_LEDS=str(t / 'leds'), QR_SCAN_BIN=str(t / 'scan'),
                        QR_LINK_CMD=str(t / 'link'), QR_LOGGER=str(t / 'logger'), QR_STA_STOP_CMD=str(t / 'sta-stop'),
                        QR_UPDATE_FLAG=str(t / 'update66.running'), QR_SAFEMODE=str(t / 'safemode'),
                        QR_RESCUE=str(t / 'rescue'), QR_WR_RUN=str(t / 'wifi-rescue'), QR_CFG_LOCK=str(ROOT / 'scripts/cfg-lock.sh'),
                        CFG_LOCK_DIR=str(t), CFG_LOCK_WAIT='1',
                        QR_TRY_S='2', QR_POLL_S='1', QR_FRAME_S='0.2', QR_BOOT_WINDOW_S='1', QR_BOOT_DELAYS='0 0 0')

    def tearDown(self):
        shutil.rmtree(self.t, ignore_errors=True)

    def stub(self, name, body):
        p = self.t / name
        p.write_text(body)
        p.chmod(0o755)

    def frame(self, content):
        (self.t / 'qr-luma.y').write_text(content)

    def run_sh(self, *args, timeout=60):
        return subprocess.run(SHELL + [str(SCRIPT), *args], env=self.env, capture_output=True, text=True, timeout=timeout)

    def read(self, name):
        p = self.t / name
        return p.read_text() if p.exists() else ''

    def assert_no_secret_left(self):
        for name in ('log', 'calls'):
            self.assertNotIn(SECRET, self.read(name), name)
        self.assertFalse((self.t / 'qr-scan').exists())            # the private directory is gone
        self.assertFalse((self.t / 'qr_scan').exists())            # the flag of tc100_rtsp too
        self.assertFalse((self.t / 'qr-luma.y').exists())

    def test_code_applied_and_kept_with_notification(self):
        wpa = self.t / 'config/wpa_supplicant.conf'
        wpa.write_text(OLD)
        wpa.chmod(0o600)
        (self.t / 'link-up').touch()
        self.frame('OK')
        r = self.run_sh('run', '5', 'button', '1')
        self.assertEqual(r.returncode, 0, r.stderr + self.read('log'))
        conf = wpa.read_text()
        self.assertIn('ssid="qr-test-net"', conf)
        self.assertIn('psk="%s"' % SECRET, conf)                   # in the 0600 settings file only
        self.assertIn('ssid="old-test-net"', conf)                 # the old network kept as a fallback
        self.assertEqual(stat.S_IMODE(wpa.stat().st_mode), 0o600)
        calls = self.read('calls')
        self.assertIn('scan -D 1002:1002', calls)                  # PRIVDROP: the decoder as tc100net
        self.assertIn('wifi-apply 2', calls)
        self.assertNotIn('wifi-apply 0', calls)
        mask = int(calls.split('wifi-apply 2 sigign=')[1].split()[0], 16)
        self.assertEqual(mask & 0x4001, 0, 'wifi-apply must not inherit an ignored TERM / HUP')
        self.assertIn('notify wifi_qr', calls)
        self.assertIn('"qr-test-net"', calls)
        self.assertIn('mqtt publish event {"type":"wifi_qr","ssid":"qr-test-net"', calls)
        self.assertIn('qr-ok.alaw', calls)
        log = self.read('log')
        self.assertIn('QR Wi-Fi applied: network "qr-test-net"', log)
        self.assertEqual(self.read('leds/blue_led/brightness').strip(), '0')   # the LED as it was
        self.assert_no_secret_left()

    def test_no_notification_when_nothing_worked_before(self):
        (self.t / 'link-up').touch()
        self.frame('OK')
        r = self.run_sh('run', '5', 'boot', '0')
        self.assertEqual(r.returncode, 0, self.read('log'))
        self.assertNotIn('notify', self.read('calls'))
        self.assertNotIn('mqtt', self.read('calls'))
        self.assert_no_secret_left()

    def test_rollback_restores_the_previous_file_byte_for_byte(self):
        wpa = self.t / 'config/wpa_supplicant.conf'
        before = OLD.encode() + b'# a comment kept as is \t\n'
        wpa.write_bytes(before)
        wpa.chmod(0o600)
        (self.t / 'etc-wpa.conf').write_bytes(before)
        self.frame('OK')                                           # no link-up file: the network never connects
        r = self.run_sh('run', '3', 'button', '1')
        self.assertEqual(r.returncode, 1)
        self.assertEqual(wpa.read_bytes(), before)
        self.assertEqual((self.t / 'etc-wpa.conf').read_bytes(), before)
        self.assertEqual(stat.S_IMODE(wpa.stat().st_mode), 0o600)
        calls = self.read('calls')
        self.assertLess(calls.index('wifi-apply 2'), calls.index('wifi-apply 0'))
        self.assertNotIn('notify', calls)
        self.assertIn('qr-fail.alaw', calls)
        self.assertIn('previous settings restored', self.read('log'))
        self.assert_no_secret_left()

    def test_rollback_without_previous_settings_removes_the_file(self):
        self.frame('OK')
        r = self.run_sh('run', '3', 'boot', '0')
        self.assertEqual(r.returncode, 1)
        self.assertFalse((self.t / 'config/wpa_supplicant.conf').exists())   # the boot window can open again
        self.assertFalse((self.t / 'etc-wpa.conf').exists())                 # the running copy too (wifi-apply made it)
        self.assertIn('sta-stop', self.read('calls'))
        self.assert_no_secret_left()

    def test_failed_boot_window_keeps_the_later_windows(self):
        """review 1: a rollback on an unconfigured camera leaves no ssid= in /etc either: the next boot windows open"""
        self.frame('OK')
        r = self.run_sh('boot', timeout=90)
        self.assertEqual(r.returncode, 0)
        self.assertIn('previous settings restored', self.read('log'))
        self.assertEqual(self.read('log').count('QR window open for 1 s (boot)'), 3)
        self.assertFalse((self.t / 'etc-wpa.conf').exists())
        self.assert_no_secret_left()

    def test_rollback_brings_the_rescue_access_point_back(self):
        """review 2: the press opened the access point, wifi-apply ended it: after a rollback it comes back for the rest
        of its period (reason qr-rollback: no new QR window), and the station is not restarted in between"""
        wr = self.t / 'wifi-rescue'
        wr.mkdir()
        (wr / 'hostapd.pid').write_text('%d\n' % os.getpid())   # a live pid: the access point is up
        until = int(time.time()) + 600
        (wr / 'manual_until').write_text('%d\n' % until)
        (wr / 'since').write_text('%d\n' % (until - 900))
        (self.t / 'config/wpa_supplicant.conf').write_text(OLD)
        self.frame('OK')
        r = self.run_sh('run', '3', 'button', '1')
        self.assertEqual(r.returncode, 1)
        calls = self.read('calls')
        self.assertIn('rescue start-ap qr-rollback', calls)
        self.assertNotIn('wifi-apply 0', calls)
        self.assertEqual((wr / 'manual_until').read_text().strip(), str(until))
        self.assertEqual((wr / 'since').read_text().strip(), str(until - 900))
        self.assertEqual((self.t / 'config/wpa_supplicant.conf').read_text(), OLD)
        self.assert_no_secret_left()

    def test_rollback_skipped_when_another_save_changed_the_file(self):
        """review 3: a web save between the apply and the rollback is not overwritten"""
        (self.t / 'config/wpa_supplicant.conf').write_text(OLD)
        (self.t / 'websave').touch()
        self.frame('OK')
        r = self.run_sh('run', '3', 'button', '1')
        self.assertEqual(r.returncode, 1)
        conf = (self.t / 'config/wpa_supplicant.conf').read_text()
        self.assertIn('# another save', conf)
        self.assertIn('changed meanwhile', self.read('log'))

    def test_settings_lock_busy_means_not_applied(self):
        """review 3: the apply takes the lock of scripts/cfg-lock.sh; held by another writer = nothing written"""
        (self.t / 'config/wpa_supplicant.conf').write_text(OLD)
        lk = self.t / 'cfglock.wpa_supplicant.conf'
        lk.mkdir()
        (lk / 'pid').write_text('%d\n' % os.getpid())
        with open('/proc/uptime') as f:
            (lk / 'ts').write_text('%d\n' % float(f.read().split()[0]))
        self.frame('OK')
        r = self.run_sh('run', '2', 'button', '1')
        self.assertEqual(r.returncode, 1)
        self.assertEqual((self.t / 'config/wpa_supplicant.conf').read_text(), OLD)
        self.assertIn('settings busy', self.read('log'))
        self.assertNotIn('wifi-apply', self.read('calls'))
        self.assertTrue(lk.is_dir())                              # someone else's lock is left alone

    def test_directory_without_pid_is_held_for_a_few_seconds(self):
        """review 3: another start between its mkdir and its pid write is not taken over"""
        d = self.t / 'qr-scan'
        d.mkdir()
        r = self.run_sh('run', '1', 'button', '0')
        self.assertEqual(r.returncode, 1)
        self.assertNotIn('QR window open', self.read('log'))
        old = time.time() - 30
        os.utime(d, (old, old))                                   # a leftover of a killed start: taken over
        r = self.run_sh('run', '1', 'button', '0')
        self.assertIn('QR window open', self.read('log'))

    def test_refused_and_other_codes_change_nothing(self):
        wpa = self.t / 'config/wpa_supplicant.conf'
        wpa.write_text(OLD)
        for content, logged in (('OPEN', 'QR code refused: open network (no password) refused'), ('URL', None), ('NONE', None)):
            with self.subTest(content):
                self.frame(content)
                r = self.run_sh('run', '1', 'button', '1')
                self.assertEqual(r.returncode, 1)
                self.assertEqual(wpa.read_text(), OLD)
                if logged:
                    self.assertIn(logged, self.read('log'))
                    self.assertIn('qr-fail.alaw', self.read('calls'))
                self.assertNotIn('wifi-apply', self.read('calls'))
                self.assert_no_secret_left()

    def test_gates(self):
        (self.t / 'config/boot.conf').write_text('QR_WIFI=0\n')
        self.assertEqual(self.run_sh('run', '1', 'button', '0').returncode, 3)
        self.assertEqual(self.run_sh('open', '1', 'button', '0').returncode, 3)
        (self.t / 'config/boot.conf').write_text('QR_WIFI=1\n')
        for flag in ('update66.running', 'safemode'):
            with self.subTest(flag):
                (self.t / flag).touch()
                self.assertEqual(self.run_sh('run', '1', 'button', '0').returncode, 3)
                (self.t / flag).unlink()
        self.assertFalse((self.t / 'qr_scan').exists())
        self.assertNotIn('scan', self.read('calls'))

    def test_boot_never_opens_with_a_configured_network(self):
        for f in ('config/wpa_supplicant.conf', 'etc-wpa.conf'):
            with self.subTest(f):
                (self.t / f).write_text(OLD)
                r = self.run_sh('boot', timeout=10)
                self.assertEqual(r.returncode, 0)
                self.assertNotIn('QR window open', self.read('log'))
                (self.t / f).unlink()

    def test_boot_opens_three_windows_at_most_on_an_unconfigured_camera(self):
        self.frame('NONE')
        r = self.run_sh('boot', timeout=60)
        self.assertEqual(r.returncode, 0)
        self.assertEqual(self.read('log').count('QR window open for 1 s (boot)'), 3)
        self.assert_no_secret_left()

    def test_boot_stops_once_configured(self):
        (self.t / 'link-up').touch()
        self.frame('OK')
        r = self.run_sh('boot', timeout=60)
        self.assertEqual(r.returncode, 0)
        self.assertEqual(self.read('log').count('QR window open'), 1)
        self.assertTrue((self.t / 'config/wpa_supplicant.conf').exists())

    def test_close_ends_an_open_window(self):
        p = subprocess.Popen(SHELL + [str(SCRIPT), 'run', '30', 'button', '0'], env=self.env,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for _ in range(50):
                if (self.t / 'qr-scan/pid').exists():
                    break
                time.sleep(0.1)
            self.assertEqual(self.run_sh('status').stdout.strip(), 'window=1')
            self.assertTrue((self.t / 'qr_scan').exists())
            self.run_sh('close')
            p.wait(timeout=10)
        finally:
            p.kill()
        self.assertEqual(self.run_sh('status').stdout.strip(), 'window=0')
        self.assert_no_secret_left()


class QrWifiWiring(unittest.TestCase):
    def test_script_never_handles_the_password_itself(self):
        s = text('scripts/qr-wifi.sh')
        self.assertNotIn('PASSWORD', s.split('\n# Feedback')[1])  # only the decoder and wifi-txt.sh read it
        self.assertNotIn('set -x', s)
        self.assertIn('umask 077; exec nice -n 19 "$SCAN" $_pd < "$DIR/frame.y" > "$DIR/wifi.txt"', s)
        self.assertIn('sh "$WIFI_TXT" apply "$DIR/wifi.txt" "$WPA" "$ANYKA_INI"', s)
        self.assertIn('trap \'\' TERM INT HUP', s)

    def test_rescue_button_opens_the_window(self):
        s = text('scripts/wifi-rescue.sh')
        i = s.index('start-ap)\n')
        hook = s[i:s.index('wr_start_ap "${2:-manual}" ;;', i)]
        self.assertIn('[ "${2:-manual}" != manual ]', hook)        # the button, not a shell test of the access point
        self.assertIn('sh "$_wr_qr" open 60 button "$_wr_up"', hook)
        self.assertLess(hook.index('exit 3'), hook.index('open 60 button'))   # WIFI_RESCUE=1 still needed
        self.assertIn('case "${2:-manual}" in manual|qr-*) _wr_qr= ;; esac', hook)   # no window for qr-rollback
        # button-watch.sh and supervisord are untouched: they still only call wifi-rescue.sh start-ap
        self.assertNotIn('qr-wifi', text('scripts/button-watch.sh') + text('src/supervisord/supervisord.c'))

    def test_boot_hook(self):
        a = text('v3/autorun-linux66.sh')
        self.assertIn('if [ "$SAFE" != 1 ] && [ -f /mnt/scripts/qr-wifi.sh ]; then\n  ( sh /mnt/scripts/qr-wifi.sh boot', a)
        self.assertLess(a.index('SAFE=0; if [ -f /tmp/safemode ]'), a.index('qr-wifi.sh boot'))

    def test_single_switch_in_boot_conf(self):
        d = text('config/boot.conf.dist')
        self.assertEqual(d.count('\nQR_WIFI='), 1)
        self.assertIn('\nQR_WIFI=1\n', d)
        for f in ('config/mqtt.conf.dist', 'config/rtsp.env.dist'):
            if (ROOT / f).exists():
                self.assertNotIn('QR_WIFI', text(f))

    def test_notify_sends_wifi_qr_without_a_picture(self):
        n = text('scripts/notify.sh')
        self.assertIn('case " $NOTIFY_EVENTS wifi_qr " in', n)
        self.assertIn('[ "$event_type" = wifi_qr ] && NOTIFY_ATTACH_SNAPSHOT=0 && snapshot_path=""', n)
        self.assertIn('[ "$event_type" = wifi_qr ] && _burst=0', n)

    def test_sounds_and_image(self):
        for s in ('listen', 'ok', 'fail'):
            p = ROOT / 'sounds' / ('qr-%s.pcm' % s)
            self.assertTrue(p.is_file() and 0 < p.stat().st_size <= 8000, s)
        self.assertIn('tc100-qrscan', text('v3/build-stack.sh'))

    def test_rtsp_dump_is_gated_by_the_flag(self):
        """the dump of tc100_rtsp: only while /tmp/qr_scan exists (checked with the other flags every 0.25 s), once a
        second, from the sub picture before the clock and the privacy mask, 0600, write then rename"""
        c = text('src/tc100rtsp/tc100_rtsp.c')
        chk = c[c.index('if (tn - t_fchk >= 0.25) {'):]
        chk = chk[:chk.index('int d_luma')]
        self.assertIn('qr = !access("/tmp/qr_scan", F_OK); if (qr_was && !qr) unlink("/tmp/qr-luma.y");', chk)
        self.assertIn('int d_qr = qr && tn - t_qr >= 1.0;', c)
        self.assertIn('int sub_made = S[1].active || d_str || thumb_due || d_qr;', c)
        blk = c[c.index('if (sub_made) {\n\t\t\t\tdirty_reset();'):]
        blk = blk[:blk.index('t_pp1 = now_s();')]
        self.assertLess(blk.index('if (d_qr) { t_qr = tn; qr_dump(sp, (size_t)SW * SH); }'), blk.index('post_overlay(sp'))
        self.assertLess(blk.index('qr_dump('), blk.index('priv_black(sp'))
        self.assertEqual(c.count('qr_dump('), 2)                  # the function and its one call
        fn = c[c.index('static void qr_dump('):]
        fn = fn[:fn.index('\n}\n')]
        self.assertIn('O_NOFOLLOW', fn)
        self.assertIn('0600', fn)
        self.assertIn('rename("/tmp/qr-luma.y.new", "/tmp/qr-luma.y")', fn)


if __name__ == '__main__':
    unittest.main()


class WebWifiSaveLock(unittest.TestCase):
    """[followups-3.5] the web page's Wi-Fi save (scripts/action.d/network.sh wifi_set_config) takes the lock of
    wpa_supplicant.conf that scripts/qr-wifi.sh takes: busy = a clear error to the page and nothing written"""

    def run_action(self, hold):
        t = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, t, True)
        src = text('scripts/action.d/network.sh')
        a = src.index('    wifi_set_config)')
        b = src.index('    ;;', src.index('WiFi configuration updated')) + len('    ;;')
        block = src[a:b].replace('/mnt/scripts/wifi-txt.sh', str(t / 'wifi-txt.sh')).replace('/etc/jffs2/anyka_cfg.ini', str(t / 'none.ini'))
        block = block.replace('/mnt/v3/linux66-sd/wifi-apply', str(t / 'absent')).replace('/tmp/wifi-set', str(t / 'wifi-set'))
        (t / 'wifi-txt.sh').write_text('#!/bin/sh\necho applied >> "$OUT/calls"\ncp "$2" "$OUT/seen"; echo "# web" >> "$3"\n')
        wpa = t / 'wpa_supplicant.conf'
        wpa.write_text(OLD)
        if hold:
            lk = t / 'cfglock.wpa_supplicant.conf'
            lk.mkdir()
            (lk / 'pid').write_text('%d\n' % os.getpid())
            with open('/proc/uptime') as f:
                (lk / 'ts').write_text('%d\n' % float(f.read().split()[0]))
        code = ('. "$LIB"\njson_body_err() { echo "ERR $1"; }\njson_body_ok() { echo "OK"; }\n'
                'WIFI_CONFIG_PATH="$WPA"\nF_ssid=web-net\nF_psk=made-up-pass-1\ncase wifi_set_config in\n' + block + '\n  esac\n'
                '[ -d "$CFG_LOCK_DIR/cfglock.wpa_supplicant.conf" ] && echo LOCKDIR\n')
        env = dict(os.environ, OUT=str(t), LIB=str(ROOT / 'scripts/cfg-lock.sh'), WPA=str(wpa), CFG_LOCK_DIR=str(t), CFG_LOCK_WAIT='1')
        r = subprocess.run(SHELL + ['-c', code], env=env, capture_output=True, text=True, timeout=30)
        calls = (t / 'calls').read_text() if (t / 'calls').exists() else ''
        self.lock_left = (t / 'cfglock.wpa_supplicant.conf').is_dir()
        return r, wpa.read_text(), calls

    def test_free_lock_saves_and_releases(self):
        r, wpa, calls = self.run_action(False)
        self.assertIn('OK', r.stdout, r.stderr)
        self.assertIn('applied', calls)
        self.assertIn('# web', wpa)
        self.assertFalse(self.lock_left)                           # released

    def test_busy_lock_reports_and_writes_nothing(self):
        r, wpa, calls = self.run_action(True)
        self.assertIn('ERR CONFIG_BUSY', r.stdout, r.stderr)
        self.assertEqual(wpa, OLD)
        self.assertEqual(calls, '')
        self.assertTrue(self.lock_left)                            # the other holder's lock is left alone

    def test_wizard_takes_the_same_lock(self):
        w = text('www/cgi-bin/wizard.cgi')
        self.assertIn('cfg_lock "$WIFI_CONF"', w)
        self.assertIn('cfg_unlock "$WIFI_CONF"', w)
