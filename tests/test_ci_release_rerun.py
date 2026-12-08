"""[update-installcard] The "Publish the GitHub release" step of build-kernel-linux66.yml is idempotent: a re-pushed tag
(the history rewrite of 2026-12-08, run 48035338475) whose release already exists publishes nothing and passes, so no
asset is replaced (never the signed tc100-<V>-update.tar). The VERSION / tag check and the wait for a passed CI run
stay in front of it. The step's own script runs here in bash with a stub `gh`."""
import os
import shutil
import subprocess
import tempfile
import textwrap
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WF = os.path.join(ROOT, '.github', 'workflows', 'build-kernel-linux66.yml')
BASH = shutil.which('bash')


def publish_script():
    with open(WF, encoding='utf-8', newline='') as f:
        lines = f.read().split('\n')
    i = next(n for n, l in enumerate(lines) if l.strip().startswith('- name: Publish the GitHub release'))
    j = next(n for n in range(i, len(lines)) if lines[n].strip() == 'run: |')
    ind = len(lines[j]) - len(lines[j].lstrip())
    body = []
    for l in lines[j + 1:]:
        if l.strip() and len(l) - len(l.lstrip()) <= ind:
            break
        body.append(l)
    return textwrap.dedent('\n'.join(body))


@unittest.skipUnless(BASH, 'needs bash')
class PublishStepIsIdempotent(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp()
        t = self.t
        os.makedirs(os.path.join(t, 'bin'))
        os.makedirs(os.path.join(t, 'output', 'release'))
        for f in ('tc100-3.4.0-sd.zip', 'tc100-3.4.0-update.tar'):
            with open(os.path.join(t, 'output', 'release', f), 'w') as fh:
                fh.write('x')
        with open(os.path.join(t, 'VERSION'), 'w') as fh:
            fh.write('3.4.0\n')
        self.log = os.path.join(t, 'gh.log')
        gh = os.path.join(t, 'bin', 'gh')
        with open(gh, 'w', newline='\n') as fh:
            fh.write('#!/bin/sh\necho "gh $*" >> "$GHLOG"\n'
                     'case "$1 $2" in\n'
                     '"api "*) echo "${CI_STATE:-completed success}" ;;\n'
                     '"release view") exit "${VIEW_RC:-1}" ;;\n'
                     'esac\nexit 0\n')
        os.chmod(gh, 0o755)
        with open(os.path.join(t, 'step.sh'), 'w', newline='\n') as fh:
            fh.write(publish_script())

    def tearDown(self):
        shutil.rmtree(self.t, ignore_errors=True)

    def run_step(self, ref='v3.4.0', **env):
        e = dict(os.environ, PATH=os.path.join(self.t, 'bin') + os.pathsep + os.environ['PATH'], GHLOG=self.log,
                 GITHUB_WORKSPACE=self.t, GITHUB_REF_NAME=ref, GITHUB_REPOSITORY='owner/repo', GITHUB_SHA='abc123',
                 GH_TOKEN='x')
        e.update(env)
        r = subprocess.run([BASH, '-e', 'step.sh'], cwd=self.t, capture_output=True, text=True, env=e, timeout=60)
        calls = []
        if os.path.exists(self.log):
            with open(self.log, encoding='utf-8') as fh:
                calls = fh.read().splitlines()
        return r, calls

    def test_existing_release_is_skipped(self):
        r, calls = self.run_step(VIEW_RC='0')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('release v3.4.0 already exists: nothing published', r.stdout)
        self.assertFalse([c for c in calls if c.startswith(('gh release create', 'gh release upload', 'gh release delete'))])
        self.assertFalse(any('--clobber' in c for c in calls))
        self.assertFalse(os.path.exists(os.path.join(self.t, 'output', 'release', 'MD5SUMS.txt')))

    def test_new_release_is_published(self):
        r, calls = self.run_step()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        create = [c for c in calls if c.startswith('gh release create v3.4.0')]
        self.assertEqual(len(create), 1, calls)
        # since R4c (sign-release) the CI publishes the package unsigned; the owner adds the canonical name by signing
        self.assertIn('tc100-3.4.0-update-unsigned.tar', create[0])
        self.assertNotIn('tc100-3.4.0-update.tar', create[0])

    def test_version_check_and_ci_wait_come_first(self):
        r, calls = self.run_step(ref='v3.4.1', VIEW_RC='0')
        self.assertEqual(r.returncode, 1)
        self.assertIn('does not match VERSION', r.stdout)
        self.assertEqual(calls, [])
        r, calls = self.run_step(VIEW_RC='0', CI_STATE='completed failure')
        self.assertEqual(r.returncode, 1)
        self.assertFalse([c for c in calls if c.startswith('gh release')])

    def test_the_check_is_in_the_step(self):
        s = publish_script()
        self.assertLess(s.index('does not match VERSION'), s.index('gh release view'))
        self.assertLess(s.index('no passed CI run'), s.index('gh release view'))
        self.assertLess(s.index('gh release view'), s.index('gh release create'))


if __name__ == '__main__':
    unittest.main()
