#!/usr/bin/env python3
"""Patch 0029 (audit 2026-12-03, AU-08): rtl8xxxu.ampdu_tx starts at N, the validated value since 2026-11-14
(WIFI_AMPDU_TX=0 in boot.conf.dist), so the initramfs rescue mode and the first association have it too. autorun
writes the parameter only when boot.conf asks for something else than the kernel has: WIFI_AMPDU_TX=1 writes 1 (no
reassociation, no session was open); a kernel without 0029 (default Y, its way back) is still set to 0, with one
reassociation if a session is open. The patch checks read the text (the kernel build runs in local-ci.sh kernel)."""
import glob
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERIES = ROOT / 'patches/kernel-6.18/series'
ASH = ['busybox', 'ash'] if shutil.which('busybox') else ['/bin/sh']


def patch(prefix):
    return Path(glob.glob(str(SERIES / (prefix + '-*.patch')))[0]).read_text(encoding='utf-8')


class AmpduTxDefaultPatch(unittest.TestCase):
    def test_author_and_subject(self):
        p = patch('0029')
        self.assertIn('From: morgeek <morgeek@users.noreply.github.com>', p)
        self.assertIn('Subject: [PATCH] wifi: rtl8xxxu: ampdu_tx off by default', p)

    def test_only_the_default_changes(self):
        p = patch('0029')
        self.assertIn('-static bool rtl8xxxu_ampdu_tx = true;\n', p)
        self.assertIn('+static bool rtl8xxxu_ampdu_tx;\n', p)
        self.assertIn('(default N);', p)
        # the parameter stays runtime-writable and the call site of 0023 is untouched
        self.assertIn(' module_param_named(ampdu_tx, rtl8xxxu_ampdu_tx, bool, 0644);', p)
        changed = [l for l in p.split('\n---\n', 1)[1].splitlines()
                   if l.startswith(('+', '-')) and l != '-- ' and not l.startswith(('+++', '---', '+/*', '+ *'))]
        self.assertEqual(len(changed), 4, changed)
        self.assertNotIn('ieee80211_start_tx_ba_session', p)

    def test_on_top_of_0023(self):
        # 0023 keeps its own text (the tester reverts 0029 alone)
        self.assertIn('+static bool rtl8xxxu_ampdu_tx = true;', patch('0023'))


class AutorunAmpduTx(unittest.TestCase):
    """the block of v3/autorun-linux66.sh, run with a fake sysfs, boot.conf, console and wpa_cli"""

    def block(self):
        auto = (ROOT / 'v3/autorun-linux66.sh').read_text(encoding='utf-8')
        i = auto.index('_ap=/sys/module/rtl8xxxu/parameters\n')
        return auto[i:auto.index('\nfi\n', i) + 4]

    def run_block(self, kernel, conf, oper=0, stop=0, writable=True):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            par = t / 'params'
            par.mkdir()
            if kernel is not None:
                (par / 'ampdu_tx').write_text(kernel + '\n')
                if not writable:
                    os.chmod(par / 'ampdu_tx', 0o444)
            (par / 'ba_tx_oper').write_text('%d\n' % oper)
            (par / 'ba_tx_stop').write_text('%d\n' % stop)
            if conf is not None:
                (t / 'boot.conf').write_text('WIFI_COUNTRY=FR\n' + conf + '\n')
            bin_ = t / 'bin'
            bin_.mkdir()
            (bin_ / 'wpa_cli').write_text('#!/bin/sh\necho "$*" >> %s\n' % (t / 'reassoc'))
            os.chmod(bin_ / 'wpa_cli', 0o755)
            code = (self.block().replace('/sys/module/rtl8xxxu/parameters', str(par))
                    .replace('/mnt/config/boot.conf', str(t / 'boot.conf'))
                    .replace('/dev/console', str(t / 'console')))
            env = dict(os.environ, PATH='%s:%s' % (bin_, os.environ.get('PATH', '')))
            r = subprocess.run(ASH + ['-c', code], capture_output=True, text=True, env=env)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(r.stderr, '')
            # the reassociation runs in the background
            for _ in range(40):
                if (t / 'reassoc').exists() or not (oper > stop):
                    break
                time.sleep(0.05)
            time.sleep(0.1)
            val = (par / 'ampdu_tx').read_text(encoding="utf-8").strip() if kernel is not None else None
            reassoc = (t / 'reassoc').read_text(encoding="utf-8") if (t / 'reassoc').exists() else ''
            console = (t / 'console').read_text(encoding="utf-8") if (t / 'console').exists() else ''
            return val, reassoc, console

    def test_new_kernel_default_writes_nothing(self):
        for conf in ('WIFI_AMPDU_TX=0', 'WIFI_AMPDU_TX="0"', 'WIFI_AMPDU_TX=', None, '# nothing'):
            val, reassoc, console = self.run_block('N', conf, oper=3, stop=1)
            self.assertEqual((val, reassoc, console), ('N', '', ''), conf)

    def test_wifi_ampdu_tx_1_turns_it_on_without_reassociation(self):
        for conf in ('WIFI_AMPDU_TX=1', 'WIFI_AMPDU_TX="yes"', 'WIFI_AMPDU_TX=on'):
            val, reassoc, console = self.run_block('N', conf)
            self.assertEqual(val, '1', conf)
            self.assertEqual(reassoc, '')
            self.assertIn('Wi-Fi TX aggregation on (WIFI_AMPDU_TX=1)', console)
        # already on (a kernel without 0029): nothing to write
        self.assertEqual(self.run_block('Y', 'WIFI_AMPDU_TX=1'), ('Y', '', ''))

    def test_kernel_without_0029_is_still_set_to_0(self):
        val, reassoc, console = self.run_block('Y', 'WIFI_AMPDU_TX=0', oper=2, stop=1)
        self.assertEqual(val, '0')
        self.assertIn('-i wlan0 reassociate', reassoc)
        self.assertIn('Wi-Fi TX aggregation off', console)
        # no session open: no reassociation
        val, reassoc, _ = self.run_block('Y', None, oper=1, stop=1)
        self.assertEqual((val, reassoc), ('0', ''))

    def test_no_parameter_or_read_only(self):
        self.assertEqual(self.run_block(None, 'WIFI_AMPDU_TX=1'), (None, '', ''))
        if getattr(os, 'geteuid', lambda: 1)() != 0:	# root writes through the missing bit
            self.assertEqual(self.run_block('N', 'WIFI_AMPDU_TX=1', writable=False), ('N', '', ''))

    def test_syntax(self):
        r = subprocess.run(['sh', '-n', str(ROOT / 'v3/autorun-linux66.sh')], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_initramfs_does_not_set_it(self):
        # the kernel default is the only value before autorun (boot script, rescue mode): no second source
        for f in ('v3/S39tc100-linux66', 'v3/initrd-rescue'):
            self.assertNotIn('ampdu_tx', (ROOT / f).read_text(encoding='utf-8', errors='replace'), f)


if __name__ == '__main__':
    unittest.main()
