"""P36-01: certificate import of tc100-httpsd against the real binary (--check-cert, --install-cert, --cert-info and the
daemon loading the imported pair). Runs in whep-interop CI next to httpsd_interop.py (HTTPSD_BIN = the host build, Mbed TLS
3.6 and 4.1) and skips without openssl. The certificates and keys are made here, in a temporary folder, and never kept."""
import hashlib
import os
import shutil
import socket
import ssl
import stat
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

BIN = os.environ.get('HTTPSD_BIN')
OPENSSL = shutil.which('openssl')


def free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(('127.0.0.1', 0))
    p = s.getsockname()[1]
    s.close()
    return p


def facts(out):
    d = {}
    for line in out.splitlines():
        k, _, v = line.partition('=')
        d.setdefault(k, []).append(v)
    return d


@unittest.skipUnless(BIN and os.path.exists(BIN) and OPENSSL, 'HTTPSD_BIN or openssl not provided')
class HttpsdCertImportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='httpsd-cert-'))
        self.cfg = self.tmp / 'cfg'
        self.cfg.mkdir()
        self.work = self.tmp / 'work'
        self.work.mkdir()
        self.proc = None

    def tearDown(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            self.proc.wait(timeout=5)
        shutil.rmtree(self.tmp, ignore_errors=True)

    # -- certificates -------------------------------------------------------------------------------------------
    def ossl(self, *args, **kw):
        r = subprocess.run([OPENSSL, *args], capture_output=True, cwd=self.work, **kw)
        self.assertEqual(r.returncode, 0, r.stderr.decode())
        return r

    def make(self, name, kind='rsa', days=365, cn='camtest', eku='serverAuth', ca=None, bits=2048):
        """(cert, key) paths: a self-signed leaf, or signed by `ca` = (cert, key)."""
        key, crt = self.work / f'{name}.key', self.work / f'{name}.crt'
        if kind == 'rsa':
            self.ossl('genpkey', '-algorithm', 'RSA', '-pkeyopt', f'rsa_keygen_bits:{bits}', '-out', str(key))
        else:
            self.ossl('genpkey', '-algorithm', 'EC', '-pkeyopt', f'ec_paramgen_curve:{kind}', '-out', str(key))
        ext = self.work / f'{name}.ext'
        ext.write_text(f'subjectAltName=DNS:{cn}.local,DNS:{cn}\nkeyUsage=digitalSignature\n'
                       + (f'extendedKeyUsage={eku}\n' if eku else '') + 'basicConstraints=CA:FALSE\n')
        csr = self.work / f'{name}.csr'
        self.ossl('req', '-new', '-key', str(key), '-subj', f'/CN={cn}', '-out', str(csr))
        if ca:
            self.ossl('x509', '-req', '-in', str(csr), '-CA', str(ca[0]), '-CAkey', str(ca[1]), '-CAcreateserial',
                      '-days', str(days), '-extfile', str(ext), '-out', str(crt))
        else:
            self.ossl('x509', '-req', '-in', str(csr), '-signkey', str(key), '-days', str(days), '-extfile', str(ext),
                      '-out', str(crt))
        return crt, key

    def make_ca(self, name='ca'):
        key, crt = self.work / f'{name}.key', self.work / f'{name}.crt'
        self.ossl('req', '-x509', '-newkey', 'ec', '-pkeyopt', 'ec_paramgen_curve:P-256', '-nodes', '-keyout', str(key),
                  '-out', str(crt), '-days', '3650', '-subj', '/CN=Test local CA',
                  '-addext', 'basicConstraints=critical,CA:TRUE', '-addext', 'keyUsage=critical,keyCertSign')
        return crt, key

    def make_dated(self, name, start, end):
        """A certificate valid from `start` to `end` (YYYYMMDDHHMMSSZ), made with `openssl ca`."""
        key, crt, csr = self.work / f'{name}.key', self.work / f'{name}.crt', self.work / f'{name}.csr'
        self.ossl('genpkey', '-algorithm', 'EC', '-pkeyopt', 'ec_paramgen_curve:P-256', '-out', str(key))
        self.ossl('req', '-new', '-key', str(key), '-subj', '/CN=camtest', '-out', str(csr))
        (self.work / 'idx').write_text('')
        (self.work / 'serial').write_text('0A1B2C\n')
        (self.work / 'ca.cnf').write_text(
            '[ca]\ndefault_ca=CA\n[CA]\ndatabase=idx\nserial=serial\nnew_certs_dir=.\ndefault_md=sha256\npolicy=pol\n'
            'x509_extensions=ext\n[pol]\ncommonName=supplied\n[ext]\nextendedKeyUsage=serverAuth\nkeyUsage=digitalSignature\nsubjectAltName=DNS:camtest.local\n')
        self.ossl('ca', '-batch', '-config', 'ca.cnf', '-selfsign', '-keyfile', str(key), '-in', str(csr), '-out', str(crt),
                  '-startdate', start, '-enddate', end, '-notext')
        return crt, key

    def bundle(self, crt, key, extra=b''):
        p = self.work / 'bundle.pem'
        p.write_bytes(Path(crt).read_bytes() + extra + b'\n' + Path(key).read_bytes())
        return p

    # -- the helper ---------------------------------------------------------------------------------------------
    def run_helper(self, *args, stdin=None):
        r = subprocess.run([BIN, *args], capture_output=True, input=stdin, timeout=30)
        return r.returncode, r.stdout.decode(), r.stderr.decode()

    def check(self, bundle):
        return self.run_helper('--check-cert', str(bundle))

    def assertRefused(self, bundle, code):
        rc, out, err = self.check(bundle)
        self.assertEqual(rc, 3, out + err)
        self.assertEqual(facts(out).get('error'), [code], out)
        # the private key is never echoed, not even in pieces
        key_body = [l for l in Path(bundle).read_text(errors='replace').splitlines() if l and not l.startswith('-----')]
        for l in key_body[-3:]:
            self.assertNotIn(l, out + err)

    def test_good_pairs(self):
        for kind, bits in (('rsa', 2048), ('rsa', 3072), ('P-256', 0), ('P-384', 0)):
            with self.subTest(kind=kind, bits=bits):
                crt, key = self.make(f'ok-{kind}-{bits}', kind, bits=bits or 2048)
                rc, out, err = self.check(self.bundle(crt, key))
                self.assertEqual(rc, 0, out + err)
                f = facts(out)
                self.assertEqual(f['ok'], ['1'])
                self.assertEqual(f['subject'], ['CN=camtest'])
                self.assertEqual(f['self_signed'], ['1'])
                self.assertEqual(f['chain'], ['1'])
                self.assertEqual(f['key'], [f'RSA {bits}' if kind == 'rsa' else f'EC {kind}'])
                der = ssl.PEM_cert_to_DER_cert(Path(crt).read_text())
                want = ':'.join('%02X' % b for b in hashlib.sha256(der).digest())
                self.assertEqual(f['sha256'], [want])
                self.assertGreater(int(f['days_left'][0]), 300)
                self.assertNotIn('warn', f)
                self.assertNotIn('PRIVATE', out + err)

    def test_stdin_and_chain(self):
        ca = self.make_ca()
        crt, key = self.make('leaf', 'P-256', ca=ca)
        data = Path(crt).read_bytes() + Path(ca[0]).read_bytes() + Path(key).read_bytes()
        rc, out, err = self.run_helper('--check-cert', '-', stdin=data)
        self.assertEqual(rc, 0, out + err)
        f = facts(out)
        self.assertEqual(f['chain'], ['2'])
        self.assertEqual(f['self_signed'], ['0'])
        self.assertEqual(f['issuer'], ['CN=Test local CA'])
        # CONTENT_LENGTH ends the read of a CGI whose stdin stays open
        r = subprocess.run([BIN, '--check-cert', '-'], input=data + b'GARBAGE' * 10, capture_output=True,
                           env=dict(os.environ, CONTENT_LENGTH=str(len(data))), timeout=30)
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_refusals(self):
        crt, key = self.make('a', 'P-256')
        crt2, key2 = self.make('b', 'P-256')
        self.assertRefused(self.bundle(crt, key2), 'KEY_MISMATCH')
        ca = self.make_ca()
        leaf, leafkey = self.make('leaf', 'P-256', ca=ca)
        # the chain in the wrong order: the key matches the second certificate
        p = self.work / 'order.pem'
        p.write_bytes(Path(ca[0]).read_bytes() + Path(leaf).read_bytes() + Path(leafkey).read_bytes())
        self.assertRefused(p, 'LEAF_ORDER')
        exp, expkey = self.make_dated('expired', '20200101000000Z', '20200102000000Z')
        self.assertRefused(self.bundle(exp, expkey), 'EXPIRED')
        noeku, noekukey = self.make('noeku', 'P-256', eku='clientAuth')
        self.assertRefused(self.bundle(noeku, noekukey), 'NOT_FOR_SERVER')
        small, smallkey = self.make('small', 'rsa', bits=1024)
        self.assertRefused(self.bundle(small, smallkey), 'KEY_SIZE')
        # garbage, empty, certificate only, key only, two keys, an encrypted key
        g = self.work / 'garbage.pem'
        g.write_bytes(b'hello, this is not a PEM file\n' * 20)
        self.assertRefused(g, 'EMPTY')
        g.write_bytes(b'')
        self.assertRefused(g, 'EMPTY')
        g.write_bytes(Path(crt).read_bytes())
        self.assertRefused(g, 'NO_KEY')
        g.write_bytes(Path(key).read_bytes())
        self.assertRefused(g, 'NO_CERT')
        g.write_bytes(Path(crt).read_bytes() + Path(key).read_bytes() + Path(key2).read_bytes())
        self.assertRefused(g, 'TWO_KEYS')
        enc = self.work / 'enc.key'
        self.ossl('pkcs8', '-topk8', '-in', str(key), '-out', str(enc), '-passout', 'pass:secret')
        g.write_bytes(Path(crt).read_bytes() + enc.read_bytes())
        self.assertRefused(g, 'ENCRYPTED_KEY')
        g.write_bytes(b'-----BEGIN CERTIFICATE-----\nAAAAAAAA\n-----END CERTIFICATE-----\n' + Path(key).read_bytes())
        self.assertRefused(g, 'CERT_PARSE')
        # a truncated certificate
        g.write_bytes(Path(crt).read_bytes()[:-60] + Path(key).read_bytes())
        self.assertRefused(g, 'BAD_PEM')

    def test_size_and_chain_limits(self):
        crt, key = self.make('c', 'P-256')
        pem = Path(crt).read_bytes()
        # 5 certificates: the limit; 6: refused
        five = self.work / 'five.pem'
        five.write_bytes(pem * 5 + Path(key).read_bytes())
        rc, out, err = self.check(five)
        self.assertEqual(rc, 0, out + err)
        self.assertEqual(facts(out)['chain'], ['5'])
        six = self.work / 'six.pem'
        six.write_bytes(pem * 6 + Path(key).read_bytes())
        self.assertRefused(six, 'TOO_MANY_CERTS')
        big = self.work / 'big.pem'
        big.write_bytes(pem + Path(key).read_bytes() + b'#' * 33000)
        self.assertRefused(big, 'TOO_LARGE')
        # a long text between the blocks counts in the 32 KB
        big.write_bytes(pem + b'x' * 20000 + b'\n' + Path(key).read_bytes())
        rc, out, err = self.check(big)
        self.assertEqual(rc, 0, out + err)

    def test_dates_warnings(self):
        crt, key = self.make('soon', 'P-256', days=10)
        rc, out, err = self.check(self.bundle(crt, key))
        self.assertEqual(rc, 0, out + err)
        self.assertEqual(facts(out)['warn'], ['EXPIRES_SOON'])
        fut, futkey = self.make_dated('future', '20990101000000Z', '21000101000000Z')
        rc, out, err = self.check(self.bundle(fut, futkey))
        self.assertEqual(rc, 0, out + err)
        self.assertIn('NOT_YET_VALID', facts(out)['warn'])

    def test_install_atomic_modes_and_refusal_keeps_current(self):
        crt, key = self.make('one', 'P-256')
        rc, out, err = self.run_helper('--install-cert', str(self.bundle(crt, key)), str(self.cfg))
        self.assertEqual(rc, 0, out + err)
        c, k = self.cfg / 'https-cert-custom.pem', self.cfg / 'https-key-custom.pem'
        self.assertEqual(c.read_text(), Path(crt).read_text())
        self.assertEqual(stat.S_IMODE(k.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(c.stat().st_mode), 0o644)
        self.assertIn('BEGIN', k.read_text())
        self.assertEqual(sorted(p.name for p in self.cfg.iterdir()), ['https-cert-custom.pem', 'https-key-custom.pem'])
        self.assertNotIn('PRIVATE', out + err)
        before = (c.read_bytes(), k.read_bytes())
        # a refused import (mismatch, then garbage) leaves the installed pair as it was, with no temporary file
        crt2, key2 = self.make('two', 'P-256')
        rc, out, err = self.run_helper('--install-cert', str(self.bundle(crt2, key)), str(self.cfg))
        self.assertEqual(rc, 3, out)
        rc, out, err = self.run_helper('--install-cert', '-', str(self.cfg), stdin=b'garbage')
        self.assertEqual(rc, 3, out)
        self.assertEqual((c.read_bytes(), k.read_bytes()), before)
        self.assertEqual(len(list(self.cfg.iterdir())), 2)
        # a new valid import replaces both
        rc, out, err = self.run_helper('--install-cert', str(self.bundle(crt2, key2)), str(self.cfg))
        self.assertEqual(rc, 0, out + err)
        self.assertEqual(c.read_text(), Path(crt2).read_text())
        # a missing folder: write failure, nothing created
        rc, out, err = self.run_helper('--install-cert', str(self.bundle(crt2, key2)), str(self.tmp / 'nope'))
        self.assertEqual(rc, 4, out)
        self.assertEqual(facts(out)['error'], ['WRITE_FAILED'])

    def test_cert_info(self):
        crt, _ = self.make('info', 'P-384')
        rc, out, err = self.run_helper('--cert-info', str(crt))
        self.assertEqual(rc, 0, out + err)
        self.assertEqual(facts(out)['key'], ['EC P-384'])
        rc, out, err = self.run_helper('--cert-info', str(self.work / 'absent.pem'))
        self.assertEqual(rc, 3)
        self.assertEqual(self.run_helper('--bogus')[0], 2)

    # -- the daemon ---------------------------------------------------------------------------------------------
    def start(self, env=None):
        port = free_port()
        self.proc = subprocess.Popen(env=dict(os.environ, TC100_HTTPSD_STATE=str(self.tmp / 'state'), **(env or {})), args=[BIN, '-p', str(port), '-b', str(free_port()), '-c', str(self.cfg), '-H', 'camtest',
                                      '-I', '127.0.0.1', '-n', '0'], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        deadline = time.time() + 10
        while time.time() < deadline:
            try:
                with socket.create_connection(('127.0.0.1', port), timeout=0.5):
                    return port
            except OSError:
                if self.proc.poll() is not None:
                    raise AssertionError('httpsd exited: ' + self.proc.stderr.read().decode())
                time.sleep(0.05)
        raise AssertionError('httpsd did not listen')

    def stop(self):
        self.proc.terminate()
        self.proc.wait(timeout=5)
        err = self.proc.stderr.read().decode()
        self.proc = None
        return err

    def served_der(self, port, cafile):
        ctx = ssl.create_default_context(cafile=str(cafile))
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        with socket.create_connection(('127.0.0.1', port), timeout=5) as raw:
            with ctx.wrap_socket(raw, server_hostname='camtest.local') as s:
                return s.getpeercert(binary_form=True), s.version(), s.cipher()[0]

    def test_daemon_serves_imported_pair_and_never_regenerates(self):
        ca = self.make_ca()
        cases = [('rsa', None, 'RSA'), ('P-256', None, 'P256'), ('P-384', None, 'P384'), ('P-256', ca, 'CA')]
        for kind, signer, tag in cases:
            with self.subTest(tag=tag):
                for p in list(self.cfg.iterdir()):
                    p.unlink()
                crt, key = self.make(f'srv-{tag}', kind, ca=signer)
                rc, out, err = self.run_helper('--install-cert', str(self.bundle(crt, key, Path(ca[0]).read_bytes() if signer else b'')),
                                                 str(self.cfg))
                self.assertEqual(rc, 0, out + err)
                port = self.start()
                der, ver, cipher = self.served_der(port, ca[0] if signer else crt)
                self.assertEqual(der, ssl.PEM_cert_to_DER_cert(Path(crt).read_text()))
                self.assertIn(ver, ('TLSv1.2', 'TLSv1.3'))
                if kind == 'rsa' and ver == 'TLSv1.2':
                    self.assertIn('RSA', cipher)
                log = self.stop()
                self.assertIn('using the imported certificate', log)
                # the camera's own pair is made ready as the fallback (its own files), the imported pair is not touched
                self.assertTrue((self.cfg / 'https-cert.pem').exists())
                self.assertEqual(Path(self.cfg / 'https-cert-custom.pem').read_text()[:27], '-----BEGIN CERTIFICATE-----')
                self.assertEqual((self.cfg / 'https-cert-custom.pem').read_text().count('BEGIN CERTIFICATE'),
                                 2 if signer else 1)

    def test_state_file_and_expiry_recheck(self):
        # valid for a few seconds: installed (valid now), served, then replaced in place by the camera's own pair
        soon = time.strftime('%Y%m%d%H%M%SZ', time.gmtime(time.time() + 6))
        past = time.strftime('%Y%m%d%H%M%SZ', time.gmtime(time.time() - 3600))
        crt, key = self.make_dated('short', past, soon)
        rc, out, err = self.run_helper('--install-cert', str(self.bundle(crt, key)), str(self.cfg))
        self.assertEqual(rc, 0, out + err)
        port = self.start({'TC100_HTTPSD_RECHECK_S': '1'})
        self.assertEqual((self.tmp / 'state').read_text(), 'state=custom\nreason=OK\n')
        der, _, _ = self.served_der(port, crt)
        self.assertEqual(der, ssl.PEM_cert_to_DER_cert(Path(crt).read_text()))
        own = self.cfg / 'https-cert.pem'
        self.assertTrue(own.exists())		# made ready at the start, as the fallback
        time.sleep(9)
        der, _, _ = self.served_der(port, own)
        self.assertEqual(der, ssl.PEM_cert_to_DER_cert(own.read_text()))
        log = self.stop()
        self.assertIn('now serving the camera\'s own certificate', log)
        # the files of the import are still there
        self.assertTrue((self.cfg / 'https-cert-custom.pem').exists())
        # a restart now: the own certificate, reason EXPIRED
        self.start()
        self.assertEqual((self.tmp / 'state').read_text(), 'state=own\nreason=EXPIRED\n')
        self.stop()

    def test_state_file_write_does_not_follow_a_planted_link(self):
        victim = self.tmp / 'victim'
        victim.write_text('PRECIOUS')
        os.chmod(victim, 0o600)
        (self.tmp / 'state.tmp').symlink_to(victim)
        self.start()
        self.stop()
        self.assertEqual(victim.read_text(), 'PRECIOUS')
        self.assertEqual(stat.S_IMODE(victim.stat().st_mode), 0o600)
        self.assertEqual((self.tmp / 'state').read_text(), 'state=own\nreason=NONE\n')
        self.assertFalse((self.tmp / 'state').is_symlink())

    def test_interrupted_install_is_completed_at_start(self):
        old, oldkey = self.make('old', 'P-256')
        new, newkey = self.make('new', 'P-256')
        self.assertEqual(self.run_helper('--install-cert', str(self.bundle(old, oldkey)), str(self.cfg))[0], 0)
        # cut between the renames: the new key in place, the old certificate, the new one still as .new
        shutil.copy(newkey, self.cfg / 'https-key-custom.pem')
        shutil.copy(new, self.cfg / 'https-cert-custom.pem.new')
        port = self.start()
        der, _, _ = self.served_der(port, new)
        self.assertEqual(der, ssl.PEM_cert_to_DER_cert(Path(new).read_text()))
        self.stop()
        self.assertFalse((self.cfg / 'https-cert-custom.pem.new').exists())
        self.assertEqual((self.cfg / 'https-cert-custom.pem').read_text(), Path(new).read_text())

    def test_unsupported_curve_refused(self):
        crt, key = self.make('bp', 'brainpoolP256r1')
        rc, out, err = self.check(self.bundle(crt, key))
        self.assertEqual(rc, 3, out + err)
        self.assertIn(facts(out)['error'][0], ('KEY_TYPE', 'KEY_PARSE'))

    def test_revert_and_unusable_pairs_fall_back_without_touching_the_files(self):
        crt, key = self.make('x', 'P-256')
        rc, out, err = self.run_helper('--install-cert', str(self.bundle(crt, key)), str(self.cfg))
        self.assertEqual(rc, 0, out + err)
        # revert = the two files removed: the daemon makes its own pair
        (self.cfg / 'https-cert-custom.pem').unlink()
        (self.cfg / 'https-key-custom.pem').unlink()
        port = self.start()
        der, _, _ = self.served_der(port, self.cfg / 'https-cert.pem')
        self.assertNotEqual(der, ssl.PEM_cert_to_DER_cert(Path(crt).read_text()))
        self.stop()
        own = (self.cfg / 'https-cert.pem').read_bytes()
        # a mismatched pair, an expired one and a lone key: the own certificate, the imported files left alone
        crt2, key2 = self.make('y', 'P-256')
        exp, expkey = self.make_dated('old', '20200101000000Z', '20200102000000Z')
        for name, (c, k) in {'mismatch': (crt, key2), 'expired': (exp, expkey), 'lone-key': (None, key)}.items():
            with self.subTest(name=name):
                for f in ('https-cert-custom.pem', 'https-key-custom.pem'):
                    (self.cfg / f).unlink(missing_ok=True)
                if c:
                    shutil.copy(c, self.cfg / 'https-cert-custom.pem')
                shutil.copy(k, self.cfg / 'https-key-custom.pem')
                before = [(self.cfg / f).read_bytes() if (self.cfg / f).exists() else None
                          for f in ('https-cert-custom.pem', 'https-key-custom.pem')]
                port = self.start()
                der, _, _ = self.served_der(port, self.cfg / 'https-cert.pem')
                self.assertEqual(der, ssl.PEM_cert_to_DER_cert((self.cfg / 'https-cert.pem').read_text()))
                self.stop()
                after = [(self.cfg / f).read_bytes() if (self.cfg / f).exists() else None
                         for f in ('https-cert-custom.pem', 'https-key-custom.pem')]
                self.assertEqual(before, after)
                self.assertEqual((self.cfg / 'https-cert.pem').read_bytes(), own)


if __name__ == '__main__':
    unittest.main()
