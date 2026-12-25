"""P36-03: false-positive filter of the motion grid (motion.conf MOTION_FILTER*, off by default). The decision logic
(mdf_cfg / mdf_sample in src/tc100rtsp/util.h) is tested with synthetic cell sequences in src/tc100rtsp/test_util.c, run by
test_tc100rtsp.py; here: the defaults, the validation, the settings action and the page wiring.
Run: python3 -m unittest tests/test_p36_03.py
"""
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KEYS = ('MOTION_FILTER', 'MOTION_FILTER_GLOBAL_PCT', 'MOTION_FILTER_MIN_MS', 'MOTION_FILTER_IR_HOLD_S')


def sh(code):
    return subprocess.run(['/bin/sh', '-c', code], capture_output=True, text=True, timeout=30)


def validate(content):
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / 'motion.conf'
        f.write_text(content, encoding='utf-8')
        code = '. %s; tc_validate_candidate motion.conf %s' % (shlex.quote(str(ROOT / 'scripts/config-transaction.sh')), shlex.quote(str(f)))
        return sh(code).returncode


class MotionFilterConfig(unittest.TestCase):
    def test_dist_defaults_off(self):
        conf = (ROOT / 'config/motion.conf.dist').read_text(encoding='utf-8')
        for line in ('MOTION_FILTER=0', 'MOTION_FILTER_GLOBAL_PCT=65', 'MOTION_FILTER_MIN_MS=500', 'MOTION_FILTER_IR_HOLD_S=5'):
            self.assertRegex(conf, r'(?m)^%s$' % line)
        self.assertEqual(sh('. /dev/stdin <<EOF\n%s\nEOF' % conf).returncode, 0)

    def test_transaction_validates_the_four_keys(self):
        base = 'motion_best_shot=0\n'
        self.assertEqual(validate(base + 'MOTION_FILTER=1\nMOTION_FILTER_GLOBAL_PCT=65\nMOTION_FILTER_MIN_MS=500\nMOTION_FILTER_IR_HOLD_S=5\n'), 0)
        for bad in ('MOTION_FILTER=maybe', 'MOTION_FILTER_GLOBAL_PCT=10', 'MOTION_FILTER_GLOBAL_PCT=101', 'MOTION_FILTER_MIN_MS=9000',
                    'MOTION_FILTER_MIN_MS=-1', 'MOTION_FILTER_IR_HOLD_S=61', 'MOTION_FILTER_IR_HOLD_S=x'):
            self.assertNotEqual(validate(base + bad + '\n'), 0, bad)

    def test_tc100_rtsp_reads_the_keys_and_filters_before_the_hit_counter(self):
        c = '\n'.join((ROOT / 'src/tc100rtsp' / f).read_text(encoding='utf-8') for f in ('rtsp_motion.c', 'tc100_rtsp.c'))
        for k in KEYS:
            self.assertIn('"%s"' % k, c)
        self.assertIn('mdf_sample(&md_f, chg, md_watch, md_triggered(chg, md_watch, md_sens), bw_want, tn)', c)
        self.assertIn('CONF "motion.conf"', c)
        u = (ROOT / 'src/tc100rtsp/util.h').read_text(encoding='utf-8')
        self.assertIn('if (!f->on) return trig;', u)
        self.assertIn('mdf_reset(&md_f)', c)
        self.assertIn('int cfg_flag(', c)
        self.assertIn('O_NOFOLLOW', c[c.index('void wfile('):c.index('static void qr_dump(')])


class MotionFilterPage(unittest.TestCase):
    def test_page_fields_and_model(self):
        html = (ROOT / 'www/settings.html').read_text(encoding='utf-8')
        for name in ('motion_filter', 'motion_filter_global_pct', 'motion_filter_min_ms', 'motion_filter_ir_hold_s'):
            self.assertRegex(html, r'<input[^>]*\bname="%s"' % name)
            self.assertIn("setVal('%s', svc.%s)" % (name, name), (ROOT / 'src/webui/index/95-settings-page.js').read_text(encoding='utf-8'))
            self.assertIn("setVal('%s', svc.%s)" % (name, name), (ROOT / 'www/scripts/index.bundle.min.js').read_text(encoding='utf-8'))
            self.assertIn('"%s":' % name, html)  # the help text
        self.assertIn('name="motion_filter_present"', html)
        state = (ROOT / 'scripts/state.d/fullconfig.sh').read_text(encoding='utf-8')
        self.assertIn('"motion_filter":%s,"motion_filter_global_pct":%s,"motion_filter_min_ms":%s,"motion_filter_ir_hold_s":%s', state)
        for k in KEYS:
            self.assertIn(k, state)
        exch = (ROOT / 'www/cgi-bin/config_exchange.cgi').read_text(encoding='utf-8')
        for k in KEYS:
            self.assertIn('"%s"' % k, exch)

    def test_action_writes_motion_conf_only(self):
        a = (ROOT / 'scripts/action.d/detection.sh').read_text(encoding='utf-8')
        self.assertIn('F_motion_filter_present', a)
        for k in KEYS:
            self.assertRegex(a, r'rewrite_config /mnt/config/motion\.conf %s ' % k)
        self.assertEqual(sh('sh -n %s' % shlex.quote(str(ROOT / 'scripts/action.d/detection.sh'))).returncode, 0)

    def test_dictionaries(self):
        for opt in ('--missing', '--unused', '--check'):
            r = subprocess.run(['python3', '-I', str(ROOT / 'src/webui/i18n-strings.py'), opt], capture_output=True, text=True)
            self.assertEqual((r.returncode, r.stdout, r.stderr), (0, '', ''), opt)
        for code in ('fr', 'es', 'de', 'pt', 'zh'):
            d = (ROOT / ('www/i18n/%s.js' % code)).read_text(encoding='utf-8')
            self.assertIn('Ignore false alarms (light changes, IR switch, brief flickers)', d)
            self.assertIn('Seconds during which motion is ignored after the camera switches between day and night mode.', d)

    def test_assets_stamped(self):
        self.assertEqual(sh('sh %s --check' % shlex.quote(str(ROOT / 'src/webui/stamp-assets.sh'))).returncode, 0)
        self.assertEqual(sh('sh %s --check' % shlex.quote(str(ROOT / 'src/webui/build-index.sh'))).returncode, 0)


if __name__ == '__main__':
    unittest.main()
