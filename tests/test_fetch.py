"""Flash item F3: tc100-fetch (src/fetch) against a local HTTP server, compared with curl where curl exists.

The C program is built natively: with Mbed TLS 3.6 or 4.x when it is found (HTTPS tests run against a Python TLS
server with a throw-away certificate), HTTP only (-DFETCH_NO_TLS) otherwise. TC100_MBEDTLS_PREFIX=<dir with include/
and lib/> takes a built Mbed TLS (tests/docker/whep-interop.sh runs this module once per line, 3.6 and 4.1, with
TC100_FETCH_REQUIRE_TLS=1); an older distribution package (2.28) is not used. Also: the /mnt/bin/curl wrapper (tc100-fetch only
since 3.5.0: curl, libcurl and FETCH_CURL were removed, roadmap R2), the refusal of what it does not implement, and the
wiring (Buildroot package, image list, boot.conf, autorun).
Run: python3 -m unittest tests.test_fetch -v
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import os
import re
import shutil
import socket
import ssl
import subprocess
import tempfile
import threading
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src/fetch/tc100_fetch.c'
CURL = shutil.which('curl')
CC = shutil.which('cc') or shutil.which('gcc') or shutil.which('clang')
SH = ['busybox', 'ash'] if shutil.which('busybox') else ['sh']

TMP = None
BIN = None
HAVE_TLS = False
SRV = None
LOG = []


def read(rel):
    return (ROOT / rel).read_text(encoding='utf-8')


def mbedtls_flags():
    """compiler flags for Mbed TLS: the src/common compatibility header, and TC100_MBEDTLS_PREFIX if set"""
    pre = os.environ.get('TC100_MBEDTLS_PREFIX')
    inc = ['-I', str(ROOT / 'src/common')] + (['-I', os.path.join(pre, 'include')] if pre else [])
    lib = (['-L', os.path.join(pre, 'lib')] if pre else []) + ['-lmbedtls', '-lmbedx509', '-lmbedcrypto']
    return inc, lib


def have_mbedtls():
    """an Mbed TLS that tc100_tls.h accepts (3.6 LTS or 4.x, with the mechanisms the program needs)"""
    if not CC:
        return False
    inc, _ = mbedtls_flags()
    r = subprocess.run([CC, '-E', '-x', 'c', '-'] + inc, input='#include "tc100_tls.h"\n', capture_output=True, text=True)
    return r.returncode == 0


class H(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, *a):
        pass

    def body(self):
        n = int(self.headers.get('Content-Length') or 0)
        return self.rfile.read(n) if n else b''

    def reply(self, code, data=b'', headers=()):
        self.send_response(code)
        for k, v in headers:
            self.send_header(k, v)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Connection', 'close')
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(data)
        self.close_connection = True

    def raw(self, data):
        self.wfile.write(data)
        self.wfile.flush()
        self.close_connection = True

    def route(self):
        body = self.body()
        LOG.append({'method': self.command, 'path': self.path, 'body': body,
                    'h': {k.lower(): v for k, v in self.headers.items()}})
        p = self.path.split('?')[0]
        if p == '/get':
            self.reply(200, b'hello', [('X-Test', 'yes')])
        elif p == '/echo':
            self.reply(200, ('%s|%s|%s|' % (self.command, self.headers.get('Content-Type'), len(body))).encode() + body)
        elif p == '/missing':
            self.reply(404, b'not here')
        elif p == '/empty':
            self.reply(204)
        elif p == '/redir':
            self.reply(302, b'moved', [('Location', '/get')])
        elif p == '/redir301':
            self.reply(301, b'moved', [('Location', '/echo')])
        elif p == '/redir307':
            self.reply(307, b'moved', [('Location', '/echo')])
        elif p == '/redir-other':
            self.reply(302, b'moved', [('Location', 'http://localhost:%d/get' % SRV.port)])
        elif p == '/redir-http':
            self.reply(302, b'moved', [('Location', 'http://localhost:%d/get' % SRV.port)])
        elif p == '/q':
            if 'a=b' in self.path:
                self.reply(200, b'q-ok')
            else:
                self.reply(302, b'q', [('Location', '?a=b')])
        elif p == '/redir-ui':
            self.reply(302, b'moved', [('Location', 'http://u:p@127.0.0.1:%d/get' % SRV.port)])
        elif p == '/redir-long':
            self.reply(302, b'long body', [('Location', '/' + 'a' * 4200)])
        elif p == '/loop':
            self.reply(302, b'again', [('Location', '/loop')])
        elif p == '/chunked':
            self.raw(b'HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\nConnection: close\r\n\r\n'
                     b'5;ext=1\r\nhello\r\n6\r\n world\r\n0\r\nX-Trailer: a\r\n\r\n')
        elif p == '/badchunk':
            self.raw(b'HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\nConnection: close\r\n\r\nzz\r\nhello\r\n')
        elif p == '/close':
            self.raw(b'HTTP/1.0 200 OK\r\nContent-Type: text/plain\r\n\r\nuntil the close')
        elif p == '/truncated':
            self.raw(b'HTTP/1.1 200 OK\r\nContent-Length: 100\r\nConnection: close\r\n\r\n0123456789')
        elif p == '/bigheader':
            self.raw(b'HTTP/1.1 200 OK\r\nX-Big: ' + b'a' * 20000 + b'\r\nContent-Length: 2\r\n\r\nok')
        elif p == '/badlen':
            self.raw(b'HTTP/1.1 200 OK\r\nContent-Length: 12abc\r\nConnection: close\r\n\r\nhello')
        elif p == '/slow':
            time.sleep(4)
            self.reply(200, b'late')
        elif p == '/date':
            self.reply(200, b'x', [('Date', 'Thu, 05 Nov 2026 09:30:00 GMT')])
        elif p == '/big':
            self.reply(200, bytes(range(256)) * 4000)
        else:
            self.reply(404, b'?')

    do_GET = do_POST = do_PUT = do_DELETE = do_HEAD = route


class Srv:
    def __init__(self, tls=None):
        self.httpd = ThreadingHTTPServer(('127.0.0.1', 0), H)
        self.httpd.daemon_threads = True
        if tls:
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ctx.load_cert_chain(*tls)
            self.httpd.socket = ctx.wrap_socket(self.httpd.socket, server_side=True)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def url(self, p, scheme='http', host='127.0.0.1'):
        return '%s://%s:%d%s' % (scheme, host, self.port, p)


def setUpModule():
    global TMP, BIN, HAVE_TLS, SRV
    if not CC:
        raise unittest.SkipTest('no C compiler')
    TMP = tempfile.mkdtemp(prefix='fetch-test-')
    BIN = os.path.join(TMP, 'tc100-fetch')
    HAVE_TLS = have_mbedtls()
    if os.environ.get('TC100_FETCH_REQUIRE_TLS') == '1' and not HAVE_TLS:
        raise RuntimeError('TC100_FETCH_REQUIRE_TLS=1 but no usable Mbed TLS (TC100_MBEDTLS_PREFIX=%s)'
                           % os.environ.get('TC100_MBEDTLS_PREFIX'))
    inc, lib = mbedtls_flags()
    cmd = [CC, '-O2', '-Wall', '-Wextra', '-Werror'] + (inc if HAVE_TLS else []) + ['-o', BIN, str(SRC)]
    cmd += lib if HAVE_TLS else ['-DFETCH_NO_TLS']
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(r.stderr)
    SRV = Srv()


def tearDownModule():
    if SRV:
        SRV.httpd.shutdown()
    shutil.rmtree(TMP, ignore_errors=True)


def run(prog, args, env=None, timeout=30):
    e = dict(os.environ, TC100_FETCH_LOG=os.path.join(TMP, 'fetch.log'))
    e.pop('CURL_CA_BUNDLE', None)
    e.update(env or {})
    t0 = time.time()
    r = subprocess.run([prog] + list(args), capture_output=True, env=e, timeout=timeout, cwd=TMP)
    r.elapsed = time.time() - t0
    return r


def fetch(*args, **kw):
    return run(BIN, args, **kw)


def both(*args, **kw):
    """tc100-fetch and curl on the same arguments."""
    a = fetch(*args, **kw)
    b = run(CURL, args, **kw) if CURL else None
    return a, b


class Same(unittest.TestCase):
    def assertSame(self, args, out=True, rc=True):
        a, b = both(*args)
        if b is None:
            self.skipTest('no curl to compare with')
        if rc:
            self.assertEqual(a.returncode, b.returncode, (args, a.stderr, b.stderr))
        if out:
            self.assertEqual(a.stdout, b.stdout, args)
        return a, b


class Http(Same):
    def setUp(self):
        del LOG[:]

    def test_get(self):
        a, _ = self.assertSame(['-s', SRV.url('/get')])
        self.assertEqual((a.returncode, a.stdout), (0, b'hello'))

    def test_get_sets_host_and_closes(self):
        fetch('-s', SRV.url('/get'))
        h = LOG[-1]['h']
        self.assertEqual(h['host'], '127.0.0.1:%d' % SRV.port)
        self.assertEqual(h['connection'], 'close')

    def test_write_out_http_code(self):
        for p, code in (('/get', b'200'), ('/missing', b'404'), ('/empty', b'204')):
            a, _ = self.assertSame(['-s', '-o', '/dev/null', '-w', '%{http_code}', SRV.url(p)])
            self.assertEqual(a.stdout, code)

    def test_write_out_000_when_unreachable(self):
        a = fetch('-s', '-o', '/dev/null', '-w', '%{http_code}', 'http://127.0.0.1:1/')
        self.assertEqual((a.returncode, a.stdout), (7, b'000'))

    def test_fail_flag(self):
        a, b = self.assertSame(['-s', '-f', SRV.url('/missing')])
        self.assertEqual((a.returncode, a.stdout), (22, b''))
        a, b = self.assertSame(['-s', SRV.url('/missing')])
        self.assertEqual((a.returncode, a.stdout), (0, b'not here'))
        a = fetch('-sS', '-f', SRV.url('/missing'))
        self.assertIn(b'curl: (22)', a.stderr)
        self.assertIn(b'404', a.stderr)

    def test_silent_hides_errors_show_error_keeps_them(self):
        self.assertEqual(fetch('-s', 'http://127.0.0.1:1/').stderr, b'')
        self.assertIn(b'curl: (7)', fetch('-sS', 'http://127.0.0.1:1/').stderr)

    def test_post_data(self):
        a, _ = self.assertSame(['-s', '-d', 'a=1&b=2', SRV.url('/echo')])
        self.assertEqual(a.stdout, b'POST|application/x-www-form-urlencoded|7|a=1&b=2')

    def test_post_json_with_header_and_method(self):
        args = ['-s', '-m', '10', '-X', 'POST', '-H', 'Content-Type: application/json', '-d', '{"a":"b"}', SRV.url('/echo')]
        a, _ = self.assertSame(args)
        self.assertEqual(a.stdout, b'POST|application/json|9|{"a":"b"}')
        self.assertEqual(LOG[-1]['h']['content-type'], 'application/json')

    def test_data_binary_file_keeps_newlines(self):
        f = os.path.join(TMP, 'body.json')
        with open(f, 'wb') as fh:
            fh.write(b'{\n"x": 1,\r\n"y": 2}\n')
        a, _ = self.assertSame(['-s', '-S', '--data-binary', '@' + f, '-H', 'Content-Type: application/json', SRV.url('/echo')])
        self.assertEqual(a.stdout, b'POST|application/json|19|{\n"x": 1,\r\n"y": 2}\n')

    def test_upload_file_is_a_put(self):
        f = os.path.join(TMP, 'pic.jpg')
        data = os.urandom(100000)
        with open(f, 'wb') as fh:
            fh.write(data)
        a, _ = self.assertSame(['-s', '-T', f, SRV.url('/echo')], out=False)
        self.assertEqual(a.returncode, 0)
        self.assertTrue(a.stdout.startswith(b'PUT|None|100000|'))
        self.assertEqual(LOG[0]['body'], data)

    def test_upload_with_user_and_ntfy_headers(self):
        f = os.path.join(TMP, 'pic2.jpg')
        with open(f, 'wb') as fh:
            fh.write(b'JPEG')
        fetch('-s', '-m', '10', '-u', 'me:pw', '-H', 'Title: [cam] motion', '-H', 'X-Message: hi', '-T', f, SRV.url('/echo'))
        h = LOG[-1]['h']
        self.assertEqual(h['authorization'], 'Basic bWU6cHc=')
        self.assertEqual((h['title'], h['x-message']), ('[cam] motion', 'hi'))
        if CURL:
            run(CURL, ['-s', '-m', '10', '-u', 'me:pw', '-H', 'Title: [cam] motion', '-H', 'X-Message: hi', '-T', f, SRV.url('/echo')])
            self.assertEqual(LOG[-1]['h']['authorization'], h['authorization'])
            self.assertEqual((LOG[-1]['method'], LOG[-1]['body']), ('PUT', b'JPEG'))

    def test_custom_method_without_body(self):
        a, _ = self.assertSame(['-s', '-o', '/dev/null', '-w', '%{http_code}', '-X', 'DELETE', SRV.url('/get')])
        self.assertEqual(LOG[0]['method'], 'DELETE')

    def test_header_override_and_removal(self):
        fetch('-s', '-H', 'User-Agent: Elite-TC100-Updater', '-H', 'Accept:', SRV.url('/get'))
        h = LOG[-1]['h']
        self.assertEqual(h['user-agent'], 'Elite-TC100-Updater')
        self.assertNotIn('accept', h)

    def test_newline_in_a_header_value_cannot_inject(self):
        fetch('-s', '-H', 'X-Message: one\r\nX-Evil: 1', SRV.url('/get'))
        self.assertNotIn('x-evil', LOG[-1]['h'])

    def test_chunked(self):
        a, _ = self.assertSame(['-s', SRV.url('/chunked')])
        self.assertEqual(a.stdout, b'hello world')

    def test_bad_chunk_is_an_error(self):
        a, b = self.assertSame(['-s', SRV.url('/badchunk')], out=False)
        self.assertEqual(a.returncode, 56)

    def test_body_until_close_and_empty_204(self):
        a, _ = self.assertSame(['-s', SRV.url('/close')])
        self.assertEqual(a.stdout, b'until the close')
        a, _ = self.assertSame(['-s', SRV.url('/empty')])
        self.assertEqual(a.stdout, b'')

    def test_large_body_to_file(self):
        out = os.path.join(TMP, 'big.bin')
        a = fetch('-s', '-o', out, SRV.url('/big'))
        self.assertEqual(a.returncode, 0)
        with open(out, 'rb') as fh:
            self.assertEqual(fh.read(), bytes(range(256)) * 4000)

    def test_output_file_not_created_on_fail(self):
        out = os.path.join(TMP, 'never.bin')
        fetch('-s', '-f', '-o', out, SRV.url('/missing'))
        self.assertFalse(os.path.exists(out))

    def test_truncated_body(self):
        a, b = self.assertSame(['-s', SRV.url('/truncated')], out=False)
        self.assertEqual(a.returncode, 18)

    def test_bad_content_length_and_oversize_headers(self):
        self.assertEqual(fetch('-s', SRV.url('/badlen')).returncode, 8)
        a = fetch('-sS', SRV.url('/bigheader'))
        self.assertEqual(a.returncode, 56)
        self.assertEqual(a.stdout, b'')

    def test_head_request(self):
        a, b = both('-s', '-I', '-m', '5', SRV.url('/date'))
        self.assertEqual(a.returncode, 0)
        self.assertEqual(LOG[0]['method'], 'HEAD')
        self.assertTrue(a.stdout.startswith(b'HTTP/1.1 200 OK\r\n'))
        self.assertIn(b'Date: Thu, 05 Nov 2026 09:30:00 GMT\r\n', a.stdout)
        self.assertTrue(a.stdout.endswith(b'\r\n\r\n'))
        if b:
            # what time-fallback.sh reads: the Date line of the server, the same in both (the test server also sends a
            # Date of "now", which can move by one second between the two requests: not compared)
            pick = lambda r: [l for l in r.stdout.split(b'\r\n') if l.startswith(b'Date:') and b' 09:30:00 ' in l]
            self.assertEqual(pick(a), pick(b))

    def test_dump_header_file(self):
        h = os.path.join(TMP, 'hdr.txt')
        offer = os.path.join(TMP, 'offer.sdp')
        with open(offer, 'wb') as fh:
            fh.write(b'v=0\n')
        out = os.path.join(TMP, 'answer.txt')
        a = fetch('-s', '-m', '10', '-D', h, '-o', out, '-H', 'Content-Type: application/sdp', '--data-binary', '@' + offer, SRV.url('/echo'))
        self.assertEqual(a.returncode, 0)
        with open(out, 'rb') as fh:
            self.assertEqual(fh.read(), b'POST|application/sdp|4|v=0\n')
        with open(h, 'rb') as fh:
            first = fh.read().split(b'\r\n')[0]
        self.assertEqual(first, b'HTTP/1.1 200 OK')   # whep.cgi: read -r _st _code _reason

    def test_redirects(self):
        a, _ = self.assertSame(['-s', SRV.url('/redir')])
        self.assertEqual(a.stdout, b'moved')
        a, _ = self.assertSame(['-s', '-L', SRV.url('/redir')])
        self.assertEqual(a.stdout, b'hello')
        a, _ = self.assertSame(['-s', '-L', '-d', 'x=1', SRV.url('/redir301')])
        self.assertEqual(a.stdout, b'GET|None|0|')      # POST becomes GET on a 301
        a, _ = self.assertSame(['-s', '-L', '-d', 'x=1', SRV.url('/redir307')])
        self.assertEqual(a.stdout, b'POST|application/x-www-form-urlencoded|3|x=1')   # kept on a 307

    def test_redirect_loop_is_bounded(self):
        del LOG[:]
        a = fetch('-s', '-L', '--max-redirs', '3', SRV.url('/loop'))
        self.assertEqual(a.returncode, 47)
        self.assertEqual(len(LOG), 4)
        del LOG[:]
        self.assertEqual(fetch('-s', '-L', SRV.url('/loop')).returncode, 47)
        self.assertLessEqual(len(LOG), 11)

    def test_credentials_do_not_follow_a_redirect_to_another_host(self):
        # the second hop is another host name for the same server
        class R(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                self.send_response(302)
                self.send_header('Location', 'http://localhost:%d/get' % SRV.port)
                self.send_header('Content-Length', '0')
                self.end_headers()
        httpd = ThreadingHTTPServer(('127.0.0.1', 0), R)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        try:
            del LOG[:]
            fetch('-s', '-L', '-u', 'me:pw', 'http://127.0.0.1:%d/' % httpd.server_address[1])
            self.assertEqual(LOG[-1]['path'], '/get')
            self.assertNotIn('authorization', LOG[-1]['h'])
        finally:
            httpd.shutdown()

    def test_redirect_to_another_host_drops_authorization_and_cookie(self):
        h = ['-H', 'Authorization: Bearer secret', '-H', 'cookie: a=b', '-H', 'X-Keep: 1']
        del LOG[:]
        fetch('-s', '-L', '-u', 'me:pw', *h, SRV.url('/redir-other'))
        self.assertEqual([e['path'] for e in LOG], ['/redir-other', '/get'])
        self.assertIn('authorization', LOG[0]['h'])
        self.assertIn('cookie', LOG[0]['h'])
        self.assertNotIn('authorization', LOG[1]['h'])
        self.assertNotIn('cookie', LOG[1]['h'])
        self.assertEqual(LOG[1]['h']['x-keep'], '1')
        del LOG[:]
        fetch('-s', '-L', *h, SRV.url('/redir'))          # same host: kept
        self.assertEqual(LOG[1]['h']['authorization'], 'Bearer secret')

    def test_redirect_with_only_a_query(self):
        a, _ = self.assertSame(['-s', '-L', SRV.url('/q')])
        self.assertEqual(a.stdout, b'q-ok')
        self.assertEqual(LOG[-1]['path'], '/q?a=b')

    def test_redirect_with_userinfo_is_followed_without_it(self):
        del LOG[:]
        a = fetch('-s', '-L', SRV.url('/redir-ui'))
        self.assertEqual((a.returncode, a.stdout), (0, b'hello'))
        self.assertNotIn('authorization', LOG[-1]['h'])

    def test_redirect_location_too_long_is_an_error(self):
        a = fetch('-sS', '-L', SRV.url('/redir-long'))
        self.assertEqual((a.returncode, a.stdout), (47, b''))
        self.assertIn(b'curl: (47)', a.stderr)

    def test_user_without_password_sends_an_empty_one(self):
        import base64
        fetch('-s', '-u', 'user', SRV.url('/get'))
        self.assertEqual(LOG[-1]['h']['authorization'], 'Basic ' + base64.b64encode(b'user:').decode())
        if CURL:
            run(CURL, ['-s', '-u', 'user', SRV.url('/get')], env={})
            self.assertEqual(LOG[-1]['h']['authorization'], LOG[-2]['h']['authorization'])

    def test_user_from_the_environment_and_u_wins(self):
        """[DA-11] TC100_FETCH_USER stands for -u (the scripts keep the password out of the process list); -u wins;
        empty is no credential; it is dropped on a redirect to another host like -u."""
        import base64
        fetch('-s', SRV.url('/get'), env={'TC100_FETCH_USER': 'me:pw'})
        self.assertEqual(LOG[-1]['h']['authorization'], 'Basic ' + base64.b64encode(b'me:pw').decode())
        fetch('-s', '-u', 'other:x', SRV.url('/get'), env={'TC100_FETCH_USER': 'me:pw'})
        self.assertEqual(LOG[-1]['h']['authorization'], 'Basic ' + base64.b64encode(b'other:x').decode())
        fetch('-s', SRV.url('/get'), env={'TC100_FETCH_USER': ''})
        self.assertNotIn('authorization', LOG[-1]['h'])
        r = fetch('-s', '-w', '%{http_code}', SRV.url('/get'), env={'TC100_FETCH_USER': 'u' * 300})
        self.assertNotEqual(r.stdout, b'200', 'too long: refused as with -u')

    def test_timeout_prints_the_write_out_and_the_handler_is_signal_safe(self):
        a = fetch('-s', '-m', '1', '-w', 'code=%{http_code}' + chr(92) + 'n', SRV.url('/slow'))
        self.assertEqual((a.returncode, a.stdout), (28, b'code=000\n'))
        src = SRC.read_text(encoding="utf-8")
        body = src[src.index('static void on_alarm'):src.index('/* the timer:')]
        for bad in ('printf', 'print_w', 'die(', 'malloc', 'exit(28)'):
            if bad == 'exit(28)':
                self.assertIn('_exit(28)', body)
            else:
                self.assertNotIn(bad, body)

    def test_timeouts_and_connection_errors(self):
        a, b = both('-s', '-m', '1', SRV.url('/slow'))
        self.assertEqual(a.returncode, 28)
        self.assertLess(a.elapsed, 3)
        if b:
            self.assertEqual(b.returncode, 28)
        a, b = both('-s', '--connect-timeout', '2', '--max-time', '5', 'http://127.0.0.1:1/')
        self.assertEqual(a.returncode, 7)
        if b:
            self.assertEqual(b.returncode, 7)
        # Names the resolver refuses by itself (an empty label, a label over 63 characters): exit 6 without a DNS query, so a
        # slow resolver (Docker) cannot turn it into a timeout (28) as 'no-such-host.invalid' did
        for host in ('bad..invalid', 'a' * 70 + '.invalid'):
            a, b = both('-s', '-m', '5', 'http://%s/' % host)
            self.assertEqual(a.returncode, 6, (host, a.stderr))
            if b:
                self.assertEqual(b.returncode, 6, host)

    def test_connect_timeout_on_a_black_hole(self):
        # a listening socket that never accepts, with a full backlog, makes connect wait
        s = socket.socket()
        s.bind(('127.0.0.1', 0))
        s.listen(0)
        port = s.getsockname()[1]
        fill = []
        try:
            for _ in range(8):
                c = socket.socket()
                c.setblocking(False)
                try:
                    c.connect(('127.0.0.1', port))
                except OSError:
                    pass
                fill.append(c)
            a = fetch('-s', '--connect-timeout', '1', 'http://127.0.0.1:%d/' % port, timeout=10)
            self.assertIn(a.returncode, (28, 52, 56))   # 28 where the backlog blocks; an answer-less accept elsewhere
            self.assertLess(a.elapsed, 4)
        finally:
            for c in fill:
                c.close()
            s.close()

    def test_url_edge_cases(self):
        self.assertEqual(fetch('-s', 'http://').returncode, 3)
        self.assertEqual(fetch('-s', 'http://127.0.0.1:99999/').returncode, 3)
        a = fetch('-s', SRV.url('/get?x=a b'))
        self.assertEqual(a.returncode, 0)
        self.assertEqual(LOG[-1]['path'], '/get?x=a%20b')
        a = fetch('-s', 'http://127.0.0.1:%d?x=1' % SRV.port)
        self.assertEqual(LOG[-1]['path'], '/?x=1')

    def test_options_in_a_cluster_and_long_forms(self):
        a = fetch('-sS', '-m5', '--output', os.path.join(TMP, 'o.txt'), '--max-time', '5', SRV.url('/get'))
        self.assertEqual(a.returncode, 0)
        with open(os.path.join(TMP, 'o.txt'), 'rb') as fh:
            self.assertEqual(fh.read(), b'hello')


class Unsupported(unittest.TestCase):
    """3.5.0: no curl to hand over to; what tc100-fetch does not implement fails with exit 2 and one log line"""

    def test_unsupported_things_fail_with_2_and_log_once(self):
        log = os.path.join(TMP, 'fb.log')
        if os.path.exists(log):
            os.unlink(log)
        env = {'TC100_FETCH_LOG': log}
        for args in (['-s', '-X', 'DESCRIBE', 'rtsp://127.0.0.1:554/video0_unicast'],
                     ['-s', '--no-buffer', '--max-time', '5', 'mqtt://h:1883/topic'],
                     ['-s', '--compressed', SRV.url('/get')],
                     ['-s', '-F', 'file=@/etc/hostname', SRV.url('/get')],
                     ['-s', '-d', '@/etc/hostname', SRV.url('/get')],
                     ['-s', '-w', '%{time_total}', SRV.url('/get')],
                     ['-s', 'http://[::1]:80/']):
            a = fetch(*args, env=env)
            self.assertEqual(a.returncode, 2, args)
            self.assertEqual(a.stdout, b'', args)
        self.assertEqual(fetch('-s', '--compressed', SRV.url('/get'), env=env).returncode, 2)
        with open(log, encoding='utf-8') as fh:
            lines = fh.read().splitlines()
        self.assertEqual(len(lines), len(set(lines)), 'each reason is logged once')
        self.assertEqual(len(lines), 5)   # rtsp:// and the IPv6 literal share one reason
        self.assertTrue(any('--compressed' in l for l in lines))
        self.assertFalse(any('-> curl' in l for l in lines), lines)

    def test_notice_never_reaches_stderr_with_s(self):
        env = {'TC100_FETCH_LOG': os.path.join(TMP, 'fb2.log')}
        for args in (['-s', '--compressed', SRV.url('/get')], ['--compressed', '-sS', SRV.url('/get')],
                     ['--compressed', '--silent', SRV.url('/get')]):
            self.assertEqual(fetch(*args, env=env).stderr, b'', args)
        err = fetch('--compressed', SRV.url('/get'), env=env).stderr
        self.assertIn(b'tc100-fetch', err)
        self.assertIn(b'not supported', err)
        with open(os.path.join(TMP, 'fb2.log'), encoding='utf-8') as fh:
            self.assertIn('--compressed', fh.read())      # the log line stays

    def test_no_curl_is_ever_run(self):
        # the variable of the former fallback is ignored: nothing is executed
        stub = os.path.join(TMP, 'stubcurl')
        with open(stub, 'w', encoding='utf-8') as f:
            f.write('#!/bin/sh\necho stub-curl\nexit 9\n')
        os.chmod(stub, 0o755)
        a = fetch('-s', '--compressed', SRV.url('/get'), env={'TC100_FETCH_CURL': stub})
        self.assertEqual((a.returncode, a.stdout), (2, b''))
        self.assertNotIn('execv', read('src/fetch/tc100_fetch.c'))


@unittest.skipUnless(CC and have_mbedtls() and shutil.which('openssl'), 'needs Mbed TLS headers and openssl')
class Tls(Same):
    @classmethod
    def setUpClass(cls):
        d = Path(TMP) / 'tls'
        d.mkdir()
        cls.crt, cls.key = str(d / 'c.pem'), str(d / 'k.pem')
        cls.other = str(d / 'o.pem')
        for crt, key, cn in ((cls.crt, cls.key, 'localhost'), (cls.other, str(d / 'ok.pem'), 'other.test')):
            subprocess.run(['openssl', 'req', '-x509', '-newkey', 'ec', '-pkeyopt', 'ec_paramgen_curve:prime256v1', '-nodes',
                            '-keyout', key, '-out', crt, '-days', '2', '-subj', '/CN=' + cn,
                            '-addext', 'subjectAltName=DNS:' + cn, '-addext', 'basicConstraints=critical,CA:FALSE'],
                           check=True, capture_output=True)
        cls.srv = Srv((cls.crt, cls.key))

    @classmethod
    def tearDownClass(cls):
        cls.srv.httpd.shutdown()

    def u(self, p, host='localhost'):
        return self.srv.url(p, 'https', host)

    def test_https_get_verified_with_cacert(self):
        a, _ = self.assertSame(['-s', '--cacert', self.crt, self.u('/get')])
        self.assertEqual((a.returncode, a.stdout), (0, b'hello'))

    def test_https_post_chunked_and_big(self):
        a, _ = self.assertSame(['-s', '--cacert', self.crt, '-d', 'a=1', self.u('/echo')])
        self.assertEqual(a.stdout, b'POST|application/x-www-form-urlencoded|3|a=1')
        a, _ = self.assertSame(['-s', '--cacert', self.crt, self.u('/chunked')])
        self.assertEqual(a.stdout, b'hello world')
        a = fetch('-s', '--cacert', self.crt, self.u('/big'))
        self.assertEqual(a.stdout, bytes(range(256)) * 4000)

    def test_ca_bundle_from_the_environment(self):
        a = fetch('-s', self.u('/get'), env={'CURL_CA_BUNDLE': self.crt})
        self.assertEqual((a.returncode, a.stdout), (0, b'hello'))

    def test_wrong_ca_is_refused(self):
        a, b = self.assertSame(['-s', '--cacert', self.other, self.u('/get')], out=False)
        self.assertEqual((a.returncode, a.stdout), (60, b''))

    def test_name_mismatch_is_refused(self):
        a, b = self.assertSame(['-s', '--cacert', self.crt, self.u('/get', '127.0.0.1')], out=False)
        self.assertEqual(a.returncode, 60)

    def test_https_to_http_redirect_is_refused(self):
        # [ota-3.5] never down from TLS (curl follows it; no caller needs it, the one-click update must not)
        del LOG[:]
        a = fetch('-s', '-S', '-L', '--cacert', self.crt, '-u', 'me:pw', '-H', 'Authorization: Bearer x', self.u('/redir-http'))
        self.assertEqual((a.returncode, a.stdout), (1, b''))
        self.assertIn(b'Redirect from https to http refused', a.stderr)
        self.assertEqual(len(LOG), 1)		# the plain-HTTP target was never asked
        self.assertIn('authorization', LOG[0]['h'])

    def test_insecure_accepts_anything(self):
        a, _ = self.assertSame(['-s', '-k', self.u('/get', '127.0.0.1')])
        self.assertEqual(a.stdout, b'hello')

    def test_missing_ca_file(self):
        self.assertEqual(fetch('-s', '--cacert', '/nonexistent.pem', self.u('/get')).returncode, 77)

    def test_plain_http_to_a_tls_port_is_an_error(self):
        a = fetch('-s', '-m', '5', 'http://127.0.0.1:%d/get' % self.srv.port)
        self.assertNotEqual(a.returncode, 0)

    def test_tls_server_that_is_not_http(self):
        # a TLS server that hangs up after the handshake: no body, not a hang
        a = fetch('-s', '-m', '5', '--cacert', self.crt, self.u('/truncated'))
        self.assertEqual(a.returncode, 18)


class Wrapper(unittest.TestCase):
    """v3/curl-wrapper.sh: tc100-fetch only since 3.5.0 (no flag file, no curl)."""

    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix='wrap-'))
        (self.d / 'bin').mkdir()
        for n in ('curl', 'tc100-fetch'):
            (self.d / 'bin' / n).write_text('#!/bin/sh\necho "%s $*"\n' % n)
            (self.d / 'bin' / n).chmod(0o755)
        (self.d / 'wrapper.sh').write_text(read('v3/curl-wrapper.sh').replace('/mnt/ext', str(self.d)))

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def call(self, *a):
        return subprocess.run(SH + [str(self.d / 'wrapper.sh')] + list(a), capture_output=True, text=True).stdout.strip()

    def test_tc100_fetch_and_arguments_pass_unchanged(self):
        self.assertEqual(self.call('-s', '-d', 'a b', 'http://x/'), 'tc100-fetch -s -d a b http://x/')

    def test_no_switch_to_curl_left(self):
        w = read('v3/curl-wrapper.sh')
        self.assertNotIn('fetch_curl', w)
        self.assertNotIn('ext/bin/curl', w)
        self.assertEqual([l for l in w.splitlines() if l and not l.startswith('#')], ['exec /mnt/ext/bin/tc100-fetch "$@"'])


class Wiring(unittest.TestCase):
    def test_buildroot_package_follows_httpsd(self):
        mk = read('v3/buildroot/package/tc100-fetch/tc100-fetch.mk')
        ref = read('v3/buildroot/package/tc100-httpsd/tc100-httpsd.mk')
        norm = lambda s: s.replace('fetch', 'X').replace('FETCH', 'X').replace('httpsd', 'X').replace('HTTPSD', 'X')
        build = lambda s: re.search(r'define \w+_BUILD_CMDS.*?endef', norm(s), re.S).group(0)
        strip_inc = lambda s: s.replace(' -I$(BR2_EXTERNAL_TC100_PATH)/../../src/common', '')
        self.assertEqual(strip_inc(build(mk)).replace('tc100_X.c', 'F'), strip_inc(build(ref)).replace('tc100_X.c', 'F'))
        self.assertIn('TC100_FETCH_DEPENDENCIES = mbedtls4', mk)
        self.assertIn('-lmbedtls -lmbedx509 -ltfpsacrypto', mk)
        self.assertIn('package/tc100-fetch/Config.in', read('v3/buildroot/Config.in'))
        self.assertIn('BR2_PACKAGE_TC100_FETCH=y', read('v3/buildroot/configs/tc100_defconfig'))
        # 3.5.0 (roadmap R2): curl and libcurl are no longer built
        self.assertNotRegex(read('v3/buildroot/configs/tc100_defconfig'), r'(?m)^BR2_PACKAGE_LIBCURL')
        self.assertIn('usr/bin/tc100-fetch', read('v3/initramfs-prune.txt').splitlines())
        self.assertIn("'tc100-fetch'", read('scripts/sbom.py'))

    def test_stack_ships_fetch_and_the_wrapper_only(self):
        st = read('v3/build-stack.sh')
        self.assertIn('usr/bin/tc100-fetch', st)
        self.assertNotIn('usr/bin/curl', st)
        self.assertNotIn('ext/lib/libcurl', st)
        self.assertIn('v3/curl-wrapper.sh', st)
        self.assertRegex(st, r'(?m)^for b in curl; do cp "\$REPO/v3/curl-wrapper.sh"')
        self.assertNotIn('usr/bin/curl', read('v3/initramfs-prune.txt').splitlines())

    def test_fetch_curl_switch_is_gone(self):
        self.assertNotRegex(read('config/boot.conf.dist'), r'(?m)^#? ?FETCH_CURL')
        auto = read('v3/autorun-linux66.sh')
        self.assertNotIn('BC_FETCH_CURL', auto)
        self.assertIn('rm -f /tmp/fetch_curl', auto)   # a flag file left by 3.4.x is cleared

    def test_every_caller_goes_through_the_wrapper(self):
        # whep.cgi and time-fallback.sh used to call the real curl directly (PATH or /mnt/ext/bin)
        self.assertIn('CURL=/mnt/bin/curl', read('www/cgi-bin/whep.cgi'))
        self.assertIn('TF_CURL:-/mnt/bin/curl', read('scripts/time-fallback.sh'))
        for rel in ('scripts/notify.sh', 'scripts/telegram-bot-daemon.sh', 'scripts/update-check.sh',
                    'www/cgi-bin/config_exchange.cgi', 'controlscripts/onvif'):
            self.assertIn('/mnt/bin/curl', read(rel), rel)

    def test_source_has_no_heap_allocation(self):
        src = re.sub(r'/\*.*?\*/', '', SRC.read_text(encoding="utf-8"), flags=re.S)
        for fn in ('malloc(', 'calloc(', 'realloc(', 'strdup(', 'alloca('):
            self.assertNotIn(fn, src)

    def test_workflows_watch_the_source(self):
        self.assertIn('src/fetch/**', read('.github/workflows/build-base-rootfs.yml'))
        self.assertIn('tc100-fetch', read('.github/workflows/build-base-rootfs.yml'))


if __name__ == '__main__':
    unittest.main()
