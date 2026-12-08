"""[qrwifi-3.5] tc100-qrscan (src/qrscan), roadmap 3.5.0 R3, docs/linux-port/upgrade-3.5/qr-wifi.md.

- the vendored quirc files are the pinned ones (SHA-256 of src/qrscan/quirc/README.md);
- the WIFI: parser table (src/qrscan/test_wifi_qr.c: valid codes, escapes, quotes, refusals, the 200-byte cap);
- the decoder on generated frames: the QR module matrices of tests/fixtures/qr (made-up networks, gen_matrices.py) are
  rendered here into 640x360 grey frames (scale, rotation, perspective, gradient, noise, mirror) and decoded by the host
  build; the output is the wifi.txt of scripts/wifi-txt.sh on standard output only, the password never on standard error;
- the ARM build (musl, qemu-arm) decodes a frame too: skipped where the cross compiler, qemu-arm or the musl sysroot is
  missing (the cross stage of tests/docker/local-ci.sh has them).
"""
from pathlib import Path
import hashlib
import math
import os
import random
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src/qrscan'
FIX = ROOT / 'tests/fixtures/qr'
CC = shutil.which('cc') or shutil.which('gcc')
W, H = 640, 360
SECRET = 'not-a-real-secret-123'


def matrix(name):
    return [[c == '1' for c in l.strip()] for l in (FIX / (name + '.txt')).read_text(encoding='ascii').splitlines() if l.strip()]


def _sq2quad(q):
    """projective map of the unit square onto the quad q = 4 (x, y) corners (Heckbert): 3x3 matrix"""
    (x0, y0), (x1, y1), (x2, y2), (x3, y3) = q
    dx1, dx2, dx3 = x1 - x2, x3 - x2, x0 - x1 + x2 - x3
    dy1, dy2, dy3 = y1 - y2, y3 - y2, y0 - y1 + y2 - y3
    den = dx1 * dy2 - dx2 * dy1
    g = (dx3 * dy2 - dx2 * dy3) / den
    h = (dx1 * dy3 - dx3 * dy1) / den
    return [[x1 - x0 + g * x1, x3 - x0 + h * x3, x0], [y1 - y0 + g * y1, y3 - y0 + h * y3, y0], [g, h, 1.0]]


def _inv3(m):
    a, b, c = m[0]; d, e, f = m[1]; g, h, i = m[2]
    A, B, C = e * i - f * h, -(d * i - f * g), d * h - e * g
    det = a * A + b * B + c * C
    return [[A / det, -(b * i - c * h) / det, (b * f - c * e) / det],
            [B / det, (a * i - c * g) / det, -(a * f - c * d) / det],
            [C / det, -(a * h - b * g) / det, (a * e - b * d) / det]]


def render(m, px=4, angle=0.0, persp=0.0, noise=0, gradient=0, mirror=False, seed=1):
    """the matrix m (plus a 4-module quiet zone) at about px pixels per module in the middle of a 640x360 grey frame"""
    n = len(m) + 8
    side = n * px
    cx, cy = W / 2, H / 2
    corners = []
    for ux, uy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
        k = 1 + persp * ux       # the right side nearer the lens: a trapezium
        x, y = ux * side / 2 * (1 - persp / 2), uy * side / 2 * k
        ca, sa = math.cos(math.radians(angle)), math.sin(math.radians(angle))
        corners.append((cx + x * ca - y * sa, cy + x * sa + y * ca))
    inv = _inv3(_sq2quad(corners))
    rnd = random.Random(seed)
    out = bytearray(W * H)
    for y in range(H):
        for x in range(W):
            X, Y = (W - 1 - x if mirror else x) + 0.5, y + 0.5
            d = inv[2][0] * X + inv[2][1] * Y + inv[2][2]
            u = (inv[0][0] * X + inv[0][1] * Y + inv[0][2]) / d
            v = (inv[1][0] * X + inv[1][1] * Y + inv[1][2]) / d
            if 0 <= u < 1 and 0 <= v < 1:
                i, j = int(v * n) - 4, int(u * n) - 4
                dark = 0 <= i < len(m) and 0 <= j < len(m) and m[i][j]
                val = 35 if dark else 215
            else:
                val = 120 + ((x // 23 + y // 17) % 2) * 30     # a textured background around the phone
            val += gradient * (x - W / 2) / W
            if noise:
                val += rnd.randint(-noise, noise)
            out[y * W + x] = max(0, min(255, int(val)))
    return bytes(out)


def pgm(frame):
    return b'P5\n# tc100-qrscan test\n%d %d\n255\n' % (W, H) + frame


@unittest.skipUnless(CC and shutil.which('make'), 'needs a C compiler and make')
class QrScanHost(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        shutil.copytree(SRC, cls.tmp / 'src/qrscan', ignore=shutil.ignore_patterns('tc100-qrscan*', 'test_wifi_qr', '*.o'))
        shutil.copytree(ROOT / 'src/common', cls.tmp / 'src/common')
        shutil.copy(ROOT / 'src/musl.mk', cls.tmp / 'src/musl.mk')
        d = cls.tmp / 'src/qrscan'
        for t in ('host', 'test_wifi_qr'):
            r = subprocess.run(['make', '-C', str(d), t], capture_output=True, text=True)
            assert r.returncode == 0, r.stdout + r.stderr
            assert 'warning' not in (r.stdout + r.stderr).lower() or t == 'host', r.stderr
        cls.bin = d / 'tc100-qrscan-host'
        cls.parser = d / 'test_wifi_qr'

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def scan(self, data, *args):
        r = subprocess.run([str(self.bin), *args], input=data, capture_output=True, timeout=60)
        self.assertNotIn(SECRET.encode(), r.stderr)          # the password never on standard error
        return r.returncode, r.stdout.decode('utf-8', 'replace'), r.stderr.decode()

    def test_parser_table(self):
        r = subprocess.run([str(self.parser)], capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn('test_wifi_qr: all ok', r.stdout)

    def test_wpa_code_gives_the_wifi_txt(self):
        rc, out, err = self.scan(pgm(render(matrix('wpa'), px=4)))
        self.assertEqual((rc, err), (0, 'ok\n'))
        self.assertEqual(out, 'SSID=qr-test-net\nPASSWORD=%s\n' % SECRET)

    def test_raw_luma_on_standard_input(self):
        """the real path: the 640x360 luma plane of tc100_rtsp, raw, as standard input"""
        rc, out, _ = self.scan(render(matrix('wpa'), px=3, angle=8, noise=12, gradient=50))
        self.assertEqual(rc, 0)
        self.assertEqual(out, 'SSID=qr-test-net\nPASSWORD=%s\n' % SECRET)

    def test_perspective_rotation_noise(self):
        for name, kw in (('wpa', dict(px=3, angle=-15, persp=0.15, noise=15, gradient=60)),
                         ('long', dict(px=5, angle=20, persp=0.12, noise=10, gradient=40)),
                         ('wpa', dict(px=4, mirror=True, noise=8))):
            with self.subTest(name=name, **kw):
                rc, out, _ = self.scan(render(matrix(name), **kw))
                self.assertEqual(rc, 0)
                self.assertTrue(out.startswith('SSID=qr-test-net'))

    def test_escaped_fields(self):
        rc, out, _ = self.scan(render(matrix('escapes'), px=4, angle=3))
        self.assertEqual(rc, 0)
        self.assertEqual(out, 'SSID=qr;test,net\nPASSWORD=semi;colon-123\n')

    def test_refused_codes(self):
        for name, why in (('open', 'open network'), ('sae', 'WPA3')):
            with self.subTest(name):
                rc, out, err = self.scan(render(matrix(name), px=4))
                self.assertEqual(rc, 4)
                self.assertEqual(out, '')
                self.assertIn('refused: ', err)
                self.assertIn(why, err)

    def test_other_code_and_no_code(self):
        rc, out, err = self.scan(render(matrix('url'), px=4))
        self.assertEqual((rc, out, err), (3, '', 'not-wifi\n'))
        rc, out, err = self.scan(render([[False]], px=4, noise=20))
        self.assertEqual((rc, out, err), (2, '', 'none\n'))

    def test_bad_inputs(self):
        self.assertEqual(self.scan(b'\x80' * 1000)[0], 1)                        # not the frame size
        self.assertEqual(self.scan(b'P5\n640 360\n65535\n' + b'\0' * 10)[0], 1)  # 16-bit PGM
        self.assertEqual(self.scan(b'')[0], 1)
        self.assertEqual(self.scan(b'', 'extra')[0], 1)
        self.assertEqual(self.scan(b'', '-s', '10x10')[0], 1)
        rc, out, _ = self.scan(render(matrix('wpa'), px=4)[:W * H // 4], '-s', '%dx%d' % (W // 2, H // 2))
        self.assertIn(rc, (0, 2, 3))      # a smaller frame is accepted (the code is cut: whatever it finds)

    def test_input_file_option(self):
        f = self.tmp / 'f.pgm'
        f.write_bytes(pgm(render(matrix('wpa'), px=4)))
        rc, out, _ = self.scan(b'', '-f', str(f))
        self.assertEqual(rc, 0)
        self.assertIn('PASSWORD=%s' % SECRET, out)
        self.assertEqual(self.scan(b'', '-f', str(self.tmp / 'missing'))[0], 1)

    def test_bad_privilege_drop_reads_nothing(self):
        """-D: never root (0), never a malformed specification; as an ordinary user the drop fails: exit 1, no output"""
        for spec in ('0:0', 'x', '1002', '1002:', '70000:1'):
            rc, out, err = self.scan(pgm(render(matrix('wpa'), px=4)), '-D', spec)
            self.assertEqual((rc, out), (1, ''), spec)
            self.assertIn('privileges', err)


class QrScanSource(unittest.TestCase):
    def test_vendored_quirc_is_the_pinned_one(self):
        readme = (SRC / 'quirc/README.md').read_text(encoding='utf-8')
        self.assertIn('f2e4271ae43a15d9263704e07bc86cba5697d74d', readme)
        rows = dict(re.findall(r'^\| `([^`]+)` \| `([0-9a-f]{64})` \|$', readme, re.M))
        files = sorted(p.name for p in (SRC / 'quirc').iterdir() if p.name != 'README.md')
        self.assertEqual(sorted(rows), files)
        for name, want in rows.items():
            with self.subTest(name):
                self.assertEqual(hashlib.sha256((SRC / 'quirc' / name).read_bytes()).hexdigest(), want)
        self.assertIn('ISC License', (SRC / 'quirc/LICENSE').read_text(encoding='utf-8'))
        self.assertIn('quirc', (ROOT / 'CREDITS.md').read_text(encoding='utf-8'))

    def test_local_quirc_patch_is_applied(self):
        """[DA-08] the one local patch of quirc (quirc-patches/) is in identify.c: every added line is there, no removed
        line is left, and the plain (int) rint() conversion of perspective_map() is gone."""
        patch = (SRC / 'quirc-patches/0001-perspective-map-finite.patch').read_text(encoding='utf-8')
        c = (SRC / 'quirc/identify.c').read_text(encoding='utf-8')
        added = [l[1:] for l in patch.splitlines() if l.startswith('+') and not l.startswith('+++') and l[1:].strip()]
        removed = [l[1:] for l in patch.splitlines() if l.startswith('-') and not l.startswith('---') and l[1:].strip()]
        self.assertTrue(added and removed)
        for line in added:
            self.assertIn(line, c)
        for line in removed:
            self.assertNotIn(line, c)
        self.assertIn('adf6675f19dccbab1b247af8c873ca5c4a9ad6fcd6e7085a1f1f41f5509c5822',
                      (SRC / 'quirc/README.md').read_text(encoding='utf-8'))

    def test_drops_root_before_reading_and_prints_no_secret(self):
        c = (SRC / 'qrscan.c').read_text(encoding='utf-8')
        self.assertIn('#include "../common/priv_drop.h"', c)
        self.assertLess(c.index('priv_drop(drop)'), c.index('in = slurp('))
        # standard output gets the wifi.txt only; no printf of the payload, the SSID or the password anywhere
        for line in c.splitlines():
            if 'printf(' in line or 'fputs(' in line:
                plain = re.sub(r'"(\\.|[^"\\])*"', '""', line)       # the string literals are fixed text
                for args in re.findall(r'(?:printf|fputs)\(([^;]*)\)\s*;', plain):
                    self.assertNotRegex(args, r'\b(payload|ssid|psk|out|data|in|px)\b', line)
        self.assertIn('write(1, out', c)

    def test_fixtures_are_made_up_networks(self):
        g = (FIX / 'gen_matrices.py').read_text(encoding='utf-8')
        for name in ('wpa', 'escapes', 'long', 'open', 'sae', 'url'):
            self.assertTrue((FIX / (name + '.txt')).is_file(), name)
        self.assertIn('qr-test-net', g)
        self.assertIn(SECRET, g)


QEMU = shutil.which('qemu-arm') or shutil.which('qemu-arm-static')
MUSL = Path(os.environ.get('MUSL', ROOT / 'build/musl'))
ARM_OK = bool(shutil.which('arm-linux-gnueabi-gcc') and QEMU and shutil.which('make') and (MUSL / 'bin/musl-gcc').is_file())


@unittest.skipUnless(ARM_OK, 'needs arm-linux-gnueabi-gcc, make, qemu-arm and the musl sysroot (sh v3/musl/build-musl.sh)')
class QrScanArm(unittest.TestCase):
    def test_arm_build_decodes_a_frame(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            shutil.copytree(SRC, tmp / 'src/qrscan', ignore=shutil.ignore_patterns('tc100-qrscan*', 'test_wifi_qr', '*.o'))
            shutil.copytree(ROOT / 'src/common', tmp / 'src/common')
            shutil.copy(ROOT / 'src/musl.mk', tmp / 'src/musl.mk')
            r = subprocess.run(['make', '-C', str(tmp / 'src/qrscan'), 'MUSL=%s' % MUSL], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            frame = render(matrix('wpa'), px=3, angle=10, persp=0.1, noise=10, gradient=40)
            r = subprocess.run([QEMU, '-L', str(MUSL), str(tmp / 'src/qrscan/tc100-qrscan')], input=frame,
                               capture_output=True, timeout=120)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(r.stdout.decode(), 'SSID=qr-test-net\nPASSWORD=%s\n' % SECRET)
            self.assertEqual(r.stderr, b'ok\n')
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == '__main__':
    unittest.main()
