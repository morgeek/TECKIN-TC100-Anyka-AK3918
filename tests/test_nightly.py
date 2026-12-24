"""tests/camera/nightly.sh: silent when nothing changed, one line per change, and it only reads."""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'tests/camera/nightly.sh'


class Nightly(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, self.d, True)
        (self.d / 'ssh').write_text('#!/bin/sh\ncat >/dev/null; cat %s/cam\n' % self.d); (self.d / 'ssh').chmod(0o755)
        self.v = dict(version='a', uptime=90000, epoch=1000000, mem=12000, starts=1, pic_fail=0, cap_stall=0, exit3=0,
                      why='requested', bad=0, outages=0, net='main', cfg_pct=60, end=1)

    def run_(self, **kw):
        self.v.update(kw)
        (self.d / 'cam').write_text(''.join('%s=%s\n' % x for x in self.v.items() if x[1] is not None))
        r = subprocess.run(['sh', str(SRC)], env=dict(os.environ, NIGHTLY_SSH=str(self.d / 'ssh'), NIGHTLY_DIR=str(self.d / 'out'),
                           NIGHTLY_NAME='cam1'), capture_output=True, text=True, timeout=20)
        self.assertEqual(r.stderr, '')
        return r.returncode, r.stdout

    def test_quiet_then_changes(self):
        self.assertEqual(self.run_()[0], 0)
        self.assertEqual(self.run_(uptime=176400, epoch=1086400), (0, 'cam1: nothing new\n'))
        c, o = self.run_(uptime=262800, epoch=1172800, starts=3, outages=1, net='backup', cfg_pct=90, mem=6000)
        self.assertEqual(c, 1)
        for w in ('starts: +2', 'outages: +1', 'fallback', 'settings memory 90 %', 'memory available 5 MB'): self.assertIn(w, o)
        self.assertNotIn('restarted', o)
        c, o = self.run_(uptime=7300, epoch=1259200, starts=1, outages=0, why='UNEXPECTED')     # said once, except the restart
        self.assertEqual((c, o), (1, 'cam1:\nrestarted 2 h ago: UNEXPECTED\n'))

    def test_no_answer(self):
        self.assertEqual(self.run_(end=None)[0], 2)

    def test_reads_only(self):
        s = SRC.read_text()
        for w in ('reboot\n', 'flashcp', '/dev/mtd', 'mount ', '> /mnt', 'controlscripts', 'killall'): self.assertNotIn(w, s)
        self.assertNotIn('--disruptive ', s.replace('never --disruptive nor --wifi', ''))


if __name__ == '__main__':
    unittest.main()
