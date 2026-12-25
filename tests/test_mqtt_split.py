"""3.6.0 Step 5 (REF-02): scripts/mqtt-bridge.sh lazy-loads modules under scripts/mqtt.d/
so one-shot callers do not parse discovery/health/commands/daemon code."""
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SH = ['busybox', 'ash'] if shutil.which('busybox') else ['sh']


class MqttSplit(unittest.TestCase):
    def test_syntax_and_headers(self):
        files = [ROOT / 'scripts/mqtt-bridge.sh'] + sorted((ROOT / 'scripts/mqtt.d').glob('*.sh'))
        self.assertEqual(len(files), 7)
        for p in files:
            raw = p.read_bytes()
            self.assertNotIn(b'\r', raw, p)
            if p.parent.name == 'mqtt.d':
                head = '\n'.join(raw.decode('utf-8').splitlines()[:3])
                self.assertIn('# shellcheck shell=sh', head, p)
            r = subprocess.run(SH + ['-n', str(p)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, f'{p}: {r.stderr}')

    def test_size_bounds_and_lazy_loader(self):
        mb = (ROOT / 'scripts/mqtt-bridge.sh').read_text(encoding='utf-8')
        self.assertLessEqual(len(mb.splitlines()), 1000)
        self.assertIn('_mqtt_load()', mb)
        for mod in ('manifest', 'discovery', 'telemetry', 'health', 'commands', 'daemon'):
            p = ROOT / 'scripts/mqtt.d' / f'{mod}.sh'
            self.assertTrue(p.is_file(), mod)
            self.assertLessEqual(len(p.read_text(encoding='utf-8').splitlines()), 750, mod)

    def test_every_cross_module_call_has_a_loader_or_core_def(self):
        core = ROOT / 'scripts/mqtt-bridge.sh'
        mods = sorted((ROOT / 'scripts/mqtt.d').glob('*.sh'))
        defs = {}
        for f in [core] + mods:
            for m in re.finditer(r'^([A-Za-z0-9_]+)\(\)', f.read_text(encoding='utf-8'), re.M):
                defs[m.group(1)] = f.stem
        # Every function used by commands.sh or discovery.sh from core/telemetry must live in core
        # (unless guarded by _mqtt_load of its own module).
        for f in (ROOT / 'scripts/mqtt.d/commands.sh', ROOT / 'scripts/mqtt.d/discovery.sh'):
            code = '\n'.join(l for l in f.read_text(encoding='utf-8').splitlines() if not l.lstrip().startswith('#'))
            for fn, owner in defs.items():
                if owner == 'telemetry' and re.search(r'\b' + re.escape(fn) + r'\b', code):
                    self.fail(f'{f.name} calls telemetry function {fn} without loading telemetry')


if __name__ == '__main__':
    unittest.main()
