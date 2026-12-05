#!/usr/bin/env python3
"""Issue #18 (TS100): the sensor tuning file from the stock firmware still in the flash, and the sensor reset pin.

v3/install/isp-from-stock.sh reads the stock /usr squashfs out of the 6.6 'initrd' + 'stack' + 'vendor' partitions
(block 509 = flash 0x438000 first, then every 4 KiB block) and copies isp_f23*mipi*.conf. The stock /usr is 829 blocks
long and ends in 'vendor' (issue #18: 3.2.3-rc1 read only initrd + stack, a truncated image). On the host the MTD
partitions are plain files, and losetup / mount / umount are stand-ins (PATH) that unpack the squashfs at the offset with unsquashfs.
The squashfs images are made here (synthetic content, no vendor data).
"""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'v3/install/isp-from-stock.sh'
BLOCK = 4096

STUBS = {
    'losetup': r'''#!/bin/sh
S=$STUB_STATE
case "$1" in
  -f) n=0; while [ -e "$S/loop$n" ]; do n=$((n+1)); done; echo "/dev/loop$n"; exit 0 ;;
  -d) rm -f "$S/${2##*/}"; exit 0 ;;
esac
ro=0; off=0
while [ $# -gt 2 ]; do case "$1" in -r) ro=1; shift ;; -o) off=$2; shift 2 ;; *) shift ;; esac; done
[ $ro = 1 ] || { echo "stub losetup: not read only" >&2; exit 9; }
echo "$off $2" > "$S/${1##*/}"
''',
    'mount': r'''#!/bin/sh
S=$STUB_STATE
eval dev=\${$(($#-1))}; eval dir=\${$#}
read off img < "$S/${dev##*/}" || exit 1
dd if="$img" of="$S/part.sqfs" bs=4096 skip=$((off/4096)) 2>/dev/null
rmdir "$dir" 2>/dev/null
unsquashfs -q -n -d "$dir" "$S/part.sqfs" >/dev/null 2>&1 || { mkdir -p "$dir"; exit 1; }
echo "$dir" > "$S/mounted"
''',
    'umount': r'''#!/bin/sh
[ -d "$1" ] && rm -rf "$1"/* "$1"/.[!.]* 2>/dev/null
rm -f "$STUB_STATE/mounted"
exit 0
''',
}


@unittest.skipUnless(shutil.which('mksquashfs') and shutil.which('unsquashfs'), 'squashfs-tools needed')
class IspFromStock(unittest.TestCase):
    def setUp(self):
        self.t = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.t, True)
        for name, body in STUBS.items():
            p = self.t / 'bin' / name
            p.parent.mkdir(exist_ok=True)
            p.write_text(body)
            p.chmod(0o755)
        (self.t / 'state').mkdir()
        (self.t / 'tmp').mkdir()
        sysd = self.t / 'sys'
        for n, name in [(4, 'initrd'), (5, 'stack'), (6, 'vendor')]:
            (sysd / f'mtd{n}').mkdir(parents=True)
            (sysd / f'mtd{n}' / 'name').write_text(name + '\n')
            (sysd / f'mtd{n}ro').mkdir()
            (sysd / f'mtd{n}ro' / 'name').write_text(name + '\n')

    def squashfs(self, files):
        src = self.t / 'src'
        shutil.rmtree(src, True)
        for rel, data in files.items():
            p = src / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)
        out = self.t / 'img.sqfs'
        out.unlink(missing_ok=True)
        subprocess.run(['mksquashfs', str(src), str(out), '-quiet', '-noappend', '-comp', 'xz'], check=True,
                       capture_output=True)
        return out.read_bytes()

    # the 6.6 partitions (patch 0010): initrd 0x23b000 + 0x200000, stack 0x43b000 + 0x2b3000, vendor 0x6ee000 + 0x100000
    INITRD, STACK, VENDOR = 0x200000 // BLOCK, 0x2b3000 // BLOCK, 0x100000 // BLOCK

    def flash(self, sq=None, block=509, vendor=True):
        """initrd + stack (+ vendor) as files of their real sizes; the squashfs at `block` of their concatenation (may
        cross the boundaries)."""
        img = bytearray(b'\xff' * (BLOCK * (self.INITRD + self.STACK + self.VENDOR)))
        if sq is not None:
            img[block * BLOCK:block * BLOCK + len(sq)] = sq
        a, b = BLOCK * self.INITRD, BLOCK * (self.INITRD + self.STACK)
        (self.t / 'mtdblock4').write_bytes(bytes(img[:a]))
        (self.t / 'mtdblock5').write_bytes(bytes(img[a:b]))
        if vendor:
            (self.t / 'mtdblock6').write_bytes(bytes(img[b:]))
        else:   # an older layout without 'vendor': the first two are still read
            shutil.rmtree(self.t / 'sys' / 'mtd6', True)
            shutil.rmtree(self.t / 'sys' / 'mtd6ro', True)

    def run_script(self, dest):
        env = dict(os.environ, PATH=f"{self.t / 'bin'}:{os.environ['PATH']}", STUB_STATE=str(self.t / 'state'),
                   ISP_STOCK_MTD_SYS=str(self.t / 'sys'), ISP_STOCK_MTD_DEV=str(self.t / 'mtdblock'),
                   ISP_STOCK_TMP=str(self.t / 'tmp'))
        return subprocess.run(['sh', str(SCRIPT), str(dest)], env=env, capture_output=True, text=True, timeout=120)

    def assert_clean(self):
        self.assertEqual(sorted(os.listdir(self.t / 'tmp')), [], 'temporary image or mount point left behind')
        self.assertEqual([f for f in os.listdir(self.t / 'state') if f.startswith('loop')], [], 'loop device left')

    def test_stock_usr_at_0x438000_across_the_partition_boundary(self):
        tuning = os.urandom(5000)
        self.flash(self.squashfs({'local/isp_f23_mipi2lane.conf': tuning, 'local/other.ini': b'x'}))
        dest = self.t / 'isp.conf'
        r = self.run_script(dest)
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        self.assertEqual(dest.read_bytes(), tuning)
        self.assertIn('/local/isp_f23_mipi2lane.conf', r.stdout)
        self.assertIn('block 509', r.stdout)
        self.assert_clean()

    def test_stock_usr_of_829_blocks_ends_in_vendor(self):
        """Issue #18: the real stock /usr (829 blocks from 0x438000) ends at 0x775000, inside 'vendor'; read from
        initrd + stack only, the image is cut after 694 blocks and the squashfs does not mount (3.2.3-rc1)."""
        tuning = os.urandom(6000)
        pad = os.urandom(BLOCK * 820)    # incompressible: the squashfs keeps about the size of the real one
        sq = self.squashfs({'local/isp_f23_mipi2lane.conf': tuning, 'local/zz-pad.bin': pad})
        self.assertGreater(len(sq), BLOCK * (self.INITRD + self.STACK - 509), 'the test squashfs must reach vendor')
        self.assertLess(len(sq), BLOCK * (self.INITRD + self.STACK + self.VENDOR - 509))
        self.flash(sq)
        dest = self.t / 'isp.conf'
        r = self.run_script(dest)
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        self.assertEqual(dest.read_bytes(), tuning)
        self.assertIn('block 509', r.stdout)
        self.assert_clean()

    def test_without_a_vendor_partition_the_first_two_are_read(self):
        tuning = b'older layout\n' * 100
        self.flash(self.squashfs({'local/isp_f23_mipi2lane.conf': tuning}), vendor=False)
        dest = self.t / 'isp.conf'
        r = self.run_script(dest)
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        self.assertEqual(dest.read_bytes(), tuning)
        self.assert_clean()

    def test_other_offset_found_by_the_scan(self):
        tuning = b'tuning of another layout\n' * 50
        self.flash(self.squashfs({'etc/isp_f23_mipi_2lane.conf': tuning}), block=37)
        dest = self.t / 'isp.conf'
        r = self.run_script(dest)
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        self.assertEqual(dest.read_bytes(), tuning)
        self.assertIn('block 37', r.stdout)
        self.assert_clean()

    def test_installed_camera_has_no_stock_usr(self):
        self.flash(None)
        dest = self.t / 'isp.conf'
        r = self.run_script(dest)
        self.assertEqual(r.returncode, 1)
        self.assertFalse(dest.exists())
        self.assert_clean()

    def test_squashfs_without_the_file_is_skipped(self):
        self.flash(self.squashfs({'bin/app': b'\x7fELF' + bytes(100)}))
        dest = self.t / 'isp.conf'
        r = self.run_script(dest)
        self.assertEqual(r.returncode, 1)
        self.assertFalse(dest.exists())
        self.assertFalse((self.t / 'isp.conf.tmp').exists())
        self.assert_clean()

    def test_usage(self):
        r = subprocess.run(['sh', str(SCRIPT)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 2)


class IspFromStockF6(IspFromStock):
    """the same on the flash layout F6 (stack 0x393000, vendor 128 KiB at 0x7ce000): initrd + stack + vendor still cover
    0x23b000-0x7ee000, so the stock /usr is read the same way; it now ends inside stack"""
    STACK, VENDOR = 0x393000 // BLOCK, 0x20000 // BLOCK

    def test_stock_usr_of_829_blocks_ends_in_vendor(self):
        tuning = os.urandom(6000)
        sq = self.squashfs({'local/isp_f23_mipi2lane.conf': tuning, 'local/zz-pad.bin': os.urandom(BLOCK * 820)})
        self.assertLess(len(sq), BLOCK * (self.INITRD + self.STACK - 509), 'on F6 it ends inside stack')
        self.flash(sq)
        dest = self.t / 'isp.conf'
        r = self.run_script(dest)
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        self.assertEqual(dest.read_bytes(), tuning)
        self.assert_clean()


class Wiring(unittest.TestCase):
    def test_rtsp_launch_uses_it_and_says_no_picture(self):
        s = (ROOT / 'v3/linux66-sd/rtsp-launch.sh').read_text(encoding='utf-8')
        self.assertIn('sh /mnt/v3/install/isp-from-stock.sh /lib/firmware/anyka/isp.conf', s)
        self.assertNotIn('the colours will be off', s)
        self.assertIn('no picture', s)
        self.assertIn('[ ! -e /tmp/isp-from-stock.tried ]', s)
        # the copy kept on the card, never over an existing one
        self.assertIn('[ -s "/mnt/sd/config/${ISPN:-isp_f23_mipi_2lane.conf}" ] ||', s)

    def test_install66_falls_back_before_writing(self):
        s = (ROOT / 'v3/install/install66.sh').read_text(encoding='utf-8')
        i = s.index('isp_src() {')
        body = s[i:s.index('\n}\n', i)]
        self.assertIn('/mnt/sd/config/isp_f23_mipi_2lane.conf', body)
        self.assertIn('sh $V/install/isp-from-stock.sh /lib/firmware/anyka/isp.conf', body)

    def test_packaged_in_the_stack(self):
        self.assertIn('cp -r v3/install "$T/v3/"', (ROOT / 'v3/build-stack.sh').read_text(encoding='utf-8'))

    def test_script_never_writes_the_flash(self):
        s = SCRIPT.read_text(encoding='utf-8')
        code = '\n'.join(l for l in s.splitlines() if not l.lstrip().startswith('#'))
        for bad in ('flashw', 'flashcp', 'flash_erase', 'of=/dev/', '> /dev/mtd', '>/dev/mtd', 'mtd_debug'):
            self.assertNotIn(bad, code)
        self.assertIn('losetup -r', code)
        self.assertIn('-o ro', code)


class SensorReset(unittest.TestCase):
    PATCH = ROOT / 'patches/kernel-6.6/series/0026-media-anyka-isp-pulse-the-sensor-reset-gpios-GPIO-49.patch'

    def test_patch_pulses_before_probe_and_has_a_switch(self):
        p = self.PATCH.read_text(encoding='utf-8')
        self.assertIn('+\treset-gpios = <&gpio1 17 1>;', p.replace('\t\t', '\t'))
        self.assertIn('devm_gpiod_get_optional(dev, "reset", GPIOD_ASIS)', p)
        self.assertIn('module_param(sensor_reset, bool, 0644);', p)
        # the pulse comes before the vendor power-on and the id read
        i = p.index('+\tpulse_sensor_reset(vi);')
        self.assertLess(i, p.index(' \twhile ((si = ispdrv_get_sensor(&index))) {'))
        # stock timing: asserted (low) 10 ms, released (high), 20 ms
        body = p[p.index('+static void pulse_sensor_reset'):]
        self.assertLess(body.index('gpiod_direction_output(vi->sensor_reset, 1)'), body.index('msleep(10)'))
        self.assertLess(body.index('gpiod_set_value_cansleep(vi->sensor_reset, 0)'), body.index('msleep(20)'))

    def test_loop_device_in_the_kernel_config(self):
        c = (ROOT / 'patches/kernel-6.6/defconfig_cma').read_text(encoding='utf-8')
        self.assertIn('\nCONFIG_BLK_DEV_LOOP=y\n', c)
        self.assertIn('\nCONFIG_SQUASHFS_XZ=y\n', c)


if __name__ == '__main__':
    unittest.main()
