"""Roadmap 3.5.0 R3: standalone go2rtc.yaml and Scrypted (HomeKit Secure Video) sheet in Diagnostics.

state.cgi print_go2rtc_yaml / print_scrypted_cfg are run for given values; the password never appears.
"""
from pathlib import Path
import re
import shutil
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
SHELL = ['busybox', 'ash'] if shutil.which('busybox') else ['sh']


def text(path):
    return (ROOT / path).read_text(encoding='utf-8')


def function(name):
    m = re.search(r'^' + re.escape(name) + r'\(\)\s*\{.*?^}', text('scripts/state.d/streams-cfg.sh'), re.M | re.S)
    assert m, name
    return m.group(0)


BASE = dict(sy_slug='ipcam', sy_host='IPCAM', sy_user='admin', sy_redact=0, sy_sub=1, primary_ip='192.168.1.50',
            rtsp_port=554, sy_talk=1, sy_onvif=1, sy_onvif_port=8081, width0=1920, height0=1080, fps0=15,
            codec0_name='H265', width1=640, height1=360, fps1=15, codec1_name='H264')


def run(fn, **kw):
    v = dict(BASE, **kw)
    code = ''.join('%s=%s\n' % (k, "'%s'" % x) for k, x in v.items()) + function(fn) + '\n' + fn + '\n'
    r = subprocess.run(SHELL + ['-c', code], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r.stdout


class Go2rtc(unittest.TestCase):
    def test_main_sub_and_talk(self):
        o = run('print_go2rtc_yaml')
        self.assertIn('  ipcam:\n', o)
        self.assertIn('    - rtsp://admin:${CAMERA_RTSP_PASSWORD}@192.168.1.50:554/video0_unicast\n', o)
        self.assertIn('  ipcam_sub:\n    - rtsp://admin:${CAMERA_RTSP_PASSWORD}@192.168.1.50:554/video1_unicast#backchannel=0\n', o)

    def test_no_talk_no_sub_redacted(self):
        o = run('print_go2rtc_yaml', sy_talk=0, sy_sub=0, sy_redact=1)
        self.assertIn('video0_unicast#backchannel=0', o)
        self.assertNotIn('_sub', o.split('streams:')[1])
        self.assertIn('rtsp://USERNAME:', o)
        self.assertNotIn('admin', o)


class Scrypted(unittest.TestCase):
    def test_h265_main_points_to_the_sub_stream(self):
        o = run('print_scrypted_cfg')
        self.assertIn('rtsp://admin:PASSWORD@192.168.1.50:554/video0_unicast', o)
        self.assertIn('rtsp://admin:PASSWORD@192.168.1.50:554/video1_unicast', o)
        self.assertIn('IP address:  192.168.1.50:8081', o)
        self.assertIn('Rebroadcast', o)
        self.assertIn('The main stream is H265: use the H.264 sub stream', o)

    def test_h264_both_and_onvif_off_and_no_sub(self):
        o = run('print_scrypted_cfg', codec0_name='H264', sy_onvif=0, sy_sub=0)
        self.assertIn('Both streams are H.264', o)
        self.assertIn('ONVIF is off', o)
        self.assertIn('Sub stream:  none', o)

    def test_sub_h265_warning_and_redaction(self):
        o = run('print_scrypted_cfg', codec1_name='H265', sy_redact=1)
        self.assertIn('set its codec to H.264', o)
        self.assertIn('rtsp://USERNAME:PASSWORD@', o)
        self.assertNotIn('admin', o)


class Wiring(unittest.TestCase):
    def test_cgi_reads_no_password_and_page_shows_it(self):
        s = text('scripts/state.d/streams-cfg.sh')
        block = s[s.index('  go2rtcyaml|scryptedcfg)'):s.index('    ;;', s.index('  go2rtcyaml|scryptedcfg)'))]
        self.assertNotIn('USERPASSWORD', block)
        self.assertNotIn('$(read_conf_value', block)
        self.assertNotIn('USERPASSWORD', function('print_scrypted_cfg') + function('print_go2rtc_yaml'))
        h = text('www/diagnostics.html')
        for needle in ('cmd=go2rtcyaml&redact=1', 'cmd=scryptedcfg&redact=1', 'id="copy_scrypted"', 'id="copy_go2rtc"'):
            self.assertIn(needle, h)


if __name__ == '__main__':
    unittest.main()
