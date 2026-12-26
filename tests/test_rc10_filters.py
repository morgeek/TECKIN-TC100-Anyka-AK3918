"""[rc10-review] character filters of the rc9 additions: `tr -cd` reads "x-y" as a range, so ",-_" (named motion zones)
and "+-°" (OSD note by MQTT) let ; < > \\ ` through. Each filter is taken from its file and run on hostile input."""
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SH = ['busybox', 'ash'] if shutil.which('busybox') else ['/bin/sh']
HOSTILE = 'a`$(id);<x>\\y"z\'q|&*'


def tr_line(path, marker):
    for line in (ROOT / path).read_text(encoding='utf-8').splitlines():
        if marker in line and 'tr -cd' in line:
            return re.search(r"tr -cd '([^']*)'", line).group(1)
    raise AssertionError('no tr filter for %s in %s' % (marker, path))


def run_tr(chars, text):
    return subprocess.run(SH + ['-c', 'printf "%s" "$1" | tr -cd "$2"', 'x', text, chars], capture_output=True).stdout


class Filters(unittest.TestCase):
    def test_named_zones(self):
        f = tr_line('scripts/action.d/detection.sh', 'F_motion_zone_1')
        self.assertEqual(run_tr(f, HOSTILE + 'door:10,20,60,90_x-y'), b'aidxyzqdoor:10,20,60,90_x-y')

    def test_osd_note(self):
        f = tr_line('scripts/mqtt.d/commands.sh', '_on_txt=')
        out = run_tr(f, HOSTILE + ' 21.5°C 50%-ok/1:2+3')
        self.assertEqual(out.decode('utf-8'), 'aidxyzq 21.5°C 50%-ok/1:2+3')

    def test_no_other_accidental_range(self):
        """every tr filter: a '-' between two characters of different kinds is a range nobody meant"""
        bad = []
        for p in list(ROOT.glob('scripts/**/*.sh')) + list(ROOT.glob('www/cgi-bin/*.cgi')) + list(ROOT.glob('controlscripts/*')):
            for chars in re.findall(r"tr -c?d '([^']+)'", p.read_text(encoding='utf-8', errors='replace')):
                for m in re.finditer(r'(?<!\\)(.)-(.)', chars):
                    a, b = m.group(1), m.group(2)
                    if m.start() == 0 or a == '\\' or (a.isdigit() and b.isdigit()) or (a.islower() and b.islower()) \
                            or (a.isupper() and b.isupper()) or re.match(r'\\[0-7]', chars[m.start() - 3:m.start() + 1] or ''):
                        continue
                    if re.search(r'\\[0-7]{3}-\\[0-7]{3}', chars):
                        continue
                    bad.append((p.name, chars))
        self.assertEqual(bad, [])


if __name__ == '__main__':
    unittest.main()
