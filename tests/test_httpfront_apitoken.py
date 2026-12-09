"""Roadmap 3.5.0 R3 (test-queue APITOKEN-01): the read-only API token.

- host (gcc): src/httpfront/sha256.h against hashlib, and bearer.h: the Authorization header parser, the constant-time
  compare, the hash check, the allow-list of the request line (GET of metrics.cgi, currentpic.cgi, the read commands of
  state.cgi; everything else refused);
- qemu-arm (as tests/test_httpfront_native.py; skipped without the cross compiler, `sh tests/docker/local-ci.sh cross`
  runs it): a right token runs httpd with "-c /dev/null" (no login line, the admin credential never involved) for the
  allow-list only, 403 elsewhere, 401 for a wrong / malformed token or with no token, counted by the lockout; Basic
  logins unchanged;
- busybox ash: scripts/api-token.sh (create: 64 hex digits from /dev/urandom, only the SHA-256 kept, mode 600;
  regenerate; revoke) and the action.cgi set_api_token / security_status arms;
- redaction: the hash file is in SECRET_FILES, erased by the factory reset, never in the support bundle (*.conf only) nor
  in the settings export, the create command is POST + CSRF only.
"""
from pathlib import Path
import hashlib
import json
import os
import shutil
import socket
import stat
import subprocess
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
GCC = shutil.which('gcc')
CC = shutil.which('arm-linux-gnueabi-gcc')
QEMU = shutil.which('qemu-arm') or shutil.which('qemu-arm-static')
SH = ['busybox', 'ash'] if shutil.which('busybox') else ['sh']
TOKEN = 'a' * 63 + 'b'                      # an obvious dummy, never a real token
HASH = hashlib.sha256(TOKEN.encode()).hexdigest()

HOST_PROG = r'''
#include <stdio.h>
#include <string.h>
#include "sha256.h"
#include "bearer.h"
int main(int argc, char **argv)
{
	char tok[BT_MAX + 1];
	if (!strcmp(argv[1], "sha")) {
		unsigned char d[32]; struct sha256 c; int i;
		sha256_init(&c);
		/* fed in two parts: the block boundary handling of update */
		size_t n = strlen(argv[2]), h = n / 3;
		sha256_update(&c, argv[2], (unsigned)h); sha256_update(&c, argv[2] + h, (unsigned)(n - h));
		sha256_final(&c, d);
		for (i = 0; i < 32; i++) printf("%02x", d[i]);
		puts("");
	} else if (!strcmp(argv[1], "hdr")) {
		int r = bt_hdr(argv[2], tok, sizeof tok);
		printf("%d %s\n", r, r == 1 ? tok : "-");
	} else if (!strcmp(argv[1], "route")) printf("%d\n", bt_route(argv[2]));
	else if (!strcmp(argv[1], "check")) printf("%d\n", bt_check(argv[2], argv[3], (int)strlen(argv[3])));
	else if (!strcmp(argv[1], "neq")) printf("%d\n", bt_neq((const unsigned char *)argv[2], (const unsigned char *)argv[3], (int)strlen(argv[2])));
	return 0;
}
'''


@unittest.skipUnless(GCC, 'needs gcc')
class BearerHost(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        Path(cls.tmp, 't.c').write_text(HOST_PROG)
        cls.bin = str(Path(cls.tmp, 't'))
        subprocess.run([GCC, '-O1', '-Wall', '-Werror', '-I', str(ROOT / 'src/httpfront'), '-o', cls.bin,
                        str(Path(cls.tmp, 't.c'))], check=True)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def run_(self, *args):
        return subprocess.run([self.bin] + list(args), capture_output=True, text=True, check=True).stdout.strip()

    def test_sha256_matches_hashlib(self):
        for n in (1, 3, 55, 56, 57, 63, 64, 65, 119, 120, 128, 200, 1000):
            s = ''.join(chr(97 + (i * 7) % 26) for i in range(n))
            self.assertEqual(self.run_('sha', s), hashlib.sha256(s.encode()).hexdigest(), n)

    def test_check(self):
        self.assertEqual(self.run_('check', TOKEN, HASH), '1')
        self.assertEqual(self.run_('check', TOKEN, HASH + '\n'), '1')
        self.assertEqual(self.run_('check', TOKEN[:-1] + 'c', HASH), '0')       # wrong token
        self.assertEqual(self.run_('check', TOKEN, HASH.upper()), '0')           # not the camera's format
        self.assertEqual(self.run_('check', TOKEN, HASH[:63]), '0')              # short file
        self.assertEqual(self.run_('check', TOKEN, HASH + 'x'), '0')             # trailing junk
        self.assertEqual(self.run_('check', TOKEN, 'z' * 64), '0')

    def test_constant_time_compare(self):
        self.assertEqual(self.run_('neq', 'abcd', 'abcd'), '0')
        self.assertEqual(self.run_('neq', 'abcd', 'abce'), '1')
        self.assertEqual(self.run_('neq', 'abcd', 'xbcd'), '1')
        src = (ROOT / 'src/httpfront/bearer.h').read_text(encoding='utf-8')
        body = src[src.index('static int bt_neq'):src.index('static int bt_check')]
        self.assertIn('d |=', body)                       # accumulates, never returns early
        self.assertNotIn('return 1', body.split('{', 1)[1].rsplit('return', 1)[0])

    def test_header(self):
        rl = 'GET /cgi-bin/metrics.cgi HTTP/1.1\r\nHost: cam\r\n'
        self.assertEqual(self.run_('hdr', rl + 'Authorization: Bearer ' + TOKEN + '\r\n\r\n'), '1 ' + TOKEN)
        self.assertEqual(self.run_('hdr', rl + 'authorization:bearer\t' + TOKEN + '  \r\n\r\n'), '1 ' + TOKEN)
        self.assertEqual(self.run_('hdr', rl + 'Authorization: Basic cm9vdDpwYXNz\r\n\r\n'), '0 -')
        self.assertEqual(self.run_('hdr', rl + '\r\n'), '0 -')
        self.assertEqual(self.run_('hdr', rl + 'Authorization: BearerX ' + TOKEN + '\r\n\r\n'), '0 -')
        self.assertEqual(self.run_('hdr', rl + '\r\nAuthorization: Bearer ' + TOKEN + '\r\n'), '0 -')   # body, not a header
        self.assertEqual(self.run_('hdr', rl + 'Authorization: Bearer \r\n\r\n'), '-1 -')
        self.assertEqual(self.run_('hdr', rl + 'Authorization: Bearer a"b\r\n\r\n'), '-1 -')
        self.assertEqual(self.run_('hdr', rl + 'Authorization: Bearer ab cd\r\n\r\n'), '-1 -')
        self.assertEqual(self.run_('hdr', rl + 'Authorization: Bearer ' + 'a' * 129 + '\r\n\r\n'), '-1 -')

    def test_allow_list(self):
        ok = ['GET /cgi-bin/metrics.cgi HTTP/1.1', 'GET /cgi-bin/metrics.cgi? HTTP/1.0',
              'GET /cgi-bin/currentpic.cgi HTTP/1.1', 'GET /cgi-bin/currentpic.cgi?_=12345 HTTP/1.1',
              'GET /cgi-bin/state.cgi?cmd=hostname HTTP/1.1', 'GET /cgi-bin/state.cgi?cmd=daynight&format=json HTTP/1.1',
              'GET /cgi-bin/state.cgi?format=json&cmd=dashinfo HTTP/1.0',
              'GET /cgi-bin/state.cgi?cmd=fullconfig&cmd=sysusage HTTP/1.1',          # the last cmd wins (func.cgi)
              'GET /cgi-bin/state.cgi?cmd=get_events&since=0&limit=10 HTTP/1.1']
        for cmd in ('lumawb', 'isp_tune', 'perfprofile', 'list_presets'):
            ok.append('GET /cgi-bin/state.cgi?cmd=%s HTTP/1.1' % cmd)
        bad = ['HEAD /cgi-bin/metrics.cgi HTTP/1.1', 'POST /cgi-bin/state.cgi?cmd=hostname HTTP/1.1',
               'get /cgi-bin/metrics.cgi HTTP/1.1', 'GET /cgi-bin/action.cgi?cmd=hw_state HTTP/1.1',
               'GET /cgi-bin/state.cgi HTTP/1.1', 'GET /cgi-bin/state.cgi?format=json HTTP/1.1',
               'GET /cgi-bin/state.cgi?cmd= HTTP/1.1', 'GET /cgi-bin/state.cgi?cmd HTTP/1.1',
               'GET /cgi-bin/state.cgi?cmd=sysusage&cmd=fullconfig HTTP/1.1',
               'GET /cgi-bin/state.cgi?cmd=hostnamex HTTP/1.1', 'GET /cgi-bin/state.cgi?cmd=hostnam HTTP/1.1',
               'GET /cgi-bin/state.cgi?cmd=%66ullconfig HTTP/1.1', 'GET /cgi-bin/state.cgi?cmd=dash+info HTTP/1.1',
               'GET /cgi-bin/state.cgi?cmd=hostname;id HTTP/1.1', 'GET /cgi-bin/metrics.cgi/../config.cgi HTTP/1.1',
               'GET /cgi-bin/%6detrics.cgi HTTP/1.1', 'GET /cgi-bin/metrics.cgix HTTP/1.1',
               'GET /cgi-bin/metrics.cgi', 'GET /cgi-bin/metrics.cgi HTTP/2', 'GET http://cam/cgi-bin/metrics.cgi HTTP/1.1',
               'GET /cgi-bin/metrics.cgi?access_token=x%20 HTTP/1.1', 'GET /cgi-bin/metrics.cgi?' + 'a' * 300 + ' HTTP/1.1',
               'GET /index.html HTTP/1.1', 'GET /cgi-bin/supportbundle.cgi HTTP/1.1', 'GET /cgi-bin/live.cgi HTTP/1.1']
        for cmd in ('fullconfig', 'frigateyaml', 'integrationmanifest', 'integrationtest', 'load_preset', 'statusline',
                    'healthsnapshot'):
            bad.append('GET /cgi-bin/state.cgi?cmd=%s HTTP/1.1' % cmd)
        for r in ok:
            self.assertEqual(self.run_('route', r + '\r\n\r\n'), '1', r)
        for r in bad:
            self.assertEqual(self.run_('route', r + '\r\n\r\n'), '0', r)


FLAGS = ['-Os', '-Wall', '-Werror', '-marm', '-march=armv5te', '-nostdlib', '-static', '-fno-builtin', '-fno-pic',
         '-no-pie', '-Wl,--build-id=none', '-s']
SSP = ['-fno-stack-protector' if os.environ.get('HARDEN') == '0' else '-fstack-protector-strong']
CONF = '/:root:$1$abcdefgh$1s0bv7.OjNizlrMAOIQD7.\n'          # "pass" (openssl passwd -1 -salt abcdefgh pass)
FAKE_HTTPD = r'''
static long sc(long n, long a, long b, long c)
{
	register long r7 __asm__("r7") = n, r0 __asm__("r0") = a, r1 __asm__("r1") = b, r2 __asm__("r2") = c;
	__asm__ volatile ("svc 0" : "+r"(r0) : "r"(r7), "r"(r1), "r"(r2) : "memory");
	return r0;
}
static int sl(const char *s) { int n = 0; while (s[n]) n++; return n; }
static void out(const char *s) { sc(4, 1, (long)s, sl(s)); }
int run(int argc, char **argv)
{
	static char buf[4096];
	long n = sc(3, 0, (long)buf, sizeof buf);
	out("HTTP/1.0 200 OK\r\n\r\nARGS:");
	for (int i = 1; i < argc; i++) { out(" "); out(argv[i]); }
	out("\nREQ:");
	if (n > 0) sc(4, 1, (long)buf, n);
	out(sc(4, 2, (long)"", 1) > 0 ? "\nE2:ok" : "\nE2:bad");	/* fd 2 must be a harmless sink, never the client */
	return 0;
}
__attribute__((naked, noreturn)) void _start(void)
{
	__asm__ volatile ("ldr r0, [sp]\n" "add r1, sp, #4\n" "bl run\n" "mov r7, #1\n" "svc 0\n");
}
'''


def ask(port, req, host='127.0.0.1'):
    s = socket.create_connection((host, port), timeout=8)
    try:
        s.sendall(req)
        data = b''
        while True:
            try:
                d = s.recv(4096)
            except ConnectionResetError:
                break
            if not d:
                break
            data += d
        return data
    finally:
        s.close()


def req(path, auth=None, method='GET', extra=b''):
    r = method.encode() + b' ' + path.encode() + b' HTTP/1.1\r\nHost: cam\r\n'
    if auth:
        r += b'Authorization: ' + auth.encode() + b'\r\n'
    return r + extra + b'Connection: close\r\n\r\n'


def lan_address():
    u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        u.connect(('192.0.2.1', 9))
        return u.getsockname()[0]
    except OSError:
        return '127.0.0.1'
    finally:
        u.close()


@unittest.skipUnless(CC and QEMU, 'needs arm-linux-gnueabi-gcc and qemu-arm')
class BearerQemu(unittest.TestCase):
    port = 18720

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.bin = os.path.join(cls.tmp, 'httpfront')
        subprocess.run([CC] + FLAGS + SSP + [str(ROOT / 'src/httpfront/httpfront.c'), '-o', cls.bin], check=True)
        Path(cls.tmp, 'fake.c').write_text(FAKE_HTTPD)
        cls.httpd = os.path.join(cls.tmp, 'httpd')
        subprocess.run([CC] + FLAGS + ['-fno-stack-protector', os.path.join(cls.tmp, 'fake.c'), '-o', cls.httpd],
                       check=True)
        # [DA-13] httpfront (under qemu-arm) execs the fake httpd, an ARM program too: the host kernel must run ARM
        # programs itself (binfmt_misc with qemu-user-static, as on the CI runner). Without it every answer is empty:
        # a skip with the reason here, a failure on CI (where it must work).
        Path(cls.tmp, 'probe.c').write_text('__attribute__((naked, noreturn)) void _start(void)\n'
                                            '{ __asm__ volatile ("mov r0, #0\\n" "mov r7, #1\\n" "svc 0\\n"); }\n')
        probe = os.path.join(cls.tmp, 'probe')
        subprocess.run([CC] + FLAGS + ['-fno-stack-protector', os.path.join(cls.tmp, 'probe.c'), '-o', probe], check=True)
        try:
            subprocess.run([probe], check=True, timeout=30)
        except (OSError, subprocess.CalledProcessError):
            shutil.rmtree(cls.tmp, ignore_errors=True)
            if os.environ.get('CI'):
                raise
            raise unittest.SkipTest('the host cannot run an ARM program directly (binfmt_misc for qemu-arm, '
                                    'e.g. apt install qemu-user-static binfmt-support)')
        cls.conf = os.path.join(cls.tmp, 'httpd.conf')
        Path(cls.conf).write_text(CONF)
        cls.hash = os.path.join(cls.tmp, 'api-token.hash')

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def start(self, token_hash=HASH, preexec_fn=None, **extra):
        type(self).port += 1
        if token_hash is None:
            if os.path.exists(self.hash):
                os.unlink(self.hash)
        else:
            Path(self.hash).write_text(token_hash + '\n')
        self.lock = tempfile.mkdtemp(dir=self.tmp)
        env = {'TC100_HTTPD_CONF': self.conf, 'TC100_LOCK_DIR': self.lock, 'TC100_HTTPD_BIN': self.httpd,
               'TC100_API_TOKEN_FILE': self.hash, 'TC100_WEB_LOCKOUT': '1', 'HTTPSD_HOST_CHECK': '0'}
        env.update(extra)
        proc = subprocess.Popen([QEMU, self.bin, '-p', str(self.port), '-h', self.tmp], env=env,
                                preexec_fn=preexec_fn)
        self.addCleanup(lambda: (proc.kill(), proc.wait(5)))
        for _ in range(60):
            try:
                socket.create_connection(('127.0.0.1', self.port), timeout=1).close()
                break
            except OSError:
                time.sleep(0.1)
        else:
            self.fail('httpfront did not start')
        time.sleep(2.3)                                   # the probe connection times out and is reaped

    def test_right_token_runs_httpd_without_login_for_the_allow_list(self):
        self.start()
        for path in ('/cgi-bin/metrics.cgi', '/cgi-bin/currentpic.cgi', '/cgi-bin/state.cgi?cmd=daynight&format=json'):
            r = ask(self.port, req(path, 'Bearer ' + TOKEN))
            self.assertIn(b'ARGS: -i -h ' + self.tmp.encode() + b' -c /dev/null\n', r, path)
            self.assertIn(b'REQ:GET ' + path.encode(), r)        # httpd reads the whole request itself
        # a Basic login still goes to httpd with its normal configuration (no -c)
        r = ask(self.port, req('/cgi-bin/metrics.cgi', 'Basic cm9vdDpwYXNz'))
        self.assertIn(b'ARGS: -i -h ' + self.tmp.encode() + b'\n', r)

    def test_httpd_stderr_is_a_sink_even_when_the_front_had_none(self):
        # httpfront started with fd 2 closed: the descriptor httpd inherits would be the listener (or the client)
        self.start(preexec_fn=lambda: os.close(2))
        r = ask(self.port, req('/cgi-bin/metrics.cgi', 'Bearer ' + TOKEN))
        self.assertIn(b'E2:ok', r)

    def test_open_route_without_its_conf_falls_back_to_the_login_route(self):
        self.start(TC100_HTTPD_OPEN_CONF=os.path.join(self.tmp, 'absent-open.conf'))
        r = ask(self.port, req('/manifest.webmanifest'))
        self.assertIn(b'ARGS: -i -h ' + self.tmp.encode() + b'\n', r)             # no -c: the normal configuration
        Path(self.tmp, 'open.conf').write_text('.png:image/png\n')
        self.start(TC100_HTTPD_OPEN_CONF=os.path.join(self.tmp, 'open.conf'))
        r = ask(self.port, req('/manifest.webmanifest'))
        self.assertIn(b' -c ' + os.path.join(self.tmp, 'open.conf').encode() + b'\n', r)

    def test_right_token_elsewhere_is_403(self):
        self.start()
        for method, path in (('GET', '/cgi-bin/state.cgi?cmd=fullconfig'), ('GET', '/cgi-bin/action.cgi?cmd=hw_state'),
                             ('POST', '/cgi-bin/state.cgi?cmd=hostname'), ('HEAD', '/cgi-bin/metrics.cgi'),
                             ('GET', '/index.html'), ('GET', '/cgi-bin/statusline.cgi'),
                             ('GET', '/cgi-bin/state.cgi?cmd=statusline&format=json')):
            r = ask(self.port, req(path, 'Bearer ' + TOKEN, method))
            self.assertTrue(r.startswith(b'HTTP/1.0 403 Forbidden\r\n'), (method, path, r[:80]))
            self.assertNotIn(b'ARGS:', r)

    def test_wrong_or_no_token_is_401_and_never_reaches_httpd(self):
        self.start()
        for auth in ('Bearer ' + 'c' * 64, 'Bearer ' + TOKEN[:-1], 'Bearer ', 'Bearer a"b', 'bearer ' + TOKEN.upper()):
            r = ask(self.port, req('/cgi-bin/metrics.cgi', auth))
            self.assertTrue(r.startswith(b'HTTP/1.0 401 Unauthorized\r\nWWW-Authenticate: Bearer'), (auth, r[:80]))
        # no hash file: the token is off, the same 401
        self.start(token_hash=None)
        r = ask(self.port, req('/cgi-bin/metrics.cgi', 'Bearer ' + TOKEN))
        self.assertTrue(r.startswith(b'HTTP/1.0 401 '), r[:80])

    def test_two_authorization_headers_refused(self):
        self.start()
        r = ask(self.port, req('/cgi-bin/metrics.cgi', 'Bearer ' + TOKEN, extra=b'Authorization: Basic cm9vdDpwYXNz\r\n'))
        self.assertIn(b' 431 ', r[:40])                   # the lockout refuses a second Authorization line first
        self.start(TC100_WEB_LOCKOUT='0')
        r = ask(self.port, req('/cgi-bin/metrics.cgi', 'Bearer ' + TOKEN, extra=b'Authorization: Basic cm9vdDpwYXNz\r\n'))
        self.assertTrue(r.startswith(b'HTTP/1.0 400 '), r[:80])
        self.assertNotIn(b'ARGS:', r)

    def test_wrong_tokens_lock_the_address_out(self):
        me = lan_address()
        if me.startswith('127.'):
            self.skipTest('no address but loopback')
        self.start()
        root = b'GET / HTTP/1.0\r\n\r\n'
        for _ in range(12):
            ask(self.port, req('/cgi-bin/metrics.cgi', 'Bearer ' + TOKEN), me)    # right: never counted
        self.assertIn(b'302 Found', ask(self.port, root, me))
        for _ in range(10):
            ask(self.port, req('/cgi-bin/metrics.cgi', 'Bearer ' + 'd' * 64), me)
        time.sleep(0.3)
        ask(self.port, root, me)                          # the parent reads the failures here
        self.assertEqual(ask(self.port, root, me), b'')   # locked out
        self.assertIn(b'302 Found', ask(self.port, root))  # loopback still served


class TokenScript(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.file = os.path.join(self.tmp, 'api-token.hash')
        self.env = dict(os.environ, TC100_API_TOKEN_FILE=self.file, TC100_API_TOKEN_LIB=str(ROOT / 'scripts/api-token.sh'))

    def sh(self, code):
        return subprocess.run(SH + ['-c', '. "$TC100_API_TOKEN_LIB"; ' + code], env=self.env, capture_output=True,
                              text=True)

    def test_create_regenerate_revoke(self):
        self.assertEqual(self.sh('api_token_enabled').returncode, 1)          # off by default
        r = self.sh('api_token_create')
        self.assertEqual(r.returncode, 0, r.stderr)
        tok = r.stdout.strip()
        self.assertRegex(tok, r'^[0-9a-f]{64}$')
        self.assertEqual(Path(self.file).read_text(), hashlib.sha256(tok.encode()).hexdigest() + '\n')
        self.assertNotIn(tok, Path(self.file).read_text())
        if os.name == 'posix':
            self.assertEqual(stat.S_IMODE(os.stat(self.file).st_mode), 0o600)
        self.assertEqual(self.sh('api_token_enabled').returncode, 0)
        tok2 = self.sh('api_token_create').stdout.strip()
        self.assertNotEqual(tok, tok2)
        self.assertEqual(Path(self.file).read_text().strip(), hashlib.sha256(tok2.encode()).hexdigest())
        self.assertEqual(self.sh('api_token_revoke').returncode, 0)
        self.assertFalse(os.path.exists(self.file))
        self.assertEqual(self.sh('api_token_enabled').returncode, 1)
        self.assertEqual(os.listdir(self.tmp), [])        # no temporary file left

    def test_create_and_revoke_flush_the_settings_to_flash(self):
        """review 2026-12-07: a revoke saved only by the next cfg-persist pass came back after a power cut in that
        window: create and revoke run `cfg-persist flush` at once (flash mode only)"""
        calls = os.path.join(self.tmp, 'calls')
        stub = os.path.join(self.tmp, 'cfg-persist')
        Path(stub).write_text('echo "$1 CFG=$CFG" >> "%s"\n' % calls)
        sig = os.path.join(self.tmp, 'sig')
        self.env.update(CFG_PERSIST_SH=stub, CFG_PERSIST_SIG=sig, TC100_CONFIG_DIR='/cfgdir')

        def wait_calls(n):
            for _ in range(50):
                if os.path.exists(calls) and len(Path(calls).read_text().splitlines()) >= n:
                    break
                time.sleep(0.1)
            return Path(calls).read_text().splitlines() if os.path.exists(calls) else []

        self.assertEqual(self.sh('api_token_create').returncode, 0)            # no signature: not flash mode
        time.sleep(0.5)
        self.assertFalse(os.path.exists(calls))
        Path(sig).write_text('x\n')
        self.assertEqual(self.sh('api_token_create').returncode, 0)
        self.assertEqual(wait_calls(1), ['flush CFG=/cfgdir'])
        self.assertEqual(self.sh('api_token_revoke').returncode, 0)
        self.assertEqual(wait_calls(2), ['flush CFG=/cfgdir'] * 2)

    def action(self, cmd, op=''):
        script = ('wants_json_response() { return 0; }\n'
                  'json_body_err() { printf \'{"ok":false,"code":"%s"}\\n\' "$1"; }\n'
                  'F_cmd=' + cmd + '; F_op=' + op + '\n. "' + str(ROOT / 'scripts/action.d/system.sh') + '"\n')
        env = dict(self.env, TC100_BOOT_CONF=os.path.join(self.tmp, 'none.conf'),
                   TC100_VENDOR_KEYS=self.tmp, TC100_USER_KEYS=self.tmp, TC100_SECRET_MODES='/nonexistent')
        r = subprocess.run(SH + ['-c', script], env=env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout.strip().splitlines()[-1])

    def test_action_arms(self):
        self.assertEqual(self.action('security_status')['api_token'], 0)
        d = self.action('set_api_token', 'create')
        self.assertTrue(d['ok'])
        self.assertEqual(Path(self.file).read_text().strip(), hashlib.sha256(d['token'].encode()).hexdigest())
        self.assertEqual(self.action('security_status')['api_token'], 1)
        self.assertNotIn('token"', json.dumps(self.action('security_status')).replace('api_token"', ''))
        self.assertEqual(self.action('set_api_token', 'bogus')['code'], 'INVALID_VALUE')
        self.assertEqual(self.action('set_api_token', 'revoke'), {'ok': True, 'status': 'success', 'api_token': 0})
        self.assertFalse(os.path.exists(self.file))


class Redaction(unittest.TestCase):
    def text(self, p):
        return (ROOT / p).read_text(encoding='utf-8')

    def test_secret_file_mode_and_factory_reset(self):
        line = next(x for x in self.text('scripts/secret-modes.sh').splitlines() if x.startswith('SECRET_FILES='))
        self.assertIn('api-token.hash', line.split('"')[1].split())
        s = self.text('scripts/action.d/system.sh')
        fr = s[s.index('    factory_reset)'):]
        self.assertIn(' api-token.hash ', fr[:fr.index('done')])

    def test_never_exported(self):
        # the support bundle copies *.conf only (and redacts them); the hash file is not one
        sb = self.text('www/cgi-bin/supportbundle.cgi')
        self.assertIn('for _sb_cfg in "$SB_CONFIG_DIR"/*.conf; do', sb)
        self.assertNotIn('api-token', sb)
        # the settings export lists its files row by row: no row for the token
        self.assertNotIn('api-token', self.text('www/cgi-bin/config_exchange.cgi'))
        self.assertNotIn('api-token', self.text('www/cgi-bin/state.cgi'))

    def test_create_is_post_and_csrf_only(self):
        a = self.text('www/cgi-bin/action.cgi')
        reads = a.split('ACTION_GET_READS="')[1].split('"')[0].split()
        self.assertNotIn('set_api_token', reads)
        csrf_skip = a[a.index('# Enforce CSRF for all state-changing commands'):a.index('*) csrf_check ;;')]
        self.assertNotIn('set_api_token', csrf_skip)

    def test_httpfront_never_logs_or_takes_a_query_token(self):
        src = self.text('src/httpfront/httpfront.c')
        block = src[src.index('R3: a Bearer token is decided here'):src.index('item 55: the status line')]
        self.assertNotIn('httpfront.log', block)
        self.assertIn('write_file(fail_file, &ip, 4, O_APPEND)', block)   # only the address is noted, as for Basic
        self.assertNotIn('access_token', self.text('src/httpfront/bearer.h'))


if __name__ == '__main__':
    unittest.main()
