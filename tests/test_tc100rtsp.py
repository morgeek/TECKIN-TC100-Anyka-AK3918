#!/usr/bin/env python3
"""Host tests of src/tc100rtsp: util.h (RTSP path -> stream, dBFS meter, motion zones), rec.c (fragmented MP4 recorder) and
livemp4.c (live view: fragmented MP4 to the browser).

Needs gcc only (no ffmpeg): the recorder is fed synthetic H.264 / H.265 access units (real SPS, dummy slices) and its
files are checked with a small ISO box reader below. Run: python3 tests/test_tc100rtsp.py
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
import tempfile
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src' / 'tc100rtsp'


def boxes(b, start, end):
    """(type, data_start, box_end) of the ISO boxes in b[start:end]"""
    i = start
    while i < end:
        size, typ = struct.unpack('>I4s', b[i:i + 8])
        d = i + 8
        if size == 1:
            size = struct.unpack('>Q', b[d:d + 8])[0]
            d += 8
        if size < 8 or i + size > end:
            raise ValueError('box %r at %d runs past its parent' % (typ, i))
        yield typ.decode('latin-1'), d, i + size
        i += size


def child(b, d, e, *path):
    """data range of the box found by following path from b[d:e]"""
    for want in path:
        for typ, cd, ce in boxes(b, d, e):
            if typ == want:
                d, e = cd, ce
                break
        else:
            return None
    return d, e


class Mp4:
    """fragmented MP4: ftyp, moov, then moof + mdat pairs"""
    def __init__(self, path):
        b = path.read_bytes()
        self.b = b
        top = list(boxes(b, 0, len(b)))
        assert top[0][0] == 'ftyp' and b[top[0][1]:top[0][1] + 4] == b'isom', 'ftyp isom first'
        assert top[1][0] == 'moov'
        self.moov = top[1][1:]
        self.frags = []                                     # (moof start, moof range, mdat data range)
        rest = top[2:]
        assert len(rest) % 2 == 0, 'moof/mdat pairs'
        for k in range(0, len(rest), 2):
            mo, md = rest[k], rest[k + 1]
            assert mo[0] == 'moof' and md[0] == 'mdat'
            self.frags.append((mo[1] - 8, mo[1:], md[1:]))
        assert child(b, *self.moov, 'mvex', 'trex'), 'fragments announced'

    def timescale(self):
        d, _ = child(self.b, *self.moov, 'trak', 'mdia', 'mdhd')
        return struct.unpack('>I', self.b[d + 12:d + 16])[0]

    def track(self):
        """sample entry type, its avcC / hvcC payload, width, height"""
        d, e = child(self.b, *self.moov, 'trak', 'mdia', 'minf', 'stbl', 'stsd')
        typ, sd, se = next(boxes(self.b, d + 8, e))         # stsd: version/flags + entry count
        w, h = struct.unpack('>HH', self.b[sd + 24:sd + 28])
        cfg = child(self.b, sd + 78, se, 'hvcC' if typ == 'hvc1' else 'avcC')
        return typ, self.b[cfg[0]:cfg[1]], w, h

    def samples(self):
        """(time_ms, key, nal types) per sample; checks sequence numbers, data offsets and the NAL length framing"""
        out, seq = [], 0
        for start, (md, me), (dd, de) in self.frags:
            f = child(self.b, md, me, 'mfhd')
            n = struct.unpack('>I', self.b[f[0] + 4:f[0] + 8])[0]
            assert n == seq + 1, 'fragment numbers'
            seq = n
            t = child(self.b, md, me, 'traf', 'tfdt')
            assert self.b[t[0]] == 1
            base = struct.unpack('>Q', self.b[t[0] + 4:t[0] + 12])[0]
            r = child(self.b, md, me, 'traf', 'trun')
            flags = struct.unpack('>I', self.b[r[0]:r[0] + 4])[0] & 0xffffff
            assert flags == 0x701
            count, off = struct.unpack('>Ii', self.b[r[0] + 4:r[0] + 12])
            assert start + off == dd, 'data offset points at the mdat payload'
            i, t90 = dd, base
            for k in range(count):
                dur, size, sf = struct.unpack('>III', self.b[r[0] + 12 + 12 * k:r[0] + 24 + 12 * k])
                end, nals = i + size, []
                while i < end:
                    ln = struct.unpack('>I', self.b[i:i + 4])[0]
                    assert ln > 0 and i + 4 + ln <= end, 'NAL length framing'
                    nals.append(self.b[i + 4])
                    i += 4 + ln
                assert i == end
                out.append((t90 * 1000 // 90000, sf == 0x02000000, nals))
                t90 += dur
            assert i <= de, 'the samples stay inside the mdat (audio follows them)'
            assert (t90 - base) <= 90000 + 9000, 'one fragment per second at most'
        return out


def alaw_decode(a):
    a ^= 0x55
    t = (a & 0x0f) << 4
    seg = (a & 0x70) >> 4
    if seg == 0:
        t += 8
    elif seg == 1:
        t += 0x108
    else:
        t = (t + 0x108) << (seg - 1)
    return t if a & 0x80 else -t


class Mp4Audio:
    """the second track of a recording: sample entry, fragments (second traf of each moof), A-law bytes"""
    def __init__(self, m):
        self.m, b = m, m.b
        traks = [(d, e) for typ, d, e in boxes(b, *m.moov) if typ == 'trak']
        self.traks = traks
        self.ntrak = len(traks)

    def handler(self, k):
        d, e = self.traks[k]
        h = child(self.m.b, d, e, 'mdia', 'hdlr')
        return self.m.b[h[0] + 8:h[0] + 12]

    def entry(self):
        b = self.m.b
        d, e = child(b, *self.traks[1], 'mdia', 'minf', 'stbl', 'stsd')
        typ, sd, se = next(boxes(b, d + 8, e))
        ch, bits, cid, pk, rate = struct.unpack('>HHHHI', b[sd + 16:sd + 28])
        return typ, ch, bits, rate >> 16

    def timescale(self):
        d, e = child(self.m.b, *self.traks[1], 'mdia', 'mdhd')
        return struct.unpack('>I', self.m.b[d + 12:d + 16])[0]

    def fragments(self):
        """(tfdt, [sizes], bytes) per fragment; checks track ids, data offsets and that the mdat holds video then audio"""
        b, out = self.m.b, []
        for start, (md, me), (dd, de) in self.m.frags:
            trafs = [(d, e) for typ, d, e in boxes(b, md, me) if typ == 'traf']
            assert len(trafs) in (1, 2), 'one traf per track per moof (none for audio when a fragment holds no sound)'
            if len(trafs) == 1:
                continue
            ids = []
            for d, e in trafs:
                f = child(b, d, e, 'tfhd')
                ids.append(struct.unpack('>I', b[f[0] + 4:f[0] + 8])[0])
            assert ids == [1, 2], ids
            vr = child(b, *trafs[0], 'trun')
            ar = child(b, *trafs[1], 'trun')
            vflags = struct.unpack('>I', b[vr[0]:vr[0] + 4])[0] & 0xffffff
            aflags = struct.unpack('>I', b[ar[0]:ar[0] + 4])[0] & 0xffffff
            assert (vflags, aflags) == (0x701, 0x301)
            vcount, voff = struct.unpack('>Ii', b[vr[0] + 4:vr[0] + 12])
            acount, aoff = struct.unpack('>Ii', b[ar[0] + 4:ar[0] + 12])
            vbytes = sum(struct.unpack('>I', b[vr[0] + 16 + 12 * k:vr[0] + 20 + 12 * k])[0] for k in range(vcount))
            sizes = []
            for k in range(acount):
                dur, size = struct.unpack('>II', b[ar[0] + 12 + 8 * k:ar[0] + 20 + 8 * k])
                assert dur == size, 'A-law: one tick per byte'
                sizes.append(size)
            assert start + voff == dd and start + aoff == dd + vbytes, 'data offsets'
            assert de - dd == vbytes + sum(sizes), 'mdat = video samples then audio samples'
            t = child(b, *trafs[1], 'tfdt')
            assert b[t[0]] == 1
            base = struct.unpack('>Q', b[t[0] + 4:t[0] + 12])[0]
            out.append((base, sizes, b[aoff + start:aoff + start + sum(sizes)]))
        return out


def build(target):
    subprocess.run(['make', '-s', '-C', str(SRC), target], check=True)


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


FAKE_ARECORD = r"""#!/usr/bin/env python3
# stands in for arecord: a 440 Hz tone, S16_LE 8 kHz mono, 512-byte periods in real time
import math, os, signal, struct, sys, time
signal.signal(signal.SIGTERM, lambda *a: os._exit(0))
open(os.environ['FAKE_ARECORD_PID'], 'w').write(str(os.getpid()))
n, t0 = 0, time.time()
while True:
    b = struct.pack('<256h', *[int(8000 * math.sin(2 * math.pi * 440 * (n + i) / 8000)) for i in range(256)])
    n += 256
    time.sleep(max(0, t0 + n / 8000 - time.time()))
    try:
        os.write(1, b)
    except OSError:
        os._exit(0)
"""
FAKE_APLAY = r"""#!/bin/sh
# stands in for aplay: appends its input to $FAKE_APLAY_OUT, its arguments to $FAKE_APLAY_OUT.args
echo "$@" >> "$FAKE_APLAY_OUT.args"
cat >> "$FAKE_APLAY_OUT"
"""


def rtp(seq, payload, pt=8, ts=None, marker=0):
    ts = seq * 160 if ts is None else ts
    return struct.pack('>BBHII', 0x80, (marker << 7) | pt, seq & 0xffff, ts & 0xffffffff, 0x1234) + payload


def alaw_enc(s):
    mask = 0xD5
    if s < 0:
        mask = 0x55
        s = -s - 1
    s = min(s, 32767)
    if s < 256:
        return ((s >> 4) ^ mask) & 0xff
    e = 1
    while e < 7 and s >= (512 << (e - 1)):
        e += 1
    return (((e << 4) | ((s >> (e + 3)) & 0x0f)) ^ mask) & 0xff


def tone_alaw(hz, start, n):
    return bytes(alaw_enc(int(8000 * math.sin(2 * math.pi * hz * (start + i) / 8000))) for i in range(n))


def freq(pcm_bytes):
    """frequency of an S16_LE mono 8 kHz signal from its zero crossings"""
    v = struct.unpack('<%dh' % (len(pcm_bytes) // 2), pcm_bytes[:len(pcm_bytes) // 2 * 2])
    zc = sum(1 for a, b in zip(v, v[1:]) if (a < 0) != (b < 0))
    return zc / 2 / (len(v) / 8000)


class RtspClient:
    def __init__(self, port, auth=True):
        self.s = socket.create_connection(('127.0.0.1', port), timeout=5)
        self.cseq = 0
        self.auth = auth
        self.extra = b''

    def request(self, method, url, *headers, expect=200):
        self.cseq += 1
        h = ['%s %s RTSP/1.0' % (method, url), 'CSeq: %d' % self.cseq] + list(headers)
        if self.auth:
            h.append('Authorization: Basic ' + base64.b64encode(b'root:pw').decode())
        self.s.sendall(('\r\n'.join(h) + '\r\n\r\n').encode())
        buf = self.extra
        while b'\r\n\r\n' not in buf:
            buf += self.s.recv(4096)
        head, _, rest = buf.partition(b'\r\n\r\n')
        lines = head.decode().split('\r\n')
        code = int(lines[0].split()[1])
        hd = {k.lower(): v.strip() for k, v in (ln.split(':', 1) for ln in lines[1:])}
        n = int(hd.get('content-length', 0))
        while len(rest) < n:
            rest += self.s.recv(4096)
        self.extra = rest[n:]
        if expect:
            assert code == expect, (method, url, code, head)
        return code, hd, rest[:n].decode()

    def interleaved(self, ch, pkt):
        self.s.sendall(b'$' + bytes([ch]) + struct.pack('>H', len(pkt)) + pkt)

    def frames(self, seconds):
        """interleaved frames (channel, payload) received during <seconds>"""
        out, buf, end = [], self.extra, time.time() + seconds
        while time.time() < end:
            r, _, _ = select.select([self.s], [], [], 0.1)
            if r:
                d = self.s.recv(65536)
                if not d:
                    break
                buf += d
            while len(buf) >= 4 and buf[0] == 0x24:
                n = struct.unpack('>H', buf[2:4])[0]
                if len(buf) < 4 + n:
                    break
                out.append((buf[1], buf[4:4 + n]))
                buf = buf[4 + n:]
        self.extra = buf
        return out

    def close(self):
        self.s.close()



def wait_speaker_free(timeout=10.0, remove=True):
    """True when /tmp/speaker-play.lock is gone within timeout. remove: then take away what is left (a lock from
    outside the tests, before a server starts). Since the review of 2026-11-11 a stopped server waits for its player,
    whose trap removes the lock: tearDown checks that nothing is left instead of hiding it."""
    end = time.time() + timeout
    while os.path.isdir('/tmp/speaker-play.lock') and time.time() < end:
        time.sleep(0.1)
    free = not os.path.isdir('/tmp/speaker-play.lock')
    if remove:
        subprocess.run(['rmdir', '/tmp/speaker-play.lock'], stderr=subprocess.DEVNULL)
    return free


class Server(unittest.TestCase):
    """tc100_rtsp built for the host (make test_rtsp: no camera, no encoder) with fake arecord / aplay: RTSP, the audio
    track, the ONVIF backchannel to the speaker, and the FIFO listeners of the web UI's Listen button"""
    PORT = 18554
    audio = 1
    password = True
    boot_conf = ''
    env = {}
    live_stream = False                                          # feed the browser live view from a synthetic stream

    @classmethod
    def setUpClass(cls):
        build('test_rtsp')

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        (t / 'bin').mkdir()
        (t / 'conf').mkdir()
        for name, body in (('arecord', FAKE_ARECORD), ('aplay', FAKE_APLAY), ('amixer', '#!/bin/sh\nexit 0\n')):
            (t / 'bin' / name).write_text(body)
            (t / 'bin' / name).chmod(0o755)
        if self.boot_conf:
            (t / 'conf' / 'boot.conf').write_text(self.boot_conf)
        (t / 'pw').write_text('pw\n' if self.password else '\n')
        self.out = t / 'aplay.out'
        self.pidf = t / 'arecord.pid'
        self.listen = t / 'listen'
        self.live = t / 'live'
        wait_speaker_free()
        env = dict(os.environ, PATH=str(t / 'bin') + os.pathsep + os.environ['PATH'], FAKE_APLAY_OUT=str(self.out),
                   FAKE_ARECORD_PID=str(self.pidf), TC100_LISTEN_DIR=str(self.listen), TC100_LIVE_DIR=str(self.live),
                   TC100_SPEAKER_SCRIPT=str(ROOT / 'scripts' / 'speaker-play.sh'), **self.env)
        if self.live_stream:
            (t / 'live.h264').write_bytes(synthetic_h264())
            env['TC100_LIVE_TEST_FILE'] = str(t / 'live.h264')
        self.log = open(t / 'server.log', 'w')
        shutil.copy(SRC / 'test_rtsp', t / 'bin' / 'tc100_rtsp')           # the CGI finds it by this name (pidof)
        self.proc = subprocess.Popen([str(t / 'bin' / 'tc100_rtsp'), '-p', str(self.PORT), '-w', str(t / 'pw'), '-a', str(self.audio),
                                      '-s', '0', '-S', str(t / 'level')],
                                     cwd=t, env=env, stderr=self.log, stdout=subprocess.DEVNULL)
        for _ in range(50):
            try:
                socket.create_connection(('127.0.0.1', self.PORT), timeout=1).close()
                break
            except OSError:
                time.sleep(0.1)
        else:
            self.fail('server did not start')
        self.clients = []

    def tearDown(self):
        for c in self.clients:
            c.close()
        self.proc.terminate()
        try:
            self.proc.wait(10)
        except subprocess.TimeoutExpired:
            self.proc.kill()
        log = Path(self.log.name).read_text(encoding="utf-8")
        self.log.close()
        free = wait_speaker_free(2.0)
        if os.environ.get('TC100_TEST_VERBOSE'):
            print('---- server log of %s ----\n%s' % (self.id(), log))
        self.tmp.cleanup()
        self.assertTrue(free, 'the stopped server left /tmp/speaker-play.lock behind (talk_shutdown)')

    def client(self, auth=True):
        c = RtspClient(self.PORT, auth)
        self.clients.append(c)
        return c

    URL = 'rtsp://127.0.0.1:18554/video0'

    def describe(self, c, require=True):
        h = ['Accept: application/sdp'] + (['Require: www.onvif.org/ver20/backchannel'] if require else [])
        return c.request('DESCRIBE', self.URL, *h)[2]

    def talk_session(self, c, tcp=True, port=None):
        self.describe(c)
        if tcp:
            _, hd, _ = c.request('SETUP', self.URL + '/track3', 'Transport: RTP/AVP/TCP;unicast;interleaved=4-5')
            self.assertIn('interleaved=4-5', hd['transport'])
        else:
            _, hd, _ = c.request('SETUP', self.URL + '/track3', 'Transport: RTP/AVP;unicast;client_port=%d-%d' % (port, port + 1))
            self.assertIn('server_port=5004-5005', hd['transport'])
        c.request('PLAY', self.URL, 'Session: ' + hd['session'].split(';')[0])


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
            new = ['starts', 'pic_fail', 'enc_reopen', 'cap_stall', 'dq_err', 'sub_off', 'exit3', 'jpeg', 'qbuf_err']	# jpeg: IRQ-SAMPLE, 12-08; qbuf_err: RTSP-QBUF
            self.assertEqual(w[1:1 + 2 * len(old):2], old)
            self.assertEqual(w[1 + 2 * len(old)::2], new)
            self.assertEqual(w[2 + 2 * len(old)::2], ['1', '0', '0', '0', '0', '0', '0', '0', '0'])

    def test_totals_survive_a_restart_and_starts_counts_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            c = Path(tmp) / 'tc100_rtsp.counters'
            c.write_text('starts=4 pic_fail=17 enc_reopen=2 cap_stall=1 dq_err=0 sub_off=3 exit3=2 qbuf_err=0\n')
            stat = self.run_once(tmp, c)
            self.assertTrue(stat.endswith('starts 5 pic_fail 17 enc_reopen 2 cap_stall 1 dq_err 0 sub_off 3 exit3 2 jpeg 0 qbuf_err 0'), stat)
            self.assertEqual(c.read_text(encoding="utf-8"), 'starts=5 pic_fail=17 enc_reopen=2 cap_stall=1 dq_err=0 sub_off=3 exit3=2 qbuf_err=0\n')
            stat = self.run_once(tmp, c)        # a kill -TERM and a start again: starts +1, the rest kept
            self.assertTrue(stat.endswith('starts 6 pic_fail 17 enc_reopen 2 cap_stall 1 dq_err 0 sub_off 3 exit3 2 jpeg 0 qbuf_err 0'), stat)
            self.assertEqual(c.read_text(encoding="utf-8").split()[0], 'starts=6')
            self.assertFalse(Path(str(c) + '.tmp').exists())

    def test_old_counters_file_without_qbuf_err_and_qbuf_total_kept(self):
        with tempfile.TemporaryDirectory() as tmp:
            c = Path(tmp) / 'c'
            c.write_text('starts=2 pic_fail=0 enc_reopen=0 cap_stall=0 dq_err=0 sub_off=0 exit3=1\n')
            self.assertTrue(self.run_once(tmp, c).endswith('exit3 1 jpeg 0 qbuf_err 0'))
            c.write_text('starts=2 exit3=1 qbuf_err=7\n')
            self.assertTrue(self.run_once(tmp, c).endswith('exit3 1 jpeg 0 qbuf_err 7'))

    def test_garbage_in_the_file_is_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            c = Path(tmp) / 'c'
            c.write_bytes(b'starts=x pic_fail=-5 bogus=9 enc_reopen=3\n\x00\xff')
            stat = self.run_once(tmp, c)
            self.assertTrue(stat.endswith('starts 1 pic_fail 0 enc_reopen 3 cap_stall 0 dq_err 0 sub_off 0 exit3 0 jpeg 0 qbuf_err 0'), stat)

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
        self.assertIn('const int k = W / SW, c = k / 2;', src)                  # CPU sub picture: 1 pixel in 3 or 2
        self.assertIn('sy[(y * (H / MD_GH) + H / MD_GH / 2) * W + x * (W / MD_GW) + W / MD_GW / 2]', src)
        self.assertNotIn('#define W 1920', src)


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


BASIC = 'Authorization: Basic ' + base64.b64encode(b'root:pw').decode()


def rtsp_raw(s, req, timeout=3.0):
    """send one request (text), return (status, headers, body) of the answer; None when the peer closed"""
    s.sendall(req.encode() if isinstance(req, str) else req)
    s.settimeout(timeout)
    buf = b''
    try:
        while b'\r\n\r\n' not in buf:
            d = s.recv(4096)
            if not d:
                return None
            buf += d
    except (ConnectionResetError, socket.timeout):
        return None
    head, _, rest = buf.partition(b'\r\n\r\n')
    lines = head.decode().split('\r\n')
    hd = {}
    for ln in lines[1:]:
        k, _, v = ln.partition(':')
        hd.setdefault(k.lower(), v.strip())
    return int(lines[0].split()[1]), hd, rest


def digest_hdr(method, uri, nonce, pw='pw', user='root'):
    md5 = lambda t: hashlib.md5(t.encode()).hexdigest()
    resp = md5('%s:%s:%s' % (md5('%s:TC100:%s' % (user, pw)), nonce, md5('%s:%s' % (method, uri))))
    return 'Authorization: Digest username="%s", realm="TC100", nonce="%s", uri="%s", response="%s"' % (user, nonce, uri, resp)


def nonce_of(hd):
    return re.search(r'nonce="([0-9a-f]+)"', hd['www-authenticate']).group(1)


def conn_from(port, src=None):
    s = socket.socket()
    s.settimeout(3)
    if src:
        s.bind((src, 0))
    s.connect(('127.0.0.1', port))
    return s


def alias_ok(addr):
    t = socket.socket()
    try:
        t.bind((addr, 0))
        return True
    except OSError:
        return False
    finally:
        t.close()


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


def synthetic_h264(n=40, gop=10):
    """Annex B stream, one access unit per frame (AUD first), a 640x360 baseline SPS, dummy slices; the first frame is an IDR"""
    out, seed = bytearray(), 1
    for f in range(n):
        key = f % gop == 0
        out += b'\0\0\1\x09\xf0'
        if key:
            out += b'\0\0\0\1' + bytes([0x67, 0x42, 0xc0, 0x1e, 0xda, 0x02, 0x80, 0xbf, 0xe5, 0x40]) + b'\0\0\0\1\x68\xcc'
        out += b'\0\0\1' + bytes([0x65 if key else 0x41])
        for _ in range(3000 if key else 400):
            seed = (seed * 1103515245 + 12345) & 0xffffffff
            out.append(0x11 + (seed >> 16) % 0xe0)
    return bytes(out)


def whole_boxes(b):
    """the prefix of b made of complete top-level boxes (a stream read in the middle of a fragment)"""
    i = 0
    while i + 8 <= len(b):
        size = struct.unpack('>I', b[i:i + 4])[0]
        if size < 8 or i + size > len(b):
            break
        i += size
    return b[:i]


def live_fragments(m):
    """(frame number written into the slice by the tests, key, tfdt, duration) per one-frame fragment of a live stream"""
    out = []
    for start, (md, me), (dd, de) in m.frags:
        t = child(m.b, md, me, 'traf', 'tfdt')
        base = struct.unpack('>Q', m.b[t[0] + 4:t[0] + 12])[0]
        r = child(m.b, md, me, 'traf', 'trun')
        count = struct.unpack('>I', m.b[r[0] + 4:r[0] + 8])[0]
        assert count == 1, 'one frame per fragment'
        dur, size, flags = struct.unpack('>III', m.b[r[0] + 12:r[0] + 24])
        assert de - dd == size
        fid = (m.b[dd + 5] - 0x11) * 100 + (m.b[dd + 6] - 0x11)
        out.append((fid, flags == 0x02000000, base, dur))
    return out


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



def rtp_frame(n, idr, size):
    """the access unit rtp_test_feed (tc100_rtsp.c, host build) makes: NALs after the AUD, as the server sends them"""
    seed = (n * 2654435761 + 1) & 0xffffffff
    body = bytearray([0x11 + (n // 100) % 100, 0x11 + n % 100])
    for _ in range(size):
        seed = (seed * 1103515245 + 12345) & 0xffffffff
        body.append(0x11 + (seed >> 16) % 0xe0)
    return [bytes([6, 5, 0x20]), bytes([0x65 if idr else 0x41]) + bytes(body)]


def rtp_nals(pkts):
    """[(timestamp, [nal bytes], marker seen on the last packet)] from RTP packets (H.264: single NAL and FU-A)"""
    frames, cur, ts = [], None, None
    for p in pkts:
        if p[1] & 0x7f != 96:
            continue
        t = struct.unpack('>I', p[4:8])[0]
        if t != ts:
            cur = [t, [], False, None]
            frames.append(cur)
            ts = t
        pl = p[12:]
        if pl[0] & 31 == 28:
            if pl[1] & 0x80:
                cur[3] = bytearray([(pl[0] & 0xe0) | (pl[1] & 31)])
            cur[3] += pl[2:]
            if pl[1] & 0x40:
                cur[1].append(bytes(cur[3]))
                cur[3] = None
        else:
            cur[1].append(bytes(pl))
        cur[2] = bool(p[1] & 0x80)
    return [(f[0], f[1], f[2]) for f in frames]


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


class Sources(unittest.TestCase):
    def test_no_uclibc_missing_imports(self):
        """the camera's uClibc 0.9.33 has no __isoc23_* (glibc 2.38 C2x redirects), no libm in tc100_rtsp"""
        for name in ('tc100_rtsp.c', 'rtsp_isp.c', 'rtsp_auth.c', 'rtsp_proto.c', 'rtsp_audio.c', 'rtsp_motion.c', 'rtsp_night.c',
                     'rec.c', 'util.h', 'talk.c', 'alisten.c', 'mp4box.c', 'livemp4.c', 'aec.c', 'apb.c'):
            s = re.sub(r'/\*.*?\*/|//[^\n]*', '', (SRC / name).read_text(encoding="utf-8"), flags=re.S)  # code only
            self.assertIsNone(re.search(r'\b(sscanf|fscanf|strtol|strtoul|atoi|atol|log10|sqrt|lrint)\s*\(', s), name)

    def test_tc100_rtsp_split_modules(self):
        """REF-01: tc100_rtsp.c split into focused domain modules"""
        for name in ('rtsp_internal.h', 'rtsp_isp.c', 'rtsp_auth.c', 'rtsp_proto.c', 'rtsp_audio.c', 'rtsp_motion.c', 'rtsp_night.c'):
            self.assertTrue((SRC / name).is_file(), name)
        lines = (SRC / 'tc100_rtsp.c').read_text(encoding="utf-8").splitlines()
        self.assertLess(len(lines), 2000, f'tc100_rtsp.c too large: {len(lines)} lines')

    def test_udp_backpressure_idr_request_is_rate_limited(self):
        """UDP EAGAIN: the client waits for an IDR, but the encoder is asked for one at most every UDP_IDR_MIN_S per stream;
        sg_pkt stops queuing the rest of a frame for a UDP client in wait_idr (TCP unchanged)"""
        s = (SRC / 'rtsp_proto.c').read_text(encoding="utf-8")
        m = re.search(r'static int udp_err_ok\(struct cli \*c\)\n\{.*?\n\}\n', s, flags=re.S)
        self.assertIsNotNone(m)
        body = m.group(0)
        self.assertIn('c->wait_idr = 1; if (udp_idr_ok(c->si)) want_idr(c->si);', body)
        self.assertEqual(body.count('want_idr('), 1)
        m2 = re.search(r'static int udp_idr_ok\(int si\)\n\{.*?\n\}\n', s, flags=re.S)
        self.assertIsNotNone(m2)
        self.assertIn('UDP_IDR_MIN_S', m2.group(0))
        self.assertRegex(s, r'#define UDP_IDR_MIN_S\s+[0-9.]+')
        m = re.search(r'static int sg_pkt\(.*?\n\{.*?\n\tif \(c->tcp\) \{', s, flags=re.S)
        self.assertIsNotNone(m)
        self.assertIn('if (!c->tcp && c->wait_idr) return 0;', m.group(0))

    def test_nr3d_auto_needs_capture_fps_at_most_15(self):
        s = (SRC / 'rtsp_isp.c').read_text(encoding="utf-8")
        m = re.search(r'static void nr3d_auto_sync\(void\)\n\{.*?\n\}\n', s, flags=re.S)
        self.assertIsNotNone(m)
        self.assertRegex(m.group(0), r'want = dim && fps <= 15')
        self.assertIn('fps = cap_fps_now()', m.group(0))
        self.assertEqual(len(re.findall(r'nr3d_auto_sync\(', s)), 3)  # definition + the two callers, no argument
        self.assertNotIn('nr3d_auto_sync(night', s)

    @unittest.skipUnless(shutil.which('gcc'), 'needs gcc')
    def test_awb_hysteresis_and_symmetric_rounding(self):
        # AWB-02 (rounding, unit steps near zero, lock) + AWB-03 (2026-11-14: wait AWB_HOLD samples (0.5 s each) after a change,
        # decide on the mean of AWB_AVG samples, half step): the .11 kept pumping, the error changed sign at nearly
        # every sample because the ISP shows a change only 2-3 samples later
        src = (SRC / 'rtsp_isp.c').read_text(encoding="utf-8")
        start = src.index('#ifndef AWB_HOLD')
        end = src.index('\n/* The capture memory is uncached', start)
        # post_awb_sample steps its grid with awb_grid_next of util.h (W2, audit 2026-11-24)
        util = (SRC / 'util.h').read_text(encoding="utf-8")
        grid = util[util.index('static inline void awb_grid_next('):]
        grid = grid[:grid.index('\n}\n') + 3]
        fn = grid + src[start:end]
        harness = r"""
#include <stdint.h>
#include <stdio.h>
#define LOG(...) 0
static int W = 64, H = 64;
static int sensor_fps_want, tune_dirty, p_awb = 1, awb_hw = 1, awb_grey = 1;
static int ex_r = 256, ex_b = 556, awb_max = 1536, awb_last_tu, awb_last_tv;
static int p_du, p_dv, dbg_on = 1, hw_writes, state_saves;
static void sensor_fps_set(void) {}
static void tune_hw_apply(void) {}
static void ispx_apply(void) {}
static void awb_hw_init(void) {}
static int awb_hw_set(void) { hw_writes++; return 0; }
static void awb_state_save(void) { state_saves++; }
static void post_luts(void) {}
static void awb_attr_apply(void) {}
static int awb_manual, awb_ratio_on = 1, mwb_r, mwb_g, mwb_b, awb_warm;
#define AWB_RATIO_MIN 256
#define AWB_RATIO_MAX 448
static void awb_manual_start(void) {}
static int awb_night_on, awb_paused;
static void awb_night_pause(void) {}
static void awb_day_resume(void) {}
#define AWB_MANUAL_AFTER 20
""" + fn + r"""
static unsigned char frame[64 * 64 * 3 / 2];
static void fill(int y, int u_lo, int u_hi, int v)
{
	int ysz = W * H, i, idx = 0;
	for (i = 0; i < ysz; i++) frame[i] = (unsigned char)y;
	for (i = 0; i < W * H / 2 - 2; i += 4) {
		int u = (idx++ % 5 == 0) ? u_hi : u_lo;
		frame[ysz + i] = (unsigned char)u; frame[ysz + i + 1] = (unsigned char)v;
		frame[ysz + i + 2] = (unsigned char)u; frame[ysz + i + 3] = (unsigned char)v;
	}
}
static void feed(int n, int y, int u_lo, int u_hi, int v) { while (n--) { fill(y, u_lo, u_hi, v); post_awb_sample(frame + W * H, 0); } }
int main(void)
{
	int i, hb[8], hr[8], hn = 0, flips = 0, last = 0, ok = -1;

	/* 1. symmetric rounding: 80 % 128 + 20 % 126 -> 0; then 80 % 127 + 20 % 126 -> -1; mean of the two: no change */
	feed(1, 120, 128, 126, 128); printf("ROUND_A tu=%d hw=%d\n", awb_last_tu, hw_writes);
	feed(1, 120, 127, 126, 128); printf("ROUND_B tu=%d hw=%d b=%d\n", awb_last_tu, hw_writes, ex_b);
	feed(AWB_AVG - 2, 120, 128, 128, 128);	/* completes that first decision: mean 0, no change */
	/* 2. -2 twice: one unit step */
	feed(AWB_AVG, 120, 126, 126, 128); printf("DAMP hw=%d b=%d\n", hw_writes, ex_b);
	/* 3. the AWB_HOLD samples after a change are not acted on, whatever they read */
	/* AU-25 (2026-12-04): the hold returns before the sampling loop: the frame is not read (u/v stay those of step 2) */
	feed(AWB_HOLD, 120, 148, 148, 108); printf("HOLD hw=%d b=%d r=%d tu=%d tv=%d\n", hw_writes, ex_b, ex_r, awb_last_tu, awb_last_tv);
	/* 4. three good decisions (6 samples) -> settled, saved, no write */
	hw_writes = 0; feed(AWB_SETTLE * AWB_AVG, 120, 129, 129, 127); printf("SETTLED saves=%d hw=%d\n", state_saves, hw_writes);
	/* 5. +-3 noise keeps the lock */
	for (i = 0; i < 2 * AWB_AVG; i++) { int u = (i % 2) ? 131 : 125, v = (i % 2) ? 125 : 131; feed(1, 120, u, u, v); }
	printf("LOCKED hw=%d b=%d\n", hw_writes, ex_b);
	/* 6. a mean error of 4 wakes the loop: half step */
	feed(AWB_AVG, 120, 132, 132, 128); printf("WAKE hw=%d b=%d\n", hw_writes, ex_b);
	/* 7. luma jump > 25: that sample is skipped */
	feed(AWB_HOLD, 120, 128, 128, 128); feed(AWB_SETTLE * AWB_AVG, 120, 128, 128, 128); hw_writes = 0;
	feed(1, 155, 140, 140, 128); printf("LUMA_FREEZE hw=%d\n", hw_writes);
	/* 8. an ISP that shows a gain change 3 samples later (the .11): converges without one overshoot */
	ex_r = 390; ex_b = 650;
	for (i = 0; i < 8; i++) { hb[i] = ex_b; hr[i] = ex_r; }
	for (i = 0; i < 200; i++) {
		int bs = hb[(hn + 8 - 3) % 8], rs = hr[(hn + 8 - 3) % 8];
		int tu = (int)(0.33 * (bs - 600)), tv = (int)(0.33 * (rs - 350));
		fill(120, 128 + tu, 128 + tu, 128 + tv); post_awb_sample(frame + W * H, 0);
		hb[hn % 8] = ex_b; hr[hn % 8] = ex_r; hn++;
		if (tu && last && (tu > 0) != (last > 0)) flips++;
		if (tu) last = tu;
		if (ok < 0 && tu >= -2 && tu <= 2 && tv >= -2 && tv <= 2) ok = i;
	}
	printf("PLANT flips=%d converged=%d\n", flips, ok >= 0 && ok < 160);
	return 0;
}
"""
        with tempfile.TemporaryDirectory() as t:
            Path(t, 'awb.c').write_text(harness)
            subprocess.run(['gcc', '-Wall', '-Wextra', '-Wno-unused-variable', '-Wno-unused-parameter', '-o', str(Path(t, 'awb')), str(Path(t, 'awb.c'))], check=True)
            out = subprocess.run([str(Path(t, 'awb'))], capture_output=True, text=True, check=True).stdout
        self.assertIn('ROUND_A tu=0 hw=0', out)
        self.assertIn('ROUND_B tu=-1 hw=0 b=556', out)
        self.assertIn('DAMP hw=1 b=557', out)
        self.assertIn('HOLD hw=1 b=557 r=256 tu=-2 tv=0', out)
        self.assertIn('SETTLED saves=1 hw=0', out)
        self.assertIn('LOCKED hw=0 b=557', out)
        self.assertIn('WAKE hw=1 b=551', out)
        self.assertIn('LUMA_FREEZE hw=0', out)
        self.assertIn('PLANT flips=0 converged=1', out)


class IspAwbHysteresis(unittest.TestCase):
    """AWB-04 (2026-11-14): the ISP's colour-temperature hysteresis raised to RTSP_ISP_AWB_STABLE (default 60)."""

    def test_raised_at_start_and_rechecked(self):
        src = (SRC / 'rtsp_isp.c').read_text(encoding="utf-8")
        self.assertIn('#define ISP_GET_AWB _IOR(\'I\', 86, int)', src)
        self.assertIn('#define ISP_SET_AWB _IOW(\'I\', 85, int)', src)
        self.assertIn('static int awb_stable_want = 60;', src)
        self.assertIn('getenv("RTSP_ISP_AWB_STABLE")', src)
        fn = src[src.index('static void awb_attr_apply(void)'):src.index('static void awb_state_load(void)')]
        self.assertIn('a.stable >= awb_stable_want) return;', fn)	# never lowers what the tuning file asks
        init = src[src.index('awb_hw = 1;\n'):][:1500]
        self.assertIn('awb_attr_apply();', init)
        # AWB-05: manual white balance steered by our loop, RTSP_AWB_MANUAL=0 keeps the automatic mode
        self.assertIn('getenv("RTSP_AWB_MANUAL")', init)
        self.assertIn('if (awb_manual && !mwb_r) { if (++awb_warm >= AWB_MANUAL_AFTER) awb_manual_start(); }', src)
        st = src[src.index('static void awb_manual_start(void)'):][:600]
        self.assertIn('awb_manual_on() == 0', st)
        self.assertIn('#define AWB_MANUAL_AFTER 20', src)
        self.assertIn('#define ISP_SET_MWB _IOW(\'I\', 99, int)', src)
        self.assertIn('#define ISP_SET_WB_TYPE _IOW(\'I\', 83, int)', src)
        self.assertIn('#define ISP_GET_AWB_STAT _IOR(\'I\', 89, int)', src)
        hw = src[src.index('static int awb_hw_set(void)'):src.index('/* AWB-04 (2026-11-14)')]
        self.assertIn('mwb_r * ex_r / 256', hw)
        self.assertIn('ISP_SET_MWB', hw)
        self.assertIn('ISP_SET_AWB_EX', hw)	# the automatic mode keeps the extra gains
        self.assertLess(src.index('static int awb_hw_set(void)'), src.index('static void awb_attr_apply(void)'))
        ap = src[src.index('static void awb_attr_apply(void)'):src.index('static void awb_state_load(void)')]
        self.assertIn('ISP_GET_WB_TYPE', ap)	# re-asserted after a tuning reload
        self.assertIn('if (++chk >= 20) { chk = 0; awb_attr_apply(); }', src)
        # the structure is the driver's: 16 + 3 + 6 * 10 + 3 + 10 shorts
        self.assertEqual(16 + 3 + 6 * 10 + 3 + 10, 92)

    def test_fe_hw_init_after_reqbufs(self):
        src = (ROOT / 'src/tc100rtsp/tc100_rtsp.c').read_text(encoding="utf-8")
        fe_setup_body = src[src.index('static int fe_setup(void)'):src.index('static uint32_t jpeg_run(')]
        self.assertNotIn('fe_hw_init', fe_setup_body)
        req_pos = src.index('if (reqbufs_retry(fd, &rq) < 0)')	# CMA-FRAG: REQBUFS with retries
        hw_pos = src.index('if (free_enc) fe_hw_init(&fe_env);')
        self.assertLess(req_pos, hw_pos)
        self.assertLess(hw_pos, src.index('S[0].enc = p_open('))

    def test_awb06_07_08_bounds_and_g_norm(self):
        src = (SRC / 'rtsp_isp.c').read_text(encoding="utf-8")
        # AWB-06: ceiling as in 3.5.0 by default (our cameras need it), mirrored floor; RTSP_AWB_MAX=340 for green scenes
        self.assertIn('static int awb_max = 1536,', src)
        self.assertIn('int lo = awb_max > 256 ? 65536 / awb_max : 256;', src)
        # AWB-07: manual-mode ratio bounds 1.0..1.75 (256..448), opt-in RTSP_AWB_RATIO=1
        self.assertIn('awb_ratio_on = 0,', src)
        self.assertIn("awb_ratio_on = ar && ar[0] == '1';", src)
        self.assertIn('#define AWB_RATIO_MIN 256', src)
        self.assertIn('#define AWB_RATIO_MAX 448', src)
        self.assertIn('getenv("RTSP_AWB_RATIO")', src)
        self.assertIn('AWB_RATIO_MIN * mwb_g / mwb_r', src)
        # AWB-08: normalise manual base G > 280 down to 262
        self.assertIn('if (awb_ratio_on && mwb_g > 280) { mwb_r = mwb_r * 262 / mwb_g; mwb_b = mwb_b * 262 / mwb_g; mwb_g = 262; }', src)

    def test_awb05_saved_manual_gains(self):
        src = (SRC / 'rtsp_isp.c').read_text(encoding="utf-8")
        tc = (SRC / 'tc100_rtsp.c').read_text(encoding="utf-8")
        self.assertIn('#define AWB_STATE_MAX_AGE (6 * 3600)', src)
        self.assertIn('if (awb_manual && !mwb_r && awb_loaded_mr)', src)
        fn_load = src[src.index('static const char *awb_next_tok'):src.index('static void awb_hw_init(void)')]
        atoi_fn = tc[tc.index('int atoi_(const char *s)'):tc.index('void sscanf_4')]
        harness = """
#include <stdio.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
static int awb_state_on = 1, awb_max = 1536, ex_r = 256, ex_b = 256;
static int awb_saved_r = 256, awb_saved_b = 256, bw_want = 0, awb_paused = 0;
static int awb_night_on = 1;
#define AWB_DAY_EX_MAX 900
static int awb_manual = 1, mwb_r, mwb_g, mwb_b;
static int awb_loaded_mr, awb_loaded_mg, awb_loaded_mb, awb_saved_mwb, awb_saved_bw = -1;
#define AWB_STATE_MAX_AGE (6 * 3600)
#define LOG(...) do {} while (0)
static char fake_path[256];
static int wfile(const char *p, const void *d, size_t n) { (void)p; FILE *f = fopen(fake_path, "w"); if (!f) return -1; fwrite(d, 1, n, f); fclose(f); return 0; }
static FILE *fopen_wrap(const char *p, const char *m) { (void)p; return fopen(fake_path, m); }
#define fopen fopen_wrap
""" + atoi_fn + fn_load + """
#undef fopen
static void rst(void) { ex_r = ex_b = awb_saved_r = awb_saved_b = 256; awb_loaded_mr = awb_loaded_mg = awb_loaded_mb = 0; }
int main(int argc, char **argv) {
    snprintf(fake_path, sizeof fake_path, "%s", argv[1]);
    time_t now = time(NULL);
    FILE *f = fopen(fake_path, "w");
    fprintf(f, "280 310 350 264 420 0 %lld\\n", (long long)(now - 60));
    fclose(f);
    awb_state_load();
    printf("RECENT mr=%d mg=%d mb=%d ex=%d/%d\\n", awb_loaded_mr, awb_loaded_mg, awb_loaded_mb, ex_r, ex_b);

    f = fopen(fake_path, "w");
    fprintf(f, "280 310 350 264 420 1 %lld\\n", (long long)(now - 60));
    fclose(f);
    rst();
    awb_state_load();
    printf("NIGHT_MISMATCH mr=%d ex=%d/%d\\n", awb_loaded_mr, ex_r, ex_b);

    f = fopen(fake_path, "w");
    fprintf(f, "280 310 350 264 420 0 %lld\\n", (long long)(now - 7 * 3600));
    fclose(f);
    awb_state_load();
    printf("STALE mr=%d ex=%d/%d\\n", awb_loaded_mr, ex_r, ex_b);

    f = fopen(fake_path, "w");
    fprintf(f, "275 305\\n");
    fclose(f);
    awb_state_load();
    printf("LEGACY mr=%d ex=%d/%d\\n", awb_loaded_mr, ex_r, ex_b);

    /* AWB-NIGHT: the polluted state of the .24 (bex 1228, saved in day mode by 3.0.1) is not loaded; 900 is */
    f = fopen(fake_path, "w");
    fprintf(f, "375 1228 350 264 420 0 %lld\\n", (long long)(now - 60));
    fclose(f);
    rst(); awb_state_load();
    printf("POLLUTED mr=%d ex=%d/%d\\n", awb_loaded_mr, ex_r, ex_b);
    f = fopen(fake_path, "w");
    fprintf(f, "375 900 350 264 420 0 %lld\\n", (long long)(now - 60));
    fclose(f);
    rst(); awb_state_load();
    printf("EDGE_OK mr=%d mg=%d mb=%d ex=%d/%d\\n", awb_loaded_mr, awb_loaded_mg, awb_loaded_mb, ex_r, ex_b);
    unlink(fake_path);
    /* the save is refused at night and while paused, and written by day */
    rst(); ex_r = 300; ex_b = 400; mwb_r = 350; mwb_g = 264; mwb_b = 420; bw_want = 1;
    awb_state_save();
    printf("SAVE_NIGHT exists=%d\\n", access(fake_path, F_OK) == 0);
    bw_want = 0; awb_paused = 1;
    awb_state_save();
    printf("SAVE_PAUSED exists=%d\\n", access(fake_path, F_OK) == 0);
    awb_paused = 0;
    awb_state_save();
    printf("SAVE_DAY exists=%d\\n", access(fake_path, F_OK) == 0);
    return 0;
}
"""
        with tempfile.TemporaryDirectory() as t:
            cfile = Path(t, 'awb_state.c')
            binf = Path(t, 'awb_state')
            statef = Path(t, 'awb.state')
            cfile.write_text(harness)
            subprocess.run(['gcc', '-Wall', '-Wextra', '-o', str(binf), str(cfile)], check=True)
            out = subprocess.run([str(binf), str(statef)], capture_output=True, text=True, check=True).stdout
        self.assertIn('RECENT mr=350 mg=264 mb=420 ex=280/310', out)
        self.assertIn('NIGHT_MISMATCH mr=0 ex=256/256', out)	# a state saved at night is never loaded
        self.assertIn('POLLUTED mr=0 ex=256/256', out)
        self.assertIn('EDGE_OK mr=350 mg=264 mb=420 ex=375/900', out)
        self.assertIn('SAVE_NIGHT exists=0', out)
        self.assertIn('SAVE_PAUSED exists=0', out)
        self.assertIn('SAVE_DAY exists=1', out)
        self.assertIn('STALE mr=0 ex=280/310', out)
        self.assertIn('LEGACY mr=0 ex=275/305', out)

    def test_awb_night_pause_and_day_resume(self):
        # AWB-NIGHT: the loop hands white balance back to the ISP at night and takes the day gains again at dawn
        src = (SRC / 'rtsp_isp.c').read_text(encoding="utf-8")
        seg = src[src.index('struct isp_awb_ctrl'):src.index('static void awb_manual_start(void)')]
        self.assertIn('if (awb_night_on && !awb_paused) awb_night_pause();', src)
        self.assertIn('if (awb_hw == 1 && awb_paused) awb_day_resume();', src)
        self.assertIn('getenv("RTSP_AWB_NIGHT")', src)
        harness = r"""
#include <stdio.h>
#include <string.h>
#include <errno.h>
#include <unistd.h>
#include <sys/ioctl.h>
#define LOG(...) do { printf("LOG "); printf(__VA_ARGS__); } while (0)
#define CONF "/nonexistent/"
#include <time.h>
static int fake_type = 0, last_mwb_b, ioctls_type, ioctls_ex, ioctls_mwb;
static int bw_want, p_awb, p_du, p_dv;
static time_t fake_now = 5000;
static time_t mono_t(void) { return fake_now; }
static int fake_ioctl(int, unsigned long, void *);
#define ioctl fake_ioctl
""" + seg + r"""
static int fake_ioctl(int fd, unsigned long c, void *a)
{
	(void)fd;
	if (c == ISP_SET_WB_TYPE) { fake_type = *(unsigned short *)a; ioctls_type++; }
	else if (c == ISP_SET_MWB) { last_mwb_b = ((struct isp_mwb *)a)->b; ioctls_mwb++; }
	else if (c == ISP_SET_AWB_EX) ioctls_ex++;
	return 0;
}
int main(void)
{
	awb_fd = 3; awb_manual = 1; mwb_r = 300; mwb_g = 264; mwb_b = 400; ex_r = 300; ex_b = 500;
	awb_night_pause();
	printf("PAUSE paused=%d type=%d ex=%d/%d day=%d/%d ex_writes=%d\n", awb_paused, fake_type, ex_r, ex_b, awb_day_r, awb_day_b, ioctls_ex);
	ex_r = 999; ex_b = 1500;	/* a second call (the re-init of a parameter set switch reloads the saved gains): the day gains stay */
	awb_night_pause();
	printf("PAUSE2 type_calls=%d day=%d/%d ex=%d/%d\n", ioctls_type, awb_day_r, awb_day_b, ex_r, ex_b);
	awb_day_resume();
	printf("RESUME paused=%d type=%d ex=%d/%d mwb_b=%d\n", awb_paused, fake_type, ex_r, ex_b, last_mwb_b);
	/* a start at night (no manual mode yet, base unknown): the day gains from the saved state wait for the morning */
	awb_paused = 1; awb_day_r = 280; awb_day_b = 310; ex_r = ex_b = 256; mwb_r = 0; awb_manual = 1;
	awb_day_resume();
	printf("RESUME_NOMWB ex=%d/%d warm=%d manual=%d\n", ex_r, ex_b, awb_warm, awb_manual);
	/* AWB-SHORTDAY: a 4-minute day at night (a lamp) does not replace the day gains; a real day (16 min) does */
	fake_now += 240; ex_r = 330; ex_b = 640;
	awb_night_pause();
	printf("SHORT day=%d/%d paused=%d\n", awb_day_r, awb_day_b, awb_paused);
	awb_day_resume(); fake_now += 960; ex_r = 330; ex_b = 640;
	awb_night_pause();
	printf("LONG day=%d/%d\n", awb_day_r, awb_day_b);
	awb_short_day_s = 0; awb_day_resume(); fake_now += 10; ex_r = 270; ex_b = 300;
	awb_night_pause();
	printf("OFF day=%d/%d\n", awb_day_r, awb_day_b);
	return 0;
}
"""
        with tempfile.TemporaryDirectory() as t:
            Path(t, 'n.c').write_text(harness)
            subprocess.run(['gcc', '-Wall', '-Wextra', '-Wno-unused-variable', '-Wno-unused-parameter', '-Wno-unused-function', '-o', str(Path(t, 'n')), str(Path(t, 'n.c'))], check=True)
            out = subprocess.run([str(Path(t, 'n'))], capture_output=True, text=True, check=True).stdout
        self.assertIn('PAUSE paused=1 type=1 ex=256/256 day=300/500 ex_writes=1', out)
        self.assertIn('LOG AWB-05 paused (night), ISP auto', out)
        self.assertIn('PAUSE2 type_calls=2 day=300/500 ex=256/256', out)
        self.assertIn('RESUME paused=0 type=0 ex=300/500 mwb_b=781', out)	# 400 * 500 / 256
        self.assertIn('LOG AWB-05 resumed from saved day gains r 300 g 264 b 400', out)
        self.assertIn('RESUME_NOMWB ex=280/310 warm=0 manual=1', out)
        self.assertIn('SHORT day=280/310 paused=1', out)
        self.assertIn('LOG AWB-05: day of 240s after a night, its gains (rex 330 bex 640) are not kept', out)
        self.assertIn('LONG day=330/640', out)
        self.assertIn('OFF day=270/300', out)	# RTSP_AWB_SHORT_DAY=0: the 3.2.2 behaviour
        self.assertIn('getenv("RTSP_AWB_SHORT_DAY")', src)

    def _nightstyle_harness(self):
        src = (SRC / 'rtsp_isp.c').read_text(encoding="utf-8")
        tc = (SRC / 'tc100_rtsp.c').read_text(encoding="utf-8")
        seg = src[src.index('struct isp_awb_ctrl'):src.index('/* The sensor runs at 25 fps')]
        atoi_fn = tc[tc.index('int atoi_(const char *s)'):tc.index('void sscanf_4')]
        self.assertIn('static int first = 1;', seg)
        self.assertIn('if (awb_hw == 1 && awb_paused) awb_day_resume();', src)
        self.assertIn('isp_bases_reset', src)
        return r"""
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
#include <time.h>
#include <unistd.h>
#include <sys/ioctl.h>
#define LOG(...) do { printf("LOG "); printf(__VA_ARGS__); } while (0)
#define CONF "/nonexistent/"
#define O_RDWR 2
static int bw_want, p_awb, p_du, p_dv, fake_type = 1, type0_at_night, last_type_set = -1;
static char sfile[256];
static time_t fake_mono = 100000;
static time_t mono_t(void) { return fake_mono; }
static void post_luts(void) {}
static int wfile(const char *p, const void *d, size_t n) { (void)p; FILE *f = fopen(sfile, "w"); fwrite(d, 1, n, f); fclose(f); return 0; }
static FILE *fopen_w(const char *p, const char *m) { (void)p; return fopen(sfile, m); }
static int fake_open(const char *p, int f) { (void)p; (void)f; return 3; }
static int fake_close(int fd) { (void)fd; return 0; }
static int fake_ioctl(int, unsigned long, void *);
#define fopen fopen_w
#define open fake_open
#define close fake_close
#define ioctl fake_ioctl
""" + atoi_fn + seg + r"""
#undef fopen
static int fake_ioctl(int fd, unsigned long c, void *a)
{
	(void)fd;
	if (c == ISP_GET_AWB_EX) { memset(a, 0, sizeof(struct isp_awb_ex)); return 0; }
	if (c == ISP_GET_WB_TYPE) { *(unsigned short *)a = (unsigned short)fake_type; return 0; }
	if (c == ISP_SET_WB_TYPE) { fake_type = *(unsigned short *)a; last_type_set = fake_type; if (!fake_type && bw_want) type0_at_night++; return 0; }
	if (c == ISP_GET_AWB_STAT) { struct isp_wb_stat *st = a; st->r = 300; st->g = 264; st->b = 400; return 0; }
	if (c == ISP_GET_AWB) return -1;
	return 0;
}
/* one post_awb_sample step as the loop does it (the checks are asserted on the source text) */
static void sample(int bw)
{
	if (awb_hw < 0) awb_hw_init();
	if (awb_hw == 1 && bw) { if (awb_night_on && !awb_paused) awb_night_pause(); return; }
	if (awb_hw == 1 && awb_paused) awb_day_resume();
	if (awb_hw == 1 && awb_manual && !mwb_r) { if (++awb_warm >= AWB_MANUAL_AFTER) awb_manual_start(); }
	{ static int chk; if (++chk >= 1) { chk = 0; awb_attr_apply(); } }
}
/* isp_bases_reset: the parameter set switch closes the ISP and the next sample runs awb_hw_init again */
static void bases_reset(void) { awb_fd = -1; awb_hw = -1; }
static void write_state(const char *txt) { FILE *f = fopen(sfile, "w"); fputs(txt, f); fclose(f); }
"""

    def test_awb_night_with_nightstyle_reinit(self):
        # NIGHTSTYLE=1 (the default): style_switch -> isp_bases_reset -> awb_hw_init at every day / night switch
        harness = self._nightstyle_harness() + r"""
int main(int argc, char **argv)
{
	time_t now = time(NULL);
	char buf[96];
	snprintf(sfile, sizeof sfile, "%s", argv[1]);
	/* a day running in manual mode at rex 300 bex 500 */
	snprintf(buf, sizeof buf, "300 500 350 264 420 0 %lld\n", (long long)(now - 60)); write_state(buf);
	sample(0);					/* first init at day: manual mode from the saved gains */
	printf("DAY manual=%d type=%d mwb=%d ex=%d/%d\n", awb_manual, fake_type, mwb_r, ex_r, ex_b);
	/* evening: style_switch(1) -> reset -> init at night -> attr_apply must not go manual */
	bw_want = 1; bases_reset(); sample(1); sample(1); sample(1);
	printf("NIGHT paused=%d type=%d type0_at_night=%d ex=%d/%d day=%d/%d\n", awb_paused, fake_type, type0_at_night, ex_r, ex_b, awb_day_r, awb_day_b);
	unlink(sfile);
	awb_state_save();
	printf("NIGHT_SAVE exists=%d\n", access(sfile, F_OK) == 0);
	/* morning: style_switch(0) -> reset -> init -> resume with the kept day gains */
	bw_want = 0; bases_reset(); sample(0);
	printf("MORNING paused=%d type=%d ex=%d/%d\n", awb_paused, fake_type, ex_r, ex_b);
	return 0;
}
"""
        out = self._run_harness(harness)
        self.assertIn('DAY manual=1 type=0 mwb=350 ex=300/500', out)
        self.assertIn('NIGHT paused=1 type=1 type0_at_night=0 ex=256/256 day=300/500', out)
        self.assertIn('NIGHT_SAVE exists=0', out)
        self.assertIn('MORNING paused=0 type=0 ex=300/500', out)
        self.assertIn('LOG AWB-05 paused (night), ISP auto', out)
        self.assertIn('LOG AWB-05 resumed from saved day gains r 350 g 264 b 420 (rex 300 bex 500)', out)

    def test_awb_start_at_night_with_recent_day_mwb(self):
        harness = self._nightstyle_harness() + r"""
int main(int argc, char **argv)
{
	time_t now = time(NULL);
	char buf[96];
	snprintf(sfile, sizeof sfile, "%s", argv[1]);
	snprintf(buf, sizeof buf, "300 500 350 264 420 0 %lld\n", (long long)(now - 60)); write_state(buf);
	if (argc > 2) awb_night_on = 0;
	bw_want = 1; fake_type = 1;
	if (argc > 2) setenv("RTSP_AWB_NIGHT", "0", 1);
	sample(1); sample(1); sample(1);
	printf("START_NIGHT paused=%d type=%d type0_at_night=%d mwb=%d ex=%d/%d\n", awb_paused, fake_type, type0_at_night, mwb_r, ex_r, ex_b);
	bw_want = 0; bases_reset(); sample(0);
	printf("START_MORNING paused=%d type=%d ex=%d/%d\n", awb_paused, fake_type, ex_r, ex_b);
	/* a dusk gain above the day limit does not come back at dawn */
	fake_mono += 3600;	/* a whole day (AWB-SHORTDAY keeps the gains of a day shorter than 15 min out) */
	awb_paused = 0; ex_r = 1536; ex_b = 1500; awb_night_pause();
	printf("CLAMP day=%d/%d\n", awb_day_r, awb_day_b);
	return 0;
}
"""
        out = self._run_harness(harness)
        self.assertIn('START_NIGHT paused=1 type=1 type0_at_night=0 mwb=350 ex=256/256', out)
        self.assertIn('START_MORNING paused=0 type=0 ex=300/500', out)
        self.assertIn('CLAMP day=900/900', out)
        # RTSP_AWB_NIGHT=0: the 3.0.1 load (an MWB of the other mode is not used) and no pause
        out = self._run_harness(harness, 'off')
        self.assertIn('START_NIGHT paused=0 type=1 type0_at_night=0 mwb=0 ex=300/500', out)

    def _run_harness(self, harness, extra=None):
        with tempfile.TemporaryDirectory() as t:
            Path(t, 'n.c').write_text(harness)
            subprocess.run(['gcc', '-Wall', '-Wextra', '-Wno-unused-variable', '-Wno-unused-parameter', '-Wno-unused-function', '-o', str(Path(t, 'n')), str(Path(t, 'n.c'))], check=True)
            args = [str(Path(t, 'n')), str(Path(t, 'awb.state'))] + ([extra] if extra else [])
            return subprocess.run(args, capture_output=True, text=True, check=True).stdout


def c_function(src, head):
    """the text of a C function of src from its head line to its closing brace at column 0"""
    i = src.index(head)
    return src[i:src.index('\n}\n', i) + 3]


@unittest.skipUnless(shutil.which('gcc'), 'needs gcc')
class HueKept(unittest.TestCase):
    """B4 (audit 2026-11-24): the user's HUE survives the black-and-white switches and the ISP re-init, and the CPU hue
    table never runs on top of an ISP hue (the up to 0.5 s between a config reload and tune_hw_apply)."""

    HARNESS = r"""
#include <errno.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#define LOG(...) do { printf("LOG "); printf(__VA_ARGS__); } while (0)
#define O_RDWR 2
#define CONF "@CONF@"
static int sharp_base, sharp_now, nr_base, nr_now, nr_asked, ae_base, exp_now_pct, hz_now, awb_fd = -1, awb_hw;
static int mask_n, mask_rc, mask_hw, osd_hw;
static unsigned int exp_now, ae0[51];
static char status[512];
static int step_hz(unsigned int s) { (void)s; return 0; }
static void wfile(const char *n, const void *d, size_t l) { (void)n; memcpy(status, d, l); status[l] = 0; }
static int isp_refuse_hue, isp_b0 = 999, isp_sets;
static int fake_open(const char *p, int f) { (void)p; (void)f; return 3; }
static int fake_close(int fd) { (void)fd; return 0; }
static int fake_ioctl(int, unsigned long, void *);
#define open fake_open
#define close fake_close
#define ioctl fake_ioctl
@A@
@B@
@C@
@D@
static int fake_ioctl(int fd, unsigned long c, void *a)
{
	(void)fd;
	if (c == ISP_GET_YUV_EFFECT) { struct isp_effect *e = a; memset(e, 0, sizeof *e); e->y_a = 128; e->uv_a = 128; return 0; }
	if (c == ISP_SET_YUV_EFFECT) return 0;
	if (c == ISP_GET_HUE) { struct isp_hue *h = a; memset(h, 0, sizeof *h); for (int i = 0; i < 65; i++) h->man.a[i] = 127; return 0; }
	if (c == ISP_SET_HUE) { if (isp_refuse_hue) return -1; isp_b0 = ((struct isp_hue *)a)->man.b[0]; isp_sets++; return 0; }
	return -1;
}
static void put(const char *f, const char *t) { char p[512]; snprintf(p, sizeof p, CONF "%s", f); FILE *o = fopen(p, "w"); fputs(t, o); fclose(o); }
static void show(const char *what) { printf("%s cpu=%d isp=%d hw=%d\n", what, p_hue, isp_b0, hue_hw); }
int main(void)
{
	int day_b0;

	put("boot.conf", "ISP_TUNE=1\n"); put("isp_tune.conf", "HUE=20\n");
	post_apply(); show("START");			/* before the ISP was asked: the table */
	tune_hw_apply(); show("APPLY"); day_b0 = isp_b0;	/* the ISP takes it: no table */
	bw_want = 1; tune_dirty = 1; tune_hw_apply(); show("NIGHT");	/* dusk: black and white */
	bw_want = 0; tune_dirty = 1; tune_hw_apply(); show("DAY");	/* dawn */
	isp_bases_reset(); show("RESET"); tune_hw_apply(); show("REINIT");	/* night parameter set switch: bases read again */
	ispx_status(); printf("STATUS_ISP %s", strstr(status, "HUE="));
	printf("SAME %d\n", isp_b0 == day_b0 && day_b0 != 0);
	put("isp_tune.conf", "HUE=-10\n"); post_apply(); show("RELOAD");	/* the window before tune_hw_apply */
	tune_hw_apply(); show("RELOAD_APPLIED"); printf("OPPOSITE %d\n", (isp_b0 > 0) != (day_b0 > 0) && isp_b0 != 0);
	isp_refuse_hue = 1; isp_bases_reset(); tune_hw_apply(); show("REFUSED");	/* an ISP without the hue: the table */
	bw_want = 1; tune_hw_apply(); bw_want = 0; tune_hw_apply(); show("REFUSED_DAY");
	ispx_status(); printf("STATUS_CPU %s", strstr(status, "HUE="));
	put("boot.conf", "ISP_TUNE=0\n"); post_apply(); show("TUNE_OFF");
	return 0;
}
"""

    def test_hue_kept_across_switches_and_reinit(self):
        src = (SRC / 'rtsp_isp.c').read_text(encoding="utf-8")
        tc = (SRC / 'tc100_rtsp.c').read_text(encoding="utf-8")
        a = (tc[tc.index('int atoi_(const char *s)'):tc.index('static void *ld(')]
             + src[src.index('static unsigned char ylut[256]'):src.index('/* hue: rotate (U,V)')])
        b = src[src.index('struct isp_effect {'):src.index('/* ---- more of the picture work in the ISP')]
        c = c_function(src, 'static void isp_bases_reset(void)')
        d = c_function(src, 'static void ispx_status(void)')
        with tempfile.TemporaryDirectory() as t:
            h = self.HARNESS.replace('@CONF@', t.replace('\\', '/') + '/')
            h = h.replace('@A@', a).replace('@B@', b).replace('@C@', c).replace('@D@', d)
            Path(t, 'h.c').write_text(h)
            subprocess.run(['gcc', '-Wall', '-Wextra', '-Wno-unused-variable', '-Wno-unused-parameter', '-Wno-unused-function',
                            '-o', str(Path(t, 'h')), str(Path(t, 'h.c'))], check=True)
            out = subprocess.run([str(Path(t, 'h'))], capture_output=True, text=True, check=True).stdout
        cpu = dict(re.findall(r'^(\w+) cpu=(-?\d+)', out, re.M))
        hw = dict(re.findall(r'^(\w+) cpu=-?\d+ isp=-?\d+ hw=(-?\d+)', out, re.M))
        self.assertEqual(cpu['START'], '20', out)            # first frames: the table, the ISP was not asked yet
        self.assertEqual(cpu['APPLY'], '0', out)
        self.assertEqual((hw['APPLY'], hw['REINIT'], hw['REFUSED']), ('1', '1', '0'), out)
        for k in ('NIGHT', 'DAY', 'RESET', 'REINIT', 'RELOAD', 'RELOAD_APPLIED'):
            self.assertEqual(cpu[k], '0', k + ': no CPU table while the ISP has the hue\n' + out)
        self.assertIn('SAME 1', out)                           # the ISP still gets HUE=20 after night, day and re-init
        self.assertIn('STATUS_ISP HUE=20\n', out)
        self.assertIn('OPPOSITE 1', out)                       # HUE=-10 reaches the ISP at the next apply
        self.assertEqual(cpu['REFUSED'], '-10', out)           # ISP without the hue: the table, kept across switches
        self.assertEqual(cpu['REFUSED_DAY'], '-10', out)
        self.assertIn('STATUS_CPU HUE=-10\n', out)
        self.assertEqual(cpu['TUNE_OFF'], '0', out)
        self.assertIn('LOG image tuning: the ISP refused the hue: table', out)


@unittest.skipUnless(shutil.which('gcc'), 'needs gcc')
class FillMemset(unittest.TestCase):
    """W1 (audit 2026-11-24): fill() (privacy mode, CPU masks, the CPU clock box) paints the chroma rows with one memset
    each; the bytes and the dirty rows are those of the old two-bytes-per-turn loop, on random rectangles with odd,
    negative and out-of-picture coordinates and any luma value (the chroma is 128 whatever col is)."""

    OLD = r"""
static void fill_old(unsigned char *y, int w, int h, int x1, int y1, int x2, int y2, int col)
{
	int x, yy;

	x1 &= ~1; y1 &= ~1; x2 &= ~1; y2 &= ~1;
	x1 = x1 < 0 ? 0 : x1; y1 = y1 < 0 ? 0 : y1; x2 = x2 > w ? w : x2; y2 = y2 > h ? h : y2;
	if (y2 > y1 && x2 > x1) { if (y1 < dirty_y0) dirty_y0 = y1; if (y2 > dirty_y1) dirty_y1 = y2; }
	for (yy = y1; yy < y2; yy++) memset(y + yy * w + x1, col, x2 > x1 ? x2 - x1 : 0);
	for (yy = y1 / 2; yy < y2 / 2; yy++) { unsigned char *r = y + w * h + yy * w; for (x = x1; x < x2; x += 2) { r[x] = 128; r[x + 1] = 128; } }
}
"""
    MAIN = r"""
static unsigned rnd_s = 12345;
static int rnd(int n) { rnd_s = rnd_s * 1103515245u + 12345u; return (int)((rnd_s >> 8) % (unsigned)n); }
int main(void)
{
	static const int ws[] = { 1920, 1280, 640, 64, 2, 18 }, hs[] = { 1080, 720, 360, 37, 3, 1 };
	static unsigned char a[1920 * 1080 * 3 / 2 + 64], b[sizeof a];
	int bad = 0, n = 0, painted = 0;

	for (int k = 0; k < 6; k++) {
		int w = ws[k], h = hs[k], len = w * h * 3 / 2 + 64;

		for (int i = 0; i < len; i++) a[i] = b[i] = (unsigned char)rnd(256);
		for (int t = 0; t < (k < 3 ? 60 : 4000); t++) {
			int x1 = rnd(w + 40) - 20, y1 = rnd(h + 40) - 20, x2 = rnd(w + 40) - 20, y2 = rnd(h + 40) - 20;
			int col = t % 4 == 0 ? 16 : t % 4 == 1 ? 235 : t % 4 == 2 ? 128 : rnd(256), d0, d1;

			if (t % 5 == 0) { x1 = -rnd(30); x2 = w + rnd(30); }	/* the whole width, clamped */
			if (t % 7 == 0) { x1 = 0; y1 = 0; x2 = w; y2 = h; }	/* priv_black */
			dirty_y0 = 1 << 30; dirty_y1 = 0; fill_old(a, w, h, x1, y1, x2, y2, col); d0 = dirty_y0; d1 = dirty_y1;
			dirty_y0 = 1 << 30; dirty_y1 = 0; fill(b, w, h, x1, y1, x2, y2, col);
			if (memcmp(a, b, (size_t)len) || d0 != dirty_y0 || d1 != dirty_y1) {
				if (bad++ < 5) printf("DIFF w %d h %d (%d,%d)-(%d,%d) col %d\n", w, h, x1, y1, x2, y2, col);
			}
			painted += d1 > d0;
			n++;
		}
	}
	printf("RECTS %d PAINTED %d BAD %d\n", n, painted, bad);
	return 0;
}
"""

    def test_byte_identical_to_the_old_loop(self):
        src = (SRC / 'rtsp_isp.c').read_text(encoding="utf-8")
        fn = c_function(src, 'static void fill(unsigned char *y, int w, int h, int x1, int y1, int x2, int y2, int col)\n{')
        self.assertNotIn('r[x + 1] = 128', fn)
        self.assertIn('memset(y + w * h + yy * w + x1, 128, (size_t)(x2 - x1));', fn)
        harness = ('#include <stdio.h>\n#include <string.h>\nstatic int dirty_y0, dirty_y1;\n' + self.OLD + fn + self.MAIN)
        with tempfile.TemporaryDirectory() as t:
            Path(t, 'f.c').write_text(harness)
            subprocess.run(['gcc', '-O1', '-Wall', '-Wextra', '-o', str(Path(t, 'f')), str(Path(t, 'f.c'))], check=True)
            out = subprocess.run([str(Path(t, 'f'))], capture_output=True, text=True, check=True).stdout
        m = re.search(r'RECTS (\d+) PAINTED (\d+) BAD (\d+)', out)
        self.assertIsNotNone(m, out)
        self.assertEqual(m.group(3), '0', out)
        self.assertGreater(int(m.group(2)), int(m.group(1)) // 8, out)   # a good share really paints something

    def test_every_caller_wants_neutral_chroma(self):
        # the chroma is 128 whatever col is: privacy black (16), masks (16 / 235 / 128), the clock box (16)
        src = (SRC / 'rtsp_isp.c').read_text(encoding="utf-8")
        calls = re.findall(r'\n\t+(fill\([^;]*;)', src)
        self.assertEqual(len(calls), 3, calls)                         # priv_black, the masks, the clock box
        self.assertTrue(all(c.startswith('fill(p, w, h, ') for c in calls), calls)
        self.assertIn('fill(p, w, h, 0, 0, w, h, 16);', calls)


@unittest.skipUnless(shutil.which('gcc'), 'needs gcc')
class EncoderZeroOnce(unittest.TestCase):
    """W3 (audit 2026-11-24): one zeroing of the free encoder's pool block per open. libakuio's akuio_alloc_pmem still
    zeroes (vendor libraries, the other pool users); akuio_alloc_pmem_nozero does not; fe_open_wh zeroes its block
    itself, so a block handed out dirty comes out clean."""

    HARNESS = r"""
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define FE_HOST_TEST
#include "freeenc.h"
int akuio_test_attach(void *, unsigned, unsigned);
unsigned long akuio_alloc_pmem(int);
unsigned long akuio_alloc_pmem_nozero(int);
void akuio_free_pmem(unsigned long);
int akuio_vaddr2paddr(unsigned long);
static int fe_run(struct fe_enc *e, uint32_t list_pa) { (void)e; (void)list_pa; return -1; }
static void t_wait(unsigned long r) { (void)r; }
int main(void)
{
	static const struct fe_env env = { NULL, akuio_alloc_pmem_nozero, akuio_free_pmem, akuio_vaddr2paddr, t_wait, NULL };
	static struct fe_enc e;
	size_t sz = 12u << 20, i, bad = 0;
	unsigned char *pool = malloc(sz);
	unsigned long a;

	memset(pool, 0xa5, sz);	/* what the previous process left in the pool */
	akuio_test_attach(pool, 0x81800000u, (unsigned)sz);
	a = akuio_alloc_pmem_nozero(4096);
	printf("NOZERO %d\n", ((unsigned char *)a)[100] == 0xa5);
	akuio_free_pmem(a);
	a = akuio_alloc_pmem(4096);
	printf("ZERO %d\n", ((unsigned char *)a)[100] == 0);
	memset((void *)a, 0xa5, 4096);
	akuio_free_pmem(a);
	if (!fe_open(&env, &e, 1, 1920, 25, 50, 1600, 20, 45)) { puts("OPEN failed"); return 1; }
	for (i = 0; i < (size_t)e.work_off + FE_WORK_SIZE; i++) {
		int head = i >= e.tables_off && i < e.tables_off + sizeof FE_TABLES_HEAD, work = i >= e.work_off;

		if (!head && !work && e.mem[i]) bad++;
	}
	for (i = e.small_off; i < e.list_off + 0x200; i++) if (e.mem[i]) bad++;
	printf("BLOCK %lu bytes, %lu not zero, tables head %d\n", (unsigned long)(e.list_off + 0x200), (unsigned long)bad,
	       !memcmp(e.mem + e.tables_off, FE_TABLES_HEAD, sizeof FE_TABLES_HEAD));
	printf("MAIN_BLOCK_MB %.1f\n", (e.list_off + 0x200) / 1e6);
	fe_close(&e);
	return 0;
}
"""

    def test_one_zeroing_per_open(self):
        with tempfile.TemporaryDirectory() as t:
            Path(t, 'z.c').write_text(self.HARNESS)
            subprocess.run(['gcc', '-O1', '-Wall', '-Wextra', '-Wno-unused-function', '-DAKUIO_SELFTEST',
                            '-I', str(ROOT / 'src/h265enc'), '-I', str(ROOT / 'src/libakuio'), '-o', str(Path(t, 'z')),
                            str(Path(t, 'z.c')), str(ROOT / 'src/libakuio/libakuio.c'), '-lpthread'], check=True)
            out = subprocess.run([str(Path(t, 'z'))], capture_output=True, text=True, check=True).stdout
        self.assertIn('NOZERO 1', out)          # the free encoder's allocation is not zeroed by libakuio...
        self.assertIn('ZERO 1', out)            # ...every other one still is
        self.assertRegex(out, r'BLOCK \d+ bytes, 0 not zero, tables head 1')   # ...and fe_open_wh zeroes it whole
        self.assertIn('MAIN_BLOCK_MB 7.4', out)

    def test_wiring(self):
        src = (SRC / 'tc100_rtsp.c').read_text(encoding="utf-8")
        fe = (ROOT / 'src/h265enc/freeenc.h').read_text(encoding="utf-8")
        ak = (ROOT / 'src/libakuio/libakuio.c').read_text(encoding="utf-8")
        setup = c_function(src, 'static int fe_setup(void)\n{')
        self.assertIn('fe_env.alloc = (unsigned long (*)(int))dlsym(RTLD_DEFAULT, "akuio_alloc_pmem_nozero");', setup)
        self.assertIn('if (!fe_env.alloc) fe_env.alloc = p_alloc;', setup)      # a vendor libakuio: as before
        self.assertEqual(src.count('dlsym(RTLD_DEFAULT, "akuio_alloc_pmem")'), 2)  # p_alloc (pictures, JPEG): zeroed
        self.assertEqual(fe.count('memset(e->mem, 0, total);'), 1)
        self.assertIn('if (zero && !nozero)', ak)
        self.assertIn('return alloc_pmem(size, 1);', c_function(ak, 'unsigned long akuio_alloc_pmem(int size)\n{'))
        self.assertIn('return alloc_pmem(size, 0);', c_function(ak, 'unsigned long akuio_alloc_pmem_nozero(int size)\n{'))


if __name__ == '__main__':
    unittest.main()


@unittest.skipUnless(shutil.which('gcc'), 'needs gcc')
class PrivacyInTheIsp(unittest.TestCase):
    """W1-PRIVFILL (bench of 2026-11-30: privacy halved the capture rate, ~40 ms of CPU fill per 1080p picture): the
    black is one full-frame ISP mask per channel; the CPU paints only the first PRIV_CPU_FRAMES pictures after the switch,
    or every picture when the ISP is not used (RTSP_PRIVISP=0, masks refused); the picture statistics are frozen."""

    @classmethod
    def setUpClass(cls):
        cls.src = '\n'.join((SRC / f).read_text(encoding="utf-8") for f in ('rtsp_isp.c', 'rtsp_motion.c', 'rtsp_audio.c', 'tc100_rtsp.c', 'rtsp_internal.h'))

    def harness(self, main):
        s = self.src
        c = ('#include <stdio.h>\n#include <string.h>\n'
             'struct isp_mask1 { unsigned short x1, x2, y1, y2; unsigned char en, pad; };\n'
             'struct isp_masks { struct isp_mask1 m[4]; };\n'
             'static int priv_on;\n#define PRIV_CPU_FRAMES 6\nstatic int priv_isp, priv_cpu;\n#define PRIV_WIN_W 1920\n#define PRIV_WIN_H 1080\n'
             + c_function(s, 'static void priv_masks(') + c_function(s, 'int priv_cpu_paint(void)\n{')
             + 'static int priv_stats_frozen(void) { return priv_on && priv_isp; }\n' + main)
        with tempfile.TemporaryDirectory() as t:
            Path(t, 'p.c').write_text(c)
            subprocess.run(['gcc', '-Wall', '-Wextra', '-Werror', '-Wno-unused-function', '-o', str(Path(t, 'p')), str(Path(t, 'p.c'))], check=True)
            return subprocess.run([str(Path(t, 'p'))], capture_output=True, text=True, check=True).stdout

    def test_full_frame_masks(self):
        out = self.harness(r'''int main(void) { struct isp_masks mm, ms; int i;
	memset(&mm, 0xaa, sizeof mm); memset(&ms, 0xaa, sizeof ms);
	priv_masks(&mm, &ms, 1920, 1080, 640, 360);
	for (i = 0; i < 4; i++) printf("%u %u %u %u %u|%u %u %u %u %u\n", mm.m[i].x1, mm.m[i].x2, mm.m[i].y1, mm.m[i].y2, mm.m[i].en,
		ms.m[i].x1, ms.m[i].x2, ms.m[i].y1, ms.m[i].y2, ms.m[i].en);
	return 0; }''').splitlines()
        # at least the whole sensor window on both channels (output or window coordinates, DEV audit 01/12)
        self.assertEqual(out[0], '0 1920 0 1080 1|0 1920 0 1080 1')
        self.assertEqual(out[1:], ['0 0 0 0 0|0 0 0 0 0'] * 3)
        self.assertLess(1920, 2048, 'the mask coordinates are 11 bits in the ISP (patch 0006)')

    def test_full_frame_masks_at_720p(self):
        out = self.harness(r'''int main(void) { struct isp_masks mm, ms;
	priv_masks(&mm, &ms, 1280, 720, 640, 360);
	printf("%u %u|%u %u\n", mm.m[0].x2, mm.m[0].y2, ms.m[0].x2, ms.m[0].y2); return 0; }''')
        self.assertEqual(out.strip(), '1920 1080|1920 1080')

    def test_cpu_paints_only_until_the_isp_does(self):
        out = self.harness(r'''int main(void) { int i;
	priv_on = 0; priv_isp = 0; printf("off %d %d\n", priv_cpu_paint(), priv_stats_frozen());
	priv_on = 1; priv_isp = 0; for (i = 0; i < 5; i++) printf("%d", priv_cpu_paint()); printf(" cpu %d\n", priv_stats_frozen());
	priv_on = 1; priv_isp = 1; priv_cpu = PRIV_CPU_FRAMES; for (i = 0; i < 6; i++) printf("%d", priv_cpu_paint());
	printf(" isp %d\n", priv_stats_frozen());
	priv_on = 0; printf("after %d %d\n", priv_cpu_paint(), priv_stats_frozen()); return 0; }''').splitlines()
        self.assertEqual(out, ['off 0 0', '11111 cpu 0', '111111 isp 1', 'after 0 0'])
        self.assertIn('#define PRIV_CPU_FRAMES 6', self.src)

    def test_wiring(self):
        s = self.src
        # the switch (once a second) sets the ISP masks and the frames still painted, and puts the user masks back
        self.assertIn('if (p) { priv_isp = priv_isp_set(1); priv_cpu = PRIV_CPU_FRAMES; }', s)
        self.assertIn('else if (priv_isp) { priv_isp = 0; priv_isp_set(0); }', s)
        # the user masks are not sent over the privacy masks by a config reload
        apply = c_function(s, 'void ispx_apply(void)\n{')
        self.assertIn('if (priv_isp) { mask_n = n; goto masks_done; }', apply)
        # the frame loop: one decision per frame, used for both pictures; luma and white balance samples frozen
        self.assertEqual(s.count('int priv_paint = priv_cpu_paint();'), 1)
        self.assertIn('if (priv_paint) priv_black(sp, SW, SH);', s)
        self.assertIn('if (priv_paint) priv_black(cur, W, H);', s)
        self.assertNotIn('if (priv_on) priv_black(', s)
        self.assertIn('if (d_luma && !priv_stats_frozen())', s)
        self.assertIn('tn - t_awb >= 0.5 && !priv_stats_frozen()', s)
        # the switch back to the CPU fill, and the black colour
        setf = c_function(s, 'int priv_isp_set(int on)')
        self.assertIn('getenv("RTSP_PRIVISP")', setf)
        self.assertIn('mask_hw == 0', setf)
        self.assertIn('mc.y = 16; mc.u = mc.v = 128;', setf)
        # DEV audit 01/12: RTSP_ISPMASK=0 keeps the CPU fill; a half-taken set of masks is undone; a start with privacy
        # off clears the masks a previous instance may have left
        self.assertIn('getenv("RTSP_ISPMASK")', setf)
        on = setf[setf.index('if (on) {'):setf.index('if (fd >= 0) {')]
        self.assertIn('priv_isp_set(0);', on[on.index('ISP refused the full-frame masks'):])
        self.assertIn('if (priv_first) { priv_first = 0; if (!p && mask_hw != 0) priv_isp_set(0); }', s)
        # the motion detection and the sound already ignore the picture / microphone in privacy mode
        self.assertIn('if (!md_on || priv_on)', s)
