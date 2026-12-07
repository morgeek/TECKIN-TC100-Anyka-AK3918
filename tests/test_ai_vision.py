"""Roadmap 3.5.0 R3 local AI vision: notify.sh webhook with the best-shot picture (WEBHOOK_ATTACH_IMAGE), the MQTT
event picture taken from the best shot, and the Home Assistant blueprint."""
import os
import re
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
SH = ['busybox', 'ash'] if shutil.which('busybox') else ['sh']


class WebhookImage(unittest.TestCase):
    def run_notify(self, conf, snap=True):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            (t / 'notify.conf').write_text(conf)
            calls = t / 'calls'
            (t / 'curl').write_text('#!/bin/sh\nl=\nfor a; do l="$l[$a]"; done\necho "$l" >> %s\n' % calls)
            (t / 'curl').chmod(0o755)
            (t / 'best.jpg').write_bytes(b'\xff\xd8JPEG\r\n\x00\xff\xd9')
            # the stub keeps the body of --data-binary @file
            (t / 'curl').write_text('#!/bin/sh\nl=\nprev=\nfor a; do l="$l[$a]"; case "$prev" in --data-binary) '
                                    'cp "${a#@}" %s/body.bin;; esac; prev="$a"; done\necho "$l" >> %s\n' % (t, calls))
            env = dict(os.environ, NOTIFY_CONF=str(t / 'notify.conf'), NOTIFY_CURL=str(t / 'curl'),
                       NOTIFY_STATE_DIR=str(t), NOTIFY_SNAPSHOT_CMD='false')
            r = subprocess.run(SH + [str(ROOT / 'scripts/notify.sh'), 'motion', 'Motion "x"',
                                     str(t / 'best.jpg') if snap else ''], env=env, capture_output=True, text=True,
                               timeout=30)
            self.assertEqual(r.returncode, 0, r.stderr)
            time.sleep(0.5)
            self.tmp = str(t)
            self.body = (t / 'body.bin').read_bytes() if (t / 'body.bin').exists() else b''
            return calls.read_text(encoding='utf-8').splitlines() if calls.exists() else []

    def test_multipart_with_the_picture(self):
        c = self.run_notify('WEBHOOK_ENABLE=1\nWEBHOOK_URL="http://n/hook"\nWEBHOOK_ATTACH_IMAGE=1\n')
        self.assertEqual(len(c), 1)
        self.assertIn('[-X][POST]', c[0])
        self.assertNotIn('--form', c[0])
        self.assertNotIn('application/json', c[0])
        self.assertTrue(c[0].endswith('[http://n/hook]'))
        m = re.search(r'\[Content-Type: multipart/form-data; boundary=(\w+)\]', c[0])
        self.assertTrue(m, c[0])
        b = m.group(1).encode()
        body = self.body
        self.assertTrue(body.startswith(b'--' + b + b'\r\n'))
        self.assertTrue(body.endswith(b'\r\n--' + b + b'--\r\n'))
        self.assertEqual(body.count(b'--' + b), 6)                  # 5 parts + the closing line
        for name, val in ((b'hostname', None), (b'event', b'motion'), (b'message', b'Motion "x"'), (b'timestamp', None)):
            self.assertIn(b'Content-Disposition: form-data; name="' + name + b'"\r\n\r\n', body)
            if val:
                self.assertIn(b'\r\n\r\n' + val + b'\r\n--' + b, body)
        self.assertIn(b'name="image"; filename="', body)
        self.assertIn(b'Content-Type: image/jpeg\r\n\r\n\xff\xd8JPEG\r\n\x00\xff\xd9\r\n--' + b + b'--', body)
        self.assertEqual(list(Path(self.tmp).glob('.notify-webhook-*')), [])    # temp file removed

    def test_json_by_default_and_without_picture(self):
        for conf, snap in (('WEBHOOK_ENABLE=1\nWEBHOOK_URL="http://n/hook"\n', True),
                           ('WEBHOOK_ENABLE=1\nWEBHOOK_URL="http://n/hook"\nWEBHOOK_ATTACH_IMAGE=1\n'
                            'NOTIFY_ATTACH_SNAPSHOT=0\n', False)):
            c = self.run_notify(conf, snap)
            self.assertEqual(len(c), 1)
            self.assertIn('[Content-Type: application/json]', c[0])
            self.assertIn('"event":"motion"', c[0])
            self.assertNotIn('image=@', c[0])

    def test_off_by_default(self):
        self.assertEqual(self.run_notify('WEBHOOK_ENABLE=0\n'), [])
        self.assertIn('\nWEBHOOK_ATTACH_IMAGE=0\n', (ROOT / 'config/notify.conf.dist').read_text(encoding='utf-8'))


class BestShotToMqtt(unittest.TestCase):
    def test_wiring(self):
        bridge = (ROOT / 'scripts/mqtt-bridge.sh').read_text(encoding='utf-8')
        self.assertIn('if [ -n "$2" ] && [ -s "$2" ]; then cp "$2" "$_se_path"', bridge)
        self.assertIn('snapshot-event motion "$snapshot_path"',
                      (ROOT / 'scripts/motion-event.sh').read_text(encoding='utf-8'))


class Blueprint(unittest.TestCase):
    BP = ROOT / 'docs/ha/tc100-ai-vision.yaml'
    INPUTS = ('motion_sensor', 'camera', 'provider', 'model', 'prompt', 'notify_action')

    def test_structure_without_yaml(self):
        # runs everywhere (the CI images have no PyYAML): top-level keys, the declared inputs, every !input declared,
        # the vision action, no secret
        text = self.BP.read_text(encoding='utf-8')
        lines = text.splitlines()
        top = [l.split(':')[0] for l in lines if l and not l.startswith((' ', '#', '-'))]
        for k in ('blueprint', 'trigger', 'action'):
            self.assertIn(k, top)
        self.assertTrue(any(l.strip() == 'domain: automation' for l in lines))
        declared = {l.strip()[:-1] for l in lines if l.startswith('    ') and not l.startswith('     ') and l.rstrip().endswith(':')}
        for k in self.INPUTS:
            self.assertIn(k, declared)
        for l in lines:
            if '!input ' in l:
                self.assertIn(l.split('!input ')[1].strip(), declared)
        self.assertIn('llmvision.image_analyzer', text)
        low = text.lower()
        for bad in ('api_key', 'access_token', 'password', 'bearer'):
            self.assertNotIn(bad, low)

    def test_schema(self):
        try:
            import yaml
        except ImportError:
            self.skipTest('PyYAML not installed (test_structure_without_yaml covers the structure)')

        class L(yaml.SafeLoader):
            pass
        L.add_constructor('!input', lambda l, n: 'INPUT:' + l.construct_scalar(n))
        d = yaml.load((ROOT / 'docs/ha/tc100-ai-vision.yaml').read_text(encoding='utf-8'), L)
        self.assertEqual(d['blueprint']['domain'], 'automation')
        self.assertTrue(d['blueprint']['name'])
        inputs = d['blueprint']['input']
        for k in ('motion_sensor', 'camera', 'provider', 'model', 'prompt', 'notify_action'):
            self.assertIn(k, inputs)
        self.assertTrue(d['trigger'] and d['action'])
        # every !input points at a declared input
        text = (ROOT / 'docs/ha/tc100-ai-vision.yaml').read_text(encoding='utf-8')
        for line in text.splitlines():
            if '!input ' in line:
                self.assertIn(line.split('!input ')[1].strip(), inputs)
        self.assertTrue(any(a.get('action') == 'llmvision.image_analyzer' for a in d['action']))
        low = text.lower()
        for bad in ('api_key', 'access_token', 'password', 'bearer'):
            self.assertNotIn(bad, low)


if __name__ == '__main__':
    unittest.main()
