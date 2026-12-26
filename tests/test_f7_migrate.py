"""Host tests for v3/install/migrate-f6-to-f7.sh (--check pre-flight validator)."""
import os
import shutil
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'v3' / 'install' / 'migrate-f6-to-f7.sh'
BB = shutil.which('busybox')
SH = [BB, 'ash'] if BB else ['sh']


def mk_mtd(base, dev_dir, spec):
    for i, (name, size, data) in enumerate(spec):
        d = base / f'mtd{i}'
        d.mkdir(parents=True, exist_ok=True)
        (d / 'name').write_text(name + '\n', encoding='utf-8')
        (d / 'size').write_text(str(size) + '\n', encoding='utf-8')
        (dev_dir / f'mtd{i}ro').write_bytes(data)


def mk_pkg(pkg_dir, bad_dtb=False, big_stack=False):
    pkg_dir.mkdir(parents=True, exist_ok=True)
    if bad_dtb:
        dtb = b'partition@7ce000 partition@7ee000 partition@7f7000'
    else:
        dtb = b'partition@43b000 partition@60a000 partition@7d9000 partition@7e0000 partition@7f0000 stack_a stack_b'
    (pkg_dir / 'c66.img').write_bytes(b'\x27\x05\x19\x56' + b'\x00' * 60 + dtb)
    (pkg_dir / 'c66rd.gz').write_bytes(b'\xfd\x37\x7a\x58\x5a\x00' + b'\x00' * (2012654 - 6))
    sqfs_sz = 1896448 + 4096 if big_stack else 1024
    (pkg_dir / 'stack.sqfs').write_bytes(b'hsqs' + b'\x00' * (sqfs_sz - 4))


def mk_sqfs_hdr(used_bytes):
    b = bytearray(64)
    b[0:4] = b'hsqs'
    struct.pack_into('<Q', b, 40, used_bytes)
    return bytes(b)


class MigrateF6ToF7Check(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.t = Path(self.tmp.name)
        self.sys = self.t / 'sys'
        self.dev = self.t / 'dev'
        self.pkg = self.t / 'pkg'
        self.dev.mkdir()
        mk_pkg(self.pkg)

    def tearDown(self):
        self.tmp.cleanup()

    def run_check(self):
        env = dict(os.environ, M_SYS=str(self.sys), M_DEV=str(self.dev))
        return subprocess.run(SH + [str(SCRIPT), '--check', str(self.pkg)], capture_output=True, text=True, env=env)

    def test_valid_f6_with_hsqs_vendor_passes(self):
        cfg = b'TC1CFG 511 20068 0123456789abcdef0123456789abcdef\n'
        mk_mtd(self.sys, self.dev, [
            ('stack', 0x393000, b''),
            ('vendor', 0x20000, mk_sqfs_hdr(11074)),
            ('cfga', 0x9000, cfg),
            ('cfgb', 0x9000, cfg),
        ])
        r = self.run_check()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('RESULT: READY FOR F7', r.stdout)

    def test_oversized_vendor_refused(self):
        cfg = b'TC1CFG 511 20068 0123456789abcdef0123456789abcdef\n'
        mk_mtd(self.sys, self.dev, [
            ('stack', 0x393000, b''),
            ('vendor', 0x20000, mk_sqfs_hdr(32768)),  # > 28 KiB
            ('cfga', 0x9000, cfg),
            ('cfgb', 0x9000, cfg),
        ])
        r = self.run_check()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('exceeds F7 limit', r.stdout)

    def test_old_f6_kernel_refused(self):
        mk_pkg(self.pkg, bad_dtb=True)
        cfg = b'TC1CFG 1 100 0123456789abcdef0123456789abcdef\n'
        mk_mtd(self.sys, self.dev, [
            ('stack', 0x393000, b''),
            ('vendor', 0x20000, mk_sqfs_hdr(11074)),
            ('cfga', 0x9000, cfg),
            ('cfgb', 0x9000, cfg),
        ])
        r = self.run_check()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('DTB missing', r.stdout)

    def test_oversized_stack_refused(self):
        mk_pkg(self.pkg, big_stack=True)
        cfg = b'TC1CFG 1 100 0123456789abcdef0123456789abcdef\n'
        mk_mtd(self.sys, self.dev, [
            ('stack', 0x393000, b''),
            ('vendor', 0x20000, mk_sqfs_hdr(11074)),
            ('cfga', 0x9000, cfg),
            ('cfgb', 0x9000, cfg),
        ])
        r = self.run_check()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('stack.sqfs', r.stdout)

    def test_already_f7_refused(self):
        mk_mtd(self.sys, self.dev, [
            ('stack_a', 0x1cf000, b''),
            ('stack_b', 0x1cf000, b''),
            ('vendor', 0x7000, b''),
            ('cfga', 0x10000, b''),
            ('cfgb', 0x10000, b''),
        ])
        r = self.run_check()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("no F6 'stack'", r.stdout)


if __name__ == '__main__':
    unittest.main()
