"""Roadmap 3.5.0 R3, video clips in the notifications (CLIP-01): src/tc100rtsp/clip.c cuts a 3-5 s MP4 of the H.264 sub
stream from its GOP cache and the live frames (no re-encoding, 2 MB cap, refused below 8 MB of MemAvailable);
scripts/notify.sh asks for it after a motion alert and sends it to Telegram (bin/telegram v = sendVideo) and to the
webhook (multipart part "clip"), never to Ntfy, at most one every NOTIFY_CLIP_MIN_S (>= 60) seconds."""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src' / 'tc100rtsp'
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_tc100rtsp as T  # noqa: E402  (the MP4 box parser of the live view tests)

BB = shutil.which('busybox')
SH = [BB, 'ash'] if BB else ['sh']


@unittest.skipUnless(shutil.which('gcc') and shutil.which('make'), 'gcc + make')
class ClipCut(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        subprocess.run(['make', '-s', '-C', str(SRC), 'test_clip'], check=True)

    def run_clip(self, mode, d, *extra, env=None):
        r = subprocess.run([str(SRC / 'test_clip'), mode, str(d)] + [str(a) for a in extra], capture_output=True, text=True,
                           timeout=60, env=dict(os.environ, **(env or {})))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('OK', r.stdout)
        return r.stdout.strip().splitlines()[-1]

    def clip(self, d):
        return Path(d) / 'clips' / 'last.mp4'

    def test_cut_starts_at_the_cached_idr_and_lasts_4_s(self):
        with tempfile.TemporaryDirectory() as d:
            done = self.run_clip('run', d).split()
            self.assertEqual(done[0], 'ok', done)
            size, ms, w, h, frames = (int(x) for x in done[1:6])
            f = self.clip(d)
            self.assertEqual(f.stat().st_size, size)
            self.assertLessEqual(size, 2 * 1024 * 1024)
            self.assertEqual((w, h), (640, 360))
            self.assertEqual(ms, 4000)                               # 60 frames of 6000 ticks
            self.assertEqual(frames, 60)
            m = T.Mp4(f)
            self.assertEqual(m.timescale(), 90000)
            typ, _, tw, th = m.track()
            self.assertEqual((typ, tw, th), ('avc1', 640, 360))
            fr = T.live_fragments(m)
            self.assertEqual([x[0] for x in fr], list(range(30, 90)))   # the cache (IDR 30 ... 40), then live frames
            self.assertTrue(fr[0][1], 'first sample is a keyframe')
            self.assertEqual([x[1] for x in fr].count(True), 2)        # IDR 30 and 60
            self.assertEqual(fr[0][2], 0)
            self.assertTrue(all(x[3] == 6000 for x in fr), 'durations from the timestamps')
            self.assertFalse((Path(d) / 'clips' / '.last.mp4.tmp').exists())

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'ffmpeg + ffprobe')
    def test_a_real_h264_clip_reads_in_ffprobe_and_decodes(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc=size=640x360:rate=15', '-t', '12', '-c:v', 'libx264',
                            '-profile:v', 'baseline', '-level', '3.0', '-g', '30', '-sc_threshold', '0', '-pix_fmt', 'yuv420p',
                            '-x264-params', 'aud=1:repeat-headers=1', '-bsf:v', 'h264_mp4toannexb', '-f', 'h264', str(d / 'in.h264')],
                           check=True)
            done = self.run_clip('run', d / 'w', d / 'in.h264').split()
            self.assertEqual(done[0], 'ok', done)
            f = self.clip(d / 'w')
            r = subprocess.run(['ffprobe', '-v', 'error', '-count_frames', '-select_streams', 'v:0', '-show_entries',
                                'stream=codec_name,width,height,nb_read_frames:format=duration', '-of', 'default=nw=1', str(f)],
                               capture_output=True, text=True)
            self.assertIn('codec_name=h264', r.stdout, r.stdout + r.stderr)
            self.assertIn('width=640', r.stdout)
            self.assertIn('height=360', r.stdout)
            self.assertIn('nb_read_frames=60', r.stdout)
            dur = float(re.search(r'duration=([0-9.]+)', r.stdout).group(1))
            self.assertTrue(3.0 <= dur <= 5.0, dur)
            dec = subprocess.run(['ffmpeg', '-v', 'error', '-i', str(f), '-f', 'null', '-'], capture_output=True, text=True)
            self.assertEqual(dec.stderr.strip(), '', 'decodes from the first frame without a complaint')
            k = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'packet=flags', '-of', 'csv=p=0',
                                str(f)], capture_output=True, text=True)
            self.assertTrue(k.stdout.split()[0].startswith('K'), 'first packet is a keyframe')

    def test_ram_guard_refuses_below_8_mb(self):
        with tempfile.TemporaryDirectory() as d:
            mi = Path(d) / 'meminfo'
            mi.write_text('MemTotal:  57000 kB\nMemFree:  3000 kB\nMemAvailable:    8000 kB\n')
            done = self.run_clip('run', Path(d) / 'w', env={'TC100_CLIP_MEMINFO': str(mi)})
            self.assertEqual(done, 'fail low-memory')
            self.assertFalse(self.clip(Path(d) / 'w').exists())
            mi.write_text('MemAvailable:    8192 kB\n')
            self.assertTrue(self.run_clip('run', Path(d) / 'w2', env={'TC100_CLIP_MEMINFO': str(mi)}).startswith('ok '))

    def test_refusals_and_end_cases(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(self.run_clip('nosub', Path(d) / 'a'), 'fail no-h264-sub')
            self.assertEqual(self.run_clip('nokey', Path(d) / 'b'), 'fail no-keyframe')
            st = self.run_clip('stall', Path(d) / 'c').split()          # frames stop 1 s in: the clip keeps what it has
            self.assertEqual(st[0], 'ok')
            self.assertEqual(int(st[5]), 26)
            T.Mp4(self.clip(Path(d) / 'c'))
            self.run_clip('busy', Path(d) / 'e')                        # second request dropped, removal after 120 s

    def test_clip_dir_must_be_private_and_not_a_symlink(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / 'w').mkdir()
            (d / 'target').mkdir(mode=0o700)
            (d / 'w' / 'clips').symlink_to(d / 'target')
            self.assertEqual(self.run_clip('run', d / 'w'), 'OK refused pre=0')
            self.assertEqual(list((d / 'target').iterdir()), [], 'nothing written through the symlink')
            (d / 'v' / 'clips').mkdir(parents=True)
            os.chmod(d / 'v' / 'clips', 0o777)                              # writable by others: refused too
            self.assertEqual(self.run_clip('run', d / 'v'), 'OK refused pre=0')

    def test_start_removes_leftovers_but_not_a_clip_being_sent(self):
        with tempfile.TemporaryDirectory() as d:
            c = Path(d) / 'clips'
            c.mkdir(mode=0o700)
            for n in ('.last.mp4.tmp', 'send-11.mp4', 'send-22.mp4'):
                (c / n).write_bytes(b'x')
            old = time.time() - 700
            os.utime(c / 'send-11.mp4', (old, old))                        # a sender killed 11 min ago
            self.assertEqual(self.run_clip('nosub', d), 'fail no-h264-sub')
            self.assertEqual(sorted(p.name for p in c.iterdir()), ['last.done', 'send-22.mp4'])

    def test_the_cap_ends_the_clip_early_and_it_stays_valid(self):
        with tempfile.TemporaryDirectory() as d:
            done = self.run_clip('big', d, env={'TC100_CLIP_MAX_KB': '96'}).split()
            self.assertEqual(done[0], 'ok')
            size, ms = int(done[1]), int(done[2])
            self.assertLessEqual(size, 96 * 1024)
            self.assertLess(ms, 4000)
            self.assertEqual(self.clip(d).stat().st_size, size)
            self.assertEqual(len(T.live_fragments(T.Mp4(self.clip(d)))), int(done[5]))


class ClipSources(unittest.TestCase):
    def test_clip_c_has_no_uclibc_missing_imports(self):
        s = re.sub(r'/\*.*?\*/|//[^\n]*', '', (SRC / 'clip.c').read_text(encoding='utf-8'), flags=re.S)
        self.assertIsNone(re.search(r'\b(sscanf|fscanf|strtol|strtoul|atoi|atol|log10|sqrt|lrint)\s*\(', s))
        self.assertIn('#define CLIP_MAX_BYTES\t(2048L * 1024)', s)
        self.assertIn('#define CLIP_MEM_MIN_KB\t8192', s)

    def test_tc100_rtsp_wiring(self):
        s = (SRC / 'tc100_rtsp.c').read_text(encoding='utf-8')
        hdr = (SRC / 'rtsp_internal.h').read_text(encoding='utf-8')
        self.assertIn('#include "clip.h"', hdr)
        self.assertIn('clip_scan(nus / 1000, S[1].on && !S[1].hevc)', s)       # H.264 sub stream only
        self.assertIn('(k == 1 && clip_wants())', s)                            # the sub encoder runs during a clip
        self.assertIn('if (k == 1) clip_frame(d, len, ts);', s)
        mk = (SRC / 'Makefile').read_text(encoding='utf-8')
        self.assertIn('clip.c', mk)
        self.assertIn('livemp4.c clip.c', mk)
        self.assertIn('$(RTSP_MOD_SRCS)', mk)
        self.assertIn('$RT/clip.c', (ROOT / 'tests/fuzz/run.sh').read_text(encoding='utf-8'))


FAKE_CURL = r'''#!/bin/sh
n=$(ls "$CAP" 2>/dev/null | wc -l)
l=; prev=
for a; do
  l="$l[$a]"
  [ "$prev" = --data-binary ] && cp "${a#@}" "$CAP/body-$n-$$"
  prev=$a
done
echo "curl $l" >> "$CALLS"
'''


@unittest.skipUnless(BB, 'busybox needed')
class NotifyClip(unittest.TestCase):
    def setUp(self):
        self.t = Path(tempfile.mkdtemp())
        self.calls = self.t / 'calls'
        (self.t / 'cap').mkdir()
        (self.t / 'curl').write_text(FAKE_CURL, newline='\n')
        (self.t / 'telegram').write_text('#!/bin/sh\necho "telegram $*" >> %s\n[ "$1" = v ] && cp "$2" %s/tg.mp4\n:\n'
                                         % (self.calls, self.t), newline='\n')
        (self.t / 'snap').write_text('#!/bin/sh\necho JPEG > "$1"\n', newline='\n')
        for f in ('curl', 'telegram', 'snap'):
            (self.t / f).chmod(0o755)
        (self.t / 'shot.jpg').write_bytes(b'\xff\xd8JPEG\xff\xd9')

    def tearDown(self):
        shutil.rmtree(self.t, ignore_errors=True)

    def responder(self, answer, seen, stop):
        """tc100_rtsp's side: takes the request, writes the clip and its mark"""
        req, clips = self.t / 'clip_request', self.t / 'clips'
        while not stop.is_set():
            if req.exists():
                seen.append(req.read_text())
                req.unlink()
                clips.mkdir(exist_ok=True)
                if answer.startswith('ok'):
                    (clips / 'last.mp4').write_bytes(b'\x00\x00\x00\x18ftypisom' + b'MP4' * 100)
                (clips / 'last.done').write_text(answer + '\n')
                return
            time.sleep(0.05)

    def run_notify(self, conf, event='motion', answer='ok 316 4000 640 360 60', mem_kb=60000, uptime=None):
        (self.t / 'notify.conf').write_text(conf, newline='\n')
        (self.t / 'uptime').write_text('%s 0.00\n' % (uptime if uptime is not None else
                                                     Path('/proc/uptime').read_text().split()[0]))
        (self.t / 'meminfo').write_text('MemTotal: 57000 kB\nMemAvailable: %d kB\n' % mem_kb)
        seen, stop = [], threading.Event()
        th = threading.Thread(target=self.responder, args=(answer, seen, stop))
        th.start()
        env = dict(os.environ, NOTIFY_CONF=str(self.t / 'notify.conf'), NOTIFY_CURL=str(self.t / 'curl'),
                   NOTIFY_TELEGRAM=str(self.t / 'telegram'), NOTIFY_SNAPSHOT_CMD=str(self.t / 'snap'),
                   NOTIFY_STATE_DIR=str(self.t), NOTIFY_CLIP_DIR=str(self.t / 'clips'),
                   NOTIFY_CLIP_REQ=str(self.t / 'clip_request'), NOTIFY_CLIP_WAIT='5', CAP=str(self.t / 'cap'),
                   CALLS=str(self.calls), NOTIFY_MEMINFO=str(self.t / 'meminfo'), NOTIFY_UPTIME=str(self.t / 'uptime'))
        r = subprocess.run(SH + [str(ROOT / 'scripts/notify.sh'), event, 'Motion detected', str(self.t / 'shot.jpg')],
                           env=env, capture_output=True, text=True, timeout=40)
        stop.set()
        th.join()
        self.assertEqual(r.returncode, 0, r.stderr)
        calls = self.calls.read_text(encoding='utf-8').splitlines() if self.calls.exists() else []
        return calls, seen

    ALL = ('NOTIFY_CLIP=1\nNOTIFY_COOLDOWN_SECONDS=0\nTELEGRAM_NOTIFY_ENABLE=1\nNTFY_ENABLE=1\nNTFY_TOPIC=cam\n'
           'WEBHOOK_ENABLE=1\nWEBHOOK_URL="http://ha/api/webhook/cam"\nWEBHOOK_ATTACH_IMAGE=1\n')

    def test_clip_follows_the_picture_to_telegram_and_the_webhook_not_ntfy(self):
        calls, seen = self.run_notify(self.ALL)
        self.assertEqual(seen, ['4\n'])                                   # one request, 4 s
        tg = [c for c in calls if c.startswith('telegram ')]
        self.assertEqual(tg[0], 'telegram p %s' % (self.t / 'shot.jpg'))
        self.assertEqual(len(tg), 2)
        self.assertRegex(tg[1], r'^telegram v %s/send-\d+\.mp4 4 640 360$' % re.escape(str(self.t / 'clips')))  # claimed copy
        self.assertTrue((self.t / 'tg.mp4').read_bytes().startswith(b'\x00\x00\x00\x18ftyp'))
        ntfy = [c for c in calls if 'ntfy.sh/cam' in c]
        self.assertEqual(len(ntfy), 1)                                    # the picture only
        self.assertNotIn('.mp4', ntfy[0])
        bodies = sorted((self.t / 'cap').iterdir())
        clip = [b.read_bytes() for b in bodies if b'name="clip"' in b.read_bytes()]
        self.assertEqual(len(clip), 1)
        self.assertIn(b'filename="', clip[0])
        self.assertIn(b'_motion.mp4"\r\nContent-Type: video/mp4\r\n\r\n\x00\x00\x00\x18ftypisom', clip[0])
        self.assertIn(b'name="event"\r\n\r\nmotion\r\n', clip[0])
        self.assertEqual(sum(1 for b in bodies if b'name="image"' in b.read_bytes()), 1)   # the picture went as before
        self.assertFalse((self.t / 'clips/last.mp4').exists(), 'the clip is removed after the send')
        self.assertFalse((self.t / 'clips/last.done').exists())
        self.assertFalse((self.t / '.notify_clip.lock').exists())

    def test_one_clip_per_60_s_and_off_by_default(self):
        self.run_notify(self.ALL)
        calls, seen = self.run_notify(self.ALL)                           # same second: inside the 60 s
        self.assertEqual(seen, [])
        self.assertEqual(sum(1 for c in calls if c.startswith('telegram v')), 1)
        # long ago: 61 s before now on the clock notify.sh uses (uptime); on a runner up for less than a minute, "never"
        # (0): "1" was not long ago there and the test failed on fresh CI machines
        up = int(float(Path('/proc/uptime').read_text().split()[0]))
        (self.t / '.notify_clip.last').write_text('%d\n' % (up - 61 if up > 62 else 0))
        calls, seen = self.run_notify(self.ALL.replace('NOTIFY_CLIP=1', 'NOTIFY_CLIP=1\nNOTIFY_CLIP_MIN_S=10'))
        self.assertEqual(len(seen), 1, 'NOTIFY_CLIP_MIN_S below 60 counts as 60, an old clip does not block')
        self.calls.unlink()
        calls, seen = self.run_notify(self.ALL.replace('NOTIFY_CLIP=1\n', ''))
        self.assertEqual(seen, [])
        self.assertFalse(any(c.startswith('telegram v') for c in calls))

    def test_motion_only_and_needs_a_clip_channel(self):
        calls, seen = self.run_notify(self.ALL, event='sound')
        self.assertEqual(seen, [])
        calls, seen = self.run_notify('NOTIFY_CLIP=1\nNOTIFY_COOLDOWN_SECONDS=0\nNTFY_ENABLE=1\nNTFY_TOPIC=cam\n'
                                      'WEBHOOK_ENABLE=1\nWEBHOOK_URL="http://ha/hook"\n')   # Ntfy + JSON webhook: no clip
        self.assertEqual(seen, [])

    def test_no_request_body_below_8_mb_plus_the_clip(self):
        calls, seen = self.run_notify(self.ALL, mem_kb=8192)            # 8 MB + 316 bytes not left
        self.assertEqual(len(seen), 1)
        self.assertFalse(any(c.startswith('telegram v') for c in calls))
        self.assertFalse(any(b'name="clip"' in b.read_bytes() for b in (self.t / 'cap').iterdir()))
        self.assertEqual(list((self.t / 'clips').glob('send-*')), [], 'claimed clip removed')

    def test_a_clip_gone_before_the_webhook_is_not_posted_broken(self):
        (self.t / 'telegram').write_text('#!/bin/sh\necho "telegram $*" >> %s\n[ "$1" = v ] && rm -f "$2"\n:\n' % self.calls,
                                         newline='\n')
        calls, seen = self.run_notify(self.ALL)
        self.assertTrue(any(c.startswith('telegram v') for c in calls))
        self.assertFalse(any(b'name="clip"' in b.read_bytes() for b in (self.t / 'cap').iterdir()))
        self.assertEqual(list(self.t.glob('.notify-webhook-*')), [], 'no body left')

    def test_a_stale_lock_of_another_job_is_taken_over_and_released(self):
        (self.t / '.notify_clip.lock').mkdir()
        (self.t / '.notify_clip.lock' / 'owner').write_text('999-1\n')
        (self.t / '.notify_clip.last').write_text('1\n')                  # uptime 1 s: older than 60 + 300 s
        calls, seen = self.run_notify(self.ALL, uptime=100000)            # (a fresh CI runner has less than 361 s)
        self.assertEqual(len(seen), 1)
        self.assertTrue(any(c.startswith('telegram v') for c in calls))
        self.assertFalse((self.t / '.notify_clip.lock').exists())
        (self.t / '.notify_clip.lock').mkdir()                            # a young lock of another job: no clip, kept
        (self.t / '.notify_clip.lock' / 'owner').write_text('999-2\n')
        (self.t / '.notify_clip.last').write_text('%d\n' % (100000 - 100))
        calls, seen = self.run_notify(self.ALL, uptime=100000)
        self.assertEqual(seen, [])
        self.assertEqual((self.t / '.notify_clip.lock' / 'owner').read_text(), '999-2\n')

    def test_a_refused_clip_sends_nothing_more(self):
        calls, seen = self.run_notify(self.ALL, answer='fail low-memory')
        self.assertEqual(len(seen), 1)
        self.assertFalse(any(c.startswith('telegram v') for c in calls))
        self.assertFalse(any(b'name="clip"' in b.read_bytes() for b in (self.t / 'cap').iterdir()))
        self.assertFalse((self.t / 'clips/last.done').exists())


@unittest.skipUnless(BB, 'busybox needed')
class TelegramVideo(unittest.TestCase):
    def test_sendvideo_multipart(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / 'curl').write_text('#!/bin/sh\nprev=\nfor a; do echo "$a" >> %s/args; [ "$prev" = --data-binary ] && cp "${a#@}" %s/body; prev=$a; done\n'
                                    % (d, d), newline='\n')
            (d / 'curl').chmod(0o755)
            (d / 'telegram.conf').write_text('apiToken=123:abc\nuserChatId=-1001234\n', newline='\n')
            (d / 'tmp').mkdir()
            mp4 = b'\x00\x00\x00\x18ftypisom' + bytes(range(256)) + b'\r\n--x\r\n'
            (d / 'last.mp4').write_bytes(mp4)
            env = dict(os.environ, TELEGRAM_CURL=str(d / 'curl'), TELEGRAM_CONF=str(d / 'telegram.conf'), TELEGRAM_TMPD=str(d / 'tmp'))
            r = subprocess.run([BB, 'ash', str(ROOT / 'bin/telegram'), 'v', str(d / 'last.mp4'), '4', '640', '360'], env=env,
                               capture_output=True, timeout=30)
            self.assertEqual(r.returncode, 0, r.stderr)
            args = (d / 'args').read_text().splitlines()
            body = (d / 'body').read_bytes()
            for bad in ('-F', '--form', '--data-urlencode'):
                self.assertNotIn(bad, args)
            self.assertEqual(args[-1], 'https://api.telegram.org/bot123:abc/sendVideo')
            b = [a for a in args if a.startswith('Content-Type: multipart/form-data; boundary=')][0].split('boundary=', 1)[1].encode()
            self.assertTrue(body.endswith(b'\r\n--' + b + b'--\r\n'))
            self.assertIn(b'name="video"; filename="last.mp4"\r\nContent-Type: video/mp4\r\n\r\n' + mp4 + b'\r\n--', body)
            for k, v in ((b'chat_id', b'-1001234'), (b'supports_streaming', b'true'), (b'duration', b'4'),
                         (b'width', b'640'), (b'height', b'360')):
                self.assertIn(b'name="' + k + b'"\r\n\r\n' + v + b'\r\n', body)
            self.assertEqual(list((d / 'tmp').glob('.telegram-*')), [], 'body file removed')
            self.assertEqual(args[args.index('-m') + 1], '120', 'bounded send time for a video')

    def test_photo_send_time_is_bounded_and_a_vanished_file_is_not_sent(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / 'curl').write_text('#!/bin/sh\nfor a; do echo "$a" >> %s/args; done\n' % d, newline='\n')
            (d / 'curl').chmod(0o755)
            (d / 'telegram.conf').write_text('apiToken=123:abc\nuserChatId=-1001234\n', newline='\n')
            (d / 'tmp').mkdir()
            (d / 'p.jpg').write_bytes(b'\xff\xd8JPEG')
            env = dict(os.environ, TELEGRAM_CURL=str(d / 'curl'), TELEGRAM_CONF=str(d / 'telegram.conf'), TELEGRAM_TMPD=str(d / 'tmp'))
            subprocess.run([BB, 'ash', str(ROOT / 'bin/telegram'), 'p', str(d / 'p.jpg')], env=env, capture_output=True, timeout=30)
            args = (d / 'args').read_text().splitlines()
            self.assertEqual(args[args.index('-m') + 1], '60')
            (d / 'args').unlink()
            r = subprocess.run([BB, 'ash', str(ROOT / 'bin/telegram'), 'v', str(d / 'gone.mp4')], env=env, capture_output=True,
                               timeout=30)
            self.assertNotEqual(r.returncode, 0)
            self.assertFalse((d / 'args').exists(), 'nothing sent')


class ClipSettings(unittest.TestCase):
    def test_single_source_and_page_wiring(self):
        dist = (ROOT / 'config/notify.conf.dist').read_text(encoding='utf-8')
        self.assertIn('\nNOTIFY_CLIP=0\n', dist)
        self.assertIn('\nNOTIFY_CLIP_MIN_S=60\n', dist)
        for f in ('config/boot.conf.dist', 'config/rtsp.env.dist'):
            p = ROOT / f
            if p.exists():
                self.assertNotIn('NOTIFY_CLIP', p.read_text(encoding='utf-8'))
        tc = (ROOT / 'scripts/config-transaction.sh').read_text(encoding='utf-8')
        self.assertIn('tc_check_flat "$_tc_file" NOTIFY_CLIP bool', tc)
        self.assertIn('tc_check_flat "$_tc_file" NOTIFY_CLIP_MIN_S u:60:3600', tc)
        ev = (ROOT / 'scripts/action.d/events.sh').read_text(encoding='utf-8')
        self.assertIn('rewrite_config "$N" NOTIFY_CLIP "$_clip"', ev)
        self.assertIn('sanitize_int_range "${F_notify_clip_min_s:-60}" 60 3600 60', ev)
        self.assertIn('"clip":%s,"clip_min_s":%s', ev)
        page = (ROOT / 'www/settings.html').read_text(encoding='utf-8')
        self.assertIn('id="notify_clip" name="notify_clip" type="checkbox"', page)
        self.assertIn('name="notify_clip_min_s" id="notify_clip_min_s" type="number" min="60" max="3600"', page)
        self.assertIn("put('notify_clip', n.clip); put('notify_clip_min_s', n.clip_min_s);", page)
        self.assertIn('"NOTIFY_CLIP";"bool"', (ROOT / 'www/cgi-bin/config_exchange.cgi').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
