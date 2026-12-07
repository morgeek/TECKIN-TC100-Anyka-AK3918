"""v3/linux66-sd/rtsp-launch.sh run for real (busybox ash) in a sandbox: the camera paths (/mnt, /tmp, /var/run,
/lib/firmware, /vendor) are moved under a temporary directory, the commands that touch the system (killall, pidof,
amixer, netstat, sleep) are no-op shell functions, rwconf is a stub that answers from a table, and tc100_rtsp is a
script that writes its arguments and its RTSP_* environment to a file. The tests read what the server would get.

AU-05 (audit 2026-12-03): dnc() was defined after its first use (NIGHT_720P), so in ash the call failed and the main
stream never went to 720p at night; the earlier tests only looked for the string."""
from pathlib import Path
import os
import re
import shutil
import subprocess
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
LAUNCH = ROOT / 'v3/linux66-sd/rtsp-launch.sh'
ASH = ['busybox', 'ash'] if shutil.which('busybox') else (['/bin/sh'] if os.path.exists('/bin/sh') else None)

STUBS = '''killall() { return 1; }
pidof() { return 1; }
amixer() { :; }
netstat() { :; }
sleep() { :; }
'''

RWCONF = r'''#!/bin/sh
# rwconf FILE r SECTION KEY [...]: one field per pair (empty when missing), separated by one space
shift 2
out=; n=0
while [ $# -ge 2 ]; do
  v=$(awk -F'|' -v s="$1" -v k="$2" '$1 == s && $2 == k { v = $3 } END { print v }' "%s")
  if [ $n -eq 0 ]; then out=$v; else out="$out $v"; fi
  n=$((n + 1)); shift 2
done
printf '%%s\n' "$out"
'''

FAKE_SERVER = '''#!/bin/sh
{ printf 'ARGS=%%s\\n' "$*"; env | grep '^RTSP_' | sort; } > "%s.tmp" && mv "%s.tmp" "%s"
'''


def sandbox_script(root):
    """the launcher with its absolute paths moved under root (one pass: root itself is never rewritten)"""
    src = LAUNCH.read_text(encoding="utf-8")
    pat = re.compile(r'(?<![\w./-])/(mnt|tmp|lib/firmware|vendor|var/run|sys/class/mtd|dev/console)(?=[/\s"\';)}]|$)')

    def sub(m):
        return '/dev/null' if m.group(1) == 'dev/console' else '%s/%s' % (root, m.group(1))
    body = pat.sub(sub, src)
    assert body.startswith('#!/bin/sh\n')
    return '#!/bin/sh\n' + STUBS + body[len('#!/bin/sh\n'):]


class Launcher:
    """one sandbox; run() returns (args, {RTSP_* variable: value}) as the server received them"""

    def __init__(self):
        self.root = Path(tempfile.mkdtemp())
        r = self.root
        for d in ('mnt/tc100test', 'mnt/bin', 'mnt/config', 'tmp', 'var/run', 'lib/firmware/anyka'):
            (r / d).mkdir(parents=True)
        (r / 'lib/firmware/anyka/isp.conf').write_text('tuning\n')        # no flash scan, no isp-from-stock
        self.out = r / 'server.out'
        srv = r / 'mnt/tc100test/tc100_rtsp'
        srv.write_text(FAKE_SERVER % (self.out, self.out, self.out))
        srv.chmod(0o755)
        self.table = r / 'rw.txt'
        self.table.write_text('')
        rw = r / 'mnt/bin/rwconf'
        rw.write_text(RWCONF % self.table)
        rw.chmod(0o755)
        (r / 'launch.sh').write_text(sandbox_script(r.as_posix()))

    def close(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def conf(self, name, text):
        (self.root / 'mnt/config' / name).write_text(text)

    def rtspserver(self, **sections):
        """rtspserver.conf values for the rwconf stub: rtspserver(s0={'mainres': '720'}, s1={...}, top={...})"""
        rows = []
        for sec, kv in sections.items():
            name = {'s0': '0', 's1': '1', 'top': ' '}[sec]
            rows += ['%s|%s|%s' % (name, k, v) for k, v in kv.items()]
        self.table.write_text(''.join(r + '\n' for r in rows))
        self.conf('rtspserver.conf', '[0]\n')                              # the launcher only tests that it exists

    def night(self, on=True):
        bw = self.root / 'tmp/tc100_bw'
        if on:
            bw.write_text('1\n')
        elif bw.exists():
            bw.unlink()

    def run(self):
        if ASH is None:
            raise unittest.SkipTest('needs a POSIX shell')
        if self.out.exists():
            self.out.unlink()
        env = {k: v for k, v in os.environ.items() if not k.startswith('RTSP_') and not k.startswith('TC100_')}
        r = subprocess.run(ASH + [str(self.root / 'launch.sh')], capture_output=True, text=True, env=env, timeout=60)
        if r.returncode != 0:
            raise AssertionError('launcher exit %d: %s' % (r.returncode, r.stderr))
        for _ in range(100):                                               # the server is started in the background
            if self.out.exists():
                break
            time.sleep(0.05)
        else:
            raise AssertionError('the fake server was not started: %s' % r.stderr)
        lines = self.out.read_text(encoding="utf-8").splitlines()
        args = lines[0][len('ARGS='):]
        env = dict(line.split('=', 1) for line in lines[1:] if '=' in line)
        return args, env


@unittest.skipUnless(ASH, 'needs a POSIX shell')
class LauncherRun(unittest.TestCase):
    def setUp(self):
        self.l = Launcher()

    def tearDown(self):
        self.l.close()

    def size(self, env):
        return env.get('RTSP_WIDTH'), env.get('RTSP_HEIGHT')

    def test_night_720p_gives_720p_at_night_only(self):
        """AU-05: NIGHT_720P=1 in daynight.conf and black and white on (/tmp/tc100_bw): the main stream is 1280x720"""
        self.l.rtspserver(s0={'codec': '2', 'bps': '1500'})
        self.l.conf('daynight.conf', 'NIGHT_720P=1\n')
        self.l.night(True)
        self.assertEqual(self.size(self.l.run()[1]), ('1280', '720'))
        self.l.night(False)                                                # by day: the configured 1080p
        self.assertEqual(self.size(self.l.run()[1]), (None, None))

    def test_night_720p_off_or_missing_keeps_1080p_at_night(self):
        self.l.rtspserver(s0={'codec': '2'})
        self.l.night(True)
        for text in ('NIGHT_720P=0\n', '', 'NIGHT_720P=1\nNIGHT_720P=0\n'):
            self.l.conf('daynight.conf', text)
            self.assertEqual(self.size(self.l.run()[1]), (None, None), repr(text))

    def test_main_stream_720_by_setting(self):
        self.l.rtspserver(s0={'mainres': '720'})
        self.assertEqual(self.size(self.l.run()[1]), ('1280', '720'))

    # ---- AU-09: the validated defaults live in tc100_rtsp (on unless the variable starts with 0) -------------------
    NINE = ('RTSP_ALSA_DIRECT', 'RTSP_AUDIO_HPF', 'RTSP_AUDIO_AGC', 'RTSP_AUDIO_DUCK', 'RTSP_ABR', 'RTSP_MD_ENC',
            'RTSP_REC_AAC', 'RTSP_NIGHTSTYLE', 'RTSP_LOWLIGHT_FPS')

    @staticmethod
    def c_on(env, var):
        """what tc100_rtsp does with the variable: !(e && e[0] == '0')"""
        v = env.get(var)
        return not (v is not None and v[:1] == '0')

    def effective(self, env):
        return {v: self.c_on(env, v) for v in self.NINE}

    def test_shipped_config_all_nine_on_none_exported(self):
        """the shipped launcher with no daynight.conf and no rtsp.env: nothing to export, all nine on in the server
        (as before, when the launcher exported them as 1)"""
        self.l.rtspserver(s0={'codec': '2'})
        _, env = self.l.run()
        for v in self.NINE:
            self.assertNotIn(v, env)
        self.assertEqual(set(k for k, on in self.effective(env).items() if not on), set())
        self.assertEqual(env.get('RTSP_AUDIO_AEC'), '0')                   # still opt-in, exported as before

    def test_shipped_dist_files_same_result(self):
        """config/boot.conf.dist as installed (there is no daynight.conf or rtsp.env until someone saves one): the
        same nine on"""
        self.l.conf('boot.conf', (ROOT / 'config/boot.conf.dist').read_text(encoding="utf-8"))
        self.l.rtspserver(s0={'codec': '2'})
        _, env = self.l.run()
        self.assertEqual(set(k for k, on in self.effective(env).items() if not on), set())

    def test_daynight_zero_turns_night_style_and_low_light_off(self):
        self.l.rtspserver(s0={'codec': '2'})
        for text, off in (('NIGHT_STYLE=0\n', {'RTSP_NIGHTSTYLE'}), ('LOWLIGHT_FPS=0\n', {'RTSP_LOWLIGHT_FPS'}),
                          ('NIGHT_STYLE=0\nLOWLIGHT_FPS=0\n', {'RTSP_NIGHTSTYLE', 'RTSP_LOWLIGHT_FPS'}),
                          ('NIGHT_STYLE=1\nLOWLIGHT_FPS=1\n', set()), ('NIGHT_STYLE=2\n', set()),
                          ('NIGHT_STYLE=0\nNIGHT_STYLE=1\n', set())):                   # last line wins
            self.l.conf('daynight.conf', text)
            _, env = self.l.run()
            self.assertEqual(set(k for k, on in self.effective(env).items() if not on), off, repr(text))
            for v in off:
                self.assertEqual(env[v], '0')

    def test_rtsp_env_zero_still_turns_each_off(self):
        self.l.rtspserver(s0={'codec': '2'})
        for v in self.NINE:
            self.l.conf('rtsp.env', '%s=0\n' % v)
            _, env = self.l.run()
            self.assertEqual(set(k for k, on in self.effective(env).items() if not on), {v}, v)
        # read after daynight.conf, as before: rtsp.env has the last word
        self.l.conf('daynight.conf', 'NIGHT_STYLE=0\n')
        self.l.conf('rtsp.env', 'RTSP_NIGHTSTYLE=1\n')
        self.assertTrue(self.effective(self.l.run()[1])['RTSP_NIGHTSTYLE'])

    def test_arguments_from_rtspserver_conf(self):
        """the harness reads the real launcher: codec, bit rate and port of rtspserver.conf reach the server"""
        self.l.rtspserver(s0={'codec': '0', 'bps': '2000'}, top={'PORT': '8554'})
        args, _ = self.l.run()
        self.assertIn('-c h264 -p 8554 -b 2000', args)


if __name__ == '__main__':
    unittest.main()
