"""[e2e-tests] tc100-httpsd: the 401 lockout holds on a kept-alive TLS connection (real binary, real TLS, HTTP/1.1 keep-alive).

The lockout (-L / TC100_WEB_LOCKOUT=1, HTTPSD_LOCK_FAILS = 10 wrong logins per address) was once only checked at accept:
a connection kept alive could go on guessing from an address that had just been locked. The fix (conn_reset_for_next_request)
refuses the next request of a blocked address and drops a pipelined tail. This module proves it end to end: a fake backend
counts the requests that reach it, and after the 10th wrong login, on the SAME TLS connection,
 - the 11th request is not answered (the connection is closed) and the backend never sees it,
 - the same with 12 requests sent in one write (pipelining),
 - a new connection from the locked address is refused at accept.
The connection comes from the host's own non-loopback IPv4 address (an address of eth0, or of any interface): 127/8 is
exempt from the lockout by design (httpsd_http.h), so a test from 127.0.0.1 would prove nothing; 127.0.0.2 is exempt too.
Nothing is changed in the daemon for the test (no flag turning the exemption off): the address is picked with a UDP
connect() (no packet is sent). Skipped without HTTPSD_BIN (the Mbed TLS host build of tests/docker/whep-interop.sh, where
this module runs after tests/httpsd_interop.py) or without a non-loopback address (container with `--network none`).
A control test checks that 127.0.0.1 is never locked, so a daemon that locks nobody cannot pass the first one.
"""
import base64
import http.server
import os
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from httpsd_interop import free_port, read_http_response  # noqa: E402

BIN = os.environ.get('HTTPSD_BIN')
LOCK_FAILS = 10   # HTTPSD_LOCK_FAILS in src/httpsd/httpsd_http.h
GOOD = 'Basic ' + base64.b64encode(b'root:right').decode()


def local_ip():
    """a non-loopback IPv4 address of this host, or None (a UDP connect sends nothing)"""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(('192.0.2.1', 9))
        ip = s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()
    return None if ip.startswith('127.') or ip == '0.0.0.0' else ip


class Backend(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    hits = []                      # (path, authorization) of every request that reached the backend
    lock = threading.Lock()

    def log_message(self, fmt, *args):
        pass

    def do_GET(self):
        with Backend.lock:
            Backend.hits.append((self.path, self.headers.get('Authorization')))
        if self.path == '/secret' and self.headers.get('Authorization') == GOOD:
            body, code = b'secret', 200
        elif self.path == '/secret':
            body, code = b'', 401
        else:
            body, code = b'open', 200
        self.send_response(code)
        if code == 401:
            self.send_header('WWW-Authenticate', 'Basic realm="tc100"')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@unittest.skipUnless(BIN and os.path.exists(BIN), 'HTTPSD_BIN not provided')
class KeepAliveLockout(unittest.TestCase):
    def setUp(self):
        self.ip = local_ip()
        if not self.ip:
            self.skipTest('no non-loopback IPv4 address (127/8 is exempt from the lockout)')
        Backend.hits = []
        self.tmp = Path(tempfile.mkdtemp(prefix='httpsd-lock-'))
        self.be_port, self.tls_port = free_port(), free_port()
        self.srv = http.server.ThreadingHTTPServer(('127.0.0.1', self.be_port), Backend)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        env = dict(os.environ, TC100_NET_ALLOW='0.0.0.0/0')   # a CI runner may hold a public address
        self.proc = subprocess.Popen([BIN, '-p', str(self.tls_port), '-b', str(self.be_port), '-c', str(self.tmp),
                                      '-H', 'camtest', '-I', '127.0.0.1', '-n', '0', '-L', '-d'],
                                     env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        deadline = time.time() + 10
        while time.time() < deadline:
            cert = self.tmp / 'https-cert.pem'
            if cert.is_file() and b'END CERTIFICATE' in cert.read_bytes():
                try:
                    socket.create_connection(('127.0.0.1', self.tls_port), timeout=0.5).close()
                    break
                except OSError:
                    pass
            if self.proc.poll() is not None:
                self.fail('tc100-httpsd exited early: ' + self.proc.stderr.read().decode())
            time.sleep(0.05)
        self.ctx = ssl.create_default_context(cafile=str(self.tmp / 'https-cert.pem'))
        self.ctx.minimum_version = ssl.TLSVersion.TLSv1_2

    def tearDown(self):
        if getattr(self, 'proc', None) and self.proc.poll() is None:
            self.proc.terminate()
            self.proc.wait(5)
        if getattr(self, 'proc', None):
            self.proc.stdout.close()
            self.proc.stderr.close()
        if getattr(self, 'srv', None):
            self.srv.shutdown()
            self.srv.server_close()
        if getattr(self, 'tmp', None):
            for p in self.tmp.iterdir():
                p.unlink(missing_ok=True)
            self.tmp.rmdir()

    def connect(self, ip=None):
        ip = ip or self.ip
        raw = socket.create_connection((ip, self.tls_port), timeout=5)
        return self.ctx.wrap_socket(raw, server_hostname='camtest.local')

    @staticmethod
    def req(auth='Basic ' + base64.b64encode(b'root:wrong').decode(), path='/secret'):
        return ('GET %s HTTP/1.1\r\nHost: camtest\r\nAuthorization: %s\r\n\r\n' % (path, auth)).encode()

    @staticmethod
    def dead(s, wait=3):
        """True when the peer closed (or reset) the TLS connection without sending anything more"""
        s.settimeout(wait)
        try:
            return s.recv(1) == b''
        except (ssl.SSLError, OSError):
            return True

    def secret_hits(self):
        return [h for h in Backend.hits if h[0] == '/secret']

    def test_sanity_good_login_and_wrong_login_reach_the_backend(self):
        with self.connect() as s:
            s.sendall(self.req(GOOD))
            st, _, body = read_http_response(s)
            self.assertEqual((st, body), (200, b'secret'))
            s.sendall(self.req())
            self.assertEqual(read_http_response(s)[0], 401)
        self.assertEqual(len(self.secret_hits()), 2)

    def test_wrong_logins_on_one_keepalive_connection_end_the_connection(self):
        with self.connect() as s:
            for i in range(LOCK_FAILS):
                s.sendall(self.req())
                st, hdrs, _ = read_http_response(s)
                self.assertEqual(st, 401, 'request %d' % i)
                if i < LOCK_FAILS - 1:   # until the lockout trips the connection stays alive
                    self.assertEqual(hdrs.get('connection'), 'keep-alive', 'request %d' % i)
            self.assertEqual(len(self.secret_hits()), LOCK_FAILS)
            # the 11th request, with the RIGHT password even: the address is locked, nothing is answered or forwarded
            try:
                s.sendall(self.req(GOOD))
            except (ssl.SSLError, OSError):
                pass
            self.assertTrue(self.dead(s), 'the connection of a locked address still answers')
        time.sleep(0.3)
        self.assertEqual(len(self.secret_hits()), LOCK_FAILS, 'a request reached the backend after the lockout')
        self.assertNotIn(GOOD, [h[1] for h in Backend.hits])
        # and a new connection from the same address is refused at accept
        with self.assertRaises((ssl.SSLError, OSError)):
            with self.connect() as s2:
                s2.sendall(self.req(GOOD))
                if not s2.recv(1):
                    raise OSError('closed')
        self.assertEqual(len(self.secret_hits()), LOCK_FAILS)

    def test_requests_without_a_login_never_lock(self):
        # the 401 that asks for the login is not a wrong login (2026-12-24: a script without password locked its machine)
        bare = b'GET /secret HTTP/1.1\r\nHost: camtest\r\n\r\n'
        with self.connect() as s:
            for i in range(3 * LOCK_FAILS):
                s.sendall(bare)
                self.assertEqual(read_http_response(s)[0], 401, 'request %d' % i)
            for i in range(LOCK_FAILS - 1):                    # wrong logins still count, from zero
                s.sendall(self.req())
                self.assertEqual(read_http_response(s)[0], 401)
            s.sendall(self.req(GOOD))
            self.assertEqual(read_http_response(s)[0], 200)
            s.sendall(self.req())
            self.assertEqual(read_http_response(s)[0], 401)    # the 10th wrong one
            self.assertTrue(self.dead(s))

    def test_pipelined_requests_after_the_lockout_are_dropped(self):
        n = LOCK_FAILS + 2
        with self.connect() as s:
            s.sendall(self.req() * (n - 1) + self.req(GOOD))   # one write: the right login comes last
            got = 0
            s.settimeout(5)
            try:
                for _ in range(n):
                    st, _, _ = read_http_response(s)
                    self.assertEqual(st, 401)
                    got += 1
            except (AssertionError, ssl.SSLError, OSError, ValueError):
                pass                                           # the connection is closed before all are answered
            self.assertLessEqual(got, LOCK_FAILS, 'answers after the lockout')
        time.sleep(0.3)
        self.assertLessEqual(len(self.secret_hits()), LOCK_FAILS)
        self.assertNotIn(GOOD, [h[1] for h in Backend.hits])

    def test_other_address_is_not_locked(self):
        # the lock is per address: 127.0.0.1 (exempt) keeps working while self.ip is locked
        with self.connect() as s:
            for _ in range(LOCK_FAILS):
                s.sendall(self.req())
                read_http_response(s)
        with self.connect('127.0.0.1') as s:
            s.sendall(self.req(GOOD))
            self.assertEqual(read_http_response(s)[0], 200)

    def test_control_loopback_is_never_locked(self):
        # 127/8 is exempt by design: 3 x the limit of wrong logins, the connection and the next login still work
        with self.connect('127.0.0.1') as s:
            for _ in range(LOCK_FAILS * 3):
                s.sendall(self.req())
                self.assertEqual(read_http_response(s)[0], 401)
            s.sendall(self.req(GOOD))
            self.assertEqual(read_http_response(s)[0], 200)


if __name__ == '__main__':
    unittest.main()
