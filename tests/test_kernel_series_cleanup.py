#!/usr/bin/env python3
"""AU-42 clean-ups of the kernel series (branch DEV). [kernel-guards]: the memory guards of the stray-DMA hunt are
removed (owner's decision of 2026-11-25): ak39_vi.guard (patch 0006) and the encoder pool guard zones (patch 0008).
These checks read the patch text; the kernel itself is built by local-ci.sh kernel and by CI."""
import glob
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERIES = sorted(glob.glob(str(ROOT / 'patches/kernel-6.6/series/00*.patch')))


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
        q = (ROOT / 'docs/linux-port/test-queue.md').read_text(encoding='utf-8')
        self.assertIn('### GUARDS-OFF ', q)


if __name__ == '__main__':
    unittest.main()
