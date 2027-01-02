#!/usr/bin/env python3
"""Host tests of src/tc100rtsp: util.h, adsp/aec, rec.c recorder, log rotation, failure counters and main size.
Domain siblings: test_tc100rtsp_auth.py, test_tc100rtsp_audio.py, test_tc100rtsp_live.py, test_tc100rtsp_isp.py.
"""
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


class Util(unittest.TestCase):
    def test_util(self):
        build('test_util')
        r = subprocess.run([str(SRC / 'test_util')], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('all OK', r.stdout)

    def test_qbuf_helper(self):
        """RTSP-QBUF: counting, rate-limited log and the all-buffers-out decision of qbuf.h (ioctl stubbed)"""
        build('test_qbuf')
        r = subprocess.run([str(SRC / 'test_qbuf')], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('all OK', r.stdout)

    def test_no_bare_qbuf_in_the_capture_loop(self):
        """RTSP-QBUF: every VIDIOC_QBUF of tc100_rtsp.c goes through qbuf_ret; the dead state ends the loop with status 3"""
        import re
        src = (SRC / 'tc100_rtsp.c').read_text(encoding='utf-8')
        self.assertIsNone(re.search(r'ioctl\(\s*fd\s*,\s*VIDIOC_QBUF', src))
        self.assertGreaterEqual(src.count('qbuf_ret(&qb_s'), 6)
        self.assertIn('PROF(5, qbuf_ret(&qb_s', src)
        self.assertRegex(src, r'if \(qb_s\.dead\)[^\n]*\n[^\n]*\n\t\t\texit_code = 3; run = 0;')
        self.assertIn('qbuf_err %lu', src)


class AudioProcessing(unittest.TestCase):
    """Item 11: high-pass, gate + level control, mute while the speaker plays (adsp.c), fixed point"""

    def test_adsp(self):
        build('test_adsp')
        r = subprocess.run([str(SRC / 'test_adsp')], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('all OK', r.stdout)

    def test_aec(self):
        """echo cancellation (aec.c): synthetic room, double talk, delay jump, 1600 ppm skew with and without the resampler"""
        build('test_aec')
        r = subprocess.run([str(SRC / 'test_aec')], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('all OK', r.stdout)

    def test_aec_is_off_by_default_and_ordered_in_the_pump(self):
        src = (SRC / 'rtsp_audio.c').read_text(encoding="utf-8")
        tc = (SRC / 'tc100_rtsp.c').read_text(encoding="utf-8")
        self.assertIn("if (ae && ae[0] == '1') {", tc)                        # RTSP_AUDIO_AEC=1 only; unset or 0 allocates nothing
        pump = src[src.index('void aud_pump(void)'):]
        self.assertIn('else if (dsp) s = adsp_sample(&aud_dsp, s, spk);', pump)  # the switch off path is the old one
        helper = src[src.index('static int aud_aec_sample('):src.index('void aud_pump(void)')]
        self.assertLess(helper.index('adsp_hpf('), helper.index('aec_process('))      # high-pass, AEC (suppressor inside), level control
        self.assertLess(helper.index('aec_process('), helper.index('adsp_rest('))
        self.assertLess(pump.index('lvl_add(&snd_w, s)'), pump.index('aud_aec_sample(s, spk)'))
        talk = (SRC / 'talk.c').read_text(encoding="utf-8")
        self.assertIn('hold ? "-hold" : "-"', talk)                           # without the canceller the player is started as before

    def test_speaker_script_hold_mode(self):
        """speaker-play.sh -hold: lock, ready marker, waits for stdin to close, then cleans up (no aplay needed)"""
        lock, ready = Path('/tmp/speaker-play.lock'), Path('/tmp/speaker-hold.ready')
        if lock.exists():
            self.skipTest('a speaker lock exists on this host')
        p = subprocess.Popen(['sh', str(ROOT / 'scripts' / 'speaker-play.sh'), '-hold'], stdin=subprocess.PIPE,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for _ in range(100):
                if ready.exists():
                    break
                time.sleep(0.05)
            self.assertTrue(ready.exists())
            self.assertTrue(lock.is_dir())
            self.assertIsNone(p.poll())                                       # waits
            p.stdin.close()
            self.assertEqual(p.wait(timeout=5), 0)
            self.assertFalse(ready.exists())
            self.assertFalse(lock.exists())
        finally:
            if p.poll() is None:
                p.kill()
            subprocess.run(['rmdir', '/tmp/speaker-play.lock'], stderr=subprocess.DEVNULL)
            ready.unlink(missing_ok=True)

    def test_meter_before_the_processing_and_switches_on_unless_zero(self):
        src = (SRC / 'rtsp_audio.c').read_text(encoding="utf-8")
        tc = (SRC / 'tc100_rtsp.c').read_text(encoding="utf-8")
        pump = src[src.index('void aud_pump(void)'):]
        self.assertLess(pump.index('lvl_add(&snd_w, s)'), pump.index('s = adsp_sample(&aud_dsp, s, spk)'))
        self.assertLess(pump.index('s = adsp_sample(&aud_dsp, s, spk)'), pump.index('aud_buf[aud_n++] = alaw(s)'))
        # AU-09: the validated defaults are the C's (on unless the variable starts with 0), not only rtsp-launch.sh's
        self.assertIn("aud_direct_cfg = !(ad && ad[0] == '0');", tc)
        self.assertIn("adsp_init(&aud_dsp, !(h && h[0] == '0'), !(a && a[0] == '0'), !(d && d[0] == '0'));", tc)

    def test_idle_mic_skips_dsp_and_resets_on_resume(self):
        """When only snd_on keeps the mic open (no RTSP audio client, no Listen FIFO, no audio recording),
        aud_pump skips access(speaker-play.lock) and adsp_sample, and resets adsp/aec filter state on resume."""
        src = (SRC / 'rtsp_audio.c').read_text(encoding="utf-8")
        pump = src[src.index('void aud_pump(void)'):]
        self.assertIn('lis = lis_count() > 0;', pump)
        self.assertIn('int rec_w = rec_audio_wanted(), out = aud_tx || rec_w || lis;', pump)
        self.assertIn('if (!out) dsp_active = 0;', pump)
        self.assertIn('adsp_init(&aud_dsp, aud_dsp.hpf, aud_dsp.agc, aud_dsp.duck);', pump)
        self.assertIn('if (out && dsp && aud_dsp.duck) spk =', pump)
        self.assertIn('if (!out) continue;', pump)
        self.assertIn('if (lis) { pcm[pn++] =', pump)
        self.assertLess(pump.index('if (!out) continue;'), pump.index('adsp_sample(&aud_dsp, s, spk)'))
        self.assertLess(pump.index('lvl_add(&snd_w, s)'), pump.index('if (!out) continue;'))


class Retention(unittest.TestCase):
    """Item 15: files with motion or a sound event get a .evt marker; with REC_KEEP_EVENTS a full card loses the
    recordings without an event first, the event clips only when nothing else is left"""

    @classmethod
    def setUpClass(cls):
        build('test_rec')

    def delete(self, d, keep):
        r = subprocess.run([str(SRC / 'test_rec'), 'delete', str(d), str(keep)], capture_output=True, text=True, timeout=30)
        return r.returncode

    def card(self, d, names, events):
        for n in names:
            (d / (n + '.mp4')).write_bytes(b'x')
            (d / (n + '.jpg')).write_bytes(b'j')
        for n in events:
            (d / (n + '.evt')).write_bytes(b'')

    def left(self, d):
        return sorted(p.stem for p in d.glob('*.mp4'))

    def test_order_with_and_without_keep_events(self):
        names = ['2026-11-0%d_10-00-00' % i for i in range(1, 6)]
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            self.card(d, names, [names[0], names[2]])
            self.assertEqual(self.delete(d, 1), 0)                       # the oldest without an event: day 2
            self.assertEqual(self.left(d), [names[0], names[2], names[3], names[4]])
            self.assertFalse((d / (names[1] + '.jpg')).exists())
            self.delete(d, 1); self.delete(d, 1)                         # days 4 and 5
            self.assertEqual(self.left(d), [names[0], names[2]])
            self.assertEqual(self.delete(d, 1), 0)                       # only event clips left: the oldest of them
            self.assertEqual(self.left(d), [names[2]])
            self.assertFalse((d / (names[0] + '.evt')).exists())         # its marker went with it
            self.assertEqual(self.delete(d, 1), 0)
            self.assertEqual(self.delete(d, 1), 3)                       # nothing left
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            self.card(d, names, [names[0]])
            self.delete(d, 0)                                            # REC_KEEP_EVENTS=0: the oldest, as before
            self.assertEqual(self.left(d), names[1:])

    def test_motion_marks_the_files(self):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            r = subprocess.run([str(SRC / 'test_rec'), str(d), 'h264', '70', '12', '24', '30'],
                               env=dict(os.environ, REC_TEST_ANY_FS='1', REC_TEST_MOTION='1'), capture_output=True, text=True, timeout=120)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            mp4 = sorted(p.stem for p in d.glob('*.mp4'))
            self.assertEqual(len(mp4), 3)
            self.assertEqual(sorted(p.stem for p in d.glob('*.evt')), mp4)
            # item 36: the times of the event inside the file, for the web page's timeline (motion all along: "on 0"
            # at the first picture of each file, no "off")
            for p in d.glob('*.evt'):
                self.assertEqual(p.read_text(encoding="utf-8"), 'on 0\n', p.name)


class Recorder(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        build('test_rec')

    def run_rec(self, d, codec, drop=None, **env):
        args = [str(SRC / 'test_rec'), str(d), codec, '70', '12', '24', '30'] + ([str(drop)] if drop is not None else [])
        r = subprocess.run(args, env=dict(os.environ, REC_TEST_ANY_FS='1', **env), capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return sorted(d.glob('*.mp4'))

    def test_failover_status_and_hook(self):
        # REC_WHEN=offline: the recorder is away -> the card records (failover=1, hook "on"), it is back -> standby after the post-roll
        # (failover=0, hook "off"); one start counted, written with the state, not per frame
        with tempfile.TemporaryDirectory() as t:
            d = Path(t) / 'card'
            d.mkdir()
            hook = Path(t) / 'hook.sh'
            log = Path(t) / 'hook.log'
            fds = Path(t) / 'hook.fds'
            # mode 644 on purpose (as on the camera): it is run through /bin/sh; and it must inherit nothing beyond 0-2
            hook.write_text('echo "$1" >> "%s"\nls /proc/$$/fd >> "%s"\n' % (log, fds), encoding='utf-8', newline='\n')
            hook.chmod(0o644)
            self.run_rec(d, 'h264', REC_TEST_FAILOVER=str(hook))
            self.assertEqual(log.read_text(encoding='utf-8').split(), ['on', 'off'])
            seen = {int(x) for x in fds.read_text(encoding='utf-8').split()}
            self.assertFalse([x for x in seen if 3 <= x < 10], seen)    # 0-2 and the shell's own script handle (10), the redirections (11) only
            st = dict(l.split('=', 1) for l in (d / 'status').read_text(encoding='utf-8').splitlines())
            self.assertEqual((st['mode'], st['failover'], st['failover_count']), ('offline', '0', '1'))
            self.assertGreater(int(st['failover_since']), 1_000_000_000)
            self.assertTrue(list(d.glob('*.mp4')))

    def check_files(self, files, codec, total):
        self.assertEqual(len(files), 3, files)
        n = 0
        for f in files:
            self.assertRegex(f.name, r'^\d{4}-\d\d-\d\d_\d\d-\d\d-\d\d\.mp4$')
            m = Mp4(f)
            self.assertEqual(m.timescale(), 90000)
            typ, cp, w, h = m.track()
            self.assertEqual((w, h), (640, 360))
            self.assertEqual(typ, 'hvc1' if codec == 'h265' else 'avc1')
            self.assertEqual(cp[0], 1)
            if codec == 'h265':
                self.assertEqual(cp[1:13], bytes([0x01, 0x60, 0, 0, 0, 0x90, 0, 0, 0, 0, 0, 93]))
                self.assertEqual(cp[22], 3)                   # VPS, SPS, PPS arrays
            else:
                self.assertEqual(cp[1:4], bytes([66, 0xc0, 30]))
            blocks = m.samples()
            self.assertTrue(blocks[0][1], 'a file starts with a keyframe')
            times = [t for t, _, _ in blocks]
            self.assertEqual(times, sorted(times))
            self.assertEqual(times[0], 0)
            for t, key, nals in blocks:                       # no parameter sets / AUDs in the samples
                types = [(x >> 1) & 63 if codec == 'h265' else x & 31 for x in nals]
                self.assertTrue(all(not (32 <= x <= 35) if codec == 'h265' else x not in (7, 8, 9) for x in types))
                self.assertEqual(key, (types[0] == 19) if codec == 'h265' else (types[0] == 5))
            # thumbnail next to the file
            j = f.with_suffix('.jpg')
            self.assertTrue(j.exists(), j)
            self.assertTrue(j.read_bytes().startswith(b'\xff\xd8'))
            n += len(blocks)
        self.assertEqual(n, total)

    def test_h264_h265(self):
        for codec in ('h264', 'h265'):
            for drop in (None, 50):
                with self.subTest(codec=codec, drop=drop), tempfile.TemporaryDirectory() as d:
                    files = self.run_rec(Path(d), codec, drop)
                    # 840 frames, 30 s files cut at keyframes (every 2 s); a lost frame skips to the next keyframe (72)
                    self.check_files(files, codec, 840 if drop is None else 840 - 22)
                    st = (Path(d) / 'status').read_text(encoding="utf-8")
                    self.assertIn('codec=%s' % codec, st)
                    self.assertIn('thumbs=3', st)

    def test_idle_ring_released_and_reused(self):
        """AU-26 (a): the mode off for the idle time with an empty ring: its pages go back to the kernel (mincore sees
        none resident), and the next recording uses the same ring again (a second file, every frame in it)"""
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            r = subprocess.run([str(SRC / 'test_rec'), str(d), 'h264', '10', '12', '24', '30'],
                               env=dict(os.environ, REC_TEST_ANY_FS='1', REC_TEST_IDLE='1'), capture_output=True, text=True, timeout=60)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            m = re.search(r'ring resident before (-?\d+) after release (-?\d+) after restart (-?\d+) \((\d+) frames', r.stdout)
            self.assertTrue(m, r.stdout + r.stderr)
            before, after, again, n2 = (int(x) for x in m.groups())
            self.assertGreater(before, 10, 'the ring was used (about 100 KB of frames)')
            self.assertEqual(after, 0, r.stderr)
            self.assertGreater(again, 0)
            self.assertEqual(n2, 48)
            self.assertIn('queue memory released', r.stderr)
            files = sorted(d.glob('*.mp4'))
            self.assertEqual(len(files), 2, files)
            self.assertEqual([len(Mp4(f).samples()) for f in files], [120, 48])

    def check_audio(self, files, hole):
        """two tracks (video, 'alaw' 8 kHz mono), audio interleaved in every fragment, on the video clock"""
        total = 0
        for j, f in enumerate(files):
            m = Mp4(f)
            a = Mp4Audio(m)
            self.assertEqual(a.ntrak, 2)
            self.assertEqual((a.handler(0), a.handler(1)), (b'vide', b'soun'))
            self.assertEqual(a.entry(), ('alaw', 1, 16, 8000))
            self.assertEqual(a.timescale(), 8000)
            self.assertEqual(len(list(boxes(m.b, *child(m.b, *m.moov, 'mvex')))), 2, 'a trex per track')
            frags = a.fragments()
            self.assertLessEqual(len(m.frags) - len(frags), 2 if hole is not None else 0, 'fragments without sound')
            pcm, pos = [], None
            for base, sizes, data in frags:
                if pos is not None:
                    self.assertEqual(base, pos, 'audio track continuous (holes are filled with silence)')
                pos = base + sum(sizes)
                self.assertTrue(all(0 < x <= 160 for x in sizes))
                pcm += [alaw_decode(x) for x in data]
            first = frags[0][0]
            self.assertLess(first, 8000 * 0.5, 'the audio starts with the file')
            audio_s = (frags[-1][0] + sum(frags[-1][1])) / 8000
            video_s = m.samples()[-1][0] / 1000
            self.assertLess(abs(audio_s - video_s), 1.5, 'audio and video span the same time')
            # the tone has 0.4 s of silence at 9.0 s, 19.0 s, 29.0 s of the 10 s clock; files start on a multiple of 10 s
            for want in (9.0, 19.0, 29.0):
                if (len(pcm) + first) / 8000 < want + 0.5:
                    continue
                i = int(want * 8000) - first
                self.assertLessEqual(max(abs(x) for x in pcm[i + 200:i + 2800]), 16, 'silence at %.1f s' % want)
                self.assertGreater(max(abs(x) for x in pcm[i - 800:i - 100]), 3000, 'tone before %.1f s' % want)
                self.assertGreater(max(abs(x) for x in pcm[i + 3300:i + 4000]), 3000, 'tone after %.1f s' % want)
                # start of the silence within 20 ms of the video clock
                k = i - 400
                while abs(pcm[k]) > 16 or abs(pcm[k + 1]) > 16 or abs(pcm[k + 2]) > 16:
                    k += 1
                self.assertLess(abs(k - i), 160, 'silence starts at %.1f s (found %.3f)' % (want, (k + first) / 8000))
            w = pcm[2000:10000]
            zc = sum(1 for x, y in zip(w, w[1:]) if (x < 0) != (y < 0)) / 2
            self.assertAlmostEqual(zc, 440, delta=4, msg='440 Hz tone')
            total += len(pcm)
        return total

    def test_audio_track(self):
        for codec in ('h264', 'h265'):
            for kw in ({}, {'drop': 50}, {'hole': 3}):
                with self.subTest(codec=codec, **kw), tempfile.TemporaryDirectory() as d:
                    hole = kw.get('hole')
                    env = {'REC_TEST_AUDIO': '1'}
                    if hole is not None:
                        env['REC_TEST_AUDIO_HOLE'] = str(hole)
                    files = self.run_rec(Path(d), codec, kw.get('drop'), **env)
                    self.assertEqual(len(files), 3)
                    n = self.check_audio(files, hole)
                    self.assertGreater(n, 60 * 8000)
                    st = (Path(d) / 'status').read_text(encoding="utf-8")
                    self.assertIn('audio=alaw', st)

    # ---- RTSP_REC_AAC=1: the audio track as AAC-LC (aacenc.c), browsers play it -------------------------------------
    @staticmethod
    def pcm_stats(v):
        """(rms of 2..3 s, zero crossings per second there, [(wanted, start, end, noise) of the silences at 9, 19, 29 s])"""
        def rms(a, c):
            w = v[int(a * 8000):int(c * 8000)]
            return math.sqrt(sum(x * x for x in w) / max(len(w), 1))
        w = v[16000:24000]
        zc = sum(1 for x, y in zip(w, w[1:]) if (x < 0) != (y < 0)) / 2
        sil = []
        for want in (9.0, 19.0, 29.0):
            if len(v) / 8000 < want + 0.5:
                continue
            t = want - 0.3
            while rms(t, t + 0.01) > 300:
                t += 0.01
            t2 = t
            while rms(t2, t2 + 0.01) < 1000:
                t2 += 0.01
            sil.append((want, t, t2, rms(want + 0.1, want + 0.3)))
        return rms(2, 3), zc, sil

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'ffmpeg + ffprobe')
    def test_aac_audio_track(self):
        """the files carry mp4a + esds (AAC-LC 8 kHz mono): ffprobe reads them, ffmpeg decodes the sound without a complaint,
        the tone is 440 Hz at its level, its silences start and end on the video clock, the track lasts as long as the picture"""
        for codec, kw in (('h264', {}), ('h265', {}), ('h264', {'drop': 50}), ('h264', {'hole': 3})):
            with self.subTest(codec=codec, **kw), tempfile.TemporaryDirectory() as d:
                env = {'REC_TEST_AUDIO': '1', 'REC_TEST_AAC': '1'}
                if 'hole' in kw:
                    env['REC_TEST_AUDIO_HOLE'] = str(kw['hole'])
                files = self.run_rec(Path(d), codec, kw.get('drop'), **env)
                self.assertEqual(len(files), 3)
                self.assertIn('audio=aac', (Path(d) / 'status').read_text(encoding="utf-8"))
                for f in files:
                    self.assertEqual(Mp4Audio(Mp4(f)).ntrak, 2)
                    raw = f.read_bytes()
                    j = raw.index(b'esds')
                    self.assertIn(b'mp4a', raw[:j])
                    self.assertNotIn(b'alaw', raw[:j + 200])
                    self.assertEqual(raw[j + 4:j + 8], bytes(4), 'esds is a full box')
                    self.assertIn(bytes([5, 2, 0x15, 0x88]), raw[j:j + 64], 'AudioSpecificConfig: AAC-LC, 8000 Hz, mono')
                    pr = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'stream=codec_name,codec_type,sample_rate,channels,duration',
                                         '-of', 'compact', str(f)], capture_output=True, text=True)
                    rows = [dict(kv.split('=', 1) for kv in x.split('|')[1:]) for x in pr.stdout.split()]
                    arow = [x for x in rows if x['codec_type'] == 'audio'][0]
                    vrow = [x for x in rows if x['codec_type'] == 'video'][0]
                    self.assertEqual((arow['codec_name'], arow['sample_rate'], arow['channels']), ('aac', '8000', '1'), pr.stdout + pr.stderr)
                    self.assertLess(abs(float(arow['duration']) - float(vrow['duration'])), 0.4, 'audio as long as the picture: %s' % pr.stdout)
                    out = Path(d) / (f.name + '.pcm')
                    dec = subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', str(f), '-map', '0:a', '-f', 's16le', '-ar', '8000', '-ac', '1', str(out)],
                                         capture_output=True, text=True)
                    err = [x for x in dec.stderr.splitlines() if not re.match(r'^\s*(\[(h264|hevc)|Last message)', x)]
                    self.assertEqual(err, [], 'ffmpeg decodes the AAC track without a complaint')
                    b = out.read_bytes()
                    v = struct.unpack('<%dh' % (len(b) // 2), b)
                    rms, zc, sil = self.pcm_stats(v)
                    self.assertAlmostEqual(rms, 8000 / math.sqrt(2), delta=450, msg='tone level')
                    self.assertAlmostEqual(zc, 440, delta=4, msg='440 Hz tone')
                    self.assertTrue(sil)
                    for want, t0, t1, noise in sil:
                        self.assertLess(abs(t0 - want), 0.03, 'silence starts on the video clock at %.1f s (found %.3f)' % (want, t0))
                        self.assertLess(abs(t1 - (want + 0.4)), 0.04, 'silence ends at %.1f s (found %.3f)' % (want + 0.4, t1))
                        self.assertLess(noise, 40, 'no coding noise in the silence')

    @unittest.skipUnless(shutil.which('ffmpeg'), 'ffmpeg')
    def test_aacenc_tones_decode(self):
        """aacenc.c alone: tones from 150 to 3600 Hz come back from ffmpeg at the right frequency and level, one frame
        late (the MDCT overlap), and a loud noise stays near the bit rate asked for"""
        build('test_aacenc')
        exe = str(SRC / 'test_aacenc')
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            for hz in (150, 440, 1000, 2500, 3600):
                pcm, aac, dec = d / 'in.s16', d / 'o.aac', d / 'o.s16'
                subprocess.run([exe, 'sine', str(pcm), str(hz), '9000', '3'], check=True)
                subprocess.run([exe, 'adts', str(pcm), str(aac), '24000'], check=True, capture_output=True)
                r = subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', str(aac), '-f', 's16le', '-ar', '8000', '-ac', '1', str(dec)],
                                   capture_output=True, text=True)
                self.assertEqual(r.stderr.strip(), '', 'ffmpeg decodes %d Hz' % hz)
                b = dec.read_bytes()
                v = struct.unpack('<%dh' % (len(b) // 2), b)
                self.assertEqual(len(v), 23 * 1024, 'whole frames')
                mid = v[8000:16000]
                zc = sum(1 for x, y in zip(mid, mid[1:]) if (x < 0) != (y < 0)) / 2 / (len(mid) / 8000)
                self.assertAlmostEqual(zc, hz, delta=3, msg='%d Hz' % hz)
                level = math.sqrt(sum(x * x for x in mid) / len(mid))
                self.assertAlmostEqual(level, 9000 / math.sqrt(2), delta=120, msg='level at %d Hz' % hz)
                self.assertLess(max(abs(x) for x in v[:512]), 150, 'the first frame is the silent lead-in (the onset pre-echo stays small)')
            rnd = bytes((i * 7919 + (i >> 3) * 104729) & 0xff for i in range(8000 * 6 * 2))
            (d / 'n.s16').write_bytes(rnd)
            r = subprocess.run([exe, 'raw', str(d / 'n.s16'), str(d / 'n.bin'), '16000'], capture_output=True, text=True, check=True)
            bps = float(re.search(r'([\d.]+) bit/s', r.stderr).group(1))
            self.assertLess(bps, 16000 * 1.1)

    def test_aac_switch_is_on_unless_zero(self):
        src = (SRC / 'tc100_rtsp.c').read_text(encoding="utf-8")
        self.assertIn("rc.aac = !(ea && ea[0] == '0');", src)                    # AU-09
        self.assertIn('getenv("RTSP_REC_AAC")', src)

    def test_audio_off_has_one_track(self):
        with tempfile.TemporaryDirectory() as d:
            files = self.run_rec(Path(d), 'h264')
            m = Mp4(files[0])
            self.assertEqual(Mp4Audio(m).ntrak, 1)
            self.assertIn('audio=off', (Path(d) / 'status').read_text(encoding="utf-8"))

    def test_cut_file_still_parses(self):
        """a file cut by a power loss: the header and every complete fragment stay readable"""
        with tempfile.TemporaryDirectory() as d:
            f = self.run_rec(Path(d), 'h264')[0]
            b = f.read_bytes()
            m = Mp4(f)
            cut = m.frags[5][0]                                  # cut right before fragment 5
            g = Path(d) / 'cut.mp4'
            g.write_bytes(b[:cut])
            c = Mp4(g)
            self.assertEqual(len(c.frags), 5)
            self.assertTrue(c.samples()[0][1])


class LogRotation(unittest.TestCase):
    """RTSP_LOGFILE: the STAT tick (every 5 s) moves a log larger than RTSP_LOGMAX to <file>.1 and goes on in a new file"""
    PORT = 18561

    @classmethod
    def setUpClass(cls):
        build('test_rtsp')

    def run_server(self, tmp, **env):
        log = Path(tmp) / 'tc100_rtsp.log'
        f = open(log, 'ab')
        proc = subprocess.Popen([str(SRC / 'test_rtsp'), '-p', str(self.PORT), '-a', '0', '-s', '0'], cwd=tmp,
                                env=dict(os.environ, **env), stderr=f, stdout=f)
        f.close()
        return proc, log

    def test_rotates_when_too_big_and_keeps_one_old_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc, log = self.run_server(tmp, RTSP_LOGFILE=str(Path(tmp) / 'tc100_rtsp.log'), RTSP_LOGMAX='100')
            try:
                old = Path(str(log) + '.1')
                for _ in range(120):
                    if old.exists() and log.exists() and b'STAT' in log.read_bytes():
                        break
                    time.sleep(0.1)
                self.assertTrue(old.exists(), 'no rotation')
                self.assertIn(b'tc100_rtsp: rtsp://', old.read_bytes())          # the start-up lines went to the old file
                self.assertTrue(log.read_bytes().startswith(b'log rotated\nSTAT'), log.read_bytes()[:80])
            finally:
                proc.terminate()
                proc.wait(10)

    def test_no_rotation_below_the_limit_or_without_the_variable(self):
        for env in ({'RTSP_LOGFILE': 'x', 'RTSP_LOGMAX': '1000000'}, {}):
            with tempfile.TemporaryDirectory() as tmp:
                if 'RTSP_LOGFILE' in env:
                    env = dict(env, RTSP_LOGFILE=str(Path(tmp) / 'tc100_rtsp.log'))
                proc, log = self.run_server(tmp, **env)
                try:
                    for _ in range(120):
                        if b'STAT' in log.read_bytes():
                            break
                        time.sleep(0.1)
                    self.assertIn(b'STAT', log.read_bytes())
                    self.assertFalse(Path(str(log) + '.1').exists())
                    self.assertNotIn(b'log rotated', log.read_bytes())
                finally:
                    proc.terminate()
                    proc.wait(10)


class FailCounters(unittest.TestCase):
    """FAILCOUNT: cumulative failure counters at the end of the STAT line, kept across restarts in a /tmp file"""
    PORT = 18567

    @classmethod
    def setUpClass(cls):
        build('test_rtsp')

    def run_once(self, tmp, counters):
        """start the host server, wait for one STAT line, stop it (SIGTERM); return the last STAT line"""
        log = Path(tmp) / 'tc100_rtsp.log'
        f = open(log, 'wb')
        proc = subprocess.Popen([str(SRC / 'test_rtsp'), '-p', str(self.PORT), '-a', '0', '-s', '0'], cwd=tmp,
                                env=dict(os.environ, RTSP_COUNTERS=str(counters)), stderr=f, stdout=f)
        f.close()
        try:
            for _ in range(150):
                if b'STAT' in log.read_bytes():
                    break
                time.sleep(0.1)
        finally:
            proc.terminate()
            proc.wait(10)
        stat = [l for l in log.read_text(encoding="utf-8").splitlines() if l.startswith('STAT')]
        self.assertTrue(stat, log.read_text(encoding="utf-8"))
        return stat[-1]

    def test_stat_line_ends_with_the_new_fields_and_old_ones_keep_their_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            stat = self.run_once(tmp, Path(tmp) / 'c')
            w = stat.split()
            old = ['cap', 'enc', 'bytes', 'enc_ms', 'snd_ms', 'clients', 'dropped', 'sub_enc', 'sub_bytes', 'rec', 'pp_ms',
                   'sub_ms', 'snd_q', 'snd_qdrop', 'snd_thr_ms', 'snd_wait']
            new = ['starts', 'pic_fail', 'enc_reopen', 'cap_stall', 'dq_err', 'sub_off', 'exit3', 'jpeg', 'qbuf_err', 'jit_us', 'jit_max']	# jpeg: IRQ-SAMPLE, 12-08; qbuf_err: RTSP-QBUF; jit_us/jit_max: RTP-JITTER-01
            self.assertEqual(w[1:1 + 2 * len(old):2], old)
            self.assertEqual(w[1 + 2 * len(old)::2], new)
            self.assertEqual(w[2 + 2 * len(old)::2], ['1', '0', '0', '0', '0', '0', '0', '0', '0', '0', '0'])

    def test_totals_survive_a_restart_and_starts_counts_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            c = Path(tmp) / 'tc100_rtsp.counters'
            c.write_text('starts=4 pic_fail=17 enc_reopen=2 cap_stall=1 dq_err=0 sub_off=3 exit3=2 qbuf_err=0\n')
            stat = self.run_once(tmp, c)
            self.assertTrue(stat.endswith('starts 5 pic_fail 17 enc_reopen 2 cap_stall 1 dq_err 0 sub_off 3 exit3 2 jpeg 0 qbuf_err 0 jit_us 0 jit_max 0'), stat)
            self.assertEqual(c.read_text(encoding="utf-8"), 'starts=5 pic_fail=17 enc_reopen=2 cap_stall=1 dq_err=0 sub_off=3 exit3=2 qbuf_err=0\n')
            stat = self.run_once(tmp, c)        # a kill -TERM and a start again: starts +1, the rest kept
            self.assertTrue(stat.endswith('starts 6 pic_fail 17 enc_reopen 2 cap_stall 1 dq_err 0 sub_off 3 exit3 2 jpeg 0 qbuf_err 0 jit_us 0 jit_max 0'), stat)
            self.assertEqual(c.read_text(encoding="utf-8").split()[0], 'starts=6')
            self.assertFalse(Path(str(c) + '.tmp').exists())

    def test_old_counters_file_without_qbuf_err_and_qbuf_total_kept(self):
        with tempfile.TemporaryDirectory() as tmp:
            c = Path(tmp) / 'c'
            c.write_text('starts=2 pic_fail=0 enc_reopen=0 cap_stall=0 dq_err=0 sub_off=0 exit3=1\n')
            self.assertTrue(self.run_once(tmp, c).endswith('exit3 1 jpeg 0 qbuf_err 0 jit_us 0 jit_max 0'))
            c.write_text('starts=2 exit3=1 qbuf_err=7\n')
            self.assertTrue(self.run_once(tmp, c).endswith('exit3 1 jpeg 0 qbuf_err 7 jit_us 0 jit_max 0'))

    def test_garbage_in_the_file_is_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            c = Path(tmp) / 'c'
            c.write_bytes(b'starts=x pic_fail=-5 bogus=9 enc_reopen=3\n\x00\xff')
            stat = self.run_once(tmp, c)
            self.assertTrue(stat.endswith('starts 1 pic_fail 0 enc_reopen 3 cap_stall 0 dq_err 0 sub_off 0 exit3 0 jpeg 0 qbuf_err 0 jit_us 0 jit_max 0'), stat)

    def test_every_failure_path_is_counted_where_it_happens(self):
        src = (SRC / 'tc100_rtsp.c').read_text(encoding="utf-8")
        i = src.index('s->fails++;')
        self.assertIn('ct_cur[CT_PIC_FAIL]++', src[i:i + 60])
        i = src.index('core reset, encoder closed and opened again')
        self.assertIn('ct_cur[CT_ENC_REOPEN]++', src[i - 120:i])
        i = src.index('capture: no frame for')
        self.assertIn('ct_cur[CT_CAP_STALL]++', src[i:i + 200])
        i = src.index('VIDIOC_DQBUF, &b')
        self.assertIn('ct_cur[CT_DQ_ERR]++', src[i:i + 300])
        self.assertIn('if (exit_code == 3) ct_cur[CT_EXIT3]++;', src)
        self.assertEqual(src.count('ct_save();'), 3)    # at start, at each STAT tick, at exit


class MainSize(unittest.TestCase):
    """Item 8: RTSP_WIDTH=1280 RTSP_HEIGHT=720 gives a 720p main picture, only where the kernel scales the main channel
    (ak39_vi.main_scale, patch 0016); elsewhere 1080p is kept (an older kernel crops: a corner of the picture)."""
    PORT = 18563

    @classmethod
    def setUpClass(cls):
        build('test_rtsp')

    def start_line(self, **env):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / 'log'
            with open(log, 'wb') as f:
                proc = subprocess.Popen([str(SRC / 'test_rtsp'), '-p', str(self.PORT), '-a', '0', '-s', '0'], cwd=tmp,
                                        env=dict(os.environ, **env), stderr=f, stdout=f)
            try:
                for _ in range(100):
                    if b'tc100_rtsp: rtsp://' in log.read_bytes():
                        break
                    time.sleep(0.05)
                return log.read_text(encoding="utf-8")
            finally:
                proc.terminate()
                proc.wait(10)

    def test_720p_with_a_scaling_kernel(self):
        with tempfile.NamedTemporaryFile() as param:
            out = self.start_line(RTSP_WIDTH='1280', RTSP_HEIGHT='720', TC100_VI_SCALE_PARAM=param.name)
        self.assertIn('/  1280x720 ', out)

    def test_1080p_kept_on_an_older_kernel_or_another_size(self):
        out = self.start_line(RTSP_WIDTH='1280', RTSP_HEIGHT='720', TC100_VI_SCALE_PARAM='/nonexistent/main_scale')
        self.assertIn('crops instead of scaling', out)
        self.assertIn('/  1920x1080 ', out)
        with tempfile.NamedTemporaryFile() as param:
            out = self.start_line(RTSP_WIDTH='1600', RTSP_HEIGHT='900', TC100_VI_SCALE_PARAM=param.name)
        self.assertIn('only 1920x1080 or 1280x720', out)
        self.assertIn('/  1920x1080 ', out)

    def test_samplers_follow_the_picture_size(self):
        src = '\n'.join((SRC / f).read_text(encoding="utf-8") for f in ('tc100_rtsp.c', 'rtsp_motion.c'))
        self.assertIn('const int k = W / SW, c = k / 2, k2 = k * 2;', src)      # CPU sub picture: 1 pixel in 3 or 2
        self.assertIn('int dx = W / MD_GW, dy = H / MD_GH, ox = dx / 2, oy = dy / 2, row_step = dy * W;', src)
        self.assertIn('int sc = W / SW, xstep = 16 * sc;', src)
        self.assertNotIn('#define W 1920', src)


if __name__ == '__main__':
    unittest.main()
