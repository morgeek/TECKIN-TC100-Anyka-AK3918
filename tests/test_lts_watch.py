"""[lts-watch] scripts/lts-watch.py and .github/workflows/lts-watch.yml: the monthly check follows the 3.5.0 stack
(Linux 6.18.y / 6.6.y by .github/kernel-series, Buildroot 2025.02.x, Mbed TLS 4.1.x and 3.6.x). Fake upstream data: no network.
"""
import importlib.util
import os
import re
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location('tc100_lts_watch', os.path.join(ROOT, 'scripts', 'lts-watch.py'))
lw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lw)

PINS = """LINUX_TAG=v6.6.164
LINUX618_TAG=v6.18.67
BUILDROOT_TAG=2025.02.20
MBEDTLS_VERSION=3.6.7
MBEDTLS4_VERSION=4.1.2
"""
CURRENT = {
    'linux618': ['v6.18.67', 'v6.18.9', 'v6.19.1', 'v6.18-rc3'],
    'linux66': ['v6.6.164', 'v6.6.9', 'v6.7.1'],
    'buildroot': ['2025.02.20', '2025.02.3', '2025.02-rc1'],
    'mbedtls4': ['mbedtls-4.1.2', 'mbedtls-4.1.0'],
    'mbedtls36': ['mbedtls-3.6.7', 'mbedtls-3.6.2'],
}


def text(p):
    with open(os.path.join(ROOT, p), encoding='utf-8', newline='') as f:
        return f.read()


class Case(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.root = os.path.join(self.td.name, 'repo')
        os.makedirs(os.path.join(self.root, '.github'))
        self.fake = os.path.join(self.td.name, 'fake')
        os.makedirs(self.fake)
        self.write('.github/ci-pins.sh', PINS)
        self.write('.github/kernel-series', '6.18\n')
        self.tags(CURRENT)

    def write(self, rel, s):
        with open(os.path.join(self.root, rel), 'w', encoding='utf-8', newline='\n') as f:
            f.write(s)

    def tags(self, d):
        for k, v in d.items():
            with open(os.path.join(self.fake, k + '.txt'), 'w', encoding='utf-8', newline='\n') as f:
                f.write('\n'.join(v) + '\n')

    def run_check(self, cve=''):
        return lw.check(self.root, self.fake, cve)


class Latest(unittest.TestCase):
    def test_same_series_only_and_numeric_order(self):
        self.assertEqual(lw.latest(['v6.18.9', 'v6.18.67', 'v6.19.1', 'v6.18-rc3', 'v6.180.1'], r'^v(6\.18\.[0-9]+)$'), '6.18.67')
        self.assertEqual(lw.latest([], r'^v(6\.6\.[0-9]+)$'), '')

    def test_lag(self):
        self.assertEqual(lw.lag('6.18.67', '6.18.72'), 5)
        self.assertEqual(lw.lag('6.18.67', '6.18.60'), 0)


class Check(Case):
    def test_all_current_no_alert_and_series_roles(self):
        alert, rows, reasons, ser = self.run_check()
        self.assertFalse(alert)
        self.assertEqual(reasons, [])
        labels = [r[0] for r in rows]
        self.assertIn('Linux 6.18 LTS (images)', labels)
        self.assertIn('Linux 6.6 LTS (way back)', labels)
        self.assertEqual(len(rows), 5)

    def test_series_66_swaps_roles(self):
        self.write('.github/kernel-series', '6.6\n')
        labels = [r[0] for r in self.run_check()[1]]
        self.assertIn('Linux 6.18 LTS (way back)', labels)
        self.assertIn('Linux 6.6 LTS (images)', labels)

    def test_618_lag_uses_618_not_66(self):
        t = dict(CURRENT, linux618=['v6.18.67', 'v6.18.72'])
        self.tags(t)
        alert, _rows, reasons, _ = self.run_check()
        self.assertTrue(alert)
        self.assertEqual(len(reasons), 1)
        self.assertIn('Linux 6.18 LTS (images) behind by 5', reasons[0])
        self.assertIn('v6.18.72', reasons[0])

    def test_618_lag_under_threshold(self):
        self.tags(dict(CURRENT, linux618=['v6.18.67', 'v6.18.71']))
        self.assertFalse(self.run_check()[0])

    def test_66_way_back_still_watched(self):
        self.tags(dict(CURRENT, linux66=['v6.6.164', 'v6.6.170']))
        alert, _rows, reasons, _ = self.run_check()
        self.assertTrue(alert)
        self.assertIn('Linux 6.6 LTS (way back)', reasons[0])

    def test_mbedtls4_new_point_release(self):
        self.tags(dict(CURRENT, mbedtls4=['mbedtls-4.1.2', 'mbedtls-4.1.3', 'mbedtls-4.2.0']))
        _a, _r, reasons, _ = self.run_check()
        self.assertEqual(len(reasons), 1)
        self.assertIn('Mbed TLS 4.1 LTS (the image)', reasons[0])
        self.assertIn('4.1.3', reasons[0])

    def test_mbedtls36_and_buildroot(self):
        self.tags(dict(CURRENT, buildroot=['2025.02.21', '2025.08.1'], mbedtls36=['mbedtls-3.6.8']))
        _a, rows, reasons, _ = self.run_check()
        self.assertEqual(len(reasons), 2)
        self.assertTrue(any('Buildroot 2025.02 LTS update' in r and '2025.02.21' in r for r in reasons))
        self.assertTrue(any('host tests only' in r and '3.6.8' in r for r in reasons))
        self.assertTrue(all('2025.08' not in r[2] for r in rows))

    def test_unreachable_upstream_is_unknown_not_an_alert(self):
        for f in os.listdir(self.fake):
            os.remove(os.path.join(self.fake, f))
        alert, rows, _r, _s = self.run_check()
        self.assertFalse(alert)
        self.assertTrue(all(r[2] == '' for r in rows))

    def test_cve_line_alerts(self):
        self.assertTrue(self.run_check('summary: 2 Buildroot CVE(s)')[0])
        self.assertFalse(self.run_check('summary: 0 Buildroot CVE(s)')[0])

    def test_missing_series_file_defaults_to_66(self):
        os.remove(os.path.join(self.root, '.github', 'kernel-series'))
        self.assertEqual(lw.kernel_series(self.root), '6.6')

    def test_main_writes_body_and_alert(self):
        out = os.path.join(self.td.name, 'out')
        import io
        import contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            lw.main(['--root', self.root, '--out', out, '--fake-tags', self.fake])
        self.assertEqual(buf.getvalue().strip(), 'alert=0')
        b = text_of(os.path.join(out, 'body.md'))
        self.assertIn('Kernel series of the images (`.github/kernel-series`): `6.18`', b)
        self.assertIn('| Mbed TLS 4.1 LTS (the image) | `4.1.2` | `4.1.2` |', b)
        self.assertIn('| Linux 6.18 LTS (images) | `v6.18.67` | `v6.18.67` |', b)
        self.assertIn('None - all pins', b)


def text_of(p):
    with open(p, encoding='utf-8', newline='') as f:
        return f.read()


class RealRepo(unittest.TestCase):
    def test_repo_pins_are_watched_in_their_series(self):
        """every pin the script reads exists in ci-pins.sh and belongs to the series its regex follows"""
        pins = lw.parse_pins(os.path.join(ROOT, '.github', 'ci-pins.sh'))
        for key, _l, var, _u, _r, regex, pre, _e, _k in lw.COMPONENTS:
            self.assertIn(var, pins, key)
            tag = pins[var]
            self.assertTrue(re.match(regex, ('mbedtls-' if key.startswith('mbedtls') else '') + tag), (key, tag))

    def test_workflow_uses_the_script_and_stays_read_only(self):
        w = text('.github/workflows/lts-watch.yml')
        self.assertIn('python3 scripts/lts-watch.py', w)
        self.assertIn('permissions:\n  contents: read\n  issues: write\n', w)
        self.assertNotIn('git push', w)
        self.assertNotIn('git commit', w)
        for m in re.finditer(r'uses:\s*(\S+)@(\S+)', w):
            self.assertRegex(m.group(2), r'^[0-9a-f]{40}$')
        self.assertNotIn('\r', w)
        self.assertNotIn('\r', text('scripts/lts-watch.py'))


if __name__ == '__main__':
    unittest.main()
