"""Shared helpers for tests/test_tc100rtsp*.py (not a test module itself)."""
import base64
import hashlib
import math
import os
import re
import select
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


SRC = ROOT / 'src' / 'tc100rtsp'


def boxes(b, start, end):
    """(type, data_start, box_end) of the ISO boxes in b[start:end]"""
    i = start
    while i < end:
        size, typ = struct.unpack('>I4s', b[i:i + 8])
        d = i + 8
        if size == 1:
            size = struct.unpack('>Q', b[d:d + 8])[0]
            d += 8
        if size < 8 or i + size > end:
            raise ValueError('box %r at %d runs past its parent' % (typ, i))
        yield typ.decode('latin-1'), d, i + size
        i += size


def child(b, d, e, *path):
    """data range of the box found by following path from b[d:e]"""
    for want in path:
        for typ, cd, ce in boxes(b, d, e):
            if typ == want:
                d, e = cd, ce
                break
        else:
            return None
    return d, e


class Mp4:
    """fragmented MP4: ftyp, moov, then moof + mdat pairs"""
    def __init__(self, path):
        b = path.read_bytes()
        self.b = b
        top = list(boxes(b, 0, len(b)))
        assert top[0][0] == 'ftyp' and b[top[0][1]:top[0][1] + 4] == b'isom', 'ftyp isom first'
        assert top[1][0] == 'moov'
        self.moov = top[1][1:]
        self.frags = []                                     # (moof start, moof range, mdat data range)
        rest = top[2:]
        assert len(rest) % 2 == 0, 'moof/mdat pairs'
        for k in range(0, len(rest), 2):
            mo, md = rest[k], rest[k + 1]
            assert mo[0] == 'moof' and md[0] == 'mdat'
            self.frags.append((mo[1] - 8, mo[1:], md[1:]))
        assert child(b, *self.moov, 'mvex', 'trex'), 'fragments announced'

    def timescale(self):
        d, _ = child(self.b, *self.moov, 'trak', 'mdia', 'mdhd')
        return struct.unpack('>I', self.b[d + 12:d + 16])[0]

    def track(self):
        """sample entry type, its avcC / hvcC payload, width, height"""
        d, e = child(self.b, *self.moov, 'trak', 'mdia', 'minf', 'stbl', 'stsd')
        typ, sd, se = next(boxes(self.b, d + 8, e))         # stsd: version/flags + entry count
        w, h = struct.unpack('>HH', self.b[sd + 24:sd + 28])
        cfg = child(self.b, sd + 78, se, 'hvcC' if typ == 'hvc1' else 'avcC')
        return typ, self.b[cfg[0]:cfg[1]], w, h

    def samples(self):
        """(time_ms, key, nal types) per sample; checks sequence numbers, data offsets and the NAL length framing"""
        out, seq = [], 0
        for start, (md, me), (dd, de) in self.frags:
            f = child(self.b, md, me, 'mfhd')
            n = struct.unpack('>I', self.b[f[0] + 4:f[0] + 8])[0]
            assert n == seq + 1, 'fragment numbers'
            seq = n
            t = child(self.b, md, me, 'traf', 'tfdt')
            assert self.b[t[0]] == 1
            base = struct.unpack('>Q', self.b[t[0] + 4:t[0] + 12])[0]
            r = child(self.b, md, me, 'traf', 'trun')
            flags = struct.unpack('>I', self.b[r[0]:r[0] + 4])[0] & 0xffffff
            assert flags == 0x701
            count, off = struct.unpack('>Ii', self.b[r[0] + 4:r[0] + 12])
            assert start + off == dd, 'data offset points at the mdat payload'
            i, t90 = dd, base
            for k in range(count):
                dur, size, sf = struct.unpack('>III', self.b[r[0] + 12 + 12 * k:r[0] + 24 + 12 * k])
                end, nals = i + size, []
                while i < end:
                    ln = struct.unpack('>I', self.b[i:i + 4])[0]
                    assert ln > 0 and i + 4 + ln <= end, 'NAL length framing'
                    nals.append(self.b[i + 4])
                    i += 4 + ln
                assert i == end
                out.append((t90 * 1000 // 90000, sf == 0x02000000, nals))
                t90 += dur
            assert i <= de, 'the samples stay inside the mdat (audio follows them)'
            assert (t90 - base) <= 90000 + 9000, 'one fragment per second at most'
        return out


def alaw_decode(a):
    a ^= 0x55
    t = (a & 0x0f) << 4
    seg = (a & 0x70) >> 4
    if seg == 0:
        t += 8
    elif seg == 1:
        t += 0x108
    else:
        t = (t + 0x108) << (seg - 1)
    return t if a & 0x80 else -t


class Mp4Audio:
    """the second track of a recording: sample entry, fragments (second traf of each moof), A-law bytes"""
    def __init__(self, m):
        self.m, b = m, m.b
        traks = [(d, e) for typ, d, e in boxes(b, *m.moov) if typ == 'trak']
        self.traks = traks
        self.ntrak = len(traks)

    def handler(self, k):
        d, e = self.traks[k]
        h = child(self.m.b, d, e, 'mdia', 'hdlr')
        return self.m.b[h[0] + 8:h[0] + 12]

    def entry(self):
        b = self.m.b
        d, e = child(b, *self.traks[1], 'mdia', 'minf', 'stbl', 'stsd')
        typ, sd, se = next(boxes(b, d + 8, e))
        ch, bits, cid, pk, rate = struct.unpack('>HHHHI', b[sd + 16:sd + 28])
        return typ, ch, bits, rate >> 16

    def timescale(self):
        d, e = child(self.m.b, *self.traks[1], 'mdia', 'mdhd')
        return struct.unpack('>I', self.m.b[d + 12:d + 16])[0]

    def fragments(self):
        """(tfdt, [sizes], bytes) per fragment; checks track ids, data offsets and that the mdat holds video then audio"""
        b, out = self.m.b, []
        for start, (md, me), (dd, de) in self.m.frags:
            trafs = [(d, e) for typ, d, e in boxes(b, md, me) if typ == 'traf']
            assert len(trafs) in (1, 2), 'one traf per track per moof (none for audio when a fragment holds no sound)'
            if len(trafs) == 1:
                continue
            ids = []
            for d, e in trafs:
                f = child(b, d, e, 'tfhd')
                ids.append(struct.unpack('>I', b[f[0] + 4:f[0] + 8])[0])
            assert ids == [1, 2], ids
            vr = child(b, *trafs[0], 'trun')
            ar = child(b, *trafs[1], 'trun')
            vflags = struct.unpack('>I', b[vr[0]:vr[0] + 4])[0] & 0xffffff
            aflags = struct.unpack('>I', b[ar[0]:ar[0] + 4])[0] & 0xffffff
            assert (vflags, aflags) == (0x701, 0x301)
            vcount, voff = struct.unpack('>Ii', b[vr[0] + 4:vr[0] + 12])
            acount, aoff = struct.unpack('>Ii', b[ar[0] + 4:ar[0] + 12])
            vbytes = sum(struct.unpack('>I', b[vr[0] + 16 + 12 * k:vr[0] + 20 + 12 * k])[0] for k in range(vcount))
            sizes = []
            for k in range(acount):
                dur, size = struct.unpack('>II', b[ar[0] + 12 + 8 * k:ar[0] + 20 + 8 * k])
                assert dur == size, 'A-law: one tick per byte'
                sizes.append(size)
            assert start + voff == dd and start + aoff == dd + vbytes, 'data offsets'
            assert de - dd == vbytes + sum(sizes), 'mdat = video samples then audio samples'
            t = child(b, *trafs[1], 'tfdt')
            assert b[t[0]] == 1
            base = struct.unpack('>Q', b[t[0] + 4:t[0] + 12])[0]
            out.append((base, sizes, b[aoff + start:aoff + start + sum(sizes)]))
        return out


def build(target):
    subprocess.run(['make', '-s', '-C', str(SRC), target], check=True)


FAKE_ARECORD = r"""#!/usr/bin/env python3
# stands in for arecord: a 440 Hz tone, S16_LE 8 kHz mono, 512-byte periods in real time
import math, os, signal, struct, sys, time
signal.signal(signal.SIGTERM, lambda *a: os._exit(0))
open(os.environ['FAKE_ARECORD_PID'], 'w').write(str(os.getpid()))
n, t0 = 0, time.time()
while True:
    b = struct.pack('<256h', *[int(8000 * math.sin(2 * math.pi * 440 * (n + i) / 8000)) for i in range(256)])
    n += 256
    time.sleep(max(0, t0 + n / 8000 - time.time()))
    try:
        os.write(1, b)
    except OSError:
        os._exit(0)
"""


FAKE_APLAY = r"""#!/bin/sh
# stands in for aplay: appends its input to $FAKE_APLAY_OUT, its arguments to $FAKE_APLAY_OUT.args
echo "$@" >> "$FAKE_APLAY_OUT.args"
cat >> "$FAKE_APLAY_OUT"
"""


def rtp(seq, payload, pt=8, ts=None, marker=0):
    ts = seq * 160 if ts is None else ts
    return struct.pack('>BBHII', 0x80, (marker << 7) | pt, seq & 0xffff, ts & 0xffffffff, 0x1234) + payload


def alaw_enc(s):
    mask = 0xD5
    if s < 0:
        mask = 0x55
        s = -s - 1
    s = min(s, 32767)
    if s < 256:
        return ((s >> 4) ^ mask) & 0xff
    e = 1
    while e < 7 and s >= (512 << (e - 1)):
        e += 1
    return (((e << 4) | ((s >> (e + 3)) & 0x0f)) ^ mask) & 0xff


def tone_alaw(hz, start, n):
    return bytes(alaw_enc(int(8000 * math.sin(2 * math.pi * hz * (start + i) / 8000))) for i in range(n))


def freq(pcm_bytes):
    """frequency of an S16_LE mono 8 kHz signal from its zero crossings"""
    v = struct.unpack('<%dh' % (len(pcm_bytes) // 2), pcm_bytes[:len(pcm_bytes) // 2 * 2])
    zc = sum(1 for a, b in zip(v, v[1:]) if (a < 0) != (b < 0))
    return zc / 2 / (len(v) / 8000)


class RtspClient:
    def __init__(self, port, auth=True):
        self.s = socket.create_connection(('127.0.0.1', port), timeout=5)
        self.cseq = 0
        self.auth = auth
        self.extra = b''

    def request(self, method, url, *headers, expect=200):
        self.cseq += 1
        h = ['%s %s RTSP/1.0' % (method, url), 'CSeq: %d' % self.cseq] + list(headers)
        if self.auth:
            h.append('Authorization: Basic ' + base64.b64encode(b'root:pw').decode())
        self.s.sendall(('\r\n'.join(h) + '\r\n\r\n').encode())
        buf = self.extra
        while b'\r\n\r\n' not in buf:
            buf += self.s.recv(4096)
        head, _, rest = buf.partition(b'\r\n\r\n')
        lines = head.decode().split('\r\n')
        code = int(lines[0].split()[1])
        hd = {k.lower(): v.strip() for k, v in (ln.split(':', 1) for ln in lines[1:])}
        n = int(hd.get('content-length', 0))
        while len(rest) < n:
            rest += self.s.recv(4096)
        self.extra = rest[n:]
        if expect:
            assert code == expect, (method, url, code, head)
        return code, hd, rest[:n].decode()

    def interleaved(self, ch, pkt):
        self.s.sendall(b'$' + bytes([ch]) + struct.pack('>H', len(pkt)) + pkt)

    def frames(self, seconds):
        """interleaved frames (channel, payload) received during <seconds>"""
        out, buf, end = [], self.extra, time.time() + seconds
        while time.time() < end:
            r, _, _ = select.select([self.s], [], [], 0.1)
            if r:
                d = self.s.recv(65536)
                if not d:
                    break
                buf += d
            while len(buf) >= 4 and buf[0] == 0x24:
                n = struct.unpack('>H', buf[2:4])[0]
                if len(buf) < 4 + n:
                    break
                out.append((buf[1], buf[4:4 + n]))
                buf = buf[4 + n:]
        self.extra = buf
        return out

    def close(self):
        self.s.close()


def wait_speaker_free(timeout=10.0, remove=True):
    """True when /tmp/speaker-play.lock is gone within timeout. remove: then take away what is left (a lock from
    outside the tests, before a server starts). Since the review of 2026-11-11 a stopped server waits for its player,
    whose trap removes the lock: tearDown checks that nothing is left instead of hiding it."""
    end = time.time() + timeout
    while os.path.isdir('/tmp/speaker-play.lock') and time.time() < end:
        time.sleep(0.1)
    free = not os.path.isdir('/tmp/speaker-play.lock')
    if remove:
        subprocess.run(['rmdir', '/tmp/speaker-play.lock'], stderr=subprocess.DEVNULL)
    return free


class Server(unittest.TestCase):
    """tc100_rtsp built for the host (make test_rtsp: no camera, no encoder) with fake arecord / aplay: RTSP, the audio
    track, the ONVIF backchannel to the speaker, and the FIFO listeners of the web UI's Listen button"""
    PORT = 18554
    audio = 1
    password = True
    boot_conf = ''
    env = {}
    live_stream = False                                          # feed the browser live view from a synthetic stream

    @classmethod
    def setUpClass(cls):
        build('test_rtsp')

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        (t / 'bin').mkdir()
        (t / 'conf').mkdir()
        for name, body in (('arecord', FAKE_ARECORD), ('aplay', FAKE_APLAY), ('amixer', '#!/bin/sh\nexit 0\n')):
            (t / 'bin' / name).write_text(body)
            (t / 'bin' / name).chmod(0o755)
        if self.boot_conf:
            (t / 'conf' / 'boot.conf').write_text(self.boot_conf)
        (t / 'pw').write_text('pw\n' if self.password else '\n')
        self.out = t / 'aplay.out'
        self.pidf = t / 'arecord.pid'
        self.listen = t / 'listen'
        self.live = t / 'live'
        wait_speaker_free()
        env = dict(os.environ, PATH=str(t / 'bin') + os.pathsep + os.environ['PATH'], FAKE_APLAY_OUT=str(self.out),
                   FAKE_ARECORD_PID=str(self.pidf), TC100_LISTEN_DIR=str(self.listen), TC100_LIVE_DIR=str(self.live),
                   TC100_SPEAKER_SCRIPT=str(ROOT / 'scripts' / 'speaker-play.sh'), **self.env)
        if self.live_stream:
            (t / 'live.h264').write_bytes(synthetic_h264())
            env['TC100_LIVE_TEST_FILE'] = str(t / 'live.h264')
        self.log = open(t / 'server.log', 'w')
        shutil.copy(SRC / 'test_rtsp', t / 'bin' / 'tc100_rtsp')           # the CGI finds it by this name (pidof)
        self.proc = subprocess.Popen([str(t / 'bin' / 'tc100_rtsp'), '-p', str(self.PORT), '-w', str(t / 'pw'), '-a', str(self.audio),
                                      '-s', '0', '-S', str(t / 'level')],
                                     cwd=t, env=env, stderr=self.log, stdout=subprocess.DEVNULL)
        for _ in range(50):
            try:
                socket.create_connection(('127.0.0.1', self.PORT), timeout=1).close()
                break
            except OSError:
                time.sleep(0.1)
        else:
            self.fail('server did not start')
        self.clients = []

    def tearDown(self):
        for c in self.clients:
            c.close()
        self.proc.terminate()
        try:
            self.proc.wait(10)
        except subprocess.TimeoutExpired:
            self.proc.kill()
        log = Path(self.log.name).read_text(encoding="utf-8")
        self.log.close()
        free = wait_speaker_free(2.0)
        if os.environ.get('TC100_TEST_VERBOSE'):
            print('---- server log of %s ----\n%s' % (self.id(), log))
        self.tmp.cleanup()
        self.assertTrue(free, 'the stopped server left /tmp/speaker-play.lock behind (talk_shutdown)')

    def client(self, auth=True):
        c = RtspClient(self.PORT, auth)
        self.clients.append(c)
        return c

    URL = 'rtsp://127.0.0.1:18554/video0'

    def describe(self, c, require=True):
        h = ['Accept: application/sdp'] + (['Require: www.onvif.org/ver20/backchannel'] if require else [])
        return c.request('DESCRIBE', self.URL, *h)[2]

    def talk_session(self, c, tcp=True, port=None):
        self.describe(c)
        if tcp:
            _, hd, _ = c.request('SETUP', self.URL + '/track3', 'Transport: RTP/AVP/TCP;unicast;interleaved=4-5')
            self.assertIn('interleaved=4-5', hd['transport'])
        else:
            _, hd, _ = c.request('SETUP', self.URL + '/track3', 'Transport: RTP/AVP;unicast;client_port=%d-%d' % (port, port + 1))
            self.assertIn('server_port=5004-5005', hd['transport'])
        c.request('PLAY', self.URL, 'Session: ' + hd['session'].split(';')[0])


BASIC = 'Authorization: Basic ' + base64.b64encode(b'root:pw').decode()


def rtsp_raw(s, req, timeout=3.0):
    """send one request (text), return (status, headers, body) of the answer; None when the peer closed"""
    s.sendall(req.encode() if isinstance(req, str) else req)
    s.settimeout(timeout)
    buf = b''
    try:
        while b'\r\n\r\n' not in buf:
            d = s.recv(4096)
            if not d:
                return None
            buf += d
    except (ConnectionResetError, socket.timeout):
        return None
    head, _, rest = buf.partition(b'\r\n\r\n')
    lines = head.decode().split('\r\n')
    hd = {}
    for ln in lines[1:]:
        k, _, v = ln.partition(':')
        hd.setdefault(k.lower(), v.strip())
    return int(lines[0].split()[1]), hd, rest


def digest_hdr(method, uri, nonce, pw='pw', user='root'):
    md5 = lambda t: hashlib.md5(t.encode()).hexdigest()
    resp = md5('%s:%s:%s' % (md5('%s:TC100:%s' % (user, pw)), nonce, md5('%s:%s' % (method, uri))))
    return 'Authorization: Digest username="%s", realm="TC100", nonce="%s", uri="%s", response="%s"' % (user, nonce, uri, resp)


def nonce_of(hd):
    return re.search(r'nonce="([0-9a-f]+)"', hd['www-authenticate']).group(1)


def conn_from(port, src=None):
    s = socket.socket()
    s.settimeout(3)
    if src:
        s.bind((src, 0))
    s.connect(('127.0.0.1', port))
    return s


def alias_ok(addr):
    t = socket.socket()
    try:
        t.bind((addr, 0))
        return True
    except OSError:
        return False
    finally:
        t.close()


def synthetic_h264(n=40, gop=10):
    """Annex B stream, one access unit per frame (AUD first), a 640x360 baseline SPS, dummy slices; the first frame is an IDR"""
    out, seed = bytearray(), 1
    for f in range(n):
        key = f % gop == 0
        out += b'\0\0\1\x09\xf0'
        if key:
            out += b'\0\0\0\1' + bytes([0x67, 0x42, 0xc0, 0x1e, 0xda, 0x02, 0x80, 0xbf, 0xe5, 0x40]) + b'\0\0\0\1\x68\xcc'
        out += b'\0\0\1' + bytes([0x65 if key else 0x41])
        for _ in range(3000 if key else 400):
            seed = (seed * 1103515245 + 12345) & 0xffffffff
            out.append(0x11 + (seed >> 16) % 0xe0)
    return bytes(out)


def whole_boxes(b):
    """the prefix of b made of complete top-level boxes (a stream read in the middle of a fragment)"""
    i = 0
    while i + 8 <= len(b):
        size = struct.unpack('>I', b[i:i + 4])[0]
        if size < 8 or i + size > len(b):
            break
        i += size
    return b[:i]


def live_fragments(m):
    """(frame number written into the slice by the tests, key, tfdt, duration) per one-frame fragment of a live stream"""
    out = []
    for start, (md, me), (dd, de) in m.frags:
        t = child(m.b, md, me, 'traf', 'tfdt')
        base = struct.unpack('>Q', m.b[t[0] + 4:t[0] + 12])[0]
        r = child(m.b, md, me, 'traf', 'trun')
        count = struct.unpack('>I', m.b[r[0] + 4:r[0] + 8])[0]
        assert count == 1, 'one frame per fragment'
        dur, size, flags = struct.unpack('>III', m.b[r[0] + 12:r[0] + 24])
        assert de - dd == size
        fid = (m.b[dd + 5] - 0x11) * 100 + (m.b[dd + 6] - 0x11)
        out.append((fid, flags == 0x02000000, base, dur))
    return out


def rtp_frame(n, idr, size):
    """the access unit rtp_test_feed (tc100_rtsp.c, host build) makes: NALs after the AUD, as the server sends them"""
    seed = (n * 2654435761 + 1) & 0xffffffff
    body = bytearray([0x11 + (n // 100) % 100, 0x11 + n % 100])
    for _ in range(size):
        seed = (seed * 1103515245 + 12345) & 0xffffffff
        body.append(0x11 + (seed >> 16) % 0xe0)
    return [bytes([6, 5, 0x20]), bytes([0x65 if idr else 0x41]) + bytes(body)]


def rtp_nals(pkts):
    """[(timestamp, [nal bytes], marker seen on the last packet)] from RTP packets (H.264: single NAL and FU-A)"""
    frames, cur, ts = [], None, None
    for p in pkts:
        if p[1] & 0x7f != 96:
            continue
        t = struct.unpack('>I', p[4:8])[0]
        if t != ts:
            cur = [t, [], False, None]
            frames.append(cur)
            ts = t
        pl = p[12:]
        if pl[0] & 31 == 28:
            if pl[1] & 0x80:
                cur[3] = bytearray([(pl[0] & 0xe0) | (pl[1] & 31)])
            cur[3] += pl[2:]
            if pl[1] & 0x40:
                cur[1].append(bytes(cur[3]))
                cur[3] = None
        else:
            cur[1].append(bytes(pl))
        cur[2] = bool(p[1] & 0x80)
    return [(f[0], f[1], f[2]) for f in frames]


def c_function(src, head):
    """the text of a C function of src from its head line to its closing brace at column 0"""
    i = src.index(head)
    return src[i:src.index('\n}\n', i) + 3]

