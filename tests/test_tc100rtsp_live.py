#!/usr/bin/env python3
"""Host tests of src/tc100rtsp: livemp4.c muxer, live HTTP/FIFO server and RTP transport path."""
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


class LiveMux(unittest.TestCase):
    """src/tc100rtsp/livemp4.c on its own (test_livemp4): frames in, the stream a browser gets out of the viewers' FIFOs"""

    @classmethod
    def setUpClass(cls):
        build('test_livemp4')

    def run_live(self, *args, env=None):
        r = subprocess.run([str(SRC / 'test_livemp4')] + [str(a) for a in args], capture_output=True, text=True, timeout=90,
                           env=dict(os.environ, **(env or {})))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('OK', r.stdout)
        return r.stdout

    def test_viewers_get_an_init_segment_then_one_fragment_per_frame_from_the_first_idr(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            self.run_live('flow', d / 'live', d / 'a.mp4', d / 'b.mp4')
            m = Mp4(d / 'a.mp4')                                    # ftyp + moov first, then moof / mdat pairs, sequence numbers 1..n
            self.assertEqual(m.timescale(), 90000)
            typ, cp, w, h = m.track()
            self.assertEqual((typ, w, h), ('avc1', 640, 360))
            self.assertEqual(cp[1:4], bytes([66, 0xc0, 30]))
            self.assertEqual(m.b[8:12], b'isom')
            self.assertIn(b'avc1', m.b[:64])
            self.assertEqual(len(m.frags), 57, 'frames 3..59: the three P frames before the first IDR are not sent')
            ms = m.samples()
            self.assertTrue(ms[0][1], 'starts with an IDR')
            self.assertEqual([i for i, s in enumerate(ms) if s[1]], [0, 10, 20, 30, 40, 50])
            self.assertTrue(all([n & 31 for n in s[2]] == ([5] if s[1] else [1]) for s in ms), 'only slices: parameter sets and delimiters are out of the samples')
            fr = live_fragments(m)
            self.assertEqual([f[0] for f in fr], list(range(3, 60)))
            for i, f in enumerate(fr):                              # decode times from the frame timestamps, first frame at 0
                self.assertAlmostEqual(f[2] / 90.0, i * 1000 / 15.0, delta=1.0)
            self.assertEqual(fr[0][3], 6000, 'the first frame lasts one nominal frame')
            self.assertTrue(all(abs(f[3] - 6000) <= 2 for f in fr[1:]), [f[3] for f in fr[:5]])
            b = Mp4(d / 'b.mp4')                                    # attached half way: its own init, sequence 1.., starts at the next IDR
            fb = live_fragments(b)
            self.assertEqual([f[0] for f in fb], list(range(33, 60)))
            self.assertTrue(fb[0][1])
            self.assertEqual(fb[0][2], 0, 'times are relative to the viewer\'s first frame')
            self.assertEqual(b.samples()[0][1], True)

    def test_the_removed_live_direct_switch_changes_nothing(self):
        """RTSP_LIVE_DIRECT=0 (the old payload buffer per frame) was removed on 2026-11-24 (audit, CLEANUP-1124): an
        rtsp.env that still sets it gets the same bytes as without it"""
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            self.run_live('flow', d / 'live0', d / 'a0.mp4', d / 'b0.mp4', env={'RTSP_LIVE_DIRECT': '0'})
            self.run_live('flow', d / 'live1', d / 'a1.mp4', d / 'b1.mp4')
            for n in 'ab':
                old, new = (d / (n + '0.mp4')).read_bytes(), (d / (n + '1.mp4')).read_bytes()
                self.assertGreater(len(old), 10000)
                self.assertEqual(old, new, n + '.mp4 differs with RTSP_LIVE_DIRECT=0')

    def test_a_slow_viewer_skips_frames_until_a_keyframe_and_the_time_line_stays_continuous(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            self.run_live('slow', d / 'live', d / 's.mp4')
            m = Mp4(d / 's.mp4')
            fr = live_fragments(m)
            ids = [f[0] for f in fr]
            self.assertTrue(fr[0][1])
            gaps = [i for i in range(1, len(ids)) if ids[i] != ids[i - 1] + 1]
            self.assertTrue(gaps, 'the viewer could not take all the frames: some were skipped')
            self.assertTrue(all(fr[i][1] for i in gaps), 'the stream resumes at a keyframe')
            self.assertLess(len(ids), 190)
            for a, b in zip(fr, fr[1:]):
                self.assertAlmostEqual(b[2], a[2] + a[3], delta=2, msg='no hole in the decode time line (%d -> %d)' % (a[0], b[0]))
            m.samples()                                             # sequence numbers 1..n, offsets, NAL framing

    def test_stuck_viewer_dropped_removed_fifo_dropped_extra_viewer_refused(self):
        with tempfile.TemporaryDirectory() as d:
            self.run_live('stuck', Path(d) / 'live')

    def test_stream_changes_and_status_file(self):
        with tempfile.TemporaryDirectory() as d:
            self.run_live('change', Path(d) / 'live')

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'ffmpeg + ffprobe')
    def test_a_real_h264_stream_decodes_in_ffmpeg(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc=size=640x360:rate=15', '-t', '10', '-c:v', 'libx264',
                            '-profile:v', 'baseline', '-level', '3.0', '-g', '15', '-sc_threshold', '0', '-pix_fmt', 'yuv420p',
                            '-x264-params', 'aud=1:repeat-headers=1', '-bsf:v', 'h264_mp4toannexb', '-f', 'h264', str(d / 'in.h264')], check=True)
            self.run_live('flow', d / 'live', d / 'a.mp4', d / 'b.mp4', d / 'in.h264')
            for name, frames in (('a.mp4', 150), ('b.mp4', 60)):   # B joins after frame 75: the next IDR is frame 90
                r = subprocess.run(['ffprobe', '-v', 'error', '-count_frames', '-select_streams', 'v:0', '-show_entries',
                                    'stream=codec_name,profile,width,height,nb_read_frames', '-of', 'default=nw=1', str(d / name)],
                                   capture_output=True, text=True)
                self.assertIn('codec_name=h264', r.stdout, r.stdout + r.stderr)
                self.assertIn('width=640', r.stdout)
                self.assertIn('height=360', r.stdout)
                self.assertIn('nb_read_frames=%d' % frames, r.stdout)
                dec = subprocess.run(['ffmpeg', '-v', 'error', '-i', str(d / name), '-f', 'null', '-'], capture_output=True, text=True)
                self.assertEqual(dec.stderr.strip(), '', 'ffmpeg decodes the stream without a complaint')
                self.assertEqual(len(live_fragments(Mp4(d / name))), frames)
            if os.environ.get('LIVE_KEEP_DIR'):                      # for the browser check (headless Chromium, tests/ui-browser)
                shutil.copy(d / 'a.mp4', Path(os.environ['LIVE_KEEP_DIR']) / 'live-real.mp4')


class LiveServer(Server):
    """tc100_rtsp (host build) with the live view: frames from a file (TC100_LIVE_TEST_FILE, 15 fps), www/cgi-bin/live.cgi"""
    audio = 0
    live_stream = True
    env = {'TC100_LIVE_SECONDS': '6'}

    def cgi(self, query='', method='GET', live=None):
        t = Path(self.tmp.name)
        env = dict(os.environ, REQUEST_METHOD=method, QUERY_STRING=query, TC100_LIVE_DIR=str(live or self.live),
                   PATH=str(t / 'bin') + os.pathsep + os.environ['PATH'])
        return subprocess.Popen(['sh', str(ROOT / 'www' / 'cgi-bin' / 'live.cgi')], env=env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)

    def wait_status(self):
        for _ in range(60):
            if (self.live / 'status').exists() and 'codec=' in (self.live / 'status').read_text(encoding="utf-8"):
                return
            time.sleep(0.1)
        self.fail('no live status')

    def read_all(self, p, seconds):
        buf, end = b'', time.time() + seconds
        while time.time() < end:
            r, _, _ = select.select([p.stdout], [], [], 0.2)
            if r:
                d = os.read(p.stdout.fileno(), 65536)
                if not d:
                    break
                buf += d
        return buf

    def test_info_json_and_the_stream_of_a_viewer(self):
        self.wait_status()
        out = self.cgi('info=1').communicate(timeout=10)[0]
        head, _, body = out.partition(b'\r\n\r\n')
        self.assertIn(b'application/json', head)
        self.assertRegex(body.decode(), r'^\{"ok":1,"stream":"main","codec":"avc1\.42c01e","width":\d+,"height":\d+\}\n$')
        p = self.cgi()
        buf = self.read_all(p, 3)
        head, _, body = buf.partition(b'\r\n\r\n')
        self.assertIn(b'Content-Type: video/mp4', head)
        self.assertIn(b'Cache-Control: no-store', head)
        f = Path(self.tmp.name) / 'live.mp4'
        f.write_bytes(whole_boxes(body))
        m = Mp4(f)
        fr = live_fragments(m)
        self.assertGreater(len(fr), 20, 'about 3 s at 15 fps')
        self.assertTrue(fr[0][1], 'starts with an IDR')
        self.assertEqual(fr[0][2], 0)
        self.assertEqual(m.track()[0], 'avc1')
        m.samples()
        p.stdout.close()                                           # the browser goes away: the FIFO is removed, the CGI ends
        for _ in range(100):
            if not list(self.live.glob('*.fifo')) and p.poll() is not None:
                break
            time.sleep(0.1)
        else:
            self.fail('the FIFO or the CGI is still there 10 s after the browser left')

    def test_two_viewers_at_most(self):
        self.wait_status()
        ps = [self.cgi() for _ in range(2)]
        time.sleep(1.5)
        out = self.cgi().communicate(timeout=10)[0]
        self.assertIn(b'503', out.split(b'\r\n')[0], out)
        self.assertIn(b'too many viewers', out)
        for p in ps:
            self.assertGreater(len(self.read_all(p, 1)), 1000)
            p.kill()
            p.wait()
            p.stdout.close()

    def test_a_viewer_ends_after_the_time_limit_and_the_page_can_reconnect(self):
        self.wait_status()
        p = self.cgi()
        t0 = time.time()
        buf = self.read_all(p, 12)
        self.assertAlmostEqual(time.time() - t0, 6, delta=2, msg='the server ends the stream (TC100_LIVE_SECONDS=6)')
        self.assertGreater(len(buf), 5000)
        p.wait(5)
        p2 = self.cgi()
        self.assertGreater(len(self.read_all(p2, 2)), 1000, 'a new viewer is served again')
        p2.kill()
        p2.wait()
        p2.stdout.close()

    def test_a_viewer_that_does_not_read_is_dropped(self):
        self.wait_status()
        p = self.live / '9.fifo'
        os.mkfifo(p)
        fd = os.open(p, os.O_RDONLY | os.O_NONBLOCK)
        time.sleep(0.8)
        self.assertTrue(p.exists())
        for _ in range(60):
            if not p.exists():
                break
            time.sleep(0.1)
        else:
            self.fail('a viewer that does not read is not dropped')
        os.close(fd)

    def test_head_probe_and_the_statuses(self):
        self.wait_status()
        out = self.cgi('', 'HEAD').communicate(timeout=10)[0]
        self.assertTrue(out.startswith(b'Content-Type: video/mp4'), out)
        self.assertEqual(out.split(b'\r\n\r\n', 1)[1], b'')
        other = Path(self.tmp.name) / 'other'
        other.mkdir()
        for status, code in (('stream=none', b'415'), ('stream=pending', b'503'), ('stream=sub codec=avc1.zz width=640 height=360', b'503'),
                             ('stream=sub codec=avc1.42c01e width=6x0 height=360', b'503'), ('garbage', b'503')):
            (other / 'status').write_text(status + '\n')
            out = self.cgi('info=1', live=other).communicate(timeout=10)[0]
            self.assertIn(code, out.split(b'\r\n')[0], (status, out))
            self.assertIn(b'"ok":0', out)
            out = self.cgi('', live=other).communicate(timeout=10)[0]
            self.assertIn(code, out.split(b'\r\n')[0], (status, out))
        (other / 'status').unlink()
        self.assertIn(b'503', self.cgi('info=1', live=other).communicate(timeout=10)[0].split(b'\r\n')[0])
        (other / 'status').write_text('stream=sub codec=avc1.4d401f width=640 height=360\n')
        out = self.cgi('info=1', live=other).communicate(timeout=10)[0]
        self.assertTrue(out.endswith(b'{"ok":1,"stream":"sub","codec":"avc1.4d401f","width":640,"height":360}\n'), out)


class RtpPath(Server):
    """the video RTP path of the server (host build, frames made by TC100_RTP_TEST): the packets of the old path (RTSP_UDPSG=0) and
    the scatter-gather path must be the same bytes, over UDP and over the RTSP connection (the removed sendmmsg switch
    RTSP_UDPMMSG changes nothing); the client queue limit"""
    audio = 0
    password = False

    def setUp(self):
        pass

    def tearDown(self):
        pass

    def start(self, **env):
        self.env = dict(env)
        Server.setUp(self)

    def stop(self):
        Server.tearDown(self)

    def play(self, tcp, seconds=2.5, port=24000):
        c = self.client(auth=False)
        self.describe(c, require=False)
        u = None
        if tcp:
            _, hd, _ = c.request('SETUP', self.URL + '/track1', 'Transport: RTP/AVP/TCP;unicast;interleaved=0-1')
        else:
            u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            u.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 8 << 20)
            u.bind(('127.0.0.1', port))
            _, hd, _ = c.request('SETUP', self.URL + '/track1', 'Transport: RTP/AVP;unicast;client_port=%d-%d' % (port, port + 1))
        c.request('PLAY', self.URL, 'Session: ' + hd['session'].split(';')[0])
        if tcp:
            pk = [p for ch, p in c.frames(seconds) if ch == 0]
        else:
            pk, end = [], time.time() + seconds
            while time.time() < end:
                r, _, _ = select.select([u], [], [], 0.1)
                if r:
                    pk.append(u.recv(4096))
            u.close()
        return pk

    @staticmethod
    def normal(pkts):
        """sequence numbers relative to the first one (they start at a time based value)"""
        s0 = struct.unpack('>H', pkts[0][2:4])[0]
        return [p[:2] + struct.pack('>H', (struct.unpack('>H', p[2:4])[0] - s0) & 0xffff) + p[4:] for p in pkts]

    def check_content(self, pkts, nfr, idr_b, p_b, gop=15):
        fr = rtp_nals(pkts)
        self.assertEqual(len(fr), nfr)
        for n, (ts, nals, marker) in enumerate(fr):
            self.assertEqual(ts, n * 6000)
            self.assertTrue(marker, 'marker on the last packet of frame %d' % n)
            if n % gop == 0:                                       # parameter sets in band before the IDR
                self.assertEqual([x[0] & 31 for x in nals], [7, 8, 6, 5])
                nals = nals[2:]
            else:
                self.assertEqual([x[0] & 31 for x in nals], [6, 1])
            self.assertEqual(nals, rtp_frame(n, n % gop == 0, idr_b if n % gop == 0 else p_b), 'frame %d' % n)
        seqs = [struct.unpack('>H', p[2:4])[0] for p in pkts]
        self.assertEqual(seqs, [(seqs[0] + i) & 0xffff for i in range(len(seqs))], 'sequence numbers count up with no hole')

    def test_an_idr_that_carries_its_parameter_sets_gets_no_second_copy(self):
        """AU-26 (d): the free encoder puts SPS/PPS in front of every IDR; the server's stored copy is then not sent
        before it (once, not twice): the client sees SPS, PPS, SEI, slice as for a bare IDR, also in the GOP burst"""
        for tcp in (False, True):
            self.start(TC100_RTP_TEST='24,20000,3000,50,12', TC100_RTP_TEST_PS='1')
            try:
                pk = self.play(tcp)
            finally:
                self.stop()
            self.check_content(pk, 24, 20000, 3000, 12)

    def test_the_two_paths_send_the_same_packets_over_udp_and_over_the_connection(self):
        feed = '24,20000,3000,50,12'
        got = {}
        # mmsg: RTSP_UDPMMSG was removed on 2026-11-24 (audit, CLEANUP-1124); a leftover setting must change nothing
        for name, env in (('old', {}), ('sg', {'RTSP_UDPSG': '1'}), ('mmsg', {'RTSP_UDPSG': '1', 'RTSP_UDPMMSG': '1'})):
            for tcp in ((False,) if name == 'mmsg' else (False, True)):
                self.start(TC100_RTP_TEST=feed, **env)
                try:
                    pk = self.play(tcp)
                finally:
                    self.stop()
                self.check_content(pk, 24, 20000, 3000, 12)
                got[name, tcp] = self.normal(pk)
        self.assertGreater(len(got['old', False]), 24 * 2, 'the IDRs are fragmented')
        for tcp in (False, True):
            self.assertEqual(got['sg', tcp], got['old', tcp], 'scatter-gather packets differ from the old path (tcp=%s)' % tcp)
        self.assertEqual(got['mmsg', False], got['old', False], 'RTSP_UDPMMSG=1 (removed) changes the packets')
        self.assertEqual(got['old', True], got['old', False], 'UDP and interleaved packets carry the same RTP')

    def first_ids(self, **env):
        """a TCP client that joins at frame ~18 of a stream with a 15 frame GOP: ids of the frames it gets"""
        self.start(TC100_RTP_TEST='1,60000,5000,15,15', TC100_RTP_TEST_REPEAT='1', **env)
        try:
            b = self.play(False, seconds=1.25, port=24100)           # a UDP viewer starts the stream; its IDR is frame 0
            self.assertTrue(b)
            c = self.client(auth=False)
            self.describe(c, require=False)
            _, hd, _ = c.request('SETUP', self.URL + '/track1', 'Transport: RTP/AVP/TCP;unicast;interleaved=0-1')
            c.request('PLAY', self.URL, 'Session: ' + hd['session'].split(';')[0])
            ids = []
            for ts, nals, _ in rtp_nals([p for ch, p in c.frames(1.4) if ch == 0]):
                sl = nals[-1]
                ids.append((sl[1] - 0x11) * 100 + sl[2] - 0x11)
            return ids
        finally:
            self.stop()

    def test_a_late_tcp_joiner_gets_the_whole_gop_when_it_fits_the_queue(self):
        ids = self.first_ids()                                       # default limit: 384 KB or more
        self.assertEqual(ids[:3], [15, 16, 17], ids)
        self.assertEqual(ids, list(range(ids[0], ids[0] + len(ids))), 'no frame lost')

    def test_a_late_tcp_joiner_gets_the_keyframe_at_once_when_the_gop_is_too_big_for_the_queue(self):
        ids = self.first_ids(RTSP_QMAX='64')                         # 64 KB: the IDR (60 KB) fits, the rest of the GOP does not
        self.assertEqual(ids[0], 15, ids)
        self.assertNotIn(16, ids, 'only the keyframe was sent, then it waits for the next IDR')
        self.assertIn(30, ids)

    def test_without_the_partial_burst_the_late_joiner_waits_for_the_next_idr(self):
        ids = self.first_ids(RTSP_QMAX='64', RTSP_QBURST='0')
        self.assertEqual(ids[0], 30, ids)

    def test_sender_thread_sends_the_same_packets_as_the_inline_path(self):
        """RTSP_SENDER_THREAD=1: the frames reach the clients through the queue and the sender thread, same bytes, same order"""
        feed = '24,20000,3000,50,12'
        got = {}
        for name, env in (('inline', {}), ('thread', {'RTSP_SENDER_THREAD': '1'})):
            for tcp in (False, True):
                self.start(TC100_RTP_TEST=feed, **env)
                try:
                    pk = self.play(tcp)
                finally:
                    self.stop()
                self.check_content(pk, 24, 20000, 3000, 12)
                got[name, tcp] = self.normal(pk)
        for tcp in (False, True):
            self.assertEqual(got['thread', tcp], got['inline', tcp], 'sender thread packets differ (tcp=%s)' % tcp)

    def test_sender_thread_late_joiner_gets_each_frame_once_in_order(self):
        ids = self.first_ids(RTSP_SENDER_THREAD='1')
        self.assertEqual(ids[:3], [15, 16, 17], ids)
        self.assertEqual(ids, list(range(ids[0], ids[0] + len(ids))), 'no frame lost, none twice, none out of order')

    def test_sender_thread_is_off_by_default_and_on_with_the_switch(self):
        for env, want in (({}, False), ({'RTSP_SENDER_THREAD': '0'}, False), ({'RTSP_SENDER_THREAD': '1'}, True)):
            self.start(**env)
            try:
                time.sleep(0.5)
                log = Path(self.log.name).read_text(encoding="utf-8")
            finally:
                self.stop()
            self.assertEqual('sender thread on' in log, want, (env, log))

    def test_vbr_switch_is_in_the_start_line(self):
        for env, want in (({}, 'vbr main 0 sub 0'), ({'RTSP_VBR': '1'}, 'vbr main 1 sub 1'),
                          ({'RTSP_VBR': '1', 'RTSP_VBR_SUB': '0'}, 'vbr main 1 sub 0'), ({'RTSP_VBR_SUB': '1'}, 'vbr main 0 sub 1')):
            self.start(**env)
            try:
                time.sleep(0.3)
                log = Path(self.log.name).read_text(encoding="utf-8")
            finally:
                self.stop()
            self.assertIn(want, log)


if __name__ == '__main__':
    unittest.main()
