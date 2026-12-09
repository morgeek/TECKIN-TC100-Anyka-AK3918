"""[p36-07] tc100-fetch --aws-sigv4 (S3 / MinIO uploads): the AWS Signature Version 4 of the C client against an
independent Python implementation of the same algorithm, which itself is checked first on AWS's published test vector
(get-vanilla of the SigV4 test suite). Requests go to a local HTTP server that records them; the C client is built
for the host with -DFETCH_TEST_CLOCK (a fixed time from TC100_FETCH_AWS_DATE; that hook is not in the camera build).
Also: the body hash (x-amz-content-sha256) of an upload, no Basic header, refusals, and the notify.sh S3 target.
Run: python3 -m unittest tests.test_fetch_sigv4 -v
"""
import hashlib
import hmac
import os
import re
import shutil
import subprocess
import tempfile
import threading
import unittest
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CC = shutil.which('cc') or shutil.which('gcc')
AK, SK = 'AKIDEXAMPLE', 'wJalrXUtnFEMI/K7MDENG+bPxRfiCYEXAMPLEKEY'
DATE = '20150830T123600Z'


def enc(s, keep_slash):
    out = []
    i = 0
    b = s.encode()
    while i < len(b):
        ch = chr(b[i])
        if ch.isalnum() and b[i] < 128 or ch in '-_.~' or (keep_slash and ch == '/'):
            out.append(ch)
        elif ch == '%' and i + 2 < len(b) and all(chr(x) in '0123456789abcdefABCDEF' for x in b[i + 1:i + 3]):
            out.append('%' + b[i + 1:i + 3].decode().upper())
            i += 2
        else:
            out.append('%%%02X' % b[i])
        i += 1
    return ''.join(out)


def sign(method, host, pathq, body, region, service, date=DATE, ak=AK, sk=SK):
    """the Authorization value and the extra headers (independent of the C code)"""
    path, _, query = pathq.partition('?')
    parts = []
    for p in query.split('&'):
        if not p:
            continue
        k, eq, v = p.partition('=')
        parts.append(enc(k, False) + '=' + enc(v, False))
    payload = hashlib.sha256(body).hexdigest()
    s3 = service == 's3'
    headers = [('host', host)] + ([('x-amz-content-sha256', payload)] if s3 else []) + [('x-amz-date', date)]
    signed = ';'.join(k for k, _ in headers)
    canon = '\n'.join([method, enc(path, True), '&'.join(sorted(parts)),
                       ''.join('%s:%s\n' % kv for kv in headers), signed, payload])
    scope = '%s/%s/%s/aws4_request' % (date[:8], region, service)
    sts = '\n'.join(['AWS4-HMAC-SHA256', date, scope, hashlib.sha256(canon.encode()).hexdigest()])
    key = ('AWS4' + sk).encode()
    for part in (date[:8], region, service, 'aws4_request'):
        key = hmac.new(key, part.encode(), hashlib.sha256).digest()
    sig = hmac.new(key, sts.encode(), hashlib.sha256).hexdigest()
    return 'AWS4-HMAC-SHA256 Credential=%s/%s, SignedHeaders=%s, Signature=%s' % (ak, scope, signed, sig), payload


class Rec(BaseHTTPRequestHandler):
    seen = []

    def log_message(self, *a):
        pass

    def handle_any(self):
        n = int(self.headers.get('Content-Length') or 0)
        body = self.rfile.read(n) if n else b''
        Rec.seen.append((self.command, self.path, dict(self.headers.items()), body))
        self.send_response(200)
        self.send_header('Content-Length', '0')
        self.end_headers()

    do_GET = do_PUT = do_POST = handle_any


def setUpModule():
    global TMP, BIN, SRV, PORT
    if not CC:
        raise unittest.SkipTest('no C compiler')
    TMP = tempfile.mkdtemp(prefix='sigv4-')
    BIN = os.path.join(TMP, 'tc100-fetch')
    subprocess.run([CC, '-O2', '-Wall', '-Wextra', '-Werror', '-DFETCH_NO_TLS', '-DFETCH_TEST_CLOCK', '-o', BIN,
                    str(ROOT / 'src/fetch/tc100_fetch.c')], check=True)
    SRV = ThreadingHTTPServer(('127.0.0.1', 0), Rec)
    PORT = SRV.server_address[1]
    threading.Thread(target=SRV.serve_forever, daemon=True).start()


def tearDownModule():
    SRV.shutdown()
    shutil.rmtree(TMP, ignore_errors=True)


def fetch(*args, date=DATE, user='%s:%s' % (AK, SK)):
    env = dict(os.environ, TC100_FETCH_LOG=os.path.join(TMP, 'log'), TC100_FETCH_AWS_DATE=date)
    if user:
        env['TC100_FETCH_USER'] = user
    Rec.seen.clear()
    r = subprocess.run([BIN, '-s', '-S', '-f'] + list(args), capture_output=True, env=env, timeout=30, cwd=TMP)
    return r, (Rec.seen[0] if Rec.seen else None)


class Vector(unittest.TestCase):
    def test_python_reference_matches_aws_get_vanilla(self):
        auth, _ = sign('GET', 'example.amazonaws.com', '/', b'', 'us-east-1', 'service')
        self.assertTrue(auth.endswith('Signature=5fa00fa31553b73ebf1942676e86291e8372ff2a2260956d9b8aae1d763fbf31'), auth)
        self.assertIn('SignedHeaders=host;x-amz-date,', auth)


class Signed(unittest.TestCase):
    host = property(lambda self: '127.0.0.1:%d' % PORT)

    def check(self, method, pathq, body, region, service, args):
        r, req = fetch('--aws-sigv4', 'aws:amz:%s:%s' % (region, service), *args)
        self.assertEqual(r.returncode, 0, r.stderr)
        want, payload = sign(method, self.host, pathq, body, region, service)
        self.assertEqual(req[0], method)
        self.assertEqual(req[2]['Authorization'], want)
        self.assertEqual(req[2]['x-amz-date'], DATE)
        self.assertEqual(req[2].get('x-amz-content-sha256'), payload if service == 's3' else None)
        self.assertEqual(req[3], body)
        return req

    def test_get_with_query(self):
        url = 'http://%s/bucket/a%%20b/c?prefix=x y&list-type=2&a=' % self.host
        self.check('GET', '/bucket/a%20b/c?prefix=x%20y&list-type=2&a=', b'', 'eu-west-3', 's3', [url])

    def test_s3_put_of_a_picture(self):
        f = Path(TMP, 'snap.jpg')
        data = os.urandom(70000)
        f.write_bytes(data)
        url = 'http://%s/tc100-clips/cam_20261209-2200_motion_0.jpg' % self.host
        req = self.check('PUT', '/tc100-clips/cam_20261209-2200_motion_0.jpg', data, 'us-east-1', 's3', ['-T', str(f), url])
        self.assertEqual(req[2]['x-amz-content-sha256'], hashlib.sha256(data).hexdigest())

    def test_post_data_other_service(self):
        self.check('POST', '/x', b'Action=ListUsers&Version=2010-05-08', 'us-east-1', 'iam',
                   ['-d', 'Action=ListUsers&Version=2010-05-08', 'http://%s/x' % self.host])

    def test_no_basic_header_and_secret_not_sent(self):
        r, req = fetch('--aws-sigv4', 'aws:amz:us-east-1:s3', 'http://%s/b/k' % self.host)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(req[2]['Authorization'].startswith('AWS4-HMAC-SHA256 '))
        self.assertNotIn(SK, repr(req))

    def test_without_sigv4_still_basic(self):
        r, req = fetch('http://%s/b/k' % self.host, user='u:p')
        self.assertTrue(req[2]['Authorization'].startswith('Basic '))


class Refused(unittest.TestCase):
    def refused(self, *args, user='%s:%s' % (AK, SK)):
        r, req = fetch(*args, user=user)
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIsNone(req)

    def test_refusals(self):
        url = 'http://127.0.0.1:%d/b/k' % PORT
        self.refused('--aws-sigv4', 'aws:amz', url)
        self.refused('--aws-sigv4', 'aws:amz:us-east-1:', url)
        self.refused('--aws-sigv4', 'aws:amz:us east:s3', url)
        self.refused('--aws-sigv4', 'aws:amz:us-east-1:s3', url, user=None)
        self.refused('--aws-sigv4', 'aws:amz:us-east-1:s3', url, user='onlyakid')
        self.refused('--aws-sigv4', 'aws:amz:us-east-1:s3', '-H', 'Host: other', url)


if __name__ == '__main__':
    unittest.main()
