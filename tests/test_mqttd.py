"""tc100-mqttd (src/mqttd), the C replacement of the shell MQTT bridge, on the build host: no camera, no real broker.

  - the daemon is built with the host compiler and run against a small fake broker (MQTT 3.1.1 and 5 in Python):
    CONNECT (client id, login, retained Will), availability, subscription, commands handed to the worker script as one
    argument, records of the worker published, the FIFO of the other scripts, CONNACK refusals in the status file of
    the web UI, reconnection, clean shutdown; the protocol cases run once in auto (MQTT 5 against a broker that speaks
    both) and once with MQTT_PROTOCOL=3.1.1 (Daemon311); Proto5 covers the auto fallback, the forced levels, the
    MQTT 5 CONNACK properties, DISCONNECT / AUTH / topic alias from the broker and the SUBACK refusals;
  - src/mqttd/test_mqttd5.c (with AddressSanitizer when the compiler has it): encoding and strict decoding of the
    MQTT 5 packets and properties, malformed variable byte integers and property lengths without any overread;
  - the worker (scripts/mqtt-bridge.sh, run in a sandbox with its paths moved) gives the same discovery topics and
    payloads whether they go to the C daemon (MQTT_SINK) or are forged for nc (the shell bridge).
Run: python3 -m unittest tests.test_mqttd -v
"""
from pathlib import Path
import json
import os
import re
import shutil
import signal
import socket
import stat
import subprocess
import tempfile
import threading
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
HAVE_CC = shutil.which('cc') is not None
HAVE_BASH = shutil.which('bash') is not None
# the camera's shell is busybox ash (its printf keeps the backslash of \" that bash and dash drop): use it when present
SHELL = ['busybox', 'ash'] if shutil.which('busybox') else ['bash']


def varint(n):
    out = b''
    while True:
        d, n = n % 128, n // 128
        out += bytes([d | 128 if n else d])
        if not n:
            return out


def parse_packets(buf):
    """(first byte, body) pairs of an MQTT byte stream, and the rest."""
    pkts = []
    while len(buf) >= 2:
        i, rem, mult = 1, 0, 1
        while True:
            if i >= len(buf):
                return pkts, buf
            d = buf[i]
            i += 1
            rem += (d & 127) * mult
            mult *= 128
            if not d & 128:
                break
        if len(buf) < i + rem:
            break
        pkts.append((buf[0], buf[i:i + rem]))
        buf = buf[i + rem:]
    return pkts, buf


def mstr(b, i):
    n = (b[i] << 8) | b[i + 1]
    return b[i + 2:i + 2 + n], i + 2 + n


def get_varint(b, i):
    """(value, bytes used) of an MQTT variable byte integer at b[i:]."""
    v, mult, k = 0, 1, 0
    while True:
        d = b[i + k]
        k += 1
        v += (d & 127) * mult
        mult *= 128
        if not d & 128:
            return v, k


def prop_bytes(*props):
    """An MQTT 5 property block: length, then the (id, raw bytes) pairs."""
    body = b''.join(bytes([i]) + v for i, v in props)
    return varint(len(body)) + body


class Broker:
    """Just enough of a broker: records what the client does. Speaks MQTT 3.1.1 and 5 (per connection, as the client
    asks); levels = the protocol levels it accepts: a CONNECT at another level gets the refusal of a broker of that
    kind (3.1.1-only: 3.1.1 CONNACK code 1; MQTT 5-only: MQTT 5 CONNACK reason 0x84), then the connection is closed.
    script = what to do at the next CONNECTs instead of answering: 'close' (close before any CONNACK), 'silent'
    (no answer, connection left open), None (answer as usual) or raw bytes (sent, then close)."""

    def __init__(self, connack=None, levels=(4, 5), script=None, connack_props=b'', suback_code=0):
        self.connack = list(connack or [])   # CONNACK codes of the next connections; then 0
        self.levels = levels
        self.script = list(script or [])
        self.connack_props = connack_props    # MQTT 5 CONNACK properties (without the length)
        self.suback_code = suback_code
        self.lock = threading.RLock()
        self.connects, self.subs, self.pubs, self.log = [], [], [], []
        self.pong = True
        self.conn = None
        self.level = 4
        self.srv = socket.socket()
        self.srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.srv.bind(('127.0.0.1', 0))
        self.srv.listen(5)
        self.port = self.srv.getsockname()[1]
        self.alive = True
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while self.alive:
            try:
                c, _ = self.srv.accept()
            except OSError:
                return
            threading.Thread(target=self._serve, args=(c,), daemon=True).start()

    def _serve(self, c):
        buf = b''
        st = {'level': 4}
        with self.lock:
            self.conn = c
        try:
            while True:
                d = c.recv(65536)
                if not d:
                    break
                buf += d
                pkts, buf = parse_packets(buf)
                for first, body in pkts:
                    self._packet(c, first, body, st)
        except OSError:
            pass
        with self.lock:
            self.log.append('closed')

    def _packet(self, c, first, b, st):
        t = first >> 4
        v5 = st['level'] == 5
        if t == 1:
            proto, i = mstr(b, 0)
            level, flags, keep = b[i], b[i + 1], (b[i + 2] << 8) | b[i + 3]
            i += 4
            c1 = {'proto': proto, 'level': level, 'flags': flags, 'keepalive': keep}
            if level == 5:
                n, k = get_varint(b, i)
                c1['props'] = b[i + k:i + k + n]
                i += k + n
            cid, i = mstr(b, i)
            c1['cid'] = cid.decode()
            if flags & 4:
                if level == 5:
                    n, k = get_varint(b, i)
                    c1['will_props'] = b[i + k:i + k + n]
                    i += k + n
                wt, i = mstr(b, i)
                wp, i = mstr(b, i)
                c1['will'] = (wt.decode(), wp.decode(), bool(flags & 0x20), (flags >> 3) & 3)
            if flags & 0x80:
                u, i = mstr(b, i)
                c1['user'] = u.decode()
            if flags & 0x40:
                p, i = mstr(b, i)
                c1['pass'] = p.decode()
            c1['rest'] = b[i:]
            with self.lock:
                self.connects.append(c1)
                action = self.script.pop(0) if self.script else None
            if action == 'close':
                c.close()
                return
            if action == 'silent':
                return
            if action is not None:
                c.sendall(action)
                c.close()
                return
            if level not in self.levels:
                c.sendall(bytes([0x20, 2, 0, 1]) if 4 in self.levels else bytes([0x20, 3, 0, 0x84, 0]))
                c.close()
                return
            with self.lock:
                code = self.connack.pop(0) if self.connack else 0
                st['level'] = self.level = level
            if level == 5:
                props = varint(len(self.connack_props)) + self.connack_props
                c.sendall(bytes([0x20]) + varint(2 + len(props)) + bytes([0, code]) + props)
            else:
                c.sendall(bytes([0x20, 2, 0, code]))
            if code:
                c.close()
        elif t == 8:
            pid = b[:2]
            i, qos = 2, []
            if v5:
                n, k = get_varint(b, i)
                i += k + n
            while i < len(b):
                tp, i = mstr(b, i)
                qos.append((tp.decode(), b[i]))
                i += 1
            with self.lock:
                self.subs.extend(qos)
            c.sendall(bytes([0x90, 2 + v5 + len(qos)]) + pid + (b'\0' if v5 else b'') + bytes(self.suback_code for _ in qos))
        elif t == 3:
            tp, i = mstr(b, 0)
            props = b''
            if v5:
                n, k = get_varint(b, i)
                props = b[i:i + k + n]
                i += k + n
            with self.lock:
                self.pubs.append((tp.decode(), b[i:], bool(first & 1)))
                self.log.append(('pubprops', props))
        elif t == 12:
            with self.lock:
                self.log.append('ping')
            if self.pong:
                c.sendall(b'\xd0\x00')
        elif t == 14:
            with self.lock:
                self.log.append('disconnect')
                self.log.append(('disconnect', b))

    def send_publish(self, topic, payload, retain=False, props=b''):
        tb = topic.encode()
        body = len(tb).to_bytes(2, 'big') + tb + ((varint(len(props)) + props) if self.level == 5 else b'') + payload
        self.conn.sendall((b'\x31' if retain else b'\x30') + varint(len(body)) + body)

    def send_raw(self, data):
        self.conn.sendall(data)

    def drop(self):
        self.conn.shutdown(socket.SHUT_RDWR)
        self.conn.close()

    def wait(self, pred, timeout=30):      # returns as soon as pred holds; 30 s only matters on a loaded CI runner
        end = time.time() + timeout
        while time.time() < end:
            with self.lock:
                if pred(self):
                    return True
            time.sleep(0.05)
        return False

    def pub(self, topic):
        with self.lock:
            return [p for p in self.pubs if p[0] == topic]

    def close(self):
        self.alive = False
        self.srv.close()
        if self.conn:
            try:
                self.conn.close()
            except OSError:
                pass


FAKE = r'''#!/bin/bash
# stands for scripts/mqtt-bridge.sh: the worker modes of tc100-mqttd
d=$(cd "$(dirname "$0")" && pwd)
case "$1" in
  print-config) cat "$d/conf" ;;
  startup)
    printf '%s\n' "$2" > "$d/startarg"
    printf 'P1%s\000%s\000' t/discovery/a '{"x":1}' >&3
    printf 'P1%s\000\000' t/discovery/gone >&3
    printf 'P0%s\000%s\000' t/env "$MQTT_SINK|$MQTT_HOST_RESOLVED" >&3 ;;
  health-cycle)
    printf 'P1%s\000%s\000' t/health '{"cpu":1}' >&3
    printf 'F0%s\000%s\000' t/file "$d/blob" >&3 ;;
  command)
    printf '%s|%s\n' "$2" "$3" >> "$d/cmds"
    printf 'P0%s\000%s\000' t/command/result "$2" >&3
    [ "$2" = slow ] && sleep 30 ;;
  log-event) printf '%s %s\n' "$2" "$3" >> "$d/events" ;;
esac
exit 0
'''


@unittest.skipUnless(HAVE_CC and HAVE_BASH, 'needs cc and bash')
class Daemon(unittest.TestCase):
    PROTO = None            # MQTT_PROTOCOL of the config (None: absent = auto, MQTT 5 against the default broker)
    LEVEL = 5

    @classmethod
    def setUpClass(cls):
        cls.bd = Path(tempfile.mkdtemp())
        cls.bin = cls.bd / 'tc100-mqttd'
        r = subprocess.run(['cc', '-O1', '-Wall', '-Wextra', '-std=gnu11', '-o', str(cls.bin), str(ROOT / 'src/mqttd/mqttd.c')],
                           capture_output=True, text=True)
        assert r.returncode == 0 and not r.stderr, r.stderr

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.bd, ignore_errors=True)

    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.broker = None
        self.proc = None
        self.script = self.d / 'bridge.sh'
        self.script.write_text(FAKE)
        self.script.chmod(0o755)
        (self.d / 'blob').write_bytes(b'\xff\xd8binary\x00jpeg\xff\xd9')

    def tearDown(self):
        if self.proc and self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait()
        if self.broker:
            self.broker.close()
        shutil.rmtree(self.d, ignore_errors=True)

    def conf(self, broker, **kw):
        c = {'MQTT_ENABLE': '1', 'MQTT_HOST': '127.0.0.1', 'MQTT_PORT': str(broker.port), 'MQTT_USER': '',
             'MQTT_PASSWORD': '', 'MQTT_CLIENT_ID': 'cam1', 'MQTT_TOPIC_ROOT': 'cam1', 'MQTT_TOPIC_COMMAND': 'cam1/command',
             'MQTT_HEALTH_INTERVAL_SECONDS': '300', 'MQTT_KEEPALIVE_PING_SECONDS': '30',
             'MQTT_SUBSCRIBE_BACKOFF_INITIAL_SECONDS': '1', 'MQTT_SUBSCRIBE_BACKOFF_MAX_SECONDS': '2',
             'MQTT_SUBSCRIBE_BACKOFF_MULTIPLIER': '2', 'MQTT_CIRCUIT_BREAKER_THRESHOLD': '50',
             'MQTT_CIRCUIT_BREAKER_COOLDOWN_SECONDS': '300'}
        if self.PROTO:
            c['MQTT_PROTOCOL'] = self.PROTO
        c.update(kw)
        (self.d / 'conf').write_text(''.join('%s=%s\n' % kv for kv in c.items()))

    def start(self, broker=None, **kw):
        self.broker = broker or Broker()
        self.conf(self.broker, **kw)
        self.proc = subprocess.Popen([str(self.bin), '-s', str(self.script), '-l', str(self.d / 'log'), '-t', str(self.d / 'status'),
                                      '-f', str(self.d / 'fifo'), '-p', str(self.d / 'pid'), '-V', str(self.d / 'hint')],
                                     stdin=subprocess.DEVNULL)
        return self.broker

    def log(self):
        try:
            return (self.d / 'log').read_text(encoding="utf-8")
        except OSError:
            return ''

    def status(self):
        try:
            return (self.d / 'status').read_text(encoding="utf-8").split()[1:]
        except (OSError, IndexError):
            return None

    def test_connect_will_availability_subscribe_and_status(self):
        b = self.start(MQTT_USER='user1', MQTT_PASSWORD='pw')
        self.assertTrue(b.wait(lambda b: b.subs and b.pub('cam1/availability')))
        c = b.connects[0]
        self.assertEqual((c['proto'], c['level'], c['keepalive'], c['cid']), (b'MQTT', self.LEVEL, 60, 'cam1-sub'))
        self.assertEqual(c['flags'] & 0x02, 2)                                      # clean session / clean start
        self.assertEqual(c['will'], ('cam1/availability', 'offline', True, 0))      # retained Will, QoS 0
        self.assertEqual((c['user'], c['pass'], c['rest']), ('user1', 'pw', b''))
        if self.LEVEL == 5:
            self.assertEqual(c['props'], b'\x27\x00\x00\x10\x03')                    # Maximum Packet Size 4099, nothing else
            self.assertEqual(c['will_props'], b'')
            self.assertEqual(b.subs, [('cam1/command', 0x24)])                      # QoS 0, No Local, Retain Handling 2
            self.assertTrue(b.wait(lambda b: ('pubprops', b'\x00') in b.log))
            self.assertEqual({e[1] for e in b.log if e[0] == 'pubprops'}, {b'\x00'})  # PUBLISH: property length 0
        else:
            self.assertNotIn('props', c)
            self.assertEqual(b.subs, [('cam1/command', 0)])
        self.assertIn('protocol=%s' % ('5' if self.LEVEL == 5 else '3.1.1'), self.log())
        self.assertEqual(b.pub('cam1/availability')[0][1:], (b'online', True))
        self.assertEqual(self.status(), ['ok'])
        self.assertEqual((self.d / 'pid').read_text(encoding="utf-8").strip(), str(self.proc.pid))
        self.assertTrue(stat.S_ISFIFO(os.stat(self.d / 'fifo').st_mode))
        # no login when none is configured: no user/password flags
        self.proc.terminate()
        self.proc.wait(5)
        b2 = self.start()
        self.assertTrue(b2.wait(lambda b: b.connects))
        self.assertEqual(b2.connects[0]['flags'] & 0xC0, 0)

    def test_startup_and_health_records_are_published_with_their_retain_flag(self):
        b = self.start(MQTT_HOST='localhost')
        self.assertTrue(b.wait(lambda b: b.pub('t/health') and b.pub('t/file') and b.pub('t/env')))
        self.assertEqual(b.pub('t/discovery/a')[0][1:], (b'{"x":1}', True))
        self.assertEqual(b.pub('t/discovery/gone')[0][1:], (b'', True))             # empty retained payload = entity removed
        self.assertEqual(b.pub('t/health')[0][1:], (b'{"cpu":1}', True))
        self.assertEqual(b.pub('t/file')[0][1:], (b'\xff\xd8binary\x00jpeg\xff\xd9', False))   # file records keep NUL bytes
        self.assertEqual(b.pub('t/env')[0][1], b'1|localhost')                      # MQTT_SINK and the resolved broker host
        order = [p[0] for p in b.pubs]
        self.assertLess(order.index('t/discovery/a'), order.index('t/health'))     # discovery before the first health
        self.assertIn('info MQTT bridge started', (self.d / 'events').read_text(encoding="utf-8"))

    def test_c_discovery_is_published_by_the_daemon_and_the_script_is_told_to_skip_it(self):
        b = self.start(MQTT_DISCOVERY_IMPL='c', HA_DISCOVERY='1', HA_DISCOVERY_PREFIX='ha', HA_NODE_ID='n1',
                       HA_DEVICE_NAME='My "Cam"', HA_SW='9.9', HA_CAMERA='0', HA_ISP='0')
        self.assertTrue(b.wait(lambda b: b.pub('t/health') and b.pub('cam1/availability')))
        cpu = b.pub('ha/sensor/n1/cpu/config')
        self.assertEqual(len(cpu), 1)
        self.assertTrue(cpu[0][2])                                                  # retained
        self.assertIn(b'"name":"My \\"Cam\\" CPU"', cpu[0][1])
        self.assertIn(b'"sw":"9.9"', cpu[0][1])
        self.assertEqual(b.pub('ha/switch/n1/privacy_shield/config')[0][1:], (b'', True))   # removal of an old entity
        self.assertFalse(b.pub('ha/camera/n1/live/config') or b.pub('ha/number/n1/isp_hue/config'))
        self.assertEqual(len([p for p in b.pubs if p[0].startswith('ha/')]), 49)
        fo = json.loads(b.pub('ha/binary_sensor/n1/rec_failover/config')[0][1])    # failover entity (rec-failover-event.sh feeds it)
        self.assertEqual((fo['stat_t'], fo['dev_cla'], fo['pl_on']), ('cam1/rec_failover/state', 'problem', 'ON'))
        self.assertEqual(json.loads(b.pub('ha/sensor/n1/rec_failover_last/config')[0][1])['dev_cla'], 'timestamp')
        self.assertEqual((self.d / 'startarg').read_text(encoding="utf-8"), 'nodisc\n')            # the script skips its own discovery
        order = [p[0] for p in b.pubs]
        self.assertLess(order.index('ha/sensor/n1/cpu/config'), order.index('t/health'))

    def test_sh_discovery_is_the_default_and_the_daemon_publishes_none(self):
        b = self.start(HA_DISCOVERY='1', HA_DISCOVERY_PREFIX='ha', HA_NODE_ID='n1')   # MQTT_DISCOVERY_IMPL absent
        self.assertTrue(b.wait(lambda b: b.pub('t/health')))
        self.assertFalse([p for p in b.pubs if p[0].startswith('ha/')])
        self.assertEqual((self.d / 'startarg').read_text(encoding="utf-8"), '\n')                   # plain `startup`
        self.proc.terminate()
        self.proc.wait(5)
        b = self.start(MQTT_DISCOVERY_IMPL='c', HA_DISCOVERY='0', HA_DISCOVERY_PREFIX='ha', HA_NODE_ID='n1')
        self.assertTrue(b.wait(lambda b: b.pub('t/health')))
        self.assertFalse([p for p in b.pubs if p[0].startswith('ha/')])             # discovery disabled in mqtt.conf

    def test_command_is_one_argument_and_its_results_are_published(self):
        b = self.start()
        self.assertTrue(b.wait(lambda b: b.subs and b.pub('t/health')))
        evil = '{"cmd":"x"}\n"; touch %s/pwned #$(touch %s/pwned2) `id`' % (self.d, self.d)
        b.send_publish('cam1/command', evil.encode())
        b.send_publish('cam1/command', b'   \r\n ')                                  # blank: nothing to do
        b.send_publish('cam1/command', b'reboot')
        self.assertTrue(b.wait(lambda b: len(b.pub('t/command/result')) == 2))
        lines = (self.d / 'cmds').read_text(encoding="utf-8").split('\n')
        self.assertEqual(lines[0], evil.replace('\n', ' ') + '|mqtt')               # one line, newline -> space, nothing executed
        self.assertEqual(lines[1], 'reboot|mqtt')
        self.assertFalse((self.d / 'pwned').exists() or (self.d / 'pwned2').exists())
        self.assertEqual(len(lines), 3)

    def test_a_retained_command_is_ignored_and_a_live_one_runs(self):
        """audit 2026-11-24 R3: the broker sends its retained message with RETAIN set right after the SUBSCRIBE, at
        every connection (MQTT 3.1.1 3.3.1.3): a retained reboot command was a reboot loop. Live messages (RETAIN clear,
        what a Home Assistant button sends) still run, also after a reconnection."""
        b = self.start()
        self.assertTrue(b.wait(lambda b: b.subs and b.pub('t/health')))
        b.send_publish('cam1/command', b'{"cmd":"reboot","secret":"s3"}', retain=True)
        b.send_publish('cam1/command', b'{"cmd":"live"}')
        self.assertTrue(b.wait(lambda b: len(b.pub('t/command/result')) == 1))
        self.assertEqual((self.d / 'cmds').read_text(encoding="utf-8"), '{"cmd":"live"}|mqtt\n')            # in order: the retained one was seen first
        log = (self.d / 'log').read_text(encoding="utf-8")
        self.assertIn('MQTT retained command ignored (30 bytes)', log)
        self.assertNotIn('s3', log)                                                          # never the payload
        b.drop()
        self.assertTrue(b.wait(lambda b: len(b.subs) == 2))
        time.sleep(0.2)
        b.send_publish('cam1/command', b'{"cmd":"reboot"}', retain=True)                    # the store again, at the new SUBSCRIBE
        b.send_publish('cam1/command', b'{"cmd":"after"}')
        self.assertTrue(b.wait(lambda b: len(b.pub('t/command/result')) == 2))
        self.assertEqual((self.d / 'cmds').read_text(encoding="utf-8").split('\n'), ['{"cmd":"live"}|mqtt', '{"cmd":"after"}|mqtt', ''])
        self.assertEqual((self.d / 'log').read_text(encoding="utf-8").count('retained command ignored'), 2)

    def test_fifo_of_the_other_scripts_publishes_and_survives_garbage(self):
        b = self.start()
        self.assertTrue(b.wait(lambda b: b.pub('t/health')))
        fd = os.open(self.d / 'fifo', os.O_WRONLY | os.O_NONBLOCK)
        os.write(fd, b'P1cam1/motion/state\x00ON\x00')
        os.write(fd, b'P0cam1/event\x00{"type":"x"}\x00')
        self.assertTrue(b.wait(lambda b: b.pub('cam1/event')))
        self.assertEqual(b.pub('cam1/motion/state')[0][1:], (b'ON', True))
        os.write(fd, b'garbage without a record type')
        time.sleep(0.3)                                                             # (a bad record empties what was buffered)
        os.write(fd, b'P1cam1/after\x00still ok\x00')
        self.assertTrue(b.wait(lambda b: b.pub('cam1/after')))
        os.close(fd)

    def test_refused_login_is_in_the_status_file_then_recovers(self):
        # 3.1.1: 5 not authorized, 4 bad user name or password; MQTT 5: 135, 134 (decimal reason codes)
        c1, c2 = (135, 134) if self.LEVEL == 5 else (5, 4)
        b = self.start(broker=Broker(connack=[c1, c2]))
        self.assertTrue(b.wait(lambda b: len(b.connects) >= 1))
        time.sleep(0.3)
        self.assertEqual(self.status(), ['fail', str(c1)])
        self.assertTrue(b.wait(lambda b: len(b.connects) >= 2))
        time.sleep(0.3)
        self.assertEqual(self.status(), ['fail', str(c2)])
        self.assertEqual({c['level'] for c in b.connects}, {self.LEVEL})            # a refused login never switches the level
        self.assertNotIn('trying MQTT', self.log())
        self.assertTrue(b.wait(lambda b: b.subs, 15))                               # third attempt is accepted
        self.assertEqual(self.status(), ['ok'])
        self.assertIn('recovered after 2 error(s)', (self.d / 'log').read_text(encoding="utf-8"))
        self.assertIn('error MQTT connection failed (attempt 1', (self.d / 'events').read_text(encoding="utf-8"))

    def test_no_broker_is_a_plain_fail_and_the_daemon_keeps_trying(self):
        s = socket.socket()
        s.bind(('127.0.0.1', 0))
        port = s.getsockname()[1]
        s.close()
        self.broker = Broker()
        self.broker.close()
        self.conf(self.broker, MQTT_PORT=str(port))
        self.proc = subprocess.Popen([str(self.bin), '-s', str(self.script), '-l', str(self.d / 'log'), '-t', str(self.d / 'status'),
                                      '-f', str(self.d / 'fifo'), '-p', str(self.d / 'pid')])
        end = time.time() + 5
        while time.time() < end and self.status() != ['fail']:
            time.sleep(0.1)
        self.assertEqual(self.status(), ['fail'])
        self.assertIsNone(self.proc.poll())

    def test_reconnects_after_the_broker_drops_and_after_a_bad_frame(self):
        b = self.start()
        self.assertTrue(b.wait(lambda b: b.subs))
        b.drop()
        self.assertTrue(b.wait(lambda b: len(b.connects) == 2 and len(b.subs) == 2))
        # online again with the new session: the availability can come just after the subscription (CI race, 1 != 2)
        self.assertTrue(b.wait(lambda b: len(b.pub('cam1/availability')) >= 2))
        self.assertEqual(len(b.pub('cam1/availability')), 2)
        b.send_publish('cam1/command', b'x' * 5000)                                 # over 4 KiB: rejected like the shell decoder
        self.assertTrue(b.wait(lambda b: len(b.connects) == 3))
        b.send_publish('cam1/command', b'a\x00b')                                   # a NUL byte: rejected
        self.assertTrue(b.wait(lambda b: len(b.connects) == 4))
        self.assertFalse((self.d / 'cmds').exists())

    def test_keepalive_ping_and_dead_link(self):
        b = self.start(MQTT_KEEPALIVE_PING_SECONDS='5')
        self.assertTrue(b.wait(lambda b: 'ping' in b.log, 9))
        b.pong = False                                                              # a broker that stops answering
        self.assertTrue(b.wait(lambda b: len(b.connects) == 2, 40))

    def test_sigterm_says_offline_and_cleans_up(self):
        b = self.start()
        self.assertTrue(b.wait(lambda b: b.subs and b.pub('t/health')))
        self.proc.send_signal(signal.SIGTERM)
        self.assertEqual(self.proc.wait(5), 0)
        self.assertTrue(b.wait(lambda b: 'disconnect' in b.log))
        self.assertIn(('disconnect', b''), b.log)                                   # reason 0 (normal), Will not sent
        self.assertEqual(b.pub('cam1/availability')[-1][1:], (b'offline', True))
        self.assertFalse((self.d / 'fifo').exists() or (self.d / 'pid').exists())
        self.assertIn('MQTT bridge stopping', (self.d / 'log').read_text(encoding="utf-8"))

    def test_a_stuck_command_does_not_block_the_connection(self):
        b = self.start(MQTT_KEEPALIVE_PING_SECONDS='5')
        self.assertTrue(b.wait(lambda b: b.pub('t/health')))
        b.send_publish('cam1/command', b'slow')
        self.assertTrue(b.wait(lambda b: b.pub('t/command/result')))
        fd = os.open(self.d / 'fifo', os.O_WRONLY | os.O_NONBLOCK)
        os.write(fd, b'P0cam1/while/slow\x00x\x00')
        self.assertTrue(b.wait(lambda b: b.pub('cam1/while/slow')))                 # published while the worker sleeps
        self.assertTrue(b.wait(lambda b: 'ping' in b.log, 9))
        os.close(fd)
        self.proc.send_signal(signal.SIGTERM)
        self.assertEqual(self.proc.wait(5), 0)                                      # and the stop kills the worker

    def test_disabled_config_exits_quietly_and_missing_script_fails(self):
        self.broker = Broker()
        self.conf(self.broker, MQTT_ENABLE='0')
        r = subprocess.run([str(self.bin), '-s', str(self.script), '-l', str(self.d / 'log'), '-t', str(self.d / 'status'),
                            '-f', str(self.d / 'fifo'), '-p', str(self.d / 'pid')], timeout=10)
        self.assertEqual(r.returncode, 0)
        self.assertIn('disabled in config', (self.d / 'log').read_text(encoding="utf-8"))
        self.assertFalse(self.broker.connects)
        r = subprocess.run([str(self.bin), '-s', str(self.d / 'nope'), '-l', str(self.d / 'log')], timeout=10)
        self.assertEqual(r.returncode, 1)

    def test_log_is_rotated_in_ram(self):
        self.broker = Broker()
        self.conf(self.broker)
        (self.d / 'log').write_text(''.join('%d line %d\n' % (i, i) for i in range(9000)))
        self.assertGreater((self.d / 'log').stat().st_size, 65536)
        self.proc = subprocess.Popen([str(self.bin), '-s', str(self.script), '-l', str(self.d / 'log'), '-t', str(self.d / 'status'),
                                      '-f', str(self.d / 'fifo'), '-p', str(self.d / 'pid')])
        self.assertTrue(self.broker.wait(lambda b: b.subs))
        time.sleep(0.5)
        lines = (self.d / 'log').read_text(encoding="utf-8").split('\n')
        self.assertLessEqual(len(lines), 110)
        self.assertIn('8999 line 8999', lines)
        self.assertTrue(any('MQTT connected' in l for l in lines))
        self.assertNotIn('password', (self.d / 'log').read_text(encoding="utf-8"))


class Daemon311(Daemon):
    """The protocol cases of Daemon again with MQTT_PROTOCOL=3.1.1 (the behaviour of 3.4.0 and before)."""
    PROTO, LEVEL = '3.1.1', 4


class Proto5(Daemon):
    """MQTT_PROTOCOL auto / 5 / 3.1.1 against 3.1.1-only, MQTT 5-only and dual brokers, and what an MQTT 5 broker may
    send: CONNACK properties, DISCONNECT, AUTH, a topic alias, malformed properties, a refused subscription."""

    def hint(self):
        try:
            return (self.d / 'hint').read_text(encoding="utf-8").strip()
        except OSError:
            return None

    def levels(self, b):
        with b.lock:
            return [c['level'] for c in b.connects]

    def test_auto_falls_back_to_3_1_1_on_a_3_1_1_broker_and_remembers_it(self):
        b = self.start(broker=Broker(levels=(4,)))
        self.assertTrue(b.wait(lambda b: b.subs and b.pub('cam1/availability')))
        self.assertEqual(self.levels(b), [5, 4])
        self.assertEqual(b.subs, [('cam1/command', 0)])
        self.assertEqual(self.status(), ['ok'])
        self.assertEqual(self.hint(), '3.1.1')
        log = self.log()
        self.assertIn('speaks only 3.1.1 (CONNACK 1) at MQTT 5: trying MQTT 3.1.1', log)
        self.assertIn('protocol=3.1.1', log)
        b.drop()                                                                    # the same process stays on 3.1.1
        self.assertTrue(b.wait(lambda b: len(b.subs) == 2))
        self.assertEqual(self.levels(b), [5, 4, 4])
        self.proc.terminate()
        self.proc.wait(5)
        b.close()
        b2 = self.start(broker=Broker(levels=(4,)))                                # a restart starts at the hint's level
        self.assertTrue(b2.wait(lambda b: b.subs))
        self.assertEqual(self.levels(b2), [4])
        self.assertIn('first try MQTT 3.1.1', self.log())

    def test_auto_falls_back_when_the_broker_closes_before_any_connack(self):
        # a guess (a broker restarting, a forged reset...): 3.1.1 for that connection, not remembered, MQTT 5 again next
        b = self.start(broker=Broker(script=['close']))
        self.assertTrue(b.wait(lambda b: b.subs))
        self.assertEqual(self.levels(b), [5, 4])
        self.assertIn('closed the connection before any CONNACK', self.log())
        self.assertIn('MQTT 3.1.1 used for this connection only', self.log())
        self.assertIsNone(self.hint())
        b.drop()
        self.assertTrue(b.wait(lambda b: len(b.subs) == 2))
        self.assertEqual(self.levels(b), [5, 4, 5])
        self.assertEqual(self.hint(), '5')

    def test_a_broker_that_keeps_closing_at_mqtt5_is_taken_for_3_1_1_after_three_connections(self):
        b = self.start(broker=Broker(script=['close', None, 'close', None, 'close', None]))
        for n in (1, 2, 3):
            self.assertTrue(b.wait(lambda b: len(b.subs) == n))
            if n == 3:
                break
            self.assertIsNone(self.hint())
            time.sleep(0.2)
            b.drop()
        self.assertEqual(self.hint(), '3.1.1')
        b.drop()
        self.assertTrue(b.wait(lambda b: len(b.subs) == 4))
        self.assertEqual(self.levels(b), [5, 4, 5, 4, 5, 4, 4])

    def test_a_silent_broker_at_mqtt5_gets_one_3_1_1_try(self):
        # TCP open, no CONNACK to the MQTT 5 CONNECT (a proxy, a broker that ignores unknown versions): after the
        # CONNACK time limit (10 s), 3.1.1 at once, as a guess
        b = self.start(broker=Broker(script=['silent']))
        self.assertTrue(b.wait(lambda b: b.subs, 25))
        self.assertEqual(self.levels(b), [5, 4])
        self.assertIn('did not answer the MQTT 5 CONNECT in time', self.log())
        self.assertEqual(self.status(), ['ok'])
        self.assertIsNone(self.hint())

    def test_an_early_close_at_both_levels_starts_the_next_round_at_mqtt_5(self):
        b = self.start(broker=Broker(script=['close', 'close']))                  # e.g. a broker still starting
        self.assertTrue(b.wait(lambda b: b.subs))
        self.assertEqual(self.levels(b), [5, 4, 5])
        self.assertEqual(self.hint(), '5')

    def test_an_mqtt5_only_broker_after_a_3_1_1_hint(self):
        (self.d / 'hint').write_text('3.1.1\n')
        b = self.start(broker=Broker(levels=(5,)))
        self.assertTrue(b.wait(lambda b: b.subs))
        self.assertEqual(self.levels(b), [4, 5])
        self.assertEqual(self.hint(), '5')
        self.assertEqual(self.status(), ['ok'])

    def test_a_3_1_1_broker_refusing_the_login_does_not_loop_between_levels(self):
        b = self.start(broker=Broker(levels=(4,), connack=[4, 4, 4, 4]))
        self.assertTrue(b.wait(lambda b: len(b.connects) >= 4, 15))
        self.assertEqual(self.levels(b)[:4], [5, 4, 4, 4])
        time.sleep(0.2)
        self.assertEqual(self.status(), ['fail', '4'])
        self.assertEqual(self.log().count('trying MQTT'), 1)

    def test_forced_levels_never_switch(self):
        b = self.start(broker=Broker(levels=(4,)), MQTT_PROTOCOL='5')
        self.assertTrue(b.wait(lambda b: len(b.connects) >= 2))
        time.sleep(0.2)
        self.assertEqual(set(self.levels(b)), {5})
        self.assertEqual(self.status(), ['fail', '1'])
        self.assertIn('speaks only MQTT 3.1.1 (MQTT_PROTOCOL=5', self.log())
        self.assertFalse(b.subs)
        self.assertIsNone(self.hint())
        self.proc.terminate()
        self.proc.wait(5)
        b.close()
        b = self.start(broker=Broker(levels=(5,)), MQTT_PROTOCOL='3.1.1')
        self.assertTrue(b.wait(lambda b: len(b.connects) >= 2))
        time.sleep(0.2)
        self.assertEqual(set(self.levels(b)), {4})
        self.assertEqual(self.status(), ['fail', '132'])                           # the MQTT 5 broker's 0x84, in decimal
        self.assertIsNone(self.hint())

    def test_connack_properties_are_honoured(self):
        props = (b'\x13' + (4).to_bytes(2, 'big') + b'\x27' + (300).to_bytes(4, 'big') + b'\x25\x00'
                 + b'\x1f\x00\x02ok' + b'\x26\x00\x01k\x00\x01v' + b'\x22\x00\x0a' + b'\x12\x00\x03abc')
        b = self.start(broker=Broker(connack_props=props))
        self.assertTrue(b.wait(lambda b: b.subs and b.pub('cam1/availability')))
        self.assertEqual(b.pub('cam1/availability')[0][1:], (b'online', False))   # Retain Available 0: no RETAIN
        fd = os.open(self.d / 'fifo', os.O_WRONLY | os.O_NONBLOCK)
        for _ in range(3):
            os.write(fd, b'P0cam1/big\x00' + b'x' * 400 + b'\x00')
        os.write(fd, b'P0cam1/small\x00ok\x00')
        os.close(fd)
        self.assertTrue(b.wait(lambda b: b.pub('cam1/small')))
        self.assertFalse(b.pub('cam1/big'))                                         # over the Maximum Packet Size of 300
        self.assertEqual(self.log().count("over the broker's maximum packet size 300"), 1)   # one line, not one per publish
        self.assertTrue(b.wait(lambda b: 'ping' in b.log, 5))                       # Server Keep Alive 4 s: a ping every 2 s
        self.assertIn('keep alive of 4s', self.log())
        with b.lock:
            b.levels = (4,)                                                         # the broker is now a 3.1.1 one
        b.drop()
        self.assertTrue(b.wait(lambda b: len(b.connects) == 3 and len(b.pub('cam1/availability')) == 2))
        self.assertIn('3 publishes dropped on this connection', self.log())
        self.assertEqual([c['level'] for c in b.connects], [5, 5, 4])
        self.assertEqual(b.connects[1]['flags'] & 0x20, 0x20)                       # Retain Available held for one connection
        self.assertEqual(b.connects[2]['flags'] & 0x20, 0x20)                       # and never at 3.1.1
        self.assertEqual(b.pub('cam1/availability')[1][1:], (b'online', True))

    def test_retain_not_supported_connects_again_without_a_retained_will(self):
        b = self.start(broker=Broker(connack=[0x9A]))
        self.assertTrue(b.wait(lambda b: b.subs))
        self.assertEqual([c['flags'] & 0x20 for c in b.connects], [0x20, 0])
        self.assertEqual(self.status(), ['ok'])

    def test_what_an_mqtt5_broker_may_send_later(self):
        b = self.start()
        self.assertTrue(b.wait(lambda b: b.subs and b.pub('t/health')))
        n = [1]

        def again():                                                                # the daemon has connected again
            n[0] += 1
            self.assertTrue(b.wait(lambda b: len(b.subs) == n[0], 15), self.log())
            time.sleep(0.2)
        b.send_raw(b'\xe0\x02\x8e\x00')                                             # DISCONNECT 0x8E session taken over
        again()
        self.assertIn('DISCONNECT 142)', self.log())
        rs = b'\x1f' + (9).to_bytes(2, 'big') + b'moved\x01%sx'
        b.send_raw(b'\xe0' + varint(2 + len(rs)) + b'\x9d' + varint(len(rs)) + rs)  # server moved + Reason String
        again()
        self.assertIn('DISCONNECT 157: moved??sx): server moved', self.log())
        b.send_raw(b'\xf0\x00')                                                     # AUTH: not supported
        again()
        self.assertIn('AUTH (enhanced authentication is not supported)', self.log())
        b.send_publish('cam1/command', b'{"cmd":"alias"}', props=b'\x23\x00\x01')  # topic alias: none was allowed
        again()
        self.assertIn('topic alias', self.log())
        tb = b'cam1/command'                                                        # properties that overrun the packet
        body = len(tb).to_bytes(2, 'big') + tb + b'\x05\x26\x00\x01k\x00'
        b.send_raw(b'\x30' + varint(len(body)) + body)
        again()
        self.assertIn('malformed properties', self.log())
        self.assertFalse((self.d / 'cmds').exists())
        # a command with properties (content type, user property, payload format) runs
        b.send_publish('cam1/command', b'{"cmd":"props"}', props=b'\x03\x00\x04json\x26\x00\x01k\x00\x01v\x01\x01')
        self.assertTrue(b.wait(lambda b: b.pub('t/command/result')))
        self.assertEqual((self.d / 'cmds').read_text(encoding="utf-8"), '{"cmd":"props"}|mqtt\n')

    def test_a_refused_subscription_is_logged_once_and_publishing_goes_on(self):
        b = self.start(broker=Broker(suback_code=0x87))
        self.assertTrue(b.wait(lambda b: b.subs and b.pub('t/health')))
        b.drop()
        self.assertTrue(b.wait(lambda b: len(b.subs) == 2 and len(b.pub('cam1/availability')) == 2))
        time.sleep(0.3)
        self.assertEqual(self.log().count('refused the subscription to cam1/command (code 135)'), 1)
        self.assertEqual(self.status(), ['ok'])


# Daemon311 runs the protocol cases only; Proto5 only its own
_PROTO_CASES = {'test_connect_will_availability_subscribe_and_status', 'test_command_is_one_argument_and_its_results_are_published',
                'test_a_retained_command_is_ignored_and_a_live_one_runs', 'test_refused_login_is_in_the_status_file_then_recovers',
                'test_reconnects_after_the_broker_drops_and_after_a_bad_frame', 'test_keepalive_ping_and_dead_link',
                'test_sigterm_says_offline_and_cleans_up'}
for _n in [n for n in vars(Daemon) if n.startswith('test_')]:
    if _n not in _PROTO_CASES:
        setattr(Daemon311, _n, None)
    setattr(Proto5, _n, None)


@unittest.skipUnless(HAVE_CC, 'needs cc')
class Mqtt5Codec(unittest.TestCase):
    """src/mqttd/test_mqttd5.c: the packets byte for byte and the strict decoding, under AddressSanitizer when the
    compiler has it (every malformed input is a malloc'd copy of its exact size)."""

    def test_encoding_and_strict_decoding(self):
        with tempfile.TemporaryDirectory() as d:
            exe = str(Path(d) / 't')
            cmd = ['cc', '-O1', '-g', '-Wall', '-Wextra', '-std=gnu11', '-o', exe, str(ROOT / 'src/mqttd/test_mqttd5.c')]
            r = subprocess.run(cmd[:1] + ['-fsanitize=address,undefined', '-fno-sanitize-recover=all'] + cmd[1:],
                               capture_output=True, text=True)
            if r.returncode != 0:                                                   # no sanitizer runtime here
                r = subprocess.run(cmd, capture_output=True, text=True)
            self.assertEqual((r.returncode, r.stderr), (0, ''))
            r = subprocess.run([exe, d], capture_output=True, text=True, timeout=120)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn('test_mqttd5: all ok', r.stdout)


def sandbox(tmp):
    """The shell side with /mnt, /tmp and /var/run moved under tmp, a config and two shims (nc, sleep)."""
    mnt, t, run, shim = tmp / 'mnt', tmp / 'tmp', tmp / 'run', tmp / 'shim'
    for d in (mnt / 'config', t, run, shim, mnt / 'bin'):
        d.mkdir(parents=True, exist_ok=True)
    shutil.copytree(ROOT / 'scripts', mnt / 'scripts')
    (mnt / 'VERSION').write_text('3.0.1-test\n')
    (mnt / 'config' / 'mqtt.conf').write_text(
        'MQTT_ENABLE=1\nMQTT_HOST=broker.test\nMQTT_PORT=1883\nMQTT_CLIENT_ID=Cam-One\nMQTT_TOPIC_ROOT=cam/one\n'
        'MQTT_HA_DISCOVERY_ENABLE=1\nMQTT_HA_CAMERA_ENTITY_ENABLE=1\nMQTT_USER=u\nMQTT_PASSWORD=p\n')
    for f in (mnt / 'scripts').rglob('*'):
        if f.is_file():
            try:
                s = f.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            where = {'mnt': str(mnt), 'tmp': str(t), 'var/run': str(run)}
            s = re.sub(r'/(mnt|tmp|var/run)/', lambda m: where[m.group(1)] + '/', s)
            # busybox runs its own nc and sleep applets before looking at PATH: name the shims
            s = re.sub(r'\bnc -w', lambda m: str(shim) + '/nc -w', s)
            s = re.sub(r'(?<![\w/.-])sleep (?=[\d"$])', lambda m: str(shim) + '/sleep ', s)
            f.write_text(s)
    # nc: keeps what it is sent (one file per connection) and answers CONNACK "accepted"
    (shim / 'nc').write_text('#!/bin/sh\nn=$(ls "%s" | grep -c "^nc\\.")\ncat > "%s/nc.$(printf %%05d $n).bin"\n'
                             'printf "\\040\\002\\000\\000"\n' % (t, t))
    (shim / 'sleep').write_text('#!/bin/sh\nexit 0\n')
    for f in shim.iterdir():
        f.chmod(0o755)
    return mnt, t, shim


def sink_records(data):
    out = []
    parts = data.split(b'\x00')
    for i in range(0, len(parts) - 1, 2):
        head = parts[i]
        out.append((head[2:].decode(), parts[i + 1], head[1:2] == b'1'))
    return out


@unittest.skipUnless(HAVE_BASH, 'needs bash')
class Worker(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.mnt, self.tmp, self.shim = sandbox(self.d)
        self.script = self.mnt / 'scripts' / 'mqtt-bridge.sh'

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def run_script(self, *args, env=None, sink=False, timeout=120):
        e = dict(os.environ, PATH='%s:%s' % (self.shim, os.environ['PATH']), LC_ALL='C', **(env or {}))
        if sink:
            e['MQTT_SINK'] = '1'
            sinkf = self.d / 'sink.bin'
            r = subprocess.run([*SHELL, '-c', 'exec 3>"$1"; shift; exec "$@"', 'x', str(sinkf), *SHELL, str(self.script), *args],
                               env=e, stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout)
            return r, sinkf.read_bytes()
        return subprocess.run([*SHELL, str(self.script), *args], env=e, stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout), b''

    def forged(self):
        """(topic, payload, retain) of every PUBLISH the shell bridge piped to nc."""
        out = []
        for f in sorted(self.tmp.glob('nc.*.bin')):
            pkts, _ = parse_packets(f.read_bytes())
            for first, body in pkts:
                if first >> 4 == 3:
                    tp, i = mstr(body, 0)
                    out.append((tp.decode(), body[i:], bool(first & 1)))
        return out

    def test_print_config_gives_the_resolved_settings(self):
        r, _ = self.run_script('print-config', env={'MQTT_HOST_RESOLVED': ''})
        self.assertEqual(r.returncode, 0, r.stderr)
        kv = dict(l.split('=', 1) for l in r.stdout.decode().splitlines())
        self.assertEqual((kv['MQTT_ENABLE'], kv['MQTT_HOST'], kv['MQTT_PORT'], kv['MQTT_CLIENT_ID']), ('1', 'broker.test', '1883', 'Cam-One'))
        self.assertEqual((kv['MQTT_TOPIC_ROOT'], kv['MQTT_TOPIC_COMMAND']), ('cam/one', 'cam/one/command'))
        self.assertEqual((kv['MQTT_USER'], kv['MQTT_PASSWORD']), ('u', 'p'))
        for k in ('MQTT_HEALTH_INTERVAL_SECONDS', 'MQTT_KEEPALIVE_PING_SECONDS', 'MQTT_SUBSCRIBE_BACKOFF_INITIAL_SECONDS',
                  'MQTT_SUBSCRIBE_BACKOFF_MAX_SECONDS', 'MQTT_SUBSCRIBE_BACKOFF_MULTIPLIER', 'MQTT_CIRCUIT_BREAKER_THRESHOLD',
                  'MQTT_CIRCUIT_BREAKER_COOLDOWN_SECONDS'):
            self.assertRegex(kv[k], r'^\d+$')
        (self.mnt / 'config' / 'mqtt.conf').write_text('MQTT_ENABLE=0\n')
        r, _ = self.run_script('print-config', env={'MQTT_HOST_RESOLVED': 'h'})
        self.assertIn('MQTT_ENABLE=0', r.stdout.decode())
        self.assertIn('MQTT_HOST=h', r.stdout.decode())                              # the daemon's resolved host wins
        self.assertIn('MQTT_PROTOCOL=auto\n', r.stdout.decode())                     # absent: auto
        for value, given in (('5', '5'), ('3.1.1', '3.1.1'), ('auto', 'auto'), ('4', 'auto'), ('v5;x', 'auto')):
            (self.mnt / 'config' / 'mqtt.conf').write_text('MQTT_ENABLE=1\nMQTT_PROTOCOL=%s\n' % value)
            r, _ = self.run_script('print-config', env={'MQTT_HOST_RESOLVED': 'h'})
            self.assertIn('\nMQTT_PROTOCOL=%s\n' % given, r.stdout.decode(), value)

    def test_discovery_is_identical_through_the_daemon_sink_and_the_forged_packets(self):
        env = {'MQTT_HOST_RESOLVED': 'broker.test'}
        r, data = self.run_script('discovery', env=env, sink=True)
        self.assertEqual(r.returncode, 0)
        via_sink = [x for x in sink_records(data) if x[0].startswith('homeassistant/')]
        r, _ = self.run_script('discovery', env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        via_nc = [x for x in self.forged() if x[0].startswith('homeassistant/')]
        self.assertGreater(len(via_sink), 40)
        self.assertEqual(via_sink, via_nc)                                           # same topics, bytes, retain flags, order
        topics = [x[0] for x in via_sink]
        for t in ('homeassistant/sensor/Cam-One/cpu/config', 'homeassistant/switch/Cam-One/ir_led/config',
                  'homeassistant/switch/Cam-One/local_recording/config', 'homeassistant/switch/Cam-One/flip/config',
                  'homeassistant/switch/Cam-One/mirror/config', 'homeassistant/select/Cam-One/isp_power_hz/config',
                  'homeassistant/button/Cam-One/reboot/config', 'homeassistant/camera/Cam-One/live/config',
                  'homeassistant/select/Cam-One/profile/config'):
            self.assertIn(t, topics)
        self.assertTrue(all(x[2] for x in via_sink))                                 # discovery is retained
        import json
        if SHELL[0] == 'busybox':
            for _, payload, _ in via_sink:
                if payload:
                    self.assertEqual(json.loads(payload)['dev']['ids'], ['Cam-One'])

    def test_admin_cmds_off_refuses_telnet_ftp_reboot_from_mqtt_only(self):
        import json
        env = {'MQTT_HOST_RESOLVED': 'x'}
        conf = self.mnt / 'config' / 'mqtt.conf'
        base = conf.read_text(encoding="utf-8")
        (self.mnt / 'controlscripts').mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / 'controlscripts/privacy', self.mnt / 'controlscripts/privacy')
        priv = self.mnt / 'controlscripts/privacy'
        priv.write_text(priv.read_text(encoding="utf-8").replace('/tmp/', str(self.tmp) + '/').replace('/mnt/', str(self.mnt) + '/'))
        priv.chmod(0o755)
        (self.mnt / 'config/boot.conf').write_text('PRIVACY_SCREEN=0\n')

        def result(payload, source='mqtt'):
            (self.tmp / 'mqtt_cmd_last').unlink(missing_ok=True)
            r, data = self.run_script('command', payload, source, env=env, sink=True)
            recs = dict((k, v) for k, v, _ in sink_records(data))
            return json.loads(recs['cam/one/command/result']) if 'cam/one/command/result' in recs else None, r

        conf.write_text(base + '\nMQTT_ADMIN_CMDS=0\n')
        for c in ('reboot', 'telnet', 'ftp'):
            res, r = result('{"cmd":"%s","value":"on"}' % c)
            self.assertIsNotNone(res, (c, r.stderr))
            self.assertFalse(res['ok'], c)
            self.assertEqual(res['status'], 'refused', res)
            self.assertIn('MQTT_ADMIN_CMDS=0', res['detail'])
        res, _ = result('{"cmd":"privacy","value":"on"}')                           # the other commands keep working
        self.assertTrue(res['ok'])
        res, _ = result('{"cmd":"telnet","value":"on"}', 'local')                   # only what comes over MQTT is refused
        self.assertNotEqual((res or {}).get('status'), 'refused')
        for conf_text in (base, base + '\nMQTT_ADMIN_CMDS=1\n'):                    # key absent or 1: unchanged
            conf.write_text(conf_text)
            res, _ = result('{"cmd":"ftp","value":"on"}')
            self.assertNotEqual((res or {}).get('status'), 'refused')
            res, _ = result('{"cmd":"telnet","value":"off"}')
            self.assertNotEqual((res or {}).get('status'), 'refused')

    def test_admin_cmds_off_withdraws_the_reboot_button_of_the_shell_discovery(self):
        conf = self.mnt / 'config' / 'mqtt.conf'
        base = conf.read_text(encoding="utf-8")
        env = {'MQTT_HOST_RESOLVED': 'x'}
        want = 'homeassistant/button/Cam-One/reboot/config'
        for text, kept in ((base, True), (base + '\nMQTT_ADMIN_CMDS=1\n', True), (base + '\nMQTT_ADMIN_CMDS=0\n', False)):
            conf.write_text(text)
            r, data = self.run_script('discovery', env=env, sink=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            recs = dict((k, v) for k, v, _ in sink_records(data))
            self.assertIn(want, recs)
            self.assertEqual(recs[want] != b'', kept)                                # empty retained payload = entity removed
            self.assertIn('homeassistant/button/Cam-One/snapshot/config', recs)

    def test_publish_modes_use_the_fifo_of_a_live_daemon_else_the_one_shot_connection(self):
        fifo, pid = self.tmp / 'mqtt-bridge.pub', self.d / 'run' / 'tc100-mqttd.pid'
        os.mkfifo(fifo)
        fd = os.open(fifo, os.O_RDWR | os.O_NONBLOCK)
        # stale FIFO, no pid file: one-shot connection (nc shim), nothing in the FIFO
        r, _ = self.run_script('publish', 'event', '{"a":1}', '0', env={'MQTT_HOST_RESOLVED': 'x'})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.forged(), [('cam/one/event', b'{"a":1}', False)])
        with self.assertRaises(BlockingIOError):
            os.read(fd, 100)
        # live "daemon" (this test process): the record goes to the FIFO, no connection
        pid.write_text('%d\n' % os.getpid())
        for f in self.tmp.glob('nc.*.bin'):
            f.unlink()
        r, _ = self.run_script('publish', 'motion/state', 'ON', '1', env={'MQTT_HOST_RESOLVED': 'x'})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(os.read(fd, 1000), b'P1cam/one/motion/state\x00ON\x00')
        self.assertEqual(self.forged(), [])
        # a dead pid is not trusted
        pid.write_text('999999\n')
        r, _ = self.run_script('publish', 'event', 'z', '0', env={'MQTT_HOST_RESOLVED': 'x'})
        self.assertEqual(self.forged(), [('cam/one/event', b'z', False)])
        os.close(fd)

    def test_worker_modes_startup_health_and_log_event(self):
        r, data = self.run_script('startup', env={'MQTT_HOST_RESOLVED': 'x'}, sink=True)
        topics = [x[0] for x in sink_records(data)]
        self.assertIn('cam/one/event', topics)                                       # bridge.start
        self.assertTrue(any(t.startswith('homeassistant/') for t in topics))
        self.assertLess(max(i for i, t in enumerate(topics) if t.startswith('homeassistant/')), topics.index('cam/one/event'))
        r, data = self.run_script('health-cycle', env={'MQTT_HOST_RESOLVED': 'x'}, sink=True)
        recs = {x[0]: x for x in sink_records(data)}
        self.assertIn('cam/one/health', recs)
        self.assertTrue(recs['cam/one/health'][2])                                   # retained
        self.assertTrue(recs['cam/one/health'][1].startswith(b'{'))
        self.assertEqual(self.forged(), [])                                          # nothing went to nc in sink mode

    def test_commands_privacy_recording_flip_mirror_and_antiflicker(self):
        import json
        (self.mnt / 'controlscripts').mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / 'controlscripts/privacy', self.mnt / 'controlscripts/privacy')
        priv = self.mnt / 'controlscripts/privacy'
        priv.write_text(priv.read_text(encoding="utf-8").replace('/tmp/', str(self.tmp) + '/').replace('/mnt/', str(self.mnt) + '/'))
        priv.chmod(0o755)
        (self.mnt / 'config/boot.conf').write_text('REC_LOCAL=0\nPRIVACY_SCREEN=0\n')
        (self.mnt / 'config/rtspserver.conf').write_text('imageflip=0\n')

        env = {'MQTT_HOST_RESOLVED': 'x'}
        for step, payload in enumerate((
            '{"cmd":"privacy","value":"on"}',
            '{"cmd":"local_recording","value":"on"}',
            '{"cmd":"flip","value":"on"}',
            '{"cmd":"mirror","value":"on"}',
            '{"cmd":"isp_power_hz","value":"auto"}',
        )):
            (self.tmp / 'mqtt_cmd_last').unlink(missing_ok=True)
            r, data = self.run_script('command', payload, 'mqtt', env=env, sink=True)
            self.assertEqual(r.returncode, 0, (step, payload, r.stderr))
            recs = dict((k, v) for k, v, _ in sink_records(data))
            self.assertIn('cam/one/command/result', recs)
            self.assertTrue(json.loads(recs['cam/one/command/result'])['ok'], payload)

        r, data = self.run_script('health-cycle', env=env, sink=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        recs = dict((k, v) for k, v, _ in sink_records(data))
        health = json.loads(recs['cam/one/health'])
        self.assertEqual((health['privacy_on'], health['rec_local_on'], health['flip_on'], health['mirror_on']), (1, 1, 1, 1))
        isp = json.loads(recs['cam/one/isp/state'])
        self.assertEqual(isp['conf']['POWER_HZ'], 'auto')

        # Turn flip off while mirror stays on -> imageflip=2 (flip_on=0, mirror_on=1), and disable privacy & recording
        for payload in ('{"cmd":"flip","value":"off"}', '{"cmd":"privacy","value":"off"}', '{"cmd":"local_recording","value":"off"}'):
            (self.tmp / 'mqtt_cmd_last').unlink(missing_ok=True)
            r, _ = self.run_script('command', payload, 'mqtt', env=env, sink=True)
            self.assertEqual(r.returncode, 0, (payload, r.stderr))
        r, data = self.run_script('health-cycle', env=env, sink=True)
        health = json.loads(dict((k, v) for k, v, _ in sink_records(data))['cam/one/health'])
        self.assertEqual((health['privacy_on'], health['rec_local_on'], health['flip_on'], health['mirror_on']), (0, 0, 0, 1))


    def test_osd_note_keeps_its_case(self):
        """[rc12] found on IPCAM1 through the broker: every command value was lowercased, the OSD note too
        ("Cuisine 21.5°C" shown as "cuisine 21.5°c"); the filter still drops ` ; < > and an empty value clears"""
        note = self.d / 'osd_note'
        env = {'MQTT_HOST_RESOLVED': 'x', 'MQTT_OSD_NOTE_FILE': str(note)}
        (self.tmp / 'mqtt_cmd_last').unlink(missing_ok=True)
        r, data = self.run_script('command', '{"cmd":"osd_note","value":"Cuisine 21.5°C;`reboot`<b>"}', 'mqtt', env=env, sink=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(note.read_text(encoding='utf-8'), 'Cuisine 21.5°Crebootb\n')
        recs = dict((k, v) for k, v, _ in sink_records(data))
        self.assertTrue(json.loads(recs['cam/one/command/result'])['ok'])
        (self.tmp / 'mqtt_cmd_last').unlink(missing_ok=True)
        r, _ = self.run_script('command', '{"cmd":"osd_note","value":""}', 'mqtt', env=env, sink=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(note.exists())
        (self.tmp / 'mqtt_cmd_last').unlink(missing_ok=True)
        r, _ = self.run_script('command', '{"cmd":"flip","value":"ON"}', 'mqtt', env=env, sink=True)
        self.assertEqual(r.returncode, 0, r.stderr)              # the other commands still take "ON" as "on"

HAVE_BUSYBOX = shutil.which('busybox') is not None

BASE_CONF = {'MQTT_ENABLE': '1', 'MQTT_HOST': 'broker.test', 'MQTT_PORT': '1883', 'MQTT_CLIENT_ID': 'Cam-One',
             'MQTT_TOPIC_ROOT': 'cam/one', 'MQTT_HA_DISCOVERY_ENABLE': '1', 'MQTT_HA_CAMERA_ENTITY_ENABLE': '1',
             'MQTT_USER': 'u', 'MQTT_PASSWORD': 'p', 'MQTT_DISCOVERY_IMPL': 'c'}

# name: (mqtt.conf changes, host name, /mnt/VERSION or None for no file, remove isp-tune.sh)
PARITY_CASES = {
    'defaults': ({}, 'cam-host', '3.0.1-test', False),
    'prefix changed and cleaned up': ({'MQTT_HA_DISCOVERY_PREFIX': '/My Prefix!/ha//'}, 'cam-host', '3.0.1-test', False),
    'camera entity off': ({'MQTT_HA_CAMERA_ENTITY_ENABLE': '0'}, 'cam-host', '3.0.1-test', False),
    'camera entity from snapshots on events': ({'MQTT_HA_CAMERA_ENTITY_ENABLE': '0', 'MQTT_SNAPSHOT_ON_EVENT': '1'}, 'cam-host', '3.0.1-test', False),
    'no image tuning script': ({}, 'cam-host', '3.0.1-test', True),
    'discovery disabled': ({'MQTT_HA_DISCOVERY_ENABLE': '0'}, 'cam-host', '3.0.1-test', False),
    'admin commands off': ({'MQTT_ADMIN_CMDS': '0'}, 'cam-host', '3.0.1-test', False),
    'device name needing escapes': ({}, 'Cam "Front"\\Door\tx 100% %s %d', '3.0.1-test', False),
    'quote before a backslash (quirk of json_escape)': ({}, 'a"b\\c', '3.0.1-test', False),
    'client id and root with odd characters': ({'MQTT_CLIENT_ID': 'My Cam#1!', 'MQTT_TOPIC_ROOT': 'cam/"q"/x'}, 'cam-host', '3.0.1-test', False),
    'explicit command topic and version': ({'MQTT_TOPIC_COMMAND': 'cmd/\\"x'}, 'cam-host', 'v "1"', False),
    'identity from the host name': ({'MQTT_CLIENT_ID': 'tc100-camera', 'MQTT_TOPIC_ROOT': 'tc100/camera'}, 'CAMERA 2', None, False),
    'empty host name and no version': ({}, '', None, False),
}


@unittest.skipUnless(HAVE_CC and HAVE_BUSYBOX, 'needs cc and busybox (the printf of the camera shell)')
class DiscoveryParity(unittest.TestCase):
    """MQTT_DISCOVERY_IMPL=c: the discovery of tc100-mqttd is, record by record, the one of the shell script."""

    @classmethod
    def setUpClass(cls):
        cls.bd = Path(tempfile.mkdtemp())
        cls.bin = cls.bd / 'tc100-mqttd'
        r = subprocess.run(['cc', '-O1', '-Wall', '-Wextra', '-std=gnu11', '-o', str(cls.bin), str(ROOT / 'src/mqttd/mqttd.c')],
                           capture_output=True, text=True)
        assert r.returncode == 0 and not r.stderr, r.stderr

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.bd, ignore_errors=True)

    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.mnt, self.tmp, self.shim = sandbox(self.d)
        self.hostfile = self.d / 'hostname'
        for f in (self.mnt / 'scripts').rglob('*'):
            if f.is_file():
                try:
                    f.write_text(f.read_text(encoding="utf-8").replace('/proc/sys/kernel/hostname', str(self.hostfile)))
                except UnicodeDecodeError:
                    pass
        self.script = self.mnt / 'scripts' / 'mqtt-bridge.sh'
        self.wrapper = self.d / 'bridge'
        self.wrapper.write_text('#!/bin/sh\nexec busybox ash "%s" "$@"\n' % self.script)
        self.wrapper.chmod(0o755)
        self.env = dict(os.environ, PATH='%s:%s' % (self.shim, os.environ['PATH']), LC_ALL='C', MQTT_HOST_RESOLVED='broker.test')

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def configure(self, conf, host, version, no_isp):
        c = dict(BASE_CONF)
        c.update(conf)
        (self.mnt / 'config' / 'mqtt.conf').write_text(''.join("%s='%s'\n" % kv for kv in c.items()))
        self.hostfile.write_text(host + '\n')
        if version is None:
            (self.mnt / 'VERSION').unlink()
        else:
            (self.mnt / 'VERSION').write_text(version + '\n')
        if no_isp:
            (self.mnt / 'scripts' / 'isp-tune.sh').unlink()

    def print_config(self):
        r = subprocess.run([str(self.wrapper), 'print-config'], env=self.env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def shell_run(self, *args, name='sink.bin'):
        sinkf = self.d / name
        r = subprocess.run(['busybox', 'ash', '-c', 'exec 3>"$1"; shift; exec "$@"', 'x', str(sinkf), 'busybox', 'ash', str(self.script), *args],
                           env=dict(self.env, MQTT_SINK='1'), stdin=subprocess.DEVNULL, capture_output=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr)
        return sink_records(sinkf.read_bytes())

    def c_records(self):
        out = self.d / 'c.bin'
        r = subprocess.run([str(self.bin), '-s', str(self.wrapper), '-l', str(self.d / 'log'), '-D', str(out)], env=self.env,
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr)
        return sink_records(out.read_bytes())

    def test_same_topics_payloads_and_retain_flags_as_the_shell(self):
        for name, case in PARITY_CASES.items():
            with self.subTest(name):
                shutil.rmtree(self.d, ignore_errors=True)
                self.setUp()
                self.configure(*case)
                kv = dict(l.split('=', 1) for l in self.print_config().splitlines())
                self.assertEqual(kv['MQTT_DISCOVERY_IMPL'], 'c')
                prefix = kv['HA_DISCOVERY_PREFIX']
                sh = [x for x in self.shell_run('discovery') if x[0].startswith(prefix + '/')]
                c = self.c_records()
                self.assertEqual(c, sh)                                              # same records, same order
                if name == 'discovery disabled':
                    self.assertEqual(c, [])
                else:
                    self.assertGreaterEqual(len(c), 43)
                    self.assertTrue(all(x[2] for x in c))                            # discovery is retained

    def test_payloads_are_json_and_the_features_add_and_remove_entities(self):
        import json
        self.configure({}, 'cam-host', '3.0.1-test', False)
        full = self.c_records()
        for _, payload, _ in full:
            if payload:
                self.assertEqual(json.loads(payload)['dev']['ids'], ['Cam-One'])
        shutil.rmtree(self.d, ignore_errors=True)
        self.setUp()
        self.configure({'MQTT_HA_CAMERA_ENTITY_ENABLE': '0'}, 'cam-host', '3.0.1-test', True)
        lean = self.c_records()
        gone = {x[0] for x in full} - {x[0] for x in lean}
        self.assertEqual(gone, {'homeassistant/camera/Cam-One/live/config', 'homeassistant/select/Cam-One/isp_power_hz/config',
                                'homeassistant/switch/Cam-One/isp_tune/config'} |
                         {'homeassistant/number/Cam-One/isp_%s/config' % k for k in
                          ('brightness', 'contrast', 'saturation', 'sharpness', 'denoise', 'hue', 'exposure_max_pct')})

    def test_print_config_gives_the_discovery_values_only_for_the_c_implementation(self):
        self.configure({'MQTT_DISCOVERY_IMPL': 'sh'}, 'cam-host', '3.0.1-test', False)
        out = self.print_config()
        self.assertIn('MQTT_DISCOVERY_IMPL=sh\n', out)
        self.assertNotIn('HA_NODE_ID', out)
        self.configure({'MQTT_DISCOVERY_IMPL': 'C'}, 'cam-host', '3.0.1-test', False)     # only the exact value "c" switches
        self.assertIn('MQTT_DISCOVERY_IMPL=sh\n', self.print_config())
        self.configure({}, 'cam-host', '3.0.1-test', False)
        out = self.print_config()
        self.assertIn('HA_ADMIN_CMDS=1\n', out)
        self.configure({'MQTT_ADMIN_CMDS': '0'}, 'cam-host', '3.0.1-test', False)
        self.assertIn('HA_ADMIN_CMDS=0\n', self.print_config())
        self.configure({}, 'cam-host', '3.0.1-test', False)
        for line in ('MQTT_DISCOVERY_IMPL=c', 'HA_DISCOVERY=1', 'HA_DISCOVERY_PREFIX=homeassistant', 'HA_NODE_ID=Cam-One',
                     'HA_DEVICE_NAME=cam-host', 'HA_SW=3.0.1-test', 'HA_CAMERA=1', 'HA_ISP=1'):
            self.assertIn(line + '\n', out)

    def test_startup_nodisc_publishes_no_discovery_and_startup_still_does(self):
        self.configure({}, 'cam-host', '3.0.1-test', False)
        for arg, expect in (('nodisc', False), ('', True)):
            topics = [x[0] for x in self.shell_run('startup', arg, name='s%d.bin' % expect)]
            self.assertEqual(any(t.startswith('homeassistant/') for t in topics), expect)
            self.assertIn('cam/one/event', topics)                                   # the start event is still the script's


class Wiring(unittest.TestCase):
    """The switch, the build and the packaging: static checks (the shell runs under sh -n)."""

    def test_switch_in_mqtt_conf_and_in_the_service_script(self):
        dist = (ROOT / 'config/mqtt.conf.dist').read_text(encoding="utf-8")
        self.assertIn('\nMQTT_BRIDGE_IMPL=c\n', dist)                               # c is the default now (tc100-mqttd)
        cs = (ROOT / 'controlscripts/mqtt-bridge').read_text(encoding="utf-8")
        self.assertIn('BIN=/mnt/tc100test/tc100-mqttd', cs)
        self.assertIn('\nMQTT_DISCOVERY_IMPL=c\n', dist)                          # the C discovery by default since the rc28
        self.assertIn('[ "$MQTT_BRIDGE_IMPL" = c ]', cs)
        self.assertIn('[ -x "$BIN" ]', cs)                                           # no binary: shell bridge
        self.assertIn('echo "$!" > "$PIDFILE"', cs)                                  # same pid file for health/watchdog
        self.assertEqual(subprocess.run(['sh', '-n', str(ROOT / 'controlscripts/mqtt-bridge')]).returncode, 0)
        self.assertEqual(subprocess.run(['sh', '-n', str(ROOT / 'scripts/mqtt-bridge.sh')]).returncode, 0)

    def test_mqtt_protocol_setting_is_documented_validated_and_checked_with_real_brokers(self):
        self.assertIn('\nMQTT_PROTOCOL=auto\n', (ROOT / 'config/mqtt.conf.dist').read_text(encoding='utf-8'))
        code = '. %s; for v in auto 5 3.1.1; do tc_normalize_and_validate mqtt_protocol "$v" || exit 1; done; ' \
               'for v in 4 3 "" mqttv5 "5 "; do tc_normalize_and_validate mqtt_protocol "$v" && exit 2; done; exit 0' \
               % (ROOT / 'scripts/config-transaction.sh')
        self.assertEqual(subprocess.run(['sh', '-c', code]).returncode, 0)
        self.assertIn('MQTT_PROTOCOL mqtt_protocol', (ROOT / 'scripts/config-transaction.sh').read_text(encoding='utf-8'))
        api = (ROOT / 'scripts/action.d/integrations.sh').read_text(encoding='utf-8')
        self.assertIn('rewrite_config /mnt/config/mqtt.conf MQTT_PROTOCOL "$mqtt_protocol"', api)
        sh = ROOT / 'tests/docker/mqtt5-brokers.sh'                               # real brokers, run by hand (Docker)
        self.assertEqual(subprocess.run(['sh', '-n', str(sh)]).returncode, 0)
        self.assertIn('eclipse-mosquitto:2', sh.read_text(encoding='utf-8'))

    def test_built_by_ci_and_packaged(self):
        wf = (ROOT / '.github/workflows/build-kernel-linux66.yml').read_text(encoding="utf-8")
        self.assertIn('make -C src/mqttd CROSS=arm-linux-gnueabi-', wf)
        self.assertIn('cp src/mqttd/tc100-mqttd $P/', wf)
        self.assertIn('"$PACK/tc100-mqttd"', (ROOT / 'v3/build-stack.sh').read_text(encoding="utf-8"))
        self.assertIn('src/mqttd', (ROOT / 'tests/docker/local-ci.sh').read_text(encoding="utf-8"))

    def test_daemon_has_no_shell_string_and_no_credentials(self):
        src = (ROOT / 'src/mqttd/mqttd.c').read_text(encoding="utf-8")
        for bad in ('system(', 'popen(', 'execl(', 'execlp(', 'sh -c', ' stat(', 'fstat('):
            self.assertNotIn(bad, src)
        self.assertEqual(src.count('execv('), 1)                                     # argv vector only
        self.assertNotIn('C.pass)', src.replace('put_str(&p, C.pass)', ''))          # the password is only sent in CONNECT


if __name__ == '__main__':
    unittest.main()
