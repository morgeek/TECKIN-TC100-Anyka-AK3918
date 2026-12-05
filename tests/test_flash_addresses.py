#!/usr/bin/env python3
"""A1 (implementer list): the flash addresses written in the scripts agree with the partition table of the kernel
(patch 0010, scripts/flash_budget.py) and with the U-Boot commands of the first install (stock-hook.sh).

The addresses stay in the scripts (one board layout today: TC100 and TS100 share it; a board with another layout needs
its own device tree first, item A2, and stock-hook.sh must not grow). This test is the guard that a change of the table
(such as F6) cannot leave a script behind."""
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
sys.dont_write_bytecode = True
import flash_budget  # noqa: E402
sys.dont_write_bytecode = False

R = {n: (o, s) for n, o, s, _ in flash_budget.REGIONS}


def text(p):
    with open(os.path.join(ROOT, p), encoding='utf-8') as f:
        return f.read()


class FlashAddresses(unittest.TestCase):
    def test_uboot_commands_read_kernel_and_initrd_inside_their_partitions(self):
        hook = text('v3/install/stock-hook.sh')
        k = re.search(r'flashload=sf read 0x82000000 (0x[0-9a-f]+) (0x[0-9a-f]+)', hook)
        i = re.search(r'flashcheck=sf probe 0:0 20000000 0; sf read 0x81000000 (0x[0-9a-f]+) (0x[0-9a-f]+)', hook)
        self.assertIsNotNone(k)
        self.assertIsNotNone(i)
        self.assertEqual(int(k.group(1), 16), R['kernel'][0])
        self.assertLessEqual(int(k.group(2), 16), R['kernel'][1])
        self.assertEqual(int(i.group(1), 16), R['initrd'][0])
        self.assertLessEqual(int(i.group(2), 16), R['initrd'][1])
        size = int(re.search(r'INITRD_SIZE=(\d+)', hook).group(1))
        self.assertLessEqual(size, int(i.group(2), 16), 'U-Boot reads the whole initrd image')
        # the web update reads the same kernel command back from the environment (imgcheck.sh, kernel_load_max)
        self.assertIn('sf read 0x82000000 0x%x ' % R['kernel'][0], text('v3/install/imgcheck.sh'))

    def test_restore_cuts_the_partitions_of_the_table(self):
        r = text('v3/install/restore-stock.sh')
        self.assertIn('cut_part kernel 0x%x 0x%x' % R['kernel'], r)
        self.assertIn('cut_part initrd 0x%x 0x%x' % R['initrd'], r)
        self.assertIn('cut_part stack 0x%x $SS' % R['stack'][0], r)
        self.assertIn('-eq $((0x%x))' % R['cfga'][0], r)
        self.assertEqual(R['stack'][0] + R['stack'][1] + R['vendor'][1], R['cfga'][0])

    def test_stock_usr_place_is_inside_initrd(self):
        s = text('v3/install/isp-from-stock.sh')
        self.assertIn('try 509 && exit 0', s)
        self.assertEqual(R['initrd'][0] + 509 * 4096, 0x438000)
        self.assertLess(0x438000, R['initrd'][0] + R['initrd'][1])

    def test_f6_constants(self):
        """the old place of the vendor image (before F6) and the stack size of F6, in the two scripts that read it"""
        for p in ('v3/install/update66.sh', 'v3/linux66-sd/vendor-mount'):
            s = text(p)
            self.assertRegex(s, r'OLD_STACK=2830336\b', p)
            self.assertRegex(s, r'NEW_STACK=%d\b' % R['stack'][1], p)
        self.assertEqual(0x2b3000, 2830336)
        self.assertLess(0x2b3000 + 0x100000, R['stack'][1] + R['vendor'][1] + 1)


if __name__ == '__main__':
    unittest.main()
