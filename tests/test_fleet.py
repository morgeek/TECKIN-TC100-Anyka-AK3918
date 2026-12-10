"""[p36-05] Fleet: src/mdnsbrowse (the DNS-SD browse of the TC100 cameras) against fake responders that answer like
tc100-mdnsd -s -v (PTR, SRV, TXT model=TC100 fw load up rssi, A), and scripts/action.d/fleet.sh (switch, list, the
grouped actions: this camera locally, the others over HTTP with the password in the environment only, never an address
that the last browse did not give). Also the uptime in the TXT of tc100-mdnsd and the wiring.
Run: python3 -m unittest tests.test_fleet -v
"""
import json
import os
import shutil
import socket
import struct
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SH = ['busybox', 'ash'] if shutil.which('busybox') else ['/bin/sh']
CC = shutil.which('cc') or shutil.which('gcc')


def name(n):
    return b''.join(bytes([len(p)]) + p.encode() for p in n.split('.')) + b'\0'


def rr(nm, typ, data, ttl=10):
    return name(nm) + struct.pack('>HHIH', typ, 0x8001, ttl, len(data)) + data


def answer(qid, host, txt, port=80, model=True):
    inst = '%s._http._tcp.local' % host
    strings = ([b'model=TC100'] if model else [b'model=X']) + [s.encode() for s in txt]
    t = b''.join(bytes([len(s)]) + s for s in strings)
    recs = [rr('_http._tcp.local', 12, name(inst)), rr(inst, 33, struct.pack('>HHH', 0, 0, port) + name(host + '.local')),
            rr(inst, 16, t), rr(host + '.local', 1, socket.inet_aton('127.0.0.1'))]
    return struct.pack('>HHHHHH', qid, 0x8400, 0, len(recs), 0, 0) + b''.join(recs)


class Responder:
    """answers every query on 127.0.0.1:<port> with the given packets (one per call), like legacy unicast"""
    def __init__(self, packets):
        self.s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.s.bind(('127.0.0.1', 0))
        self.port = self.s.getsockname()[1]
        self.packets = packets
        self.queries = []
        self.t = threading.Thread(target=self.loop, daemon=True)
        self.t.start()

    def loop(self):
        while True:
            try:
                q, a = self.s.recvfrom(1500)
            except OSError:
                return
            self.queries.append(q)
            qid = struct.unpack('>H', q[:2])[0]
            for p in self.packets:
                self.s.sendto(p(qid) if callable(p) else p, a)

    def close(self):
        self.s.close()


def setUpModule():
    global BROWSE, TMP
    if not CC:
        raise unittest.SkipTest('no C compiler')
    TMP = tempfile.mkdtemp(prefix='fleet-')
    BROWSE = os.path.join(TMP, 'tc100-mdnsbrowse')
    subprocess.run([CC, '-O2', '-Wall', '-Wextra', '-Werror', '-std=gnu11', '-o', BROWSE,
                    str(ROOT / 'src/mdnsbrowse/mdnsbrowse.c')], check=True)


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


class Browse(unittest.TestCase):
    def browse(self, packets, ms=400):
        r = Responder(packets)
        try:
            out = subprocess.run([BROWSE, '-t', str(ms), '-d', '127.0.0.1:%d' % r.port], capture_output=True, text=True, timeout=10)
        finally:
            r.close()
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout), r.queries

    def test_query_and_answer(self):
        cams, qs = self.browse([lambda i: answer(i, 'ipcam1', ['fw=3.5.0-rc7', 'load=0.42', 'up=3600', 'rssi=-51', 'mem=14500', 'drop=2'])])
        self.assertEqual(cams, [{'host': 'ipcam1', 'ip': '127.0.0.1', 'port': 80, 'fw': '3.5.0-rc7', 'load': '0.42',
                                 'up': '3600', 'rssi': '-51', 'mem': '14500', 'drop': '2'}])
        q = qs[0]
        self.assertEqual(struct.unpack('>HH', q[4:8]), (1, 0))                  # one question
        self.assertEqual(q[12:12 + len(name('_http._tcp.local'))], name('_http._tcp.local'))
        self.assertEqual(q[-4:], b'\x00\x0c\x00\x01')                          # PTR IN

    def test_old_camera_and_other_devices(self):
        cams, _ = self.browse([answer(1, 'printer', ['ty=x'], model=False), answer(1, 'ipcam2', ['fw=3.4.0', 'load=1.0'])])
        self.assertEqual([(c['host'], c['fw'], c['up'], c['rssi'], c['mem'], c['drop']) for c in cams], [('ipcam2', '3.4.0', '', '', '', '')])

    def test_hostile_packets(self):
        junk = [b'', b'\x00' * 12, b'\x00\x00\x84\x00\x00\x00\xff\xff\x00\x00\x00\x00' + b'\xc0\x0c' * 50,
                answer(1, 'a', ['fw=' + 'x' * 200])[:60], os.urandom(900),
                answer(1, 'evil', ['fw=a"b\\c\x01', 'rssi=' + '9' * 50])]
        cams, _ = self.browse(junk)
        self.assertEqual(len(cams), 1)
        self.assertEqual(cams[0]['fw'], 'a"b\\c\x01')                           # JSON-escaped, still parsed
        self.assertEqual(cams[0]['rssi'], '9' * 7)                             # cut to its field

    def test_bad_options(self):
        for a in (['-t', '5'], ['-d', 'x'], ['-i', 'nope'], ['-z']):
            self.assertEqual(subprocess.run([BROWSE] + a, capture_output=True).returncode, 2, a)


@unittest.skipUnless(shutil.which('qemu-arm') and shutil.which('arm-linux-gnueabi-gcc'), 'needs qemu-arm and the ARM cross compiler')
class Interop(unittest.TestCase):
    def test_the_real_responder_answers_the_browse(self):
        """tc100-mdnsd (ARM, freestanding, under qemu, -i lo -s -v) and the browser: one camera, its uptime included"""
        rsp = os.path.join(TMP, 'tc100-mdnsd')
        subprocess.run(['arm-linux-gnueabi-gcc', '-Os', '-Wall', '-marm', '-march=armv5te', '-nostdlib', '-static',
                        '-fno-builtin', '-fno-pic', '-no-pie', '-Wl,--build-id=none', '-s', str(ROOT / 'src/mdnsd/mdnsd.c'),
                        '-o', rsp], check=True)
        p = subprocess.Popen(['qemu-arm', rsp, '-i', 'lo', '-s', '-v'], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        try:
            cams = []
            for _ in range(20):
                out = subprocess.run([BROWSE, '-t', '300', '-d', '127.0.0.1:5353'], capture_output=True, text=True, timeout=10)
                cams = json.loads(out.stdout)
                if cams:
                    break
            if not cams and p.poll() is not None:
                self.skipTest('the responder could not bind 5353 here: %s' % p.stderr.read()[:200])
            self.assertEqual(len(cams), 1)
            self.assertEqual((cams[0]['ip'], cams[0]['port']), ('127.0.0.1', 80))
            self.assertRegex(cams[0]['up'], r'^\d+$')
            self.assertRegex(cams[0]['load'], r'^\d+\.\d+$')
        finally:
            p.kill()
            p.wait()


class Action(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.d = Path(self.t.name)
        (self.d / 'boot.conf').write_text('FLEET_ENABLE=1\n')
        self.cache = self.d / 'fleet.json'
        self.cache.write_text(json.dumps([{'host': 'ipcam1', 'ip': '192.168.77.24', 'port': 80, 'fw': '3.5.0-rc7'},
                                          {'host': 'ipcam2', 'ip': '192.168.77.11', 'port': 80, 'fw': '3.4.0'}],
                                         separators=(',', ':')))                  # as the browser prints it
        self.calls = self.d / 'calls'
        # fake tc100-fetch: logs argv and the credential of its environment; statusline 200 with a token, else 401
        (self.d / 'curl').write_text(
            '#!/bin/sh\nl=; for a; do l="$l[$a]"; done; echo "$l{env:$TC100_FETCH_USER}" >> %s\n'
            'o=; w=; while [ $# -gt 0 ]; do case "$1" in -o) o=$2; shift ;; -w) w=$2; shift ;; esac; shift; done\n'
            'case "$TC100_FETCH_USER" in root:good) code=200 ;; *) code=401 ;; esac\n'
            'case "$l" in *statusline*) [ -n "$o" ] && echo \'{"csrf_token":"ab12","uptime_seconds":5}\' > "$o"; [ -n "$w" ] && printf %%s $code ;;\n'
            '  *scripts.cgi?cmd=start*) [ $code = 200 ] && printf "Running script \'privacy\'...\\n<pre></pre>\\n" ;;\n'
            '  *scripts.cgi?cmd=stop*) [ $code = 200 ] && printf "Stopping script \'privacy\'...\\n<pre>\\nOK\\n</pre>\\n" ;;\n'
            '  *) [ $code = 200 ] && echo \'{"ok":true}\' ;; esac\n' % self.calls)
        (self.d / 'curl').chmod(0o755)
        (self.d / 'presence.sh').write_text('#!/bin/sh\necho "local $*" >> %s\necho \'{"ok":true}\'\n' % self.calls)
        (self.d / 'browse').write_text('#!/bin/sh\necho "browse" >> %s\necho \'[{"ip":"192.168.77.24"}]\'\n' % self.calls)
        (self.d / 'browse').chmod(0o755)

    def tearDown(self):
        self.t.cleanup()

    def cmd(self, c, **f):
        helpers = ('json_body_ok() { echo "OK $1"; }\njson_body_err() { echo "ERR $2"; }\nconfig_write_failed() { echo FAIL; }\n'
                   '. %s/scripts/common_functions.sh >/dev/null 2>&1\n'
                   'ip() { echo "    inet 192.168.77.24/24 brd x scope global wlan0"; }\n' % ROOT)
        body = (ROOT / 'scripts/action.d/fleet.sh').read_text() \
            .replace('/mnt/config/boot.conf', str(self.d / 'boot.conf')).replace('/tmp/fleet.json', str(self.cache)) \
            .replace('/mnt/bin/curl', str(self.d / 'curl')).replace('/mnt/scripts/presence-mode.sh', str(self.d / 'presence.sh')) \
            .replace('/mnt/bin/tc100-mdnsbrowse', str(self.d / 'browse')).replace('/tmp/fleet-st.', str(self.d / 'st.')) \
            .replace('/mnt/config/user.pwd', str(self.d / 'user.pwd'))
        env = dict(os.environ, F_cmd=c, **{'F_' + k: v for k, v in f.items()})
        return subprocess.run(SH + ['-c', helpers + body], capture_output=True, text=True, timeout=60, env=env).stdout

    def log(self):
        return self.calls.read_text().splitlines() if self.calls.exists() else []

    def test_off_lists_nothing_and_refuses(self):
        (self.d / 'boot.conf').write_text('FLEET_ENABLE=0\n')
        self.assertEqual(json.loads(self.cmd('fleet_info'))['cameras'], [])
        self.assertIn('ERR', self.cmd('fleet_apply', fleet_do='away', fleet_ips='192.168.77.24'))
        self.assertEqual(self.log(), [])

    def test_info_uses_the_fresh_cache(self):
        j = json.loads(self.cmd('fleet_info'))
        self.assertEqual((j['enabled'], j['self'], len(j['cameras'])), (True, '192.168.77.24', 2))
        self.assertEqual(self.log(), [])                                        # under 15 s: no new browse

    def test_apply_local_and_remote(self):
        out = json.loads(self.cmd('fleet_apply', fleet_do='away', fleet_ips='192.168.77.24 192.168.77.11 10.0.0.9',
                                  fleet_password='good'))
        res = {r['ip']: (r['ok'], r['why']) for r in out['results']}
        self.assertEqual(res, {'192.168.77.24': (True, ''), '192.168.77.11': (True, ''), '10.0.0.9': (False, 'not in the list')})
        log = self.log()
        self.assertIn('local apply away', log)
        remote = [l for l in log if '192.168.77.11' in l]
        self.assertEqual(len(remote), 2)
        self.assertIn('[-H][X-CSRF-Token: ab12]', remote[1])
        self.assertIn('[mode=away][http://192.168.77.11/cgi-bin/action.cgi?cmd=presence_apply&format=json]', remote[1])
        self.assertTrue(all(l.endswith('{env:root:good}') and '[good]' not in l and 'root:good]' not in l for l in remote))
        self.assertFalse(any('10.0.0.9' in l for l in log))                    # never asked

    def test_wrong_password_and_update_check(self):
        out = json.loads(self.cmd('fleet_apply', fleet_do='update_check', fleet_ips='192.168.77.11', fleet_password='bad'))
        self.assertEqual(out['results'], [{'ip': '192.168.77.11', 'ok': False, 'why': 'password refused'}])
        out = json.loads(self.cmd('fleet_apply', fleet_do='update_check', fleet_ips='192.168.77.11', fleet_password='good'))
        self.assertTrue(out['results'][0]['ok'])
        self.assertIn('[-X][POST]', self.log()[-1])
        self.assertIn('update.cgi?cmd=check', self.log()[-1])
        out = json.loads(self.cmd('fleet_apply', fleet_do='night', fleet_ips='192.168.77.11'))
        self.assertEqual(out['results'][0]['why'], 'password needed')       # no user.pwd here

    def test_empty_password_takes_this_cameras(self):
        """[rc11] the owner's cameras share one password: an empty field uses this camera's user.pwd, in the environment
        of tc100-fetch only; a typed one still wins"""
        (self.d / 'user.pwd').write_text('good\n')
        out = json.loads(self.cmd('fleet_apply', fleet_do='privacy_on', fleet_ips='192.168.77.11'))
        self.assertEqual(out['results'], [{'ip': '192.168.77.11', 'ok': True, 'why': ''}])
        remote = [l for l in self.log() if '192.168.77.11' in l]
        self.assertTrue(remote and all(l.endswith('{env:root:good}') and '[good]' not in l for l in remote))
        self.assertNotIn('good', json.dumps(out))
        out = json.loads(self.cmd('fleet_apply', fleet_do='night', fleet_ips='192.168.77.11', fleet_password='bad'))
        self.assertEqual(out['results'][0]['why'], 'password refused')

    def test_old_firmware_without_the_command(self):
        """[rc11] IPCAM2 on 3.4.0: update.cgi has no check and answers unknown_command"""
        c = (self.d / 'curl').read_text().replace("*update.cgi*) ;;", "")
        c = c.replace("  *) [ $code = 200 ] && echo \'{\"ok\":true}\' ;; esac", "  *update.cgi*) echo \'{\"ok\":false,\"error\":\"unknown_command\"}\' ;;\n  *) [ $code = 200 ] && echo \'{\"ok\":true}\' ;; esac")
        (self.d / 'curl').write_text(c)
        out = json.loads(self.cmd('fleet_apply', fleet_do='update_check', fleet_ips='192.168.77.11', fleet_password='good'))
        self.assertEqual(out['results'][0]['why'], 'not in its firmware')

    def test_remote_privacy_on_and_off(self):
        """[rc10] the answers of scripts.cgi start/stop are recognised (the old match missed the capital R)"""
        for do, path in (('privacy_on', 'cmd=start&script=privacy'), ('privacy_off', 'cmd=stop&script=privacy')):
            out = json.loads(self.cmd('fleet_apply', fleet_do=do, fleet_ips='192.168.77.11', fleet_password='good'))
            self.assertEqual(out['results'], [{'ip': '192.168.77.11', 'ok': True, 'why': ''}], do)
            self.assertIn(path, self.log()[-1])
            out = json.loads(self.cmd('fleet_apply', fleet_do=do, fleet_ips='192.168.77.11', fleet_password='bad'))
            self.assertFalse(out['results'][0]['ok'], do)

    def test_refused_requests(self):
        for f in ({'fleet_do': 'reboot', 'fleet_ips': '192.168.77.24'}, {'fleet_do': 'away', 'fleet_ips': 'evil.example'},
                  {'fleet_do': 'away', 'fleet_ips': '192.168.77.24;id'}, {'fleet_do': 'away', 'fleet_ips': ''},
                  {'fleet_do': 'away', 'fleet_ips': '192.168.77.24', 'fleet_password': 'a\nb'}):
            self.assertIn('ERR', self.cmd('fleet_apply', **f), f)
        self.assertEqual(self.log(), [])

    def test_save(self):
        self.assertIn('OK', self.cmd('fleet_save', fleet_enable='0'))
        self.assertIn('FLEET_ENABLE=0', (self.d / 'boot.conf').read_text())


class Wiring(unittest.TestCase):
    def test_wiring(self):
        self.assertIn('"\\nup="', (ROOT / 'src/mdnsd/mdnsd.c').read_text())
        self.assertRegex((ROOT / 'config/boot.conf.dist').read_text(), r'(?m)^FLEET_ENABLE=0$')
        act = (ROOT / 'www/cgi-bin/action.cgi').read_text()
        self.assertIn('fleet_info|fleet_save|fleet_apply)\n      _action_group=fleet ;;', act)
        self.assertIn('tc_check_flat "$_tc_file" FLEET_ENABLE bool', (ROOT / 'scripts/config-transaction.sh').read_text())
        self.assertIn('tc100-mdnsbrowse', (ROOT / 'v3/build-stack.sh').read_text())


if __name__ == '__main__':
    unittest.main()
