"""update-check.sh compares versions like update.cgi (-rc tags, 3.10 > 3.9, the v prefix of a GitHub tag), and
notify.sh keeps ntfy headers and credentials under the limits of tc100-fetch (it exits 2 on a header over 2 KB or a
user:password over 250 bytes, which notify.sh would hide)."""
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BB = shutil.which('busybox')


def func(path, name):
    s = (ROOT / path).read_text(encoding='utf-8')
    m = re.search(r'^%s\(\) \{\n.*?^\}\n' % re.escape(name), s, re.S | re.M)
    assert m, (path, name)
    return m.group(0)


PAIRS = [  # (a, b, a older than b)
    ('3.2.3-rc2', '3.2.3', True), ('3.2.3', '3.2.3-rc2', False), ('3.4.0-rc1', '3.4.0', True),
    ('3.4.0-rc2', '3.4.0-rc10', True), ('3.4.0-rc10', '3.4.0-rc2', False), ('3.9.0', '3.10.0', True),
    ('3.4.0', '3.4.0', False), ('3.4.0', '3.4.1', True), ('3.4.1', '3.4.0', False), ('3.3.0', '3.4.0-rc1', True),
    # -devN is a pre-release before the rcs ([ota-3.5] review): 3.5.0-dev3 < 3.5.0-rc1 < 3.5.0
    ('3.5.0-dev3', '3.5.0-rc1', True), ('3.5.0-rc1', '3.5.0-dev3', False), ('3.5.0-dev3', '3.5.0', True),
    ('3.5.0', '3.5.0-dev3', False), ('3.5.0-dev2', '3.5.0-dev10', True), ('3.4.0', '3.5.0-dev1', True),
    ('3.5.0-dev1', '3.4.0', False), ('3.3.0-dev1', '3.3.0-dev1', False),
]


@unittest.skipUnless(BB, 'busybox needed')
class VersionCompare(unittest.TestCase):
    def older(self, path, a, b):
        script = func(path, 'ver_older') + 'ver_older "$1" "$2"\n'
        return subprocess.run([BB, 'ash', '-c', script, 'sh', a, b], timeout=10).returncode == 0

    def test_update_check_matches_the_table_and_update_cgi(self):
        for a, b, want in PAIRS:
            self.assertEqual(self.older('scripts/update-check.sh', a, b), want, (a, b))
            self.assertEqual(self.older('www/cgi-bin/update.cgi', a, b), want, (a, b))
            self.assertEqual(self.older('scripts/update-check.sh', 'v' + a, 'v' + b), want, ('v', a, b))

    def test_is_newer_uses_it(self):
        s = (ROOT / 'scripts/update-check.sh').read_text(encoding='utf-8')
        self.assertNotIn('ver_to_int', s)
        self.assertIn('ver_older "$1" "$2"', func('scripts/update-check.sh', 'is_newer'))


@unittest.skipUnless(BB, 'busybox needed')
class NtfyLimits(unittest.TestCase):
    def cut(self, n, text):
        script = func('scripts/notify.sh', '_cut') + '_cut "$1" "$2"\n'
        r = subprocess.run([BB, 'ash', '-c', script, 'sh', str(n), text], capture_output=True, timeout=10)
        return r.stdout

    def test_cut_never_splits_a_utf8_character(self):
        s = 'é' * 1000  # 2 bytes each
        for n in (1, 2, 3, 1499, 1500):
            out = self.cut(n, s)
            self.assertLessEqual(len(out), n)
            out.decode('utf-8')  # raises if a character was cut
        self.assertEqual(self.cut(1500, 'short'), b'short')
        self.assertEqual(len(self.cut(1500, 'a' * 4000)), 1500)

    def test_long_credential_refused_once(self):
        d = Path(tempfile.mkdtemp())
        try:
            script = func('scripts/notify.sh', '_long_cred') + \
                'TMPD="$1"; logger() { :; }; _long_cred 250 "$2" NOTIFY_UPLOAD_AUTH; echo "rc=$?"\n'
            long_ = 'u:' + 'p' * 300
            r1 = subprocess.run([BB, 'ash', '-c', script, 'sh', str(d), long_], capture_output=True, text=True, timeout=10)
            r2 = subprocess.run([BB, 'ash', '-c', script, 'sh', str(d), long_], capture_output=True, text=True, timeout=10)
            r3 = subprocess.run([BB, 'ash', '-c', script, 'sh', str(d), 'u:short'], capture_output=True, text=True, timeout=10)
            self.assertIn('rc=0', r1.stdout)
            self.assertIn('longer than 250', r1.stderr)
            self.assertIn('rc=0', r2.stdout)
            self.assertEqual(r2.stderr, '')  # logged once
            self.assertIn('rc=1', r3.stdout)
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_ntfy_uses_the_cut_values(self):
        s = func('scripts/notify.sh', '_ntfy')
        self.assertIn('-H "X-Message: $_nmsg"', s)
        self.assertIn('-d "$_nmsg"', s)
        self.assertNotIn('X-Message: $2', s)


if __name__ == '__main__':
    unittest.main()
