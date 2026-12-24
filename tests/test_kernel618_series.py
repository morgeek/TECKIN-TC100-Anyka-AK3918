#!/usr/bin/env python3
"""[kernel-6.18] Roadmap 3.5.0 R4: the Linux 6.18 series (patches/kernel-6.18/), built by its own CI job next to the
shipped 6.6 one. These checks read the patch text, the defconfig and the CI wiring; the kernel itself is built by
`tests/docker/local-ci.sh kernel618` and by .github/workflows/build-kernel-linux618.yml."""
import glob
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
S66 = sorted(glob.glob(str(ROOT / 'patches/kernel-6.6/series/00*.patch')))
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
    def test_same_numbers_and_names_as_66(self):
        self.assertEqual(len(S618), 32)   # 0033 (3D-NR UV, 2026-12-09) in both series
        self.assertEqual([Path(p).name for p in S618], [Path(p).name for p in S66])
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
        # the same counter statements as the 6.6 series (counters only, same places)
        c66 = added_lines(S66, 'drivers/net/wireless/realtek/rtl8xxxu/rtl8xxxu_core.c')
        pick = lambda ls: sorted(l.strip() for l in ls if 'rtl8xxxu_dbg_' in l)
        self.assertEqual(pick(core), pick(c66))
        # 0029: ampdu_tx off by default, as on 6.6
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
        # the device tree and the encoder pool default come from the same patches as 6.6
        dts = [f for f in touched(S66) if f.endswith('.dts') or f.endswith('.dtsi')]
        self.assertTrue(dts)
        for f in dts:
            a, b = added_lines(S66, f), added_lines(S618, f)
            self.assertTrue(a, f)
            self.assertEqual(a, b, f)
        venc = added_lines(S618, 'drivers/misc/ak39_venc.c')
        self.assertIn('static char *pool = "9600K";', venc)


class Config(unittest.TestCase):
    def test_defconfig(self):
        c = text('patches/kernel-6.18/defconfig')
        c66 = text('patches/kernel-6.6/defconfig_cma')
        self.assertRegex(c, r'(?m)^CONFIG_LD_DEAD_CODE_DATA_ELIMINATION=y$')
        for k in ('CONFIG_CMA', 'CONFIG_CMA_SIZE_MBYTES', 'CONFIG_ARM_APPENDED_DTB', 'CONFIG_ARM_ATAG_DTB_COMPAT',
                  'CONFIG_RTL8XXXU', 'CONFIG_EXTRA_FIRMWARE', 'CONFIG_HZ_PERIODIC', 'CONFIG_PREEMPT_NONE'):
            m66 = re.search(r'(?m)^%s=(.*)$' % k, c66)
            if m66:
                self.assertRegex(c, r'(?m)^%s=%s$' % (k, re.escape(m66.group(1))), k)
        self.assertNotRegex(c, r'(?m)^CONFIG_HIGH_RES_TIMERS=y$')


class Wiring(unittest.TestCase):
    def test_ci_job(self):
        w = text('.github/workflows/build-kernel-linux618.yml')
        self.assertIn('git_clone_pinned "$LINUX618_TAG" "$LINUX618_COMMIT"', w)
        self.assertIn('fetch_sha256 "$RTL8188FU_FW_SHA256"', w)
        self.assertIn('git am --whitespace=nowarn ../patches/kernel-6.18/series/*.patch', w)
        self.assertIn('-le 1892352', w)
        self.assertIn('scripts/flash_budget.py --kernel', w)
        self.assertIn('name: tc100-linux618-kernel', w)
        self.assertNotIn('contents: write', w)          # artifacts only, never a release
        self.assertNotIn('softprops', w)
        self.assertIn("hashFiles('patches/kernel-6.18/series/**'", w)

    def test_release_build_follows_kernel_series(self):
        """[kernel-series] 3.5.0-rc5: the package build takes the series named by .github/kernel-series (6.18, or 6.6 as
        the way back, both kept); the 6.18 one with its own tag and defconfig (dead-code elimination on)"""
        self.assertIn(text('.github/kernel-series').strip(), ('6.18', '6.6'))
        k = text('.github/workflows/build-kernel-linux66.yml')
        self.assertIn('6.18) KDIR=patches/kernel-6.18; KCONF=patches/kernel-6.18/defconfig ;;', k)
        self.assertIn('6.6) KDIR=patches/kernel-6.6; KCONF=patches/kernel-6.6/defconfig_cma ;;', k)
        self.assertIn('git_clone_pinned "$LINUX618_TAG" "$LINUX618_COMMIT" linux-src $LINUX_URLS', k)
        self.assertIn('git_clone_pinned "$LINUX_TAG" "$LINUX_COMMIT" linux-src $LINUX_URLS', k)
        self.assertIn('git am --whitespace=nowarn ../$KDIR/series/*.patch', k)
        self.assertIn('cp ../$KCONF .config', k)
        self.assertIn('CONFIG_LD_DEAD_CODE_DATA_ELIMINATION=y', text('patches/kernel-6.18/defconfig'))
        # the 0x1ce000 gate of the release build applies whatever the series
        self.assertIn('[ "$n" -le 1892352 ] || { echo "::error::kernel is $n bytes', k)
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
