#!/usr/bin/env python3
"""AU-42 clean-ups of the kernel series (branch DEV). [kernel-guards]: the memory guards of the stray-DMA hunt are
removed (owner's decision of 2026-11-25): ak39_vi.guard (patch 0006) and the encoder pool guard zones (patch 0008).
[kernel-0013]: patch 0013 (otg_hs.fifo32, no gain in rc7) is dropped, its number left as a gap. These checks read the patch text; the kernel itself is built by local-ci.sh kernel and by CI."""
import glob
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERIES = sorted(glob.glob(str(ROOT / 'patches/kernel-6.18/series/00*.patch')))


def added_lines(path_in_tree):
    """The '+' lines of every patch hunk of one kernel file, the whole series in order."""
    out = []
    for p in SERIES:
        cur = None
        for line in Path(p).read_text(encoding='utf-8', errors='replace').splitlines():
            if line.startswith('diff --git '):
                cur = line.split(' b/', 1)[1]
            elif cur == path_in_tree and line.startswith('+') and not line.startswith('+++'):
                out.append(line[1:])
    return out


class GuardsRemoved(unittest.TestCase):
    def test_no_guard_code_in_the_drivers(self):
        for f in ('drivers/media/platform/anyka-isp/ak39_vi.c', 'drivers/misc/ak39_venc.c'):
            lines = added_lines(f)
            self.assertTrue(lines, f)
            hits = [l for l in lines if re.search(r'\bguard|GUARD', l)]
            self.assertEqual(hits, [], f)

    def test_capture_buffer_size_unchanged(self):
        # main frame + sub channel + 4 KiB slack: the slack stays (only the pattern check of the guard went)
        self.assertIn('\tunsigned int size = vi->sizeimage + SUB_W * SUB_H * 3 / 2 + 4096;',
                      added_lines('drivers/media/platform/anyka-isp/ak39_vi.c'))

    def test_pool_parameter_kept(self):
        self.assertIn('static char *pool = "9600K";', added_lines('drivers/misc/ak39_venc.c'))

    def test_no_user_space_reference(self):
        for f in ('AGENTS.md', 'config/boot.conf.dist', 'v3/autorun-linux66.sh', 'v3/rtsp-launch.sh'):
            p = ROOT / f
            if p.exists():
                s = p.read_text(encoding='utf-8', errors='replace')
                self.assertNotIn('ak39_vi.guard', s, f)
                self.assertNotIn('ak39_venc.guard', s, f)

    def test_test_queue_entry(self):
        q = ''.join(p.read_text(encoding='utf-8') for p in (ROOT / 'docs/linux-port').rglob('test-queue*.md'))
        self.assertIn('### GUARDS-OFF ', q)


class Patch0013Dropped(unittest.TestCase):
    """[kernel-0013]: the optional 32-bit FIFO access (otg_hs.fifo32) is dropped; the number stays a gap."""

    def test_gap_and_no_renumbering(self):
        names = [Path(p).name for p in SERIES]
        self.assertFalse([n for n in names if n.startswith('0013-')])
        self.assertTrue([n for n in names if n.startswith('0012-')])
        self.assertTrue([n for n in names if n.startswith('0014-')])
        self.assertTrue([n for n in names if n.startswith('0024-usb-host-anyka-give-an-unlinked')])

    def test_no_fifo32_in_the_usb_host(self):
        lines = added_lines('drivers/usb/host/anyka/usb-hc.c')
        self.assertTrue(lines)
        self.assertEqual([l for l in lines if re.search(r'fifo32|fifo_write|fifo_read', l)], [])
        # the byte loops of 0003 are what runs
        p3 = Path(next(p for p in SERIES if Path(p).name.startswith('0003-'))).read_text(encoding='utf-8')
        self.assertIn('hc_writeb(buf[i], ep_fifos[ep->epfifo]);', p3)
        self.assertIn('*buf++ = hc_readb(ep_fifos[epfifo]);', p3)

    def test_no_reference_left(self):
        for f in ('AGENTS.md', 'docs/linux-port/hardware-acceleration.md', 'scripts/wifi-stall-watch.sh'):
            s = (ROOT / f).read_text(encoding='utf-8', errors='replace')
            for line in s.splitlines():
                if 'fifo32' in line:
                    self.assertIn('dropped', line, f)
        readme = (ROOT / 'patches/kernel-6.18/series/README.md').read_text(encoding='utf-8')
        self.assertIn('32 patches', readme)   # 0033 (3D-NR UV, 2026-12-09)
        self.assertIn('`0013` is a gap', readme)


if __name__ == '__main__':
    unittest.main()
