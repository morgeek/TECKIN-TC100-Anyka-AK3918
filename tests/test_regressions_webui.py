"""Bounded host regressions: Web UI pages, wizard, settings layout, services, action commands."""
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


class WebUiLanguage(unittest.TestCase):
    """Language selector: www/scripts/i18n.js + one www/i18n/<code>.js per language (LANGS)."""

    @staticmethod
    def dictionaries():
        return sorted((ROOT / 'www/i18n').glob('*.js'))

    def test_language_list_matches_the_dictionaries(self):
        js = (ROOT / 'www/scripts/i18n.js').read_text(encoding='utf-8')
        listed = re.findall(r'^    \{ code: "([a-z]{2})", name: "[^"]+"(?:, v: "[0-9a-f]{8}")? \}', js, re.M)
        self.assertEqual(listed[0], 'en')
        self.assertEqual(sorted(listed[1:]), [p.stem for p in self.dictionaries()])

    def test_dictionary_structure_is_consistent(self):
        # same keys, "untranslated" and rule patterns as fr.js; capture groups used; placeholders kept
        r = subprocess.run([sys.executable, str(ROOT / 'src/webui/i18n-strings.py'), '--check'],
                           capture_output=True, text=True, encoding='utf-8', timeout=60,
                           env=dict(os.environ, PYTHONIOENCODING='utf-8'))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip(), '', 'dictionary problems: ' + r.stdout)

    def test_every_ui_string_has_a_translation(self):
        r = subprocess.run([sys.executable, str(ROOT / 'src/webui/i18n-strings.py'), '--missing'],
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip(), '', 'add these to the www/i18n/<code>.js shown:\n' + r.stdout)

    def test_every_dictionary_entry_is_used(self):
        # AU-47: fr.js is fetched whole by every French page; dead entries cost bytes on each load
        r = subprocess.run([sys.executable, str(ROOT / 'src/webui/i18n-strings.py'), '--unused'],
                           capture_output=True, text=True, encoding='utf-8', timeout=120,
                           env=dict(os.environ, PYTHONIOENCODING='utf-8'))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip(), '', 'remove these from the www/i18n/<code>.js shown (or, if a script builds '
                         'them at run time, add them to RUNTIME in src/webui/i18n-strings.py):\n' + r.stdout)

    def test_unused_keeps_what_is_built_at_run_time(self):
        # the --unused finder on a small tree: a text node, a prefix joined at run time, a message with line
        # breaks written "\n" in a script and an allow-listed entry are kept; only the dead entry is reported
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            (t / 'src/webui').mkdir(parents=True)
            (t / 'www/scripts').mkdir(parents=True)
            (t / 'www/i18n').mkdir()
            tool = (ROOT / 'src/webui/i18n-strings.py').read_text(encoding='utf-8')
            tool = re.sub(r'RUNTIME = \((.|\n)*?\n\)', "RUNTIME = ('Kept by hand',)", tool, count=1)
            (t / 'src/webui/i18n-strings.py').write_text(tool, encoding='utf-8')
            (t / 'www/page.html').write_text('<p>Hello there</p>\n', encoding='utf-8')
            (t / 'www/scripts/index.bundle.min.js').write_text(
                'a.textContent="Refused: "+why;confirm("Line one\\n\\nLine two");b.title="\\uD83C\\uDF19 Night";',
                encoding='utf-8')
            (t / 'www/scripts/scripts.bundle.min.js').write_text('', encoding='utf-8')
            fr = {'strings': {'Hello there': 'Bonjour', 'Refused: bad key': 'Refusé : mauvaise clé',
                              'Line one\n\nLine two': 'Ligne un\n\nLigne deux', '\U0001F319 Night': '\U0001F319 Nuit',
                              'Kept by hand': 'Gardé', 'Gone away': 'Parti'},
                  'rules': [], 'untranslated': ['Old name']}
            (t / 'www/i18n/fr.js').write_text('window.tc100I18nFr = ' + json.dumps(fr, ensure_ascii=False) + ';\n',
                                              encoding='utf-8')
            r = subprocess.run([sys.executable, str(t / 'src/webui/i18n-strings.py'), '--unused'],
                               capture_output=True, text=True, encoding='utf-8', timeout=60,
                               env=dict(os.environ, PYTHONIOENCODING='utf-8'))
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(r.stdout.split('\n'), ['[fr] Gone away', '[fr] Old name', ''])

    def test_runtime_allow_list_is_in_the_dictionary(self):
        spec = importlib.util.spec_from_file_location('i18n_strings', ROOT / 'src/webui/i18n-strings.py')
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        fr = mod.load_fr()
        for k in mod.RUNTIME:
            self.assertIn(k, fr['strings'], 'RUNTIME entry no longer in fr.js: drop it from the allow-list')

    def test_dictionary_is_valid(self):
        for path in self.dictionaries():
            code = path.stem
            text = path.read_text(encoding='utf-8')
            self.assertTrue(text.startswith('window.tc100I18n%s = {' % code.capitalize()), code)
            data = json.loads(text[text.index('{'):text.rindex('}') + 1])
            for k, v in data['strings'].items():
                self.assertTrue(v.strip() or k.strip() == 'file.', (code, k))
            for pattern, _ in data['rules']:
                re.compile(pattern)

    def test_pages_load_the_switch(self):
        index = (ROOT / 'www/index.html').read_text(encoding="utf-8")
        self.assertIn('scripts/i18n.js?v=', index)
        self.assertIn('id="lang_select"', index)
        self.assertIn('id="lang_select"', (ROOT / 'www/cgi-bin/wizard.cgi').read_text(encoding='utf-8'))
        self.assertIn('/scripts/i18n.js?v=', (ROOT / 'www/cgi-bin/wizard.cgi').read_text(encoding='utf-8'))
        # the stamps are the files' md5 (src/webui/stamp-assets.sh): i18n.js by its own, fr.js inside i18n.js
        js = (ROOT / 'www/scripts/i18n.js').read_bytes()
        self.assertIn('i18n.js?v=' + hashlib.md5(js).hexdigest()[:8], index)
        stamps = dict(re.findall(r'\{ code: "([a-z]{2})", name: "[^"]+", v: "([0-9a-f]{8})" \}', js.decode()))
        self.assertEqual(sorted(stamps), [p.stem for p in self.dictionaries()])
        for p in self.dictionaries():
            self.assertEqual(stamps[p.stem], hashlib.md5(p.read_bytes()).hexdigest()[:8], p.name)


class MultiviewPage(unittest.TestCase):
    """AU-47: Multi-View is written in English (fr.js translates it), its fields are labelled, and its streams start
    on a click only."""

    def setUp(self):
        self.html = (ROOT / 'www/multiview.html').read_text(encoding='utf-8')

    def test_source_is_english(self):
        for fr in ('Caméra', 'Configurer', 'Sauvegarder', 'Fermer', 'En attente', 'Connectée', 'Votre navigateur',
                   'Impossible de', ' ou '):
            self.assertNotIn(fr, self.html)
        self.assertIn('alert(T("Could not start the smooth video:") + " " + T(err.message));', self.html)

    def test_inputs_are_labelled(self):
        for i in range(1, 5):
            self.assertIn('id="mv_cam%d_url" class="input is-small" type="text" aria-label="Camera %d address"' % (i, i),
                          self.html)
            self.assertIn('id="mv_cam%d_name" class="input is-small" type="text" aria-label="Camera %d name"' % (i, i),
                          self.html)
        self.assertIn('id="lat_host" type="text" maxlength="253" aria-label="Recorder address (optional)"',
                      (ROOT / 'www/diagnostics.html').read_text(encoding='utf-8'))
        backup = (ROOT / 'www/backup.html').read_text(encoding='utf-8')
        for field in ('sync_target_url', 'sync_target_user', 'sync_target_password'):
            self.assertRegex(backup, r'id="%s" type="[a-z]+" aria-label="' % field)

    def test_no_stream_when_the_page_opens(self):
        self.assertIn('onclick="startAllMultiView()"', self.html)
        start = self.html.index('window.startAllMultiView = function() {')
        tail = self.html[self.html.index('\n  renderGrid();\n', start):]
        self.assertNotIn('toggleCamVideo(', tail)


class SetupWizard(unittest.TestCase):
    """www/cgi-bin/wizard.cgi: the first-boot wizard's backend."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); d = self.d = Path(self.tmp.name)
        (d / 'config').mkdir()
        (d / 'config/boot.conf').write_text('REC_LOCAL=0\nREC_WHEN=offline\n')
        (d / 'config/mqtt.conf.dist').write_text('MQTT_ENABLE=0\nMQTT_HOST=\n')
        (d / 'first').write_text('')
        (d / 'wpa.conf').write_text('network={\n\tssid="OldNet"\n\tpsk="oldpassword"\n\tpriority=2\n}\n')
        sc = d / 'scripts'; sc.mkdir()
        shutil.copy(ROOT / 'scripts/wifi-txt.sh', sc / 'wifi-txt.sh')
        (d / 'v3/install').mkdir(parents=True)
        (d / 'v3/install/install66.sh').write_text('#!/bin/sh\ncase "$1" in check) echo ok ;; run) touch "%s/installed" ;; esac\n' % d)
        (d / 'csrf').write_text('0123456789abcdef0123456789abcdef')   # the per-boot token (W4)
        self.env = dict(os.environ, WZ_CSRF_FILE=str(d / 'csrf'), WZ_FIRST_BOOT_FLAG=str(d / 'first'), WZ_CONFIG=str(d / 'config'), WZ_CARD=str(d),
                        WZ_SCRIPTS=str(sc), WZ_WIFI_CONF=str(d / 'wpa.conf'), TC100_STORAGE_FILE=str(d / 'storage'),
                        WZ_FLASHMODE=str(d / 'flashmode'))

    def tearDown(self):
        self.tmp.cleanup()

    def post(self, body, token='0123456789abcdef0123456789abcdef'):
        env = dict(self.env, REQUEST_METHOD='POST', CONTENT_LENGTH=str(len(body)), QUERY_STRING='')
        if token is not None:
            env['HTTP_X_CSRF_TOKEN'] = token
        r = subprocess.run(['sh', str(ROOT / 'www/cgi-bin/wizard.cgi')], input=body.encode(), capture_output=True, env=env)
        return json.loads(r.stdout.decode().split('\n\n', 1)[1])

    def test_full_answers_are_applied(self):
        from urllib.parse import urlencode
        r = self.post(urlencode(dict(profile='frigate_ha', rec='offline', wifi_ssid='New Net',
                                     wifi_pass='p@ss w0rd!', mqtt_host='192.0.2.5', mqtt_port='1883',
                                     frigate_url='192.0.2.9:5000/', flash_install='1')))
        self.assertEqual(r, {'ok': True, 'wifi': 'applied', 'flash': 'installing', 'password': 'unchanged'})
        boot = (self.d / 'config/boot.conf').read_text(encoding="utf-8")
        self.assertIn('REC_LOCAL=1', boot); self.assertIn('REC_WHEN=offline', boot)
        self.assertNotIn('MQTT_ENABLE', boot)                             # mqtt.conf is its one place
        self.assertNotIn('WEB_MODE', boot)                                # no 2.x web mode key any more
        self.assertIn('MQTT_HOST=192.0.2.5', (self.d / 'config/mqtt.conf').read_text(encoding="utf-8"))
        self.assertIn('MQTT_ENABLE=1', (self.d / 'config/mqtt.conf').read_text(encoding="utf-8"))
        self.assertEqual((self.d / 'config/frigate_live.conf').read_text(encoding="utf-8"), 'FRIGATE_URL=http://192.0.2.9:5000\nFRIGATE_CAMERA=\n')
        wpa = (self.d / 'wpa.conf').read_text(encoding="utf-8")
        self.assertIn('ssid="New Net"', wpa); self.assertIn('psk="p@ss w0rd!"', wpa)
        self.assertIn('ssid="OldNet"', wpa)                               # fallback kept
        self.assertTrue((self.d / 'config/.wizard3_done').exists()); self.assertFalse((self.d / 'first').exists())
        for _ in range(120):
            if (self.d / 'installed').exists():
                break
            time.sleep(0.1)
        self.assertTrue((self.d / 'installed').exists())   # install66.sh run, 8 s after the answer
        self.assertFalse(self.post('profile=standalone')['ok'])   # once only

    def test_invalid_answers_write_nothing(self):
        before = (self.d / 'config/boot.conf').read_text(encoding="utf-8")
        for body in ('profile=standalone&wifi_ssid=Net&wifi_pass=short',
                     'profile=standalone&wifi_ssid=a%22b&wifi_pass=12345678',
                     'profile=standalone&frigate_url=http://x%24y',
                     'profile=standalone&rec=sometimes'):
            self.assertFalse(self.post(body)['ok'], body)
        self.assertEqual((self.d / 'config/boot.conf').read_text(encoding="utf-8"), before)
        self.assertIn('OldNet', (self.d / 'wpa.conf').read_text(encoding="utf-8")); self.assertNotIn('Net"\n\tscan', (self.d / 'wpa.conf').read_text(encoding="utf-8"))
        self.assertTrue((self.d / 'first').exists())

    def test_minimal_answers_keep_wifi_and_recording(self):
        r = self.post('profile=nvr&rec=keep')
        self.assertEqual(r['wifi'], 'unchanged'); self.assertEqual(r['flash'], 'no')
        self.assertIn('REC_LOCAL=0', (self.d / 'config/boot.conf').read_text(encoding="utf-8"))
        self.assertNotIn('New', (self.d / 'wpa.conf').read_text(encoding="utf-8"))

    def test_info_and_flash_mode(self):
        env = dict(self.env, REQUEST_METHOD='GET', QUERY_STRING='info', PATH='/nonexistent:/usr/bin:/bin')
        out = subprocess.run(['sh', str(ROOT / 'www/cgi-bin/wizard.cgi')], capture_output=True, text=True, env=env).stdout
        info = json.loads(out.split('\n\n', 1)[1])
        self.assertEqual((info['first_boot'], info['storage'], info['flash'], info['card']), (True, 'sd', 'ready66', 1))
        (self.d / 'flashmode').write_text('')
        r = self.post('profile=standalone&flash_install=1')
        self.assertEqual(r['flash'], 'no')


class PasswordsStayOffTheBrowser(unittest.TestCase):
    def test_form_drafts_skip_password_fields(self):
        js = (ROOT / 'www/scripts/index.bundle.min.js').read_text(encoding="utf-8")
        cache = js[js.index('function cacheFormState'):js.index('function restoreFormState')]
        self.assertIn("field.type !== 'password'", cache)
        restore = js[js.index('function restoreFormState'):js.index('function restoreFormState') + 1500]
        self.assertIn("field.type !== 'password'", restore)

    def test_password_command_refuses_unsafe_characters(self):
        src = action_cgi_text()
        block = src[src.index('    set_http_password|set_all_password)'):src.index('all_password "$password"')]
        pattern = re.search(r'\n        (\*\[.*?\]\*)\|', block).group(1)
        for pw, ok in (('Good-pass1', True), ('a b', False), ('a"b', False), ("a'b", False), ('a$b', False),
                       ('a`b', False), ('a\\b', False), ('a%b', False)):
            r = subprocess.run(['sh', '-c', 'case "$1" in %s) echo bad ;; *) echo ok ;; esac' % pattern, 'x', pw],
                               capture_output=True, text=True)
            self.assertEqual(r.stdout.strip(), 'ok' if ok else 'bad', pw)


class WebGuardAndSdHealth(unittest.TestCase):
    """scripts/web-guard.sh (rescue telnet) and scripts/sd-health.sh."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); d = self.d = Path(self.tmp.name)
        (d / 'ports').write_text('')
        (d / 'common.sh').write_text(
            'port_listening() { grep -qx "$1" "%s/ports"; }\n'
            'http_server() { echo restart >> "%s/restarts"; }\n' % (d, d))
        (d / 'telnetd').write_text('#!/bin/sh\nexec sleep 300\n'); (d / 'telnetd').chmod(0o755)
        self.env = dict(os.environ, WG_COMMON=str(d / 'common.sh'), WG_STATE=str(d / 'st'),
                        WG_PIDFILE=str(d / 'rescue.pid'), WG_TELNETD=str(d / 'telnetd'),
                        WG_RESTART='http_server', TC100_STORAGE_FILE=str(d / 'storage'))

    def tearDown(self):
        pid = self.d / 'rescue.pid'
        if pid.exists():
            subprocess.run(['kill', pid.read_text(encoding="utf-8").strip()], capture_output=True)
        self.tmp.cleanup()

    def guard(self):
        subprocess.run(['sh', str(ROOT / 'scripts/web-guard.sh'), 'once'], env=self.env, capture_output=True, timeout=10)

    def rescue_alive(self):
        p = self.d / 'rescue.pid'
        return p.exists() and subprocess.run(['kill', '-0', p.read_text(encoding="utf-8").strip()], capture_output=True).returncode == 0

    def test_restart_then_rescue_telnet_then_closed_when_web_is_back(self):
        self.guard()
        self.assertEqual((self.d / 'restarts').read_text(encoding="utf-8"), 'restart\n')
        self.assertFalse(self.rescue_alive())
        self.guard()
        self.assertTrue(self.rescue_alive())
        (self.d / 'ports').write_text('80\n')
        self.guard(); self.assertTrue(self.rescue_alive())          # one good check is not enough
        self.guard(); time.sleep(0.2); self.assertFalse(self.rescue_alive())
        self.assertEqual((self.d / 'restarts').read_text(encoding="utf-8"), 'restart\n')

    def test_user_telnet_on_23_is_left_alone(self):
        (self.d / 'ports').write_text('23\n')
        self.guard(); self.guard()
        self.assertFalse((self.d / 'rescue.pid').exists())


class WebUiSources(unittest.TestCase):
    def test_index_bundle_is_built_from_src_webui_index(self):
        r = subprocess.run(['sh', str(ROOT / 'src/webui/build-index.sh'), '--check'], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_dash_endpoint_reads_proc_without_processes(self):
        # Polled every 5 s while the dashboard is open: shell built-ins only.
        body = (ROOT / 'www/cgi-bin/dash.cgi').read_text(encoding="utf-8")
        self.assertNotIn('. /mnt/www/cgi-bin/func.cgi', body)
        self.assertEqual(body.count('$(') - body.count('$(('), 0)   # no command substitution (a fork)
        self.assertNotIn(' | ', body)                    # no pipeline
        for f in ('/proc/stat', '/proc/meminfo', '/proc/net/dev', '/mnt/scripts/wifi-signal.sh', '/proc/net/tcp'):
            self.assertIn(f, body)
        code = body
        tmp = tempfile.mkdtemp()
        try:
            script = Path(tmp) / 'dash.sh'; script.write_text(code)
            r = subprocess.run(['busybox', 'ash', str(script)] if shutil.which('busybox') else ['sh', str(script)],
                               capture_output=True, text=True)
            d = json.loads(r.stdout[r.stdout.index('{'):])   # after the CGI header
            self.assertEqual(len(d['cpu']), 7); self.assertEqual(len(d['mem']), 2); self.assertEqual(len(d['net']), 2)
        finally:
            shutil.rmtree(tmp)

    def test_statusline_and_func_cgi_avoid_subshells(self):
        s = (ROOT / 'www/cgi-bin/statelib.cgi').read_text(encoding="utf-8")
        body = s[s.index('statusline_json() {\n'):]
        subshells = [l.strip() for l in body.splitlines() if '$(' in l.replace('$((', '')]
        # only the one-time CSRF token creation and the rare non-hex token clean-up
        self.assertEqual(len(subshells), 3, subshells)
        f = (ROOT / 'www/cgi-bin/func.cgi').read_text(encoding="utf-8")
        self.assertIn('*%*|*+*) value="$(urldecode "${raw_value}")" ;;', f)
        self.assertIn('/tmp/.tc100-timeout-ok', f)
        # plain and encoded values still decode to the same thing
        if shutil.which('busybox'):
            sh = ['busybox', 'ash']
        elif shutil.which('bash'):
            sh = ['bash']                  # ${x//a/b} needs ash or bash, not dash
        else:
            self.skipTest('needs busybox ash or bash for ${x//a/b}')
        r = subprocess.run(sh + ['-c', '. ' + str(ROOT / 'www/cgi-bin/func.cgi') + '; printf "%s|%s|%s" "$F_cmd" "$F_a" "$F_b"'],
                           env={'PATH': os.environ['PATH'], 'REQUEST_METHOD': 'GET',
                                'QUERY_STRING': 'cmd=statusline&a=x%20y%26z&b=1+2'}, capture_output=True, text=True)
        self.assertEqual(r.stdout.split('\n')[-1], 'statusline|x y&z|1 2')

    def test_home_views_and_settings_deep_links(self):
        js = (ROOT / 'www/scripts/index.bundle.min.js').read_text(encoding="utf-8")
        self.assertIn('function showHome(view)', js)
        self.assertIn('leaveHome();\n        content.innerHTML = html;', js)   # home kept aside, not rebuilt
        self.assertIn('window.tc100SettingsTab', js)
        html = (ROOT / 'www/index.html').read_text(encoding="utf-8")
        self.assertIn('id="view_dashboard"', html); self.assertIn('id="view_live"', html)
        self.assertIn("if (mode !== 'dark' && mode !== 'light') mode = 'dark';", html)
        self.assertIn('css/ui.pico.min.css?v=', html)   # the three sheets in one file (src/webui/build-css.sh)
        for old in ('css/ui.css', 'css/pico-shim.css', 'css/pico-2.0.6.min.css'):
            self.assertNotIn('href="' + old, html)


class CameraPanel(unittest.TestCase):
    """camcontrols.cgi panel/set/mode (camera controls under the picture) and
    the regrouped Services page."""

    def run_cgi(self, d, method, query, body=b''):
        func = (ROOT / 'www/cgi-bin/func.cgi').read_text(encoding="utf-8").replace('/tmp/csrf_token', str(d / 'csrf'))
        (d / 'func.cgi').write_text(func)
        src = (ROOT / 'www/cgi-bin/camcontrols.cgi').read_text(encoding="utf-8").replace('/mnt/www/cgi-bin/func.cgi', str(d / 'func.cgi'))
        env = dict(os.environ, REQUEST_METHOD=method, QUERY_STRING=query, CONTENT_LENGTH=str(len(body)),
                   CONTENT_TYPE='application/x-www-form-urlencoded', HTTP_X_CSRF_TOKEN='ab12',
                   SCRIPT_HOME=str(d / 'cs'), PANEL_RUN=str(d / 'run'), PANEL_SYS=str(d / 'sys'),
                   PANEL_SETCONF=str(d / 'setconf'))
        r = subprocess.run(['bash', '-c', src], input=body, capture_output=True, env=env, timeout=20)
        out = r.stdout.split(b'\r\n\r\n', 1)
        return json.loads(out[1]) if len(out) == 2 else r.stdout

    def setup_fake(self, d):
        (d / 'csrf').write_text('ab12\n')
        for p in ('run', 'sys/user-gpio', 'sys/class/leds/blue_led', 'sys/class/leds/red_led', 'cs'):
            (d / p).mkdir(parents=True, exist_ok=True)
        def put(path, v): (d / path).write_text(v + '\n')
        # A fake camera: the controlscripts write the files the panel reads.
        put('n', '3')
        (d / 'setconf').write_text('#!/bin/sh\ncat "%s/n"\n' % d); (d / 'setconf').chmod(0o755)
        put('sys/user-gpio/ir-led', '0'); put('run/ircut', '1'); put('run/vday', '1')
        put('sys/class/leds/blue_led/brightness', '0'); put('sys/class/leds/red_led/brightness', '0')
        scripts = {
            'night-mode': ('echo 3 > %(d)s/n; echo 1 > %(d)s/sys/user-gpio/ir-led; echo 0 > %(d)s/run/ircut; echo 0 > %(d)s/run/vday',
                           'echo 3 > %(d)s/n; echo 0 > %(d)s/sys/user-gpio/ir-led; echo 1 > %(d)s/run/ircut; echo 1 > %(d)s/run/vday'),
            'auto-night-detection': ('echo 2 > %(d)s/n', 'echo 3 > %(d)s/n'),
            'front-led': ('echo 1 > %(d)s/sys/class/leds/blue_led/brightness', 'echo 0 > %(d)s/sys/class/leds/blue_led/brightness'),
        }
        for name, (on, off) in scripts.items():
            (d / 'cs' / name).write_text('case "$1" in start) %s ;; stop) %s ;; esac\necho "$0 $1" >> %s/calls\n'
                                         % (on % {'d': d}, off % {'d': d}, d))

    def test_panel_state_and_commands(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d); self.setup_fake(d)
            st = self.run_cgi(d, 'GET', 'cmd=panel')
            self.assertEqual((st['mode'], st['ir-led'], st['ir-cut'], st['black-white'], st['front-led']), ('day', 0, 1, 0, 0))
            st = self.run_cgi(d, 'POST', '', b'cmd=mode&value=night')
            self.assertEqual((st['mode'], st['ir-led'], st['ir-cut'], st['black-white']), ('night', 1, 0, 1))
            st = self.run_cgi(d, 'POST', '', b'cmd=mode&value=auto')
            self.assertEqual(st['mode'], 'auto')
            st = self.run_cgi(d, 'POST', '', b'cmd=set&control=front-led&on=1')
            self.assertEqual(st['front-led'], 1)
            # only the five switches, and never without the CSRF token
            self.assertFalse(self.run_cgi(d, 'POST', '', b'cmd=set&control=rtsp-h26x&on=0')['ok'])
            calls = (d / 'calls').read_text(encoding="utf-8")
            (d / 'csrf').write_text('ffff\n')
            r = self.run_cgi(d, 'POST', '', b'cmd=mode&value=day')
            self.assertEqual((d / 'calls').read_text(encoding="utf-8"), calls)
            self.assertNotIn(b'"ok":true', r if isinstance(r, bytes) else json.dumps(r).encode())

    def test_services_page_grouped_without_camera_controls(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            src = (ROOT / 'www/cgi-bin/scripts.cgi').read_text(encoding="utf-8").replace('/mnt/www/cgi-bin/func.cgi', str(ROOT / 'www/cgi-bin/func.cgi'))
            env = dict(os.environ, REQUEST_METHOD='GET', QUERY_STRING='', SCRIPT_HOME=str(ROOT / 'controlscripts'),
                       AUTOSTART_DIR=str(d))
            html = subprocess.run(['sh', '-c', src], capture_output=True, env=env, timeout=30).stdout.decode()
            rows = re.findall(r"<div class='svc-card' data-script-name='([^']+)'", html)
            self.assertIn('rtsp-h26x', rows)
            for hidden in ('night-mode', 'ir-led', 'ir-cut', 'black-white', 'front-led', 'red-led', 'auto-night-detection'):
                self.assertNotIn(hidden, rows)
            # item 46: three themed cards (core, network and access, integrations)
            group = lambda g: html.split("data-group='%s'" % g)[1].split('</section>')[0]
            self.assertIn("data-script-name='rtsp-h26x'", group('core'))
            self.assertIn("data-script-name='web-server'", group('core'))
            self.assertIn("data-script-name='ssh-server'", group('access'))
            self.assertIn("data-script-name='mqtt-bridge'", group('integrations'))
            # ONVIF and the rescue access point have no other switch: they stay in Services
            self.assertIn("data-script-name='onvif'", group('integrations'))
            self.assertIn("data-script-name='wifi-rescue'", group('access'))
            self.assertEqual(html.count('<section'), html.count('</section>'))
            for feature in ('motion-detection', 'sound-detection', 'telegram-bot'):
                self.assertNotIn(feature, rows)   # switched in their Settings tab
            self.assertNotIn('Camera Controls', html)

    def test_navigation(self):
        html = (ROOT / 'www/index.html').read_text(encoding="utf-8")
        nav = html.split('id="common_nav"')[1].split('navbar-end')[0]
        self.assertLess(nav.index('id="dashboard_nav"'), nav.index('id="home_nav"'))
        # menus by pole: Watch, Camera, Automation, Tools
        camera = nav.split('<span>Camera</span>')[1].split('<span>Automation</span>')[0]
        for tab in ('tab-image', 'tab-overlay', 'tab-daynight', 'tab-video'):
            self.assertIn('data-tab="%s"' % tab, camera)
        automation = nav.split('<span>Automation</span>')[1].split('<span>Tools</span>')[0]
        for tab in ('tab-detect', 'tab-record', 'tab-notify', 'tab-integrations'):
            self.assertIn('data-tab="%s"' % tab, automation)
        tools = nav.split('<span>Tools</span>')[1]
        for page in ('data-tab="tab-system"', 'data-tab="tab-network"',
                     'data-tab="tab-memory"', 'data-tab="tab-backup"', 'id="services"', 'id="diagnostics"',
                     'id="logs"', 'id="configeditor"', 'cmd=reboot'):
            self.assertIn(page, tools)
        self.assertLess(nav.index('id="home_nav"'), nav.index('<span>Camera</span>'))
        # every settings deep link names a section that exists
        settings = (ROOT / 'www/settings.html').read_text(encoding="utf-8")
        for tab in re.findall(r'data-tab="([^"]+)"', nav):
            self.assertIn('id="%s"' % tab, settings)
        self.assertEqual(html.count('data-cam-control='), 5)
        self.assertIn('initCamPanel();', (ROOT / 'www/scripts/index.bundle.min.js').read_text(encoding="utf-8"))


class SettingsByUse(unittest.TestCase):
    """isp_pro split between Image and Day/night; local recording commands."""

    def test_isp_pro_writes_only_what_was_posted(self):
        text = action_cgi_text()
        block = action_arm('isp_pro')
        self.assertIn('if [ -n "${F_daynightlum}${F_nightdaylum}${F_dn_source}" ]; then', block)
        self.assertIn('if [ -n "${F_osd_form}" ]; then', block)
        self.assertLess(block.index('if [ -n "${F_daynightlum}'), block.index('/mnt/config/daynight.conf'))
        self.assertLess(block.index('/mnt/config/daynight.conf'), block.index('if [ -n "${F_osd_form}" ]'))
        self.assertLess(block.index('if [ -n "${F_osd_form}" ]'), block.index('setconf -k o'))
        self.assertIn('name="osd_form"', (ROOT / 'www/settings.html').read_text(encoding="utf-8"))
        # orientation alone (Settings -> Picture) is handled outside the osd_form block
        self.assertGreater(block.index('if [ -n "${F_imageflip+x}" ]'), block.index('setconf -k y'))

    def test_isp_tune_mask_only_form_keeps_the_tuning_switch(self):
        block = action_arm('isp_tune')
        self.assertNotIn('_it_masks', block)
        self.assertIn('_it_want="$(isp_tune_enabled)"', block)
        self.assertIn('if [ -n "${F_isp_enable+x}" ] || [ -n "${F_isp_brightness+x}" ]; then', block)
        html = (ROOT / 'www/settings.html').read_text(encoding="utf-8")
        mask_form = html[html.index('id="formMasks"'):html.index('id="formISP"')]
        self.assertIn('name="isp_mask_form"', mask_form)
        for field in ('isp_enable', 'isp_brightness', 'isp_contrast'):
            self.assertNotIn('name="%s"' % field, mask_form)
        tune_form = html[html.index('id="formIspTune"'):html.index('id="formOrientation"')]
        self.assertNotIn('isp_mask_form', tune_form)

    def test_local_recording_commands(self):
        text = action_cgi_text()
        self.assertRegex(text, r'wifi_get_ssid\|wifi_rescue_info(\|wifi_country_info)?\|local_rec_status\|sd_card_info\|md_zones_info(\|motion_heatmap)?\|rtsp_server_info(\|events_info)?(\|hw_state)?(\|mem_budget)?(\|security_status)?(\|ha_discovery_info)?(\|presence_info)?(\|timelapse_info)?(\|schedules_info)?(\|wireguard_info)?(\|fleet_info)?\) ;;')     # read-only: no CSRF needed
        block = text[text.index('    set_local_recording)'):text.index('    local_rec_status)')]
        for key in ('REC_LOCAL', 'REC_WHEN', 'REC_STREAM', 'REC_SEGMENT_SEC', 'REC_RESERVE_MB'):
            self.assertIn('rewrite_config /mnt/config/boot.conf %s ' % key, block)
        self.assertNotIn('schedule_service_restart', block)        # tc100_rtsp reads them while it runs
        html = (ROOT / 'www/settings.html').read_text(encoding="utf-8")
        for name in ('rec_local', 'rec_when', 'rec_stream', 'rec_segment_min', 'rec_reserve_mb'):
            self.assertIn('name="%s"' % name, html)
        self.assertIn('initServiceToggles: initServiceToggles,', (ROOT / 'www/scripts/index.bundle.min.js').read_text(encoding="utf-8"))


class SettingsLayout(unittest.TestCase):
    """Settings by use (2026-10-16): Image, Video, Day/night, Audio, Detection, Recording, Integrations,
    Network, System, Update & backup; Tools = Diagnostics / Logs / Services / Config editor."""

    def test_tabs_by_use_and_unique_ids(self):
        html = (ROOT / 'www/settings.html').read_text(encoding="utf-8")
        tabs = re.findall(r'data-tab="([^"]+)"', html)
        # sidebar order: Camera (Image, Overlay, Day/night, Video), Automation (Detect, Record, Notify, Integrations), System (System, Network, Security, Memory, Backup)
        self.assertEqual(tabs, ['tab-image', 'tab-overlay', 'tab-daynight', 'tab-video', 'tab-detect', 'tab-record',
                                'tab-notify', 'tab-integrations', 'tab-system', 'tab-network', 'tab-security', 'tab-memory', 'tab-backup'])
        self.assertIn('id="settings_search"', html)
        self.assertIn('window.tc100SettingsTab = ', html)
        def tab(t):
            a = html.index('id="%s"' % t)
            nxt = [html.index('id="%s"' % o, a + 1) for o in tabs if html.find('id="%s"' % o, a + 1) > 0]
            return html[a:min(nxt) if nxt else len(html)]
        self.assertIn('id="formIspTune"', tab('tab-image')); self.assertIn('id="formOrientation"', tab('tab-image'))
        self.assertNotIn('daynightlum', tab('tab-image')); self.assertNotIn('isp_mask1', tab('tab-image'))
        self.assertIn('id="formMasks"', tab('tab-overlay')); self.assertIn('id="formISP"', tab('tab-overlay'))
        self.assertNotIn('id="imageflip"', tab('tab-overlay'))
        self.assertNotIn('switches live tuning on', html)
        self.assertIn('id="formDayNight"', tab('tab-daynight')); self.assertNotIn('data-cam-panel', tab('tab-daynight'))   # R20-D1: the live view holds the controls, Day/night links to it
        self.assertIn('id="formAudioAdvanced"', tab('tab-video')); self.assertIn('id="dash_rtsp_link_0"', tab('tab-video'))
        self.assertNotIn('id="dash_rtsp_link_0"', tab('tab-integrations'))
        self.assertIn("'tab-audio': 'tab-video'", html)                      # old section id still lands somewhere
        self.assertIn('id="btnRecEject"', tab('tab-record')); self.assertIn('id="sd_card_box"', tab('tab-record'))
        self.assertIn('id="ha_discovery_badge"', tab('tab-integrations'))
        self.assertIn('id="wifiRescueInfo"', tab('tab-network'))
        self.assertLess(html.index('id="formLeds"'), html.index('id="formRebootSchedule"'))
        self.assertLess(html.index('id="formRebootSchedule"'), html.index('id="btnWizardReset"'))
        self.assertIn('id="formPassword"', tab('tab-security'))
        self.assertIn('id="secPolicyCard"', tab('tab-security'))
        self.assertIn('id="httpsCertCard"', tab('tab-security'))
        self.assertIn('id="formTuning"', tab('tab-security'))
        self.assertIn('data-service="motion-detection"', tab('tab-detect'))
        self.assertIn('id="formLocalRec"', tab('tab-record'))
        self.assertIn('id="formTimelapse"', tab('tab-record'))
        self.assertIn('id="fwuFile"', tab('tab-backup')); self.assertNotIn('id="fwuFile"', tab('tab-system'))
        for t in tabs:
            self.assertEqual(html.count('id="%s"' % t), 1, t)
        ids = re.findall(r'\bid=["\']([^"\']+)["\']', html.split('<script>')[0])
        dup = sorted({i for i in ids if ids.count(i) > 1})
        self.assertEqual(dup, [])
        # every form that existed before the move is still there
        for form in ('formVideoAdvanced', 'formVideoSub', 'formAudioAdvanced', 'formISP', 'formIspTune', 'formMasks', 'formOrientation', 'formMQTT',
                     'formFrigateLive', 'formDetect', 'formTelegram', 'formSyslog', 'formNetwork',
                     'formTime', 'formTuning', 'formLeds', 'formRebootSchedule', 'preset_dropdown', 'fwuFile'):
            self.assertIn('id="%s"' % form, html)
        self.assertIn('network.cgi?part=settings', html)
        self.assertIn('data-src="backup.html"', html)

    def test_tools_menu_and_network_parts(self):
        index = (ROOT / 'www/index.html').read_text(encoding="utf-8")
        for gone in ('cgi-bin/sysusageinfo.cgi', 'cgi-bin/devinfo.cgi', 'data-target="cgi-bin/network.cgi"',
                     'cgi-bin/disk.cgi', 'data-target="backup.html"'):
            self.assertNotIn(gone, index)
        self.assertIn('data-target="diagnostics.html"', index)
        diag = (ROOT / 'www/diagnostics.html').read_text(encoding="utf-8")
        for src in ('sysusageinfo.cgi', 'devinfo.cgi', 'disk.cgi', 'network.cgi?part=diag'):
            self.assertIn(src, diag)
        net = (ROOT / 'www/cgi-bin/network.cgi').read_text(encoding="utf-8")
        self.assertLess(net.index('if [ "$NET_PART" = settings ]'), net.index('connections_text="$(capture_limited_output'))  # settings part skips the probes
        js = (ROOT / 'www/scripts/index.bundle.min.js').read_text(encoding="utf-8")
        self.assertIn('loadInto: loadInto,', js)
        self.assertNotIn('loadSubPage(', js)


class WebUiCss(unittest.TestCase):
    """The pages use one sheet, css/ui.pico.min.css (tests/test_css_bundle.py); the wizard keeps its own styles."""

    def test_wizard_has_its_own_styles(self):
        w = (ROOT / 'www/cgi-bin/wizard.cgi').read_text(encoding='utf-8')
        self.assertNotIn('ui.pico.min.css', w)
        self.assertNotIn('href="css/', w)                             # no sheet of the pages


class ServicesAndStatus(unittest.TestCase):
    def test_allstates_is_answered_without_a_script_name(self):
        # The Services page polls scripts.cgi?cmd=allstates with no script; the
        # handler used to sit inside the per-script branch, so it got the HTML
        # listing and every row stayed on "Loading...".
        s = (ROOT / 'www/cgi-bin/scripts.cgi').read_text(encoding="utf-8")
        self.assertLess(s.index('if [ "$F_cmd" = "allstates" ]'), s.index('if [ -n "$F_script" ]'))
        self.assertEqual(s.count('  emit_allstates_response\n'), 1)   # a single call site
        js = (ROOT / 'www/scripts/scripts.bundle.min.js').read_text(encoding="utf-8")
        self.assertIn("fetch('cgi-bin/scripts.cgi?cmd=allstates'", js)

    def test_service_status_conventions(self):
        # status: output + rc 0 = running, no output + rc 0 or rc 1 = stopped.
        cgi = (ROOT / 'www/cgi-bin/scripts.cgi').read_text(encoding="utf-8")
        self.assertEqual(cgi.count('elif [ "$status_rc" -eq 1 ]; then'), 2)
        for name in ('telegram-bot',):
            s = (ROOT / 'controlscripts' / name).read_text(encoding="utf-8")
            self.assertIn('[ "$1" = "status" ] || echo "You have to configure', s)
        r = run('PIDFILE=/nonexistent\n' + function('controlscripts/syslog-forward', 'status') + '\nstatus')
        self.assertEqual((r.returncode, r.stdout), (1, b''))
        ws = (ROOT / 'controlscripts/web-server').read_text(encoding="utf-8")
        self.assertIn('pidof httpfront', ws)

    def test_dashboard_gateway_is_the_live_default_route(self):
        fn = function('www/cgi-bin/state.cgi', 'get_live_gateway')
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / 'route'
            hdr = 'Iface\tDestination\tGateway \tFlags\tRefCnt\tUse\tMetric\tMask\t\tMTU\tWindow\tIRTT\n'
            for body, want in [('wlan0\t0001A8C0\t00000000\t0001\t0\t0\t0\t00FFFFFF\t0\t0\t0\n'
                                'wlan0\t00000000\t0101A8C0\t0003\t0\t0\t0\t00000000\t0\t0\t0\n', '192.168.1.1'),
                               ('wlan0\t0001A8C0\t00000000\t0001\t0\t0\t0\t00FFFFFF\t0\t0\t0\n', 'n/a')]:
                f.write_text(hdr + body)
                r = run(fn + '\nROUTE_PROC_FILE=%s; get_live_gateway' % shlex.quote(str(f)))
                self.assertEqual(r.stdout.decode().strip(), want)
        self.assertNotIn('get_cfg DEFAULT_GATEWAY', (ROOT / 'www/cgi-bin/state.cgi').read_text(encoding="utf-8"))

    def test_config_disabled_services_report_disabled(self):
        # memory-guard starts at boot but stays off until enabled in boot.conf:
        # status exits 3, shown as "Disabled", not as a problem.
        for name, var in (('memory-guard', 'MEM_GUARD_ENABLE'),):
            fn = function('controlscripts/' + name, 'status')
            for enable, want in (('0', 3), ('1', 0)):
                code = ('PIDFILE=/nonexistent\nis_truthy() { [ "$1" = 1 ]; }\n'
                        'load_config() { %s=%s; }\n' % (var, enable)) + fn + '\nstatus'
                self.assertEqual(run(code).returncode, want, (name, enable))
        cgi = (ROOT / 'www/cgi-bin/scripts.cgi').read_text(encoding="utf-8")
        self.assertEqual(cgi.count('state="disabled"'), 3)   # probe (x2) + fast path
        js = (ROOT / 'www/scripts/scripts.bundle.min.js').read_text(encoding="utf-8")
        self.assertIn("case 'disabled':", js)
        self.assertIn('state === "disabled") return false;', js)

    def test_page_audit_regressions(self):
        logs = (ROOT / 'www/logs.html').read_text(encoding="utf-8")
        self.assertIn('headers["X-CSRF-Token"] = token', logs)          # showlog POST was 403
        idx = (ROOT / 'www/scripts/index.bundle.min.js').read_text(encoding="utf-8")
        self.assertIn("cmd=list_presets&format=json", idx)               # empty text -> JSON error
        self.assertIn("cmd=load_preset&format=json", idx)
        self.assertIn('xhr.open("GET", "cgi-bin/state.cgi?cmd=hostname', idx)  # logout did nothing
        svc = (ROOT / 'www/scripts/scripts.bundle.min.js').read_text(encoding="utf-8")
        self.assertIn("cmd=source&script=", svc)                          # View opens a dialog
        self.assertNotIn("window.open(href, '_blank'", svc)
        cgi = (ROOT / 'www/cgi-bin/scripts.cgi').read_text(encoding="utf-8")
        self.assertIn('      source)\n', cgi)
        self.assertIn("-e 's/</\\&lt;/g'", cgi)                           # view page escapes markup
        health = (ROOT / 'www/cgi-bin/health.cgi').read_text(encoding="utf-8")
        self.assertIn('[ -x "/mnt/controlscripts/$_as_name" ] || continue', health)
        # Gateway parsing of the /proc/net/route fallback format.
        net = (ROOT / 'www/cgi-bin/network.cgi').read_text(encoding="utf-8")
        awk = re.search(r"default_gateway=\"\$\(printf '%s\\n' \"\$routes_text\" \| awk '(.*?)'\)\"", net).group(1)
        for text, want in (('Iface Destination Gateway\nwlan0 0.0.0.0 192.168.1.1 0003\n', '192.168.1.1'),
                           ('Destination Gateway Genmask\n0.0.0.0 192.168.1.1 0.0.0.0 UG\n', '192.168.1.1'),
                           ('default via 10.0.0.1 dev wlan0\n', '10.0.0.1')):
            r = subprocess.run(['awk', awk], input=text.encode(), capture_output=True)
            self.assertEqual(r.stdout.decode().strip(), want, text)
        # timeout shim resolves bare command names (busybox applet could not).
        for p in ('www/cgi-bin/func.cgi', 'scripts/common_functions.sh'):
            self.assertIn('_to_cmd="$(command -v "$1" 2>/dev/null)"', (ROOT / p).read_text(encoding="utf-8"))

    def test_allstates_fast_path(self):
        # Fast-path services must have a pidfile-only status(); the fast path
        # must agree with it (running iff the pidfile PID is alive).
        cgi = (ROOT / 'www/cgi-bin/scripts.cgi').read_text(encoding="utf-8")
        fast = re.search(r'FAST_PIDFILE_SERVICES=" ([^"]+) "', cgi).group(1).split()
        for name in fast:
            body = function('controlscripts/' + name, 'status')
            self.assertRegex(body, r'\$\{?(PIDFILE|PID_FILE)', name)
            self.assertNotRegex(body, r'(setconf|_status\b|_led |ir_cut|ir_led|motion_detection)', name)
        code = '\n'.join(function('www/cgi-bin/scripts.cgi', f) for f in
                         ('parse_script_capabilities', 'boot_conf_flag', 'fast_pidfile_state'))
        code = ('cd %s\n' % shlex.quote(str(ROOT))) + re.search(r'^FAST_PIDFILE_SERVICES=.*$', cgi, re.M).group(0) + '\n' + code
        code += '\n_svc_pid_uptime() { _svc_uptime_s=7; }\n'
        with tempfile.TemporaryDirectory() as d:
            live, dead = Path(d) / 'live.pid', Path(d) / 'dead.pid'
            live.write_text('%d\n' % os.getpid()); dead.write_text('999999\n')
            for pidfile, want in ((live, 'running 1 7'), (dead, 'stopped 0 -1'), (Path(d) / 'none', 'stopped 0 -1')):
                r = run(code + '\nparse_script_capabilities controlscripts/ftp-server; script_pidfile=%s; state=unknown; running=0; uptime_s=-1;'
                        ' fast_pidfile_state ftp-server; echo "$state $running $uptime_s"' % shlex.quote(str(pidfile)))
                self.assertEqual(r.stdout.decode().strip(), want, (pidfile, r.stderr))
            r = run(code + '\nparse_script_capabilities controlscripts/auto-night-detection; fast_pidfile_state auto-night-detection; echo "rc=$?"')
            self.assertEqual(r.stdout.decode().strip(), 'rc=1')

    def test_allstates_payload_and_caps_cache(self):
        cgi = (ROOT / 'www/cgi-bin/scripts.cgi').read_text(encoding="utf-8")
        names = ['is_valid_script_name', '_svc_read_uptime_s', '_svc_pid_uptime', 'parse_script_capabilities',
                 'read_first', 'kv_value', 'fast_toggle_state', 'boot_conf_flag', 'fast_pidfile_state',
                 'ensure_caps_cache', 'generate_allstates_payload']
        code = re.search(r'^FAST_PIDFILE_SERVICES=.*$', cgi, re.M).group(0) + '\n'
        code += '\n'.join(function('www/cgi-bin/scripts.cgi', n) for n in names)
        code += '\nrun_status_probe() { echo "PROBED $1" >&2; return 1; }\n'
        with tempfile.TemporaryDirectory() as d:
            env = 'SCRIPT_HOME=%s; AUTOSTART_DIR=%s; CAPS_CACHE_FILE=%s/caps\n' % (
                shlex.quote(str(ROOT / 'controlscripts')), shlex.quote(d), shlex.quote(d))
            r = run(env + code + '\ngenerate_allstates_payload')
            data = json.loads(r.stdout)
            self.assertEqual(len(data['services']), len(list((ROOT / 'controlscripts').iterdir())))
            self.assertNotIn(b'PROBED', r.stderr)          # every script is on a fast path
            caps = (Path(d) / 'caps').read_text(encoding="utf-8")
            self.assertIn('rtsp-h26x 1 1 1 /var/run/v4l2rtspserver.pid', caps)
            r2 = run(env + code + '\nparse_script_capabilities() { echo REPARSED >&2; }\ngenerate_allstates_payload')
            self.assertEqual(json.loads(r2.stdout), data)
            self.assertNotIn(b'REPARSED', r2.stderr)      # cache reused
        # The fast toggle paths read the same files as common_functions.sh.
        cf = (ROOT / 'scripts/common_functions.sh').read_text(encoding="utf-8")
        for f in ('/sys/user-gpio/ir-led', '/var/run/ircut', '/var/run/vday', '/sys/class/leds/$2/brightness',
                  '/mnt/bin/setconf -g p'):
            self.assertIn(f, cf)

    def test_statusline_reports_wifi_quality(self):
        fn = function('www/cgi-bin/state.cgi', 'get_wifi_quality')
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / 'wireless'
            hdr = ('Inter-| sta-|   Quality        |   Discarded packets               | Missed | WE\n'
                   ' face | tus | link level noise |  nwid  crypt   frag  retry   misc | beacon | 22\n')
            cases = [(' wlan0: 0000   86.   78.    0.       0      0      0      0      0        0\n'
                      ' wlan1: 0000    0.    0.    0.       0      0      0      0      0        0\n', '86 wlan0'),
                     (' wlan1: 0000    0.    0.    0.       0      0      0      0      0        0\n', 'null '),
                     (' wlan1: 0000   40.   30.    0.       0      0      0      0      0        0\n', '40 wlan1'),
                     (' wlan0: 0000  120.   78.    0.       0      0      0      0      0        0\n', '100 wlan0'),
                     ('', 'null ')]
            for body, want in cases:
                f.write_text(hdr + body)
                r = run('. %s\n' % (ROOT / 'scripts/wifi-signal.sh') + fn + '\nWIFI_PROC_FILE=%s; get_wifi_quality; echo "$wifi_qual_json $wifi_iface_json"' % shlex.quote(str(f)))
                self.assertEqual(r.stdout.decode().strip('\n'), want, body)
        s = state_text('www/cgi-bin/state.cgi')
        self.assertIn('\\"wifi_qual\\":$wifi_qual_json', s)


class ActionCommandFiles(unittest.TestCase):
    """action.cgi only reads the file of the requested command (scripts/action.d)."""

    ARM = re.compile(r'^ {4,5}([^ #()\n][^()\n]*)\)[ \t]*$', re.M)

    def routes(self):
        cgi = (ROOT / 'www/cgi-bin/action.cgi').read_text(encoding="utf-8")
        block = cgi[cgi.index('Each command lives in scripts/action.d'):]
        block = block[:block.index('  fi\n')]
        out = {}
        for pats, group in re.findall(r'^    ([^ *][^)]*)\)\n      _action_group=([a-z]+) ;;$', block, re.M):
            for p in pats.split('|'):
                self.assertNotIn(p, out, p)
                out[p] = group
        return out

    def test_every_command_is_routed_to_the_file_that_has_it(self):
        routes = self.routes()
        found = {}
        for f in sorted((ROOT / 'scripts/action.d').glob('*.sh')):
            for pats in self.ARM.findall(f.read_text(encoding="utf-8")):
                for p in pats.split('|'):
                    self.assertNotIn(p, found, p)
                    found[p] = f.stem
        self.assertEqual(found, routes)
        self.assertGreater(len(routes), 80)

    def test_no_command_left_in_action_cgi(self):
        cgi = (ROOT / 'www/cgi-bin/action.cgi').read_text(encoding="utf-8")
        main = cgi[cgi.index('if [ -n "$F_cmd" ]; then'):]
        # only the routing patterns are left: each one is followed by its group
        # the GET response cache keys (`GET:md_zones_info:0|...)`) are case arms too, but never routes: a command
        # name has no ':'
        arms = [a for a in self.ARM.findall(main) if ':' not in a]
        self.assertEqual(len(arms), main.count('      _action_group='))
        self.assertNotIn('    showlog)\n      if', main)
        self.assertIn('. "/mnt/scripts/action.d/$_action_group.sh"', main)
        # the checks run before any command file is read
        self.assertLess(main.index('csrf_check'), main.index('_action_group='))

    def test_files_parse_with_the_camera_shell(self):
        for f in sorted((ROOT / 'scripts/action.d').glob('*.sh')):
            r = subprocess.run(['sh', '-n', str(f)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, (f.name, r.stderr))

    @unittest.skipUnless(shutil.which('busybox'), 'busybox')
    def test_read_commands_answer_through_their_file(self):
        with tempfile.TemporaryDirectory() as d:
            mnt = Path(d) / 'mnt'
            shutil.copytree(ROOT / 'www', mnt / 'www')
            shutil.copytree(ROOT / 'scripts', mnt / 'scripts')
            (mnt / 'config').mkdir()
            (mnt / 'config/pttvolume.conf').write_text('55\n')
            cgi = mnt / 'www/cgi-bin/action.cgi'
            cgi.write_text(cgi.read_text(encoding="utf-8").replace('/mnt/', str(mnt) + '/'))
            audio = mnt / 'scripts/action.d/audio.sh'
            audio.write_text(audio.read_text(encoding="utf-8").replace('/mnt/', str(mnt) + '/'))
            def get(q):
                env = dict(os.environ, REQUEST_METHOD='GET', QUERY_STRING=q, REMOTE_ADDR='127.0.0.%d' % (len(q) % 200 + 2))
                return subprocess.run(['busybox', 'sh', str(cgi)], cwd=d, env=env, capture_output=True,
                                      text=True, timeout=20).stdout
            self.assertIn('"message":"55"', get('cmd=get_ptt_vol&format=json'))
            self.assertIn('"zones":[]', get('cmd=md_zones_info&format=json'))
            self.assertIn('"ssid"', get('cmd=wifi_get_ssid&format=json'))


if __name__ == '__main__':
    unittest.main()
