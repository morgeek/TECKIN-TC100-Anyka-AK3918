"""Unit and wiring tests for SEC-8 wizard default password guard and ETSI 5.11 factory_reset."""
from pathlib import Path
import json
import os
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SH = ['busybox', 'ash'] if shutil.which('busybox') else ['sh']


def read(rel):
    return (ROOT / rel).read_text(encoding='utf-8')


class WizardSec8PasswordGuardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='wiz-sec8-'))
        (self.tmp / 'config').mkdir()
        (self.tmp / 'config/boot.conf').write_text('REC_LOCAL=0\n')
        (self.tmp / 'config/user.pwd').write_text('pass\n')
        (self.tmp / 'first').write_text('')
        (self.tmp / 'csrf').write_text('0123456789abcdef0123456789abcdef')
        sc = self.tmp / 'scripts'
        sc.mkdir()
        (sc / 'wifi-txt.sh').write_text('#!/bin/sh\nexit 0\n')
        (self.tmp / 'v3/install').mkdir(parents=True)
        (self.tmp / 'v3/install/install66.sh').write_text('#!/bin/sh\necho ok\n')
        self.env = dict(
            os.environ,
            WZ_CSRF_FILE=str(self.tmp / 'csrf'),
            WZ_FIRST_BOOT_FLAG=str(self.tmp / 'first'),
            WZ_CONFIG=str(self.tmp / 'config'),
            WZ_CARD=str(self.tmp),
            WZ_SCRIPTS=str(sc),
            WZ_WIFI_CONF=str(self.tmp / 'wpa.conf'),
            TC100_STORAGE_FILE=str(self.tmp / 'storage'),
            WZ_FLASHMODE=str(self.tmp / 'flashmode'),
        )

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def post(self, body):
        env = dict(
            self.env,
            REQUEST_METHOD='POST',
            CONTENT_LENGTH=str(len(body)),
            QUERY_STRING='',
            HTTP_X_CSRF_TOKEN='0123456789abcdef0123456789abcdef',
        )
        r = subprocess.run(SH + [str(ROOT / 'www/cgi-bin/wizard.cgi')], input=body, capture_output=True, text=True, env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout.split('\n\n', 1)[1])

    def get_info(self):
        env = dict(self.env, REQUEST_METHOD='GET', QUERY_STRING='info', PATH='/nonexistent:/usr/bin:/bin')
        r = subprocess.run(SH + [str(ROOT / 'www/cgi-bin/wizard.cgi')], capture_output=True, text=True, env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout.split('\n\n', 1)[1])

    def test_info_exposes_default_password_flag_and_apply_enforces_change(self):
        self.assertEqual(self.get_info()['default_password'], 1)
        r_empty = self.post('profile=standalone&rec=off')
        self.assertEqual(r_empty, {'ok': False, 'error': 'password_required'})
        r_pass = self.post('profile=standalone&rec=off&password=pass')
        self.assertEqual(r_pass, {'ok': False, 'error': 'default_password_refused'})
        self.assertTrue((self.tmp / 'first').exists())

    def test_custom_password_allows_empty_keep_and_still_rejects_pass(self):
        (self.tmp / 'config/user.pwd').write_text('MyStr0ngP@ss\n')
        self.assertEqual(self.get_info()['default_password'], 0)
        self.assertEqual(self.post('profile=standalone&rec=off&password=pass'),
                         {'ok': False, 'error': 'default_password_refused'})
        r_ok = self.post('profile=standalone&rec=off')
        self.assertTrue(r_ok.get('ok'), r_ok)


class FactoryResetEtsiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='fr-etsi-'))
        self.cfg = self.tmp / 'config'
        self.dist = self.tmp / 'dist'
        self.cfg.mkdir()
        self.dist.mkdir()
        (self.dist / 'boot.conf.dist').write_text('HTTPS=1\nUPDATE_REQUIRE_SIG=0\n')
        (self.cfg / 'boot.conf').write_text('HTTPS=1\nUPDATE_REQUIRE_SIG=1\nWIFI_COUNTRY=FR\n')
        (self.cfg / 'mqtt.conf').write_text('MQTT_ENABLE=1\n')
        (self.cfg / 'user.pwd').write_text('secret123\n')
        (self.cfg / 'https-cert.pem').write_text('CERT')
        (self.cfg / 'https-key.pem').write_text('KEY')
        (self.cfg / 'wpa_supplicant.conf').write_text('ssid="Home"\n')
        (self.cfg / 'update-keys').mkdir()
        (self.cfg / 'update-keys/b0b2065e.pub').write_text('00' * 32 + ' owner\n')
        for d in ('presets', 'restore-point', 'autostart', 'log'):
            (self.cfg / d).mkdir()
            (self.cfg / d / 'sample').write_text('x')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_factory_reset(self, confirm, keep_wifi='1'):
        sys_sh = read('scripts/action.d/system.sh')
        sec_block = sys_sh[sys_sh.index('    factory_reset)'):sys_sh.rindex('  esac')]
        helpers = (
            'wants_json_response() { return 0; }\n'
            'json_body_ok() { printf \'{"ok":true,"message":"%s"}\\n\' "$1"; }\n'
            'json_body_err() { printf \'{"ok":false,"error":"%s","message":"%s"}\\n\' "$1" "$2"; }\n'
            'rewrite_config() { grep -q "^$2=" "$1" && sed -i.bak "s/^$2=.*/$2=$3/" "$1" || echo "$2=$3" >> "$1"; }\n'
            'audit_log_event() { :; }\n'
        )
        cmd = f'{helpers}F_confirm="{confirm}"\nF_keep_wifi="{keep_wifi}"\ncase "factory_reset" in\n{sec_block}\nesac\n'
        env = dict(
            os.environ,
            TC100_CONFIG_DIR=str(self.cfg),
            TC100_DIST_DIR=str(self.dist),
            TC100_NO_REBOOT='1',
        )
        r = subprocess.run(SH + ['-c', cmd], capture_output=True, text=True, env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_action_cgi_routing_post_only_and_rate_limit(self):
        ac = read('www/cgi-bin/action.cgi')
        reads = ac.split('ACTION_GET_READS="')[1].split('"')[0].split()
        self.assertNotIn('factory_reset', reads)
        self.assertIn('*:factory_reset', ac)
        self.assertIn('|factory_reset|', ac)
        sett = read('www/settings.html')
        self.assertIn('id="factoryResetForm"', sett)
        self.assertIn('cgi-bin/action.cgi?cmd=factory_reset', sett)

    def test_confirmation_required(self):
        for bad in ('', 'reset', 'YES'):
            res = self.run_factory_reset(bad)
            self.assertFalse(res['ok'])
            self.assertEqual(res['error'], 'CONFIRM_REQUIRED')
        self.assertTrue((self.cfg / 'mqtt.conf').exists())
        self.assertTrue((self.cfg / 'user.pwd').exists())

    def test_wipe_keeps_wifi_when_requested_and_preserves_signing_policy_and_keys(self):
        res = self.run_factory_reset('RESET', keep_wifi='1')
        self.assertEqual((res['ok'], res['keep_wifi'], res['rebooting']), (True, 1, 0))
        for gone in ('mqtt.conf', 'user.pwd', 'https-cert.pem', 'https-key.pem'):
            self.assertFalse((self.cfg / gone).exists(), gone)
        for d in ('presets', 'restore-point', 'autostart', 'log'):
            self.assertFalse((self.cfg / d).exists(), d)
        self.assertTrue((self.cfg / 'wpa_supplicant.conf').exists())
        self.assertTrue((self.cfg / 'update-keys/b0b2065e.pub').exists())
        boot = (self.cfg / 'boot.conf').read_text(encoding="utf-8")
        self.assertIn('UPDATE_REQUIRE_SIG=1', boot)
        self.assertNotIn('WIFI_COUNTRY=FR', boot)

    def test_wipe_removes_wifi_when_unchecked(self):
        res = self.run_factory_reset('RESET', keep_wifi='0')
        self.assertEqual((res['ok'], res['keep_wifi']), (True, 0))
        self.assertFalse((self.cfg / 'wpa_supplicant.conf').exists())
        self.assertTrue((self.cfg / 'update-keys/b0b2065e.pub').exists())


if __name__ == '__main__':
    unittest.main()
