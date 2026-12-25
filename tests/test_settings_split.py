"""3.6.0 Step 3 (REF-03): www/settings.html is built from src/webui/settings/[0-9][0-9]-*.html
and src/webui/index/95-settings-page.js is split across 95..98-*.js."""
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class SettingsSplit(unittest.TestCase):
    def test_settings_html_matches_partials(self):
        r = subprocess.run(['sh', str(ROOT / 'src/webui/build-settings.sh'), '--check'],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_index_bundle_matches_parts(self):
        r = subprocess.run(['sh', str(ROOT / 'src/webui/build-index.sh'), '--check'],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_part_sizes_stay_manageable(self):
        html_parts = sorted((ROOT / 'src/webui/settings').glob('[0-9][0-9]-*.html'))
        self.assertGreaterEqual(len(html_parts), 15)
        for p in html_parts:
            lines = len(p.read_text(encoding='utf-8').splitlines())
            self.assertLessEqual(lines, 400, f'{p.name}: {lines} lines')
        for name in ('95-settings-page.js', '96-settings-presence-schedules.js',
                     '97-settings-wireguard-fleet.js', '98-settings-backup-presets.js'):
            p = ROOT / 'src/webui/index' / name
            self.assertTrue(p.is_file(), name)
            lines = len(p.read_text(encoding='utf-8').splitlines())
            self.assertLessEqual(lines, 650, f'{name}: {lines} lines')


if __name__ == '__main__':
    unittest.main()
