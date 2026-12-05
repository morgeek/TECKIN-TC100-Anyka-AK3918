#!/usr/bin/env python3
"""stock-hook.sh step 3 (implementer list, isp.conf point (2), issue #18): the sensor tuning copied to the card is a
usable file. An empty file on the card does not count as present, empty matches are skipped, the board's known file
(ISP_MD5) wins over another match, and the copy is checked. The block between "# BEGIN isp" and "# END isp" runs with
say / stop / bconf / md5 stubs; /etc and /usr become two temporary directories."""
import hashlib
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOOK = ROOT / 'v3/install/stock-hook.sh'
GOOD = b'tuning of the tested cameras\n' * 100
GOOD_MD5 = hashlib.md5(GOOD).hexdigest()


def block():
    s = HOOK.read_text(encoding='utf-8')
    return s[s.index('# BEGIN isp'):s.index('# END isp')]


class StockHookTuning(unittest.TestCase):
    def run_step(self, files, card=None, known=GOOD_MD5):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            for rel, data in files.items():
                p = d / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(data)
            (d / 'card/config').mkdir(parents=True)
            if card is not None:
                (d / 'card/config/isp_f23_mipi_2lane.conf').write_bytes(card)
            code = block().replace('find /etc /usr', 'find %s/etc %s/usr' % (d, d))
            drv = '''say() { echo "say: $*"; }
stop() { echo "STOP: $*"; exit 1; }
md5() { md5sum | cut -d' ' -f1; }
bconf() { [ "$1" = ISP_MD5 ] && echo "%s"; }
C=%s/card; ISP_GLOB='isp_f23*mipi*.conf'; ISP_NAME=isp_f23_mipi_2lane.conf
%s
echo done
''' % (known, d, code)
            r = subprocess.run(['sh', '-c', drv], capture_output=True, text=True, timeout=30)
            got = d / 'card/config/isp_f23_mipi_2lane.conf'
            return r.stdout, (got.read_bytes() if got.exists() else None)

    def test_the_known_file_wins_over_an_earlier_match(self):
        out, got = self.run_step({'etc/jffs2/isp_f23_mipi2lane.conf': b'other tuning\n',
                                  'usr/local/isp_f23_mipi2lane.conf': GOOD})
        self.assertEqual(got, GOOD, out)
        self.assertIn('sensor tuning copied from', out)
        self.assertIn('md5 ' + GOOD_MD5, out)

    def test_an_empty_match_is_skipped(self):
        out, got = self.run_step({'etc/isp_f23_mipi2lane.conf': b'',
                                  'usr/local/isp_f23_mipi2lane.conf': GOOD})
        self.assertEqual(got, GOOD, out)
        self.assertIn('empty, skipped', out)

    def test_an_empty_file_on_the_card_is_replaced(self):
        out, got = self.run_step({'usr/local/isp_f23_mipi2lane.conf': GOOD}, card=b'')
        self.assertEqual(got, GOOD, out)

    def test_a_file_already_on_the_card_is_kept(self):
        out, got = self.run_step({'usr/local/isp_f23_mipi2lane.conf': GOOD}, card=b'the owner put this one\n')
        self.assertEqual(got, b'the owner put this one\n')
        self.assertNotIn('candidate', out)

    def test_another_board_without_a_known_md5_takes_the_first_non_empty(self):
        out, got = self.run_step({'etc/isp_f23_mipi2lane.conf': b'',
                                  'usr/local/isp_f23_mipi2lane.conf': b'another sensor module\n'}, known='')
        self.assertEqual(got, b'another sensor module\n', out)

    def test_nothing_usable_stops(self):
        out, got = self.run_step({'usr/local/isp_f23_mipi2lane.conf': b''})
        self.assertIn('STOP: the sensor tuning file of the camera', out)
        self.assertNotIn('done', out)

    def test_the_board_profile_has_the_md5(self):
        self.assertIn('ISP_MD5=', (ROOT / 'v3/board/tc100-f23-rtl8188fu.conf').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
