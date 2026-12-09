"""[wireguard] scripts/wireguard.sh (rc7): the settings check, the atomic 0600 writes, the camera key, "Add a phone"
(keys made on the camera, the phone's .conf printed once and its private key not kept), the info JSON (never a private
key), start when off / without WireGuard in the kernel, and the wiring (service switch, secret file, netacl, action
commands). Run in busybox ash when installed (the camera's shell) with the host build of src/wgctl and a fake `ip`.
"""
import base64
import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SH = ['busybox', 'ash'] if shutil.which('busybox') else ['/bin/sh']
SCRIPT = (ROOT / 'scripts/wireguard.sh').as_posix()
WGCTL = None

FAKE_IP = '#!/bin/sh\necho "$*" >> "$(dirname "$0")/ip.log"\n' \
          'case "$*" in "-4 addr show wlan0") echo "    inet 192.168.77.24/24 brd 192.168.77.255 scope global wlan0" ;; esac\n'


def setUpModule():
    global WGCTL
    d = tempfile.mkdtemp()
    WGCTL = os.path.join(d, 'wgctl')
    subprocess.run(['cc', '-O1', '-std=gnu11', '-o', WGCTL, str(ROOT / 'src/wgctl/wgctl.c'),
                    str(ROOT / 'src/sigcheck/monocypher.c')], check=True)


def key_ok(k):
    try:
        return len(base64.b64decode(k, validate=True)) == 32
    except Exception:
        return False


class Base(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.d = Path(self.t.name)
        self.conf = self.d / 'wireguard.conf'
        shutil.copy(ROOT / 'config/wireguard.conf.dist', self.conf)
        (self.d / 'ip').write_text(FAKE_IP)
        (self.d / 'ip').chmod(0o755)

    def tearDown(self):
        self.t.cleanup()

    def wg(self, *args, conf=None):
        env = dict(os.environ, WG_CONF=str(conf or self.conf), WG_DIST=str(ROOT / 'config/wireguard.conf.dist'),
                   WGCTL=WGCTL, WG_IP=str(self.d / 'ip'), WG_PIDFILE=str(self.d / 'wait.pid'))
        return subprocess.run(SH + [SCRIPT, *args], capture_output=True, text=True, timeout=60, env=env)

    def kv(self):
        out = {}
        for line in self.conf.read_text().splitlines():
            if '=' in line and not line.startswith('#'):
                k, v = line.split('=', 1)
                out[k] = v
        return out


class Check(Base):
    def test_dist_is_valid_and_off(self):
        r = self.wg('check', str(self.conf))
        self.assertEqual((r.returncode, r.stdout.strip()), (0, 'ok'), r.stderr)
        self.assertNotEqual(self.wg('enabled').returncode, 0)

    def test_refusals(self):
        cases = {'WG_ADDRESS=10.99.0.2': 'WG_ADDRESS', 'WG_ADDRESS=300.1.1.1/24': 'WG_ADDRESS',
                 'WG_ADDRESS=10.0.0.1/4': 'WG_ADDRESS', 'WG_MTU=9000': 'WG_MTU', 'WG_ENABLE=yes': 'WG_ENABLE',
                 'WG_PUBLIC_HOST=a;reboot': 'WG_PUBLIC_HOST', 'WG_PEER1_NAME=$(reboot)': 'WG_PEER1_NAME',
                 'WG_PEER1_ENDPOINT=h`id`:1': 'WG_PEER1_ENDPOINT', 'WG_PEER1_ALLOWED=10.0.0.0/33': 'WG_PEER1_ALLOWED'}
        base = self.conf.read_text()
        for line, why in cases.items():
            p = self.d / 'bad.conf'
            p.write_text(base + line + '\n')
            r = self.wg('check', str(p))
            self.assertEqual((r.returncode, r.stdout.strip()), (1, why), line)

    def test_bad_key_refused_by_the_helper(self):
        p = self.d / 'bad.conf'
        p.write_text(self.conf.read_text() + 'WG_PEER1_PUBKEY=notakey\n')
        r = self.wg('check', str(p))
        self.assertEqual(r.returncode, 1)
        self.assertIn('public key', r.stdout)


class Keys(Base):
    def test_set_keeps_other_lines_and_0600(self):
        os.chmod(self.conf, 0o644)
        r = self.wg('set', 'WG_ENABLE=1', 'WG_MTU=1400', 'WG_NEWKEY=x')
        self.assertEqual(r.returncode, 0, r.stderr)
        kv = self.kv()
        self.assertEqual((kv['WG_ENABLE'], kv['WG_MTU'], kv['WG_NEWKEY'], kv['WG_ADDRESS']), ('1', '1400', 'x', '10.99.0.2/24'))
        self.assertEqual(stat.S_IMODE(os.stat(self.conf).st_mode), 0o600)
        self.assertIn('# WireGuard VPN', self.conf.read_text())
        self.assertEqual(self.conf.read_text().count('WG_MTU='), 1)

    def test_newkey_and_pubkey(self):
        r = self.wg('newkey')
        self.assertEqual(r.returncode, 0, r.stderr)
        pub = r.stdout.strip()
        priv = self.kv()['WG_PRIVATE_KEY']
        self.assertTrue(key_ok(priv) and key_ok(pub))
        self.assertNotEqual(priv, pub)
        self.assertNotIn(priv, r.stdout + r.stderr)
        self.assertEqual(self.wg('pubkey').stdout.strip(), pub)
        self.assertNotEqual(self.wg('newkey').stdout.strip(), pub)


class Phone(Base):
    def test_add_phone_prints_a_conf_once_and_keeps_only_the_public_key(self):
        r = self.wg('add_phone', 'my phone')
        self.assertEqual(r.returncode, 0, r.stderr)
        conf = dict(re.findall(r'^(\w+) = (.*)$', r.stdout, re.M))
        kv = self.kv()
        cam_pub = self.wg('pubkey').stdout.strip()
        self.assertEqual(conf['Address'], '10.99.0.3/32')          # .2 is the camera, 10.99.0.0/24 of peer 1 is a network
        self.assertEqual(conf['PublicKey'], cam_pub)
        self.assertEqual(conf['AllowedIPs'], '10.99.0.2/32')
        self.assertEqual(conf['Endpoint'], '192.168.77.24:51820')  # no WG_PUBLIC_HOST: the LAN address
        self.assertEqual(conf['PresharedKey'], kv['WG_PEER2_PSK'])
        # the phone's public key is the one of the printed private key, and that private key is not in the file
        pub = subprocess.run([WGCTL, 'pubkey'], input=conf['PrivateKey'] + '\n', capture_output=True, text=True).stdout.strip()
        self.assertEqual(kv['WG_PEER2_PUBKEY'], pub)
        self.assertNotIn(conf['PrivateKey'], self.conf.read_text())
        self.assertEqual((kv['WG_PEER2_NAME'], kv['WG_PEER2_ALLOWED']), ('my phone', '10.99.0.3/32'))
        self.assertEqual(self.wg('check', str(self.conf)).stdout.strip(), 'ok')
        # the next phone gets the next address; a public host replaces the LAN address
        self.wg('set', 'WG_PUBLIC_HOST=cam.example.org')
        r2 = self.wg('add_phone', 'tablet')
        self.assertIn('Address = 10.99.0.4/32', r2.stdout)
        self.assertIn('Endpoint = cam.example.org:51820', r2.stdout)

    def test_del_peer_and_full_table(self):
        for i in range(7):
            self.assertEqual(self.wg('add_phone', 'p%d' % i).returncode, 0)
        r = self.wg('add_phone', 'one too many')
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("8 peers", r.stderr)
        self.assertEqual(self.wg('del_peer', '3').returncode, 0)
        self.assertEqual(self.kv()['WG_PEER3_PUBKEY'], '')
        self.assertEqual(self.wg('add_phone', 'again').returncode, 0)
        self.assertEqual(self.kv()['WG_PEER3_NAME'], 'again')
        self.assertNotEqual(self.wg('del_peer', '9').returncode, 0)

    def test_hostile_name_is_cleaned(self):
        r = self.wg('add_phone', 'a"b$(reboot)\\c')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.kv()['WG_PEER2_NAME'], 'abrebootc')


class Info(Base):
    def test_info_is_json_without_private_keys(self):
        self.wg('newkey')
        phone = self.wg('add_phone', 'phone').stdout
        r = self.wg('info')
        self.assertEqual(r.returncode, 0, r.stderr)
        j = json.loads(r.stdout)
        self.assertEqual((j['enabled'], j['address'], j['port'], j['mtu']), (False, '10.99.0.2/24', '51820', '1380'))
        self.assertEqual(j['public_key'], self.wg('pubkey').stdout.strip())
        self.assertEqual([p['n'] for p in j['peers']], [1, 2])
        self.assertTrue(j['peers'][1]['psk'])
        for secret in (self.kv()['WG_PRIVATE_KEY'], self.kv()['WG_PEER2_PSK'],
                       re.search(r'PrivateKey = (\S+)', phone).group(1)):
            self.assertNotIn(secret, r.stdout)


class Start(Base):
    def test_off_does_nothing(self):
        r = self.wg('start')
        self.assertEqual(r.returncode, 0)
        self.assertIn('off', r.stdout)
        self.assertFalse((self.d / 'ip.log').exists())
        self.assertEqual(self.kv()['WG_PRIVATE_KEY'], '')       # no key made while off

    def test_refused_settings_do_not_start(self):
        self.wg('set', 'WG_ENABLE=1', 'WG_MTU=99')
        r = self.wg('start')
        self.assertEqual(r.returncode, 1)
        self.assertIn('settings refused (WG_MTU)', r.stdout)

    @unittest.skipIf(os.path.isdir('/sys/module/wireguard'), 'this kernel has WireGuard')
    def test_no_wireguard_in_the_kernel(self):
        self.wg('set', 'WG_ENABLE=1')
        r = self.wg('start')
        self.assertEqual(r.returncode, 1)
        self.assertTrue('kernel has no WireGuard' in r.stdout or 'wgctl' in r.stdout, r.stdout)
        self.assertFalse((self.d / 'ip.log').exists())


class Action(Base):
    def cmd(self, cmd, **fields):
        helpers = ('json_body_ok() { echo "OK $1"; }\njson_body_err() { echo "ERR $2"; }\n'
                   'json_escape() { printf %s "$1" | awk \'NR > 1 { printf "\\\\n" } { printf "%s", $0 }\'; }\n')
        body = (ROOT / 'scripts/action.d/wireguard.sh').read_text(encoding='utf-8') \
            .replace('/mnt/config', self.d.as_posix()).replace('/mnt/scripts/wireguard.sh', SCRIPT)
        shutil.copy(ROOT / 'config/wireguard.conf.dist', self.d / 'wireguard.conf.dist')
        env = dict(os.environ, F_cmd=cmd, WG_CONF=str(self.conf), WG_DIST=str(self.d / 'wireguard.conf.dist'),
                   WGCTL=WGCTL, WG_IP=str(self.d / 'ip'), WG_PIDFILE=str(self.d / 'wait.pid'))
        env.update({'F_' + k: v for k, v in fields.items()})
        return subprocess.run(SH + ['-c', helpers + body], capture_output=True, text=True, timeout=60, env=env).stdout

    def test_save_off_then_refusals_write_nothing(self):
        pub = subprocess.run([WGCTL, 'genkey'], capture_output=True, text=True).stdout.strip()
        out = self.cmd('wireguard_save', wg_enable='0', wg_address='10.50.0.2/24', wg_port='0', wg_mtu='1380',
                       wg_peer_name='nas', wg_peer_pubkey=pub, wg_peer_allowed='10.50.0.0/24',
                       wg_peer_endpoint='vpn.example.org:51820', wg_peer_keepalive='25')
        self.assertIn('OK', out)
        kv = self.kv()
        self.assertEqual((kv['WG_ADDRESS'], kv['WG_PEER1_PUBKEY'], kv['WG_PEER1_ENDPOINT'], kv['WG_LISTEN_PORT']),
                         ('10.50.0.2/24', pub, 'vpn.example.org:51820', '0'))
        self.assertEqual(stat.S_IMODE(os.stat(self.conf).st_mode), 0o600)
        before = self.conf.read_text()
        for bad in ({'wg_address': '10.50.0.2/24\nWG_ENABLE=1'}, {'wg_address': '10.50.0.2'},
                    {'wg_peer_pubkey': 'short'}, {'wg_peer_endpoint': 'a;b:1'}):
            f = dict(wg_enable='0', wg_address='10.50.0.2/24', wg_mtu='1380')
            f.update(bad)
            self.assertIn('ERR', self.cmd('wireguard_save', **f), bad)
            self.assertEqual(self.conf.read_text(), before, bad)
        self.assertEqual(sorted(p.name for p in self.d.iterdir() if '.new.' in p.name), [])

    def test_psk_kept_unless_cleared(self):
        psk = subprocess.run([WGCTL, 'genkey'], capture_output=True, text=True).stdout.strip()
        base = dict(wg_enable='0', wg_address='10.99.0.2/24', wg_mtu='1380')
        self.cmd('wireguard_save', wg_peer_psk=psk, **base)
        self.cmd('wireguard_save', **base)
        self.assertEqual(self.kv()['WG_PEER1_PSK'], psk)
        self.cmd('wireguard_save', wg_peer_psk='-', **base)
        self.assertEqual(self.kv()['WG_PEER1_PSK'], '')

    def test_add_phone_answer_is_json_and_del(self):
        out = self.cmd('wireguard_add_phone', wg_name='phone')
        j = json.loads(out)
        self.assertTrue(j['ok'])
        self.assertIn('[Peer]', j['conf'])
        self.assertIn('OK', self.cmd('wireguard_del_peer', wg_peer='2'))
        self.assertEqual(self.kv()['WG_PEER2_PUBKEY'], '')
        self.assertIn('ERR', self.cmd('wireguard_del_peer', wg_peer='1'))
        j = json.loads(self.cmd('wireguard_newkey'))
        self.assertTrue(key_ok(j['public_key']))


class Wiring(unittest.TestCase):
    def test_wiring(self):
        sw = (ROOT / 'scripts/service-switch.sh').read_text()
        self.assertRegex(sw, r'wireguard\)\s+SW_FILE=\$_sw_d/wireguard.conf; SW_KEY=WG_ENABLE; SW_DEF=0')
        self.assertIn('wireguard.conf', re.search(r'^SECRET_FILES="([^"]*)"', (ROOT / 'scripts/secret-modes.sh').read_text(), re.M).group(1))
        cf = (ROOT / 'scripts/common_functions.sh').read_text()
        self.assertIn('wireguard.conf', cf[cf.index('netacl_allow_list() {'):cf.index('netacl_lib() {')])
        act = (ROOT / 'www/cgi-bin/action.cgi').read_text()
        self.assertIn('wireguard_info', re.search(r'^ACTION_GET_READS="([^"]*)"', act, re.M).group(1))
        for c in ('wireguard_save', 'wireguard_add_phone', 'wireguard_del_peer', 'wireguard_newkey'):
            self.assertNotIn(c, re.search(r'^ACTION_GET_READS="([^"]*)"', act, re.M).group(1))
            self.assertIn(c, (ROOT / 'scripts/action.d/wireguard.sh').read_text())
        self.assertTrue((ROOT / 'controlscripts/wireguard').is_file())
        self.assertIn('wireguard.sh start boot', (ROOT / 'v3/autorun-linux66.sh').read_text())


class NetAcl(unittest.TestCase):
    def allow(self, boot, wg):
        with tempfile.TemporaryDirectory() as d:
            Path(d, 'boot.conf').write_text(boot)
            Path(d, 'wireguard.conf').write_text(wg)
            script = '. %s/scripts/common_functions.sh >/dev/null 2>&1; netacl_allow_list' % ROOT
            env = dict(os.environ, NETACL_CONF=str(Path(d, 'boot.conf')), NETACL_WGCONF=str(Path(d, 'wireguard.conf')))
            return subprocess.run(SH + ['-c', script], capture_output=True, text=True, env=env, timeout=30).stdout.split()

    def test_tunnel_subnet_added_only_when_on(self):
        self.assertNotIn('44.1.2.0/24', self.allow('', 'WG_ENABLE=0\nWG_ADDRESS=44.1.2.3/24\n'))
        self.assertIn('44.1.2.0/24', self.allow('', 'WG_ENABLE=1\nWG_ADDRESS=44.1.2.3/24\n'))
        self.assertEqual(self.allow('NET_LAN_ONLY=0\n', 'WG_ENABLE=1\nWG_ADDRESS=44.1.2.3/24\n'), [])   # no filter stays no filter
        self.assertNotIn('$(id)', ' '.join(self.allow('', 'WG_ENABLE=1\nWG_ADDRESS=$(id)\n')))


if __name__ == '__main__':
    unittest.main()
