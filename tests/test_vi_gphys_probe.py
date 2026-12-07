#!/usr/bin/env python3
"""v3/dev/vi_gphys_probe.c (test-queue VI-GPHYS step 3, AU-19 (e)): builds with -Werror, uses the same
AK39_VI_G_PHYS definition as kernel patch 0006 and src/tc100rtsp, is shipped in the test pack only."""
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'v3/dev/vi_gphys_probe.c'
PATCH = next((ROOT / 'patches/kernel-6.6/series').glob('0006-*.patch'))
DEF = re.compile(r"#define\s+AK39_VI_G_PHYS\s+(?:\\\s*)?_IOWR\('V',\s*BASE_VIDIOC_PRIVATE\s*\+\s*(\d+),\s*struct (\w+)\)")
STRUCT = re.compile(r'struct ak39_vi_phys\s*\{([^}]*)\}', re.S)


def fields(body):
    return re.findall(r'(?:__u32|uint32_t)\s+([^;]+);', body.replace('+', ''))


class ViGphysProbe(unittest.TestCase):
    def test_ioctl_matches_patch_0006(self):
        pm = DEF.search(PATCH.read_text(encoding='utf-8'))
        tm = DEF.search(SRC.read_text(encoding='utf-8'))
        rm = DEF.search((ROOT / 'src/tc100rtsp/tc100_rtsp.c').read_text(encoding='utf-8'))
        self.assertTrue(pm and tm and rm)
        self.assertEqual(pm.groups(), tm.groups())
        self.assertEqual(pm.groups(), rm.groups())
        pf = [x.strip() for g in fields(STRUCT.search(PATCH.read_text(encoding='utf-8')).group(1)) for x in g.split(',')]
        tf = [x.strip() for g in fields(STRUCT.search(SRC.read_text(encoding='utf-8')).group(1)) for x in g.split(',')]
        self.assertEqual(pf, tf)
        self.assertEqual(pf, ['index', 'phys_y', 'phys_uv', 'size'])

    def test_compiles_with_werror(self):
        gcc = shutil.which('gcc')
        if not gcc:
            self.skipTest('no gcc')
        with tempfile.TemporaryDirectory() as d:
            r = subprocess.run([gcc, '-Os', '-Wall', '-Wextra', '-Werror', '-o', d + '/p', str(SRC)],
                               capture_output=True, text=True)
            if 'videodev2.h' in r.stderr:
                self.skipTest('no linux/videodev2.h on this host')
            self.assertEqual(r.returncode, 0, r.stderr)

    def test_shipped_in_test_pack_only(self):
        wf = (ROOT / '.github/workflows/build-kernel-linux66.yml').read_text(encoding='utf-8')
        self.assertIn('v3/dev/vi_gphys_probe.c', wf)
        self.assertIn('$P/vi-gphys-probe', wf)
        stack = (ROOT / 'v3/build-stack.sh').read_text(encoding='utf-8')
        self.assertNotIn('vi-gphys', stack)


if __name__ == '__main__':
    unittest.main()
