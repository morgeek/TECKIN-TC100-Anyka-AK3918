"""wgctl, the WireGuard helper (owner's decisions of 2026-12-09: built into the 6.18 kernel, this tool, the camera dials
its peer; docs/linux-port/upgrade-3.5/wireguard.md). Host build of src/wgctl: keys (RFC 7748 vectors and the Python
cryptography library), the configuration checks, and the WG_CMD_SET_DEVICE message decoded attribute by attribute
(--dump-set: no kernel needed). The link itself is tried on the camera (test-queue WIREGUARD-01)."""
import base64
import os
import socket
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src/wgctl'
BIN = None


def setUpModule():
    global BIN
    d = tempfile.mkdtemp()
    BIN = os.path.join(d, 'wgctl')
    subprocess.run(['cc', '-O2', '-Wall', '-Wextra', '-Werror', '-std=gnu11', '-o', BIN, str(SRC / 'wgctl.c'),
                    str(ROOT / 'src/sigcheck/monocypher.c')], check=True)


def run(*args, stdin=None):
    return subprocess.run([BIN] + list(args), input=stdin, capture_output=True, text=True, timeout=30)


def b64(raw):
    return base64.b64encode(raw).decode()


# RFC 7748 section 6.1
ALICE_PRIV = bytes.fromhex('77076d0a7318a57d3c16c17251b26645df4c2f87ebc0992ab177fba51db92c2a')
ALICE_PUB = bytes.fromhex('8520f0098930a754748b7ddcb43ef75a0dbf3a0d26381af4eba4a98eaa9b4e6a')
BOB_PUB = bytes.fromhex('de9edb7d7b7dc1b4d35b61c2ece435373f8343c85b78674dadfc7e146f882b4f')


def attrs(data):
    """[(type, nested_flag, payload)] of a netlink attribute stream"""
    out, i = [], 0
    while i + 4 <= len(data):
        ln, t = struct.unpack_from('<HH', data, i)
        assert ln >= 4 and i + ln <= len(data), (i, ln, len(data))
        out.append((t & 0x3fff, bool(t & 0x8000), data[i + 4:i + ln]))
        i += (ln + 3) & ~3
    assert i == len(data), 'trailing bytes'
    return out


class Keys(unittest.TestCase):
    def test_rfc7748_public_key(self):
        r = run('pubkey', stdin=b64(ALICE_PRIV) + '\n')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip(), b64(ALICE_PUB))

    def test_genkey_is_clamped_and_matches_cryptography(self):
        try:
            from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
            from cryptography.hazmat.primitives import serialization
        except ImportError:
            self.skipTest('python cryptography missing')
        for _ in range(5):
            k = run('genkey').stdout.strip()
            raw = base64.b64decode(k)
            self.assertEqual(len(raw), 32)
            self.assertEqual(raw[0] & 7, 0)
            self.assertEqual(raw[31] & 0xc0, 0x40)
            want = X25519PrivateKey.from_private_bytes(raw).public_key().public_bytes(
                serialization.Encoding.Raw, serialization.PublicFormat.Raw)
            self.assertEqual(run('pubkey', stdin=k + '\n').stdout.strip(), b64(want))

    def test_bad_keys_refused(self):
        for bad in ('', 'abc', b64(b'\0' * 31), b64(b'\0' * 33), b64(ALICE_PRIV)[:-1] + 'x',
                    b64(ALICE_PRIV)[:42] + 'B=',          # non-zero spare bits: not canonical
                    '!' + b64(ALICE_PRIV)[1:]):
            r = run('pubkey', stdin=bad + '\n')
            self.assertEqual(r.returncode, 3, bad)
            self.assertEqual(r.stdout, '', bad)

    def test_no_key_on_a_command_line(self):
        r = run('pubkey', b64(ALICE_PRIV))
        self.assertEqual(r.returncode, 2)                  # keys come from standard input or the file only


class Config(unittest.TestCase):
    def conf(self, text):
        f = tempfile.NamedTemporaryFile('w', suffix='.conf', delete=False)
        f.write(text)
        f.close()
        self.addCleanup(os.unlink, f.name)
        return f.name

    GOOD = ('# test\nWG_ENABLE=1\nWG_ADDRESS=10.99.0.2/24\nWG_LISTEN_PORT=51820\n'
            'WG_PRIVATE_KEY="%s"\nWG_PEER1_NAME=phone\nWG_PEER1_PUBKEY=%s\n'
            'WG_PEER1_ALLOWED="10.99.0.3/32, 192.168.77.0/24"\nWG_PEER1_ENDPOINT=203.0.113.7:51820\n'
            'WG_PEER1_KEEPALIVE=25\nWG_PEER3_PUBKEY=%s\nWG_PEER3_ALLOWED=10.99.0.4/32\nWG_PEER2_PUBKEY=\n'
            % (b64(ALICE_PRIV), b64(BOB_PUB), b64(ALICE_PUB)))

    def test_check(self):
        r = run('--check', self.conf(self.GOOD))
        self.assertEqual((r.returncode, r.stdout.strip()), (0, 'ok peers=2 key=1'))
        self.assertNotIn(b64(ALICE_PRIV), r.stdout + r.stderr)

    def test_errors(self):
        k = b64(BOB_PUB)
        for text, why in (('WG_PRIVATE_KEY=abc\n', 'WG_PRIVATE_KEY'),
                          ('WG_LISTEN_PORT=70000\n', 'WG_LISTEN_PORT'),
                          ('WG_IFACE=Wg0;rm\n', 'WG_IFACE'),
                          ('WG_PEER1_PUBKEY=%s\nWG_PEER1_ALLOWED=10.0.0.1\n' % k, 'allowed'),
                          ('WG_PEER1_PUBKEY=%s\nWG_PEER1_ALLOWED=10.0.0.0/33\n' % k, 'allowed'),
                          ('WG_PEER1_PUBKEY=%s\nWG_PEER1_ALLOWED=%s\n' % (k, ' '.join(['10.0.0.%d/32' % i for i in range(9)])), 'allowed'),
                          ('WG_PEER1_PUBKEY=%s\nWG_PEER1_ENDPOINT=example.org\n' % k, 'endpoint'),
                          ('WG_PEER1_PUBKEY=%s\nWG_PEER1_KEEPALIVE=-1\n' % k, 'keepalive')):
            r = run('--check', self.conf(text))
            self.assertEqual(r.returncode, 3, text)
            self.assertIn(why, r.stdout, text)

    def test_missing_file(self):
        self.assertEqual(run('--check', '/nonexistent/wireguard.conf').returncode, 3)

    def test_set_device_message(self):
        r = run('--dump-set', self.conf(self.GOOD))
        self.assertEqual(r.returncode, 0, r.stdout)
        top = attrs(bytes.fromhex(r.stdout.strip()))
        by = {t: (n, p) for t, n, p in top}
        self.assertEqual(by[2][1], b'wg0\0')                                  # WGDEVICE_A_IFNAME
        self.assertEqual(by[3][1], ALICE_PRIV)                                # WGDEVICE_A_PRIVATE_KEY
        self.assertEqual(struct.unpack('<H', by[6][1])[0], 51820)            # WGDEVICE_A_LISTEN_PORT
        self.assertEqual(struct.unpack('<I', by[5][1])[0], 1)                # WGDEVICE_F_REPLACE_PEERS
        self.assertTrue(by[8][0])                                             # WGDEVICE_A_PEERS nested
        peers = attrs(by[8][1])
        self.assertEqual(len(peers), 2)                                       # the empty PEER2 is skipped
        p1 = {t: p for t, _, p in attrs(peers[0][2])}
        self.assertEqual(p1[1], BOB_PUB)
        self.assertEqual(struct.unpack('<I', p1[3])[0], 2)                   # WGPEER_F_REPLACE_ALLOWEDIPS
        fam = struct.unpack('<H', p1[4][:2])[0]                              # struct sockaddr_in
        port = struct.unpack('!H', p1[4][2:4])[0]
        addr = socket.inet_ntoa(p1[4][4:8])
        self.assertEqual((fam, port, addr), (socket.AF_INET, 51820, '203.0.113.7'))
        self.assertEqual(struct.unpack('<H', p1[5])[0], 25)                  # keepalive
        ips = [{t: p for t, _, p in attrs(a)} for _, _, a in attrs(p1[9])]
        self.assertEqual([(socket.inet_ntoa(i[2]), i[3][0]) for i in ips], [('10.99.0.3', 32), ('192.168.77.0', 24)])
        p3 = {t: p for t, _, p in attrs(peers[1][2])}
        self.assertEqual(p3[1], ALICE_PUB)
        self.assertNotIn(4, p3)                                               # no endpoint: it dials in
        self.assertEqual(struct.unpack('<H', p3[5])[0], 0)

    def test_dump_needs_a_literal_endpoint(self):
        text = 'WG_PEER1_PUBKEY=%s\nWG_PEER1_ENDPOINT=vpn.example.org:51820\n' % b64(BOB_PUB)
        r = run('--dump-set', self.conf(text))
        self.assertEqual(r.returncode, 3)                                     # no DNS lookup in a test

    def test_up_without_key_refused_before_the_kernel(self):
        r = run('up', self.conf('WG_PEER1_PUBKEY=%s\n' % b64(BOB_PUB)))
        self.assertEqual(r.returncode, 3)
        self.assertIn('WG_PRIVATE_KEY', r.stderr)


class Source(unittest.TestCase):
    def test_private_key_never_printed_by_show(self):
        c = (SRC / 'wgctl.c').read_text()
        show = c[c.index('static int show_cb'):c.index('static int cmd_show')]
        self.assertNotIn('WGDEVICE_A_PRIVATE_KEY:', show)
        self.assertIn('never printed', show)

    def test_buffers_wiped(self):
        c = (SRC / 'wgctl.c').read_text()
        self.assertIn('wipe(out, sizeof out);', c)
        self.assertIn('wipe(&c, sizeof c);', c)


if __name__ == '__main__':
    unittest.main()
