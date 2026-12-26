#!/usr/bin/env python3
"""Flash layout F6: stack 0x2b3000 -> 0x393000 bytes, vendor 1 MiB at 0x6ee000 -> 128 KiB at 0x7ce000.

The web update to F6 is run by the camera's previous update66.sh, which never moves the vendor image: on a camera of
the F6 layout the image may still sit at its old place, offset 0x2b3000 of the grown stack partition. These tests
cover, on stand-in MTD partitions (plain files) with stand-in mount / losetup / flashw:
- v3/linux66-sd/vendor-mount: the vendor partition first, else the old place (read-only loop), never a write;
- update66.sh check: an old-table package refused on F6, a stack that would overwrite an image that cannot move refused;
- update66.sh vendor_move / vendor_moved: the copy, its read-back, a half-written copy not counted as moved;
- the places that depend on the table (patch 0010, install66.sh, restore-stock.sh, the three /vendor mounts).
"""
import hashlib
import os
import shutil
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
B = 4096
OLD_STACK, NEW_STACK = 0x2b3000, 0x393000
OLD_VENDOR, NEW_VENDOR = 0x100000, 0x20000
# plain sh: busybox ash would run its own mount / losetup applets instead of the stand-ins of PATH (the busybox
# applets these scripts use to read the squashfs header are checked in BusyboxApplets)
SH = ['sh']


def text(p):
    return (ROOT / p).read_text(encoding='utf-8')


TSET = 1735689600	# 2025-01-01: image times from a set clock (vendor-mount TIME_SET, update66.sh)


def sqfs(used, fill=None, mkfs_time=1000):
    """a stand-in squashfs image: the magic, mkfs_time at 8, bytes_used at 40, padded to whole 4 KiB blocks"""
    n = (used + B - 1) // B * B
    body = bytearray(fill if fill is not None else os.urandom(n))
    body[0:4] = b'hsqs'
    body[8:12] = struct.pack('<I', mkfs_time)
    body[40:48] = struct.pack('<Q', used)
    return bytes(body[:n])


STUBS = {
    # mount: logs its arguments, succeeds when the device (or the loop's backing file at its offset) starts with hsqs
    'mount': r'''#!/bin/sh
eval dev=\${$(($#-1))}; eval dir=\${$#}
echo "mount $*" >> "$STUB_LOG"
case $dev in
  /dev/loop*) read -r off f < "$STUB_STATE/${dev##*/}" || exit 1
              m=$(dd if="$f" bs=1 skip="$off" count=4 2>/dev/null) ;;
  *) m=$(head -c 4 "$dev") ;;
esac
[ "$m" = hsqs ] || exit 1
[ -n "$STUB_MOUNT_FAIL" ] && case $dev in *"$STUB_MOUNT_FAIL"*) exit 1 ;; esac
exit 0
''',
    'umount': '#!/bin/sh\necho "umount $*" >> "$STUB_LOG"\n',
    'losetup': r'''#!/bin/sh
S=$STUB_STATE
echo "losetup $*" >> "$STUB_LOG"
case "$1" in
  -f) n=0; while [ -e "$S/loop$n" ]; do n=$((n+1)); done; echo "/dev/loop$n"; exit 0 ;;
  -d) rm -f "$S/${2##*/}"; exit 0 ;;
esac
ro=0; off=0
while [ $# -gt 2 ]; do case "$1" in -r) ro=1; shift ;; -o) off=$2; shift 2 ;; *) shift ;; esac; done
[ $ro = 1 ] || { echo "stub losetup: not read only" >&2; exit 9; }
echo "$off $2" > "$S/${1##*/}"
''',
}


class Flash:
    """stand-in MTD partitions: sysfs (name, size) and the block devices as plain files"""

    def __init__(self, t, stack, vendor):
        self.t = t
        self.sys = t / 'sys'
        self.blk = t / 'mtdblock'
        parts = [('initrd', 0x200000), ('stack', stack), ('vendor', vendor)]
        for i, (name, size) in enumerate(parts, start=4):
            for d in (self.sys / f'mtd{i}', self.sys / f'mtd{i}ro'):
                d.mkdir(parents=True)
                (d / 'name').write_text(name + '\n')
                (d / 'size').write_text(f'{size}\n')
            (t / f'mtdblock{i}').write_bytes(b'\xff' * size)
        self.num = {n: i for i, (n, _) in enumerate(parts, start=4)}

    def dev(self, name):
        return self.t / f'mtdblock{self.num[name]}'

    def put(self, name, off, data):
        with open(self.dev(name), 'r+b') as f:
            f.seek(off)
            f.write(data)

    def read(self, name, off, n):
        with open(self.dev(name), 'rb') as f:
            f.seek(off)
            return f.read(n)


class Base(unittest.TestCase):
    def setUp(self):
        self.t = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.t, True)
        (self.t / 'bin').mkdir()
        for name, body in STUBS.items():
            p = self.t / 'bin' / name
            p.write_text(body)
            p.chmod(0o755)
        (self.t / 'state').mkdir()
        self.log = self.t / 'calls.log'
        self.log.write_text('')
        self.env = dict(os.environ, PATH=f"{self.t / 'bin'}:{os.environ['PATH']}", STUB_STATE=str(self.t / 'state'),
                        STUB_LOG=str(self.log))

    def calls(self):
        return self.log.read_text(encoding="utf-8").splitlines()


@unittest.skipIf(os.name == 'nt', 'POSIX sh and stand-in commands')
class VendorMount(Base):
    def run_vm(self, flash, **env):
        mounts = self.t / 'mounts'
        mounts.write_text('')
        e = dict(self.env, VENDOR_MOUNT_SYS=str(flash.sys), VENDOR_MOUNT_DEV=str(flash.blk),
                 VENDOR_MOUNT_MOUNTS=str(mounts), **env)
        return subprocess.run(SH + [str(ROOT / 'v3/linux66-sd/vendor-mount'), str(self.t / 'vendor')], env=e,
                              capture_output=True, text=True, timeout=60)

    def test_old_layout_mounts_the_vendor_partition(self):
        f = Flash(self.t, OLD_STACK, OLD_VENDOR)
        f.put('vendor', 0, sqfs(40000))
        r = self.run_vm(f)
        self.assertEqual((r.returncode, r.stdout.strip()), (0, 'vendor'), r.stderr)
        self.assertTrue(any(c.startswith('mount -t squashfs -o ro') and c.endswith('mtdblock6 ' + str(self.t / 'vendor'))
                            for c in self.calls()), self.calls())

    def test_f6_moved_mounts_the_vendor_partition(self):
        f = Flash(self.t, NEW_STACK, NEW_VENDOR)
        img = sqfs(40000)
        f.put('vendor', 0, img)
        f.put('stack', OLD_STACK, img)               # the old copy is still there (identical moved bytes): the partition wins
        r = self.run_vm(f)
        self.assertEqual(r.stdout.strip(), 'vendor')
        self.assertFalse([c for c in self.calls() if c.startswith('losetup')])

    def test_f6_not_moved_mounts_the_old_place_read_only(self):
        f = Flash(self.t, NEW_STACK, NEW_VENDOR)
        f.put('stack', OLD_STACK, sqfs(90000))
        r = self.run_vm(f)
        self.assertEqual((r.returncode, r.stdout.strip()), (0, 'legacy'), r.stderr)
        self.assertIn(f'losetup -r -o {OLD_STACK} /dev/loop0 {f.dev("stack")}', self.calls())

    def test_f6_broken_vendor_partition_falls_back_to_the_old_place(self):
        f = Flash(self.t, NEW_STACK, NEW_VENDOR)
        img = sqfs(40000)
        f.put('vendor', 0, img)                      # half-written: the magic, but it does not mount
        f.put('stack', OLD_STACK, img)
        r = self.run_vm(f, STUB_MOUNT_FAIL='mtdblock6')
        self.assertEqual(r.stdout.strip(), 'legacy')

    def test_f6_equal_mkfs_time_mismatched_bytes_prefers_legacy(self):
        # AU-12: equal mkfs_time with corrupted vendor copy (different bytes after superblock) prefers legacy
        f = Flash(self.t, NEW_STACK, NEW_VENDOR)
        f.put('vendor', 0, sqfs(40000, mkfs_time=TSET + 1000))
        f.put('stack', OLD_STACK, sqfs(40000, mkfs_time=TSET + 1000))
        r = self.run_vm(f)
        self.assertEqual(r.stdout.strip(), 'legacy')

    def test_f6_newer_image_wins(self):
        # an SD install on F6 wrote a newer image to the partition: it wins over the old place
        f = Flash(self.t, NEW_STACK, NEW_VENDOR)
        f.put('vendor', 0, sqfs(40000, mkfs_time=TSET + 2000))
        f.put('stack', OLD_STACK, sqfs(40000, mkfs_time=TSET + 1000))
        self.assertEqual(self.run_vm(f).stdout.strip(), 'vendor')
        # a stale image at 0x7ce000 (left by an SD downgrade) is older than the one at the old place: the old place wins
        g = Flash(self.t / 'g', NEW_STACK, NEW_VENDOR) if (self.t / 'g').mkdir() is None else None
        g.put('vendor', 0, sqfs(40000, mkfs_time=TSET + 1000))
        g.put('stack', OLD_STACK, sqfs(40000, mkfs_time=TSET + 3000))
        self.assertEqual(self.run_vm(g).stdout.strip(), 'legacy')
        # DEV audit 01/12: an SD install made before the clock was set (1970) still wins over an older image
        h = Flash(self.t / 'h', NEW_STACK, NEW_VENDOR) if (self.t / 'h').mkdir() is None else None
        h.put('vendor', 0, sqfs(40000, mkfs_time=1000))
        h.put('stack', OLD_STACK, sqfs(40000, mkfs_time=TSET + 3000))
        self.assertEqual(self.run_vm(h).stdout.strip(), 'vendor')

    def test_f6_nothing_anywhere(self):
        f = Flash(self.t, NEW_STACK, NEW_VENDOR)
        self.assertEqual(self.run_vm(f).returncode, 1)

    def test_old_place_ignored_on_the_old_layout_and_when_too_large(self):
        f = Flash(self.t, OLD_STACK, OLD_VENDOR)     # old table: the stack partition ends at the old place
        self.assertEqual(self.run_vm(f).returncode, 1)
        g = Flash(self.t / 'g', NEW_STACK, NEW_VENDOR) if (self.t / 'g').mkdir() is None else None
        img = bytearray(sqfs(B))
        img[40:48] = struct.pack('<Q', 0x100001)      # bytes_used beyond the old 1 MiB partition: not a vendor image
        g.put('stack', OLD_STACK, bytes(img))
        self.assertEqual(self.run_vm(g).returncode, 1)

    def test_never_writes(self):
        s = text('v3/linux66-sd/vendor-mount')
        code = '\n'.join(l for l in s.splitlines() if not l.lstrip().startswith('#'))
        for bad in ('flashw', 'flashcp', 'flash_erase', 'of=', '> /dev', '>/dev/mtd'):
            self.assertNotIn(bad, code)
        self.assertIn('losetup -r -o', code)


@unittest.skipIf(os.name == 'nt', 'POSIX sh and stand-in commands')
class VendorMove(Base):
    """the f6, write_part and vendor_move blocks of update66.sh with a stand-in flashw writing into the files"""

    def script(self, flash, flashw_partial=False):
        s = text('v3/install/update66.sh')
        part_size = next(l for l in s.splitlines() if l.startswith('part_size() {')) + '\n'
        blocks = part_size + ''.join(s[s.index(f'# BEGIN {b}'):s.index(f'# END {b}')]
                                     for b in ('f6', 'write_part', 'vendor_move'))
        blocks = blocks.replace('/sys/class/mtd', str(flash.sys))
        # flashw stand-in: -m MD5 [-b DIR] PART FILE; checks the md5 and the allow-list, writes FILE at the start of PART
        fw = self.t / 'flashw'
        fw.write_text('#!/bin/sh\n'
                      'echo "flashw $* allow=$FLASHW_ALLOW" >> "$STUB_LOG"\n'
                      'm=$2; shift 2; [ "$1" = -b ] && shift 2; p=$1; f=$2\n'
                      'case " $FLASHW_ALLOW " in *" $p "*) ;; *) exit 2 ;; esac\n'
                      '[ "$(md5sum < "$f" | cut -d" " -f1)" = "$m" ] || exit 3\n'
                      f'n=$(grep -l "^$p$" {flash.sys}/mtd[0-9]/name | head -n 1); n=${{n%/name}}; n=${{n##*/mtd}}\n'
                      + ('dd if="$f" of=' + str(flash.blk) + '$n bs=4096 count=1 conv=notrunc 2>/dev/null; exit 5\n'
                         if flashw_partial else
                         'dd if="$f" of=' + str(flash.blk) + '$n bs=4096 conv=notrunc 2>/dev/null; exit 0\n'))
        fw.chmod(0o755)
        p = self.t / 'move.sh'
        p.write_text('say() { echo "$*"; }\nLOG=; BK=\nR=' + str(self.t) + '\n' + blocks +
                     'case $1 in moved) vendor_moved; echo "rc=$?" ;; move) vendor_move; echo "rc=$?" ;; '
                     'f6) f6_layout; echo "rc=$?" ;; esac\n')
        return p

    def run_move(self, flash, what, partial=False):
        e = dict(self.env, UPDATE66_MTDBLOCK=str(flash.blk), FLASHW=str(self.t / 'flashw'),
                 FWLOG=str(self.t / 'fw.log'), RETRY_SLEEP='0', SIMFAIL=str(self.t / 'nosim'))
        r = subprocess.run(SH + [str(self.script(flash, partial)), what], env=e, capture_output=True, text=True,
                           timeout=120)
        return r

    def test_moves_and_counts_as_moved(self):
        f = Flash(self.t, NEW_STACK, NEW_VENDOR)
        img = sqfs(70000)
        f.put('stack', OLD_STACK, img)
        self.assertIn('rc=0', self.run_move(f, 'f6').stdout)
        self.assertIn('rc=1', self.run_move(f, 'moved').stdout)
        r = self.run_move(f, 'move')
        self.assertIn('rc=0', r.stdout, r.stderr + str(self.calls()))
        self.assertEqual(f.read('vendor', 0, len(img)), img)
        self.assertEqual(f.read('stack', OLD_STACK, len(img)), img, 'the old place is only read')
        self.assertIn('rc=0', self.run_move(f, 'moved').stdout)
        fw = [c for c in self.calls() if c.startswith('flashw')]
        self.assertEqual(len(fw), 1)
        self.assertIn(' vendor ', fw[0])
        self.assertIn('allow=stack stack_a stack_b kernel initrd vendor', fw[0])
        self.assertTrue(any(c.startswith('losetup -r /dev/loop0') for c in self.calls()), 'the RAM copy is test-mounted')

    def test_half_written_copy_is_not_moved(self):
        f = Flash(self.t, NEW_STACK, NEW_VENDOR)
        f.put('stack', OLD_STACK, sqfs(70000))
        r = self.run_move(f, 'move', partial=True)
        self.assertIn('rc=1', r.stdout)
        self.assertEqual(f.read('vendor', 0, 4), b'hsqs', 'the first block got written')
        self.assertIn('rc=1', self.run_move(f, 'moved').stdout, 'a partial copy must not count as moved')

    def test_newer_sd_install_is_moved_and_never_overwritten(self):
        """an SD install on F6 wrote a newer image (other bytes, later mkfs_time): it counts as moved, nothing is copied"""
        f = Flash(self.t, NEW_STACK, NEW_VENDOR)
        new = sqfs(30000, mkfs_time=TSET + 2000)
        f.put('vendor', 0, new)
        f.put('stack', OLD_STACK, sqfs(70000, mkfs_time=TSET + 1000))
        self.assertIn('rc=0', self.run_move(f, 'moved').stdout)
        self.assertEqual(f.read('vendor', 0, len(new)), new)

    def test_sd_install_before_the_clock_was_set_is_never_overwritten(self):
        """DEV audit 01/12: an SD install on F6 before NTP (mkfs_time in 1970) against an older image made with a set
        clock: the vendor partition stays, nothing is copied over it"""
        f = Flash(self.t, NEW_STACK, NEW_VENDOR)
        new = sqfs(30000, mkfs_time=500)
        f.put('vendor', 0, new)
        f.put('stack', OLD_STACK, sqfs(70000, mkfs_time=TSET + 1000))
        self.assertIn('rc=0', self.run_move(f, 'moved').stdout)
        self.assertEqual(f.read('vendor', 0, len(new)), new)

    def test_stale_older_image_in_the_partition_is_replaced(self):
        """after an SD downgrade and a web update back to F6, 0x7ce000 still holds an older image: the move copies the
        newer one from the old place over it"""
        f = Flash(self.t, NEW_STACK, NEW_VENDOR)
        f.put('vendor', 0, sqfs(30000, mkfs_time=TSET + 1000))
        img = sqfs(70000, mkfs_time=TSET + 5000)
        f.put('stack', OLD_STACK, img)
        self.assertIn('rc=1', self.run_move(f, 'moved').stdout)
        self.assertIn('rc=0', self.run_move(f, 'move').stdout)
        self.assertEqual(f.read('vendor', 0, len(img)), img)
        self.assertIn('rc=0', self.run_move(f, 'moved').stdout)

    def test_vendor_backups_are_never_pruned(self):
        s = text('v3/install/update66.sh')
        self.assertNotIn('for p in stack kernel initrd vendor; do\n\t\tls -1 /mnt/sd/tc100-3/backup', s)
        self.assertIn('vendor-image-$(date', s)

    def test_nothing_to_move_and_too_large(self):
        f = Flash(self.t, NEW_STACK, NEW_VENDOR)
        self.assertIn('rc=2', self.run_move(f, 'move').stdout)
        f.put('stack', OLD_STACK, sqfs(300000))       # an install before 3.0.1-rc35: vendor libraries in the image
        self.assertIn('rc=3', self.run_move(f, 'move').stdout)
        self.assertFalse([c for c in self.calls() if c.startswith('flashw')])

    def test_old_layout_is_not_f6(self):
        f = Flash(self.t, OLD_STACK, OLD_VENDOR)
        self.assertIn('rc=1', self.run_move(f, 'f6').stdout)


@unittest.skipIf(os.name == 'nt', 'POSIX sh')
class UpdateCheck(Base):
    """update66.sh check on an F6 camera: the package's table and the room of the vendor image"""

    def package(self, d, new_table=True, stack_size=1000):
        d.mkdir(parents=True)
        (d / 'VERSION').write_text('3.3.0-test\n')
        (d / 'stack.sqfs').write_bytes(b'hsqs' + os.urandom(stack_size - 4))
        dtb = b'\xd0\x0d\xfe\xed' + (b'partition@7ce000' if new_table else b'partition@6ee000') + os.urandom(64)
        (d / 'c66.img').write_bytes(os.urandom(300) + dtb)
        (d / 'c66rd.gz').write_bytes(os.urandom(300))
        (d / 'MD5SUMS').write_text(''.join('%s  %s\n' % (hashlib.md5((d / n).read_bytes()).hexdigest(), n)
                                           for n in ('stack.sqfs', 'c66.img', 'c66rd.gz', 'VERSION')))
        return d

    def check(self, flash, d):
        lib = self.t / 'lib'
        lib.mkdir(exist_ok=True)
        (lib / 'imgcheck.sh').write_text('initrd_img_check() { echo ok; }\nkernel_img_check() { echo ok; }\n')
        # kernel and initrd partitions too (check reads their size)
        for n, (name, size) in enumerate((('kernel', 0x200000),), start=1):
            for x in (flash.sys / f'mtd{n}', flash.sys / f'mtd{n}ro'):
                x.mkdir(parents=True, exist_ok=True)
                (x / 'name').write_text(name + '\n')
                (x / 'size').write_text(f'{size}\n')
        (self.t / 'flashmode').write_text('')
        s = text('v3/install/update66.sh').replace('/tmp/flashmode', str(self.t / 'flashmode')) \
            .replace('/sys/class/mtd', str(flash.sys))
        p = self.t / 'update66.sh'
        p.write_text(s)
        e = dict(self.env, UPDATE66_LIB=str(lib), UPDATE66_SIGCHECK=str(self.t / 'nosigcheck'),
                 UPDATE66_KEYDIRS=str(self.t / 'nokeys'), UPDATE66_SIGST=str(self.t / 'sig'),
                 UPDATE66_BOOTCONF=str(self.t / 'noconf'), UPDATE66_MTDBLOCK=str(flash.blk),
                 UPDATE66_SHA256SUM=str(self.t / 'nosha'))
        e.pop('UPDATE_REQUIRE_SIG', None)
        r = subprocess.run(SH + [str(p), 'check', str(d)], env=e, capture_output=True, text=True, timeout=60)
        return r.returncode, r.stdout.strip()

    def test_f6_accepts_a_new_table_package(self):
        f = Flash(self.t, NEW_STACK, NEW_VENDOR)
        rc, out = self.check(f, self.package(self.t / 'p'))
        self.assertEqual((rc, out.splitlines()[-1]), (0, 'ok'), out)

    def test_f6_refuses_an_old_table_package(self):
        f = Flash(self.t, NEW_STACK, NEW_VENDOR)
        rc, out = self.check(f, self.package(self.t / 'p', new_table=False))
        self.assertEqual(rc, 1)
        self.assertIn('flash layout of before F6', out)
        self.assertIn('SD card', out)

    def test_old_layout_accepts_both_tables(self):
        # the migration package itself is checked by the old update66.sh; the new one also accepts an old-table one there
        f = Flash(self.t, OLD_STACK, OLD_VENDOR)
        self.assertEqual(self.check(f, self.package(self.t / 'p', new_table=False))[0], 0)
        f2 = Flash(self.t / 'b', OLD_STACK, OLD_VENDOR) if (self.t / 'b').mkdir() is None else None
        self.assertEqual(self.check(f2, self.package(self.t / 'q'))[0], 0)

    def test_big_stack_with_an_image_that_cannot_move_is_refused_before_anything(self):
        f = Flash(self.t, NEW_STACK, NEW_VENDOR)
        f.put('stack', OLD_STACK, sqfs(300000))
        rc, out = self.check(f, self.package(self.t / 'p', stack_size=OLD_STACK + 4096))
        self.assertEqual(rc, 1)
        self.assertIn('does not fit the new vendor partition', out)
        # the same image with a stack that ends before the old place: accepted (the image stays where it is)
        rc, out = self.check(f, self.package(self.t / 'q', stack_size=OLD_STACK))
        self.assertEqual(rc, 0, out)


@unittest.skipUnless(shutil.which('busybox'), 'busybox')
class BusyboxApplets(unittest.TestCase):
    """the camera runs these scripts with busybox: its dd / od / awk / head read bytes_used as the stand-in tests do"""

    def test_bytes_used_with_busybox(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / 'img'
            f.write_bytes(bytes([0xff]) * B + sqfs(123457) + bytes([0xff]) * B)
            awk = "busybox awk 'NR == 1 && NF == 3 { print $2 + $3 * 65536 }'"
            cmd = ('m=$(busybox dd if=%s bs=4096 skip=1 count=1 2>/dev/null | busybox head -c 4); '
                   'u=$(busybox dd if=%s bs=4096 skip=1 count=1 2>/dev/null | busybox dd bs=1 skip=40 count=4 2>/dev/null | '
                   'busybox od -d | %s); echo "$m $u"') % (f, f, awk)
            r = subprocess.run(['busybox', 'ash', '-c', cmd], capture_output=True, text=True)
            self.assertEqual(r.stdout.strip(), 'hsqs 123457', r.stderr)

    def test_scripts_parse_with_ash(self):
        for p in ('v3/linux66-sd/vendor-mount', 'v3/install/update66.sh', 'v3/install/restore-stock.sh',
                  'v3/install/install66.sh'):
            self.assertEqual(subprocess.run(['busybox', 'ash', '-n', str(ROOT / p)]).returncode, 0, p)


class Places(unittest.TestCase):
    """everything that depends on the table agrees on F6"""

    def test_patch_0010_table(self):
        import glob
        p = Path(glob.glob(str(ROOT / 'patches/kernel-6.18/series/0010-spi-*.patch'))[0]).read_text(encoding='utf-8')
        self.assertIn('partition@7ce000 {', p)
        self.assertIn('reg = <0x43b000 0x393000>;', p)
        self.assertIn('reg = <0x7ce000 0x020000>;', p)
        self.assertNotIn('partition@6ee000', p)

    def test_update66_reads_the_package_table_from_its_dtb(self):
        s = text('v3/install/update66.sh')
        self.assertIn("grep -q -a 'partition@7ce000' \"$D/c66.img\"", s)
        # the move comes before the write loop
        self.assertLess(s.index('if f6_layout && ! vendor_moved; then'), s.index('for p in "$_tstack:stack.sqfs" kernel:c66.img'
                                                                                   ' initrd:c66rd.gz; do\n\tf=$D'))

    def test_the_vendor_mounts_use_the_helper(self):
        # autorun no longer mounts /vendor itself (AU-44, 2026-12-04): rtsp-launch.sh and flashmode-prep.sh do
        self.assertNotIn('vendor-mount', text('v3/autorun-linux66.sh'))
        for p, call in (('v3/linux66-sd/rtsp-launch.sh', 'sh /mnt/v3/linux66-sd/vendor-mount /vendor'),
                        ('v3/linux66-sd/flashmode-prep.sh', 'sh $R/v3/linux66-sd/vendor-mount /vendor')):
            s = text(p)
            self.assertIn(call, s, p)
            self.assertNotIn('mount -t squashfs -o ro "/dev/mtdblock${_vd', s, p)

    def test_install_and_restore_follow_the_running_table(self):
        self.assertIn('VENDOR_MAX=$(part_size vendor)', text('v3/install/install66.sh'))
        r = text('v3/install/restore-stock.sh')
        self.assertIn('cut_part stack 0x43b000 $SS', r)
        self.assertIn('cut_part vendor $((0x43b000 + SS)) $VS', r)
        self.assertIn('-eq $((0x7ee000))', r)
        self.assertNotIn('cut_part vendor 0x6ee000', r)


if __name__ == '__main__':
    unittest.main()
