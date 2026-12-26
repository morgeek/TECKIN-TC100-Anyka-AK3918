#!/usr/bin/env python3
"""Host tests of src/tc100rtsp: interleaved framing, idle slots, Digest auth, exemptions, close reasons, LAN ACL."""
import base64
import hashlib
import math
import os
import re
import select
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _rtsp_helpers import *  # noqa: F401,F403,E402


class InterleavedFrame(Server):
    def test_frame_then_stale_request_end_does_not_crash(self):
        """Audit 2026-11-04 H1: an interleaved '$' frame holding "\\r\\n\\r\\n" was consumed without ending the buffer
        again, strstr then found that stale request end past the received bytes and memmove got a negative length
        (one connection, no password needed, killed the server)."""
        s = socket.create_connection(('127.0.0.1', self.PORT), timeout=1)
        body = b'\r\n\r\n' + b'A' * 257
        s.sendall(b'$\x01' + len(body).to_bytes(2, 'big') + body)
        try:
            answer = s.recv(200)
        except socket.timeout:
            answer = b''
        # the old code answered the consumed frame as a request (401 here; with glibc on the host it did not crash,
        # with the camera's uClibc the negative memmove that followed is not survivable)
        self.assertNotIn(b'RTSP/1.0', answer)
        s.close()
        time.sleep(0.3)
        self.assertIsNone(self.proc.poll(), 'the server died')
        c = self.client()
        self.assertIn('m=video', self.describe(c, require=False))

    def test_an_interleaved_frame_larger_than_the_buffer_is_skipped(self):
        """AU-26 (f): a '$' frame of more than 4095 bytes never fit the buffer: the client was ended as "peer closed".
        Its bytes are now dropped as they arrive (in pieces here), the connection goes on, the log names the reason"""
        c = self.client()
        self.describe(c, require=False)
        big = bytes(range(256)) * 40                               # 10240 bytes, '$' and CR LF CR LF inside
        frame = b'$\x01' + len(big).to_bytes(2, 'big') + big
        for i in range(0, len(frame), 3000):
            c.s.sendall(frame[i:i + 3000])
            time.sleep(0.05)
        c.interleaved(1, b'\x80' * 40)                             # a small one still goes the old way
        self.assertIn('m=video', self.describe(c, require=False))
        self.assertIsNone(self.proc.poll(), 'the server died')
        log = Path(self.log.name).read_text(encoding="utf-8")
        self.assertIn('interleaved frame of 10244 bytes on channel 1 is larger than the 4095-byte buffer: discarded', log)
        self.assertNotRegex(log, r'client 1 \(.*closed')           # (client 0: the start probe of setUp)


class IdleClients(Server):
    """Audit 2026-11-04 R1: 4 slots; connections that sent nothing (or only failed the password) used to keep them
    forever over TCP. When full, the client idle the longest that does not play makes room."""

    def test_silent_connections_do_not_lock_out_a_real_client(self):
        silent = [socket.create_connection(('127.0.0.1', self.PORT), timeout=1) for _ in range(4)]
        try:
            time.sleep(2.3)
            c = self.client()
            self.assertIn('m=video', self.describe(c, require=False))
        finally:
            for s in silent:
                s.close()

    def test_a_playing_client_is_never_evicted(self):
        src = (SRC / 'rtsp_proto.c').read_text(encoding="utf-8")
        accept = src[src.index('static int cli_victim'):]
        self.assertIn('cl[k].authed || cl[k].playing', accept[:600])                # unauthenticated first, never a playing one
        self.assertIn('!cl[k].playing && nowt - cl[k].last >= 2', accept[:1400])
        self.assertIn('if (c->authed) c->last = mono_t();', src)          # a 401 does not count as activity


class DigestAuth(Server):
    """Review 2026-11-13: random nonce per connection, uri= compared with the request URL, failures counted per address
    (127/8 exempt: the WHEP gateway, live.cgi), Content-Length bodies consumed"""

    def req(self, method, uri, *h, cseq=1):
        return '\r\n'.join(['%s %s RTSP/1.0' % (method, uri), 'CSeq: %d' % cseq] + list(h)) + '\r\n\r\n'

    def test_nonce_differs_between_connections_and_is_random_hex(self):
        seen = set()
        for _ in range(3):
            s = conn_from(self.PORT)
            code, hd, _ = rtsp_raw(s, self.req('DESCRIBE', self.URL))
            self.assertEqual(code, 401)
            n = nonce_of(hd)
            self.assertEqual(len(n), 32)
            seen.add(n)
            s.close()
        self.assertEqual(len(seen), 3)

    def test_wrong_uri_refused_right_uri_accepted_nonce_reused(self):
        s = conn_from(self.PORT)
        code, hd, _ = rtsp_raw(s, self.req('DESCRIBE', self.URL))
        n = nonce_of(hd)
        # a response made for another URL (the speaker track) does not authorise this request line
        self.assertEqual(rtsp_raw(s, self.req('DESCRIBE', self.URL, digest_hdr('DESCRIBE', self.URL + '/track3', n), cseq=2))[0], 401)
        # the same URL with its rtsp://host:port prefix, then path only, same nonce each time
        self.assertEqual(rtsp_raw(s, self.req('DESCRIBE', self.URL, digest_hdr('DESCRIBE', self.URL, n), cseq=3))[0], 200)
        self.assertEqual(rtsp_raw(s, self.req('DESCRIBE', self.URL, digest_hdr('DESCRIBE', '/video0', n), cseq=4))[0], 200)
        # a request for another stream with the response of the first one is refused
        self.assertEqual(rtsp_raw(s, self.req('DESCRIBE', 'rtsp://127.0.0.1:18554/video1', digest_hdr('DESCRIBE', self.URL, n), cseq=5))[0], 401)
        # a nonce of another connection is refused
        s2 = conn_from(self.PORT)
        n2 = nonce_of(rtsp_raw(s2, self.req('DESCRIBE', self.URL))[1])
        self.assertNotEqual(n, n2)
        self.assertEqual(rtsp_raw(s2, self.req('DESCRIBE', self.URL, digest_hdr('DESCRIBE', self.URL, n)))[0], 401)
        # wrong password, then the right one
        self.assertEqual(rtsp_raw(s2, self.req('DESCRIBE', self.URL, digest_hdr('DESCRIBE', self.URL, n2, pw='no')))[0], 401)
        self.assertEqual(rtsp_raw(s2, self.req('DESCRIBE', self.URL, digest_hdr('DESCRIBE', self.URL, n2)))[0], 200)
        s.close()
        s2.close()

    def test_cnonce_before_nonce_does_not_shadow_the_nonce(self):
        # audit 2026-11-16: the parser searched "nonce=" as a plain substring, which also matches inside "cnonce="
        s = conn_from(self.PORT)
        n = nonce_of(rtsp_raw(s, self.req('DESCRIBE', self.URL))[1])
        h = digest_hdr('DESCRIBE', self.URL, n).replace('username=', 'cnonce="abcdef", username=')
        self.assertEqual(rtsp_raw(s, self.req('DESCRIBE', self.URL, h, cseq=2))[0], 200)
        s.close()

    def test_vlc_form_uri_of_the_base_url_accepted_siblings_refused(self):
        s = conn_from(self.PORT)
        n = nonce_of(rtsp_raw(s, self.req('DESCRIBE', self.URL))[1])
        tr = 'Transport: RTP/AVP/TCP;unicast;interleaved=0-1'
        # live555: SETUP on .../track1 carries uri= of the base URL (trailing slash)
        h = digest_hdr('SETUP', self.URL + '/', n)
        self.assertEqual(rtsp_raw(s, self.req('SETUP', self.URL + '/track1', tr, h, cseq=2))[0], 200)
        # a parent only at a '/' boundary, never another stream
        h = digest_hdr('DESCRIBE', 'rtsp://127.0.0.1:18554/video1', n)
        self.assertEqual(rtsp_raw(s, self.req('DESCRIBE', self.URL, h, cseq=3))[0], 401)
        h = digest_hdr('DESCRIBE', '/video', n)
        self.assertEqual(rtsp_raw(s, self.req('DESCRIBE', self.URL, h, cseq=4))[0], 401)
        h = digest_hdr('DESCRIBE', '/video1/', n)
        self.assertEqual(rtsp_raw(s, self.req('DESCRIBE', '/video0/track1', h, cseq=5))[0], 401)
        s.close()

    def test_basic_still_works_and_a_wrong_password_does_not(self):
        s = conn_from(self.PORT)
        self.assertEqual(rtsp_raw(s, self.req('DESCRIBE', self.URL, BASIC))[0], 200)
        bad = 'Authorization: Basic ' + base64.b64encode(b'root:pw2').decode()
        self.assertEqual(rtsp_raw(s, self.req('DESCRIBE', self.URL, bad))[0], 401)
        s.close()

    def test_loopback_is_never_locked(self):
        s = conn_from(self.PORT)
        bad = 'Authorization: Basic ' + base64.b64encode(b'root:no').decode()
        for i in range(30):
            self.assertEqual(rtsp_raw(s, self.req('DESCRIBE', self.URL, bad))[0], 401)
        self.assertEqual(rtsp_raw(s, self.req('DESCRIBE', self.URL, BASIC))[0], 200)
        s.close()

    def test_content_length_body_is_consumed(self):
        s = conn_from(self.PORT)
        body = 'OPTIONS rtsp://x/ RTSP/1.0\r\nCSeq: 77\r\n\r\n'
        head = 'GET_PARAMETER %s RTSP/1.0\r\nCSeq: 1\r\nContent-Length: %d\r\n%s\r\n\r\n' % (self.URL, len(body), BASIC)
        s.sendall(head.encode() + body[:10].encode())          # the body arrives in two parts
        time.sleep(0.3)
        s.sendall(body[10:].encode() + self.req('OPTIONS', self.URL, cseq=2).encode())
        time.sleep(0.5)
        s.settimeout(1)
        data = s.recv(8192).decode()
        self.assertEqual(data.count('RTSP/1.0 '), 2, data)
        self.assertIn('CSeq: 1', data)
        self.assertIn('CSeq: 2', data)
        self.assertNotIn('CSeq: 77', data)
        s.close()

    def test_a_body_larger_than_the_buffer_closes_the_client(self):
        s = conn_from(self.PORT)
        r = rtsp_raw(s, 'ANNOUNCE %s RTSP/1.0\r\nCSeq: 1\r\nContent-Length: 100000\r\n%s\r\n\r\n' % (self.URL, BASIC))
        self.assertIsNone(r)
        s.close()


class NoExempt(DigestAuth):
    """the tests that need 127.0.0.1 to count like a LAN address (test build only: TC100_TEST_NO_EXEMPT=1)"""
    env = {'TC100_TEST_NO_EXEMPT': '1', 'RTSP_PERIP': '2'}

    def test_loopback_is_never_locked(self):
        pass

    def test_an_authenticated_connection_is_not_cut_off_by_the_lockout_of_its_address(self):
        a = conn_from(self.PORT)
        self.assertEqual(rtsp_raw(a, self.req('DESCRIBE', self.URL, BASIC))[0], 200)
        b = conn_from(self.PORT)
        bad = 'Authorization: Basic ' + base64.b64encode(b'root:no').decode()
        for i in range(21):
            self.assertEqual(rtsp_raw(b, self.req('DESCRIBE', self.URL, bad))[0], 401)
        self.assertEqual(rtsp_raw(b, self.req('DESCRIBE', self.URL, BASIC))[0], 401)       # locked
        self.assertEqual(rtsp_raw(a, self.req('GET_PARAMETER', self.URL, BASIC, cseq=2))[0], 200)   # the keepalive still passes
        a.close()
        b.close()

    def test_two_connections_per_address_unauthenticated_goes_first(self):
        a = conn_from(self.PORT)
        self.assertEqual(rtsp_raw(a, self.req('DESCRIBE', self.URL, BASIC))[0], 200)
        s1 = conn_from(self.PORT)                       # silent: not authenticated
        c = conn_from(self.PORT)                        # third from the address: the silent one is closed
        self.assertEqual(rtsp_raw(c, self.req('DESCRIBE', self.URL, BASIC))[0], 200)
        self.assertIsNone(rtsp_raw(s1, self.req('OPTIONS', self.URL)))
        self.assertEqual(rtsp_raw(a, self.req('DESCRIBE', self.URL, BASIC, cseq=2))[0], 200)   # the authenticated one stays
        # two authenticated ones are not evicted by a third (idle for less than 2 s): the third is refused
        d = conn_from(self.PORT)
        self.assertIsNone(rtsp_raw(d, self.req('OPTIONS', self.URL)))
        self.assertEqual(rtsp_raw(c, self.req('DESCRIBE', self.URL, BASIC, cseq=2))[0], 200)
        for x in (a, c, d, s1):
            x.close()

    def test_a_reconnect_storm_does_not_take_the_slots_of_another_address(self):
        if not (alias_ok('127.0.0.2') and alias_ok('127.0.0.3')):
            self.skipTest('127.0.0.2/3 aliases not configured on host')
        nvr = [conn_from(self.PORT, '127.0.0.2') for _ in range(2)]
        for n in nvr:
            self.assertEqual(rtsp_raw(n, self.req('DESCRIBE', self.URL, BASIC))[0], 200)
        storm = []
        for _ in range(12):                             # one address opening connection after connection
            storm.append(conn_from(self.PORT, '127.0.0.3'))
            time.sleep(0.05)
        for n in nvr:
            self.assertEqual(rtsp_raw(n, self.req('DESCRIBE', self.URL, BASIC, cseq=2))[0], 200)
        alive = sum(1 for s in storm if rtsp_raw(s, self.req('OPTIONS', self.URL, cseq=3), timeout=0.3))
        self.assertLessEqual(alive, 2)
        for x in nvr + storm:
            x.close()

    def test_full_table_closes_the_unauthenticated_of_the_address_with_most(self):
        if not (alias_ok('127.0.0.2') and alias_ok('127.0.0.3')):
            self.skipTest('127.0.0.2/3 aliases not configured on host')
        a = conn_from(self.PORT, '127.0.0.4') if alias_ok('127.0.0.4') else conn_from(self.PORT)
        self.assertEqual(rtsp_raw(a, self.req('DESCRIBE', self.URL, BASIC))[0], 200)
        b = conn_from(self.PORT, '127.0.0.4') if alias_ok('127.0.0.4') else conn_from(self.PORT)
        self.assertEqual(rtsp_raw(b, self.req('DESCRIBE', self.URL, BASIC))[0], 200)
        s1, s2 = conn_from(self.PORT, '127.0.0.2'), conn_from(self.PORT, '127.0.0.2')
        time.sleep(2.3)
        n = conn_from(self.PORT, '127.0.0.3')           # full: s1, the oldest silent one of the address with 2, goes
        self.assertEqual(rtsp_raw(n, self.req('DESCRIBE', self.URL, BASIC))[0], 200)
        self.assertIsNone(rtsp_raw(s1, self.req('OPTIONS', self.URL)))
        self.assertEqual(rtsp_raw(a, self.req('DESCRIBE', self.URL, BASIC, cseq=2))[0], 200)
        self.assertEqual(rtsp_raw(b, self.req('DESCRIBE', self.URL, BASIC, cseq=2))[0], 200)
        for x in (a, b, s1, s2, n):
            x.close()

    def test_25_wrong_passwords_lock_that_address_only(self):
        s = conn_from(self.PORT)
        bad = 'Authorization: Basic ' + base64.b64encode(b'root:no').decode()
        for i in range(21):
            self.assertEqual(rtsp_raw(s, self.req('DESCRIBE', self.URL, bad))[0], 401)
        self.assertEqual(rtsp_raw(s, self.req('DESCRIBE', self.URL, BASIC))[0], 401)        # locked: the right one too
        s.close()
        s = conn_from(self.PORT)
        self.assertEqual(rtsp_raw(s, self.req('DESCRIBE', self.URL, BASIC))[0], 401)        # also on a new connection
        s.close()
        if alias_ok('127.0.0.2'):
            o = conn_from(self.PORT, '127.0.0.2')                                           # another address is not affected
            self.assertEqual(rtsp_raw(o, self.req('DESCRIBE', self.URL, BASIC))[0], 200)
            o.close()


class CloseReasons(DigestAuth):
    """SUBSTREAM-LOOP: every close of a client logs ONE line with the slot, address, path, transport, time connected and the
    reason ("rtsp: client N (ip path transport) closed after S s, F frames, K KB: reason"); no behaviour change"""
    env = {'TC100_TEST_NO_EXEMPT': '1', 'RTSP_PERIP': '2', 'TC100_TEST_IDLE_S': '2'}

    def test_loopback_is_never_locked(self):
        pass

    def all_closes(self):
        return [ln for ln in Path(self.log.name).read_text(encoding="utf-8").splitlines() if re.match(r'rtsp: client \d+ \(.*\) closed after ', ln)]

    def setUp(self):
        super().setUp()
        time.sleep(0.4)
        self.base = len(self.all_closes())                 # the start-up probe connection of Server.setUp is one close already

    def closes(self, wait=0.5):
        time.sleep(wait)
        return self.all_closes()[self.base:]

    def test_startup_line_states_the_announced_timeout_and_the_rule(self):
        log = Path(self.log.name).read_text(encoding="utf-8")
        self.assertIn('rtsp: SETUP announces Session timeout=60 s;', log)
        self.assertIn('RTCP does not', log)
        self.assertIn('2 s not playing', log)                    # the host-test override of CLI_IDLE_S

    def test_setup_reply_announces_the_timeout(self):
        c = self.client()
        self.describe(c)
        _, hd, _ = c.request('SETUP', self.URL + '/track3', 'Transport: RTP/AVP/TCP;unicast;interleaved=4-5')
        self.assertIn(';timeout=60', hd['session'])

    def test_teardown(self):
        s = conn_from(self.PORT)
        self.assertEqual(rtsp_raw(s, self.req('DESCRIBE', self.URL, BASIC))[0], 200)
        self.assertEqual(rtsp_raw(s, self.req('TEARDOWN', self.URL, BASIC, cseq=2))[0], 200)
        lines = self.closes()
        self.assertEqual(len(lines), 1, lines)
        self.assertRegex(lines[0], r'^rtsp: client 0 \(127\.0\.0\.1 main \S+\) closed after \d+ s, 0 frames, 0 KB: TEARDOWN received$')
        s.close()

    def test_peer_close(self):
        s = conn_from(self.PORT)
        self.assertEqual(rtsp_raw(s, self.req('DESCRIBE', self.URL, BASIC))[0], 200)
        s.close()
        lines = self.closes()
        self.assertEqual(len(lines), 1, lines)
        self.assertIn(': peer closed (recv 0, last request', lines[0])

    def test_keepalive_timeout_names_the_timer_and_the_silence(self):
        s = conn_from(self.PORT)
        self.assertEqual(rtsp_raw(s, self.req('DESCRIBE', self.URL, BASIC))[0], 200)
        time.sleep(1.2)
        self.assertEqual(rtsp_raw(s, self.req('GET_PARAMETER', self.URL, BASIC, cseq=2))[0], 200)     # a request resets the clock
        self.assertEqual(self.closes(0.5), [])
        lines = self.closes(3.5)
        self.assertEqual(len(lines), 1, lines)
        self.assertRegex(lines[0], r': keepalive timeout \(not playing: no RTSP request for 3 s, limit 2 s, announced timeout=60\)$')
        s.close()

    def test_replaced_by_a_new_connection_from_the_same_address(self):
        a = conn_from(self.PORT)
        self.assertEqual(rtsp_raw(a, self.req('DESCRIBE', self.URL, BASIC))[0], 200)
        s1 = conn_from(self.PORT)                       # silent: not authenticated, goes first
        c = conn_from(self.PORT)
        self.assertEqual(rtsp_raw(c, self.req('DESCRIBE', self.URL, BASIC))[0], 200)
        lines = self.closes()
        self.assertEqual(len(lines), 1, lines)
        self.assertRegex(lines[0], r'^rtsp: client 1 \(127\.0\.0\.1 main \S+\) closed after \d+ s, .*: replaced by a new connection from the same address \(RTSP_PERIP=2, idle \d+ s\)$')
        for x in (a, s1, c):
            x.close()

    def test_a_flood_of_closes_is_limited_and_summarised(self):
        for _ in range(30):
            s = conn_from(self.PORT)
            rtsp_raw(s, self.req('DESCRIBE', self.URL, BASIC))
            s.close()
        lines = self.closes(1.0)
        self.assertLessEqual(len(lines), 20)
        self.assertGreaterEqual(len(lines), 15)

    def test_every_close_goes_through_the_logging_helper(self):
        src = '\n'.join((SRC / f).read_text(encoding="utf-8") for f in ('rtsp_proto.c', 'tc100_rtsp.c'))
        self.assertEqual(len(re.findall(r'cli_close\(', src)), 3, 'only its definition and the helper call it')
        self.assertIn('cli_end(&cl[k], exit_code == 3', src)        # server shutdown and encoder failure
        self.assertIn('keepalive timeout (UDP:', src)               # the UDP rule, not reachable without a video stream on the host
        self.assertIn('"stream stopped (sub-stream off', src)


class PerIpDefault(DigestAuth):
    """RTSP_PERIP defaults to 3 (MAXCLI - 1): a host may hold three authenticated connections (Frigate main + sub + a viewer)"""
    env = {'TC100_TEST_NO_EXEMPT': '1'}

    def test_loopback_is_never_locked(self):
        pass

    def test_three_authenticated_from_one_address_the_fourth_is_refused(self):
        cs = [conn_from(self.PORT) for _ in range(3)]
        for c in cs:
            self.assertEqual(rtsp_raw(c, self.req('DESCRIBE', self.URL, BASIC))[0], 200)
        d = conn_from(self.PORT)
        self.assertIsNone(rtsp_raw(d, self.req('OPTIONS', self.URL)))
        for c in cs:
            self.assertEqual(rtsp_raw(c, self.req('DESCRIBE', self.URL, BASIC, cseq=2))[0], 200)
        for x in cs + [d]:
            x.close()


class LanOnly(Server):
    """Audit 2026-11-04 W2: NET_LAN_ONLY reaches tc100_rtsp through TC100_NET_ALLOW (rtsp-launch.sh)"""
    env = {'TC100_NET_ALLOW': '203.0.113.0/24 bad/99'}

    def test_loopback_always_allowed_other_addresses_closed(self):
        c = self.client()
        self.assertIn('m=video', self.describe(c, require=False))      # 127/8: the recorder and live.cgi
        u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            u.connect(('192.0.2.1', 9))                                   # no packet: picks the outgoing address
            me = u.getsockname()[0]
        except OSError:
            me = '127.0.0.1'
        finally:
            u.close()
        if me.startswith('127.'):
            self.skipTest('no address but loopback')
        s = socket.create_connection((me, self.PORT), timeout=2)
        s.sendall(b'OPTIONS rtsp://x/ RTSP/1.0\r\nCSeq: 1\r\n\r\n')
        try:
            self.assertEqual(s.recv(100), b'')                            # closed at once, no answer
        except ConnectionResetError:
            pass
        finally:
            s.close()


if __name__ == '__main__':
    unittest.main()
