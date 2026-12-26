#!/usr/bin/env python3
"""Host tests of src/tc100rtsp: ONVIF backchannel, audio track modes, privacy silence and web UI Listen FIFOs."""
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


class BackchannelPort(Server):
    """Review 2026-11-13: UDP backchannel RTP must come from the port of SETUP; RTSP_TALK_NAT=1 allows another port of the host"""
    nat = False

    def test_another_port_of_the_host(self):
        c = self.client()
        u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        u.bind(('127.0.0.1', 0))
        o = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        o.bind(('127.0.0.1', 0))
        self.talk_session(c, tcp=False, port=u.getsockname()[1])
        for i in range(40):
            o.sendto(rtp(i, tone_alaw(500, i * 160, 160)), ('127.0.0.1', 5004))
            time.sleep(0.02)
        time.sleep(3.5)
        if self.nat:
            self.assertAlmostEqual(len(self.out.read_bytes()), 40 * 160 * 2, delta=1600)
        else:
            self.assertFalse(self.out.exists())
        o.close()
        u.close()


class BackchannelPortNat(BackchannelPort):
    env = {'RTSP_TALK_NAT': '1'}
    nat = True


class Backchannel(Server):
    def test_sdp_offers_the_backchannel_only_when_asked_and_allowed(self):
        c = self.client()
        sdp = self.describe(c, require=True)
        self.assertIn('a=sendonly', sdp)
        self.assertIn('a=control:track3', sdp)
        self.assertEqual(sdp.count('PCMA/8000'), 2, 'listen track and backchannel')
        self.assertIn('m=video', sdp)
        self.assertNotIn('a=sendonly', self.describe(c, require=False))

    def test_tcp_talk_reaches_the_speaker(self):
        c = self.client()
        self.talk_session(c)
        for i in range(60):                                      # 1.2 s of 600 Hz
            c.interleaved(4, rtp(i, tone_alaw(600, i * 160, 160)))
            time.sleep(0.02)
        c.interleaved(5, b'\x80\xc8' + bytes(26))                # RTCP on the odd channel is ignored
        self.assertEqual(c.frames(0.3), [], 'a client that set up only the backchannel gets no video')
        time.sleep(3.5)                                          # 2 s idle, then the player ends
        pcm = self.out.read_bytes()
        self.assertAlmostEqual(len(pcm), 60 * 160 * 2, delta=1600)
        self.assertAlmostEqual(freq(pcm), 600, delta=12)
        args = Path(str(self.out) + '.args').read_text(encoding="utf-8")
        self.assertIn('-D plughw:0,0', args)
        self.assertIn('-r 8000', args)
        self.assertFalse(os.path.isdir('/tmp/speaker-play.lock'), 'the lock is released with the player')
        self.assertIn('talk: client', Path(self.log.name).read_text(encoding="utf-8"))

    def test_udp_talk_reaches_the_speaker(self):
        c = self.client()
        u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        u.bind(('127.0.0.1', 0))
        self.talk_session(c, tcp=False, port=u.getsockname()[1])
        for i in range(40):
            u.sendto(rtp(i, tone_alaw(500, i * 160, 160)), ('127.0.0.1', 5004))
            time.sleep(0.02)
        time.sleep(3.5)
        pcm = self.out.read_bytes()
        self.assertAlmostEqual(len(pcm), 40 * 160 * 2, delta=1600)
        self.assertAlmostEqual(freq(pcm), 500, delta=12)
        u.close()

    def test_a_datagram_from_another_host_is_ignored(self):
        c = self.client()
        u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        u.bind(('127.0.0.1', 0))
        self.talk_session(c, tcp=False, port=u.getsockname()[1])
        o = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            o.bind(('127.0.0.2', 0))                                # another source address
        except OSError:
            u.close()
            o.close()
            self.skipTest('127.0.0.2 alias not configured on host')
        for i in range(20):
            o.sendto(rtp(i, tone_alaw(500, i * 160, 160)), ('127.0.0.1', 5004))
            time.sleep(0.02)
        time.sleep(3)
        self.assertFalse(self.out.exists())
        o.close()
        u.close()

    def test_one_talker_at_a_time(self):
        a, b = self.client(), self.client()
        self.talk_session(a)
        self.talk_session(b)
        # a speaks first, unambiguously: on a loaded CI runner b's first packet could otherwise win the race
        for i in range(5):
            a.interleaved(4, rtp(i, tone_alaw(400, i * 160, 160)))
            time.sleep(0.02)
        time.sleep(0.3)
        for i in range(5, 50):
            a.interleaved(4, rtp(i, tone_alaw(400, i * 160, 160)))
            b.interleaved(4, rtp(i, tone_alaw(1000, i * 160, 160)))
            time.sleep(0.02)
        time.sleep(3.5)
        pcm = self.out.read_bytes()
        self.assertAlmostEqual(len(pcm), 50 * 160 * 2, delta=1600, msg='only one of the two')
        self.assertAlmostEqual(freq(pcm), 400, delta=10)

    def test_busy_speaker_drops_the_sound_then_recovers(self):
        os.mkdir('/tmp/speaker-play.lock')                       # a web push-to-talk clip is playing
        c = self.client()
        self.talk_session(c)
        for i in range(30):
            c.interleaved(4, rtp(i, tone_alaw(400, i * 160, 160)))
            time.sleep(0.02)
        time.sleep(3.5)
        self.assertFalse(self.out.exists() and self.out.stat().st_size, 'nothing played while the lock is held')
        os.rmdir('/tmp/speaker-play.lock')
        for i in range(30, 60):
            c.interleaved(4, rtp(i, tone_alaw(400, i * 160, 160)))
            time.sleep(0.02)
        time.sleep(3.5)
        self.assertGreater(self.out.stat().st_size, 20 * 160 * 2, 'plays again once the speaker is free')

    def test_the_first_talker_keeps_a_busy_speaker(self):
        # review 2026-11-11, C1: while the speaker is busy the first client keeps it; the second waits for its silence
        os.mkdir('/tmp/speaker-play.lock')
        a, b = self.client(), self.client()
        self.talk_session(a)
        self.talk_session(b)
        for i in range(25):
            a.interleaved(4, rtp(i, tone_alaw(400, i * 160, 160)))
            time.sleep(0.02)
        for i in range(25, 50):
            a.interleaved(4, rtp(i, tone_alaw(400, i * 160, 160)))
            b.interleaved(4, rtp(i, tone_alaw(1000, i * 160, 160)))
            time.sleep(0.02)
        os.rmdir('/tmp/speaker-play.lock')
        for i in range(50, 100):
            a.interleaved(4, rtp(i, tone_alaw(400, i * 160, 160)))
            b.interleaved(4, rtp(i, tone_alaw(1000, i * 160, 160)))
            time.sleep(0.02)
        time.sleep(3.5)
        pcm = self.out.read_bytes()
        self.assertGreater(len(pcm), 30 * 160 * 2, 'plays as soon as the speaker is free, without the 2 s penalty')
        self.assertAlmostEqual(freq(pcm), 400, delta=10)
        self.assertEqual(Path(self.log.name).read_text(encoding="utf-8").count('talks'), 1)

    def test_push_to_talk_is_refused_while_a_client_talks(self):
        c = self.client()
        self.talk_session(c)
        c.interleaved(4, rtp(0, tone_alaw(400, 0, 160)))
        time.sleep(1)
        self.assertTrue(os.path.isdir('/tmp/speaker-play.lock'), 'a client talking holds the speaker lock')
        r = subprocess.run(['sh', str(ROOT / 'scripts' / 'speaker-play.sh'), '/dev/null'],
                           env=dict(os.environ, PATH=str(Path(self.tmp.name) / 'bin') + os.pathsep + os.environ['PATH']),
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 3, r.stderr)


class BackchannelNeedsPassword(Server):
    password = False

    def test_no_backchannel_without_a_password(self):
        sdp = self.describe(self.client(auth=False), require=True)
        self.assertNotIn('a=sendonly', sdp)
        self.assertIn('m=video', sdp)


class BackchannelOff(Server):
    boot_conf = 'RTSP_LITE_TALK=0\n'

    def test_switched_off_in_boot_conf(self):
        self.assertNotIn('a=sendonly', self.describe(self.client(), require=True))

    def test_setup_of_the_speaker_track_is_404_and_keeps_the_video_transport(self):
        # audit 2026-11-16: a track that is not offered fell through to the video branch and overwrote its transport
        c = self.client()
        self.describe(c)
        _, hd, _ = c.request('SETUP', self.URL + '/track1', 'Transport: RTP/AVP/TCP;unicast;interleaved=0-1')
        c.request('SETUP', self.URL + '/track3', 'Transport: RTP/AVP/TCP;unicast;interleaved=4-5', 'Session: ' + hd['session'].split(';')[0], expect=404)


class AudioTrack(Server):
    def test_rtsp_audio_track_still_streams(self):
        c = self.client()
        sdp = self.describe(c, require=False)
        self.assertIn('a=control:track2', sdp)
        _, hd, _ = c.request('SETUP', self.URL + '/track1', 'Transport: RTP/AVP/TCP;unicast;interleaved=0-1')
        c.request('SETUP', self.URL + '/track2', 'Transport: RTP/AVP/TCP;unicast;interleaved=2-3', 'Session: ' + hd['session'].split(';')[0])
        c.request('PLAY', self.URL, 'Session: ' + hd['session'].split(';')[0])
        fr = [f for f in c.frames(3) if f[0] == 2]
        self.assertGreater(len(fr), 40)
        self.assertTrue(all(p[1] & 0x7f == 8 and len(p) == 172 for _, p in fr))

    def test_tcp_audio_is_flushed_once_per_pump_in_order(self):
        """AU-26 (c): over TCP aud_send only queues; aud_flush sends once at the end of aud_pump. Nothing is lost or
        reordered: RTP sequence numbers step by 1 and timestamps by 160 (20 ms)"""
        src = (SRC / 'rtsp_audio.c').read_text(encoding="utf-8")
        body = src[src.index('static void aud_send('):src.index('static void aud_flush(')]
        self.assertNotIn('qflush', body)
        pump = src[src.index('void aud_pump(void)'):]
        self.assertIn('aud_flush();', pump)
        c = self.client()
        self.describe(c, require=False)
        _, hd, _ = c.request('SETUP', self.URL + '/track2', 'Transport: RTP/AVP/TCP;unicast;interleaved=2-3')
        c.request('PLAY', self.URL, 'Session: ' + hd['session'].split(';')[0])
        fr = [p for ch, p in c.frames(3) if ch == 2]
        self.assertGreater(len(fr), 40)
        seq = [struct.unpack('>H', p[2:4])[0] for p in fr]
        ts = [struct.unpack('>I', p[4:8])[0] for p in fr]
        self.assertEqual([(b - a) & 0xffff for a, b in zip(seq, seq[1:])], [1] * (len(fr) - 1))
        self.assertTrue(all((b - a) & 0xffffffff == 160 for a, b in zip(ts, ts[1:])), ts[:10])


class AudioTrackDirectFallback(AudioTrack):
    """Item 11: RTSP_ALSA_DIRECT=1 where the capture device does not open: arecord takes over, the track still streams"""
    env = {'RTSP_ALSA_DIRECT': '1', 'TC100_ALSA_DEV': '/nonexistent/pcmC0D0c'}


class AudioTrackProcessed(AudioTrack):
    """Item 11: the processing on, the audio track streams as before"""
    env = {'RTSP_AUDIO_HPF': '1', 'RTSP_AUDIO_AGC': '1', 'RTSP_AUDIO_DUCK': '1'}


class AudioTrackSwitchedOff(AudioTrack):
    """AU-09: the processing and the direct microphone are on by default in the C; =0 turns each off as before"""
    env = {'RTSP_ALSA_DIRECT': '0', 'RTSP_AUDIO_HPF': '0', 'RTSP_AUDIO_AGC': '0', 'RTSP_AUDIO_DUCK': '0',
           'RTSP_MD_ENC': '0'}

    def test_log_says_off(self):
        self.client()
        log = Path(self.log.name).read_text(encoding="utf-8")
        self.assertNotIn('audio: processing:', log)
        self.assertNotIn('motion from the encoder frame sizes: on', log)


class AudioTrackDefaults(AudioTrack):
    """AU-09: nothing in the environment (a start by hand, v3/dev/try-rtsp.sh): the validated chain of the camera,
    as rtsp-launch.sh used to export it"""

    def test_log_says_on(self):
        self.client()
        log = Path(self.log.name).read_text(encoding="utf-8")
        self.assertIn('audio: processing: high-pass on, gate and level on, muted while the speaker plays on', log)
        self.assertIn('motion from the encoder frame sizes: on', log)


class PrivacySilence(Server):
    """Item 25: while the privacy flag exists the audio track carries silence (A-law 0xD5) and the log says so"""
    env = {'TC100_PRIV_FILE': '/tmp'}                            # any existing path: the flag is set

    def test_audio_is_silence(self):
        c = self.client()
        self.describe(c, require=False)
        _, hd, _ = c.request('SETUP', self.URL + '/track1', 'Transport: RTP/AVP/TCP;unicast;interleaved=0-1')
        c.request('SETUP', self.URL + '/track2', 'Transport: RTP/AVP/TCP;unicast;interleaved=2-3', 'Session: ' + hd['session'].split(';')[0])
        c.request('PLAY', self.URL, 'Session: ' + hd['session'].split(';')[0])
        fr = [p for ch, p in c.frames(3) if ch == 2]
        self.assertGreater(len(fr), 40)
        self.assertTrue(all(set(p[12:]) == {0xD5} for p in fr[25:]))   # after the first second (the flag is read once a second)
        self.assertIn('privacy mode on', Path(self.log.name).read_text(encoding="utf-8"))


class Listen(Server):
    audio = 0                                                    # the RTSP audio track is off: the listener still gets sound
    env = {'TC100_LISTEN_SECONDS': '4'}

    def fifo(self, name):
        path = self.listen / name
        os.mkfifo(path)
        return path

    def read_fifo(self, path, seconds, out):
        def run():
            fd = os.open(path, os.O_RDONLY)                      # blocks until the server has the FIFO open
            t0, buf = time.time(), b''
            while time.time() < t0 + seconds:
                r, _, _ = select.select([fd], [], [], 0.2)
                if r:
                    d = os.read(fd, 65536)
                    if not d:
                        out['eof'] = time.time() - t0
                        break
                    buf += d
            os.close(fd)
            out['data'] = buf
        th = threading.Thread(target=run)
        th.start()
        return th

    def test_listener_gets_the_microphone_and_the_microphone_stops_after_it(self):
        out = {}
        th = self.read_fifo(self.fifo('1.fifo'), 8, out)
        th.join(12)
        self.assertIn('eof', out, 'the server ends the stream at its time limit')
        self.assertAlmostEqual(out['eof'], 4, delta=1.5)
        pcm = out['data']
        self.assertGreater(len(pcm), 2 * 8000 * 2, 'about 3 s of sound')
        self.assertEqual(len(pcm) % 2, 0)
        self.assertAlmostEqual(freq(pcm[16000:]), 440, delta=6)
        self.assertFalse((self.listen / '1.fifo').exists(), 'its FIFO is removed')
        pid = int(self.pidf.read_text(encoding="utf-8"))
        for _ in range(200):                                     # 10 s after the last listener the microphone is released
            try:
                os.kill(pid, 0)
                time.sleep(0.1)
                if os.waitpid(pid, os.WNOHANG) != (0, 0):
                    break
            except (ProcessLookupError, ChildProcessError):
                break
        else:
            self.fail('arecord still running 20 s after the last listener')

    def test_stuck_listener_is_dropped_and_extra_listeners_get_end_of_file(self):
        outs = [{}, {}, {}, {}]
        ths = [self.read_fifo(self.fifo('%d.fifo' % i), 3, outs[i]) for i in range(4)]
        for t in ths:
            t.join(8)
        self.assertEqual(sum(1 for o in outs if o.get('eof', 99) < 1.5 and not o['data']), 1,
                         'with three slots the fourth listener is turned away at once: %r' % [(o.get('eof'), len(o['data'])) for o in outs])
        self.assertEqual(sum(1 for o in outs if len(o['data']) > 8000), 3)
        # a reader that never reads: its FIFO is dropped after 1.5 s of backlog
        p = self.fifo('9.fifo')
        fd = os.open(p, os.O_RDONLY | os.O_NONBLOCK)
        time.sleep(5)
        self.assertFalse(p.exists(), 'a listener that does not read is closed and its FIFO removed')
        os.close(fd)


class ListenCgi(Server):
    """www/cgi-bin/audio_stream.cgi against the running server: a WAV stream from the shared capture"""
    audio = 0

    def cgi(self, method='GET'):
        t = Path(self.tmp.name)
        env = dict(os.environ, REQUEST_METHOD=method, TC100_LISTEN_DIR=str(self.listen), TC100_SND_DEV='/dev/null', PATH=str(t / 'bin') + os.pathsep + os.environ['PATH'])
        return subprocess.Popen(['sh', str(ROOT / 'www' / 'cgi-bin' / 'audio_stream.cgi')], env=env, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL)

    def test_head_probe(self):
        p = self.cgi('HEAD')
        out = p.communicate(timeout=10)[0]
        self.assertTrue(out.startswith(b'Content-Type: audio/wav'), out)
        self.assertEqual(out.split(b'\r\n\r\n', 1)[1], b'')

    def test_stream_then_the_browser_leaves(self):
        p = self.cgi()
        buf, end = b'', time.time() + 3
        while time.time() < end:
            r, _, _ = select.select([p.stdout], [], [], 0.2)
            if r:
                buf += os.read(p.stdout.fileno(), 65536)
        head, _, body = buf.partition(b'\r\n\r\n')
        self.assertIn(b'audio/wav', head)
        self.assertEqual(body[:4], b'RIFF')
        self.assertEqual(body[8:16], b'WAVEfmt ')
        pcm = body[44:]
        self.assertGreater(len(pcm), 2 * 8000 * 2 * 0.6)
        self.assertAlmostEqual(freq(pcm[8000:]), 440, delta=8)
        p.stdout.close()                                          # the browser goes away
        for _ in range(100):
            if not list(self.listen.glob('*.fifo')) and p.poll() is not None:
                break
            time.sleep(0.1)
        else:
            self.fail('the FIFO or the CGI is still there 10 s after the browser left')
        self.assertFalse(list(self.listen.glob('*.fifo')))

    def test_three_listeners_at_most(self):
        ps = [self.cgi() for _ in range(3)]
        time.sleep(1.5)
        r = self.cgi()
        out = r.communicate(timeout=10)[0]
        self.assertIn(b'503', out.split(b'\r\n')[0], out)
        for p in ps:
            p.kill()
            p.wait()
            p.stdout.close()


if __name__ == '__main__':
    unittest.main()
