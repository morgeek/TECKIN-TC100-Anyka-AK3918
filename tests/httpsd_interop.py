"""Real TLS + HTTP/1.1 Keep-Alive + session-ticket interop test for tc100-httpsd (runs in whep-interop CI)."""
import http.server
import os
import socket
import ssl
import stat
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path

BIN = os.environ.get('HTTPSD_BIN')


def free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(('127.0.0.1', 0))
    p = s.getsockname()[1]
    s.close()
    return p


class BackendHandler(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    seen_proto = None
    seen_xff = None
    seen_names = []

    def log_message(self, fmt, *args):
        pass

    def do_GET(self):
        BackendHandler.seen_proto = self.headers.get('X-Forwarded-Proto')
        BackendHandler.seen_xff = self.headers.get('X-Forwarded-For')
        BackendHandler.seen_names = list(self.headers.keys())
        if self.path == '/index.html':
            body = b'<h1>TC100</h1>'
            self.send_response(200)
            self.send_header('Content-Type', 'text/html')
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Connection', 'close')
            self.end_headers()
            self.wfile.write(body)
        elif self.path == '/cgi-bin/state.cgi':
            # Deliberately omit Content-Length and force raw HTTP/1.0 response to test chunked Keep-Alive upgrade
            self.wfile.write(b'HTTP/1.0 200 OK\r\nContent-Type: application/json\r\n\r\n{"ok":true}')
            self.wfile.flush()
            self.close_connection = True
        elif self.path == '/cgi-bin/currentpic.cgi':
            # BusyBox httpd CGI emits bare LF headers after the status line
            self.wfile.write(b'HTTP/1.1 200 OK\r\nContent-type: image/jpeg\nCache-Control: no-store\n\n\xff\xd8\xff\xe0FAKEJPEG')
            self.wfile.flush()
            self.close_connection = True
        else:
            self.send_response(404)
            self.send_header('Content-Length', '0')
            self.end_headers()

    def do_POST(self):
        n = int(self.headers.get('Content-Length', '0'))
        data = self.rfile.read(n)
        if len(data) < n:  # cut by httpsd (slow body): nobody to answer
            self.close_connection = True
            return
        self.send_response(200)
        self.send_header('Content-Type', 'text/plain')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def read_http_response(sock):
    buf = b''
    while b'\r\n\r\n' not in buf:
        chunk = sock.recv(4096)
        if not chunk:
            raise AssertionError('EOF before response headers')
        buf += chunk
    hdr_raw, rest = buf.split(b'\r\n\r\n', 1)
    lines = hdr_raw.decode('latin1').split('\r\n')
    status = int(lines[0].split()[1])
    hdrs = {}
    for line in lines[1:]:
        if ':' in line:
            k, v = line.split(':', 1)
            hdrs[k.strip().lower()] = v.strip()

    if hdrs.get('transfer-encoding', '').lower() == 'chunked':
        body = b''
        while True:
            while b'\r\n' not in rest:
                rest += sock.recv(4096)
            sz_line, rest = rest.split(b'\r\n', 1)
            sz = int(sz_line.split(b';', 1)[0], 16)
            if sz == 0:
                while not rest.startswith(b'\r\n'):
                    if len(rest) >= 2:
                        break
                    rest += sock.recv(4096)
                break
            while len(rest) < sz + 2:
                rest += sock.recv(4096)
            body += rest[:sz]
            rest = rest[sz + 2:]
        return status, hdrs, body

    cl = int(hdrs.get('content-length', '0'))
    while len(rest) < cl:
        rest += sock.recv(4096)
    return status, hdrs, rest[:cl]


@unittest.skipUnless(BIN and os.path.exists(BIN), 'HTTPSD_BIN not provided')
class HttpsdInteropTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='httpsd-interop-'))
        self.be_port = free_port()
        self.tls_port = free_port()
        self.srv = http.server.ThreadingHTTPServer(('127.0.0.1', self.be_port), BackendHandler)
        self.srv_thread = threading.Thread(target=self.srv.serve_forever, daemon=True)
        self.srv_thread.start()
        self.proc = subprocess.Popen(
            [
                BIN,
                '-p', str(self.tls_port),
                '-b', str(self.be_port),
                '-c', str(self.tmp),
                '-H', 'camtest',
                '-I', '127.0.0.1',
                '-n', '0',
                '-d',
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        deadline = time.time() + 10.0
        while time.time() < deadline:
            if (self.tmp / 'https-cert.pem').exists():
                try:
                    with socket.create_connection(('127.0.0.1', self.tls_port), timeout=0.5):
                        break
                except OSError:
                    pass
            if self.proc.poll() is not None:
                raise AssertionError(f'tc100-httpsd exited early: {self.proc.stderr.read().decode()}')
            time.sleep(0.05)

    def tearDown(self):
        if self.proc.poll() is None:
            self.proc.terminate()
            self.proc.wait(timeout=5)
        self.srv.shutdown()
        self.srv.server_close()
        for p in self.tmp.iterdir():
            p.unlink(missing_ok=True)
        self.tmp.rmdir()

    def test_keepalive_chunked_and_resumption(self):
        cert = self.tmp / 'https-cert.pem'
        key = self.tmp / 'https-key.pem'
        self.assertTrue(cert.exists() and key.exists())
        self.assertEqual(stat.S_IMODE(key.stat().st_mode), 0o600)

        ctx = ssl.create_default_context(cafile=str(cert))
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2

        # 1. Single TLS socket handles fixed CL + CGI without CL (chunked) + POST body via Keep-Alive
        with socket.create_connection(('127.0.0.1', self.tls_port), timeout=5) as raw:
            with ctx.wrap_socket(raw, server_hostname='camtest.local') as s:
                cipher = s.cipher()
                self.assertIn(cipher[1], ('TLSv1.2', 'TLSv1.3'))
                s.sendall(b'GET /index.html HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n')
                st, hdrs, body = read_http_response(s)
                self.assertEqual(st, 200)
                self.assertEqual(body, b'<h1>TC100</h1>')
                self.assertEqual(BackendHandler.seen_proto, 'https')
                self.assertEqual(BackendHandler.seen_xff, '127.0.0.1')

                s.sendall(b'GET /cgi-bin/state.cgi HTTP/1.1\r\nHost: camtest.local\r\n\r\n')
                st2, hdrs2, body2 = read_http_response(s)
                self.assertEqual(st2, 200)
                self.assertEqual(hdrs2.get('transfer-encoding'), 'chunked')
                self.assertEqual(hdrs2.get('connection'), 'keep-alive')
                self.assertEqual(body2, b'{"ok":true}')

                s.sendall(b'GET /cgi-bin/currentpic.cgi HTTP/1.1\r\nHost: camtest.local\r\n\r\n')
                st2b, hdrs2b, body2b = read_http_response(s)
                self.assertEqual(st2b, 200)
                self.assertEqual(hdrs2b.get('content-type'), 'image/jpeg')
                self.assertEqual(hdrs2b.get('transfer-encoding'), 'chunked')
                self.assertEqual(body2b, b'\xff\xd8\xff\xe0FAKEJPEG')

                payload = b'key=value&action=save'
                s.sendall(
                    f'POST /cgi-bin/echo.cgi HTTP/1.1\r\nHost: camtest\r\nContent-Length: {len(payload)}\r\n\r\n'.encode()
                    + payload
                )
                st3, _, body3 = read_http_response(s)
                self.assertEqual(st3, 200)
                self.assertEqual(body3, payload)
                saved_session = s.session

        # 2. Second connection reuses session ticket / session cache without full ECDHE handshake
        with socket.create_connection(('127.0.0.1', self.tls_port), timeout=5) as raw2:
            with ctx.wrap_socket(raw2, server_hostname='camtest.local', session=saved_session) as s2:
                self.assertTrue(s2.session_reused)
                s2.sendall(b'GET /index.html HTTP/1.1\r\nHost: camtest.local\r\nConnection: close\r\n\r\n')
                st4, _, body4 = read_http_response(s2)
                self.assertEqual(st4, 200)
                self.assertEqual(body4, b'<h1>TC100</h1>')

    # [httpsd-1203] the audit fixes against the real binary (default -m 6: 3 connections per address)
    def _ctx(self):
        cert = self.tmp / 'https-cert.pem'
        for _ in range(20):
            if cert.is_file() and b'END CERTIFICATE' in cert.read_bytes():
                break
            time.sleep(0.05)
        ctx = ssl.create_default_context(cafile=str(cert))
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        return ctx

    def _tls(self, ctx, src='127.0.0.1'):
        raw = socket.create_connection(('127.0.0.1', self.tls_port), timeout=5, source_address=(src, 0))
        return ctx.wrap_socket(raw, server_hostname='camtest.local')

    @staticmethod
    def _closed(s, wait=2):
        s.settimeout(wait)
        try:
            return s.recv(1) == b''
        except (ssl.SSLError, OSError):
            return True

    def _get(self, s, close=False):
        s.sendall(b'GET /index.html HTTP/1.1\r\nHost: camtest\r\n' + (b'Connection: close\r\n' if close else b'') + b'\r\n')
        return read_http_response(s)

    def test_chunked_request_gets_411(self):
        # AU-15: a chunked body was lost (read as a new request); now 411 and close
        with self._tls(self._ctx()) as s:
            s.sendall(b'POST /cgi-bin/echo.cgi HTTP/1.1\r\nHost: camtest\r\nTransfer-Encoding: chunked\r\n\r\n'
                      b'5\r\nhello\r\n0\r\n\r\n')
            st, hdrs, _ = read_http_response(s)
            self.assertEqual(st, 411)
            self.assertEqual(hdrs.get('connection'), 'close')

    def test_forwarded_spellings_do_not_reach_backend(self):
        # AU-04: busybox httpd maps "X_Forwarded-For" to HTTP_X_FORWARDED_FOR as well: stripped, only ours is left
        with self._tls(self._ctx()) as s:
            s.sendall(b'GET /index.html HTTP/1.1\r\nHost: camtest\r\nX_Forwarded-For: 6.6.6.6\r\n'
                      b'x-forwarded-for: 7.7.7.7\r\nConnection: close\r\n\r\n')
            st, _, _ = read_http_response(s)
            self.assertEqual(st, 200)
        names = [n.lower().replace('_', '-') for n in BackendHandler.seen_names]
        self.assertEqual(names.count('x-forwarded-for'), 1, BackendHandler.seen_names)
        self.assertEqual(BackendHandler.seen_xff, '127.0.0.1')

    # AU-02 (review of 909b902e): free slots go to anyone; the per-address share (6 slots -> 3) applies only with the
    # table full. A second address is 127.0.0.2 (all of 127/8 is loopback on Linux).
    def test_one_address_uses_every_free_slot(self):
        ctx = self._ctx()
        conns = [self._tls(ctx) for _ in range(6)]
        try:
            for s in conns:
                self.assertEqual(self._get(s)[0], 200)        # all six kept alive, the share (3) does not apply
            with self._tls(ctx) as s:                         # table full: its own oldest idle connection makes room
                self.assertEqual(self._get(s, close=True)[0], 200)
            self.assertTrue(self._closed(conns[0]), 'the oldest idle connection was not the one closed')
        finally:
            for s in conns:
                s.close()

    def test_full_table_second_address_reclaims_idle_of_over_share(self):
        ctx = self._ctx()
        conns = [self._tls(ctx) for _ in range(6)]
        try:
            time.sleep(0.3)
            with self._tls(ctx, '127.0.0.2') as s:
                self.assertEqual(self._get(s, close=True)[0], 200)
            self.assertTrue(self._closed(conns[0]))
        finally:
            for s in conns:
                s.close()

    def test_trickling_headers_on_every_slot_cut_at_10s(self):
        ctx = self._ctx()
        held = [self._tls(ctx) for _ in range(6)]
        try:
            for h in held:
                h.sendall(b'G')
            time.sleep(0.5)
            with self.assertRaises((ssl.SSLError, OSError)):  # nothing idle to reclaim: the other host is refused
                extra = self._tls(ctx, '127.0.0.2')
                extra.settimeout(3)
                extra.sendall(b'GET /index.html HTTP/1.1\r\nHost: camtest\r\n\r\n')
                if not extra.recv(1):
                    raise OSError('closed')
            t0 = time.time()
            trickle = held[0]
            trickle.settimeout(1.0)
            got = b''
            while time.time() - t0 < 16 and b'\r\n\r\n' not in got:
                try:
                    trickle.sendall(b'X')
                except OSError:
                    break
                try:
                    chunk = trickle.recv(4096)
                    if not chunk:
                        break
                    got += chunk
                except (socket.timeout, TimeoutError):
                    pass
            elapsed = time.time() - t0
            self.assertTrue(got.startswith(b'HTTP/1.1 408 '), got)
            self.assertLess(elapsed, 13.0)
            self.assertGreater(elapsed, 8.0)
        finally:
            for h in held:
                h.close()
        time.sleep(0.5)
        with self._tls(ctx, '127.0.0.2') as s:
            self.assertEqual(self._get(s, close=True)[0], 200)

    # [httpsd-1204] AU-24: smaller obuf/txbuf, buffers not zeroed at accept; a large body both ways, twice on one
    # keep-alive connection (the second request reuses the buffers of the first)
    def test_tls13_negotiated_and_tls12_fallback(self):
        # Modern clients negotiate TLS 1.3 (ChaCha20-Poly1305 or AES-128-GCM); TLS 1.2-only clients still work.
        ctx13 = self._ctx()
        ctx13.minimum_version = ssl.TLSVersion.TLSv1_3
        with self._tls(ctx13) as s:
            cipher = s.cipher()
            self.assertEqual(cipher[1], 'TLSv1.3')
            self.assertIn(cipher[0], ('TLS_CHACHA20_POLY1305_SHA256', 'TLS_AES_128_GCM_SHA256'))
            st, _, body = self._get(s, close=True)
            self.assertEqual(st, 200)
            self.assertEqual(body, b'<h1>TC100</h1>')

        ctx12 = self._ctx()
        ctx12.minimum_version = ssl.TLSVersion.TLSv1_2
        ctx12.maximum_version = ssl.TLSVersion.TLSv1_2
        with self._tls(ctx12) as s:
            self.assertEqual(s.version(), 'TLSv1.2')
            st, _, body = self._get(s, close=True)
            self.assertEqual(st, 200)
            self.assertEqual(body, b'<h1>TC100</h1>')

    def test_large_post_echo_keepalive(self):
        body = bytes(range(256)) * 1200  # 307200 bytes
        with self._tls(self._ctx()) as s:
            for _ in range(2):
                s.sendall(b'POST /cgi-bin/echo.cgi HTTP/1.1\r\nHost: camtest\r\nContent-Length: '
                          + str(len(body)).encode() + b'\r\n\r\n' + body)
                st, hdrs, got = read_http_response(s)
                self.assertEqual(st, 200)
                self.assertEqual(hdrs.get('connection'), 'keep-alive')
                self.assertEqual(got, body)

    # AU-19 (b): a body sent slowly (one byte a second keeps the 30 s inactivity timer happy) is cut at its budget:
    # 10 s + 1 s per 32 KiB, so ~10 s for 1000 bytes; 408 and close
    def test_slow_body_cut_with_408(self):
        with self._tls(self._ctx()) as s:
            s.sendall(b'POST /cgi-bin/echo.cgi HTTP/1.1\r\nHost: camtest\r\nContent-Length: 1000\r\n\r\nx')
            s.settimeout(1.0)
            t0 = time.time()
            got = b''
            while time.time() - t0 < 16 and b'\r\n\r\n' not in got:
                try:
                    s.sendall(b'y')
                except OSError:
                    break
                try:
                    chunk = s.recv(4096)
                    if not chunk:
                        break
                    got += chunk
                except (socket.timeout, TimeoutError):
                    pass
            elapsed = time.time() - t0
            self.assertTrue(got.startswith(b'HTTP/1.1 408 '), got)
            self.assertLess(elapsed, 13.0)
            self.assertGreater(elapsed, 8.0)
            self.assertTrue(self._closed(s))


if __name__ == '__main__':
    unittest.main()
