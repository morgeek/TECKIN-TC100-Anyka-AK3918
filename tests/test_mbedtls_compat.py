"""Roadmap 3.5.0 R2 (docs/linux-port/upgrade-3.5/mbedtls4.md): tc100-httpsd, tc100-whep and tc100-fetch build against
Mbed TLS 3.6 LTS and 4.x through src/common/tc100_tls.h, and a library without a mechanism they offer is a build error.

- the preprocessor guards, run on stand-in Mbed TLS headers (no Mbed TLS needed): with every mechanism defined the three
  sources preprocess, without ChaCha20-Poly1305, X25519, AES-GCM, P-256 ECDSA/ECDH, SHA-256 or (fetch) RSA signatures
  they stop with an #error; Mbed TLS older than 3.6 is refused;
- no legacy RNG, key-generation or private-access code is left (none of it exists in 4.x);
- the real builds, the PRF vectors and the interop tests on both lines: tests/docker/whep-interop.sh, whep-musl.sh.
Run: python3 -m unittest tests.test_mbedtls_compat -v
"""
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
CC = shutil.which('cc') or shutil.which('gcc') or shutil.which('clang')
SOURCES = {'httpsd': 'src/httpsd/tc100_httpsd.c', 'whep': 'src/whep/tc100_whep.c', 'fetch': 'src/fetch/tc100_fetch.c'}
# what the stand-in configuration defines (names of Mbed TLS 4.x; 3.6 derives the PSA_WANT_ ones from its legacy options)
FULL = ['MBEDTLS_PSA_CRYPTO_C', 'MBEDTLS_SSL_PROTO_TLS1_2', 'MBEDTLS_KEY_EXCHANGE_ECDHE_ECDSA_ENABLED',
        'MBEDTLS_SSL_DTLS_SRTP', 'MBEDTLS_SSL_SESSION_TICKETS', 'MBEDTLS_SSL_CACHE_C',
        'PSA_WANT_ECC_SECP_R1_256', 'PSA_WANT_ALG_ECDH', 'PSA_WANT_ALG_ECDSA', 'PSA_WANT_ALG_DETERMINISTIC_ECDSA',
        'PSA_WANT_KEY_TYPE_AES', 'PSA_WANT_ALG_GCM', 'PSA_WANT_ALG_SHA_256',
        'PSA_WANT_ALG_CHACHA20_POLY1305', 'PSA_WANT_KEY_TYPE_CHACHA20', 'PSA_WANT_ECC_MONTGOMERY_255',
        'PSA_WANT_KEY_TYPE_RSA_PUBLIC_KEY', 'PSA_WANT_ALG_RSA_PKCS1V15_SIGN', 'PSA_WANT_ALG_RSA_PSS']
HEADERS = ['mbedtls/version.h', 'mbedtls/pk.h', 'mbedtls/ssl.h', 'mbedtls/psa_util.h', 'mbedtls/oid.h',
           'mbedtls/x509_crt.h', 'mbedtls/ssl_ticket.h', 'mbedtls/ssl_cache.h', 'psa/crypto.h']


def read(rel):
    return (ROOT / rel).read_text(encoding='utf-8')


@unittest.skipUnless(CC, 'needs a C compiler (preprocessor only)')
class Guards(unittest.TestCase):
    def preprocess(self, prog, defines, version=0x04010200):
        with tempfile.TemporaryDirectory() as d:
            for h in HEADERS:
                (Path(d) / h).parent.mkdir(parents=True, exist_ok=True)
                (Path(d) / h).write_text('')
            (Path(d) / 'mbedtls/build_info.h').write_text(
                '#define MBEDTLS_VERSION_NUMBER 0x%08x\n#define MBEDTLS_VERSION_MAJOR %d\n' % (version, version >> 24)
                + ''.join('#define %s 1\n' % n for n in defines))
            r = subprocess.run([CC, '-E', '-I', d, '-I', str(ROOT / 'src/common'), '-I', str(ROOT / 'src' / prog),
                                str(ROOT / SOURCES[prog])], capture_output=True, text=True)
            return r.returncode, r.stderr

    def test_full_configuration_passes_on_both_lines(self):
        for prog in SOURCES:
            for v in (0x03060700, 0x04010200):
                rc, err = self.preprocess(prog, FULL, v)
                self.assertEqual(rc, 0, '%s on 0x%08x: %s' % (prog, v, err))

    def test_missing_mechanism_is_a_build_error(self):
        common = ['PSA_WANT_ALG_GCM', 'PSA_WANT_KEY_TYPE_AES', 'PSA_WANT_ECC_SECP_R1_256', 'PSA_WANT_ALG_SHA_256',
                  'PSA_WANT_ALG_ECDH', 'MBEDTLS_KEY_EXCHANGE_ECDHE_ECDSA_ENABLED', 'MBEDTLS_PSA_CRYPTO_C']
        cases = [(p, n) for p in SOURCES for n in common]
        cases += [('httpsd', n) for n in ('PSA_WANT_ALG_CHACHA20_POLY1305', 'PSA_WANT_KEY_TYPE_CHACHA20',
                                          'PSA_WANT_ECC_MONTGOMERY_255')]
        cases += [('fetch', n) for n in ('PSA_WANT_KEY_TYPE_RSA_PUBLIC_KEY', 'PSA_WANT_ALG_RSA_PKCS1V15_SIGN')]
        cases += [('whep', 'MBEDTLS_SSL_DTLS_SRTP')]
        for prog, missing in cases:
            rc, err = self.preprocess(prog, [n for n in FULL if n != missing])
            self.assertNotEqual(rc, 0, '%s builds without %s' % (prog, missing))
            self.assertIn('#error', err, (prog, missing, err))
        # both ECDSA variants gone
        rc, _ = self.preprocess('httpsd', [n for n in FULL if 'ECDSA' not in n or 'KEY_EXCHANGE' in n])
        self.assertNotEqual(rc, 0)

    def test_older_than_36_is_refused(self):
        rc, err = self.preprocess('fetch', FULL, 0x021c0900)
        self.assertNotEqual(rc, 0)
        self.assertIn('3.6 LTS or 4.x', err)


class Source(unittest.TestCase):
    def test_no_legacy_api_left(self):
        legacy = re.compile(r'mbedtls_(ctr_drbg|entropy|ecp_gen_key|pk_setup|pk_ec|pk_info_from_type|md_hmac)\b'
                            r'|mbedtls/(ctr_drbg|entropy|ecp|md)\.h|MBEDTLS_ALLOW_PRIVATE_ACCESS\s*$|mbedtls_ssl_conf_rng'
                            r'|defined\(MBEDTLS_(CHACHAPOLY_C|ECP_DP_\w+|ECDSA_C|GCM_C)\)', re.M)
        for prog, rel in list(SOURCES.items()) + [('prf', 'src/whep/whep_prf.h')]:
            src = '\n'.join(l for l in read(rel).splitlines() if not l.lstrip().startswith(('/*', '*')))
            self.assertIsNone(legacy.search(src), '%s: %s' % (rel, legacy.search(src)))
            if prog in SOURCES:
                self.assertIn('#include "tc100_tls.h"', read(rel))
                self.assertIn('psa_crypto_init()', read(rel))

    def test_compat_header(self):
        h = read('src/common/tc100_tls.h')
        for s in ('MBEDTLS_VERSION_MAJOR >= 4', 'mbedtls_psa_get_random, MBEDTLS_PSA_RANDOM_STATE',
                  'PSA_ALG_GCM, PSA_KEY_TYPE_AES, 128', 'mbedtls_pk_copy_from_psa', 'psa_generate_random', '#error'):
            self.assertIn(s, h)
        # the cipher suites and groups of httpsd are unconditional: the #error, not an #if, protects them
        src = read('src/httpsd/tc100_httpsd.c')
        self.assertIn('#error "tc100-httpsd: Mbed TLS without ChaCha20-Poly1305 or X25519"', src)
        self.assertRegex(
            src,
            r'static const int CIPHERS\[\] = \{\n#ifdef MBEDTLS_SSL_PROTO_TLS1_3\n\tMBEDTLS_TLS1_3_CHACHA20_POLY1305_SHA256,',
        )
        self.assertRegex(src, r'#endif\n\tMBEDTLS_TLS_ECDHE_ECDSA_WITH_CHACHA20_POLY1305_SHA256,')

    def test_both_lines_are_pinned_and_tested(self):
        pins = read('.github/ci-pins.sh')
        self.assertRegex(pins, r'(?m)^MBEDTLS_VERSION=3\.6\.\d+$')
        self.assertRegex(pins, r'(?m)^MBEDTLS4_VERSION=4\.1\.\d+$')
        self.assertRegex(pins, r'(?m)^MBEDTLS4_SHA256=[0-9a-f]{64}$')
        b = read('tests/docker/build-mbedtls.sh')
        self.assertIn('fetch_sha256 "$SHA"', b)
        self.assertIn('cmake', b)
        i = read('tests/docker/whep-interop.sh')
        self.assertIn('MBEDTLS_LINES:-3 4', i)
        for s in ('prf_test', 'tests/whep_interop.py', 'tests/httpsd_interop.py', 'tests.test_fetch', 'TC100_FETCH_REQUIRE_TLS=1'):
            self.assertIn(s, i)
        self.assertIn('for line in 3 4', read('tests/docker/whep-musl.sh'))


if __name__ == '__main__':
    unittest.main()
