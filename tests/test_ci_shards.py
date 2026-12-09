"""[ci-shard] The Python regressions of the GitHub CI run in shards: every test module in exactly one of them."""
import glob
import json
import os
import re
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import ci_shard  # noqa: E402


def text(p):
    with open(os.path.join(ROOT, p), encoding='utf-8', newline='') as f:
        return f.read()


def job(ci, name):
    m = re.search(r'(?ms)^  %s:\n(.*?)(?=^  [\w-]+:\n|\Z)' % re.escape(name), ci)
    assert m, name
    return m.group(1)


class Cover(unittest.TestCase):
    def test_every_module_in_exactly_one_shard(self):
        mods = sorted(os.path.basename(f)[:-3] for f in glob.glob(os.path.join(HERE, 'test_*.py')))
        self.assertGreater(len(mods), 100)
        self.assertIn('test_ci_shards', mods)
        for n in (1, 2, 3, 4):
            parts, load = ci_shard.shards(n)
            self.assertEqual(len(parts), n)
            flat = [m for p in parts for m in p]
            self.assertEqual(sorted(flat), mods, n)
            self.assertEqual(len(flat), len(set(flat)), n)
            if n > 1:
                self.assertTrue(all(parts), n)

    def test_deterministic(self):
        for n in (2, 3, 4):
            self.assertEqual(ci_shard.shards(n), ci_shard.shards(n))
        a = ci_shard.shards(4, ['test_b', 'test_a', 'test_c'])
        b = ci_shard.shards(4, ['test_c', 'test_a', 'test_b'])
        self.assertEqual(a, b)

    def test_unknown_module_goes_to_the_lightest_shard(self):
        d = ci_shard.durations()
        self.assertTrue(d)
        known = sorted(d)[:6]
        parts, load = ci_shard.shards(3, known + ['test_zz_new_module'])
        new = [i for i, p in enumerate(parts) if 'test_zz_new_module' in p]
        self.assertEqual(len(new), 1)
        w = ci_shard.weights(known + ['test_zz_new_module'])
        without = [sum(w[m] for m in p if m != 'test_zz_new_module') for p in parts]
        self.assertEqual(without[new[0]], min(without))

    def test_balanced(self):
        parts, load = ci_shard.shards(4)
        self.assertLess(max(load) - min(load), 0.1 * max(load) + 30, load)

    def test_durations_file(self):
        with open(os.path.join(HERE, 'ci-durations.json'), encoding='utf-8') as f:
            d = json.load(f)
        mods = set(ci_shard.modules())
        stale = sorted(k for k in d if not k.startswith('_') and k not in mods)
        self.assertEqual(stale, [], 'modules gone from tests/: drop them from ci-durations.json')

    def test_cli(self):
        r = subprocess.run([sys.executable, os.path.join(HERE, 'ci_shard.py'), 'check', '4'], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        seen = []
        for i in range(1, 5):
            r = subprocess.run([sys.executable, os.path.join(HERE, 'ci_shard.py'), 'list', str(i), '4'], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            seen += r.stdout.split()
        self.assertEqual(sorted(seen), ci_shard.modules())
        r = subprocess.run([sys.executable, os.path.join(HERE, 'ci_shard.py'), 'list', '5', '4'], capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)


class Workflow(unittest.TestCase):
    def setUp(self):
        self.ci = text('.github/workflows/ci.yml')

    def test_matrix_uses_the_script(self):
        j = job(self.ci, 'host-tests-shard')
        self.assertRegex(j, r'(?m)^    strategy:\n      fail-fast: false\n')
        m = re.search(r'shard: \[([\d, ]+)\]', j)
        shards = [int(x) for x in m.group(1).split(',')]
        n = len(shards)
        self.assertEqual(shards, list(range(1, n + 1)))
        self.assertIn('python3 tests/ci_shard.py check %d' % n, j)
        self.assertIn('python3 tests/ci_shard.py run ${{ matrix.shard }} %d' % n, j)
        self.assertIn('/%d' % n, re.search(r'name: (.*)', j).group(1))
        self.assertRegex(j, r'(?m)^    timeout-minutes: \d+$')
        self.assertIn('::error title=unittest', j)
        self.assertIn('did not run', j)
        self.assertNotIn('unittest discover', self.ci)

    def test_extra_steps_in_exactly_one_job(self):
        extra = job(self.ci, 'host-tests-extra')
        shard = job(self.ci, 'host-tests-shard')
        code = '\n'.join(l for l in self.ci.splitlines() if not l.lstrip().startswith('#'))
        for s in ('tests.test_privdrop', 'sh v3/musl/build-musl.sh', 'tests.test_harden', 'tests.test_httpfront_qemu',
                  'node --test', 'arm-linux-gnueabi-gcc -Os'):
            self.assertIn(s, extra, s)
            self.assertNotIn(s, shard, s)
            self.assertEqual(code.count(s), 1, s)
        self.assertRegex(extra, r'(?m)^    timeout-minutes: \d+$')

    def test_aggregate_job_keeps_the_check_name(self):
        j = job(self.ci, 'host-tests')
        self.assertIn('name: Host regression tests', j)
        self.assertIn('needs: [host-tests-shard, host-tests-extra]', j)
        self.assertIn('always()', j)
        self.assertIn('= success', j)

    def test_actions_pinned_in_the_new_jobs(self):
        for name in ('host-tests-shard', 'host-tests-extra', 'host-tests'):
            for ref in re.findall(r'uses:\s*(\S+)', job(self.ci, name)):
                self.assertRegex(ref, r'^[\w.-]+/[\w./-]+@[0-9a-f]{40}$', name)

    def test_release_waits_for_the_workflow_conclusion(self):
        k = text('.github/workflows/build-kernel-linux66.yml')
        self.assertIn('workflows/ci.yml/runs', k)

    def test_lf_endings(self):
        for p in ('tests/ci_shard.py', 'tests/ci-durations.json', 'tests/test_ci_shards.py', '.github/workflows/ci.yml'):
            with open(os.path.join(ROOT, p), 'rb') as f:
                self.assertNotIn(b'\r', f.read(), p)


if __name__ == '__main__':
    unittest.main()
