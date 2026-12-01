#!/usr/bin/env python3
"""Patch 0027 (implementer list, dmesg "request irq set isp pause fail"): at stream stop the ISP interrupt is already
disabled, so the vendor pause could only time out after 100 ms. The stop now pauses at once; ak39_vi.pause_wait=1 brings
the old wait back. These checks read the patch text (the kernel build itself runs in local-ci.sh kernel and in CI)."""
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATCH = os.path.join(ROOT, 'patches/kernel-6.6/series/0027-media-anyka-isp-pause-the-ISP-at-once-when-its-inter.patch')


def text():
    with open(PATCH, encoding='utf-8') as f:
        return f.read()


class IspPauseAtStop(unittest.TestCase):
    def test_author_and_subject(self):
        p = text()
        self.assertIn('From: morgeek <morgeek@users.noreply.github.com>', p)
        self.assertIn('Subject: [PATCH] media: anyka-isp: pause the ISP at once', p)

    def test_switch_is_runtime_writable_and_off_by_default(self):
        p = text()
        self.assertIn('+static bool pause_wait;', p)
        self.assertIn('+module_param(pause_wait, bool, 0644);', p)

    def test_stop_disables_the_irq_then_pauses_without_waiting(self):
        p = text()
        i = p.index(' \tdisable_irq(vi->irq);')
        self.assertLess(i, p.index('+\tif (pause_wait)\n+\t\tispdrv_set_isp_pause();\n+\telse\n+\t\tispdrv_set_isp_pause_now();'))
        self.assertIn('-\tispdrv_set_isp_pause();', p)

    def test_pause_now_skips_only_the_irq_request(self):
        p = text()
        self.assertIn('+\treturn ak_isp_set_isp_capturing(-1);', p)
        self.assertIn('+int ispdrv_set_isp_pause_now(void);', p)
        self.assertIn('-\tif (resume) {\n+\tif (resume > 0) {', p)
        self.assertIn('-\t} else {\n+\t} else if (resume == 0) {', p)
        # the request (pause_flag, 100 ms) closes before step 3, which runs for 0 and -1
        self.assertIn('+\t}\n \n+\tif (resume <= 0) {\n \t\t/*3.if none irq coming, pause now*/', p)


if __name__ == '__main__':
    unittest.main()
