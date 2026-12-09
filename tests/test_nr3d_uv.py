"""NR3D-UV (2026-12-09, IPCAM1, 3.5.0-rc5 / Linux 6.18, first boot after the flash update: no picture until a reboot).
The 3D-NR UV reference (2 MiB) failed in the encoder pool (a page that could not be migrated, silent) and fell back to
the capture's CMA area, in the slot of capture buffer 0, so the three capture buffers no longer fitted. Patch 0033,
the same in both kernel series: retries in the encoder pool, then 3D-NR off for that start rather than the capture's
memory; ak39_vi.nr3d_uv_fallback=1 restores the old behaviour."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
NAME = '0033-media-anyka-isp-keep-the-3D-NR-UV-reference-out-of-the-capture-CMA-area.patch'


def body(series):
    t = (ROOT / 'patches' / series / 'series' / NAME).read_text(encoding='utf-8')
    t = t[t.index('\ndiff --git '):]
    return [l for l in t.splitlines() if l[:1] in '+-' and not l.startswith(('+++', '---'))]


class NoFallbackIntoCapture(unittest.TestCase):
    def test_same_change_in_both_series(self):
        self.assertEqual(body('kernel-6.6'), body('kernel-6.18'))

    def test_fallback_only_with_the_parameter(self):
        b = '\n'.join(body('kernel-6.18'))
        self.assertIn('+static bool nr3d_uv_fallback;', b)
        self.assertIn('+module_param(nr3d_uv_fallback, bool, 0644);', b)
        self.assertIn('+\tif (!vi->ref_uv && vi->ref_y && nr3d_uv_fallback)', b)
        self.assertIn('-\tif (!vi->ref_uv)', b)                       # the unconditional fallback is gone
        self.assertIn('+\t\tvi->ref_uv = ak39_venc_aux_alloc(vi->ref_uv_bytes, &vi->ref_uv_dma);', b)
        self.assertIn('msleep(100)', b)

    def test_refusal_is_handled_by_userspace(self):
        """-ENOMEM from the parameter write leaves 3D-NR off and the video starts (boot script and tc100_rtsp)"""
        a = (ROOT / 'v3/autorun-linux66.sh').read_text(encoding='utf-8')
        self.assertIn('but the kernel refused the reference frame (no CMA room or already streaming): left off', a)
        self.assertIn('LOG("3D-NR auto: disabled (%s)\\n", strerror(errno));',
                      (ROOT / 'src/tc100rtsp/tc100_rtsp.c').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
