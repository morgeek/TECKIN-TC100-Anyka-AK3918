"""3.5.1: scripts/health-facts.sh, the Health tab (www/cgi-bin/healthinfo.cgi) and its Home Assistant sensors."""
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SH = ['busybox', 'sh'] if shutil.which('busybox') else ['sh']


class Health(unittest.TestCase):
    def setUp(self):
        self.d = d = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, d, True)
        (d / 'log').mkdir(); (d / 'flash').write_text('')
        (d / 'wpa_cli').write_text('#!/bin/sh\ncat %s/status\n' % d); (d / 'wpa_cli').chmod(0o755)
        self.status('backup net')
        (d / 'wpa.conf').write_text('network={\n\tssid="main"\n\tpriority=2\n}\nnetwork={\n\tssid="backup net"\n\tpriority=1\n}\n')
        (d / 'cfg').write_text('state=ok\nmsg=saved to cfga (seq 7, 23400 bytes)\nts=1\n')
        (d / 'log/events.log').write_text('Dec 23 01:00:00 net-guard: network back after 60 s\n')
        (d / 'messages').write_text('Dec 24 06:49:48 cam user.notice tc100-event: net-guard: network back after 1680 s\n')
        (d / 'persist').write_text('echo "9000 36000"\n')
        self.env = dict(os.environ, HF_OUT=str(d / 'health-facts'), HF_WPA_CONF=str(d / 'wpa.conf'), HF_CFG_STATUS=str(d / 'cfg'),
                        HF_EVENTS=str(d / 'log/events.log'), HF_LOGS='%s/none %s/messages' % (d, d), HF_WPA_CLI=str(d / 'wpa_cli'),
                        HF_FLASHMODE=str(d / 'flash'), HF_CFG_PERSIST=str(d / 'persist'), HI_TMP=str(d),
                        HI_FACTS=str(ROOT / 'scripts/health-facts.sh'))

    def status(self, ssid): (self.d / 'status').write_text('bssid=02:00:00:00:00:01\nssid=%s\nid=1\nwpa_state=COMPLETED\n' % ssid)

    def facts(self):
        r = subprocess.run(SH + [str(ROOT / 'scripts/health-facts.sh')], env=self.env, capture_output=True, text=True, timeout=20)
        self.assertEqual(r.stderr, '')
        return dict(l.split('=', 1) for l in (self.d / 'health-facts').read_text().splitlines())

    def page(self):
        src = (ROOT / 'www/cgi-bin/healthinfo.cgi').read_text().replace('. /mnt/www/cgi-bin/func.cgi', 'rate_limit_check() { :; }')
        r = subprocess.run(SH + ['-c', src], env=self.env, capture_output=True, text=True, timeout=20)
        self.assertEqual(r.stderr, '')
        return r.stdout

    def test_facts(self):
        self.assertEqual(self.facts(), {'ssid': 'backup net', 'net': 'backup', 'nets': '2', 'outage_s': '1680',
                                        'outage_at': 'Dec 24 06:49:48', 'cfg_pct': '65', 'cfg_bytes': '23400'})
        self.status('main'); (self.d / 'messages').unlink()
        f = self.facts(); self.assertEqual((f['net'], f['outage_s']), ('main', '60'))
        (self.d / 'cfg').write_text('state=almost_full\nmsg=saved, but the settings take 31000 of the 36000 bytes of the flash slot\n')
        self.assertEqual(self.facts()['cfg_bytes'], '31000')
        (self.d / 'cfg').unlink(); self.assertEqual(self.facts()['cfg_bytes'], '31000')            # kept
        (self.d / 'health-facts').unlink(); self.assertEqual(self.facts()['cfg_bytes'], '9000')    # measured once
        (self.d / 'flash').unlink(); self.assertEqual(self.facts()['cfg_pct'], '')

    def test_name_is_safe_in_json_and_in_the_page(self):
        self.status('caf\\xc3\\xa9 \\"<b>\\\\')
        cafe = 'caf\u00e9' if SH[0] == 'busybox' else self.facts()['ssid'].split()[0]     # \\x in printf %b: busybox, not dash
        self.assertEqual(self.facts()['ssid'], cafe + ' <b>')
        self.assertIn(cafe + ' &lt;b&gt;', self.page())

    def test_page(self):
        (self.d / 'tc100_rtsp.counters').write_text('starts=1 pic_fail=0 enc_reopen=0\n')
        (self.d / 'wifi-quality').write_text('rssi=-72\nloss_pct_1h=0\n')
        (self.d / 'last-reboot-reason').write_text('requested at x: <web>\n')
        p = self.page()
        for want in ('Fallback network', '28 min (Dec 24 06:49:48)', '-72 dBm', 'Watch', '65 % (23 / 36 KB)', '&lt;web&gt;', 'back after 60 s'):
            self.assertIn(want, p)
        self.assertEqual(len(re.findall(r'<div\b', p)), p.count('</div>'))
        self.assertLess(len(p), 10240)

    def test_page_with_nothing_to_read(self):
        shutil.rmtree(self.d); self.d.mkdir()
        p = self.page()
        self.assertIn('Not connected', p); self.assertIn('None recorded', p)

    def test_wired(self):
        self.assertIn('job add health-facts', (ROOT / 'v3/autorun-linux66.sh').read_text())
        self.assertIn('cgi-bin/healthinfo.cgi', (ROOT / 'www/diagnostics.html').read_text())
        sh = (ROOT / 'scripts/mqtt.d/health.sh').read_text() + '\n' + (ROOT / 'scripts/mqtt.d/discovery.sh').read_text()
        c = (ROOT / 'src/mqttd/mqttd.c').read_text()
        for k in ('wifi_ssid', 'last_outage_s', 'settings_used_pct'):
            self.assertIn('\\"%s\\":' % k, sh); self.assertIn('value_json.diag.%s ' % k, sh); self.assertIn('"%s"' % k, c)


if __name__ == '__main__':
    unittest.main()
