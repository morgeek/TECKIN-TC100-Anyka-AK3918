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
        self.assertIn('/usr/sbin/ab-slot pick-boot', s39)
        self.assertIn('echo b > /tmp/ab-slot', s39)
        self.assertIn('echo a > /tmp/ab-slot', s39)
        self.assertIn('trying fallback $AB_ALT_NAME', s39)

        upd = (ROOT / 'v3' / 'install' / 'update66.sh').read_text(encoding='utf-8')
        self.assertIn('target_stack()', upd)
        self.assertIn('f7_layout()', upd)
        self.assertIn("partition@60a000", upd)
        self.assertIn('set-pending "$_newslot" 2', upd)
        self.assertIn('FLASHW_ALLOW="stack stack_a stack_b kernel initrd vendor"', upd)

        cfg = (ROOT / 'v3' / 'linux66-sd' / 'cfg-persist').read_text(encoding='utf-8')
        self.assertIn('_slot_max()', cfg)
        self.assertIn('SLOT_MAX=$(_slot_max)', cfg)

        rs = (ROOT / 'v3' / 'initrd-rescue').read_text(encoding='utf-8')
        self.assertIn('_msz=$(cat "$SYS/$m/size"', rs)
        self.assertIn('stack_a', rs)

        bg = (ROOT / 'v3' / 'linux66-sd' / 'boot-guard').read_text(encoding='utf-8')
        self.assertIn('ab_step()', bg)
        self.assertIn('mark-good', bg)

        br = (ROOT / 'v3' / 'build-rootfs66.sh').read_text(encoding='utf-8')
        self.assertIn('install -m 755 "$HERE/linux66-sd/ab-slot.sh" usr/sbin/ab-slot', br)

    def test_devinfo_shows_f7_slot_and_state(self):
        with tempfile.TemporaryDirectory() as d:
            t = Path(d)
            (t / 'tmp').mkdir()
            (t / 'mnt/config').mkdir(parents=True)
            (t / 'tmp/flashmode').write_text('')
            (t / 'mnt/VERSION').write_text('3.6.3\n')
            (t / 'tmp/ab-slot').write_text('b\n')
            (t / 'mnt/config/ab-slot.state').write_text('b 1 0\n')
            src = (ROOT / 'www/cgi-bin/devinfo.cgi').read_text(encoding='utf-8')
            block = src[src.index('firmware_text="n/a"'):src.index('system_text=')]
            import re
            block = re.sub(r'/(mnt|tmp)/', lambda m: str(t / m.group(1)) + '/', block)
            r = subprocess.run(SH + ['-c', block + '\nprintf "%s\\n" "$firmware_text"'], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn('F7 A/B slot b, trial (1 tries left)', r.stdout)
            (t / 'mnt/config/ab-slot.state').write_text('b 0 1\n')
            r = subprocess.run(SH + ['-c', block + '\nprintf "%s\\n" "$firmware_text"'], capture_output=True, text=True)
            self.assertIn('F7 A/B slot b, confirmed', r.stdout)

    def test_update_cgi_rollback_f6_and_f7(self):
        csrf = '0123456789abcdef0123456789abcdef'
        cgi_src = (ROOT / 'www' / 'cgi-bin' / 'update.cgi').read_text(encoding='utf-8')
        with tempfile.TemporaryDirectory() as d:
            t = Path(d)
            (t / 'tmp').mkdir()
            (t / 'tmp' / 'csrf_token').write_text(csrf + '\n', encoding='utf-8')
            cgi = t / 'update.cgi'
            cgi.write_text(cgi_src.replace('/tmp/csrf_token', str(t / 'tmp' / 'csrf_token')), encoding='utf-8')
            sysdir = t / 'sys'
            devdir = t / 'dev'
            devdir.mkdir()
            state = t / 'ab.state'
            active = t / 'active'
            active.write_text('b\n', encoding='utf-8')
            base_env = dict(
                os.environ,
                REQUEST_METHOD='POST',
                QUERY_STRING='cmd=rollback',
                HTTP_X_CSRF_TOKEN=csrf,
                MTD_SYS=str(sysdir),
                AB_DEV_DIR=str(devdir),
                AB_SLOT_CMD=str(AB),
                AB_STATE=str(state),
                AB_ACTIVE_FILE=str(active),
                AB_NO_REBOOT='1',
            )
            # F6 -> refused as unsupported
            mk_mtd(sysdir, ['boot', 'kernel', 'mac', 'env', 'initrd', 'stack', 'vendor', 'cfga', 'cfgb'])
            r = subprocess.run(SH + [str(cgi)], capture_output=True, text=True, env=base_env)
            self.assertIn('"error":"unsupported"', r.stdout)

            # F7 with invalid inactive slot -> refused
            shutil.rmtree(sysdir)
            mk_mtd(sysdir, ['boot', 'kernel', 'mac', 'env', 'initrd', 'stack_a', 'stack_b', 'vendor', 'cfga', 'cfgb'])
            (devdir / 'mtd5').write_bytes(b'XXXX' + b'\x00' * 12)
            r = subprocess.run(SH + [str(cgi)], capture_output=True, text=True, env=base_env)
            self.assertIn('"error":"invalid_slot"', r.stdout)
            self.assertFalse(state.exists())

            # F7 with valid SquashFS magic -> switches to slot a pending with 2 tries
            (devdir / 'mtd5').write_bytes(b'hsqs' + b'\x00' * 12)
            r = subprocess.run(SH + [str(cgi)], capture_output=True, text=True, env=base_env)
            self.assertIn('"ok":true,"slot":"a","rebooting":true', r.stdout)
            self.assertEqual(state.read_text(encoding='utf-8').strip(), 'a 2 0')

            # GET status must read the trailing good flag (0/1), not tries_left (0 in "a 0 1")
            get_env = dict(base_env, REQUEST_METHOD='GET', QUERY_STRING='cmd=status')
            cgi.write_text(
                cgi_src.replace('/tmp/csrf_token', str(t / 'tmp' / 'csrf_token'))
                       .replace('/mnt/config/ab-slot.state', str(state)),
                encoding='utf-8',
            )
            state.write_text('a 0 1\n', encoding='utf-8')
            r = subprocess.run(SH + [str(cgi)], capture_output=True, text=True, env=get_env)
            self.assertIn('"ab_confirmed":true', r.stdout)
            state.write_text('a 1 0\n', encoding='utf-8')
            r = subprocess.run(SH + [str(cgi)], capture_output=True, text=True, env=get_env)
            self.assertIn('"ab_confirmed":false', r.stdout)



if __name__ == '__main__':
    unittest.main()
