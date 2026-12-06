#!/usr/bin/env python3
"""Compatibility report of the TC100 family (v3/install/compat-check.sh), its CGI, page, issue form and list.

The script runs on the host with fake inputs (inventory, kernel log, video statistics, sound level, sysfs, mounts),
through its COMPAT_* overrides, against the real hwcheck.sh and board profile.
"""
import os
import re
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'v3/install/compat-check.sh'
KNOWN_UBOOT = 'c6a19f357299f827a1fab03ba42ee5c7'
INV = ('board=Anyka AK3918EV300\nram_kb=45000\nflash_size=8388608\nflash_erase=00001000\nflash_jedec=207017\n'
       'flash_name=xm25qh64a\nwifi_usb=0bda:f179\nwifi_driver=rtl8xxxu\nsensor_id=0xf23\nenv_format=std4\n')
GOOD_DMESG = ('ak39-vi 8000000.video-input: sensor reset pulsed\nak39-vi 8000000.video-input: sensor id 0xf23\n'
              'ak39-vi 8000000.video-input: MIPI 2 lane(s), 768 Mbps, THS-SETTLE 0x89\n')
TS100_DMESG = 'f22_set_power_on\nak39-vi 8000000.video-input: no sensor answered on I2C\npower up: -19\n'
STAT = ('STAT cap 124 enc 124 bytes 200000 enc_ms 3700 snd_ms 180 clients 2 dropped 0 sub_enc 0 sub_bytes 0 rec 0 '
        'pp_ms 2 sub_ms 1 snd_q 0 snd_qdrop 0 snd_thr_ms 0 snd_wait 0 starts 3 pic_fail 0 enc_reopen 0\n')
ALL_YES = ''.join(f'{k}=yes\n' for k in ('blue_led', 'red_led', 'ir_leds', 'ir_cut', 'speaker', 'button', 'mic_live'))


class CompatCheck(unittest.TestCase):
    def setUp(self):
        self.t = Path(tempfile.mkdtemp())
        self.sd = self.t / 'sd'
        (self.sd / 'tc100-3').mkdir(parents=True)
        (self.t / 'net/wlan0').mkdir(parents=True)

    def make(self, dmesg=GOOD_DMESG, isp=True, stat=STAT, wifi='up', sound=True, manual=ALL_YES, uboot=KNOWN_UBOOT,
             card=True, isp_bytes=None):
        w = lambda name, text: (self.t / name).write_text(text)
        w('inv', INV + (f'uboot_md5={uboot}\n' if uboot else ''))
        w('dmesg', dmesg)
        w('rtsp.log', 'free encoder: H.265 1920x1080\n' + (stat or ''))
        w('counters', 'starts=3 pic_fail=0 enc_reopen=0 cap_stall=0 dq_err=0 sub_off=0 exit3=0\n')
        w('wireless', 'Inter-| sta-|   Quality\n face | tus | link level noise\n wlan0: 0000   48.  -52.  -256\n')
        (self.t / 'net/wlan0/operstate').write_text(wifi + '\n')
        if sound:
            w('sound', f'{int(time.time())} -48 x\n')
        if isp:
            (self.t / 'isp.conf').write_bytes(isp_bytes or b'not the vendor file')
        mounts = f'/dev/mmcblk0p1 {self.sd} vfat rw 0 0\n' if card else ''
        w('mounts', mounts)
        (self.sd / 'tc100-3/compat-manual.txt').write_text(manual)

    def run_check(self, **env):
        e = dict(os.environ,
                 COMPAT_INSTALL=str(ROOT / 'v3/install'), COMPAT_BOARDS=str(ROOT / 'v3/board'),
                 COMPAT_INV=str(self.t / 'inv'), COMPAT_SD=str(self.sd), COMPAT_FULLINV=str(self.t / 'none'),
                 COMPAT_RTSPLOG=str(self.t / 'rtsp.log'), COMPAT_COUNTERS=str(self.t / 'counters'),
                 COMPAT_SOUND=str(self.t / 'sound'), COMPAT_ISP=str(self.t / 'isp.conf'),
                 COMPAT_WIRELESS=str(self.t / 'wireless'), COMPAT_NETSYS=str(self.t / 'net'),
                 COMPAT_MOUNTS=str(self.t / 'mounts'), COMPAT_DMESG=str(self.t / 'dmesg'),
                 COMPAT_FLASHMODE=str(self.t / 'noflash'), COMPAT_WAIT='0')
        e.update(env)
        r = subprocess.run(['sh', str(SCRIPT)], env=e, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def status(self, out, name):
        m = re.search(r'^(OK|CHECK|FAIL)\s+' + re.escape(name) + r'\s', out, re.M)
        self.assertIsNotNone(m, f'{name} missing in\n{out}')
        return m.group(1)

    def test_tc100_with_every_answer_yes_is_compatible(self):
        self.make()
        out = self.run_check()
        self.assertIn('verdict=compatible, still to check: tuning', out)   # the fake isp.conf is not the vendor file
        for name in ('board', 'soc', 'sensor', 'video', 'wifi', 'microphone', 'sdcard', 'flash-install', 'blue_led',
                     'ir_cut', 'speaker', 'button'):
            self.assertEqual(self.status(out, name), 'OK', name)
        self.assertIn('id 0xf23, MIPI 2 lane(s), reset pulsed', out)
        self.assertIn('not the file of the tested cameras', out)   # the profile was read (ISP_MD5)
        self.assertIn('124 pictures per 5 s window', out)
        self.assertEqual((self.sd / 'tc100-3/compat-report.txt').read_text(encoding="utf-8"), out)
        self.assertEqual(sorted(p.name for p in (self.sd / 'tc100-3').iterdir()),
                         ['compat-manual.txt', 'compat-report.txt'], 'the write test file was left behind')

    def test_known_tuning_file_makes_it_fully_compatible(self):
        # the board profile carries the md5 of the tested tuning file; a stand-in profile gives it for this content
        boards = self.t / 'boards'
        boards.mkdir()
        prof = (ROOT / 'v3/board/tc100-f23-rtl8188fu.conf').read_text(encoding="utf-8")
        import hashlib
        data = b'tuning of the tested cameras'
        prof = re.sub(r'^ISP_MD5=.*$', 'ISP_MD5=' + hashlib.md5(data).hexdigest(), prof, flags=re.M)
        (boards / 'tc100-f23-rtl8188fu.conf').write_text(prof)
        self.make(isp_bytes=data)
        out = self.run_check(COMPAT_BOARDS=str(boards))
        self.assertIn('verdict=compatible\n', out)
        self.assertEqual(self.status(out, 'tuning'), 'OK')

    def test_ts100_before_the_fixes_is_not_compatible_yet(self):
        self.make(dmesg=TS100_DMESG, isp=False, stat='', manual='')
        out = self.run_check()
        self.assertRegex(out, r'verdict=not compatible yet: sensor, tuning, video')
        self.assertIn('no sensor answered on I2C (reset pin?', out)
        self.assertIn('no sensor tuning file: no picture', out)
        self.assertEqual(self.status(out, 'blue_led'), 'CHECK')

    def test_answers_none_no_and_missing(self):
        self.make(manual='blue_led=none\nred_led=none\nir_leds=no\n')
        out = self.run_check()
        self.assertEqual(self.status(out, 'blue_led'), 'OK')
        self.assertIn('blue LED: this camera has none', out)
        self.assertEqual(self.status(out, 'ir_leds'), 'FAIL')
        self.assertEqual(self.status(out, 'speaker'), 'CHECK')
        self.assertIn('verdict=not compatible yet: ir_leds', out)

    def test_unknown_uboot_is_sd_trial_only(self):
        self.make(uboot='0123456789abcdef0123456789abcdef')
        out = self.run_check()
        self.assertEqual(self.status(out, 'flash-install'), 'CHECK')
        self.assertIn('not in known-stock.txt: SD trial only', out)

    def test_other_sensor_id_fails_against_the_profile(self):
        self.make(dmesg=GOOD_DMESG.replace('0xf23', '0x2235'))
        out = self.run_check()
        self.assertEqual(self.status(out, 'sensor'), 'FAIL')
        self.assertIn('the profile expects 0xf23', out)

    def test_low_frame_rate_and_no_wifi_link(self):
        self.make(stat=STAT.replace('cap 124', 'cap 58'), wifi='down')
        out = self.run_check()
        self.assertEqual(self.status(out, 'video'), 'CHECK')
        self.assertEqual(self.status(out, 'wifi'), 'CHECK')

    def test_no_card_writes_to_tmp_side(self):
        self.make(card=False)
        out_file = self.t / 'report.txt'
        out = self.run_check(COMPAT_OUT=str(out_file), COMPAT_MANUAL=str(self.t / 'manual'))
        self.assertEqual(self.status(out, 'sdcard'), 'CHECK')
        self.assertTrue(out_file.exists())

    def test_nothing_personal(self):
        self.make()
        out = self.run_check()
        self.assertNotRegex(out, r'\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b')
        self.assertNotRegex(out, r'([0-9a-f]{2}:){5}[0-9a-f]{2}')
        self.assertNotIn('ssid', out.lower())


class Wiring(unittest.TestCase):
    def read(self, p):
        return (ROOT / p).read_text(encoding='utf-8')

    def test_script_writes_nothing_but_the_card_report(self):
        code = '\n'.join(l for l in SCRIPT.read_text(encoding="utf-8").splitlines() if not l.lstrip().startswith('#'))
        for bad in ('flashw', 'flash_erase', 'envtool', '/dev/mtd', 'setconf', 'devmem', '/dev/mem'):
            self.assertNotIn(bad, code)

    def test_trial_runs_it_and_appends_it(self):
        a = self.read('v3/autorun-linux66.sh')
        i = a.index('# 12g.')
        block = a[i:a.index('bt step_13', i)]
        self.assertIn('if [ ! -f /tmp/flashmode ]; then', block)
        self.assertIn('sh /mnt/v3/install/compat-check.sh --quiet', block)
        self.assertIn('## Compatibility report (tc100-3/compat-report.txt)', block)

    def test_cgi_guards_and_whitelists(self):
        c = self.read('www/cgi-bin/compat.cgi')
        self.assertIn('save|run) mutation_guard ;;', c)
        self.assertIn('for k in blue_led red_led ir_leds ir_cut speaker button mic_live; do', c)
        self.assertIn('case "$v" in yes|no|none|skip) echo "$k=$v" ;; esac', c)
        self.assertTrue(os.access(ROOT / 'www/cgi-bin/compat.cgi', os.X_OK))

    def test_page_steps_and_translations(self):
        h = self.read('www/hardware.html')
        for needle in ('id="compat_start"', "cgi-bin/compat.cgi?cmd=run", "cgi-bin/compat.cgi?cmd=save&",
                       "issues/new?template=hardware-compat.yml"):
            self.assertIn(needle, h)
        keys = re.findall(r"\{ key: '([a-z_]+)'", h)
        self.assertEqual(keys, ['blue_led', 'red_led', 'ir_leds', 'ir_cut', 'speaker', 'button', 'mic_live'])
        fr = self.read('www/i18n/fr.js')
        for s in ('"Compatibility check"', '"Start the guided check"', '"This camera has none"', '"Yes, it works"'):
            self.assertIn(s + ':', fr)

    def test_issue_form_and_public_list(self):
        f = self.read('.github/ISSUE_TEMPLATE/hardware-compat.yml')
        self.assertIn('name: Hardware compatibility report', f)
        self.assertIn('id: report', f)
        self.assertIn('Hardware -> Compatibility check', f)
        d = self.read('docs/compatibility.md')
        for model in ('TECKIN TC100 (vendor firmware V1.1.41)', 'TECKIN TS100 (issue #18)', 'issue #17'):
            self.assertIn(model, d)

    def test_profile_carries_the_tuning_md5(self):
        self.assertIn('\nISP_MD5=926b0a2ab209074a9c8f1c6f44c74946\n', self.read('v3/board/tc100-f23-rtl8188fu.conf'))


if __name__ == '__main__':
    unittest.main()
