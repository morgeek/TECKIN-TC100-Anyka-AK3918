"""FAILOVER-01 (host side): rec-failover-event.sh publishes ON/OFF + the UTC time; the shell discovery declares the entities."""
import json
import os
import re
import shlex
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class FailoverEvent(unittest.TestCase):
    def run_hook(self, arg):
        with tempfile.TemporaryDirectory() as t:
            fake = Path(t) / 'bridge.sh'
            out = Path(t) / 'out'
            fake.write_text('#!/bin/sh\nprintf "%%s|" "$@" >> "%s"\necho >> "%s"\n' % (out, out), encoding='utf-8', newline='\n')
            r = subprocess.run(['sh', str(ROOT / 'scripts/rec-failover-event.sh'), arg], env=dict(os.environ, TC100_MQTT_BRIDGE=str(fake)))
            for _ in range(50):     # the publishes run in the background
                if out.exists() and len(out.read_text(encoding='utf-8').splitlines()) >= 2:
                    break
                time.sleep(0.1)
            return r.returncode, out.read_text(encoding='utf-8').splitlines() if out.exists() else []

    def test_on_and_off_publish_state_and_time(self):
        rc, lines = self.run_hook('on')
        self.assertEqual(rc, 0)
        self.assertEqual(lines[0], 'publish|rec_failover/state|ON|1|')
        self.assertRegex(lines[1], r'^publish\|rec_failover/last\|\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\+00:00\|1\|$')
        self.assertEqual(self.run_hook('off')[1][0], 'publish|rec_failover/state|OFF|1|')

    def test_bad_argument_and_missing_bridge(self):
        self.assertEqual(self.run_hook('x')[0], 2)
        r = subprocess.run(['sh', str(ROOT / 'scripts/rec-failover-event.sh'), 'on'], env=dict(os.environ, TC100_MQTT_BRIDGE='/nonexistent'))
        self.assertEqual(r.returncode, 0)

    def test_shell_discovery_declares_the_entities(self):
        s = (ROOT / 'scripts/mqtt.d/discovery.sh').read_text(encoding='utf-8')
        block = s[s.index('  fo_state_topic_json='):s.index('  # Switches (Interactive Toggles)')]
        with tempfile.TemporaryDirectory() as t:
            out = Path(t) / 'o'
            code = ('json_escape() { printf "%s" "$1"; }; MQTT_TOPIC_ROOT=cam/x; out=' + shlex.quote(str(out)) +
                    '\npublish_discovery_config() { printf "%s\t%s\n" "$1" "$2" >> "$out"; }\n'
                    'discovery_prefix=ha; node_id=n; device_name_json=Cam; device_id_json=n\n'
                    '_avty_json=\'"avty_t":"a"\'; _dev_json=\'"dev":{"ids":["n"]}\'\n')
            r = subprocess.run(['sh', '-c', code + block], capture_output=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            lines = dict(l.split('\t', 1) for l in out.read_text(encoding='utf-8').splitlines())
        b = json.loads(lines['ha/binary_sensor/n/rec_failover/config'])
        self.assertEqual((b['stat_t'], b['dev_cla'], b['pl_on'], b['pl_off']), ('cam/x/rec_failover/state', 'problem', 'ON', 'OFF'))
        self.assertEqual(json.loads(lines['ha/sensor/n/rec_failover_last/config'])['stat_t'], 'cam/x/rec_failover/last')

    def test_bridge_start_publishes_the_current_state(self):
        s = (ROOT / 'scripts/mqtt-bridge.sh').read_text(encoding='utf-8')
        d = (ROOT / 'scripts/mqtt.d/daemon.sh').read_text(encoding='utf-8')
        fn = s[s.index('publish_failover_current()'):s.index('# Publish a binary file')]
        self.assertEqual((s + '\n' + d).count('  publish_failover_current\n'), 2)
        self.assertNotIn('"rec_failover/state" "OFF" 1 >/dev/null 2>&1 || true\n  mqtt_publish_topic_suffix "update', s)
        with tempfile.TemporaryDirectory() as t:
            st = Path(t) / 'st'
            code = 'mqtt_publish_topic_suffix() { echo "$1=$2" >> "$OUTF"; }\nREC_STATUS_FILE=' + shlex.quote(str(st)) + '\n' + fn + '\npublish_failover_current'

            outf = Path(t) / 'out'

            def run():
                outf.unlink(missing_ok=True)
                subprocess.run(['sh', '-c', code], env=dict(os.environ, OUTF=str(outf)))
                return outf.read_text(encoding='utf-8').split() if outf.exists() else []
            self.assertEqual(run(), ['rec_failover/state=OFF'])                      # no file
            st.write_text('mode=offline\nfailover=1\nfailover_since=1760000000\n', encoding='utf-8')
            self.assertEqual(run()[0], 'rec_failover/state=ON')
            st.write_text('failover=0\nfailover_since=0\n', encoding='utf-8')
            self.assertEqual(run(), ['rec_failover/state=OFF'])

    def test_status_keys_reach_the_web_state(self):
        s = (ROOT / 'scripts/action.d/storage.sh').read_text(encoding='utf-8')
        self.assertIn('"failover":"%s","failover_since":"%s"', s)


if __name__ == '__main__':
    unittest.main()
