"""SD-BUSYBOX: in SD mode /mnt/bin/busybox is the uClibc busybox of the 2.x era (the stock firmware's helper for the SD hook);
3.x has only the musl loader, so it is executable but cannot run ("not found"). In flash it is a link to /bin/busybox.
The 3.x scripts call /bin/busybox; get_busybox_bin and cron_busybox_bin keep a candidate only if it runs; the saved crontab is
migrated. Run: python3 -m unittest tests.test_sd_busybox -v
"""
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# the scripts that run under the STOCK firmware keep the card's busybox (nothing else can run there)
STOCK = {'v3/install/stock-hook.sh', 'v3/install/hwcheck.sh', 'v3/install/inventory.sh'}
# the mentions that are not a call: the build notes, the migration that rewrites the old path, the credits
NOT_A_CALL = {'v3/build-stack.sh', 'v3/build-release.sh', 'scripts/migrate-sd-busybox-crontab.sh', 'CREDITS.md'}
SKIP_DIRS = {'.git', 'docs', 'tests', 'node_modules', 'i18n', 'wifitest'}


def function(path, name):
    text = (ROOT / path).read_text(encoding='utf-8')
    m = re.search(r'^' + name + r'\(\)\s*\{?\s*\n.*?^\}', text, re.M | re.S)
    return m.group(0)


def sources():
    for p in ROOT.rglob('*'):
        rel = p.relative_to(ROOT)
        if not p.is_file() or set(rel.parts) & SKIP_DIRS or rel.name == 'CHANGELOG.md':
            continue
        try:
            yield rel.as_posix(), p.read_text(encoding='utf-8')
        except (UnicodeDecodeError, OSError):
            continue


class NoCardBusybox(unittest.TestCase):
    def test_3x_scripts_do_not_call_the_card_busybox(self):
        bad = []
        for rel, text in sources():
            if rel in STOCK or rel in NOT_A_CALL:
                continue
            for n, line in enumerate(text.splitlines(), 1):
                if '/mnt/bin/busybox' not in line or line.lstrip().startswith('#'):
                    continue
                if re.search(r'for _(bb|cb) in ', line):      # the candidate lists that check "$x" true
                    continue
                bad.append(f'{rel}:{n}: {line.strip()}')
        self.assertEqual(bad, [])

    def test_candidate_lists_test_that_the_binary_runs(self):
        for path, name in (('scripts/common_functions.sh', 'get_busybox_bin'), ('www/cgi-bin/action.cgi', 'cron_busybox_bin')):
            f = function(path, name)
            self.assertIn('"$_bb" true' if 'common' in path else '"$_cb" true', f)
            self.assertRegex(f, r'in /bin/busybox /mnt/bin/busybox')                    # /bin/busybox first


class Candidates(unittest.TestCase):
    """The functions run with their paths replaced by files of a temporary directory."""

    def run_fn(self, path, name, first, second, call):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            (d / 'empty').mkdir()
            for n, content in (('first', first), ('second', second)):
                if content is not None:
                    (d / n).write_text(content)
                    (d / n).chmod(0o755)
            f = function(path, name).replace('/mnt/bin/busybox', (d / 'second').as_posix()).replace('/bin/busybox', (d / 'first').as_posix())
            r = subprocess.run(['sh', '-c', f + '\nBUSYBOX_BIN=""\nPATH=' + str(d / 'empty') + '\n' + call], capture_output=True, text=True)
            return r.stdout.strip(), d.as_posix()

    GOOD = '#!/bin/sh\nexit 0\n'
    BAD = '\x7fELF-not-for-this-machine\n'            # +x, but the kernel cannot run it (a uClibc binary without its loader)

    def check(self, path, name, call):
        out, d = self.run_fn(path, name, self.GOOD, self.GOOD, call)
        self.assertEqual(out, d + '/first')                                # /bin/busybox first
        out, d = self.run_fn(path, name, self.BAD, self.GOOD, call)
        self.assertEqual(out, d + '/second')                               # the first one does not run
        out, d = self.run_fn(path, name, None, self.BAD, call)
        self.assertEqual(out, 'busybox')                                   # +x file that fails to run: not chosen
        out, d = self.run_fn(path, name, self.BAD, self.BAD, call)
        self.assertEqual(out, 'busybox')
        out, d = self.run_fn(path, name, None, self.GOOD, call)
        self.assertEqual(out, d + '/second')

    def test_get_busybox_bin(self):
        self.check('scripts/common_functions.sh', 'get_busybox_bin', 'get_busybox_bin')

    def test_cron_busybox_bin(self):
        self.check('www/cgi-bin/action.cgi', 'cron_busybox_bin', 'cron_busybox_bin')


class CrontabMigration(unittest.TestCase):
    SCRIPT = ROOT / 'scripts/migrate-sd-busybox-crontab.sh'
    OLD = ('# min hour day month weekday command\n'
           '*/15 * * * * /mnt/bin/busybox run-parts /mnt/config/cron/periodic/15min\n'
           '0 2 * * * /mnt/bin/busybox run-parts /mnt/config/cron/periodic/daily\n'
           '5 5 * * * /mnt/scripts/own-job.sh\n')

    def run_migration(self, c):
        return subprocess.run(['sh', str(self.SCRIPT)], env=dict(os.environ, MU_CONF_DIR=str(c)), capture_output=True, text=True)

    def test_rewrites_once_and_logs(self):
        with tempfile.TemporaryDirectory() as t:
            c = Path(t)
            (c / 'cron/crontabs').mkdir(parents=True)
            tab = c / 'cron/crontabs/root'
            tab.write_text(self.OLD)
            self.assertEqual(self.run_migration(c).returncode, 0)
            new = tab.read_text()
            self.assertNotIn('/mnt/bin/busybox', new)
            self.assertEqual(new, self.OLD.replace('/mnt/bin/busybox', '/bin/busybox'))   # nothing else touched
            log = (c / 'migrations.log').read_text().splitlines()
            self.assertEqual(len(log), 1)
            self.assertIn('2 run-parts line(s)', log[0])
            self.run_migration(c)                                                        # idempotent
            self.assertEqual(tab.read_text(), new)
            self.assertEqual(len((c / 'migrations.log').read_text().splitlines()), 1)

    def test_nothing_to_do(self):
        with tempfile.TemporaryDirectory() as t:
            c = Path(t)
            self.assertEqual(self.run_migration(c).returncode, 0)                        # no crontab at all
            (c / 'cron/crontabs').mkdir(parents=True)
            good = self.OLD.replace('/mnt/bin/busybox', '/bin/busybox')
            (c / 'cron/crontabs/root').write_text(good)
            self.assertEqual(self.run_migration(c).returncode, 0)
            self.assertEqual((c / 'cron/crontabs/root').read_text(), good)
            self.assertFalse((c / 'migrations.log').exists())
            self.assertEqual(self.run_migration(Path('/nonexistent-dir-sdbb')).returncode, 0)

    def test_wired_in_autorun(self):
        a = (ROOT / 'v3/autorun-linux66.sh').read_text(encoding='utf-8')
        self.assertIn('sh /mnt/scripts/migrate-sd-busybox-crontab.sh </dev/null', a)
        self.assertLess(a.index('migrate-sd-busybox-crontab.sh </dev/null'), a.index('. /mnt/scripts/service-switch.sh'))


class SdPackage(unittest.TestCase):
    def test_only_bin_busybox_has_the_uclibc_interpreter(self):
        """The SD package is the tree of build-stack plus a few files (build-release.sh): nothing in the repository that can end
        up in it may need the uClibc loader, except bin/busybox (the stock firmware's helper, kept in the package)."""
        found = []
        for p in ROOT.rglob('*'):
            rel = p.relative_to(ROOT)
            if not p.is_file() or set(rel.parts) & {'.git', 'node_modules'}:
                continue
            try:
                with open(p, 'rb') as fh:
                    if fh.read(4) != b'\x7fELF':
                        continue
                    if b'ld-uClibc' in fh.read():
                        found.append(rel.as_posix())
            except OSError:
                continue
        self.assertEqual([f for f in found if f != 'bin/busybox'], [])
        rel = (ROOT / 'v3/build-release.sh').read_text(encoding='utf-8')
        self.assertIn('cp -r "$S/tree/." "$C/"', rel)                                     # bin/busybox stays in the SD package
        for gone in ('$C/bin/busybox',):
            self.assertNotIn('rm -f "' + gone, rel)
        stack = (ROOT / 'v3/build-stack.sh').read_text(encoding='utf-8')
        self.assertIn('-p "bin/busybox s 777 0 0 /bin/busybox"', stack)                  # flash: the link, not the uClibc file


if __name__ == '__main__':
    unittest.main()
