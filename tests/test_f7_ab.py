"""Host tests for F7 A/B stack slot helper (v3/linux66-sd/ab-slot.sh) and wiring in S39tc100-linux66 / update66.sh."""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AB = ROOT / 'v3' / 'linux66-sd' / 'ab-slot.sh'
BB = shutil.which('busybox')
SH = [BB, 'ash'] if BB else ['sh']


def mk_mtd(base, names):
    for i, name in enumerate(names):
        d = base / f'mtd{i}'
        d.mkdir(parents=True, exist_ok=True)
        (d / 'name').write_text(name + '\n', encoding='utf-8')


class AbSlotHelper(unittest.TestCase):
    def run_ab(self, tmp, *args, active=None):
        env = dict(os.environ, AB_SYS=str(tmp / 'sys'), AB_STATE=str(tmp / 'ab.state'),
                   AB_ACTIVE_FILE=str(tmp / 'active'))
        if active is not None:
            (tmp / 'active').write_text(active + '\n', encoding='utf-8')
        return subprocess.run(SH + [str(AB), *args], capture_output=True, text=True, env=env)

    def test_f6_not_present_and_targets_stack(self):
        with tempfile.TemporaryDirectory() as d:
            t = Path(d)
            mk_mtd(t / 'sys', ['boot', 'kernel', 'mac', 'env', 'initrd', 'stack', 'vendor', 'cfga', 'cfgb'])
            self.assertNotEqual(self.run_ab(t, 'present').returncode, 0)
            self.assertEqual(self.run_ab(t, 'target').stdout.strip(), 'stack')

    def test_f7_present_and_targets_inactive_slot(self):
        with tempfile.TemporaryDirectory() as d:
            t = Path(d)
            mk_mtd(t / 'sys', ['boot', 'kernel', 'mac', 'env', 'initrd', 'stack_a', 'stack_b', 'vendor', 'cfga', 'cfgb'])
            self.assertEqual(self.run_ab(t, 'present').returncode, 0)
            self.assertEqual(self.run_ab(t, 'target', active='a').stdout.strip(), 'stack_b')
            self.assertEqual(self.run_ab(t, 'target', active='b').stdout.strip(), 'stack_a')

    def test_state_pending_and_rollback(self):
        with tempfile.TemporaryDirectory() as d:
            t = Path(d)
            mk_mtd(t / 'sys', ['stack_a', 'stack_b'])
            # Default: slot a, good=1
            self.assertEqual(self.run_ab(t, 'pick-boot').stdout.strip(), 'a')
            # Set slot b pending with 2 tries
            self.assertEqual(self.run_ab(t, 'set-pending', 'b', '2').returncode, 0)
            self.assertEqual(self.run_ab(t, 'read-state').stdout.strip(), 'b 2 0')
            self.assertEqual(self.run_ab(t, 'pick-boot').stdout.strip(), 'b')
            # Mark good -> stays b
            self.assertEqual(self.run_ab(t, 'mark-good', 'b').returncode, 0)
            self.assertEqual(self.run_ab(t, 'read-state').stdout.strip(), 'b 0 1')
            # Pending with 0 tries left -> automatic rollback to a
            self.assertEqual(self.run_ab(t, 'set-pending', 'b', '0').returncode, 0)
            self.assertEqual(self.run_ab(t, 'pick-boot').stdout.strip(), 'a')


class AbWiring(unittest.TestCase):
    def test_shell_syntax(self):
        for rel in ('v3/linux66-sd/ab-slot.sh', 'v3/S39tc100-linux66', 'v3/install/update66.sh'):
            r = subprocess.run(SH + ['-n', str(ROOT / rel)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, f'{rel}: {r.stderr}')

    def test_s39_and_update66_wire_f7_safely(self):
        s39 = (ROOT / 'v3' / 'S39tc100-linux66').read_text(encoding='utf-8')
        self.assertIn('stack_a)', s39)
        self.assertIn('stack_b)', s39)
        self.assertIn('echo a > /tmp/ab-slot', s39)
        self.assertIn('trying fallback stack_b', s39)

        upd = (ROOT / 'v3' / 'install' / 'update66.sh').read_text(encoding='utf-8')
        self.assertIn('target_stack()', upd)
        self.assertIn('FLASHW_ALLOW="stack stack_a stack_b kernel initrd vendor"', upd)


if __name__ == '__main__':
    unittest.main()
