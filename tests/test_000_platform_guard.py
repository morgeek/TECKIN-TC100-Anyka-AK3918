"""Installs the Windows guard of tests/_platform.py (a no-op on Linux) and checks it."""
import os
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _platform  # noqa: E402

_platform.install()


class PlatformGuard(unittest.TestCase):
    def test_posix_program_names(self):
        for p in ('sh', 'C:/Git/usr/bin/sh.exe', 'C:' + chr(92) + 'Git' + chr(92) + 'sh.EXE', '/bin/busybox', 'gcc', 'a/b/run.sh', 'qemu-arm-static'):
            self.assertTrue(_platform.is_posix_program(p), p)
        for p in (sys.executable, 'python', 'node'):
            self.assertFalse(_platform.is_posix_program(p), p)

    @unittest.skipUnless(os.name == 'nt', 'Windows only')
    def test_posix_program_is_skipped_on_windows(self):
        with self.assertRaises(unittest.SkipTest) as cm:
            subprocess.run(['sh', '-c', 'true'])
        self.assertIn('local-ci.sh', str(cm.exception))


if __name__ == '__main__':
    unittest.main()
