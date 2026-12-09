"""[e2e-tests] PWA open paths end to end: the real httpfront in front of a real busybox httpd, over real TCP.

httpfront is a freestanding ARM program (raw syscalls, no host build exists), so it is built with arm-linux-gnueabi-gcc and
run under qemu-arm, as tests/test_httpfront_qemu.py does; busybox httpd is the host's (`busybox-static`): qemu-user hands
the execve of a native program to the host kernel. Skipped without arm gcc, qemu-arm or a busybox with the httpd applet
(the regression shards have no qemu-arm; the "host-tests-extra" job and `local-ci.sh cross` run it and treat a skip as a
failure).

Set-up as on the camera: v3/linux66-sd/web-auth (only its two paths and /dev/console are redirected) writes the main
configuration (a "/:root:<hash>" login line + media types) and the open one (media types only); httpfront picks the open
one for exactly the three paths of src/httpfront/openpaths.h (TC100_HTTPD_OPEN_CONF). busybox httpd reads the main one at
/etc/httpd.conf, which a test cannot write: TC100_HTTPD_BIN is a two-line wrapper that adds `-c <main conf>` when httpfront
passes none (the open conf arrives as its own -c), which is the same thing by another path.
Asserted: the three paths answer 200 with their content type (GET and HEAD) without credentials; everything else, and every
look-alike of the three (query string, double slash, case, %-encodings, absolute-form target, a folder, a CGI), is refused with
401 (a folder may answer 404 without content) and never carries the protected content; a protected request pipelined after
an open one on the same connection is never served; with the credentials index.html and the CGI are served; with the open
conf missing nothing protected is ever served (401, an empty reply or a close).
"""
import base64
import os
import shutil
import socket
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CC = shutil.which('arm-linux-gnueabi-gcc')
QEMU = shutil.which('qemu-arm') or shutil.which('qemu-arm-static')
BUSYBOX = shutil.which('busybox')
SH = ['busybox', 'ash'] if BUSYBOX else ['sh']
PASSWORD = 'e2e-test-pass'            # a throw-away value of this test
AUTH = 'Basic ' + base64.b64encode(('root:' + PASSWORD).encode()).decode()
SECRET = b'PROTECTED-INDEX-MARKER'
CGI_MARK = b'PROTECTED-CGI-MARKER'
PNG = b'\x89PNG\r\n\x1a\n' + b'icon192' * 8
PNG2 = b'\x89PNG\r\n\x1a\n' + b'icon512' * 8
MANIFEST = b'{"name":"TC100","icons":[{"src":"icons/icon-192.png"},{"src":"icons/icon-512.png"}]}'

OPEN = {'/manifest.webmanifest': ('application/manifest+json', MANIFEST),
        '/icons/icon-192.png': ('image/png', PNG),
        '/icons/icon-512.png': ('image/png', PNG2)}


def has_httpd():
    if not BUSYBOX:
        return False
    r = subprocess.run([BUSYBOX, 'httpd', '--help'], capture_output=True, text=True)
    return 'httpd' in (r.stdout + r.stderr).lower() and 'not found' not in (r.stdout + r.stderr).lower()


def port_free():
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    p = s.getsockname()[1]
    s.close()
    return p


def raw(port, data, wait=4.0):
    """send `data` on one TCP connection, read until the peer closes (or `wait` seconds of silence)"""
    s = socket.create_connection(('127.0.0.1', port), timeout=5)
    out = b''
    try:
        s.sendall(data)
        s.settimeout(wait)
        while True:
            try:
                c = s.recv(65536)
            except (socket.timeout, ConnectionError):
                break
            if not c:
                break
            out += c
    finally:
        s.close()
    return out


def parse(resp):
    """(status, {lower-cased header: value}, body) of the FIRST response in `resp`; status 0 for an empty reply"""
    if not resp.startswith(b'HTTP/'):
        return 0, {}, resp
    head, _, body = resp.partition(b'\r\n\r\n')
    lines = head.decode('latin1').split('\r\n')
    hd = {}
    for l in lines[1:]:
        if ':' in l:
            k, v = l.split(':', 1)
            hd[k.strip().lower()] = v.strip()
    return int(lines[0].split()[1]), hd, body


def get(port, target, method='GET', auth=None, extra=''):
    req = '%s %s HTTP/1.1\r\nHost: camera\r\n%sConnection: close\r\n%s\r\n' % (
        method, target, ('Authorization: %s\r\n' % auth) if auth else '', extra)
    return raw(port, req.encode())


@unittest.skipUnless(CC and QEMU and has_httpd(), 'needs arm-linux-gnueabi-gcc, qemu-arm and busybox with httpd')
class PwaOpenPaths(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix='hf-e2e-'))
        cls.bin = cls.tmp / 'httpfront'
        flags = ['-fno-stack-protector' if os.environ.get('HARDEN') == '0' else '-fstack-protector-strong']
        subprocess.run([CC, '-Os', '-Wall', '-Werror'] + flags + ['-marm', '-march=armv5te', '-nostdlib', '-static',
                        '-fno-builtin', '-fno-pic', '-no-pie', '-s', str(ROOT / 'src/httpfront/httpfront.c'), '-o',
                        str(cls.bin)], check=True)
        # the document root of the camera (www/ + the CGI directory)
        cls.www = cls.tmp / 'www'
        (cls.www / 'icons').mkdir(parents=True)
        (cls.www / 'cgi-bin').mkdir()
        (cls.www / 'index.html').write_bytes(b'<html>' + SECRET + b'</html>')
        (cls.www / 'manifest.webmanifest').write_bytes(MANIFEST)
        (cls.www / 'icons' / 'icon-192.png').write_bytes(PNG)
        (cls.www / 'icons' / 'icon-512.png').write_bytes(PNG2)
        (cls.www / 'icons' / 'secret.png').write_bytes(b'\x89PNG' + SECRET)
        cgi = cls.www / 'cgi-bin' / 'state.cgi'
        cgi.write_bytes(b'#!/bin/sh\nprintf "Content-Type: text/plain\\r\\n\\r\\n"\necho ' + CGI_MARK + b'\n')
        cgi.chmod(0o755)
        # the configurations, written by the real web-auth
        s = (ROOT / 'v3/linux66-sd/web-auth').read_text(encoding='utf-8')
        cls.conf, cls.open_conf = cls.tmp / 'httpd.conf', cls.tmp / 'httpd-open.conf'
        s = s.replace('/etc/httpd-open.conf', str(cls.open_conf)).replace('/etc/httpd.conf', str(cls.conf))
        s = s.replace('/dev/console', '/dev/null').replace('/mnt/config/user.pwd', str(cls.tmp / 'none'))
        (cls.tmp / 'web-auth').write_text(s, encoding='utf-8', newline='\n')
        # busybox must be found as "httpd": a PATH entry for the applet used by `httpd -m` in web-auth
        bindir = cls.tmp / 'bin'
        bindir.mkdir()
        (bindir / 'httpd').symlink_to(BUSYBOX)
        cls.env = {'PATH': '%s:%s' % (bindir, os.environ.get('PATH', '/usr/bin:/bin'))}
        r = subprocess.run(SH + [str(cls.tmp / 'web-auth'), PASSWORD], capture_output=True, text=True, env=cls.env)
        assert r.returncode == 0, r.stderr
        assert '/:root:' in cls.conf.read_text() and '/:' not in cls.open_conf.read_text()
        wrapper = cls.tmp / 'httpd-wrapper'
        wrapper.write_text('#!/bin/sh\ncase " $* " in *" -c "*) ;; *) set -- "$@" -c "$E2E_MAIN_CONF" ;; esac\n'
                           'exec %s httpd "$@"\n' % BUSYBOX, encoding='utf-8', newline='\n')
        wrapper.chmod(0o755)
        cls.wrapper = wrapper

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def start(self, open_conf=None):
        self.port = port_free()
        env = {'PATH': os.environ.get('PATH', '/usr/bin:/bin'), 'TC100_HTTPD_BIN': str(self.wrapper),
               'E2E_MAIN_CONF': str(self.conf), 'TC100_HTTPD_OPEN_CONF': str(open_conf or self.open_conf)}
        self.proc = subprocess.Popen([QEMU, str(self.bin), '-p', str(self.port), '-h', str(self.www)], env=env)
        self.addCleanup(self.stop)
        for _ in range(50):
            try:
                socket.create_connection(('127.0.0.1', self.port), timeout=1).close()
                break
            except OSError:
                time.sleep(0.1)
        else:
            self.fail('httpfront did not start')
        time.sleep(2.3)                                   # the probe connection above times out and is reaped

    def stop(self):
        self.proc.kill()
        self.proc.wait(5)

    def refused(self, resp, what, allow404=False):
        st, hd, body = parse(resp)
        if os.environ.get('E2E_DEBUG'):
            print('E2E', what, st)
        ok = (401,) + ((400, 403, 404) if allow404 else ())   # a folder, a path with no file, absolute-form: busybox answers before the login
        self.assertIn(st, ok, '%s: %r' % (what, resp[:200]))
        for marker in (SECRET, CGI_MARK, PNG, PNG2, MANIFEST):
            self.assertNotIn(marker, resp, '%s leaked protected content' % what)
        if st == 401:
            self.assertIn('www-authenticate', hd, what)
        if st in (400, 403, 404):   # busybox's own error page, none of the protected files
            self.assertIn(str(st).encode(), body, what)

    def test_open_paths_without_credentials(self):
        self.start()
        for path, (ctype, content) in OPEN.items():
            st, hd, body = parse(get(self.port, path))
            self.assertEqual(st, 200, path)
            self.assertEqual(hd.get('content-type'), ctype, path)
            self.assertEqual(body, content, path)
            st, hd, body = parse(get(self.port, path, method='HEAD'))
            self.assertEqual(st, 200, 'HEAD ' + path)
            self.assertEqual(hd.get('content-type'), ctype, 'HEAD ' + path)
            # (busybox httpd sends the body of a HEAD reply too: not asserted, the length and type are what matter)
            self.assertEqual(hd.get('content-length'), str(len(content)), 'HEAD ' + path)

    def test_everything_else_needs_the_login(self):
        self.start()
        for target in ('/index.html', '/cgi-bin/state.cgi', '/icons/secret.png', '/icons/icon-1024.png',
                       '/manifest.webmanifest?x=1', '/icons/icon-192.png?x=1', '/manifest.webmanifest/',
                       '//manifest.webmanifest', '//icons/icon-192.png', '/MANIFEST.webmanifest',
                       '/Icons/icon-192.png', '/icons/ICON-192.PNG', '/manifest.webmanifest.bak',
                       '/%6danifest.webmanifest', '/manifest%2ewebmanifest', '/icons/icon-192%2epng',
                       '/icons/%69con-192.png', '/icons/../index.html', '/icons/icon-192.png/../../index.html',
                       '/%2e/manifest.webmanifest', '/icons%2ficon-192.png', '/manifest.webmanifest%00.html',
                       '/./index.html', '/icons/./icon-192.png', '/cgi-bin/../index.html'):
            for method in ('GET', 'HEAD'):
                self.refused(get(self.port, target, method=method), '%s %s' % (method, target), allow404=True)
        # a folder: 401 without the login (404 without content is acceptable too)
        for target in ('/icons/', '/icons', '/cgi-bin/'):
            self.refused(get(self.port, target), 'GET ' + target, allow404=True)
        # absolute-form request target (RFC 9112 section 3.2.2)
        for target in ('http://camera/manifest.webmanifest', 'http://camera/index.html', 'http://camera//manifest.webmanifest'):
            self.refused(get(self.port, target), 'GET ' + target, allow404=True)
        # other methods on an open path
        for method in ('POST', 'PUT', 'DELETE', 'OPTIONS'):
            resp = get(self.port, '/manifest.webmanifest', method=method)
            self.assertNotEqual(parse(resp)[0], 200, method)
            self.assertNotIn(MANIFEST, resp, method)
        # a wrong login is not better than none
        self.refused(get(self.port, '/index.html', auth='Basic ' + base64.b64encode(b'root:wrong').decode()), 'wrong login')
        self.refused(get(self.port, '/index.html', auth='Bearer nothing'), 'bearer')

    def test_credentials_open_everything(self):
        self.start()
        st, _, body = parse(get(self.port, '/index.html', auth=AUTH))
        self.assertEqual(st, 200)
        self.assertIn(SECRET, body)
        st, _, body = parse(get(self.port, '/cgi-bin/state.cgi', auth=AUTH))
        self.assertEqual((st, body.strip()), (200, CGI_MARK))
        # the open paths do not mind a login being sent
        self.assertEqual(parse(get(self.port, '/manifest.webmanifest', auth=AUTH))[0], 200)

    def test_second_request_on_the_connection_is_never_served_without_login(self):
        self.start()
        for first in ('/manifest.webmanifest', '/icons/icon-192.png', '/index.html'):
            for second in ('/index.html', '/cgi-bin/state.cgi', '/icons/secret.png'):
                for method in ('GET', 'HEAD'):
                    one = 'GET %s HTTP/1.1\r\nHost: camera\r\n\r\n' % first
                    two = '%s %s HTTP/1.1\r\nHost: camera\r\nConnection: close\r\n\r\n' % (method, second)
                    # pipelined in one write, then the two requests one after the other on the same socket
                    for resp in (raw(self.port, (one + two).encode()), self.sequential(one, two)):
                        self.assertNotIn(SECRET, resp, (first, second))
                        self.assertNotIn(CGI_MARK, resp, (first, second))
                        self.assertNotIn(b'\x89PNG\x89PNG', resp)
                        self.assertNotIn(b'\x89PNG' + SECRET, resp, (first, second))
                        # the first answer is what its own path gets
                        self.assertEqual(parse(resp)[0], 200 if first in OPEN else 401, (first, second, resp[:120]))
                        # any second answer on this connection is a refusal, never a 200
                        n = resp.count(b'HTTP/1.')
                        self.assertLessEqual(n, 2, (first, second))
                        if n == 2:
                            second_resp = resp[resp.index(b'HTTP/1.', 10):]
                            self.assertEqual(parse(second_resp)[0], 401, (first, second))

    def sequential(self, one, two):
        s = socket.create_connection(('127.0.0.1', self.port), timeout=5)
        out = b''
        try:
            s.sendall(one.encode())
            s.settimeout(1.5)
            try:
                while True:
                    c = s.recv(65536)
                    if not c:
                        break
                    out += c
            except (socket.timeout, ConnectionError):
                pass
            try:
                s.sendall(two.encode())
                s.settimeout(3.0)
                while True:
                    c = s.recv(65536)
                    if not c:
                        break
                    out += c
            except (socket.timeout, ConnectionError, BrokenPipeError):
                pass
        finally:
            s.close()
        return out

    def test_open_conf_missing_never_exposes_anything_protected(self):
        self.start(open_conf=self.tmp / 'does-not-exist.conf')
        for path in OPEN:
            resp = get(self.port, path)
            st = parse(resp)[0]
            # today: 401 or nothing (the fallback another branch may add can serve the file with its own content
            # type: that is the open content, still never anything protected)
            self.assertIn(st, (0, 200, 401, 403, 404, 500, 503), path)
            if st == 200:
                self.assertIn(parse(resp)[2], (MANIFEST, PNG, PNG2), path)
            for marker in (SECRET, CGI_MARK):
                self.assertNotIn(marker, resp, path)
        for target in ('/index.html', '/cgi-bin/state.cgi', '/icons/secret.png'):
            self.refused(get(self.port, target), target)
        self.assertEqual(parse(get(self.port, '/index.html', auth=AUTH))[0], 200)


if __name__ == '__main__':
    unittest.main()
