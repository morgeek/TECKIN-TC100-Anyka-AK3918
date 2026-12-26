"""Fixes of the audit of 2026-12-03 (`[fix-1203]`, items AU-xx of docs/linux-port/a-faire-implementeur.md on DEV) that
have no test file of their own: AU-21 (the boot does not start the MQTT bridge when MQTT is off), AU-22 (no broker
search for an event when MQTT is off), AU-26 b (no /tmp/frame_ch0.jpg)."""
from pathlib import Path
import os
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
ASH = ['busybox', 'ash'] if shutil.which('busybox') else (['/bin/sh'] if os.path.exists('/bin/sh') else None)


def text(rel):
    return (ROOT / rel).read_text(encoding='utf-8')


@unittest.skipUnless(ASH, 'needs a POSIX shell')
class BootMqttBridgeOnlyWhenOn(unittest.TestCase):
    """AU-21: step 10 of v3/autorun-linux66.sh started controlscripts/mqtt-bridge whatever MQTT_ENABLE said; switched
    off (the default) tc100-mqttd exits at once and the start waited ~3 s for its pid file. The step now asks the one
    switch of the service (scripts/service-switch.sh: mqtt.conf MQTT_ENABLE, default 0)."""

    def step10(self):
        s = text('v3/autorun-linux66.sh')
        return s[s.index('\nbt step_10\n'):s.index('\nbt step_11\n')]

    def run_step(self, mqtt_conf, safe='0'):
        d = Path(tempfile.mkdtemp())
        try:
            (d / 'config').mkdir()
            (d / 'cs').mkdir()
            if mqtt_conf is not None:
                (d / 'config/mqtt.conf').write_text(mqtt_conf)
            (d / 'cs/mqtt-bridge').write_text('echo "started $*" >> %s/calls\n' % d)
            code = (text('scripts/service-switch.sh') + '\nbt() { :; }\n' +
                    self.step10().replace('> /dev/console', '>/dev/null') +
                    '\n')
            env = dict(os.environ, SW_CONF_DIR=str(d / 'config'), CS=str(d / 'cs'), SAFE=safe)
            r = subprocess.run(ASH + ['-c', 'CS="$CS"; SAFE="$SAFE"\n' + code], capture_output=True, text=True,
                               env=env, timeout=30)
            self.assertEqual(r.returncode, 0, r.stderr)
            calls = d / 'calls'
            return calls.read_text(encoding="utf-8").split('\n')[0] if calls.exists() else ''
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_step_uses_the_service_switch(self):
        self.assertIn('[ -f $CS/mqtt-bridge ] && svc_on mqtt-bridge; then', self.step10())
        s = text('v3/autorun-linux66.sh')
        self.assertLess(s.index('. /mnt/scripts/service-switch.sh'), s.index('\nbt step_10\n'))

    def test_started_only_when_mqtt_is_on(self):
        for conf, want in ((None, ''), ('MQTT_HOST=x\n', ''), ('MQTT_ENABLE=0\n', ''), ('MQTT_ENABLE="0"\n', ''),
                           ('MQTT_ENABLE=1\n', 'started start'), ('MQTT_ENABLE="1"\n', 'started start'),
                           ('MQTT_ENABLE=yes\n', 'started start'), ('MQTT_ENABLE=1\nMQTT_ENABLE=0\n', '')):
            self.assertEqual(self.run_step(conf), want, repr(conf))
        self.assertEqual(self.run_step('MQTT_ENABLE=1\n', safe='1'), '')       # safe mode: never


def shfunc(rel, name):
    m = re.search(r'^' + re.escape(name) + r'\(\)\s*\{.*?^}', text(rel), re.M | re.S)
    assert m, (rel, name)
    return m.group(0)


@unittest.skipUnless(ASH, 'needs a POSIX shell')
class MqttPublishNoBrokerSearchWhenOff(unittest.TestCase):
    """AU-22: scripts/mqtt-bridge.sh publish (run by the motion, sound, day / night and tamper scripts at every event)
    did the broker search of load_config (ping homeassistant, hassio, home-assistant, the gateway: DNS queries to the
    router) before publish_mode looked at MQTT_ENABLE. With MQTT off it now leaves before; with MQTT on the same as
    before. The real functions of the script, with ping, the gateway and the publish as recording stubs."""
    MB = 'scripts/mqtt-bridge.sh'

    def run_mode(self, mode, conf, *args):
        d = Path(tempfile.mkdtemp())
        try:
            (d / 'mqtt.conf').write_text(conf)
            calls = d / 'calls'
            stubs = ('install_config() { :; }\nlog_msg() { :; }\nread_kv_config_value() { printf "%s" "$3"; }\n'
                     'get_default_gateway() { echo "gw" >> "$CALLS"; echo 192.168.1.1; }\n'
                     'ping() { echo "ping $*" >> "$CALLS"; return 1; }\n'
                     'mqtt_publish_topic_suffix() { echo "pub $1 $2 $3" >> "$CALLS"; }\n'
                     'take_snapshot() { echo "snap" >> "$CALLS"; return 1; }\n')
            funcs = ''.join(shfunc(self.MB, f) + '\n' for f in ('is_truthy_local', 'sanitize_int_range', 'load_config',
                                                                 'mqtt_enabled', 'publish_mode', 'snapshot_event_mode'))
            code = stubs + funcs + 'CONFIG_FILE="$CONF"; BTIME=0\n' + mode + ' "$@"\necho returned >> "$CALLS"\n'
            env = dict(os.environ, CONF=str(d / 'mqtt.conf'), CALLS=str(calls))
            for k in [k for k in env if k.startswith('MQTT_')]:
                del env[k]
            r = subprocess.run(ASH + ['-c', code, 'sh'] + list(args), capture_output=True, text=True, env=env, timeout=30)
            self.assertEqual(r.returncode, 0, r.stderr)
            return calls.read_text(encoding="utf-8").splitlines() if calls.exists() else []
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_off_no_ping_no_publish(self):
        for conf in ('', 'MQTT_ENABLE=0\n', 'MQTT_ENABLE=0\nMQTT_HOST=\n', 'MQTT_ENABLE=no\nMQTT_HOST=127.0.0.1\n'):
            self.assertEqual(self.run_mode('publish_mode', conf, 'event', '{"type":"motion"}', '0'), [], repr(conf))
            self.assertEqual(self.run_mode('snapshot_event_mode', conf + 'MQTT_SNAPSHOT_ON_EVENT=1\n', 'motion'), [])

    def test_on_unchanged(self):
        c = self.run_mode('publish_mode', 'MQTT_ENABLE=1\n', 'event', 'x', '0')       # no host: the search as before
        self.assertEqual(c[:3], ['ping -c 1 -W 2 homeassistant', 'ping -c 1 -W 2 hassio', 'ping -c 1 -W 2 home-assistant'])
        self.assertIn('gw', c)
        self.assertEqual(c[-2:], ['pub event x 0', 'returned'])
        c = self.run_mode('publish_mode', 'MQTT_ENABLE=1\nMQTT_HOST=10.0.0.5\n', 'a/state', 'ON', '1', 'b', 'OFF', '0')
        self.assertEqual(c, ['pub a/state ON 1', 'pub b OFF 0', 'returned'])

    def test_every_mode_that_leaves_when_off_asks_first(self):
        s = text(self.MB)
        self.assertIn('load_config enabled', shfunc('scripts/mqtt.d/daemon.sh', 'run_loop'), 'run_loop')
        for mode in ('publish_mode', 'discovery_mode', 'snapshot_event_mode', 'startup_mode', 'health_cycle_mode'):
            self.assertIn('load_config enabled', shfunc(self.MB, mode), mode)
        # the command and print-config modes still read the whole configuration
        for mode in ('command_mode', 'print_config_mode'):
            self.assertRegex(shfunc(self.MB, mode), r'\n  load_config\n', mode)
        self.assertLess(s.index('[ "${1:-}" = enabled ]'), s.index('for host in "homeassistant"'))


class NoFrameCh0Picture(unittest.TestCase):
    """AU-26 (b): tc100_rtsp wrote /tmp/frame_ch0.jpg next to /tmp/stream.jpg (up to 4 times a second, replacing the
    link the boot made to stream.jpg) and nothing in the firmware read it. Both are gone; nothing may read it again
    without bringing one of them back."""

    def test_nothing_writes_links_or_reads_it(self):
        r = subprocess.run(['git', 'grep', '-l', 'frame_ch0', '--', 'src', 'www', 'scripts', 'controlscripts', 'v3',
                            'config', 'docs/api.md'], cwd=ROOT, capture_output=True, text=True)
        self.assertIn(r.returncode, (0, 1), r.stderr)
        self.assertEqual(r.stdout.split(), [])

    def test_stream_jpg_still_written(self):
        self.assertIn('wfile("/tmp/stream.jpg", jp, n);', text('src/tc100rtsp/tc100_rtsp.c'))


if __name__ == '__main__':
    unittest.main()
