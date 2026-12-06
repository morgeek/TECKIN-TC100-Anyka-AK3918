"""[flash-f4] src/pcm/pcm.c, tc100-pcm: aplay / arecord / amixer by the kernel's ALSA ioctls, on the build host.

The ioctl layer cannot run here: the host build (-DPCM_FAKE) swaps it for plain files in $TC100_PCM_SNDDIR (the playback
device is a file that receives the S16 frames, the capture device a file that is read, the mixer a text file). What is
tested is everything around it: the option subset of the callers, the sample conversions, the WAV header (good,
truncated, wrong format, hostile), the amixer output, SIGTERM and SIGPIPE, the switch to the real tools and the fallback.
Run: python3 -m unittest tests.test_pcm -v
"""
from pathlib import Path
import os
import random
import re
import shlex
import shutil
import signal
import struct
import subprocess
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
CC = shutil.which('cc') or shutil.which('gcc')
TMP = None
BIN = None
POSIX = os.name == 'posix'


def setUpModule():
    global TMP, BIN
    if not (CC and POSIX):
        return
    TMP = Path(tempfile.mkdtemp(prefix='pcm-test-'))
    BIN = TMP / 'bin'
    BIN.mkdir()
    subprocess.run([CC, '-O1', '-Wall', '-Wextra', '-Werror', '-std=gnu11', '-DPCM_FAKE', '-o', str(BIN / 'tc100-pcm'),
                    str(ROOT / 'src/pcm/pcm.c')], check=True)
    for n in ('aplay', 'arecord', 'amixer'):       # what ext/bin has: copies under the three names
        shutil.copy(BIN / 'tc100-pcm', BIN / n)


def tearDownModule():
    if TMP:
        shutil.rmtree(TMP, ignore_errors=True)


def alaw(a):
    """independent G.711 A-law decoder (ITU G.711 table form, not the code of pcm.c)"""
    a ^= 0x55
    sign = a & 0x80
    exp = (a >> 4) & 7
    man = a & 15
    v = (man << 4) + 8 if exp == 0 else ((man << 4) + 0x108) << (exp - 1)
    return v if sign else -v


def ulaw(u):
    u = ~u & 0xff
    t = (((u & 15) << 3) + 0x84) << ((u & 0x70) >> 4)
    return 0x84 - t if u & 0x80 else t - 0x84


def s16(vals):
    return struct.pack('<%dh' % len(vals), *vals)


def wav(data, rate=8000, ch=1, bits=16, tag=1, extra=b'', datasize=None, fmtsize=16):
    fmt = struct.pack('<HHIIHH', tag, ch, rate, rate * ch * bits // 8, ch * bits // 8, bits) + b'\0' * (fmtsize - 16)
    body = b'WAVE' + b'fmt ' + struct.pack('<I', fmtsize) + fmt + extra + b'data' + \
        struct.pack('<I', len(data) if datasize is None else datasize) + data
    return b'RIFF' + struct.pack('<I', len(body)) + body


def lst(payload):
    return b'LIST' + struct.pack('<I', len(payload)) + payload + (b'\0' if len(payload) & 1 else b'')


@unittest.skipUnless(CC and POSIX, 'needs a C compiler and a POSIX system')
class Base(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(dir=TMP))
        self.snd = self.d / 'snd'
        self.snd.mkdir()
        self.real = self.d / 'real'
        self.real.mkdir()
        self.log = self.d / 'pcm.log'
        self.flag = self.d / 'flag'
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)

    def env(self, **kw):
        e = dict(os.environ, TC100_PCM_SNDDIR=str(self.snd), TC100_PCM_REAL_DIR=str(self.real), TC100_PCM_LOG=str(self.log),
                 TC100_PCM_FLAG=str(self.flag))
        e.update(kw)
        return e

    def run_tool(self, name, *args, stdin=None, env=None, timeout=20):
        return subprocess.run([str(BIN / name), *args], input=stdin, capture_output=True, env=env or self.env(), timeout=timeout)

    def fake_real(self, name, text='#!/bin/sh\necho "REAL %s $*"\n'):
        p = self.real / name
        p.write_text(text % name if '%s' in text else text)
        p.chmod(0o755)

    def playback(self):
        return (self.snd / 'pcmC0D0p').read_bytes()

    def params(self, dev='pcmC0D0p'):
        return (self.snd / (dev + '.params')).read_text(encoding="utf-8").strip()

    def clip(self, data, name='clip.bin'):
        p = self.d / name
        p.write_bytes(data)
        return str(p)

    def log_text(self):
        return self.log.read_text(encoding="utf-8") if self.log.exists() else ''


class Aplay(Base):
    def test_raw_s16_mono_on_plughw_is_duplicated_to_stereo(self):
        """speaker-play.sh: aplay -q -D plughw:0,0 -t raw -f S16_LE -r 8000 -c 1 FILE"""
        pcm = [0, 1, -1, 1000, -32768, 32767]
        f = self.clip(s16(pcm))
        r = self.run_tool('aplay', '-q', '-D', 'plughw:0,0', '-t', 'raw', '-f', 'S16_LE', '-r', '8000', '-c', '1', f)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.playback(), s16([v for x in pcm for v in (x, x)]))
        self.assertEqual(self.params(), 'rate=8000 channels=2')
        self.assertEqual(r.stdout + r.stderr, b'')               # -q
        self.assertEqual(self.log_text(), '')                    # no fallback

    def test_hw_device_is_not_converted(self):
        f = self.clip(s16([5, 6, 7, 8]))
        r = self.run_tool('aplay', '-q', '-D', 'hw:0,0', '-t', 'raw', '-f', 'S16_LE', '-r', '8000', '-c', '2', f)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.playback(), s16([5, 6, 7, 8]))
        self.assertEqual(self.params(), 'rate=8000 channels=2')

    def test_alaw_clip(self):
        """the built-in clips: -t raw -f A_LAW -r 8000 -c 1 on plughw"""
        codes = list(range(256))
        f = self.clip(bytes(codes), 'x.alaw')
        r = self.run_tool('aplay', '-q', '-D', 'plughw:0,0', '-t', 'raw', '-f', 'A_LAW', '-r', '8000', '-c', '1', f)
        self.assertEqual(r.returncode, 0, r.stderr)
        want = [alaw(c) for c in codes]
        self.assertEqual(self.playback(), s16([v for x in want for v in (x, x)]))
        self.assertEqual(alaw(0xAA), 32256)                      # the reference itself
        self.assertEqual(alaw(0xD5), 8)

    def test_mulaw_u8_s8(self):
        codes = bytes(range(256))
        for fmt, conv in (('MU_LAW', ulaw), ('U8', lambda c: (c - 128) << 8), ('S8', lambda c: ((c - 256 if c > 127 else c) << 8))):
            with self.subTest(fmt):
                f = self.clip(codes)
                r = self.run_tool('aplay', '-q', '-D', 'plughw:0,0', '-t', 'raw', '-f', fmt, '-c', '1', f)
                self.assertEqual(r.returncode, 0, r.stderr)
                want = [conv(c) for c in codes]
                self.assertEqual(self.playback(), s16([v for x in want for v in (x, x)]))

    def test_defaults_are_those_of_aplay(self):
        """no -f -r -c: U8, 8000 Hz, mono"""
        f = self.clip(bytes([128, 255]))
        r = self.run_tool('aplay', '-q', '-t', 'raw', f)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.playback(), s16([0, 0, 127 << 8, 127 << 8]))
        self.assertEqual(self.params(), 'rate=8000 channels=2')

    def test_rate_in_khz_and_attached_values(self):
        f = self.clip(s16([1, 2]))
        r = self.run_tool('aplay', '-qDhw:0,0', '-t', 'raw', '-f', 'S16_LE', '-r8', '-c', '1', f)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.params(), 'rate=8000 channels=1')
        r = self.run_tool('aplay', '-q', '-t', 'raw', '-f', 'S16_LE', '-r', '16000', '-c', '1', f)
        self.assertEqual(self.params(), 'rate=16000 channels=2')

    def test_duration_limit(self):
        f = self.clip(s16([7] * 24000))                          # 3 s at 8 kHz
        r = self.run_tool('aplay', '-q', '-D', 'hw:0,0', '-t', 'raw', '-f', 'S16_LE', '-r', '8000', '-c', '1', '-d', '1', f)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(self.playback()), 8000 * 2)

    def test_stdin_raw(self):
        """tc100_rtsp two-way audio: speaker-play.sh - -> aplay ... -t raw ... - (the third form of its case)"""
        pcm = list(range(-300, 300))
        r = self.run_tool('aplay', '-q', '-D', 'plughw:0,0', '-t', 'raw', '-f', 'S16_LE', '-r', '8000', '-c', '1', '-', stdin=s16(pcm))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.playback(), s16([v for x in pcm for v in (x, x)]))

    def test_odd_trailing_byte_and_empty_input(self):
        f = self.clip(s16([1, 2]) + b'\x09')
        self.assertEqual(self.run_tool('aplay', '-q', '-D', 'hw:0,0', '-t', 'raw', '-f', 'S16_LE', '-c', '1', f).returncode, 0)
        self.assertEqual(self.playback(), s16([1, 2]))
        self.assertEqual(self.run_tool('aplay', '-q', '-D', 'hw:0,0', '-t', 'raw', '-f', 'S16_LE', '-c', '1', self.clip(b'')).returncode, 0)
        self.assertEqual(self.playback(), b'')

    def test_missing_file_and_missing_device(self):
        r = self.run_tool('aplay', '-q', '-t', 'raw', str(self.d / 'nope'))
        self.assertEqual(r.returncode, 1)
        self.assertIn(b'nope', r.stderr)
        (self.snd / 'pcmC0D0p').mkdir()                          # cannot be opened for writing
        r = self.run_tool('aplay', '-q', '-t', 'raw', self.clip(b'12'))
        self.assertEqual(r.returncode, 1)
        self.assertIn(b'audio open error', r.stderr)

    def test_large_clip_in_pieces(self):
        pcm = [(i * 37) % 30000 - 15000 for i in range(40000)]
        r = self.run_tool('aplay', '-q', '-D', 'plughw:0,0', '-t', 'raw', '-f', 'S16_LE', '-c', '1', self.clip(s16(pcm)))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.playback(), s16([v for x in pcm for v in (x, x)]))

    def test_sigterm_stops_cleanly(self):
        """a stalled input (nothing arrives on stdin): SIGTERM ends it, status 143, nothing hangs"""
        p = subprocess.Popen([str(BIN / 'aplay'), '-q', '-D', 'plughw:0,0', '-t', 'raw', '-f', 'S16_LE', '-c', '1', '-'],
                             stdin=subprocess.PIPE, env=self.env())
        p.stdin.write(s16([1, 2, 3]))
        p.stdin.flush()
        time.sleep(0.5)
        p.send_signal(signal.SIGTERM)
        self.assertEqual(p.wait(timeout=5), 128 + signal.SIGTERM)
        p.stdin.close()
        self.assertTrue((self.snd / 'dropped').exists())          # DROP, not DRAIN, after the signal
        self.assertFalse((self.snd / 'drained').exists())

    def test_normal_end_drains(self):
        self.run_tool('aplay', '-q', '-D', 'hw:0,0', '-t', 'raw', '-f', 'S16_LE', '-c', '1', self.clip(s16([1, 2])))
        self.assertTrue((self.snd / 'drained').exists())
        self.assertFalse((self.snd / 'dropped').exists())


class WavHeader(Base):
    def info(self, data):
        r = self.run_tool('tc100-pcm', 'wavinfo', self.clip(data, 'h.wav'))
        return r.stdout.decode().strip()

    def test_wavinfo_good(self):
        self.assertEqual(self.info(wav(s16([1, 2, 3]), 8000, 1)), 'ok format=S16_LE rate=8000 channels=1 offset=44 length=6')
        self.assertEqual(self.info(wav(b'\x80\x81', 22050, 2, 8, 1)), 'ok format=U8 rate=22050 channels=2 offset=44 length=2')
        self.assertEqual(self.info(wav(b'\xd5', 8000, 1, 8, 6)), 'ok format=A_LAW rate=8000 channels=1 offset=44 length=1')
        self.assertEqual(self.info(wav(b'\xff', 8000, 1, 8, 7)), 'ok format=MU_LAW rate=8000 channels=1 offset=44 length=1')

    def test_wavinfo_extra_chunks_and_padding(self):
        """a LIST chunk of odd length (padded) before data; fmt of 18 bytes"""
        extra = lst(b'INFOabc')
        out = self.info(wav(s16([1]), extra=extra, fmtsize=18))
        self.assertEqual(out, 'ok format=S16_LE rate=8000 channels=1 offset=%d length=2' % (12 + 8 + 18 + len(extra) + 8))

    def test_wavinfo_extensible(self):
        guid = struct.pack('<H', 1) + b'\x00\x00\x00\x00\x10\x00\x80\x00\x00\xaa\x00\x38\x9b\x71'
        fmt = struct.pack('<HHIIHH', 0xfffe, 1, 8000, 16000, 2, 16) + struct.pack('<HHI', 22, 16, 4) + guid
        body = b'WAVEfmt ' + struct.pack('<I', len(fmt)) + fmt + b'data' + struct.pack('<I', 2) + b'\x01\x00'
        data = b'RIFF' + struct.pack('<I', len(body)) + body
        self.assertEqual(self.info(data), 'ok format=S16_LE rate=8000 channels=1 offset=%d length=2' % (12 + 8 + len(fmt) + 8))

    def test_wavinfo_streamed_data_size(self):
        self.assertIn('length=0', self.info(wav(s16([1, 2]), datasize=0xffffffff)))

    def test_play_wav_with_an_empty_data_chunk_plays_nothing(self):
        """data size 0 is an empty clip: the chunks after it (LIST...) are not sound"""
        f = self.clip(wav(b'') + lst(b'INFOjunkjunk'), 'e.wav')
        r = self.run_tool('aplay', '-q', '-D', 'hw:0,0', f)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.playback(), b'')

    def test_play_wav_with_streamed_sizes_plays_to_the_end(self):
        for size in (0xffffffff, 0x7fffffff):
            with self.subTest(size):
                f = self.clip(wav(s16([1, 2, 3]), datasize=size), 's.wav')
                r = self.run_tool('aplay', '-q', '-D', 'hw:0,0', f)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(self.playback(), s16([1, 2, 3]))

    def test_wavinfo_truncated(self):
        good = wav(s16([1, 2, 3, 4]))
        for n in (4, 8, 11, 12, 15, 19, 20, 30, 43):
            with self.subTest(n):
                self.assertEqual(self.info(good[:n]), 'truncated')
        self.assertEqual(self.info(b'RIF'), 'not-wav')
        self.assertEqual(self.info(b''), 'not-wav')

    def test_wavinfo_wrong_format(self):
        self.assertEqual(self.info(b'RIFX' + b'\0' * 40), 'not-wav')
        self.assertEqual(self.info(b'RIFF\x24\0\0\0AVI ' + b'\0' * 30), 'not-wav')
        self.assertEqual(self.info(wav(b'\0' * 8, bits=32, tag=3)), 'unsupported')           # float
        self.assertEqual(self.info(wav(b'\0' * 8, bits=24)), 'unsupported')
        self.assertEqual(self.info(wav(b'\0' * 8, ch=6)), 'unsupported')
        self.assertEqual(self.info(wav(b'\0' * 8, ch=0)), 'unsupported')
        self.assertEqual(self.info(wav(b'\0' * 8, rate=0)), 'unsupported')
        self.assertEqual(self.info(wav(b'\0' * 8, rate=4000000)), 'unsupported')
        self.assertEqual(self.info(wav(b'\0' * 8, tag=0x55)), 'unsupported')                  # MP3
        self.assertEqual(self.info(wav(b'\0' * 8, fmtsize=8)), 'unsupported')                 # fmt chunk too small

    def test_wavinfo_data_before_fmt(self):
        body = b'WAVEdata' + struct.pack('<I', 2) + b'\0\0' + b'fmt ' + struct.pack('<I', 16) + b'\0' * 16
        self.assertEqual(self.info(b'RIFF' + struct.pack('<I', len(body)) + body), 'unsupported')

    def test_wavinfo_chunk_sizes_that_overflow(self):
        """a hostile chunk size must not move the parser outside the buffer"""
        for size in (0xfffffff0, 0x7fffffff, 0xffffffff, 0x80000000):
            with self.subTest(size):
                body = b'WAVE' + b'JUNK' + struct.pack('<I', size) + b'\0' * 8
                self.assertEqual(self.info(b'RIFF' + struct.pack('<I', len(body)) + body), 'truncated')
        big = b'WAVE' + b'LIST' + struct.pack('<I', 6000) + b'\0' * 6000          # longer than the 4 KiB it looks at
        self.assertEqual(self.info(b'RIFF' + struct.pack('<I', len(big)) + big + b'\0' * 100), 'too-big')

    def test_wavinfo_random_damage_never_crashes(self):
        rnd = random.Random(7)
        good = wav(s16(range(50)), extra=lst(b'abc'))
        for i in range(150):
            b = bytearray(good)
            for _ in range(rnd.randint(1, 6)):
                b[rnd.randrange(len(b))] = rnd.randrange(256)
            if i % 3 == 0:
                b = b[:rnd.randrange(len(b))]
            r = self.run_tool('tc100-pcm', 'wavinfo', self.clip(bytes(b), 'f.wav'))
            self.assertIn(r.returncode, (0, 1), (i, r.stderr))
            self.assertRegex(r.stdout.decode(), r'^(ok format=\S+ rate=\d+ channels=[12] offset=\d+ length=\d+|truncated|not-wav|unsupported|too-big)\n$')

    # playing through aplay

    def test_play_wav_file(self):
        pcm = [10, -10, 300, -300]
        f = self.clip(wav(s16(pcm), 8000, 1), 'a.wav')
        r = self.run_tool('aplay', '-q', '-D', 'plughw:0,0', f)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.playback(), s16([v for x in pcm for v in (x, x)]))
        self.assertEqual(self.params(), 'rate=8000 channels=2')

    def test_play_wav_takes_its_parameters_from_the_header(self):
        f = self.clip(wav(s16([1, 2, 3, 4]), 16000, 2), 'a.wav')
        r = self.run_tool('aplay', '-q', '-D', 'plughw:0,0', '-r', '8000', '-c', '1', f)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.params(), 'rate=16000 channels=2')
        self.assertEqual(self.playback(), s16([1, 2, 3, 4]))

    def test_play_wav_stops_at_the_data_size(self):
        """a file with trailing bytes after the data chunk (tags, garbage): not played"""
        f = self.clip(wav(s16([1, 2])) + b'TRAILING-GARBAGE', 'a.wav')
        r = self.run_tool('aplay', '-q', '-D', 'hw:0,0', f)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.playback(), s16([1, 2]))

    def test_play_wav_whose_data_size_exceeds_the_file(self):
        f = self.clip(wav(s16([1, 2, 3]), datasize=100000), 'a.wav')
        r = self.run_tool('aplay', '-q', '-D', 'hw:0,0', f)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.playback(), s16([1, 2, 3]))

    def test_play_wav_alaw(self):
        f = self.clip(wav(b'\xaa\x2a', 8000, 1, 8, 6), 'a.wav')
        r = self.run_tool('aplay', '-q', '-D', 'hw:0,0', f)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.playback(), s16([32256, -32256]))

    def test_truncated_wav_is_an_error_not_noise(self):
        f = self.clip(wav(s16([1, 2, 3]))[:30], 'a.wav')
        r = self.run_tool('aplay', '-q', '-D', 'plughw:0,0', f)
        self.assertEqual(r.returncode, 1)
        self.assertIn(b'truncated WAV header', r.stderr)
        self.assertFalse((self.snd / 'pcmC0D0p').exists())       # the device was never opened

    def test_explicit_wav_type_on_something_else(self):
        r = self.run_tool('aplay', '-q', '-t', 'wav', self.clip(b'not a wav file at all'))
        self.assertEqual(r.returncode, 1)
        self.assertIn(b'not a RIFF/WAVE', r.stderr)

    def test_no_type_and_no_header_is_raw(self):
        r = self.run_tool('aplay', '-q', '-D', 'hw:0,0', '-f', 'S16_LE', '-c', '1', self.clip(s16([4, 5])))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.playback(), s16([4, 5]))

    def test_wav_format_not_plain_goes_to_the_real_aplay(self):
        self.fake_real('aplay')
        f = self.clip(wav(b'\0' * 8, bits=32, tag=3), 'f.wav')
        r = self.run_tool('aplay', '-q', '-D', 'plughw:0,0', f)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.decode().strip(), 'REAL aplay -q -D plughw:0,0 ' + f)
        self.assertIn('aplay: WAV format not supported', self.log_text())

    def test_wav_header_longer_than_the_buffer_goes_to_the_real_aplay(self):
        self.fake_real('aplay')
        big = wav(s16([1]), extra=lst(b'x' * 6000))
        r = self.run_tool('aplay', '-q', self.clip(big, 'big.wav'))
        self.assertTrue(r.stdout.startswith(b'REAL aplay'), r)
        self.assertIn('WAV header too long', self.log_text())

    def test_stdin_wav_with_unsupported_format_is_an_error(self):
        r = self.run_tool('aplay', '-q', '-t', 'wav', stdin=wav(b'\0' * 8, bits=32, tag=3))
        self.assertEqual(r.returncode, 1)
        self.assertIn(b'not supported', r.stderr)


class Arecord(Base):
    def setUp(self):
        super().setUp()
        self.mic = [(i * 13) % 2000 - 1000 for i in range(30000)]
        (self.snd / 'pcmC0D0c').write_bytes(s16(self.mic))

    CALL = ('-q', '-D', 'hw:0,0', '-f', 'S16_LE', '-r', '8000', '-c', '1', '-t', 'raw')

    def test_raw_to_stdout_with_duration(self):
        """audio_stream.cgi: exec arecord -q -D hw:0,0 -f S16_LE -r 8000 -c 1 -t raw -d 60 (here -d 1)"""
        r = self.run_tool('arecord', *self.CALL, '-d', '1')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout, s16(self.mic[:8000]))
        self.assertEqual(self.params('pcmC0D0c'), 'rate=8000 channels=1')
        self.assertEqual(self.log_text(), '')

    def test_raw_to_a_file_like_aec_measure(self):
        out = self.d / 'mic.raw'
        r = self.run_tool('arecord', *self.CALL, '-d', '2', str(out))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(out.read_bytes(), s16(self.mic[:16000]))

    def test_stops_where_the_input_ends(self):
        r = self.run_tool('arecord', *self.CALL, '-d', '60')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout, s16(self.mic))

    def test_wav_to_stdout_with_duration_has_the_real_sizes(self):
        r = self.run_tool('arecord', '-q', '-D', 'hw:0,0', '-f', 'S16_LE', '-r', '8000', '-c', '1', '-t', 'wav', '-d', '1')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout[:4], b'RIFF')
        self.assertEqual(r.stdout[8:16], b'WAVEfmt ')
        self.assertEqual(struct.unpack('<HHIIHH', r.stdout[20:36]), (1, 1, 8000, 16000, 2, 16))
        self.assertEqual(struct.unpack('<I', r.stdout[40:44])[0], 16000)
        self.assertEqual(struct.unpack('<I', r.stdout[4:8])[0], 16000 + 36)
        self.assertEqual(r.stdout[44:], s16(self.mic[:8000]))

    def test_wav_to_a_file_without_duration_is_patched_at_the_end(self):
        out = self.d / 'mic.wav'
        r = self.run_tool('arecord', '-q', '-D', 'hw:0,0', '-f', 'S16_LE', '-r', '8000', '-c', '1', '-t', 'wav', str(out))
        self.assertEqual(r.returncode, 0, r.stderr)
        b = out.read_bytes()
        self.assertEqual(struct.unpack('<I', b[40:44])[0], len(self.mic) * 2)
        self.assertEqual(len(b), 44 + len(self.mic) * 2)
        # our own header parser reads what we write
        w = self.run_tool('tc100-pcm', 'wavinfo', str(out)).stdout.decode().strip()
        self.assertEqual(w, 'ok format=S16_LE rate=8000 channels=1 offset=44 length=%d' % (len(self.mic) * 2))

    def test_format_other_than_s16_goes_to_the_real_arecord(self):
        self.fake_real('arecord')
        r = self.run_tool('arecord', '-q', '-D', 'hw:0,0', '-f', 'U8', '-d', '1')
        self.assertEqual(r.stdout.decode().strip(), 'REAL arecord -q -D hw:0,0 -f U8 -d 1')
        self.assertIn('arecord: format U8 not supported', self.log_text())

    def test_no_format_means_u8_like_alsa_utils_so_the_real_arecord(self):
        self.fake_real('arecord')
        r = self.run_tool('arecord', '-q', '-D', 'hw:0,0', '-d', '1')
        self.assertTrue(r.stdout.startswith(b'REAL arecord'), r)
        self.assertIn('default without -f', self.log_text())

    def test_reader_that_goes_away_ends_the_capture_normally(self):
        """SIGPIPE: the reader closes after 10 bytes (a browser leaving audio_stream.cgi)"""
        (self.snd / 'pcmC0D0c').write_bytes(s16([1] * 2_000_000))
        p = subprocess.Popen([str(BIN / 'arecord'), *self.CALL], stdout=subprocess.PIPE, env=self.env())
        self.assertEqual(len(p.stdout.read(10)), 10)
        p.stdout.close()
        self.assertEqual(p.wait(timeout=10), 0)

    def test_sigterm_during_a_blocked_read(self):
        """a capture that never delivers (a FIFO nobody writes to): SIGTERM ends it, status 143"""
        (self.snd / 'pcmC0D0c').unlink()
        fifo = self.snd / 'pcmC0D0c'
        os.mkfifo(fifo)
        hold = os.open(fifo, os.O_RDWR)                          # keeps the FIFO open: the reader blocks, no end of file
        try:
            p = subprocess.Popen([str(BIN / 'arecord'), *self.CALL], stdout=subprocess.PIPE, env=self.env())
            time.sleep(0.7)
            self.assertIsNone(p.poll())
            p.send_signal(signal.SIGTERM)
            self.assertEqual(p.wait(timeout=5), 128 + signal.SIGTERM)
            p.stdout.close()
        finally:
            os.close(hold)

    def test_no_capture_device(self):
        (self.snd / 'pcmC0D0c').unlink()
        r = self.run_tool('arecord', *self.CALL, '-d', '1')
        self.assertEqual(r.returncode, 1)
        self.assertIn(b'audio open error', r.stderr)


MIXER = ('3|2|Headphone Playback Volume|2|2|0|100|0|50,50\n'
         '7|2|LineIn Capture Volume|2|1|0|15|0|3\n'
         '9|2|Speaker Switch|1|1|0|1|0|0\n')


class Amixer(Base):
    def setUp(self):
        super().setUp()
        self.ctl = self.snd / 'controlC0'
        self.ctl.write_text(MIXER)

    def values(self, numid):
        for line in self.ctl.read_text(encoding="utf-8").splitlines():
            f = line.split('|')
            if f[0] == str(numid):
                return f[8]

    def test_cset_quiet_like_speaker_play(self):
        """speaker-play.sh: amixer -q -D hw:0 cset name='Headphone Playback Volume' "${V}%" (the shell removes the quotes)"""
        r = self.run_tool('amixer', '-q', '-D', 'hw:0', 'cset', 'name=Headphone Playback Volume', '90%')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout + r.stderr, b'')
        self.assertEqual(self.values(3), '90,90')

    def test_cset_output_format(self):
        """the layout of alsa-utils: id line, "; type=...", ": values=..."; rtsp-launch.sh does not use -q"""
        r = self.run_tool('amixer', '-D', 'hw:0', 'cset', 'name=LineIn Capture Volume', '10')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.decode(),
                         "numid=7,iface=MIXER,name='LineIn Capture Volume'\n"
                         "  ; type=INTEGER,access=rw------,values=1,min=0,max=15,step=0\n"
                         "  : values=10\n")
        self.assertEqual(self.values(7), '10')

    def test_output_parses_like_alsa_utils_for_sed_and_awk(self):
        """the usual consumers: sed -n 's/.*: values=//p' and awk -F= '/: values/ {print $2}'"""
        self.run_tool('amixer', '-q', 'cset', 'name=Headphone Playback Volume', '37,12')
        out = self.run_tool('amixer', 'cget', 'name=Headphone Playback Volume').stdout.decode()
        self.assertEqual(re.findall(r'^  : values=(.*)$', out, re.M), ['37,12'])
        self.assertEqual(re.findall(r"^numid=(\d+),iface=MIXER,name='(.*)'$", out, re.M), [('3', 'Headphone Playback Volume')])
        self.assertRegex(out, r'; type=INTEGER,access=\S{8},values=2,min=0,max=100,step=0')

    def test_quoted_forms_and_numid(self):
        for ident in ("name='LineIn Capture Volume'", 'name="LineIn Capture Volume"', 'numid=7', "iface=MIXER,name='LineIn Capture Volume'"):
            with self.subTest(ident):
                r = self.run_tool('amixer', '-q', '-c', '0', 'cset', ident, '4')
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(self.values(7), '4')
                self.run_tool('amixer', '-q', 'cset', 'numid=7', '0')

    def test_values_clamped_percent_and_repeat(self):
        self.run_tool('amixer', '-q', 'cset', 'numid=7', '99')
        self.assertEqual(self.values(7), '15')
        self.run_tool('amixer', '-q', 'cset', 'numid=7', '50%')
        self.assertEqual(self.values(7), '8')                       # 0.5 * 15 = 7.5 rounded up
        self.run_tool('amixer', '-q', 'cset', 'numid=3', '20')      # one value for two channels: both
        self.assertEqual(self.values(3), '20,20')
        self.run_tool('amixer', '-q', 'cset', 'numid=3', '1,2,3')   # more values than channels: the extra ones are dropped
        self.assertEqual(self.values(3), '1,2')

    def test_huge_percentage_is_capped_not_wrapped(self):
        for v in ('9223372036854775807%', '2000000000%', '101%', '4294967297%'):
            with self.subTest(v):
                self.run_tool('amixer', '-q', 'cset', 'numid=3', '10')
                r = self.run_tool('amixer', '-q', 'cset', 'numid=3', v)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(self.values(3), '100,100')

    def test_boolean(self):
        r = self.run_tool('amixer', 'cset', 'numid=9', 'on')
        self.assertIn('  ; type=BOOLEAN,access=rw------,values=1\n  : values=on\n', r.stdout.decode())
        self.assertEqual(self.values(9), '1')
        self.run_tool('amixer', '-q', 'cset', 'numid=9', 'off')
        self.assertEqual(self.values(9), '0')

    def test_cget_controls_contents(self):
        out = self.run_tool('amixer', 'controls').stdout.decode()
        self.assertEqual(out, "numid=3,iface=MIXER,name='Headphone Playback Volume'\n"
                              "numid=7,iface=MIXER,name='LineIn Capture Volume'\n"
                              "numid=9,iface=MIXER,name='Speaker Switch'\n")
        out = self.run_tool('amixer', 'contents').stdout.decode()
        self.assertEqual(out.count('  : values='), 3)
        self.assertIn("numid=3,iface=MIXER,name='Headphone Playback Volume'\n  ; type=INTEGER", out)

    def test_unknown_control(self):
        r = self.run_tool('amixer', '-q', 'cset', "name=Nope", '1')
        self.assertEqual(r.returncode, 1)
        self.assertIn(b'Cannot find the given element', r.stderr)

    def test_no_mixer_device(self):
        self.ctl.unlink()
        r = self.run_tool('amixer', '-q', '-D', 'hw:0', 'cset', 'numid=3', '1')
        self.assertEqual(r.returncode, 1)
        self.assertIn(b'open error', r.stderr)

    def test_unsupported_goes_to_the_real_amixer_and_changes_nothing(self):
        self.fake_real('amixer')
        before = self.ctl.read_text(encoding="utf-8")
        for args, why in ((('-q', 'sset', 'Headphone', '50%'), 'command sset'),
                          (('-q', 'sget', 'Headphone'), 'command sget'),
                          (('-q', 'cset', 'numid=3', '-5dB'), 'value not supported'),
                          (('-q', 'cset', 'numid=3', 'loud'), 'value not supported'),
                          (('-s', 'cset', 'numid=3', '5'), 'option -s'),
                          ((), 'no command')):
            with self.subTest(args):
                r = self.run_tool('amixer', *args)
                self.assertEqual(r.stdout.decode().strip(), ('REAL amixer ' + ' '.join(args)).strip())
                self.assertIn(why, self.log_text())
        self.assertEqual(self.ctl.read_text(encoding="utf-8"), before)


class Switch(Base):
    def test_flag_runs_the_real_tools_even_for_a_supported_call(self):
        self.fake_real('aplay')
        self.flag.write_text('')
        f = self.clip(s16([1, 2]))
        r = self.run_tool('aplay', '-q', '-D', 'hw:0,0', '-t', 'raw', '-f', 'S16_LE', '-c', '1', f)
        self.assertEqual(r.stdout.decode().strip(), 'REAL aplay -q -D hw:0,0 -t raw -f S16_LE -c 1 ' + f)
        self.assertFalse((self.snd / 'pcmC0D0p').exists())
        self.assertEqual(self.log_text(), '')

    def test_without_the_flag_tc100_pcm_runs(self):
        self.fake_real('aplay')
        f = self.clip(s16([1, 2]))
        r = self.run_tool('aplay', '-q', '-D', 'hw:0,0', '-t', 'raw', '-f', 'S16_LE', '-c', '1', f)
        self.assertEqual(r.returncode, 0)
        self.assertEqual(r.stdout, b'')
        self.assertEqual(self.playback(), s16([1, 2]))

    def test_flag_for_every_name(self):
        self.flag.write_text('')
        (self.snd / 'controlC0').write_text(MIXER)
        for n in ('aplay', 'arecord', 'amixer'):
            self.fake_real(n)
            r = self.run_tool(n, '-q')
            self.assertTrue(r.stdout.startswith(b'REAL ' + n.encode()), (n, r))

    def test_flag_without_real_tools_uses_tc100_pcm_and_says_so(self):
        self.flag.write_text('')
        f = self.clip(s16([1, 2]))
        r = self.run_tool('aplay', '-q', '-D', 'hw:0,0', '-t', 'raw', '-f', 'S16_LE', '-c', '1', f)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.playback(), s16([1, 2]))
        self.assertIn('PCM_ALSA_UTILS=1 but no real tool installed', self.log_text())

    def test_fallback_without_real_tool_is_an_error_and_logged(self):
        r = self.run_tool('aplay', '-q', '--device=x', self.clip(b'1'))
        self.assertEqual(r.returncode, 1)
        self.assertIn(b'no real aplay is installed', r.stderr)
        self.assertIn('aplay: option --device=x not supported', self.log_text())

    def test_a_copy_of_tc100_pcm_in_the_real_directory_cannot_loop(self):
        shutil.copy(BIN / 'tc100-pcm', self.real / 'aplay')
        self.flag.write_text('')
        f = self.clip(s16([1, 2]))
        r = self.run_tool('aplay', '-q', '-D', 'hw:0,0', '-t', 'raw', '-f', 'S16_LE', '-c', '1', f, timeout=10)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.playback(), s16([1, 2]))
        r = self.run_tool('aplay', '-q', '-v', f, timeout=10)              # a fallback too: an error, not a loop
        self.assertEqual(r.returncode, 1)

    def test_the_log_is_bounded(self):
        self.log.write_text('x' * 17000 + '\n')
        r = self.run_tool('aplay', '-q', '-v', self.clip(b'1'))
        self.assertEqual(r.returncode, 1)
        self.assertEqual(self.log.stat().st_size, 17001)

    def test_fallback_is_logged_once(self):
        self.fake_real('aplay')
        for _ in range(3):
            self.run_tool('aplay', '-q', '-v', self.clip(b'1'))
        self.assertEqual(self.log_text().count('aplay: option -v not supported'), 1)

    def test_fallback_keeps_the_arguments_and_the_status(self):
        self.fake_real('arecord', '#!/bin/sh\necho "$@" > %s/args\nexit 7\n' % self.d)
        r = self.run_tool('arecord', '-q', '-D', 'hw:0,0', '-f', 'cd', '-d', '3', 'out.wav')
        self.assertEqual(r.returncode, 7)
        self.assertEqual((self.d / 'args').read_text(encoding="utf-8").strip(), '-q -D hw:0,0 -f cd -d 3 out.wav')

    def test_real_tool_is_found_in_the_card_directory_too(self):
        second = self.d / 'sd'
        second.mkdir()
        p = second / 'aplay'
        p.write_text('#!/bin/sh\necho SD\n')
        p.chmod(0o755)
        env = self.env(TC100_PCM_REAL_DIR='%s:%s' % (self.real, second))
        r = self.run_tool('aplay', '-q', '-v', self.clip(b'1'), env=env)
        self.assertEqual(r.stdout.decode().strip(), 'SD')

    def test_other_program_name_is_a_usage_error(self):
        r = self.run_tool('tc100-pcm')
        self.assertEqual(r.returncode, 2)
        (self.snd / 'controlC0').write_text(MIXER)
        r = self.run_tool('tc100-pcm', 'amixer', '-q', '-c', '0', 'controls')           # the applet as first argument
        self.assertEqual(r.returncode, 0)


@unittest.skipUnless(CC and POSIX, 'needs a C compiler and a POSIX system')
class CallersStayInTheSubset(Base):
    """every aplay / arecord / amixer call of the repository's scripts, as written there, must be one tc100-pcm does itself
    (no fallback line in the log). A caller that grows an option fails here instead of falling back on the camera."""
    FILES = ('scripts/speaker-play.sh', 'scripts/action.d/audio.sh', 'v3/linux66-sd/rtsp-launch.sh', 'v3/dev/aec-measure.sh',
             'www/cgi-bin/audio_stream.cgi')

    def calls(self):
        out = []
        for f in self.FILES:
            for line in (ROOT / f).read_text(encoding="utf-8").splitlines():
                code = line.split('#')[0] if not line.strip().startswith(('amixer', 'arecord', 'aplay')) else line
                for m in re.finditer(r'(?<![\w/.-])(aplay|arecord|amixer)\s+(-[^;|&>)]*?)(?=\s*(?:>|2>|&|;|\)|$|\|\||&&|\|))', code):
                    if 'command -v' in code or 'pidof' in code or 'unavailable' in code and 'exec' not in code:
                        continue
                    out.append((f, m.group(1), m.group(2)))
        return out

    def test_found_calls(self):
        names = {(f, n) for f, n, _ in self.calls()}
        for want in (('scripts/speaker-play.sh', 'aplay'), ('scripts/speaker-play.sh', 'amixer'),
                     ('scripts/action.d/audio.sh', 'amixer'), ('v3/linux66-sd/rtsp-launch.sh', 'amixer'),
                     ('v3/dev/aec-measure.sh', 'arecord'), ('www/cgi-bin/audio_stream.cgi', 'arecord')):
            self.assertIn(want, names)

    def test_every_call_is_done_by_tc100_pcm(self):
        (self.snd / 'controlC0').write_text(MIXER)
        (self.snd / 'pcmC0D0c').write_bytes(s16([1] * 16000))
        clip = self.clip(bytes(100))
        for f, name, args in self.calls():
            with self.subTest(f=f, call=name + ' ' + args):
                a = args
                a = a.replace('"${V}%"', '90%').replace('"$volume"', '10').replace('"$V"', '10').replace('"$SECS"', '1')
                a = a.replace('"$F"', clip).replace('/tmp/aec-mic-$V.raw', str(self.d / 'mic.raw'))
                a = a.replace("name='Headphone Playback Volume'", "name='Headphone Playback Volume'")
                self.assertNotIn('$', a)
                if self.log.exists():
                    self.log.unlink()
                r = self.run_tool(name, *shlex.split(a), timeout=20)
                self.assertEqual(self.log_text(), '', (name, a, r.stderr))
                self.assertEqual(r.returncode, 0, (name, a, r.stderr))


class Wiring(unittest.TestCase):
    """the switch is applied once at boot, documented, and the image ships both"""

    def text(self, p):
        return (ROOT / p).read_text(encoding='utf-8')

    def test_autorun_makes_the_flag_from_boot_conf(self):
        s = self.text('v3/autorun-linux66.sh')
        line = [l for l in s.splitlines() if 'BC_PCM_ALSA_UTILS' in l][0]
        self.assertIn(': > /tmp/pcm-alsa-utils', line)
        self.assertIn('rm -f /tmp/pcm-alsa-utils', line)
        self.assertLess(s.index('on() {'), s.index('BC_PCM_ALSA_UTILS'))
        self.assertLess(s.index('BC_PCM_ALSA_UTILS'), s.index('# 12e.'))      # before the startup chime plays

    @unittest.skipUnless(shutil.which('busybox') or shutil.which('sh'), 'needs a shell')
    def test_autorun_lines_in_a_shell(self):
        s = self.text('v3/autorun-linux66.sh')
        on = [l for l in s.splitlines() if l.startswith('on() {')][0]
        sw = [l for l in s.splitlines() if 'BC_PCM_ALSA_UTILS' in l][0]
        for val, expect in (('1', True), ('yes', True), ('0', False), ('', False)):
            with tempfile.TemporaryDirectory() as t:
                flag = Path(t, 'flag')
                flag.write_text('stale') if not expect else None
                script = '%s\nBC_PCM_ALSA_UTILS=%s\n%s\n' % (on, val, sw.replace('/tmp/pcm-alsa-utils', str(flag)))
                subprocess.run(['sh', '-c', script], check=True)
                self.assertEqual(flag.exists(), expect, val)

    def test_boot_conf_dist_documents_the_switch(self):
        s = self.text('config/boot.conf.dist')
        self.assertRegex(s, r'(?m)^PCM_ALSA_UTILS=0$')
        self.assertIn('/tmp/pcm-alsa-utils', s)
        self.assertIn('FLASH-F4', s)

    def test_flag_path_of_the_program_is_the_one_of_the_boot_script(self):
        self.assertIn('"/tmp/pcm-alsa-utils"', self.text('src/pcm/pcm.c'))

    def test_stack_ships_both(self):
        b = self.text('v3/build-stack.sh')
        self.assertIn('mkdir -p "$T/ext/bin/alsa"', b)
        self.assertIn('mv "$T/ext/bin/$b" "$T/ext/bin/alsa/$b"', b)
        self.assertIn('cp "$REPO/bin/tc100-pcm" "$T/ext/bin/$b"', b)
        self.assertIn('for b in aplay arecord amixer; do', b)
        # libasound and its configuration are NOT removed in this release
        for keep in ('ext/lib/libasound.so.2', 'ext/share/alsa/alsa.conf', 'usr/bin/aplay usr/bin/arecord usr/bin/amixer'):
            self.assertIn(keep, b)
        # the real tools are searched where the stack puts them (flash, then the card)
        c = self.text('src/pcm/pcm.c')
        self.assertIn('/mnt/ext/bin/alsa:/mnt/sd/ext/bin/alsa', c)

    def test_release_build_makes_the_binary(self):
        wf = self.text('.github/workflows/build-kernel-linux66.yml')
        self.assertIn('make -C src/pcm CROSS=arm-linux-gnueabi-', wf)
        self.assertIn('cp src/pcm/tc100-pcm bin/tc100-pcm', wf)
        self.assertIn("- 'src/pcm/**'", wf)
        self.assertIn('/bin/tc100-pcm', self.text('.gitignore'))

    def test_makefile_is_a_musl_program_with_a_host_target(self):
        m = self.text('src/pcm/Makefile')
        self.assertIn('include ../musl.mk', m)
        self.assertIn('-DPCM_FAKE', m)

    def test_the_test_hooks_are_not_in_the_camera_build(self):
        m = self.text('src/pcm/Makefile')
        rule = m[m.index('tc100-pcm.dbg:'):m.index('tc100-pcm:', m.index('tc100-pcm.dbg:') + 1)]
        self.assertNotIn('PCM_FAKE', rule)

    def test_callers_are_unchanged(self):
        """the point of the entry points: nobody calls tc100-pcm by name, and the initramfs still links /usr/bin/aplay"""
        for f in Base_FILES:
            self.assertNotIn('tc100-pcm', self.text(f), f)
        self.assertIn('for b in aplay arecord amixer; do ln -sf /mnt/ext/bin/$b usr/bin/$b; done', self.text('v3/build-rootfs66.sh'))


Base_FILES = ('scripts/speaker-play.sh', 'scripts/action.d/audio.sh', 'v3/linux66-sd/rtsp-launch.sh', 'v3/dev/aec-measure.sh',
              'www/cgi-bin/audio_stream.cgi', 'www/cgi-bin/upload_audio.cgi', 'www/cgi-bin/action.cgi')

if __name__ == '__main__':
    unittest.main()
