#!/usr/bin/env python3
"""envtool on the host (ENVTOOL_TEST=1: DEV is a plain file): both environment headers it knows.

std4   4-byte header: CRC-32 (zlib, reflected), little-endian. Mainline U-Boot, the tested TC100s.
anyka8 8-byte header: ff ff ff ff + CRC-32/BZIP2 (poly 0x04C11DB7, init/xorout 0xFFFFFFFF, not reflected) of bytes
       8..end, little-endian. Anyka U-Boot forks 2013.10.0-AK_V3.0.05 of Jul 2020 (#17) and Jan 2021 (#18, TS100).
The vectors below are synthetic (no camera data); the CRC parameters were checked against the TS100 dump of #18
(stored e087eb9e = computed) without keeping it.
"""
import os
import re
import shutil
import subprocess
import tempfile
import unittest
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'v3/install/envtool.c'
HOOK = ROOT / 'v3/install/stock-hook.sh'


def crc32_bzip2(data):
    c = 0xffffffff
    for b in data:
        c ^= b << 24
        for _ in range(8):
            c = ((c << 1) ^ 0x04C11DB7) & 0xffffffff if c & 0x80000000 else (c << 1) & 0xffffffff
    return c ^ 0xffffffff


def env_body(pairs, size):
    return b''.join(p.encode() + b'\0' for p in pairs).ljust(size, b'\0')


def anyka8(pairs, size=4096):
    body = env_body(pairs, size - 8)
    return b'\xff' * 4 + crc32_bzip2(body).to_bytes(4, 'little') + body


def std4(pairs, size=4096):
    body = env_body(pairs, size - 4)
    return (zlib.crc32(body) & 0xffffffff).to_bytes(4, 'little') + body


STOCK = ['bootcmd=run boot_normal', 'bootdelay=1',
         'boot_normal=readcfg; run read_kernel; bootm ${loadaddr}',
         'read_kernel=sf probe 0:0 ${sf_hz} 0; sf read ${loadaddr} ${kernel_addr} ${kernel_size}']


class Bzip2Parameters(unittest.TestCase):
    def test_check_value_and_synthetic_vectors(self):
        self.assertEqual(crc32_bzip2(b'123456789'), 0xFC891918)          # the CRC-32/BZIP2 catalogue check value
        self.assertEqual(crc32_bzip2(bytes(4088)), 0x61F16D25)            # 4088 x 00 (stored 25 6d f1 61)
        self.assertEqual(crc32_bzip2(b'\xff' * 4088), 0xA0379BAC)         # 4088 x FF (stored ac 9b 37 a0)


@unittest.skipUnless(shutil.which('gcc'), 'needs gcc')
class EnvtoolHost(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.bin = os.path.join(cls.tmp, 'envtool')
        subprocess.run(['gcc', '-O2', '-Wall', '-Wextra', '-Werror', '-o', cls.bin, str(SRC)], check=True)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def run_tool(self, *args):
        return subprocess.run([self.bin, *args], capture_output=True, text=True, env={**os.environ, 'ENVTOOL_TEST': '1'})

    def image(self, data):
        f = tempfile.NamedTemporaryFile(dir=self.tmp, delete=False)
        f.write(data)
        f.close()
        return f.name

    def test_show_anyka8(self):
        r = self.run_tool('show', self.image(anyka8(STOCK)))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('format anyka8', r.stdout)
        self.assertIn('boot_normal=readcfg; run read_kernel; bootm ${loadaddr}', r.stdout)

    def test_set_keeps_the_anyka8_header(self):
        dev = self.image(anyka8(STOCK))
        with open(dev, 'rb') as f:
            before = f.read()
        r = self.run_tool('set', dev, dev + '.bak', 'sdload=mmc dev 0; mmc rescan; fatload mmc 0:1 0x82000000 tc100test/c66.img',
                          'bootcmd=run sdload sdboot; run boot_normal')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('format anyka8', r.stdout)
        with open(dev, 'rb') as f:
            d = f.read()
        self.assertEqual(len(d), 4096)
        self.assertEqual(d[:4], b'\xff' * 4)
        self.assertEqual(int.from_bytes(d[4:8], 'little'), crc32_bzip2(d[8:]))
        self.assertNotEqual(int.from_bytes(d[:4], 'little'), zlib.crc32(d[4:]) & 0xffffffff)   # not rewritten as std4
        with open(dev + '.bak', 'rb') as f:
            self.assertEqual(f.read(), before)                                                # backup = original
        out = self.run_tool('show', dev).stdout
        self.assertIn('bootcmd=run sdload sdboot; run boot_normal', out)
        self.assertIn('bootdelay=1', out)                                                         # the rest is kept

    def test_std4_unchanged(self):
        dev = self.image(std4(STOCK))
        self.assertIn('format std4', self.run_tool('show', dev).stdout)
        r = self.run_tool('set', dev, dev + '.bak', 'sdboot=bootm 0x82000000')
        self.assertEqual(r.returncode, 0, r.stderr)
        with open(dev, 'rb') as f:
            d = f.read()
        self.assertEqual(int.from_bytes(d[:4], 'little'), zlib.crc32(d[4:]) & 0xffffffff)

    def test_damaged_anyka8_is_refused_and_untouched(self):
        img = bytearray(anyka8(STOCK))
        img[100] ^= 1
        dev = self.image(bytes(img))
        r = self.run_tool('set', dev, dev + '.bak', 'sdboot=bootm 0x82000000')
        self.assertEqual(r.returncode, 2)
        with open(dev, 'rb') as f:
            self.assertEqual(f.read(), bytes(img))
        self.assertFalse(os.path.exists(dev + '.bak'))


class StockHookAnyka8(unittest.TestCase):
    def test_sd_load_commands_follow_the_env_format(self):
        hook = HOOK.read_text(encoding="utf-8")
        self.assertIn('"sdload=${SDINIT}fatload mmc $SDDEV 0x82000000 tc100test/c66.img; '
                      'fatload mmc $SDDEV 0x81000000 tc100test/c66rd.gz"', hook)
        m = re.search(r'SDDEV=0; SDINIT=\n(.*?)\nfi\n', hook, re.S)
        self.assertTrue(m, 'the anyka8 branch of the SD load commands')
        block = m.group(1)
        self.assertIn('"$envfmt" = anyka8', block)
        self.assertIn('SDDEV=0:1; SDINIT="mmc dev 0; mmc rescan; "', block)
        # the format comes from envtool's own header line, read before the write
        self.assertLess(hook.index('envfmt=$(sed'), hook.index('"$K/envtool" set'))


if __name__ == '__main__':
    unittest.main()
