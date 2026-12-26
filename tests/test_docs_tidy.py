"""The documentation stays navigable: every relative link resolves, and the work list and the test queue stay short enough to read."""
import os
import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PORT = ROOT / 'docs/linux-port'


class Docs(unittest.TestCase):
    def test_relative_links_resolve(self):
        out = subprocess.run(['git', 'ls-files', '*.md'], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()
        broken = []
        for f in out:
            for u in re.findall(r'\]\(([^)\s#]+)(?:#[^)\s]*)?\)', (ROOT / f).read_text(encoding='utf-8')):
                if not re.match(r'[a-z]+:|/', u) and not os.path.exists(ROOT / Path(f).parent / u):
                    broken.append('%s -> %s' % (f, u))
        self.assertEqual(broken, [])

    def test_work_list_is_one_page(self):
        """replace what is out of date, do not pile hand-offs on top (AGENTS.md, Open items)"""
        self.assertLess(len((PORT / 'a-faire-implementeur.md').read_text(encoding='utf-8').splitlines()), 120)

    def test_every_open_entry_is_in_the_table_once(self):
        s = (PORT / 'test-queue.md').read_text(encoding='utf-8')
        entries = [l.split()[1] for l in s.splitlines() if l.startswith('### ')]
        table = re.findall(r'^\| `([A-Z0-9.-]+)` \|', s, re.M)
        self.assertEqual(sorted(entries), sorted(table))


if __name__ == '__main__':
    unittest.main()
