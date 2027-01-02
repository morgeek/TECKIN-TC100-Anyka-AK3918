"""Roadmap 3.5.0 R2 step 4 (docs/linux-port/upgrade-3.5/mbedtls4.md): the base image takes Mbed TLS 4.1 LTS from our own
Buildroot package v3/buildroot/package/mbedtls4, not from Buildroot's mbedtls (3.6).

- version and SHA-256 equal to the host-test pin (.github/ci-pins.sh MBEDTLS4_*), license files hashed;
- the slim configuration hook refuses a name that does not exist (config.py "unset" accepts one silently), checks that
  the unset names are off and that what the three programs need is on; it runs for real when a 4.1 source tree is
  given (TC100_MBEDTLS4_SRC, tests/docker), otherwise on a stand-in tree;
- tc100-httpsd, tc100-whep, tc100-fetch depend on it and link libtfpsacrypto; the defconfig selects it and not mbedtls.
Run: python3 -m unittest tests.test_mbedtls4_package -v
"""
from pathlib import Path
import os
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / 'v3/buildroot/package/mbedtls4'


def read(rel):
    return (ROOT / rel).read_text(encoding='utf-8')


def mk_list(mk, name):
    m = re.search(r'(?m)^%s = ((?:.*\\\n)*.*)$' % name, mk)
    return m.group(1).replace('\\\n', ' ').split()


class Package(unittest.TestCase):
    def setUp(self):
        self.mk = (PKG / 'mbedtls4.mk').read_text(encoding='utf-8')

    def test_pinned_like_the_host_tests(self):
        pins = read('.github/ci-pins.sh')
        ver = re.search(r'(?m)^MBEDTLS4_VERSION=(\S+)$', pins).group(1)
        sha = re.search(r'(?m)^MBEDTLS4_SHA256=([0-9a-f]{64})$', pins).group(1)
        self.assertRegex(ver, r'^4\.1\.\d+$')
        self.assertIn('MBEDTLS4_VERSION = %s\n' % ver, self.mk)
        h = (PKG / 'mbedtls4.hash').read_text(encoding='utf-8')
        self.assertIn('sha256  %s  mbedtls-%s.tar.bz2' % (sha, ver), h)
        for lic in ('LICENSE', 'tf-psa-crypto/LICENSE'):
            self.assertRegex(h, r'(?m)^sha256  [0-9a-f]{64}  %s$' % re.escape(lic))
        self.assertIn('MBEDTLS4_LICENSE_FILES = LICENSE tf-psa-crypto/LICENSE', self.mk)
        self.assertIn('$(eval $(cmake-package))', self.mk)
        self.assertIn('-DUSE_SHARED_MBEDTLS_LIBRARY=ON', self.mk)

    def test_lists(self):
        unset, req = mk_list(self.mk, 'MBEDTLS4_UNSET'), mk_list(self.mk, 'MBEDTLS4_REQUIRED')
        self.assertEqual(mk_list(self.mk, 'MBEDTLS4_SET'), ['MBEDTLS_SSL_DTLS_SRTP'])
        self.assertFalse(set(unset) & set(req), set(unset) & set(req))
        for need in ('MBEDTLS_SSL_DTLS_SRTP', 'PSA_WANT_ALG_CHACHA20_POLY1305', 'PSA_WANT_ECC_MONTGOMERY_255',
                     'PSA_WANT_ALG_GCM', 'PSA_WANT_ECC_SECP_R1_256', 'PSA_WANT_ALG_HMAC', 'PSA_WANT_ALG_RSA_PKCS1V15_SIGN',
                     'MBEDTLS_X509_CRT_WRITE_C', 'MBEDTLS_SSL_SESSION_TICKETS', 'MBEDTLS_SSL_KEEP_PEER_CERTIFICATE'):
            self.assertIn(need, req)
        # names of 3.6 that no longer exist must not come back (the hook would stop the build)
        for gone in ('MBEDTLS_DES_C', 'MBEDTLS_PKCS12_C', 'MBEDTLS_ECP_DP_SECP192R1_ENABLED', 'MBEDTLS_DHM_C'):
            self.assertNotIn(gone, unset)
        for off in ('PSA_WANT_ALG_SHA3_256', 'PSA_WANT_ALG_MD5', 'PSA_WANT_ALG_CCM',
                    'MBEDTLS_ERROR_C', 'MBEDTLS_DEBUG_C', 'MBEDTLS_X509_CRL_PARSE_C',
                    'MBEDTLS_SSL_RENEGOTIATION'):
            self.assertIn(off, unset)

    def test_hook_refuses_unknown_names_and_checks_the_result(self):
        hook = re.search(r'define MBEDTLS4_CONFIGURE_SLIM\n(.*?)\nendef', self.mk, re.S).group(1)
        self.assertIn('does not exist in Mbed TLS', hook)
        self.assertIn('is still on', hook)
        self.assertIn('needs it', hook)
        self.assertIn('MBEDTLS4_PRE_CONFIGURE_HOOKS += MBEDTLS4_CONFIGURE_SLIM', self.mk)
        self.assertIn('rm -f $(TARGET_DIR)/usr/lib/libmbedcrypto.so*', self.mk)

    @unittest.skipUnless(shutil.which('make') and shutil.which('python3') and os.name == 'posix', 'needs make, python3')
    def test_hook_runs(self):
        src = os.environ.get('TC100_MBEDTLS4_SRC')
        with tempfile.TemporaryDirectory() as d:
            tree = Path(d) / 'm'
            if src:
                shutil.copytree(src, tree)
            else:
                # stand-in tree: both files with every name of the lists, a config.py that edits them like the real one
                (tree / 'include/mbedtls').mkdir(parents=True)
                (tree / 'tf-psa-crypto/include/psa').mkdir(parents=True)
                (tree / 'scripts').mkdir()
                names = mk_list(self.mk, 'MBEDTLS4_UNSET') + mk_list(self.mk, 'MBEDTLS4_REQUIRED')
                (tree / 'include/mbedtls/mbedtls_config.h').write_text(
                    ''.join('#define %s\n' % n for n in names if n.startswith('MBEDTLS_') and n != 'MBEDTLS_SSL_DTLS_SRTP')
                    + '//#define MBEDTLS_SSL_DTLS_SRTP\n')
                (tree / 'tf-psa-crypto/include/psa/crypto_config.h').write_text(
                    ''.join('#define %s 1\n' % n for n in names if n.startswith('PSA_')))
                (tree / 'scripts/config.py').write_text(STUB_CONFIG)
            mk = self.mk.replace('$(eval $(cmake-package))', '').replace('$(@D)', '$(SRC)')
            prog = Path(d) / 'hook.mk'
            prog.write_text(mk + '\nall:\n\t$(MBEDTLS4_CONFIGURE_SLIM)\n')
            r = subprocess.run(['make', '-s', '-f', str(prog), 'SRC=%s' % tree], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            # a stale name (3.6's PKCS#12) stops the build
            prog.write_text(mk.replace('MBEDTLS_PKCS5_C', 'MBEDTLS_PKCS12_C MBEDTLS_PKCS5_C', 1)
                            + '\nall:\n\t$(MBEDTLS4_CONFIGURE_SLIM)\n')
            r = subprocess.run(['make', '-s', '-f', str(prog), 'SRC=%s' % tree], capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn('MBEDTLS_PKCS12_C does not exist', r.stdout + r.stderr)
            # a required option turned off stops the build
            cfg = tree / 'tf-psa-crypto/include/psa/crypto_config.h'
            cfg.write_text(re.sub(r'(?m)^#define PSA_WANT_ALG_CHACHA20_POLY1305\b', '//#define PSA_WANT_ALG_CHACHA20_POLY1305',
                                  cfg.read_text()))
            prog.write_text(mk + '\nall:\n\t$(MBEDTLS4_CONFIGURE_SLIM)\n')
            r = subprocess.run(['make', '-s', '-f', str(prog), 'SRC=%s' % tree], capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn('PSA_WANT_ALG_CHACHA20_POLY1305 is off', r.stdout + r.stderr)


STUB_CONFIG = r'''import re, sys
FILES = ['include/mbedtls/mbedtls_config.h', 'tf-psa-crypto/include/psa/crypto_config.h']
cmd, name = sys.argv[1], sys.argv[2]
pat = re.compile(r'^(\s*)(//)?(\s*#define\s+%s)(\s|$)' % re.escape(name), re.M)
for f in FILES:
    s = open(f).read()
    m = pat.search(s)
    if not m:
        continue
    if cmd == 'get':
        sys.exit(0 if not m.group(2) else 1)
    s = pat.sub(lambda m: m.group(1) + ('//' if cmd == 'unset' else '') + m.group(3) + m.group(4), s)
    open(f, 'w').write(s)
    sys.exit(0)
sys.exit(1 if cmd in ('get', 'set') else 0)
'''


class Wiring(unittest.TestCase):
    def test_defconfig_and_consumers(self):
        dc = read('v3/buildroot/configs/tc100_defconfig')
        self.assertIn('BR2_PACKAGE_MBEDTLS4=y', dc)
        self.assertNotRegex(dc, r'(?m)^BR2_PACKAGE_MBEDTLS(_\w+)?=y')
        self.assertIn('package/mbedtls4/Config.in', read('v3/buildroot/Config.in'))
        self.assertIn('depends on !BR2_PACKAGE_MBEDTLS', (PKG / 'Config.in').read_text(encoding='utf-8'))
        for p in ('whep', 'httpsd', 'fetch'):
            mk = read('v3/buildroot/package/tc100-%s/tc100-%s.mk' % (p, p))
            self.assertIn('TC100_%s_DEPENDENCIES = mbedtls4' % p.upper(), mk)
            self.assertIn('-lmbedtls -lmbedx509 -ltfpsacrypto', mk)
            self.assertIn('depends on BR2_PACKAGE_MBEDTLS4', read('v3/buildroot/package/tc100-%s/Config.in' % p))
        # the old hooks on Buildroot's mbedtls package are gone
        self.assertNotIn('MBEDTLS_POST_CONFIGURE_HOOKS', read('v3/buildroot/external.mk'))
        prune = read('v3/initramfs-prune.txt').splitlines()
        for lib in ('usr/lib/libtfpsacrypto.so.2', 'usr/lib/libmbedtls.so.23', 'usr/lib/libmbedx509.so.9'):
            self.assertIn(lib, prune)


if __name__ == '__main__':
    unittest.main()
