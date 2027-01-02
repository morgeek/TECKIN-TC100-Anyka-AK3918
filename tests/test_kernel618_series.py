#!/usr/bin/env python3
"""[kernel-6.18] The Linux 6.18 series (patches/kernel-6.18/), sole kernel since 3.6.0 (REF-06).
These checks read the patch text, the defconfig and the CI wiring; the kernel itself is built by
`tests/docker/local-ci.sh kernel` (or `kernel618`) and by .github/workflows/build-firmware.yml."""
import glob
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
S618 = sorted(glob.glob(str(ROOT / 'patches/kernel-6.18/series/00*.patch')))
VI = 'drivers/media/platform/anyka-isp/ak39_vi.c'


def text(rel):
    return (ROOT / rel).read_text(encoding='utf-8', errors='replace')


def added_lines(series, path_in_tree=None):
    """'+' lines of the series, of one kernel file or of all of them."""
    out = []
    for p in series:
        cur = None
        for line in Path(p).read_text(encoding='utf-8', errors='replace').splitlines():
            if line.startswith('diff --git '):
                cur = line.split(' b/', 1)[1]
            elif (path_in_tree is None or cur == path_in_tree) and line.startswith('+') and not line.startswith('+++'):
                out.append(line[1:])
    return out


def touched(series):
    out = set()
    for p in series:
        out.update(re.findall(r'(?m)^diff --git a/\S+ b/(\S+)$', Path(p).read_text(encoding='utf-8', errors='replace')))
    return out


class Series(unittest.TestCase):
    def test_series_count_and_no_0013(self):
        self.assertEqual(len(S618), 32)   # 0033 (3D-NR UV, 2026-12-09)
        self.assertFalse([p for p in S618 if Path(p).name.startswith('0013-')])

    def test_mail_format_and_identity(self):
        for p in S618:
            s = Path(p).read_text(encoding='utf-8')
            self.assertRegex(s, r'^From [0-9a-f]{40} Mon Sep 17 00:00:00 2001\n', p)
            self.assertIn('\nFrom: morgeek <morgeek@users.noreply.github.com>\n', s, p)
            self.assertRegex(s, r'\nSubject: \[PATCH\] ', p)
            self.assertNotIn('\r\n', s, p)

    def test_each_patch_parses(self):
        if not shutil.which('git'):
            self.skipTest('git not installed')
        for p in S618:
            r = subprocess.run(['git', 'apply', '--stat', p], capture_output=True, text=True, cwd=ROOT)
            self.assertEqual(r.returncode, 0, '%s: %s' % (p, r.stderr))

    def test_ported_patches_say_what_changed(self):
        for n in ('0001', '0002', '0003', '0005', '0006', '0007', '0008', '0020'):
            p = next(x for x in S618 if Path(x).name.startswith(n + '-'))
            self.assertIn('Linux 6.18 port:', Path(p).read_text(encoding='utf-8'), p)

    def test_no_api_removed_before_618(self):
        bad = re.compile(r'\bfrom_timer\(|\bdel_timer(_sync)?\(|\.remove_new\b|\bstrlcpy\(|<asm/unaligned\.h>|'
                         r'I2C_CLASS_SPD|min_buffers_needed|q\.num_buffers|q\.bufs\[|->state->xmit\b|uart_circ_')
        self.assertEqual([l for l in added_lines(S618) if bad.search(l)], [])

    def test_rtl8xxxu_on_the_renamed_files(self):
        t = touched(S618)
        self.assertIn('drivers/net/wireless/realtek/rtl8xxxu/core.c', t)
        self.assertIn('drivers/net/wireless/realtek/rtl8xxxu/8188f.c', t)
        self.assertFalse([f for f in t if '/rtl8xxxu/rtl8xxxu_' in f])
        core = added_lines(S618, 'drivers/net/wireless/realtek/rtl8xxxu/core.c')
        for name in ('tx_urb_free', 'tx_urb_min', 'txq_stops', 'txq_wakes', 'tx_urb_err', 'tx_last_ms', 'rx_urb_lost',
                     'rx_urb_alive', 'ba_tx_start', 'ba_tx_oper', 'ba_tx_stop', 'tx_qos_data', 'tx_other'):
            self.assertTrue([l for l in core if l.startswith('RTL8XXXU_DBG_PARAM(%s,' % name)], name)
        # 0029: ampdu_tx off by default
        p29 = next(x for x in S618 if Path(x).name.startswith('0029-'))
        self.assertIn('\n+static bool rtl8xxxu_ampdu_tx;\n', Path(p29).read_text(encoding='utf-8'))


class CaptureBuffers(unittest.TestCase):
    """videobuf2 since 6.8: REQBUFS allocates at least min_queued_buffers + 1; the camera keeps 3 capture buffers."""

    def test_three_buffers_as_on_66(self):
        vi = added_lines(S618, VI)
        self.assertIn('static int slots = 3;', vi)
        self.assertIn('\t*nbuf = vi_slots();\t/* the ISP has four output slots; ak39_vi.slots can leave some unarmed */', vi)
        self.assertIn('\tvi->q.min_queued_buffers = vi_slots() - 1;', vi)
        self.assertIn('\tvi->q.min_reqbufs_allocation = vi_slots();', vi)
        self.assertIn('\tvb = vb2_get_buffer(&vi->q, ph->index);', vi)

    def test_tc100_rtsp_queues_every_buffer_before_streamon(self):
        # the reason the start threshold may be one less: all buffers are queued before VIDIOC_STREAMON
        s = text('src/tc100rtsp/tc100_rtsp.c')
        # (since [rtsp-qbuf] every QBUF goes through qbuf_ret(), which checks the result)
        self.assertLess(s.index('qbuf_ret(&qb_s, fd, &b, "init");'), s.index('ioctl(fd, VIDIOC_STREAMON, &bt)'))

    def test_memory_map_unchanged(self):
        dts = [f for f in touched(S618) if f.endswith('.dts') or f.endswith('.dtsi')]
        self.assertTrue(dts)
        for f in dts:
            self.assertTrue(added_lines(S618, f), f)
        venc = added_lines(S618, 'drivers/misc/ak39_venc.c')
        self.assertIn('static char *pool = "9600K";', venc)


class Config(unittest.TestCase):
    def test_defconfig(self):
        c = text('patches/kernel-6.18/defconfig')
        self.assertRegex(c, r'(?m)^CONFIG_LD_DEAD_CODE_DATA_ELIMINATION=y$')
        for k in ('CONFIG_CMA=y', 'CONFIG_CMA_SIZE_MBYTES=16', 'CONFIG_ARM_APPENDED_DTB=y',
                  'CONFIG_ARM_ATAG_DTB_COMPAT=y', 'CONFIG_RTL8XXXU=y', 'CONFIG_EXTRA_FIRMWARE=',
                  'CONFIG_HZ_PERIODIC=y', 'CONFIG_PREEMPT_NONE=y', 'CONFIG_BLK_DEV_LOOP=y',
                  'CONFIG_XZ_DEC_ARM=y', 'CONFIG_LOG_BUF_SHIFT=15', 'CONFIG_BASE_SMALL=y'):
            self.assertIn(k, c, k)
        for off in ('CONFIG_HIGH_RES_TIMERS', 'CONFIG_KEYS', 'CONFIG_BLK_DEV_RAM', 'CONFIG_XZ_DEC_X86',
                    'CONFIG_RSEQ', 'CONFIG_WEXT_CORE', 'CONFIG_COREDUMP',
                    'CONFIG_ETHERNET', 'CONFIG_GPIO_CDEV', 'CONFIG_I2C_CHARDEV', 'CONFIG_FUTEX_PI'):
            self.assertNotRegex(c, r'(?m)^%s=y$' % off, off)


class Wiring(unittest.TestCase):
    def test_release_build_uses_618(self):
        """[ref-06] 3.6.0: build-firmware.yml builds Linux 6.18 directly (no 6.6 fallback, no .github/kernel-series)."""
        self.assertFalse((ROOT / '.github/kernel-series').exists())
        self.assertFalse((ROOT / '.github/workflows/build-kernel-linux618.yml').exists())
        self.assertFalse((ROOT / 'patches/kernel-6.6').exists())
        k = text('.github/workflows/build-firmware.yml')
        self.assertIn('KDIR=patches/kernel-6.18', k)
        self.assertIn('KCONF=patches/kernel-6.18/defconfig', k)
        self.assertIn('git_clone_pinned "$LINUX618_TAG" "$LINUX618_COMMIT" linux-src $LINUX_URLS', k)
        self.assertIn('fetch_sha256 "$RTL8188FU_FW_SHA256"', k)
        self.assertIn('git am --whitespace=nowarn ../$KDIR/series/*.patch', k)
        self.assertIn('cp ../$KCONF .config', k)
        self.assertIn('CONFIG_LD_DEAD_CODE_DATA_ELIMINATION=y', text('patches/kernel-6.18/defconfig'))
        self.assertIn('[ "$n" -le 1892352 ] || { echo "::error::kernel is $n bytes', k)
        self.assertIn('scripts/flash_budget.py --kernel', k)
        self.assertIn("hashFiles('patches/kernel-6.18/series/**'", k)
        self.assertNotIn('kernel-6.18', text('v3/build-release.sh'))

    def test_local_ci_stage(self):
        l = text('tests/docker/local-ci.sh')
        self.assertIn('kernel618) run_kernel618 ;;', l)
        self.assertIn('tc100-linux618:/k', l)
        self.assertIn('/src/patches/kernel-6.18/series/*.patch', l)
        self.assertIn('-le 1892352', l)

    def test_test_queue_entries(self):
        q = ''.join(p.read_text(encoding='utf-8') for p in (ROOT / 'docs/linux-port').rglob('test-queue*.md'))
        self.assertIn('### KERNEL-6.18-A ', q)
        self.assertIn('### KERNEL-6.18-DCE ', q)


if __name__ == '__main__':
    unittest.main()
