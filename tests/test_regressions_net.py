"""Bounded host regressions: networking, net-guard, Wi-Fi, motion zones, MQTT fast path, SD wear."""
from pathlib import Path
import hashlib
import importlib.util
import io
import json
import os
import re
import shlex
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _regressions_helpers import *  # noqa: F401,F403,E402


class AutostartModes(unittest.TestCase):
    def test_autostart_entries_are_executable_in_git(self):
        out = subprocess.run(['git', '-C', str(ROOT), 'ls-files', '-s', 'config/autostart'],
                             capture_output=True, text=True, check=True).stdout.split('\n')
        modes = {l.split()[3]: l.split()[0] for l in out if l.strip()}
        self.assertTrue(modes)
        for f, m in modes.items():
            self.assertEqual(m, '100755', f)


class JsonFlat(unittest.TestCase):
    """scripts/jsonflat.awk replaces jq on the flash firmware."""
    AWK = ROOT / 'scripts/jsonflat.awk'
    # the camera runs busybox awk; the others must agree (audit D1: a gawk-only pass proved nothing)
    AWKS = [a for a in (['busybox', 'awk'], ['mawk'], ['gawk'], ['original-awk'], ['awk'])
            if shutil.which(a[0]) and (a[0] != 'busybox' or subprocess.run(a + ['BEGIN{}'], capture_output=True).returncode == 0)]

    def flat(self, text, *args, awk=('awk',)):
        return subprocess.run([*awk, *args, '-f', str(self.AWK)], input=text.encode(), capture_output=True,
                              env=dict(os.environ, LC_ALL='C'))

    def test_paths_types_and_escapes(self):
        doc = '{"a":{"b":"x\\"y\\\\ \\u00e9\\ud83d\\ude00\\tz","n":-1.5e3,"t":true,"z":null},"l":[1,[2,{"k":"v"}],[]],"e":{}}'
        self.assertTrue(self.AWKS)
        for awk in self.AWKS:
            r = self.flat(doc, awk=awk)
            self.assertEqual(r.returncode, 0, (awk, r.stderr))
            lines = r.stdout.decode('utf-8').splitlines()
            self.assertEqual(lines, ['.a.b\ts\tx"y\\\\ \u00e9\U0001F600\\tz', '.a.n\tn\t-1.5e3', '.a.t\tb\ttrue',
                                     '.a.z\tz\t', '.l[0]\tn\t1', '.l[1][0]\tn\t2', '.l[1][1].k\ts\tv'], awk)

    def test_rejects_malformed_and_wrong_top_level(self):
        for awk in self.AWKS:
            for bad in ('{"a":1,}', '{"a" 1}', '[1', '{"a":"x}', '{} x', 'nul'):
                self.assertEqual(self.flat(bad, awk=awk).returncode, 2, (awk, bad))
            self.assertEqual(self.flat('[1]', '-v', 'require=object', awk=awk).returncode, 2, awk)
            self.assertEqual(self.flat('{"a":1}', '-v', 'require=object', awk=awk).returncode, 0, awk)


class EventLogQueries(unittest.TestCase):
    def test_last_matches_as_json(self):
        with tempfile.TemporaryDirectory() as d:
            log = Path(d) / 'ev.jsonl'
            log.write_text('{"timestamp":100,"level":"info","msg":"a"}\n{"timestamp":200,"level":"error","msg":"b"}\n\n'
                           '{"timestamp":300,"level":"critical","msg":"c"}\n{"timestamp":400,"level":"info","msg":"d"}\n')
            def q(call):
                r = subprocess.run(['sh', '-c', '. %s >/dev/null 2>&1; %s' % (ROOT / 'scripts/event-logger.sh', call)],
                                   capture_output=True, text=True, env=dict(os.environ, EVENT_LOG_FILE=str(log)))
                return [e['msg'] for e in json.loads(r.stdout)]
            self.assertEqual(q('get_events_since 150 2'), ['c', 'd'])
            self.assertEqual(q('get_recent_events 10'), ['a', 'b', 'c', 'd'])
            self.assertEqual(q('get_error_events 0 5'), ['b', 'c'])
            self.assertEqual(q('get_error_events 250 5'), ['c'])


class RtspServerChoice(unittest.TestCase):
    """Settings → Video → RTSP server: action.cgi set_rtsp_server / rtsp_server_info."""

    def test_form_fields_are_read_and_info_parses(self):
        import json
        html = (ROOT / 'www/settings.html').read_text(encoding="utf-8")
        form = html[html.index('id="formRtspServer"'):html.index('</form>', html.index('id="formRtspServer"'))]
        cgi = action_cgi_text()
        h = cgi[cgi.index('    set_rtsp_server)'):cgi.index('    ;;', cgi.index('    set_rtsp_server)'))]
        for n in set(re.findall(r'name="([^"]+)"', form)):
            self.assertIn('F_' + n, h, n)
        for k in ('RTSP_SUBSTREAM', 'RTSP_LITE_TALK'):
            self.assertIn('rewrite_config /mnt/config/boot.conf %s' % k, h)
        info = cgi[cgi.index('    rtsp_server_info)') + len('    rtsp_server_info)'):cgi.index('    ;;', cgi.index('    rtsp_server_info)'))]
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / 'boot.conf').write_text('RTSP_SUBSTREAM=0\nRTSP_LITE_TALK="1"\n')
            (d / 'rwconf').write_text('#!/bin/sh\necho 8554\n'); (d / 'rwconf').chmod(0o755)
            # two established connections to port 8554 (0x216A), one listening socket, one other port
            (d / 'tcp').write_text('  sl local rem st\n0: 0100007F:216A 0A000002:C000 01\n1: 0100007F:216A 0A000003:C001 01\n'
                                   '2: 00000000:216A 00000000:0000 0A\n3: 0100007F:0050 0A000002:C002 01\n')
            code = info.replace('/mnt/config/boot.conf', str(d / 'boot.conf')).replace('/mnt/bin/rwconf', str(d / 'rwconf')) \
                .replace('/proc/net/tcp', str(d / 'tcp'))
            r = subprocess.run(['sh', '-c', code], capture_output=True, text=True, timeout=10)
            j = json.loads(r.stdout)
        self.assertEqual(j, {'ok': True, 'server': 'tc100_rtsp', 'substream': 0, 'talk': 1, 'port': 8554, 'clients': 2,
                                 'idle_fps': 0, 'idle_after': 10, 'idle_when': 'still', 'motion_detection': 0})


class MotionZones(unittest.TestCase):
    """src/tc100fix/md.c (zones the vendor motion detection ignores) and its CGI."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.d = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()


    def run_cgi_block(self, fields, running=True):
        cgi = action_cgi_text()
        h = cgi[cgi.index('    conf_motiondetect)'):cgi.index('    ;;', cgi.index('    conf_motiondetect)'))]
        block = h[h.index('      if [ -n "${F_md_zone_form:-}" ]; then'):]
        info = cgi[cgi.index('    md_zones_info)') + len('    md_zones_info)'):cgi.index('    ;;', cgi.index('    md_zones_info)'))]
        d = self.d
        (d / 'md').write_text('#!/bin/sh\necho "$1" >> %s/md.calls\n[ "$1" = status ] && %s\nexit 0\n' % (d, 'echo "PID: 1"' if running else ':'))
        (d / 'md').chmod(0o755)
        (d / 'rtspserver.conf').write_text('mdenabled=1\n')
        (d / 'md_zones').write_text('starts=2 grid=32x24 sensitivity=60 ignored=96 result=area\n')
        code = ''.join('%s=%s\n' % (k, shlex.quote(v)) for k, v in fields.items())
        code += 'json_escape() { printf "%s" "$1"; }\n'
        code += (block + '\nwait\n' + info).replace('/mnt/config', str(d)).replace('/mnt/controlscripts/motion-detection', str(d / 'md')) \
                                     .replace('/var/run/md_zones', str(d / 'md_zones'))
        return subprocess.run(['sh', '-c', code], capture_output=True, text=True, timeout=20)

    def test_cgi_saves_valid_zones_without_restarting_the_detector(self):
        import json
        r = self.run_cgi_block({'F_md_zone_form': '1', 'F_md_zone1': '0,0,50,25', 'F_md_zone2': 'x;rm -rf /',
                                'F_md_zone3': '', 'F_md_zone4': '10,10,20,20'})
        self.assertEqual((self.d / 'motion_zones.conf').read_text(encoding="utf-8"), 'MDZ1="0,0,50,25"\nMDZ2="10,10,20,20"\n')
        self.assertIn('Motion zones: 2', r.stdout)
        # tc100_rtsp reads motion_zones.conf while it runs: the detector is not touched
        self.assertFalse((self.d / 'md.calls').exists())
        info = json.loads(r.stdout.splitlines()[-1])
        self.assertEqual(info['zones'], ['0,0,50,25', '10,10,20,20'])
        self.assertEqual(info['enabled'], 1)
        self.assertEqual(info['detector'], {'grid': '32x24', 'ignored': 96, 'result': 'area'})
        # same zones again: nothing rewritten, detector left alone
        self.run_cgi_block({'F_md_zone_form': '1', 'F_md_zone1': '0,0,50,25', 'F_md_zone2': '10,10,20,20'})
        self.assertFalse((self.d / 'md.calls').exists())
        # all removed: the file goes
        self.run_cgi_block({'F_md_zone_form': '1'}, running=False)
        self.assertFalse((self.d / 'motion_zones.conf').exists())


class NetGuard(unittest.TestCase):
    """scripts/net-guard.sh: reboot after a long network loss, with backoff."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); d = self.d = Path(self.tmp.name)
        (d / 'boot.conf').write_text('NET_GUARD=1\nNET_GUARD_MIN=15\n')
        (d / 'route').write_text('Kernel IP routing table\n0.0.0.0 192.0.2.1 0.0.0.0 UG 0 0 0 wlan0\n')
        (d / 'ping').write_text('#!/bin/sh\necho "$@" >> %s/pings\n[ -f %s/net_ok ]\n' % (d, d)); (d / 'ping').chmod(0o755)
        for n in ('reboot', 'killwd'):
            (d / n).write_text('#!/bin/sh\necho %s >> %s/actions\n' % (n, d)); (d / n).chmod(0o755)
        (d / 'tracker.sh').write_text('echo "$@" >> %s/intents\n' % d)
        self.env = dict(os.environ, NG_BOOT_CONF=str(d / 'boot.conf'), NG_STATE=str(d / 'st'),
                        NG_PERSIST=str(d / 'persist'), NG_WR_RUN=str(d / 'wr'), NG_ROUTE_FILE=str(d / 'route'),
                        NG_PING=str(d / 'ping'), NG_REBOOT=str(d / 'reboot'), NG_KILLWD=str(d / 'killwd'),
                        NG_TRACKER=str(d / 'tracker.sh'), NG_FORCE_S='0', NG_RETRY_S='0')

    def tearDown(self):
        self.tmp.cleanup()

    def once(self, up):
        subprocess.run(['sh', str(ROOT / 'scripts/net-guard.sh'), 'once'], env=dict(self.env, NG_UPTIME=str(up)),
                       capture_output=True, timeout=10)
        time.sleep(0.1)

    def actions(self):
        p = self.d / 'actions'
        return p.read_text(encoding="utf-8").split() if p.exists() else []

    def test_reboot_only_after_the_limit_then_backoff_then_reset(self):
        self.once(100)                        # first failure: start counting
        self.once(100 + 14 * 60)
        self.assertEqual(self.actions(), [])
        self.once(100 + 15 * 60)
        self.assertEqual(sorted(self.actions()), ['killwd', 'reboot'])
        self.assertEqual((self.d / 'persist').read_text(encoding="utf-8").strip(), '1')
        self.assertIn('no network for 900 s', (self.d / 'intents').read_text(encoding="utf-8"))
        self.assertIn('192.0.2.1', (self.d / 'pings').read_text(encoding="utf-8"))
        # Next boot: the limit is now 30 min.
        shutil.rmtree(self.d / 'st'); (self.d / 'actions').unlink()
        self.once(60); self.once(60 + 29 * 60)
        self.assertEqual(self.actions(), [])
        self.once(60 + 30 * 60)
        self.assertIn('reboot', self.actions())
        self.assertEqual((self.d / 'persist').read_text(encoding="utf-8").strip(), '2')
        # Network back for 10 min: count cleared.
        shutil.rmtree(self.d / 'st'); (self.d / 'net_ok').write_text('')
        self.once(60); self.assertTrue((self.d / 'persist').exists())
        self.once(60 + 600); self.assertFalse((self.d / 'persist').exists())

    def test_soft_repairs_before_the_reboot(self):
        """Item 17 with NET_GUARD_REPROBE_MIN=8 (the steps before rc14): reassociation at 2 min, wifi-apply at 5, USB
        probe at 8, once each"""
        d = self.d
        (d / 'sys/class/net/wlan0').mkdir(parents=True)
        (d / 'boot.conf').write_text('NET_GUARD=1\nNET_GUARD_MIN=15\nNET_GUARD_SOFT=1\nNET_GUARD_REPROBE_MIN=8\n')
        (d / 'wpa_cli').write_text('#!/bin/sh\necho "wpa_cli $*" >> %s/soft\n' % d); (d / 'wpa_cli').chmod(0o755)
        (d / 'apply').write_text('echo apply >> %s/soft\n' % d)
        (d / 'recover').write_text('echo "recover $1" >> %s/soft\n' % d)
        self.env.update(NG_SYS=str(d / 'sys'), NG_WPA_CLI=str(d / 'wpa_cli'), NG_WIFI_APPLY=str(d / 'apply'),
                        NG_WIFI_RECOVER=str(d / 'recover'))
        soft = lambda: (d / 'soft').read_text(encoding="utf-8").splitlines() if (d / 'soft').exists() else []
        self.once(100); self.once(100 + 60)
        self.assertEqual(soft(), [])
        self.once(100 + 120); self.once(100 + 180)
        self.assertEqual(soft(), ['wpa_cli -i wlan0 reassociate'])
        self.once(100 + 300); self.once(100 + 360)
        self.assertEqual(soft()[1:], ['apply'])
        self.once(100 + 480); self.once(100 + 600)
        self.assertEqual(soft()[2:], ['recover reprobe'])
        self.assertEqual(self.actions(), [])
        self.once(100 + 900)
        self.assertIn('reboot', self.actions())                       # still the last resort
        # network back: the steps start again at the next outage; off by default
        (d / 'net_ok').write_text(''); self.once(2000); (d / 'net_ok').unlink(); (d / 'soft').unlink()
        self.once(3000); self.once(3000 + 130)
        self.assertEqual(soft(), ['wpa_cli -i wlan0 reassociate'])
        (d / 'boot.conf').write_text('NET_GUARD=1\nNET_GUARD_MIN=15\n'); (d / 'soft').unlink()
        self.once(3000 + 400)
        self.assertEqual(soft(), [])

    def _soft_setup(self, conf):
        d = self.d
        (d / 'sys/class/net/wlan0').mkdir(parents=True, exist_ok=True)
        (d / 'boot.conf').write_text('NET_GUARD=1\nNET_GUARD_MIN=15\nNET_GUARD_SOFT=1\n' + conf)
        (d / 'wpa_cli').write_text('#!/bin/sh\necho "wpa_cli $*" >> %s/soft\n' % d); (d / 'wpa_cli').chmod(0o755)
        (d / 'apply').write_text('echo apply >> %s/soft\n' % d)
        (d / 'recover').write_text('echo "recover $1" >> %s/soft\n' % d)
        self.env.update(NG_SYS=str(d / 'sys'), NG_WPA_CLI=str(d / 'wpa_cli'), NG_WIFI_APPLY=str(d / 'apply'),
                        NG_WIFI_RECOVER=str(d / 'recover'))
        return lambda: (d / 'soft').read_text(encoding="utf-8").splitlines() if (d / 'soft').exists() else []

    def test_soft_repairs_probe_at_5_min_by_default(self):
        """3.5.0-rc14 (owner, 2026-12-12): no NET_GUARD_REPROBE_MIN = the chip probed at 5 min (it applies the settings
        itself), no separate wifi-apply step; the reboot stays the last resort"""
        soft = self._soft_setup('')
        self.once(100); self.once(100 + 120); self.once(100 + 240)
        self.assertEqual(soft(), ['wpa_cli -i wlan0 reassociate'])
        self.once(100 + 300); self.once(100 + 360); self.once(100 + 480); self.once(100 + 600)
        self.assertEqual(soft(), ['wpa_cli -i wlan0 reassociate', 'recover reprobe'])
        self.assertEqual(self.actions(), [])
        self.once(100 + 900)
        self.assertIn('reboot', self.actions())

    def test_soft_repairs_probe_minute_bounds(self):
        """NET_GUARD_REPROBE_MIN out of range or not a number: 3-14, 5 when unreadable"""
        for conf, first in (('NET_GUARD_REPROBE_MIN=1\n', 180), ('NET_GUARD_REPROBE_MIN=x\n', 300),
                            ('NET_GUARD_REPROBE_MIN=99\n', 840)):
            with self.subTest(conf=conf):
                shutil.rmtree(self.d / 'st', ignore_errors=True)
                for f in ('soft', 'actions'):
                    (self.d / f).unlink(missing_ok=True)
                soft = self._soft_setup(conf)
                self.once(100); self.once(100 + 120); self.once(100 + first - 60)
                self.assertNotIn('recover reprobe', soft())
                self.once(100 + first)
                self.assertEqual(soft()[-1], 'recover reprobe')
                self.assertEqual(soft().count('recover reprobe'), 1)

    def test_reprobe_minute_in_boot_conf_dist(self):
        self.assertIn('NET_GUARD_REPROBE_MIN=5', (ROOT / 'config/boot.conf.dist').read_text(encoding="utf-8"))

    def _peers_setup(self, answers, tcp=(), dns=(), conf=''):
        """The gateway (192.0.2.1) is silent; only the addresses of `answers` answer a ping"""
        d = self.d
        hx = lambda ip: ''.join('%02X' % int(o) for o in reversed(ip.split('.')))
        rows = ['  sl  local_address rem_address   st tx_queue rx_queue']
        rows += ['   %d: %s:022A %s:BD54 %s 00000000:00000000 00:00000000 00000000     0        0' % (i, hx(l), hx(r), st)
                 for i, (l, r, st) in enumerate(tcp)]
        (d / 'tcp').write_text('\n'.join(rows) + '\n')
        (d / 'resolv').write_text(''.join('nameserver %s\n' % x for x in dns))
        (d / 'boot.conf').write_text('NET_GUARD=1\nNET_GUARD_MIN=15\n' + conf)
        (d / 'answers').write_text(''.join(x + '\n' for x in answers))
        (d / 'ping').write_text('#!/bin/sh\necho "$@" >> %s/pings\nfor a; do :; done\ngrep -qxF "$a" %s/answers\n' % (d, d))
        self.env.update(NG_PEERS_LIB=str(ROOT / 'scripts/link-peers.sh'), LP_TCP=str(d / 'tcp'), LP_RESOLV=str(d / 'resolv'))

    def _down(self):
        return (self.d / 'st/down_since').exists()

    def test_silent_gateway_but_a_connected_machine_answers(self):
        """3.5.1: the box drops pings, the recorder answers: no outage, no reboot, however long"""
        cam = '192.0.2.24'
        self._peers_setup(['192.0.2.61'], tcp=[('127.0.0.1', '127.0.0.1', '01'), (cam, '192.0.2.61', '01')])
        for m in range(0, 40, 3):
            self.once(100 + m * 60)
            self.assertFalse(self._down())
        self.assertEqual(self.actions(), [])

    def test_silent_gateway_dns_server_and_extra_address(self):
        self._peers_setup(['192.0.2.22'], dns=['192.0.2.1', '192.0.2.22'])
        self.once(100); self.assertFalse(self._down())
        self._peers_setup(['198.51.100.7'], conf='NET_GUARD_PING=198.51.100.7\n')
        self.once(200); self.assertFalse(self._down())

    def test_dead_network_still_reboots_with_connections_left_open(self):
        """an ESTABLISHED line is no proof: nobody answers = outage, reboot at the limit"""
        self._peers_setup([], tcp=[('192.0.2.24', '192.0.2.61', '01')], dns=['192.0.2.22'])
        self.once(100); self.assertTrue(self._down())
        self.once(100 + 15 * 60)
        self.assertIn('reboot', self.actions())

    def test_what_is_no_proof(self):
        """its own address, a closing connection, loopback, a bad line; and the switch NET_GUARD_PEERS=0"""
        cam = '192.0.2.24'
        self._peers_setup([cam, '192.0.2.61', '127.0.0.1'], dns=['127.0.0.1', 'fe80::1'],
                          tcp=[(cam, cam, '01'), (cam, '192.0.2.61', '06')])
        self.once(100); self.assertTrue(self._down())
        shutil.rmtree(self.d / 'st')
        self._peers_setup(['192.0.2.61'], tcp=[(cam, '192.0.2.61', '01')], conf='NET_GUARD_PEERS=0\n')
        self.once(100); self.assertTrue(self._down())

    def test_rescue_access_point_clients_are_no_proof(self):
        self._peers_setup(['192.0.2.61'], tcp=[('192.0.2.24', '192.0.2.61', '01')])
        (self.d / 'wr').mkdir(); (self.d / 'wr/hostapd.pid').write_text('%d\n' % os.getpid())
        self.once(100); self.assertTrue(self._down())

    def test_at_most_four_other_pings(self):
        self._peers_setup([], tcp=[('192.0.2.24', '192.0.2.%d' % n, '01') for n in range(60, 70)])
        self.once(100)
        pinged = [l for l in (self.d / 'pings').read_text(encoding='utf-8').splitlines() if not l.endswith(' 192.0.2.1')]
        self.assertEqual(len(pinged), 4)

    def test_wifi_rescue_uses_the_same_second_proof(self):
        src = (ROOT / 'scripts/wifi-rescue.sh').read_text(encoding='utf-8')
        body = src[src.index('wr_link_ok()'):src.index('_wr_channel()')]
        self.assertIn('link-peers.sh', body)
        self.assertLess(body.index('wr_ap_up && return 1'), body.index('lp_alive'))

    def test_limit_capped_at_two_hours(self):
        (self.d / 'persist').write_text('9\n')
        r = subprocess.run(['sh', str(ROOT / 'scripts/net-guard.sh'), 'status'], env=dict(self.env, NG_UPTIME='10'),
                           capture_output=True, text=True)
        self.assertIn('limit_s=7200', r.stdout)

    def test_short_outage_no_default_route_and_off_switch(self):
        self.once(100); (self.d / 'net_ok').write_text('')
        self.once(100 + 10 * 60); (self.d / 'net_ok').unlink()
        self.once(100 + 20 * 60); self.once(100 + 30 * 60)
        self.assertEqual(self.actions(), [])              # counting restarted at 20 min
        (self.d / 'route').write_text('')                 # no default route = failure
        self.once(100 + 36 * 60)
        self.assertIn('reboot', self.actions())
        (self.d / 'actions').unlink(); shutil.rmtree(self.d / 'st')
        (self.d / 'boot.conf').write_text('NET_GUARD=0\n')
        self.once(10); self.once(10 + 3 * 3600)
        self.assertEqual(self.actions(), [])

    def test_never_while_rescue_access_point_is_up(self):
        (self.d / 'wr').mkdir()
        sleeper = subprocess.Popen(['sleep', '30'])
        try:
            (self.d / 'wr/hostapd.pid').write_text(str(sleeper.pid))
            self.once(100); self.once(100 + 3600)
            self.assertEqual(self.actions(), [])
        finally:
            sleeper.kill(); sleeper.wait()

    def test_web_guard_loop_calls_net_guard(self):
        wg = (ROOT / 'scripts/web-guard.sh').read_text(encoding="utf-8")
        self.assertIn('net-guard.sh}" once', wg)
        self.assertIn('scripts/web-guard.sh', (ROOT / 'v3/autorun-linux66.sh').read_text(encoding="utf-8"))
        self.assertIn('NET_GUARD=1', (ROOT / 'config/boot.conf.dist').read_text(encoding="utf-8"))


class CameraLogFindings(unittest.TestCase):
    """2026-10-16: what two cameras' logs showed (docs/known-issues.md)."""

    def tz(self, text):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / 'timezone.conf'; f.write_text(text)
            sh = ['busybox', 'ash'] if shutil.which('busybox') else ['sh']
            r = subprocess.run(sh + ['-c', '. %s; printf %%s "$TZ"' % (ROOT / 'scripts/update_timezone.sh')],
                               env=dict(os.environ, TIME_ZONE_CONFIG_FILE=str(f)), capture_output=True, text=True)
            return r.stdout


    @unittest.skipUnless(shutil.which('node'), 'node')
    def test_logs_page_tells_vendor_chatter_from_faults(self):
        src = (ROOT / 'www/logs.html').read_text(encoding="utf-8")
        js = ("const src=require('fs').readFileSync(process.argv[1],'utf8');"
              "const a=src.indexOf('  var severityMeta'),b=src.indexOf('  var state = {');"
              "const c=src.indexOf('  function detectSeverity'),d=src.indexOf('  function extractTimeInfo');"
              "eval(src.slice(a,b)+src.slice(c,d));"
              "for (const l of JSON.parse(process.argv[2])) console.log(detectSeverity(l));")
        lines = ['Oct 16 18:35:10 anyka kern.err kernel: reg0x40, read:0x89',
                 'Oct 16 18:35:12 anyka user.emerg syslog:  group_type=1, index=589, ts=37040, enc_ts=36812',
                 'Oct 16 18:35:10 anyka user.err syslog:  [ak_cmd_register_module:741] no server was register, can not register module',
                 'Oct 16 18:45:25 IPCAMERA1 user.emerg syslog:  [wait_move_stable:193] not stable',
                 'Jan  1 00:00:15 anyka kern.warn kernel: RTW: module init start',
                 'Oct 16 11:56:44 cam kern.err kernel: mmcblk0: timed out sending r/w cmd command, card status 0x400e00',
                 'Oct 16 11:56:44 cam kern.warn kernel: mmc0: data(write) req failed (CMD25): -110, retrying(1)...',
                 'Oct 16 12:00:00 cam user.notice tc100: started']
        r = subprocess.run(['node', '-e', js, str(ROOT / 'www/logs.html'), json.dumps(lines)], capture_output=True, text=True)
        self.assertEqual(r.stdout.split(), ['known'] * 5 + ['error', 'warning', 'notice'], r.stderr)


class ForkLightLoops(unittest.TestCase):
    """The loops that run all day start (almost) no process: 525 -> 85 forks/min measured on a test camera."""

    def body(self, rel, name):
        src = (ROOT / rel).read_text(encoding="utf-8")
        i = src.index(name + '()\n{'); j = src.index('\n}\n', i)
        return src[i:j]

    def test_sound_detection_loop(self):
        loop = self.body('controlscripts/sound-detection', 'run_daemon')
        tail = loop[loop.index('while :; do'):]
        self.assertNotRegex(tail.split('publish_sound_event')[0], r'\$\((?!\()')   # no command substitution
        self.assertIn('sd_wait "$interval"', loop)
        self.assertNotIn('sleep', tail)
        self.assertIn('-nt "$SD_STAMP"', self.body('controlscripts/sound-detection', 'load_config'))

    def test_waits_fall_back_to_sleep(self):
        for rel, name, var in (('controlscripts/sound-detection', 'sd_wait', 'SD_FIFO'),
                               ('scripts/mqtt.d/daemon.sh', 'mqtt_wait', 'MQTT_WAIT_FIFO')):
            with tempfile.TemporaryDirectory() as d:
                code = '%s=%s/fifo\n%s\n}\n%s 1\n' % (var, d, self.body(rel, name), name)
                t0 = time.time()
                subprocess.run(['sh', '-c', code], check=True, timeout=10)
                self.assertGreaterEqual(time.time() - t0, 0.9, rel)   # dash has no read -t: sleep

    def test_mqtt_spool_skipped_when_unchanged(self):
        drain = self.body('scripts/mqtt.d/daemon.sh', 'drain_command_spool')
        self.assertIn('[ "$_dc_mark" -nt "$_dc_file" ] && return 0', drain)
        self.assertLess(drain.index('-nt "$_dc_file"'), drain.index('wc -c'))


class ResetButton(unittest.TestCase):
    """scripts/button-watch.sh fed with struct input_event records through a FIFO."""

    def run_events(self, holds, storage='flash', cmd=None):
        import struct
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            data = b''
            t = 100
            for h in holds:
                data += struct.pack('<IIHHi', t, 0, 1, 11, 1) + struct.pack('<IIHHi', t, 0, 0, 0, 0)
                data += struct.pack('<IIHHi', t + h, 0, 1, 11, 0)
                t += h + 50
            os.mkfifo(d / 'ev')
            (d / 'storage').write_text(storage + '\n')
            for name, line in (('fc.sh', 'echo "fc $*"'), ('reboot', 'echo reboot')):
                (d / name).write_text('#!/bin/sh\n%s >> "%s/calls"\n' % (line, d)); (d / name).chmod(0o755)
            env = dict(os.environ, BUTTON_DEV=str(d / 'ev'), BUTTON_FLASH_CODE=str(d / 'fc.sh'),
                       BUTTON_REBOOT_CMD=str(d / 'reboot'), TC100_STORAGE_FILE=str(d / 'storage'))
            p = subprocess.Popen(cmd or ['sh', str(ROOT / 'scripts/button-watch.sh')], env=env)
            with open(d / 'ev', 'wb') as w:
                w.write(data); w.flush(); time.sleep(1.5)
            p.wait(timeout=10)
            return (d / 'calls').read_text(encoding="utf-8").split('\n')[:-1] if (d / 'calls').exists() else []

    def test_hold_durations(self):
        self.assertEqual(self.run_events([3]), [])
        self.assertEqual(self.run_events([9]), ['reboot'])
        self.assertEqual(self.run_events([21]), ['fc clear', 'reboot'])
        self.assertEqual(self.run_events([21], storage='sd'), ['reboot'])


class WifiTxt(unittest.TestCase):
    """scripts/wifi-txt.sh: Wi-Fi settings from wifi.txt on the SD card."""

    def apply(self, d, text, anyka=None):
        (d / 'sd').mkdir(exist_ok=True)
        (d / 'sd' / 'wifi.txt').write_bytes(text.encode())
        args = ['sh', str(ROOT / 'scripts/wifi-txt.sh'), 'apply', str(d / 'sd' / 'wifi.txt'), str(d / 'wpa.conf')]
        if anyka:
            (d / 'anyka.ini').write_text(anyka); args.append(str(d / 'anyka.ini'))
        return subprocess.run(args, capture_output=True, text=True).returncode

    def test_applies_keeps_fallbacks_and_removes_the_password(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            rc = self.apply(d, 'SSID=Phone Hotspot\r\nPASSWORD="new secret 1"\r\n',
                            '[wireless]\nssid = Home\npassword = homepass99\n[ethernet]\nssid = x\n')
            self.assertEqual(rc, 0)
            conf = (d / 'wpa.conf').read_text(encoding="utf-8")
            self.assertIn('ssid="Phone Hotspot"\n\tscan_ssid=1\n\tkey_mgmt=WPA-PSK\n\tpsk="new secret 1"\n\tpriority=2', conf)
            self.assertIn('ssid="Home"\n\tscan_ssid=1\n\tkey_mgmt=WPA-PSK\n\tpsk="homepass99"\n\tpriority=1', conf)
            self.assertNotIn('ssid="x"', conf)
            self.assertEqual(oct((d / 'wpa.conf').stat().st_mode & 0o777), '0o600')
            self.assertFalse((d / 'sd' / 'wifi.txt').exists())
            self.assertNotIn('new secret', (d / 'sd' / 'wifi-applied.txt').read_text(encoding="utf-8"))
            # a second file keeps the earlier networks as fallbacks, one block per SSID (Home: the old password too)
            self.assertEqual(self.apply(d, 'SSID=Home\nPASSWORD=changed99\n'), 0)
            conf = (d / 'wpa.conf').read_text(encoding="utf-8")
            self.assertEqual(conf.count('ssid="Home"'), 2)
            self.assertIn('psk="changed99"\n\tpriority=2', conf)
            self.assertIn('psk="homepass99"\n\tpriority=1', conf)
            self.assertIn('ssid="Phone Hotspot"\n\tscan_ssid=1\n\tkey_mgmt=WPA-PSK\n\tpsk="new secret 1"\n\tpriority=1', conf)

    def test_same_ssid_with_a_mistyped_password_keeps_the_working_one(self):
        """Re-saving the SSID in use with a wrong password must not delete the only working credentials."""
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            self.assertEqual(self.apply(d, 'SSID=Home\nPASSWORD=goodpass1\n'), 0)
            self.assertEqual(self.apply(d, 'SSID=Home\nPASSWORD=typo9999\n'), 0)
            conf = (d / 'wpa.conf').read_text(encoding="utf-8")
            self.assertIn('psk="typo9999"\n\tpriority=2', conf)
            self.assertIn('psk="goodpass1"\n\tpriority=1', conf)
            self.assertEqual(conf.count('ssid="Home"'), 2)
            # saved again and again with the typo: still one fallback for the SSID, the working password (no pile-up,
            # and the typo is not repeated as a fallback of itself)
            for _ in range(3):
                self.assertEqual(self.apply(d, 'SSID=Home\nPASSWORD=typo9999\n'), 0)
            conf = (d / 'wpa.conf').read_text(encoding="utf-8")
            self.assertEqual(conf.count('ssid="Home"'), 2)
            self.assertIn('psk="typo9999"\n\tpriority=2', conf)
            self.assertIn('psk="goodpass1"\n\tpriority=1', conf)
            # the right password saved again: the typo is the fallback, the good one is not repeated
            self.assertEqual(self.apply(d, 'SSID=Home\nPASSWORD=goodpass1\n'), 0)
            conf = (d / 'wpa.conf').read_text(encoding="utf-8")
            self.assertEqual(conf.count('ssid="Home"'), 2)
            self.assertIn('psk="goodpass1"\n\tpriority=2', conf)
            self.assertIn('psk="typo9999"\n\tpriority=1', conf)

    def test_same_ssid_same_password_is_not_kept_twice(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            self.assertEqual(self.apply(d, 'SSID=Home\nPASSWORD=goodpass1\n'), 0)
            self.assertEqual(self.apply(d, 'SSID=Home\nPASSWORD=goodpass1\n'), 0)
            conf = (d / 'wpa.conf').read_text(encoding="utf-8")
            self.assertEqual(conf.count('network={'), 1)
            self.assertNotIn('priority=1', conf)

    def test_quote_or_backslash_in_wifi_txt_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / 'wpa.conf').write_text('old\n')
            self.assertEqual(self.apply(d, 'SSID=Home\nPASSWORD=ab"cdefgh\n'), 2)
            self.assertIn('no " or \\', (d / 'sd' / 'wifi-invalid.txt').read_text(encoding="utf-8"))
            self.assertEqual((d / 'wpa.conf').read_text(encoding="utf-8"), 'old\n')

    def test_invalid_file_is_set_aside_and_conf_untouched(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / 'wpa.conf').write_text('old\n')
            self.assertEqual(self.apply(d, 'SSID=x\nPASSWORD=short\n'), 2)
            self.assertEqual((d / 'wpa.conf').read_text(encoding="utf-8"), 'old\n')
            self.assertIn('8-63', (d / 'sd' / 'wifi-invalid.txt').read_text(encoding="utf-8"))
            self.assertFalse((d / 'sd' / 'wifi.txt').exists())
            self.assertEqual(self.apply(d, 'SSID=Open net\n'), 0)
            self.assertIn('key_mgmt=NONE', (d / 'wpa.conf').read_text(encoding="utf-8"))

    def test_untouched_template_is_ignored_silently(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / 'sd').mkdir()
            tpl = (ROOT / 'v3/install/wifi.txt.dist').read_text(encoding='utf-8')
            wtxt = d / 'sd' / 'wifi.txt'
            wtxt.write_text(tpl, encoding='utf-8')
            r = subprocess.run(
                ['sh', str(ROOT / 'scripts/wifi-txt.sh'), 'apply', str(wtxt), str(d / 'wpa.conf')],
                capture_output=True, text=True,
            )
            self.assertEqual(r.returncode, 1)
            self.assertEqual(r.stdout, '')
            self.assertEqual(r.stderr, '')
            self.assertTrue(wtxt.exists())
            self.assertFalse((d / 'sd' / 'wifi-invalid.txt').exists())
            self.assertFalse((d / 'wpa.conf').exists())
            # Password without SSID must still be flagged as invalid
            self.assertEqual(self.apply(d, 'SSID=\nPASSWORD=secret123\n'), 2)
            self.assertTrue((d / 'sd' / 'wifi-invalid.txt').exists())
            # Filling in the template applies cleanly and removes wifi.txt
            filled = tpl.replace('SSID=\n', 'SSID=MyCam\n').replace('PASSWORD=\n', 'PASSWORD=secret123\n')
            self.assertEqual(self.apply(d, filled), 0)
            self.assertIn('ssid="MyCam"', (d / 'wpa.conf').read_text(encoding="utf-8"))
            self.assertFalse(wtxt.exists())
            self.assertTrue((d / 'sd' / 'wifi-applied.txt').exists())


class FrigateLiveAndSyslog(unittest.TestCase):
    """Settings: Frigate live link and remote syslog host, both written to sourced/parsed config."""

    def test_syslog_host_is_validated(self):
        text = action_cgi_text()
        block = action_arm('set_syslog_config')
        self.assertIn('*[!A-Za-z0-9.:-]*)', block)
        self.assertLess(block.index('syslog_err'), block.index('rewrite_config'))

    def test_frigate_live_link_in_statusline(self):
        state = state_text('www/cgi-bin/state.cgi')
        self.assertIn('\\"frigate_live\\":\\"$frigate_live\\"', state)
        action = action_cgi_text()
        self.assertIn('/mnt/config/frigate_live.conf', action)
        self.assertIn('id="live_frigate"', (ROOT / 'www/index.html').read_text(encoding="utf-8"))


class NetworkAccessFilter(unittest.TestCase):
    """LAN-only access: src/netacl (accept/bind filter) and its shell side."""

    def test_filter_of_the_programs_own_loader(self):
        # libnetacl.so is a uClibc library, libnetacl-musl.so a musl one (2026-11-07: the busybox telnetd/ftpd of the 3.0
        # base system are musl programs): each program gets the one of its loader, a program of neither gets none.
        with tempfile.TemporaryDirectory() as d:
            lib = Path(d) / 'libnetacl.so'; lib.write_text('')
            mlib = Path(d) / 'libnetacl-musl.so'; mlib.write_text('')
            for name, head, want in (('uc', '\x7fELF /lib/ld-uClibc.so.0', lib.as_posix()),
                                     ('mu', '\x7fELF /lib/ld-musl-arm.so.1', mlib.as_posix()), ('st', '\x7fELF static', '')):
                prog = Path(d) / name
                prog.write_text('#!/bin/sh\n# %s\necho "preload=$LD_PRELOAD"\n' % head); prog.chmod(0o755)
                code = (function('scripts/common_functions.sh', 'netacl_exec') +
                        '\nnetacl_lib() { if [ "$1" = musl ]; then printf %%s %s; else printf %%s %s; fi; }'
                        '\nnetacl_allow_list() { printf 10.0.0.0/8; }\nnetacl_exec t %s'
                        % (shlex.quote(str(mlib)), shlex.quote(str(lib)), shlex.quote(str(prog))))
                self.assertEqual(run(code).stdout.decode().strip(), 'preload=' + want, name)

    def test_ssh_is_started_through_the_filter(self):
        # 2026-11-16: dropbear (a dynamic musl program) gets libnetacl-musl.so preloaded on its own command line, never
        # on start-stop-daemon (the library removes LD_PRELOAD from the environment it loaded in); no library, no
        # scripts: unfiltered start, never no ssh
        ssh = (ROOT / 'controlscripts/ssh-server').read_text(encoding='utf-8')
        s50 = (ROOT / 'v3/S50dropbear-linux66').read_text(encoding='utf-8')
        self.assertIn('netacl_exec ssh "$DB" $DROPBEAR_ARGS -R -P "$PIDFILE"', ssh)
        self.assertNotIn('start-stop-daemon -S', ssh)
        self.assertIn('netacl_exec ssh "$DB" $DROPBEAR_ARGS -P /var/run/dropbear.pid', s50)
        self.assertIn('unfiltered', s50)
        self.assertIn('/mnt/sd/scripts/common_functions.sh', s50)        # SD mode: /mnt is not the stack yet
        self.assertIn('NETACL_LIBDIR=/mnt/sd/lib', s50)
        self.assertIn('NETACL_CONF', (ROOT / 'scripts/common_functions.sh').read_text(encoding='utf-8'))
        self.assertIn('ld-musl-arm', (ROOT / 'v3/build-stack.sh').read_text(encoding='utf-8'))
        self.assertIn('start-stop-daemon -S', s50)           # the fallback keeps ssh alive
        cf = (ROOT / 'scripts/common_functions.sh').read_text(encoding='utf-8')
        self.assertIn('WITHOUT the LAN filter', cf)
        self.assertNotIn('Not ssh', cf)
        self.assertNotIn('ssh (dropbear) is not filtered', (ROOT / 'config/boot.conf.dist').read_text(encoding='utf-8'))

    @unittest.skipUnless(shutil.which('gcc'), 'gcc')
    def test_filter_refuses_outside_the_list_and_never_locks_out(self):
        import socket
        with tempfile.TemporaryDirectory() as d:
            lib = Path(d) / 'netacl.so'
            subprocess.run(['gcc', '-shared', '-fPIC', '-Wall', '-Wextra', '-Werror', '-o', str(lib),
                            str(ROOT / 'src/netacl/netacl.c'), '-ldl'], check=True)
            srv = Path(d) / 'srv.py'
            srv.write_text(
                'import socket, sys, os\n'
                's = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)\n'
                's.bind(("0.0.0.0", 0)); s.listen(4); print(s.getsockname()[1], int("LD_PRELOAD" in os.environ), flush=True)\n'
                'b = socket.socket(); b.bind(("0.0.0.0", int(sys.argv[1]))); print(b.getsockname()[0], flush=True)\n'
                'while True:\n'
                '    try: c, a = s.accept(); break\n'
                '    except ConnectionAbortedError: pass\n'
                'print("accepted", a[0], flush=True)\n')
            try:
                me = socket.gethostbyname(socket.gethostname())
            except OSError:
                me = ''
            if not me or me.startswith('127.'):
                probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                try:
                    probe.connect(('192.0.2.1', 9)); me = probe.getsockname()[0]
                except OSError:
                    self.skipTest('no non-loopback address')
                finally:
                    probe.close()
            def run(allow, local_ports=''):
                free = socket.socket(); free.bind(('127.0.0.1', 0)); lp = free.getsockname()[1]; free.close()
                env = dict(os.environ, LD_PRELOAD=str(lib), TC100_NET_ALLOW=allow,
                           TC100_NET_LOCAL_PORTS=local_ports.replace('PORT', str(lp)), TC100_NET_STATUS=str(Path(d) / 'st'))
                pr = subprocess.Popen([sys.executable, str(srv), str(lp)], env=env, stdout=subprocess.PIPE, text=True)
                port, preload = pr.stdout.readline().split()
                bound = pr.stdout.readline().strip()
                for host in (me, '127.0.0.1'):
                    try:
                        socket.create_connection((host, int(port)), timeout=2).close()
                    except OSError:
                        pass
                out = pr.stdout.readline().strip()
                pr.kill(); pr.wait(); pr.stdout.close()
                return out, preload, bound
            self.assertEqual(run('')[0], 'accepted ' + me)                  # no list: no filter
            self.assertEqual(run('not-a-network')[0], 'accepted ' + me)     # unreadable list: no filter
            self.assertEqual(run(me + '/32')[0], 'accepted ' + me)
            out, preload, _ = run('203.0.113.0/24')                         # outside: refused, loopback still in
            self.assertEqual(out, 'accepted 127.0.0.1')
            self.assertEqual(preload, '0')                                  # not passed on to children
            self.assertIn('refused=1 last=' + me, (Path(d) / 'st').read_text(encoding="utf-8"))
            self.assertEqual(run('', 'PORT')[2], '127.0.0.1')               # local-only port
            self.assertEqual(run('', '1')[2], '0.0.0.0')

    def test_allow_list_from_boot_conf(self):
        with tempfile.TemporaryDirectory() as d:
            conf = Path(d) / 'boot.conf'
            code = function('scripts/common_functions.sh', 'read_kv_config_value') + '\n'
            code += function('scripts/common_functions.sh', 'netacl_allow_list').replace('/mnt/config/boot.conf', str(conf)) + '\n'
            code += 'NETACL_PRIVATE="10.0.0.0/8 192.168.0.0/16"\nnetacl_allow_list'
            conf.write_text('X=1\n')
            self.assertEqual(run(code).stdout, b'10.0.0.0/8 192.168.0.0/16')    # on by default
            conf.write_text('NET_LAN_ONLY=0\n')
            self.assertEqual(run(code).stdout, b'')
            conf.write_text('NET_LAN_ONLY=1\nNET_ALLOW_EXTRA="203.0.113.7/32 198.51.100.0/24"\n')
            self.assertEqual(run(code).stdout, b'10.0.0.0/8 192.168.0.0/16 203.0.113.7/32 198.51.100.0/24')


    def test_autoclose_stops_the_service(self):
        with tempfile.TemporaryDirectory() as d:
            conf = Path(d) / 'boot.conf'; conf.write_text('REMOTE_SHELL_TIMEOUT_MIN=0\n')
            code = function('scripts/common_functions.sh', 'read_kv_config_value') + '\n'
            code += function('scripts/common_functions.sh', 'service_autoclose').replace('/mnt/config/boot.conf', str(conf)).replace('/var/run/', d + '/') + '\n'
            code += 'service_autoclose x; ls ' + d
            self.assertNotIn(b'x.autoclose', run(code).stdout)                 # 0 = never
            conf.write_text('REMOTE_SHELL_TIMEOUT_MIN=15\n')
            code2 = code.replace('ls ' + d, 'cat ' + d + '/x.autoclose; kill $(cat ' + d + '/x.autoclose)')
            self.assertRegex(run(code2).stdout, rb'^\d+')


class SdWear(unittest.TestCase):
    """Routine logs stay in RAM; the SD card only gets rare, useful writes."""

    def tracker(self, d, *args):
        env = dict(os.environ, REBOOT_TRACKER_DIR=str(Path(d) / 'sd'),
                   REBOOT_TRACKER_MARK=str(Path(d) / 'ram' / 'important.last'),
                   REBOOT_TRACKER_SYSLOG='%s %s' % (Path(d) / 'messages.0', Path(d) / 'messages'))
        return subprocess.run(['/bin/sh', str(ROOT / 'scripts/reboot-tracker.sh')] + list(args),
                              capture_output=True, timeout=8, env=env)

    def test_only_new_critical_lines_reach_the_card(self):
        with tempfile.TemporaryDirectory() as d:
            msgs = Path(d) / 'messages'
            noise = 'Oct 13 18:00:0%d anyka kern.info kernel: akotg_usbhc_hub_status_data\n'
            msgs.write_text(noise % 1 +
                            'Jan  1 00:00:04 anyka kern.info kernel:  mmcblk0: p1\n' +
                            'Oct 13 18:00:02 anyka kern.err kernel: FAT-fs (mmcblk0p1): error\n' +
                            noise % 3)
            self.tracker(d, 'flush')
            imp = Path(d) / 'sd' / 'important.log'
            self.assertEqual(imp.read_text(encoding="utf-8").count('\n'), 1)
            self.assertIn('FAT-fs', imp.read_text(encoding="utf-8"))
            before = imp.stat().st_mtime_ns
            self.tracker(d, 'flush')                      # nothing new: no write
            self.assertEqual(imp.stat().st_mtime_ns, before)
            with msgs.open('a') as f:
                f.write('Oct 13 18:05:00 anyka user.err tc100-event: rtsp: GOP stall\n')
            self.tracker(d, 'flush')
            self.assertEqual(imp.read_text(encoding="utf-8").count('\n'), 2)
            self.assertNotIn('usbhc', imp.read_text(encoding="utf-8"))
            # Marker rotated out of the RAM log (or a new boot): all matches are new.
            msgs.write_text('Oct 13 19:00:00 anyka kern.err kernel: Out of memory: Killed process 808\n')
            self.tracker(d, 'flush')
            self.assertEqual(imp.read_text(encoding="utf-8").count('\n'), 3)

    def test_heartbeat_is_rewritten_in_place_and_read_back(self):
        with tempfile.TemporaryDirectory() as d:
            self.tracker(d, 'heartbeat')
            hb = Path(d) / 'sd' / '.heartbeat'
            self.assertEqual(hb.stat().st_size, 64)
            ino = hb.stat().st_ino
            self.tracker(d, 'heartbeat')
            self.assertEqual((hb.stat().st_size, hb.stat().st_ino), (64, ino))
            env = dict(os.environ, REBOOT_TRACKER_DIR=str(Path(d) / 'sd'),
                       REBOOT_TRACKER_LAST=str(Path(d) / 'last'))
            subprocess.run(['/bin/sh', str(ROOT / 'scripts/reboot-tracker.sh'), 'boot'], env=env, timeout=8)
            line = (Path(d) / 'last').read_text(encoding="utf-8")
            self.assertRegex(line, r'MemAvailable [0-9]+ kB\n$')       # padding trimmed

    def test_boot_line_names_a_failing_sd_card(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / 'sdh').write_text('state=errors\nerrors=42\n')
            env = dict(os.environ, REBOOT_TRACKER_DIR=str(Path(d) / 'sd'), SDH_OUT=str(Path(d) / 'sdh'),
                       REBOOT_TRACKER_LAST=str(Path(d) / 'last'))
            subprocess.run(['/bin/sh', str(ROOT / 'scripts/reboot-tracker.sh'), 'heartbeat'], env=env, timeout=8)
            subprocess.run(['/bin/sh', str(ROOT / 'scripts/reboot-tracker.sh'), 'boot'], env=env, timeout=8)
            self.assertIn('SD card errors (42 kernel errors): likely cause', (Path(d) / 'last').read_text(encoding="utf-8"))


    def test_stability_samples_are_batched(self):
        with tempfile.TemporaryDirectory() as d:
            sd, ram = Path(d) / 'stability.csv', Path(d) / 'pending'
            code = ('STABILITY_FILE=%s; STABILITY_PENDING=%s; STABILITY_MAX_SAMPLES=576\n'
                    % (shlex.quote(str(sd)), shlex.quote(str(ram))) +
                    function('scripts/health-snapshot.sh', 'stability_flush') +
                    '\nfor i in 1 2 3; do echo "$i,0,0,0,0" >> "$STABILITY_PENDING"; done\n'
                    'stability_flush')
            self.assertEqual(run(code).returncode, 0)
            self.assertEqual(sd.read_text(encoding="utf-8").count('\n'), 4)        # header + 3
            self.assertEqual(ram.read_text(encoding="utf-8"), '')


class MqttFastPath(unittest.TestCase):
    """Publishes reuse the persistent listener connection when it is up."""

    def run_pub(self, d, topic, payload, retain='0', session=True, connack=b'\x20\x02\x00\x00'):
        raw = Path(d) / 'stream.bin'
        fifo = Path(str(raw) + '.input')
        if session:
            os.mkfifo(fifo)
            (Path(str(raw) + '.session')).write_text('3\n')
            (Path(str(raw) + '.ready')).write_text('3\n')
            (Path(str(raw) + '.3')).write_bytes(connack + b'\x90\x03\x00\x01\x00')
        code = '\n'.join(function(MQTT, n) for n in
                         ('_mqtt_str', '_mqtt_varint', '_mqtt_publish_packet', '_mqtt_publish_session'))
        code += ('\nMQTT_STREAM_RAW=%s; MQTT_FASTPATH_MAX_BYTES=4000\n' % shlex.quote(str(raw)) +
                 ('exec 3<>%s\n' % shlex.quote(str(fifo)) if session else '') +
                 '_mqtt_publish_session %s %s %s; echo "rc=$?" >&2\n'
                 % (shlex.quote(topic), shlex.quote(payload), retain) +
                 ('timeout 1 cat <&3\n' if session else ''))
        return run(code, timeout=10)

    def test_publish_goes_through_the_session_fifo(self):
        with tempfile.TemporaryDirectory() as d:
            r = self.run_pub(d, 'tc100/cam/event', '{"type":"sound","level_db":-27}', '1')
            self.assertIn(b'rc=0', r.stderr)
            pk = packets(r.stdout)
            self.assertEqual(len(pk), 1)
            hdr, body = pk[0]
            self.assertEqual(hdr, 0x31)                       # PUBLISH, retained
            tl = int.from_bytes(body[:2], 'big')
            self.assertEqual(body[2:2 + tl], b'tc100/cam/event')
            self.assertEqual(body[2 + tl:], b'{"type":"sound","level_db":-27}')
            self.assertEqual((Path(d) / 'stream.bin.connack').read_text(encoding="utf-8"), '3\n')

    def test_falls_back_without_a_live_accepted_session(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIn(b'rc=1', self.run_pub(d, 't', 'p', session=False).stderr)
        with tempfile.TemporaryDirectory() as d:                 # broker refused
            r = self.run_pub(d, 't', 'p', connack=b'\x20\x02\x00\x05')
            self.assertIn(b'rc=1', r.stderr)
            self.assertEqual(r.stdout, b'')
        with tempfile.TemporaryDirectory() as d:                 # too big for one atomic write
            r = self.run_pub(d, 't', 'x' * 5000)
            self.assertIn(b'rc=1', r.stderr)
            self.assertEqual(r.stdout, b'')

    def test_no_publish_before_the_handshake_is_written(self):
        with tempfile.TemporaryDirectory() as d:
            raw = Path(d) / 'stream.bin'
            os.mkfifo(str(raw) + '.input')
            Path(str(raw) + '.session').write_text('4\n')
            Path(str(raw) + '.ready').write_text('3\n')            # previous session
            Path(str(raw) + '.4').write_bytes(b'\x20\x02\x00\x00')
            code = '\n'.join(function(MQTT, n) for n in
                             ('_mqtt_str', '_mqtt_varint', '_mqtt_publish_packet', '_mqtt_publish_session'))
            code += '\nMQTT_STREAM_RAW=%s; MQTT_FASTPATH_MAX_BYTES=4000\n_mqtt_publish_session t p 0; echo rc=$?' % shlex.quote(str(raw))
            self.assertIn(b'rc=1', run(code).stdout)
        w = function(MQTT, 'mqtt_listener_packets')
        self.assertLess(w.index('.ready"'), w.index('_ml_pings=0'))
        self.assertLess(w.rindex('rm -f "${MQTT_STREAM_RAW}.ready"'), w.rindex("printf '\\xe0\\x00'"))

    def test_publish_raw_tries_the_session_first(self):
        fn = function(MQTT, 'mqtt_publish_raw')
        self.assertLess(fn.index('_mqtt_publish_session'), fn.index('nc -w 4'))


if __name__ == '__main__':
    unittest.main()
