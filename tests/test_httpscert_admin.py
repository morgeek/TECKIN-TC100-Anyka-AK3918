"""P36-01: www/cgi-bin/httpscert_admin.cgi (status, install, revert) with a fake tc100-httpsd, and with the real binary
when HTTPSD_BIN and openssl are there. The key never reaches the answer, a refusal leaves the certificate in place,
the files are 0600, and the settings pages, secret list and factory reset know the new files."""
import json
import os
import random
import re
import shutil
import stat
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SH = ['busybox', 'ash'] if shutil.which('busybox') else ['sh']
CGI = str(ROOT / 'www/cgi-bin/httpscert_admin.cgi')
KEY_MARK = 'S3CR3TKEYMATERIALDONOTLEAK'
BUNDLE = ('-----BEGIN CERTIFICATE-----\nMIIBAAAA\n-----END CERTIFICATE-----\n'
          f'-----BEGIN PRIVATE KEY-----\n{KEY_MARK}\n-----END PRIVATE KEY-----\n')
FACTS = ('ok=1\nsubject=CN=cam.example.org\nissuer=CN=Test CA\nnot_before=2026-01-01T00:00:00Z\n'
         'not_after=2027-01-01T00:00:00Z\nsha256=AA:BB\nself_signed=0\nkey=EC P-256\nchain=2\ndays_left=%s\nexpired=0\n')

FAKE = r'''#!/bin/sh
case "$1" in
  --cert-info) cat "$FAKE_INFO" ;;
  --install-cert) cat > "$FAKE_STDIN"; echo "$@" > "$FAKE_ARGS"; cat "$FAKE_OUT"; exit "${FAKE_RC:-0}" ;;
esac
'''


PERSIST = r'''#!/bin/sh
case "$1" in
  size) cat "$FAKE_SIZE" ;;
  flush) echo flush >> "$FAKE_PLOG"; exit "${FAKE_FLUSH_RC:-0}" ;;
esac
'''


def csrf_token():
    p = Path('/tmp/csrf_token')
    t = p.read_text().strip() if p.exists() else ''
    if not t or re.search(r'[^0-9a-fA-F]', t):
        t = 'abc123def4567890abc123def4567890'
        try:
            p.write_text(t)
        except OSError:
            return None
    return t


class CgiBase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='httpscert-cgi-'))
        self.cfg = self.tmp / 'cfg'
        self.cfg.mkdir()
        self.fake = self.tmp / 'fake-httpsd'
        self.fake.write_text(FAKE)
        self.fake.chmod(0o755)
        self.svc = self.tmp / 'https-server'
        self.svc.write_text(f'echo "$@" >> "{self.tmp}/svc.log"\n')
        (self.tmp / 'info').write_text(FACTS % 400)
        (self.tmp / 'out').write_text(FACTS % 400)
        self.persist = self.tmp / 'cfg-persist'
        self.persist.write_text(PERSIST)
        (self.tmp / 'psize').write_text('12000 36000\n')
        (self.tmp / 'psig').write_text('x')
        self.token = csrf_token()
        if self.token is None:
            self.skipTest('/tmp/csrf_token not writable')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def call(self, method='GET', query='', body='', csrf=True, binary=None, cl=None, extra=None, shell=None):
        env = dict(os.environ, REQUEST_METHOD=method, QUERY_STRING=query, CONTENT_LENGTH=str(len(body) if cl is None else cl),
                   REMOTE_ADDR='10.%d.%d.%d' % (random.randint(1, 250), random.randint(1, 250), random.randint(1, 250)),
                   HTTPSD_BIN=str(binary or self.fake), HTTPSD_CERTDIR=str(self.cfg), HTTPSD_SERVICE=str(self.svc),
                   CFG_PERSIST_SH=str(self.tmp / 'none'), CFG_PERSIST_SIG=str(self.tmp / 'psig'),
                   FAKE_SIZE=str(self.tmp / 'psize'), FAKE_PLOG=str(self.tmp / 'plog'),
                   HTTPSD_STATE=str(self.tmp / 'state'), HTTPSD_LOCK=str(self.tmp / 'lock'), FAKE_INFO=str(self.tmp / 'info'), FAKE_OUT=str(self.tmp / 'out'),
                   FAKE_STDIN=str(self.tmp / 'stdin'), FAKE_ARGS=str(self.tmp / 'args'))
        if csrf:
            env['HTTP_X_CSRF_TOKEN'] = self.token
        env.update(extra or {})
        r = subprocess.run((shell or SH) + [CGI], input=body.encode(), capture_output=True, env=env, timeout=60)
        out = r.stdout.decode(errors='replace')
        head, _, payload = out.replace('\r\n', '\n').partition('\n\n')
        self.assertNotIn(KEY_MARK, out + r.stderr.decode(errors='replace'))
        try:
            return head, json.loads(payload.strip().splitlines()[-1])
        except (ValueError, IndexError):
            self.fail('no JSON answer: ' + out + r.stderr.decode(errors='replace'))

    def wait_svc(self, want=True):
        for _ in range(60):
            if (self.tmp / 'svc.log').exists() == want:
                break
            time.sleep(0.1)
        return (self.tmp / 'svc.log').read_text() if (self.tmp / 'svc.log').exists() else ''


class CgiFakeHelper(CgiBase):
    def test_status_own_and_custom(self):
        h, d = self.call()
        self.assertEqual((d['ok'], d['custom'], d['cert']), (True, 0, None))
        (self.cfg / 'https-cert.pem').write_text('x')
        h, d = self.call()
        self.assertEqual(d['custom'], 0)
        self.assertEqual(d['cert']['subject'], 'CN=cam.example.org')
        self.assertEqual(d['expiring'], 0)
        (self.cfg / 'https-cert-custom.pem').write_text('x')
        h, d = self.call()
        self.assertEqual((d['custom'], d['cert']['chain'], d['cert']['key'], d['cert']['days_left']), (1, 2, 'EC P-256', 400))
        (self.tmp / 'info').write_text(FACTS % 12)
        self.assertEqual(self.call()[1]['expiring'], 1)

    def test_install_needs_post_and_csrf(self):
        h, d = self.call('GET', 'action=install', BUNDLE)
        self.assertFalse(d['ok'])
        self.assertFalse((self.tmp / 'stdin').exists())
        h, d = self.call('POST', 'action=install', BUNDLE, csrf=False)
        self.assertFalse(d['ok'])
        self.assertIn('403', h)
        self.assertFalse((self.tmp / 'stdin').exists())
        h, d = self.call('GET', 'action=revert')
        self.assertFalse(d['ok'])

    def test_install_ok_passes_body_to_helper_only(self):
        h, d = self.call('POST', 'action=install', BUNDLE)
        self.assertTrue(d['ok'], d)
        self.assertEqual((d['custom'], d['restart']), (1, 1))
        self.assertEqual(d['cert']['subject'], 'CN=cam.example.org')
        self.assertEqual((self.tmp / 'stdin').read_text(), BUNDLE)
        self.assertEqual((self.tmp / 'args').read_text().split(), ['--install-cert', '-', str(self.cfg)])
        self.assertIn('restart', self.wait_svc())
        # no copy of the upload was left anywhere but the helper's own record
        left = [p.name for p in self.tmp.rglob('*') if p.is_file() and KEY_MARK in p.read_text(errors='ignore')]
        self.assertEqual(left, ['stdin'])
        self.assertEqual(list(self.cfg.iterdir()), [])

    def test_refused_leaves_everything(self):
        (self.cfg / 'https-cert-custom.pem').write_text('CURRENT-CERT')
        (self.cfg / 'https-key-custom.pem').write_text('CURRENT-KEY')
        (self.tmp / 'out').write_text('error=KEY_MISMATCH\nmessage=the private key does not match the first certificate\n')
        h, d = self.call('POST', 'action=install', BUNDLE, extra={'FAKE_RC': '3'})
        self.assertEqual((d['ok'], d['code']), (False, 'KEY_MISMATCH'))
        self.assertIn('does not match', d['error'])
        self.assertEqual((self.cfg / 'https-cert-custom.pem').read_text(), 'CURRENT-CERT')
        self.assertEqual((self.cfg / 'https-key-custom.pem').read_text(), 'CURRENT-KEY')
        self.assertEqual(self.wait_svc(False), '')	# no restart

    def test_settings_full_refuses_and_rolls_back(self):
        (self.cfg / 'https-cert-custom.pem').write_text('CURRENT-CERT')
        (self.cfg / 'https-key-custom.pem').write_text('CURRENT-KEY')
        (self.tmp / 'psize').write_text('36500 36000\n')
        # the fake helper writes nothing: make it install like the real one
        self.fake.write_text(FAKE.replace('cat "$FAKE_OUT"; exit', 'echo NEW > "$HTTPSD_CERTDIR/https-cert-custom.pem"; echo NEWK > "$HTTPSD_CERTDIR/https-key-custom.pem"; cat "$FAKE_OUT"; exit'))
        h, d = self.call('POST', 'action=install', BUNDLE, extra={'CFG_PERSIST_SH': str(self.persist)})
        self.assertEqual((d['ok'], d['code']), (False, 'SETTINGS_NOT_SAVED'))
        self.assertIn('36500', d['error'])
        self.assertEqual((self.cfg / 'https-cert-custom.pem').read_text(), 'CURRENT-CERT')
        self.assertEqual((self.cfg / 'https-key-custom.pem').read_text(), 'CURRENT-KEY')
        self.assertEqual(sorted(p.name for p in self.cfg.iterdir()), ['https-cert-custom.pem', 'https-key-custom.pem'])
        self.assertFalse((self.tmp / 'plog').exists())
        self.assertEqual(self.wait_svc(False), '')
        # without a previous pair the rollback leaves nothing
        for p in list(self.cfg.iterdir()):
            p.unlink()
        h, d = self.call('POST', 'action=install', BUNDLE, extra={'CFG_PERSIST_SH': str(self.persist)})
        self.assertFalse(d['ok'])
        self.assertEqual(list(self.cfg.iterdir()), [])

    def test_flush_failure_rolls_back_and_success_flushes(self):
        self.fake.write_text(FAKE.replace('cat "$FAKE_OUT"; exit', 'echo NEW > "$HTTPSD_CERTDIR/https-cert-custom.pem"; echo NEWK > "$HTTPSD_CERTDIR/https-key-custom.pem"; cat "$FAKE_OUT"; exit'))
        h, d = self.call('POST', 'action=install', BUNDLE, extra={'CFG_PERSIST_SH': str(self.persist), 'FAKE_FLUSH_RC': '2'})
        self.assertEqual((d['ok'], d['code']), (False, 'SETTINGS_NOT_SAVED'))
        self.assertEqual(list(self.cfg.iterdir()), [])
        h, d = self.call('POST', 'action=install', BUNDLE, extra={'CFG_PERSIST_SH': str(self.persist)})
        self.assertTrue(d['ok'], d)
        self.assertEqual((self.tmp / 'plog').read_text().split().count('flush'), 2)
        self.assertEqual((self.cfg / 'https-key-custom.pem').read_text(), 'NEWK\n')
        # revert is saved too; a failed save is reported but the revert stays
        h, d = self.call('POST', 'action=revert', extra={'CFG_PERSIST_SH': str(self.persist), 'FAKE_FLUSH_RC': '2'})
        self.assertEqual((d['ok'], d['warn']), (True, 'SETTINGS_NOT_SAVED'))
        self.assertEqual(list(self.cfg.iterdir()), [])

    def test_backup_failure_refuses_before_touching_the_pair(self):
        (self.cfg / 'https-cert-custom.pem').write_text('CURRENT-CERT')
        (self.cfg / 'https-key-custom.pem').write_text('CURRENT-KEY')
        bindir = self.tmp / 'bin'
        bindir.mkdir()
        (bindir / 'cp').write_text('#!/bin/sh\nexit 1\n')
        (bindir / 'cp').chmod(0o755)
        for action, body in (('install', BUNDLE), ('revert', '')):
            # a PATH stub of cp is bypassed by a busybox ash built with FEATURE_SH_STANDALONE (applets run in-process),
            # so this case runs the CGI under the system sh
            h, d = self.call('POST', 'action=' + action, body, extra={'PATH': f'{bindir}:{os.environ["PATH"]}'}, shell=['sh'])
            self.assertEqual((d['ok'], d['code']), (False, 'WRITE_FAILED'))
        self.assertEqual((self.cfg / 'https-cert-custom.pem').read_text(), 'CURRENT-CERT')
        self.assertEqual((self.cfg / 'https-key-custom.pem').read_text(), 'CURRENT-KEY')
        self.assertFalse((self.tmp / 'stdin').exists())

    def test_busy_lock_and_stale_lock(self):
        lock = self.tmp / 'lock'
        lock.mkdir()
        (lock / 'pid').write_text('999999')	# a dead process: taken over
        self.assertTrue(self.call('POST', 'action=revert')[1]['ok'])
        self.assertFalse(lock.exists())

    def test_status_reports_what_the_daemon_serves(self):
        (self.cfg / 'https-cert-custom.pem').write_text('x')
        self.assertEqual(self.call()[1]['fallback'], '')
        (self.tmp / 'state').write_text('state=own\nreason=MISMATCH\n')
        d = self.call()[1]
        self.assertEqual((d['custom'], d['fallback']), (1, 'MISMATCH'))
        (self.tmp / 'state').write_text('state=custom\nreason=OK\n')
        self.assertEqual(self.call()[1]['fallback'], '')
        (self.tmp / 'info').write_text((FACTS % -3).replace('expired=0', 'expired=1'))
        self.assertEqual(self.call()[1]['fallback'], 'EXPIRED')

    def test_limits(self):
        h, d = self.call('POST', 'action=install', BUNDLE, cl=40000)
        self.assertEqual(d['code'], 'TOO_LARGE')
        h, d = self.call('POST', 'action=install', '', cl=0)
        self.assertEqual(d['code'], 'EMPTY')
        self.assertFalse((self.tmp / 'stdin').exists())

    def test_revert(self):
        for n in ('https-cert-custom.pem', 'https-key-custom.pem'):
            (self.cfg / n).write_text('x')
        (self.cfg / 'https-cert.pem').write_text('OWN')
        h, d = self.call('POST', 'action=revert')
        self.assertEqual((d['ok'], d['custom']), (True, 0))
        self.assertEqual(sorted(p.name for p in self.cfg.iterdir()), ['https-cert.pem'])
        self.assertIn('restart', self.wait_svc())
        # nothing imported: still fine
        self.assertTrue(self.call('POST', 'action=revert')[1]['ok'])

    def test_unknown_action(self):
        self.assertFalse(self.call('POST', 'action=bogus')[1]['ok'])


class CgiRealHelper(CgiBase):
    @unittest.skipUnless(os.environ.get('HTTPSD_BIN') and shutil.which('openssl'), 'HTTPSD_BIN or openssl not provided')
    def test_end_to_end(self):
        bin_ = os.environ['HTTPSD_BIN']
        key, crt = self.tmp / 'k.pem', self.tmp / 'c.pem'
        subprocess.run(['openssl', 'req', '-x509', '-newkey', 'ec', '-pkeyopt', 'ec_paramgen_curve:P-256', '-nodes', '-keyout', str(key),
                        '-out', str(crt), '-days', '90', '-subj', '/CN=camtest', '-addext', 'extendedKeyUsage=serverAuth',
                        '-addext', 'keyUsage=digitalSignature'], check=True, capture_output=True)
        keytext = key.read_text()
        body = crt.read_text() + keytext
        self.assertTrue(len(body) < 32768)
        h, d = self.call('POST', 'action=install', body, binary=bin_)
        self.assertTrue(d['ok'], d)
        self.assertEqual(d['cert']['subject'], 'CN=camtest')
        for line in keytext.splitlines()[1:-1]:
            self.assertNotIn(line, json.dumps(d))
        k = self.cfg / 'https-key-custom.pem'
        self.assertEqual(stat.S_IMODE(k.stat().st_mode), 0o600)
        self.assertEqual(sorted(p.name for p in self.cfg.iterdir()), ['https-cert-custom.pem', 'https-key-custom.pem'])
        h, d = self.call(binary=bin_)
        self.assertEqual((d['custom'], d['cert']['subject']), (1, 'CN=camtest'))
        # a refusal (expired / mismatch / garbage) leaves the pair alone
        before = k.read_bytes()
        h, d = self.call('POST', 'action=install', 'not a certificate at all\n', binary=bin_)
        self.assertFalse(d['ok'])
        self.assertEqual(d['code'], 'EMPTY')
        self.assertEqual(k.read_bytes(), before)
        h, d = self.call('POST', 'action=revert', binary=bin_)
        self.assertTrue(d['ok'])
        self.assertEqual(list(self.cfg.iterdir()), [])


class StaticWiring(unittest.TestCase):
    def read(self, p):
        return (ROOT / p).read_text(encoding='utf-8')

    def test_key_is_never_read_or_printed_by_the_cgi(self):
        src = self.read('www/cgi-bin/httpscert_admin.cgi')
        code = '\n'.join(l for l in src.splitlines() if not l.lstrip().startswith('#'))
        self.assertNotRegex(code, r'(cat|head|tail|read|printf|echo)[^\n]*\$CUSTOM_KEY')
        self.assertNotIn('set -x', code)
        self.assertIn('--install-cert - "$CERTDIR"', code)
        self.assertNotIn('mktemp', code)	# no temporary copy of the upload
        self.assertNotRegex(code, r'>\s*["$]?(/tmp|\$T)')

    def test_secret_and_reset_lists(self):
        sm = self.read('scripts/secret-modes.sh')
        line = next(x for x in sm.splitlines() if x.startswith('SECRET_FILES='))
        self.assertIn('https-key-custom.pem', line.split('"')[1].split())
        s = self.read('scripts/action.d/system.sh')
        fr = s[s.index('    factory_reset)'):]
        loop = fr[:fr.index('done')]
        self.assertIn(' https-cert-custom.pem ', loop)
        self.assertIn(' https-key-custom.pem ', loop)

    def test_page_card_and_download(self):
        page = self.read('www/settings.html')
        self.assertIn('id="httpsCertCard"', page)
        self.assertIn('cgi-bin/httpscert_admin.cgi?action=install', page)
        self.assertIn('cgi-bin/httpscert_admin.cgi?action=revert', page)
        # a card of the Security tab, outside the other cards
        self.assertLess(page.index('id="secPolicyCard"'), page.index('id="httpsCertCard"'))
        self.assertLess(page.index('id="httpsCertCard"'), page.index('id="factoryResetCard"'))
        d = subprocess.run(SH + [str(ROOT / 'www/cgi-bin/httpscert.cgi')], capture_output=True,
                           env=dict(os.environ, HTTPS_CERT_FILE='/nonexistent/dir/https-cert.pem'))
        self.assertIn(b'404', d.stdout)

    def test_httpscert_cgi_serves_the_imported_chain(self):
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / 'https-cert.pem').write_text('OWN\n')
            env = dict(os.environ, HTTPS_CERT_FILE=str(Path(td) / 'https-cert.pem'))
            self.assertTrue(subprocess.run(SH + [str(ROOT / 'www/cgi-bin/httpscert.cgi')], capture_output=True, env=env).stdout.endswith(b'OWN\n'))
            (Path(td) / 'https-cert-custom.pem').write_text('CHAIN\n')
            r = subprocess.run(SH + [str(ROOT / 'www/cgi-bin/httpscert.cgi')], capture_output=True, env=env)
            self.assertTrue(r.stdout.endswith(b'CHAIN\n'))
            self.assertNotIn(b'KEY', r.stdout)

    def test_daemon_code_guards(self):
        c = self.read('src/httpsd/tc100_httpsd.c')
        # the generated pair is only written by cert_init after custom_load said no; the import writes other names
        self.assertIn('if (custom_load()) {', c)
        self.assertEqual(c.count('write_atomic(kp, kpem, 0600)'), 1)
        self.assertIn('0600', c[c.index('static int install_pair'):])
        self.assertNotIn('LOG("%s', c[c.index('static int bundle_validate'):c.index('static ssize_t read_input')])


if __name__ == '__main__':
    unittest.main()
