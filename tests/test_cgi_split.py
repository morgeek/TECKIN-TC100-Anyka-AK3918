"""3.6.0 Step 4 (REF-05): action.cgi and state.cgi stay compact by delegating helpers/handlers to
scripts/action-stream.sh, scripts/action-cron.sh, scripts/action.d/*.sh, and scripts/state.d/*.sh."""
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SH = ['busybox', 'ash'] if shutil.which('busybox') else ['sh']


class CgiSplit(unittest.TestCase):
    def test_syntax_and_shellcheck_directive(self):
        files = ([ROOT / 'www/cgi-bin/action.cgi', ROOT / 'www/cgi-bin/state.cgi',
                  ROOT / 'scripts/action-stream.sh', ROOT / 'scripts/action-cron.sh']
                 + sorted((ROOT / 'scripts/action.d').glob('*.sh'))
                 + sorted((ROOT / 'scripts/state.d').glob('*.sh')))
        for p in files:
            raw = p.read_bytes()
            self.assertNotIn(b'\r', raw, p)
            if p.suffix == '.sh':
                head = '\n'.join(raw.decode('utf-8').splitlines()[:3])
                self.assertIn('# shellcheck shell=sh', head, p)
            r = subprocess.run(SH + ['-n', str(p)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, f'{p}: {r.stderr}')

    def test_sizes_stay_bounded(self):
        action_lines = len((ROOT / 'www/cgi-bin/action.cgi').read_text(encoding='utf-8').splitlines())
        state_lines = len((ROOT / 'www/cgi-bin/state.cgi').read_text(encoding='utf-8').splitlines())
        self.assertLessEqual(action_lines, 450)
        self.assertLessEqual(state_lines, 650)
        for p in sorted((ROOT / 'scripts/state.d').glob('*.sh')):
            lines = len(p.read_text(encoding='utf-8').splitlines())
            self.assertLessEqual(lines, 320, f'{p.name}: {lines} lines')

    def test_state_d_modules_routed(self):
        st = (ROOT / 'www/cgi-bin/state.cgi').read_text(encoding='utf-8')
        for mod in ('daynight', 'dashinfo', 'integrationtest', 'integrationmanifest',
                    'healthsnapshot', 'fullconfig', 'streams-cfg'):
            self.assertTrue((ROOT / 'scripts/state.d' / f'{mod}.sh').is_file(), mod)
            self.assertIn(f'/mnt/scripts/state.d/{mod}.sh', st, mod)


if __name__ == '__main__':
    unittest.main()
