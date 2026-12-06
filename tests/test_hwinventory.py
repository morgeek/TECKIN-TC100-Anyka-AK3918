"""Hardware inventory (v3/install/inventory.sh) and board check (v3/install/hwcheck.sh) on fake /proc, /sys, /dev
trees: a stock TC100, a 3.0 one, and variants that must be refused. No camera needed.
Run: python3 -m unittest tests.test_hwinventory -v
"""
from pathlib import Path
import os
import re
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
INV = ROOT / 'v3/install/inventory.sh'
HW = ROOT / 'v3/install/hwcheck.sh'
STOCK_MTD = '''dev:    size   erasesize  name
mtd0: 00800000 00001000 "spi0.0"
mtd1: 00200000 00001000 "KERNEL"
mtd2: 00001000 00001000 "MAC"
mtd3: 00001000 00001000 "ENV"
mtd4: 00180000 00001000 "A"
mtd5: 0007d000 00001000 "B"
mtd6: 003b6000 00001000 "C"
'''
V3_MTD = '''dev:    size   erasesize  name
mtd0: 00039000 00001000 "boot"
mtd1: 00200000 00001000 "kernel"
mtd2: 00001000 00001000 "mac"
mtd3: 00001000 00001000 "env"
mtd4: 00200000 00001000 "initrd"
mtd5: 002b3000 00001000 "stack"
mtd6: 00100000 00001000 "vendor"
mtd7: 00009000 00001000 "cfga"
mtd8: 00009000 00001000 "cfgb"
'''
ENV = b'\x12\x34\x56\x78' + b'bootcmd=run boot_normal\0ethaddr=00:11:22:33:44:55\0serverip=192.168.1.1\0bootdelay=1\0\0'


def tree(d, kernel, mtd, modules, usb=('0bda', 'f179'), jedec=None, partname=None, dmesg=None, env_bytes=ENV, uboot_bytes=None):
    d = Path(d)
    for p in ('proc/sys/kernel', 'sys/bus/usb/devices/usb1', 'dev', 'bin'):
        (d / p).mkdir(parents=True, exist_ok=True)
    (d / 'proc/sys/kernel/osrelease').write_text(kernel + '\n')
    (d / 'proc/mtd').write_text(mtd)
    (d / 'proc/cpuinfo').write_text('Processor\t: ARM926EJ-S rev 5 (v5l)\nHardware\t: CLOUD39EV3_AK3918EV300_MNBD\n')
    (d / 'proc/meminfo').write_text('MemTotal:          33384 kB\n')
    (d / 'proc/cmdline').write_text('console=ttySAK0,115200n8 mem=64M\n')
    (d / 'proc/modules').write_text(''.join(m + ' 1 0 - Live 0x0\n' for m in modules))
    (d / 'sys/bus/usb/devices/usb1/idVendor').write_text('1d6b\n')
    (d / 'sys/bus/usb/devices/usb1/bDeviceClass').write_text('09\n')
    if usb is not None:
        (d / 'sys/bus/usb/devices/1-1').mkdir(parents=True, exist_ok=True)
        (d / 'sys/bus/usb/devices/1-1/idVendor').write_text(usb[0] + '\n')
        (d / 'sys/bus/usb/devices/1-1/idProduct').write_text(usb[1] + '\n')
    if jedec or partname:
        n = d / 'sys/bus/spi/devices/spi0.0/spi-nor'
        n.mkdir(parents=True)
        if jedec:
            (n / 'jedec_id').write_text(jedec + '\n')
        if partname:
            (n / 'partname').write_text(partname + '\n')
    ub_default = b'U-Boot 2013.10.0-AK_V3.0.05 (Aug 10 2020)\0'
    for i, line in enumerate(l for l in mtd.splitlines() if l.startswith('mtd')):
        size = int(line.split()[1], 16)
        name = line.split('"')[1].lower()
        data = env_bytes if name == 'env' else ((uboot_bytes if uboot_bytes is not None else ub_default) if name in ('spi0.0', 'boot') else b'')
        (d / 'dev' / f'mtd{i}').write_bytes(data + b'\xff' * (min(size, 0x40000) - len(data)))
    # dmesg: a stand-in on the PATH (the 3.0 kernel logs the sensor id)
    (d / 'bin/dmesg').write_text('#!/bin/sh\n' + ''.join(f"echo '{l}'\n" for l in (dmesg or [])))
    os.chmod(d / 'bin/dmesg', 0o755)
    return d


def run_inventory(d, *args):
    env = dict(os.environ, PROC=str(d / 'proc'), SYS=str(d / 'sys'), DEV=str(d / 'dev'),
               PATH=str(d / 'bin') + ':' + os.environ['PATH'])
    r = subprocess.run(['sh', str(INV), *args], env=env, capture_output=True, text=True, timeout=60)
    return r.stdout


def kv(out):
    return dict(l.split('=', 1) for l in out.splitlines() if re.match(r'^[a-z0-9_]+=', l))


def hwcheck(inv_text, strict=False, trial=False):
    with tempfile.NamedTemporaryFile('w', suffix='.txt', delete=False) as f:
        f.write(inv_text)
    env = dict(os.environ)
    if strict:
        env['HWCHECK_FLASH_ID'] = '1'
    if trial:
        env['HWCHECK_TRIAL'] = '1'
    r = subprocess.run(['sh', str(HW), f.name], env=env, capture_output=True, text=True, timeout=30)
    os.unlink(f.name)
    return r.returncode, r.stdout.strip()


class Inventory(unittest.TestCase):
    def test_stock_camera(self):
        with tempfile.TemporaryDirectory() as t:
            d = tree(t, '3.4.35', STOCK_MTD, ['8188fu', 'akcamera', 'sensor_f22+f23+f28+f35+f37_mipi'])
            out = run_inventory(d)
            k = kv(out)
            self.assertEqual(k['firmware'], 'stock')
            self.assertEqual(k['flash_size'], '8388608')
            self.assertEqual(k['wifi_usb'], '0bda:f179')
            self.assertEqual(k['wifi_driver'], '8188fu')
            self.assertEqual(k['sensor_module'], 'sensor_f22+f23+f28+f35+f37_mipi')
            self.assertEqual(k['ram_kb'], '33384')
            self.assertEqual(k['env_format'], 'std4')
            self.assertEqual(k['env_bootcmd'], 'run boot_normal')
            self.assertTrue(k['uboot_version'].startswith('U-Boot 2013.10.0'))
            self.assertRegex(k['uboot_md5'], r'^[0-9a-f]{32}$')
            # nothing personal: the MAC and the addresses of the U-Boot environment are hidden
            self.assertNotIn('00:11:22:33:44:55', out)
            self.assertNotIn('192.168.1.1', out)
            self.assertIn('ethaddr=<hidden>', out)
            self.assertEqual(hwcheck(out), (0, 'board=tc100-f23-rtl8188fu'))
            # the stock kernel does not name the flash chip: the flash install (strict) would refuse it
            self.assertEqual(hwcheck(out, strict=True)[0], 1)

    def test_v3_camera_quick(self):
        with tempfile.TemporaryDirectory() as t:
            d = tree(t, '6.6.58', V3_MTD, [], jedec='207017', partname='xm25qh64a',
                     dmesg=['ak39-vi 20000000.vi: sensor id 0xf23'])
            out = run_inventory(d, '--quick')
            k = kv(out)
            self.assertEqual(k['flash_size'], '8388608')
            self.assertEqual(k['sensor_id'], '0xf23')
            self.assertEqual(k['flash_jedec'], '207017')
            self.assertNotIn('uboot_md5', k)
            self.assertEqual(k['uboot_version'], 'unknown')	# --quick does not read U-Boot
            self.assertEqual(hwcheck(out, strict=True), (0, 'board=tc100-f23-rtl8188fu'))

    def test_unknown_variants_refused(self):
        base = 'sensor_id=0xf23\nwifi_usb=0bda:f179\nflash_size=8388608\nflash_erase=00001000\nflash_jedec=207017\nflash_name=xm25qh64a\n'
        for change in ('sensor_id=0x2053', 'wifi_usb=0bda:8179', 'flash_size=16777216', 'flash_erase=00010000',
                       'flash_jedec=dead01\nflash_name=unknown64'):
            text = base
            for line in change.split('\n'):
                key = line.split('=')[0]
                text = re.sub(rf'^{key}=.*$', line, text, flags=re.M)
            rc, msg = hwcheck(text, strict=True)
            self.assertEqual(rc, 1, change)
            self.assertTrue(msg.startswith('unknown:'), msg)
        self.assertEqual(hwcheck('wifi_usb=0bda:f179\nflash_size=8388608\n')[0], 1)	# sensor not identified

    def test_standard_8m_nor_chips_and_trial_mode(self):
        base = 'sensor_id=0xf23\nwifi_usb=0bda:f179\nflash_size=8388608\nflash_erase=00001000\n'
        for fj, fn in (('ef4017', 'w25q64'), ('c84017', 'gd25q64'), ('c22017', 'mx25l6405d')):
            txt = f'{base}flash_jedec={fj}\nflash_name={fn}\n'
            self.assertEqual(hwcheck(txt, strict=True), (0, 'board=tc100-f23-rtl8188fu'), (fj, fn))

        unlisted = f'{base}flash_jedec=dead01\nflash_name=new8m\n'
        self.assertEqual(hwcheck(unlisted)[0], 1)
        self.assertEqual(hwcheck(unlisted, strict=True, trial=True)[0], 1)
        self.assertEqual(hwcheck(unlisted, trial=True), (0, 'board=tc100-f23-rtl8188fu'))
        # Trial mode never bypasses sensor, Wi-Fi, flash size, or erase size
        self.assertEqual(hwcheck('sensor_id=0x2053\nwifi_usb=0bda:f179\nflash_size=8388608\nflash_erase=00001000\nflash_name=new8m\n', trial=True)[0], 1)
        self.assertEqual(hwcheck('sensor_id=0xf23\nwifi_usb=0bda:8179\nflash_size=8388608\nflash_erase=00001000\nflash_name=new8m\n', trial=True)[0], 1)
        self.assertEqual(hwcheck('sensor_id=0xf23\nwifi_usb=0bda:f179\nflash_size=16777216\nflash_erase=00001000\nflash_name=new8m\n', trial=True)[0], 1)

    def test_anyka8_env_and_binary_uboot_version(self):
        anyka_env = b'\xff\xff\xff\xff\xaa\xbb\xcc\xdd' + b'bootcmd=run boot_normal\0ethaddr=00:11:22:33:44:55\0bootdelay=1\0\0'
        ub_bin = b'\x00\xff\x01U-Boot 2013.10.0-AK_V3.0.05 (Jul 02 2020 - 13:38:53)\x00fatload\x00mmc\x00bootm\x00\xff'
        with tempfile.TemporaryDirectory() as t:
            d = tree(t, '3.4.35', STOCK_MTD, ['8188fu', 'akcamera', 'sensor_f22+f23+f28+f35+f37_mipi'],
                     env_bytes=anyka_env, uboot_bytes=ub_bin)
            out = run_inventory(d)
            k = kv(out)
            self.assertEqual(k['env_format'], 'anyka8')
            self.assertEqual(k['env_hdr8_hex'], 'ffffffffaabbccdd')
            self.assertEqual(k['env_bootcmd'], 'run boot_normal')
            self.assertEqual(k['uboot_version'], 'U-Boot 2013.10.0-AK_V3.0.05 (Jul 02 2020 - 13:38:53)')
            self.assertIn('fatload', k['uboot_cmds'])
            self.assertIn('bootm', k['uboot_cmds'])
            self.assertIn('## Audio / Video', out)
            self.assertIn('ethaddr=<hidden>', out)
            self.assertIn('bootdelay=1', out)
            self.assertNotIn('00:11:22:33:44:55', out)

    def test_uboot_cmd_base_name_is_reported_as_cmp_b(self):
        # #18: a U-Boot string table holds the base command "cmp" (help "cmp - memory compare"), not "cmp.b"
        head = b'\x00\xff\x01U-Boot 2013.10.0-AK_V3.0.05 (Jan 08 2021 - 04:14:06)\x00fatload\x00mmc\x00bootm\x00'
        for strs, want in ((b'\x00cmp\x00', True), (b'\x00cmp - memory compare\x00', True), (b'\x00cmp.b\x00', True),
                           (b'\x00cmpxyz\x00', False)):
            with tempfile.TemporaryDirectory() as t:
                d = tree(t, '3.4.35', STOCK_MTD, ['8188fu', 'akcamera', 'sensor_f22+f23+f28+f35+f37_mipi'],
                         uboot_bytes=head + strs + b'\xff')
                k = kv(run_inventory(d))
                self.assertEqual('cmp.b' in k['uboot_cmds'].split(), want, strs)
                self.assertIn('fatload', k['uboot_cmds'])

    def test_empty_env_detected(self):
        with tempfile.TemporaryDirectory() as t:
            d = tree(t, '3.4.35', STOCK_MTD, ['8188fu', 'akcamera', 'sensor_f22+f23+f28+f35+f37_mipi'], env_bytes=b'')
            k = kv(run_inventory(d))
            self.assertEqual(k['env_format'], 'empty')
            self.assertEqual(k['env_bootcmd'], 'unknown')

    def test_stock_wifi_driver_fallback_guarded(self):
        with tempfile.TemporaryDirectory() as t:
            d = tree(t, '3.4.35', STOCK_MTD, ['8188fu', 'akcamera', 'sensor_f22+f23+f28+f35+f37_mipi'], usb=None)
            out = run_inventory(d)
            k = kv(out)
            self.assertEqual(k['wifi_usb'], 'unknown')
            self.assertEqual(k['wifi_driver'], '8188fu')
            self.assertEqual(hwcheck(out), (0, 'board=tc100-f23-rtl8188fu'))
            self.assertEqual(hwcheck(out, strict=True)[0], 1)

        # wrong stock module refused
        base = 'firmware=stock\nkernel=3.4.35\nsensor_module=sensor_f22+f23+f28+f35+f37_mipi\nwifi_usb=unknown\nflash_size=8388608\n'
        self.assertEqual(hwcheck(base + 'wifi_driver=8188eu\n')[0], 1)
        # Winbond w25q64 (standard 8 MiB / 4 KiB NOR) accepted with 8188fu fallback on stock 3.4; unlisted flash refused unless trial
        self.assertEqual(hwcheck(base + 'wifi_driver=8188fu\nflash_name=w25q64\n'), (0, 'board=tc100-f23-rtl8188fu'))
        self.assertEqual(hwcheck(base + 'wifi_driver=8188fu\nflash_name=unknown64\n')[0], 1)
        # Linux 6.6 never falls back to wifi_driver
        self.assertEqual(hwcheck('firmware=3.0 3.2.1\nkernel=6.6.163\nsensor_id=0xf23\nwifi_usb=unknown\nwifi_driver=8188fu\nflash_size=8388608\nflash_jedec=207017\nflash_name=xm25qh64a\n')[0], 1)
        # Wrong USB ID still refused even if wifi_driver=8188fu
        self.assertEqual(hwcheck('firmware=stock\nkernel=3.4.35\nsensor_module=sensor_f22+f23+f28+f35+f37_mipi\nwifi_usb=0bda:8179\nwifi_driver=8188fu\nflash_size=8388608\n')[0], 1)

    def test_hooks_check_before_writing(self):
        hook = (ROOT / 'v3/install/stock-hook.sh').read_text(encoding="utf-8")
        self.assertLess(hook.index('hwcheck.sh'), hook.index('envtool" set'))
        self.assertLess(hook.index('hwcheck.sh'), hook.index('of="$K/backup/flash-stock.bin"'))
        self.assertLess(hook.index('INVENTORY-ONLY'), hook.index('envtool" set'))
        self.assertIn('HWCHECK_TRIAL=1', hook)
        self.assertIn('FORCE-TRIAL', hook)
        self.assertIn('FORCE-TRIAL', (ROOT / 'v3/install/auto-install.sh').read_text(encoding="utf-8"))
        self.assertIn('tc100-trial-report.txt', (ROOT / 'v3/autorun-linux66.sh').read_text(encoding="utf-8"))
        inst = (ROOT / 'v3/install/install66.sh').read_text(encoding="utf-8")
        self.assertIn('HWCHECK_FLASH_ID=1', inst.split('check() {')[1].split('\n}')[0])
        # since 3.0.1-rc35 (item 62.3), neither stock-hook.sh nor install66.sh copies vendor .so libraries,
        # and v3/install/collect-vendor.sh + lib/libnetacl.so are removed from the repository
        self.assertNotIn('collect-vendor.sh', hook)
        self.assertNotIn('collect-vendor.sh', inst)
        self.assertFalse((ROOT / 'v3/install/collect-vendor.sh').exists())
        self.assertFalse((ROOT / 'scripts/collect-platform-dump.sh').exists())
        self.assertFalse((ROOT / 'lib/libnetacl.so').exists())
        # 3.0.1-rc36: install66.sh skips redundant per-partition read-back when restore-stock.sh --check passes
        self.assertIn('restore-stock.sh --check', inst)
        self.assertIn('INSTALL66_FORCE_PART_BACKUP', inst)
        # 2026-11-12 (INST-01): only on a first install; a flash that already holds 3.0 settings keeps -b
        skip = inst[inst.index('BK="-b $K/backup"'):inst.index('BK=\n')]
        self.assertIn('! sh $V/linux66-sd/cfg-persist saved', skip)
        self.assertLess(skip.index('cfg-persist saved'), skip.index('restore-stock.sh --check'))
        for f in (INV, HW):
            src = f.read_text(encoding="utf-8")
            for w in ('flashcp', 'flash_erase ', 'flash_eraseall', 'fw_setenv', 'mtd_debug', 'envtool', 'of=/dev', 'of=$DEV', 'of=$B'):
                self.assertNotIn(w, src, (f.name, w))

    def test_board_profiles(self):
        for f in (ROOT / 'v3/board').glob('*.conf'):
            keys = dict(l.split('=', 1) for l in f.read_text(encoding="utf-8").splitlines() if re.match(r'^[A-Z_]+=', l))
            for k in ('SENSOR_ID', 'STOCK_SENSOR_MODULE', 'WIFI_USB', 'FLASH_SIZE', 'ISP_CONF', 'IRCUT_DAY_GPIO',
                      'IRCUT_NIGHT_GPIO'):
                self.assertIn(k, keys, (f.name, k))

    def test_stock_hook_uboot_vars_under_256(self):
        hook = (ROOT / 'v3/install/stock-hook.sh').read_text(encoding="utf-8")
        initrd_m = re.search(r'^INITRD_SIZE=(\d+)$', hook, re.M)
        self.assertIsNotNone(initrd_m)
        bootargs_m = re.search(r'^BOOTARGS="([^"]+)"$', hook, re.M)
        self.assertIsNotNone(bootargs_m)
        bootargs = bootargs_m.group(1).replace('$INITRD_SIZE', initrd_m.group(1))
        block_m = re.search(r'"\$K/envtool" set \$\{MTD\}3 "\$K/backup/env-stock\.bin" \\\n(.*?) >> "\$LOG"', hook, re.S)
        self.assertIsNotNone(block_m)
        pairs = re.findall(r'"([a-z0-9_]+=[^"]+)"', block_m.group(1))
        env = {}
        for item in pairs:
            k, v = item.split('=', 1)
            v = v.replace('$BOOTARGS', bootargs).replace(r'\$', '$')
            env[k] = v
            self.assertLess(len(v), 256, (k, len(v), v))
        self.assertIn('flashargs', env)
        self.assertIn('sdargs', env)
        sd_exp = env['sdboot'].replace('${sdargs}', env['sdargs'])
        fl_exp = env['flashboot'].replace('${flashargs}', env['flashargs'])
        self.assertLess(len(sd_exp), 256, len(sd_exp))
        self.assertLess(len(fl_exp), 256, len(fl_exp))


if __name__ == '__main__':
    unittest.main()
