#!/usr/bin/env python3
"""[ci-shard] Split the Python regressions (tests/test_*.py) into N shards for the GitHub CI matrix.

    python3 tests/ci_shard.py list  I N     # the modules of shard I (1..N), one per line
    python3 tests/ci_shard.py run   I N     # run them: python3 -m unittest -v <modules>  (as `discover -s tests` would)
    python3 tests/ci_shard.py check N       # every module is in exactly one of the N shards (exit 1 otherwise)
    python3 tests/ci_shard.py plan  N       # the layout and the estimated time of each shard

Every test_*.py module of tests/ runs in exactly one shard. Assignment is deterministic: greedy bin packing (heaviest
module first, into the lightest shard, ties to the lowest index) on the durations of tests/ci-durations.json
(seconds per module, measured once in the local-ci Docker image). A module that is not in the file (new, or added since
the last measurement) weighs the median of the known ones, so it still lands on the lightest shard. The file is a rough guide: a stale entry only unbalances the shards.
"""
import glob
import json
import os
import statistics
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DURATIONS = os.path.join(HERE, 'ci-durations.json')


def modules():
    return sorted(os.path.basename(f)[:-3] for f in glob.glob(os.path.join(HERE, 'test_*.py')))


def durations():
    try:
        with open(DURATIONS, encoding='utf-8') as f:
            d = json.load(f)
    except (OSError, ValueError):
        return {}
    return {k: float(v) for k, v in d.items() if not k.startswith('_')}


def weights(mods):
    d = durations()
    known = [d[m] for m in mods if m in d]
    default = statistics.median(known) if known else 1.0
    return {m: d.get(m, default) for m in mods}


def shards(n, mods=None):
    """list of n lists of module names (each sorted)"""
    if n < 1:
        raise ValueError('shard count must be >= 1')
    mods = modules() if mods is None else mods
    w = weights(mods)
    load = [0.0] * n
    out = [[] for _ in range(n)]
    for m in sorted(mods, key=lambda m: (-w[m], m)):
        i = min(range(n), key=lambda k: (load[k], k))
        out[i].append(m)
        load[i] += w[m]
    return [sorted(s) for s in out], load


def check(n, out=sys.stdout):
    mods = modules()
    parts, _ = shards(n, mods)
    flat = [m for p in parts for m in p]
    missing = sorted(set(mods) - set(flat))
    dup = sorted({m for m in flat if flat.count(m) > 1})
    if missing or dup or len(flat) != len(mods) or not mods:
        print('::error title=ci-shard::shards do not cover tests/test_*.py exactly once: missing=%s duplicated=%s' % (missing, dup), file=out)
        return 1
    print('ci-shard: %d modules in %d shards (%s), each exactly once' % (len(mods), n, '/'.join(str(len(p)) for p in parts)), file=out)
    return 0


def main(argv):
    if len(argv) >= 3 and argv[1] == 'check':
        return check(int(argv[2]))
    if len(argv) >= 3 and argv[1] == 'plan':
        n = int(argv[2])
        parts, load = shards(n)
        for i, p in enumerate(parts, 1):
            print('shard %d/%d: %3d modules, ~%5.0f s' % (i, n, len(p), load[i - 1]))
        return 0
    if len(argv) >= 4 and argv[1] in ('list', 'run'):
        i, n = int(argv[2]), int(argv[3])
        if not 1 <= i <= n:
            print('shard index must be 1..N', file=sys.stderr)
            return 2
        if check(n, sys.stderr):
            return 1
        mine = shards(n)[0][i - 1]
        if argv[1] == 'list':
            print('\n'.join(mine))
            return 0
        if not mine:
            print('no module in this shard', file=sys.stderr)
            return 1
        env = dict(os.environ)
        # `discover -s tests` puts tests/ first on sys.path: modules are imported as test_x
        env['PYTHONPATH'] = HERE + (os.pathsep + env['PYTHONPATH'] if env.get('PYTHONPATH') else '')
        return subprocess.call([sys.executable, '-m', 'unittest', '-v'] + mine, cwd=ROOT, env=env)
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv))
