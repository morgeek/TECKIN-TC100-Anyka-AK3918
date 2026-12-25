#!/usr/bin/env python3
"""Patch 0030 (audit 2026-12-03, AU-07): AK39_VI_G_PHYS read the plane cookie of a USERPTR or DMABUF buffer before it
had memory (NULL until QBUF) and oopsed with vdev->lock held. The ioctl now answers -EINVAL unless the queue uses MMAP
memory and the plane has its memory; USERPTR and DMABUF capture stay accepted. These checks read the patch text and
apply the anyka-isp part of the series in order (the kernel build runs in local-ci.sh kernel and in CI)."""
import glob
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERIES = sorted(glob.glob(str(ROOT / 'patches/kernel-6.18/series/00*.patch')))


def patch(prefix):
    return Path(next(p for p in SERIES if Path(p).name.startswith(prefix))).read_text(encoding='utf-8', errors='replace')


class GPhysOnlyForMmap(unittest.TestCase):
    def test_author_and_subject(self):
        p = patch('0030')
        self.assertIn('From: morgeek <morgeek@users.noreply.github.com>', p)
        self.assertIn('Subject: [PATCH] media: anyka-isp: AK39_VI_G_PHYS only for MMAP buffers', p)

    def test_check_before_the_address_is_read(self):
        p = patch('0030')
        guard = '+\tif (vi->q.memory != VB2_MEMORY_MMAP || !vb || !vb2_plane_cookie(vb, 0))\n+\t\treturn -EINVAL;\n'
        self.assertIn(guard, p)
        self.assertLess(p.index(' \tvb = vb2_get_buffer(&vi->q, ph->index);'), p.index(guard))
        self.assertLess(p.index(guard), p.index(' \ty = vb2_dma_contig_plane_dma_addr(vb, 0);'))
        # only additions: the index check and the rest of the ioctl stay
        body = p.split('\n---\n', 1)[1]
        self.assertFalse([l for l in body.splitlines() if l.startswith('-') and not l.startswith('---') and l != '-- '])

    def test_userptr_and_dmabuf_stay(self):
        self.assertIn('+\tvi->q.io_modes = VB2_MMAP | VB2_DMABUF | VB2_USERPTR;', patch('0011'))
        self.assertNotIn('io_modes', patch('0030'))

    def test_applies_on_the_isp_patches(self):
        if not shutil.which('git'):
            self.skipTest('no git')
        with tempfile.TemporaryDirectory() as d:
            subprocess.run(['git', 'init', '-q', d], check=True)
            for prefix in ('0006', '0011', '0012', '0014', '0016', '0017', '0026', '0027', '0030'):
                p = next(x for x in SERIES if Path(x).name.startswith(prefix))
                r = subprocess.run(['git', 'apply', '-q', '--whitespace=nowarn', '--include=drivers/media/platform/anyka-isp/*',
                                    '--include=include/*', p], cwd=d, capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, (prefix, r.stderr))
            src = (Path(d) / 'drivers/media/platform/anyka-isp/ak39_vi.c').read_text(encoding='utf-8')
            fn = src[src.index('static long vi_default('):]
            fn = fn[:fn.index('\n}\n')]
            self.assertLess(fn.index('ph->index >= vb2_get_num_buffers(&vi->q)'), fn.index('VB2_MEMORY_MMAP'))
            self.assertLess(fn.index('!vb2_plane_cookie(vb, 0)'), fn.index('vb2_dma_contig_plane_dma_addr(vb, 0)'))


if __name__ == '__main__':
    unittest.main()
