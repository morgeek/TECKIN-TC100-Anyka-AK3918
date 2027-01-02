"""[sign-release] R4c of docs/linux-port/a-faire-implementeur.md (owner's request of 2026-12-08): a release is signed with
one command on the owner's machine, and the cameras offer it only once it is signed.

  - scripts/sign-release.sh TAG (sign_update.py release) against a stand-in `gh` and a throw-away key made here:
    happy path (canonical asset uploaded, verifies as on the camera, SHA256SUMS.txt / MD5SUMS.txt updated), run again
    (nothing to do), interrupted run (lists fixed), asset missing, checksum mismatch, key missing, foreign key, gh not
    logged in, a release published before R4c; the private key path and content never appear in any output;
  - the publish step of .github/workflows/build-firmware.yml, run with a stand-in `gh`: the package goes out as
    tc100-<version>-update-unsigned.tar, never under the canonical name, and the checksum lists name the unsigned file.
(update-check.sh with and without the canonical asset: tests/test_update_fetch.py.)
Run: python3 -m unittest tests.test_sign_release -v
"""
from pathlib import Path
import hashlib
import io
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import textwrap
import unittest

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / 'scripts' / 'sign_update.py'
NAMES = ('VERSION', 'stack.sqfs', 'c66.img', 'c66rd.gz', 'MD5SUMS')
CC = shutil.which('cc') or shutil.which('gcc') or shutil.which('clang')
UNIX = os.name == 'posix'

FAKE_GH = r'''#!/usr/bin/env python3
import json, os, shutil, sys
d = os.environ['FAKE_GH']
a = sys.argv[1:]
with open(os.path.join(d, 'log'), 'a') as f:
    f.write(' '.join(a) + '\n')
assets = os.path.join(d, 'assets')
def opt(n):
    return a[a.index(n) + 1]
if a[:2] == ['auth', 'status']:
    if os.path.exists(os.path.join(d, 'noactiveflag')) and '--active' in a:
        sys.stderr.write('unknown flag: --active\n')
        sys.exit(1)
    if os.path.exists(os.path.join(d, 'inactivebad')) and '--active' not in a:
        sys.exit(1)
    sys.exit(1 if os.path.exists(os.path.join(d, 'loggedout')) else 0)
if a[:2] == ['release', 'view']:
    print(json.dumps({'assets': [{'name': n, 'size': os.path.getsize(os.path.join(assets, n))} for n in sorted(os.listdir(assets))]}))
    sys.exit(0)
if a[:2] == ['release', 'download']:
    n = opt('--pattern')
    if not os.path.exists(os.path.join(assets, n)):
        sys.stderr.write('no assets match the file pattern\n')
        sys.exit(1)
    shutil.copy(os.path.join(assets, n), os.path.join(opt('--dir'), n))
    sys.exit(0)
if a[:2] == ['release', 'upload'] and '--clobber' in a:
    shutil.copy(a[3], os.path.join(assets, os.path.basename(a[3])))
    sys.exit(0)
sys.exit(2)
'''


def ci_package(version='3.5.0'):
    files = {'VERSION': (version + '\n').encode(), 'stack.sqfs': b'hsqs' + os.urandom(3000),
             'c66.img': os.urandom(2000), 'c66rd.gz': os.urandom(2000)}
    files['MD5SUMS'] = ''.join('%s  %s\n' % (hashlib.md5(files[n]).hexdigest(), n)
                               for n in ('stack.sqfs', 'c66.img', 'c66rd.gz', 'VERSION')).encode()
    files['SHA256SUMS'] = ''.join('%s  %s\n' % (hashlib.sha256(files[n]).hexdigest(), n) for n in NAMES).encode()
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode='w', format=tarfile.GNU_FORMAT) as t:
        for n in NAMES + ('SHA256SUMS',):
            ti = tarfile.TarInfo(n)
            ti.size, ti.mtime = len(files[n]), 1765000000
            t.addfile(ti, io.BytesIO(files[n]))
    return buf.getvalue()


@unittest.skipUnless(UNIX and CC, 'needs a POSIX host with a C compiler (the signing tool is built from src/sigcheck)')
class SignRelease(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.keys = Path(tempfile.mkdtemp())
        for name in ('owner', 'other'):
            subprocess.run([sys.executable, str(TOOL), 'keygen', str(cls.keys / name)], check=True, capture_output=True)
        cls.kid = cls.key_id('owner')
        cls.secret = (cls.keys / 'owner.key').read_text().strip()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.keys, ignore_errors=True)

    @classmethod
    def key_id(cls, name):
        return (cls.keys / (name + '.pub')).read_text().split()[-1]

    def setUp(self):
        self.t = t = Path(tempfile.mkdtemp())
        for d in ('bin', 'gh/assets', 'pub', 'home', 'mykeys'):
            (t / d).mkdir(parents=True)
        (t / 'bin/gh').write_text(FAKE_GH)
        os.chmod(t / 'bin/gh', 0o755)
        shutil.copy(self.keys / 'owner.pub', t / 'pub' / (self.kid + '.pub'))
        shutil.copy(self.keys / 'owner.key', t / 'mykeys/owner.key')
        self.keypath = str(t / 'mykeys/owner.key')
        self.assets = t / 'gh/assets'
        self.env = dict(os.environ, PATH='%s%s%s' % (t / 'bin', os.pathsep, os.environ.get('PATH', '')), HOME=str(t / 'home'),
                        FAKE_GH=str(t / 'gh'), TC100_UPDATE_KEYS=str(t / 'pub'), TC100_SIGN_KEY=str(t / 'mykeys'))
        self.publish()

    def tearDown(self):
        shutil.rmtree(self.t, ignore_errors=True)

    def publish(self, name='tc100-3.5.0-update-unsigned.tar', version='3.5.0', md5=True):
        """what the CI publishes: the SD zip, the unsigned package and the checksum lists"""
        zipdata, tar = b'PK\x05\x06' + bytes(18), ci_package(version)
        (self.assets / ('tc100-%s-sd.zip' % version)).write_bytes(zipdata)
        (self.assets / name).write_bytes(tar)
        (self.assets / 'SHA256SUMS.txt').write_text('%s  tc100-%s-sd.zip\n%s  %s\n' % (
            hashlib.sha256(zipdata).hexdigest(), version, hashlib.sha256(tar).hexdigest(), name))
        if md5:
            (self.assets / 'MD5SUMS.txt').write_text('%s  tc100-%s-sd.zip\n%s  %s\n' % (
                hashlib.md5(zipdata).hexdigest(), version, hashlib.md5(tar).hexdigest(), name))

    def run_sign(self, *args, wrapper=False, **env):
        e = dict(self.env, **env)
        cmd = (['sh', str(ROOT / 'scripts/sign-release.sh')] if wrapper else [sys.executable, str(TOOL), 'release']) + list(args)
        r = subprocess.run(cmd, capture_output=True, text=True, env=e, timeout=300)
        out = r.stdout + r.stderr
        log = (self.t / 'gh/log').read_text() if (self.t / 'gh/log').exists() else ''
        for where, text in (('output', out), ('gh calls', log)):	# the private key never shows: path, file or content
            self.assertNotIn(self.secret, text, where)
            self.assertNotIn('owner.key', text, where)
            self.assertNotIn(str(self.t / 'mykeys'), text, where)
        return r.returncode, out.strip(), log

    def sums(self, lst):
        return dict(reversed(l.split('  ', 1)) for l in (self.assets / lst).read_text().splitlines())

    def assert_signed_release(self):
        canon = self.assets / 'tc100-3.5.0-update.tar'
        self.assertTrue(canon.exists())
        v = subprocess.run([sys.executable, str(TOOL), 'verify', str(canon), str(self.t / 'pub')], capture_output=True, text=True)
        self.assertEqual(v.returncode, 0, v.stdout + v.stderr)
        self.assertIn('signed ' + self.kid, v.stdout)
        data = canon.read_bytes()
        self.assertEqual(self.sums('SHA256SUMS.txt')['tc100-3.5.0-update.tar'], hashlib.sha256(data).hexdigest())
        self.assertEqual(self.sums('MD5SUMS.txt')['tc100-3.5.0-update.tar'], hashlib.md5(data).hexdigest())

    def publish_f7(self, version='3.5.0'):
        """CI publishes both F6 and F7 A/B unsigned packages with SHA256SUMS.txt and MD5SUMS.txt"""
        self.publish(version=version)
        f7_name = 'tc100-%s-f7-update-unsigned.tar' % version
        f7_tar = ci_package(version)
        (self.assets / f7_name).write_bytes(f7_tar)
        with (self.assets / 'SHA256SUMS.txt').open('a') as f:
            f.write('%s  %s\n' % (hashlib.sha256(f7_tar).hexdigest(), f7_name))
        with (self.assets / 'MD5SUMS.txt').open('a') as f:
            f.write('%s  %s\n' % (hashlib.md5(f7_tar).hexdigest(), f7_name))

    def test_f6_and_f7_both_signed_then_nothing_to_do(self):
        for f in self.assets.iterdir():
            f.unlink()
        self.publish_f7()
        rc, out, log = self.run_sign('v3.5.0', wrapper=True)
        self.assertEqual(rc, 0, out)
        self.assertEqual(out.splitlines()[-1], 'signed, key %s, ready' % self.kid)
        self.assert_signed_release()
        f7_canon = self.assets / 'tc100-3.5.0-f7-update.tar'
        self.assertTrue(f7_canon.exists())
        v = subprocess.run([sys.executable, str(TOOL), 'verify', str(f7_canon), str(self.t / 'pub')], capture_output=True, text=True)
        self.assertEqual(v.returncode, 0, v.stdout + v.stderr)
        self.assertIn('signed ' + self.kid, v.stdout)
        f7_data = f7_canon.read_bytes()
        self.assertEqual(self.sums('SHA256SUMS.txt')['tc100-3.5.0-f7-update.tar'], hashlib.sha256(f7_data).hexdigest())
        self.assertEqual(self.sums('MD5SUMS.txt')['tc100-3.5.0-f7-update.tar'], hashlib.md5(f7_data).hexdigest())
        self.assertIn('tc100-3.5.0-f7-update.tar', log)
        (self.t / 'gh/log').unlink()
        rc, out, log = self.run_sign('v3.5.0')
        self.assertEqual((rc, out), (0, 'already signed, key %s, ready' % self.kid))
        self.assertNotIn('upload', log)

    def test_happy_path_then_nothing_to_do(self):
        unsigned = (self.assets / 'tc100-3.5.0-update-unsigned.tar').read_bytes()
        rc, out, log = self.run_sign('v3.5.0', wrapper=True)
        self.assertEqual(rc, 0, out)
        self.assertEqual(out.splitlines()[-1], 'signed, key %s, ready' % self.kid)
        self.assert_signed_release()
        # the unsigned file and the other lines stay
        self.assertEqual((self.assets / 'tc100-3.5.0-update-unsigned.tar').read_bytes(), unsigned)
        self.assertEqual(self.sums('SHA256SUMS.txt')['tc100-3.5.0-update-unsigned.tar'], hashlib.sha256(unsigned).hexdigest())
        self.assertIn('tc100-3.5.0-sd.zip', self.sums('SHA256SUMS.txt'))
        self.assertRegex(log, r'release upload v3\.5\.0 \S+/tc100-3\.5\.0-update\.tar --repo morgeek/TECKIN-TC100-Anyka-AK3918 --clobber')
        # run again: already signed by the same key, nothing uploaded
        (self.t / 'gh/log').unlink()
        rc, out, log = self.run_sign('v3.5.0')
        self.assertEqual((rc, out), (0, 'already signed, key %s, ready' % self.kid))
        self.assertNotIn('upload', log)
        self.assert_signed_release()

    def test_interrupted_run_fixes_the_lists(self):
        self.assertEqual(self.run_sign('v3.5.0')[0], 0)
        good = (self.assets / 'SHA256SUMS.txt').read_text()
        (self.assets / 'SHA256SUMS.txt').write_text(''.join(l + '\n' for l in good.splitlines() if 'update.tar' not in l))
        rc, out, _ = self.run_sign('v3.5.0')
        self.assertEqual((rc, out), (0, 'already signed, key %s, ready (checksum lists updated)' % self.kid))
        self.assert_signed_release()

    def test_no_md5_list(self):
        (self.assets / 'MD5SUMS.txt').unlink()
        rc, out, _ = self.run_sign('v3.5.0')
        self.assertEqual(rc, 0, out)
        self.assertFalse((self.assets / 'MD5SUMS.txt').exists())

    def test_release_published_before_r4c(self):
        """the CI package under the canonical name, unsigned: it is signed in place"""
        for f in self.assets.iterdir():
            f.unlink()
        self.publish(name='tc100-3.5.0-update.tar')
        rc, out, _ = self.run_sign('v3.5.0')
        self.assertEqual(rc, 0, out)
        self.assert_signed_release()

    def test_other_key_needs_force_damaged_canonical_replaced(self):
        shutil.copy(self.keys / 'other.pub', self.t / 'pub' / (self.key_id('other') + '.pub'))
        shutil.copy(self.keys / 'other.key', self.t / 'other.key')
        rc, out, _ = self.run_sign('v3.5.0', TC100_SIGN_KEY=str(self.t / 'other.key'))
        self.assertEqual((rc, out), (0, 'signed, key %s, ready' % self.key_id('other')))
        # a valid signature of another key of the repository is never replaced silently
        self.assert_refused('already signed by key %s, not by key %s: --force' % (self.key_id('other'), self.kid))
        rc, out, _ = self.run_sign('v3.5.0', '--force')
        self.assertEqual((rc, out), (0, 'signed, key %s, ready' % self.kid))
        self.assert_signed_release()
        # a damaged canonical asset is signed again from the unsigned one
        (self.assets / 'tc100-3.5.0-update.tar').write_bytes(b'garbage')
        rc, out, _ = self.run_sign('v3.5.0')
        self.assertEqual((rc, out), (0, 'signed, key %s, ready' % self.kid))
        self.assert_signed_release()

    def assert_refused(self, want, *args, **env):
        before = sorted((f.name, f.read_bytes()) for f in self.assets.iterdir())
        (self.t / 'gh/log').unlink(missing_ok=True)
        rc, out, log = self.run_sign(*(args or ('v3.5.0',)), **env)
        self.assertNotEqual(rc, 0, out)
        self.assertIn(want, out)
        self.assertNotIn('upload', log)
        self.assertEqual(sorted((f.name, f.read_bytes()) for f in self.assets.iterdir()), before)

    def test_asset_missing(self):
        (self.assets / 'tc100-3.5.0-update-unsigned.tar').unlink()
        self.assert_refused('has no tc100-3.5.0-update-unsigned.tar')

    def test_sums_missing(self):
        (self.assets / 'SHA256SUMS.txt').unlink()
        self.assert_refused('has no SHA256SUMS.txt')

    def test_checksum_mismatch(self):
        p = self.assets / 'tc100-3.5.0-update-unsigned.tar'
        b = bytearray(p.read_bytes())
        b[-1] ^= 1		# changed after the CI wrote SHA256SUMS.txt
        p.write_bytes(bytes(b))
        self.assert_refused('checksum mismatch')

    def test_key_missing(self):
        self.assert_refused('no private key found', TC100_SIGN_KEY=str(self.t / 'nothing-here'))
        env = dict(self.env)
        del env['TC100_SIGN_KEY']		# the default folders of an empty home
        self.env = env
        self.assert_refused('no private key found')

    def test_default_key_folder(self):
        del self.env['TC100_SIGN_KEY']
        (self.t / 'home/.tc100-keys').mkdir()
        shutil.copy(self.keys / 'owner.key', self.t / 'home/.tc100-keys/owner.key')
        rc, out, _ = self.run_sign('v3.5.0')
        self.assertEqual(rc, 0, out)
        self.assertNotIn(str(self.t / 'home'), out)
        self.assert_signed_release()

    def test_key_not_of_the_repository(self):
        os.unlink(self.keypath)
        shutil.copy(self.keys / 'other.key', self.t / 'mykeys/other.key')
        self.assert_refused('no private key matching the public keys of the repository (%s); found: %s'
                            % (self.kid, self.key_id('other')))

    def test_gh_not_logged_in(self):
        (self.t / 'gh/loggedout').write_text('')
        self.assert_refused('gh is not logged in')

    def test_gh_active_account_ignores_expired_inactive(self):
        (self.t / 'gh/inactivebad').write_text('')
        rc, out, _ = self.run_sign('v3.5.0')
        self.assertEqual(rc, 0, out)
        self.assert_signed_release()

    def test_gh_old_cli_without_active_flag_falls_back(self):
        (self.t / 'gh/noactiveflag').write_text('')
        rc, out, _ = self.run_sign('v3.5.0')
        self.assertEqual(rc, 0, out)
        self.assert_signed_release()

    def test_version_mismatch_and_bad_tag(self):
        for f in self.assets.iterdir():
            f.unlink()
        self.publish(version='3.5.0')
        (self.assets / 'tc100-3.5.1-update-unsigned.tar').write_bytes((self.assets / 'tc100-3.5.0-update-unsigned.tar').read_bytes())
        s = (self.assets / 'SHA256SUMS.txt').read_text().replace('3.5.0-update-unsigned', '3.5.1-update-unsigned')
        (self.assets / 'SHA256SUMS.txt').write_text(s)
        self.assert_refused('carries version 3.5.0, not 3.5.1', 'v3.5.1')
        self.assert_refused('not a release tag', '../v3.5.0')


def publish_step():
    """the run: block of the step that publishes the release, dedented"""
    lines = (ROOT / '.github/workflows/build-firmware.yml').read_text(encoding='utf-8').splitlines()
    i = next(n for n, l in enumerate(lines) if l.strip() == '- name: Publish the GitHub release (tags v3*)')
    j = next(n for n in range(i, len(lines)) if lines[n].strip() == 'run: |')
    ind = len(lines[j]) - len(lines[j].lstrip())
    body = []
    for l in lines[j + 1:]:
        if l.strip() and len(l) - len(l.lstrip()) <= ind:
            break
        body.append(l)
    return textwrap.dedent('\n'.join(body)) + '\n'


@unittest.skipUnless(UNIX and shutil.which('bash') and shutil.which('sha256sum') and shutil.which('md5sum'),
                     'needs bash, sha256sum and md5sum')
class PublishStep(unittest.TestCase):
    def setUp(self):
        self.t = t = Path(tempfile.mkdtemp())
        (t / 'bin').mkdir()
        (t / 'output/release').mkdir(parents=True)
        (t / 'v3/install').mkdir(parents=True)
        (t / 'VERSION').write_text('3.5.0\n')
        (t / 'v3/install/RELEASE-NOTES.md').write_text('notes\n')
        # "release view" fails: the release does not exist yet (a re-pushed tag is test_ci_release_rerun.py)
        (t / 'bin/gh').write_text('#!/bin/sh\ncase "$1 $2" in "api "*) echo "completed success" ;; "release view") exit 1 ;;'
                                  ' release*) echo "$*" >> "%s/gh.log" ;; esac\n' % t)
        os.chmod(t / 'bin/gh', 0o755)
        for n in ('tc100-3.5.0-sd.zip', 'tc100-3.5.0-update.tar', 'tc100-3.5.0-f7-update.tar', 'SHA256SUMS.txt', 'sbom.md'):
            (t / 'output/release' / n).write_text(n + '\n')

    def tearDown(self):
        shutil.rmtree(self.t, ignore_errors=True)

    def run_step(self):
        env = dict(os.environ, PATH='%s:%s' % (self.t / 'bin', os.environ['PATH']), GITHUB_REF_NAME='v3.5.0',
                   GITHUB_WORKSPACE=str(self.t), GITHUB_SHA='0123abcd', GITHUB_REPOSITORY='morgeek/TECKIN-TC100-Anyka-AK3918',
                   GH_TOKEN='x')
        return subprocess.run(['bash', '-e', '-c', publish_step()], cwd=self.t, env=env, capture_output=True, text=True, timeout=60)

    def test_unsigned_name_published_canonical_not(self):
        r = self.run_step()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        args = (self.t / 'gh.log').read_text().split()
        self.assertEqual(args[:3], ['release', 'create', 'v3.5.0'])
        for f in ('tc100-3.5.0-update-unsigned.tar', 'tc100-3.5.0-f7-update-unsigned.tar', 'tc100-3.5.0-sd.zip', 'MD5SUMS.txt', 'SHA256SUMS.txt', 'sbom.md'):
            self.assertIn(f, args)
        self.assertNotIn('tc100-3.5.0-update.tar', args)
        self.assertNotIn('tc100-3.5.0-f7-update.tar', args)
        for lst in ('SHA256SUMS.txt', 'MD5SUMS.txt'):
            names = [l.split()[-1] for l in (self.t / 'output/release' / lst).read_text().splitlines()]
            self.assertEqual(sorted(names), ['tc100-3.5.0-f7-update-unsigned.tar', 'tc100-3.5.0-sd.zip', 'tc100-3.5.0-update-unsigned.tar'], lst)

    def test_no_package_no_release(self):
        (self.t / 'output/release/tc100-3.5.0-update.tar').unlink()
        r = self.run_step()
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse((self.t / 'gh.log').exists())


if __name__ == '__main__':
    unittest.main()
