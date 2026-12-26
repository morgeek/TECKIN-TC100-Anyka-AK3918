"""Bounded host regressions. No camera, network or root privileges required.
Domain siblings: test_regressions_webui.py, test_regressions_net.py.
"""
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


class Regressions(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='tc100-test-')
        self.base = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_all_shell_and_javascript_syntax(self):
        shells, scripts = 0, 0
        for path in ROOT.rglob('*'):
            # .claude/ holds local agent worktrees (not in git): their copies are checked where they come from
            if '.git' in path.parts or '.claude' in path.parts or not path.is_file():
                continue
            if path.read_bytes().startswith(b'#!/bin/sh'):
                r = subprocess.run(['/bin/sh', '-n', str(path)], capture_output=True)
                self.assertEqual(r.returncode, 0, (path, r.stderr))
                shells += 1
        for path in (ROOT / 'www/scripts').glob('*.js'):
            r = subprocess.run(['node', '--check', str(path)], capture_output=True)
            self.assertEqual(r.returncode, 0, (path, r.stderr))
            scripts += 1
        self.assertGreaterEqual(shells, 88)
        self.assertGreaterEqual(scripts, 5)

    def test_frontend_behaviour(self):
        r = subprocess.run(['node', str(ROOT / 'tests/frontend.test.js')], capture_output=True, timeout=8)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_settings_save_contract(self):
        r = subprocess.run(['node', str(ROOT / 'tests/settings-save.test.js')], capture_output=True, timeout=8)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_profile_reply_reports_real_restart_result(self):
        code = function('scripts/action-stream.sh', 'ui_finalize_stream_apply')
        code += '''\nwants_json_response() { return 0; }; json_body_err() { printf '{"ok":false,"error":"%s"}\\n' "$1"; };\n'''
        for rc in [0, 1]:
            r = run(code + 'finalize_stream_apply() { echo "diagnostic"; return ' + str(rc) + '; }; ui_finalize_stream_apply test')
            result = json.loads(r.stdout)
            self.assertEqual(result['ok'], rc == 0)
            self.assertEqual(r.returncode, rc)
            if rc == 0:
                self.assertEqual(result['restart'], 'verified')

    def test_video_audio_write_failure_never_reports_success(self):
        for command in ('set_video_params', 'conf_audioin'):
            block = action_arm(command).replace('/mnt/bin/rwconf', 'rwconf')
            code = function('www/cgi-bin/action.cgi', 'sanitize_int_range') + '\n'
            code += 'rwconf() { return 1; }; wants_json_response() { return 0; }; schedule_rtsp_restart() { echo RESTART; };\n'
            code += '''json_body_err() { printf '{"ok":false,"error":"%s"}\\n' "$1"; }; json_body_ok() { echo SUCCESS; };\n'''
            r = run(code + 'case ' + command + ' in\n' + block + '\nesac')
            self.assertFalse(json.loads(r.stdout)['ok'], r.stdout)
            self.assertNotIn(b'RESTART', r.stdout)

    def test_ini_loader_preserves_sections_and_literal_values(self):
        ini = self.base / 'rtsp.conf'
        ini.write_text('volume=7\nsamplerate=16000\n[0]\ncodec=2\nfps=19\n[1]\ncodec=0\nfps=6\n[2]\ncodec=4\n[3]\ncodec=17\n')
        plain = self.base / 'boot.conf'
        plain.write_text('VALUE=$(printf unsafe)\nPORT=555')
        code = function('www/cgi-bin/state.cgi', 'load_conf_file') + '\n' + function('www/cgi-bin/state.cgi', 'get_cfg')
        code += '\nload_conf_file ' + shlex.quote(str(ini)) + '\nload_conf_file ' + shlex.quote(str(plain))
        code += '\nprintf "%s|%s|%s|%s|%s|%s|%s" "$C_volume" "$C_0_codec" "$C_1_fps" "$C_2_codec" "$C_3_codec" "$C_VALUE" "$C_PORT"'
        self.assertEqual(run(code).stdout, b'7|2|6|4|17|$(printf unsafe)|555')

    def test_fullconfig_reads_actual_ini_video_and_audio(self):
        cfg = self.base / 'config'
        cfg.mkdir()
        data = (ROOT / 'config/rtspserver.conf.dist').read_text(encoding="utf-8").replace('volume=10', 'volume=7').replace('fps=15', 'fps=19').replace('brmode=1', 'brmode=0').replace('imageflip=0', 'imageflip=1')
        (cfg / 'rtspserver.conf').write_text(data)
        (cfg / 'hostname.conf').write_text('# comment\ncam-test\n')
        (cfg / 'timezone.conf').write_text('UTC+2\n')
        (cfg / 'ntp_srv.conf').write_text('ntp.example.net\n')
        (cfg / 'recording.conf').write_text('rec_postrecord_sec=7\nrec_file_duration_sec=90\nrec_reserverd_disk_mb=512\nrec_motion_activated=1\n')
        body = (ROOT / 'scripts/state.d/fullconfig.sh').read_text(encoding="utf-8")
        body = body.replace('/mnt/config', str(cfg)).replace('/proc/sys/kernel/hostname', str(self.base / 'hostname'))
        helpers = '\n'.join(function('www/cgi-bin/state.cgi', name) for name in ['load_conf_file', 'load_conf_files', 'read_single_config', 'get_cfg', 'read_rtsp_stream_summary', 'sanitize_int', 'truthy_flag', 'codec_name', 'cfg_int', 'codec_name_to'])
        helpers += '\n' + function('www/cgi-bin/func.cgi', 'json_escape')
        helpers += '\ndetect_primary_ip() { :; }; read_reboot_epoch() { :; }; get_perf_profile() { echo balanced; }; hostname() { echo fixture; };\n'
        r = run(helpers + body)
        self.assertEqual(r.returncode, 0, r.stderr)
        result = json.loads(r.stdout)
        self.assertEqual(result['video']['main']['fps'], 15)        # 19 is not one of 10/12/15/20/25: 15
        self.assertEqual(result['video']['sub']['fps'], 15)
        self.assertEqual(result['video']['main']['format'], '0')
        self.assertEqual(result['video']['main']['codec'], 2)
        self.assertEqual(result['video']['sub']['height'], 360)
        self.assertEqual(result['audio']['volume'], 7)
        self.assertEqual(result['audio']['codec_main'], 17)
        self.assertEqual(result['audio']['codec_sub'], 17)
        self.assertEqual(result['video']['flip'], 1)
        self.assertEqual(result['recording']['postrec'], 7)
        self.assertEqual(result['recording']['maxduration'], 90)
        self.assertEqual(result['system']['hostname'], 'cam-test')
        self.assertEqual(result['system']['timezone'], 'UTC+2')
        self.assertEqual(result['system']['ntp_server'], 'ntp.example.net')

    def test_stream_summary_exposes_codec_names(self):
        code = function('www/cgi-bin/state.cgi', 'read_rtsp_stream_summary')
        code += '\n' + function('www/cgi-bin/state.cgi', 'sanitize_int')
        code += '\n' + function('www/cgi-bin/state.cgi', 'codec_name') + '\n' + function('www/cgi-bin/state.cgi', 'cfg_int')
        code += '\n' + function('www/cgi-bin/state.cgi', 'codec_name_to')
        code += '\nC_0_codec=2; C_1_codec=0'
        code += '\nread_rtsp_stream_summary; printf "%s|%s" "$codec0_name" "$codec1_name"'
        self.assertEqual(run(code).stdout, b'H265|H264')

    def test_mqtt_health_flags_always_include_discovery_boolean(self):
        cfg = self.base / 'config'
        cfg.mkdir()
        (cfg / 'boot.conf').write_text('SECURITY_HARDENING_MODE=0\n')
        (cfg / 'mqtt.conf').write_text('MQTT_ENABLE=1\nMQTT_HA_DISCOVERY_ENABLE=1\n')
        code = function('www/cgi-bin/func.cgi', 'read_conf_value') + '\n' + function('www/cgi-bin/func.cgi', 'conf_get') + '\n'
        flags = function('www/cgi-bin/state.cgi', 'get_security_and_mqtt_flags')
        flags = flags.replace('/mnt/config', str(cfg)).replace('/tmp/mqtt_last_pub.status', str(self.base / 'missing-status'))
        code += flags + '\nget_security_and_mqtt_flags; printf "%s|%s" "$mqtt_enabled" "$mqtt_discovery"'
        self.assertEqual(run(code).stdout, b'1|1')

    def test_service_status_fails_when_pidfile_is_absent(self):
        missing = shlex.quote(str(self.base / 'missing.pid'))
        for path in ['controlscripts/mqtt-bridge', 'controlscripts/onvif']:
            code = function(path, 'status') + '\nPIDFILE=' + missing + '; status'
            result = run(code)
            self.assertEqual(result.returncode, 1, path)
            self.assertEqual(result.stdout, b'', path)

    def test_service_start_does_not_capture_daemon_output_through_a_pipe(self):
        # A service that backgrounds a daemon inherits a $(...) pipe and keeps it
        # open; scripts.cgi then never returned (seen on ftp-server, 2026-10-11).
        s = (ROOT / 'www/cgi-bin/scripts.cgi').read_text(encoding="utf-8")
        start = s[s.index('      start)'):s.index('      disable)')]
        self.assertNotIn('$(sh "$SCRIPT_HOME/$script" start', start)
        self.assertIn('</dev/null >"$_start_out" 2>&1', start)
        svc = self.base / 'svc'
        svc.write_text('#!/bin/sh\nsleep 30 &\necho started\n')
        out = self.base / 'start.out'
        code = 'sh ' + shlex.quote(str(svc)) + ' start </dev/null >' + shlex.quote(str(out)) + ' 2>&1; cat ' + shlex.quote(str(out))
        result = subprocess.run(['sh', '-c', code], capture_output=True, timeout=10)
        self.assertEqual(result.stdout, b'started\n')


    def test_isp_tune_helpers_validate_and_report(self):
        conf, boot, status = self.base / 'isp_tune.conf', self.base / 'boot.conf', self.base / 'status'
        conf.write_text((ROOT / 'config/isp_tune.conf.dist').read_text(encoding="utf-8"))
        boot.write_text('ISP_TUNE=1\n')
        status.write_text('BRIGHTNESS=20\nPOWER_HZ=50\nEXPOSURE_NOW=450\nEXPOSURE_ORIG=1125\n')
        env = 'ISP_TUNE_CONF=%s ISP_TUNE_BOOT=%s ISP_TUNE_STATUS=%s\n' % tuple(shlex.quote(str(x)) for x in (conf, boot, status))
        lib = env + function('scripts/common_functions.sh', 'rewrite_config') + '\nsync() { :; }\n' + (ROOT / 'scripts/isp-tune.sh').read_text(encoding="utf-8")
        for key, val, ok in [('BRIGHTNESS', '20', '20'), ('BRIGHTNESS', '-50', '-50'), ('BRIGHTNESS', '51', None),
                             ('BRIGHTNESS', '1x', None), ('HUE', '', '0'), ('POWER_HZ', '60', '60'), ('POWER_HZ', '55', None),
                             ('EXPOSURE_MAX_PCT', '0', ''), ('EXPOSURE_MAX_PCT', '9', None), ('EXPOSURE_MAX_PCT', '40', '40'),
                             ('MASK1', '', ''), ('MASK2', '05,0,50,40', '5,0,50,40'), ('MASK3', '50,0,10,40', None),
                             ('MASK4', '0,0,101,40', None), ('MASK1', '0,0,50', None), ('MASK1', '1,2,3,4;reboot', None),
                             ('MASK_COLOR', 'white', 'white'), ('MASK_COLOR', 'mosaic', None)]:
            r = run(lib + '\nisp_tune_norm %s %s; echo "rc=$?"' % (key, shlex.quote(val)))
            out = r.stdout.decode().split('\n')
            if ok is None:
                self.assertIn('rc=1', out, (key, val))
            else:
                self.assertEqual(out[0], ok, (key, val)); self.assertIn('rc=0', out)
        self.assertEqual(run(lib + '\nisp_tune_set CONTRAST -12; isp_tune_set EXPOSURE_MAX_PCT 30; isp_tune_set HUE 99; echo "rc=$?"').stdout.strip(), b'rc=1')
        data = json.loads(run(lib + '\nisp_tune_json').stdout)
        self.assertEqual(data['enabled'], 1)
        self.assertEqual(data['conf']['CONTRAST'], -12)
        self.assertEqual(data['conf']['EXPOSURE_MAX_PCT'], 30)
        self.assertIsNone(data['conf']['POWER_HZ'])
        self.assertEqual(data['applied'], {'BRIGHTNESS': 20, 'POWER_HZ': 50, 'EXPOSURE_NOW': 450, 'EXPOSURE_ORIG': 1125})

    def test_isp_tune_mqtt_discovery_is_valid_json(self):
        s = (ROOT / 'scripts/mqtt.d/discovery.sh').read_text(encoding="utf-8")
        block = s[s.index('  # Live image tuning (number/select/switch).'):s.index('  # Maintenance Entities (Buttons/Select)')]
        json_escape = function('www/cgi-bin/func.cgi', 'json_escape')
        code = (json_escape + '\nisp_tune_json() { :; }\nout=' + shlex.quote(str(self.base / 'disc')) +
                '\npublish_discovery_config() { printf "%s\\t%s\\n" "$1" "$2" >> "$out"; }\n'
                'MQTT_TOPIC_ROOT=cam/x; discovery_prefix=homeassistant; node_id=cam_x; device_name_json=Cam; device_id_json=cam_x\n'
                'cmd_json=cam/x/command; avail_topic_json=cam/x/availability\n')
        r = run(code + block)
        self.assertEqual(r.returncode, 0, r.stderr)
        lines = (self.base / 'disc').read_text(encoding="utf-8").strip().split('\n')
        self.assertEqual(len(lines), 9)   # 7 numbers + anti-flicker select + switch
        for line in lines:
            topic, payload = line.split('\t', 1)
            d = json.loads(payload)
            self.assertEqual(d['stat_t'], 'cam/x/isp/state', topic)
            if '/select/' in topic:
                self.assertTrue(topic.endswith('/isp_power_hz/config'), topic)
                self.assertEqual(d['options'], ['unchanged', '50', '60', 'auto'])
                cmd = d['cmd_tpl'].replace('{{ value }}', '50')
                self.assertEqual(json.loads(cmd), {'cmd': 'isp_power_hz', 'value': '50'})
            elif '/number/' in topic:
                cmd = d['cmd_tpl'].replace('{{ value | int }}', '7')
                self.assertTrue(json.loads(cmd)['cmd'].startswith('isp_'))
        sw = json.loads([l for l in lines if '/switch/' in l][0].split('\t', 1)[1])
        self.assertEqual(json.loads(sw['pl_on']), {'cmd': 'isp_tune', 'value': 'on'})

    def test_diagnostic_discovery_is_valid_json(self):
        s = (ROOT / 'scripts/mqtt.d/discovery.sh').read_text(encoding="utf-8")
        block = s[s.index('  # --- Diagnostics (value_json.diag'):s.index('  # --- Elite Integration Entities ---')]
        code = ('out=' + shlex.quote(str(self.base / 'diag')) +
                '\npublish_discovery_config() { printf "%s\\t%s\\n" "$1" "$2" >> "$out"; }\n'
                'discovery_prefix=homeassistant; node_id=cam_x; device_name_json=Cam; device_id_json=cam_x\n'
                'health_topic_json=cam/x/health; avail_topic_json=cam/x/availability\n')
        r = run(code + block)
        self.assertEqual(r.returncode, 0, r.stderr)
        lines = (self.base / 'diag').read_text(encoding="utf-8").strip().split('\n')
        self.assertEqual(len(lines), 20)   # 14 sensors + 3 binary sensors
        for line in lines:
            topic, payload = line.split('\t', 1)
            d = json.loads(payload)
            self.assertEqual(d['stat_t'], 'cam/x/health', topic)
            self.assertIn('value_json.diag.', d['val_tpl'])
            self.assertEqual(d['dev']['ids'], ['cam_x'])
        ur = json.loads([l for l in lines if 'unexpected_restart/' in l][0].split('\t', 1)[1])
        self.assertEqual(ur['val_tpl'], '{{ "ON" if value_json.diag.last_boot == "unexpected" else "OFF" }}')
        self.assertEqual(ur['dev_cla'], 'problem')
        sd = json.loads([l for l in lines if 'sd_problem' in l][0].split('\t', 1)[1])
        self.assertEqual(sd['val_tpl'], '{{ "ON" if value_json.diag.sd_problem == 1 else "OFF" }}')

    def test_diag_payload_is_valid_json(self):
        fn = function('scripts/mqtt-bridge.sh', 'build_diag_payload')
        prelude = 'wifi_signal_read() { WIFI_DBM=-45; WIFI_QUAL=70; }; mock_meminfo="MemAvailable: 21500 kB"; '
        r = run(prelude + fn + '\nnow_ts=$(date +%s); build_diag_payload; printf "%s" "$diag_payload"')
        d = json.loads(r.stdout)
        for k in ('wifi_rssi_dbm', 'mem_available_kb', 'sound_db', 'light_level', 'sd_problem', 'last_boot', 'unexpected_restarts', 'rtsp_clients'):
            self.assertIn(k, d)

    def test_rtsp_probe_accepts_digest_challenge(self):
        reply = self.base / 'rtsp-reply'
        reply.write_bytes(b'RTSP/1.0 401 Unauthorized\r\nWWW-Authenticate: Digest realm="LIVE555"\r\n\r\n')
        code = function('scripts/state.d/integrationtest.sh', 'rtsp_describe_local_ok')
        code += '\nRTSP_REPLY=' + shlex.quote(str(reply)) + '; export RTSP_REPLY; nc() { cat "$RTSP_REPLY"; }; rtsp_describe_local_ok video0_unicast 554 root pass 2'
        self.assertEqual(run(code).returncode, 0)

    def test_audio_write_targets_audio_not_video(self):
        # the arm itself (its own file), not a span of the joined command files: that span outgrew a single argument
        # of /bin/bash -c (E2BIG, 128 KiB) once system.sh grew (3.2.1)
        block = action_arm('conf_audioin').replace('/mnt/bin/rwconf', 'rwconf')
        args = self.base / 'rwconf-args'
        code = function('www/cgi-bin/action.cgi', 'sanitize_int_range') + '\n'
        code += 'rwconf() { printf "%s\\n" "$@" > ' + shlex.quote(str(args)) + '; };\n'
        code += 'wants_json_response() { return 0; }; schedule_rtsp_restart() { :; }; json_body_ok() { echo OK; };\n'
        code += 'F_samplerate=16000; F_audioinVol=7; F_audioCodec0=17;\ncase conf_audioin in\n' + block + '\nesac'
        r = run(code)
        self.assertEqual(r.stdout, b'OK\n', r.stderr)
        values = args.read_text(encoding="utf-8").splitlines()[2:]
        writes = [tuple(values[i:i+3]) for i in range(0, len(values), 3)]
        self.assertEqual(writes, [(' ', 'volume', '7')])


    def test_motion_form_fields_are_read(self):
        # Settings → Motion & Sound posts these names; conf_motiondetect read
        # motionBlink (a name the form never sends) and ignored the sound fields.
        html = (ROOT / 'www/settings.html').read_text(encoding="utf-8")
        form = html[html.index('id="formDetect"'):html.index('</form>', html.index('id="formDetect"'))]
        names = set(re.findall(r'name="([^"]+)"', form))
        cgi = action_cgi_text()
        handler = cgi[cgi.index('    conf_motiondetect)'):cgi.index('    ;;', cgi.index('    conf_motiondetect)'))]
        for n in names:
            self.assertIn('F_' + n, handler, n)


    def test_removed_features_stay_removed(self):
        # Removed in 2.1.9 (unused with Frigate, or needing internet): the old
        # ffmpeg recorder, timelapse, motion mail and snapshots, ONVIF event
        # push. (audio_stream.cgi came back for 3.0: the microphone through ALSA.)
        # (controlscripts/recording came back for 3.0: it switches the recorder inside tc100_rtsp, no ffmpeg.)
        # (the timelapse came back for 3.5 as a new, SD-card-only design: scripts/timelapse.sh, TIMELAPSE-01.)
        for rel in ('controlscripts/motion-mail',
                    'controlscripts/motion-snapshot', 'scripts/sendPictureMail.sh',
                    'scripts/onvif-notify.sh', 'bin/ffmpeg-min-recorder'):
            self.assertFalse((ROOT / rel).exists(), rel)
        self.assertNotIn('onvif-notify', (ROOT / 'scripts/motion-event.sh').read_text(encoding="utf-8"))
        self.assertNotIn('sendPictureMail', (ROOT / 'scripts/detectionOn.sh').read_text(encoding="utf-8"))


    def test_install_config_missing_and_existing(self):
        cfg = self.base / 'test.conf'
        cfg.with_suffix('.conf.dist').write_text('VALUE=1\n')
        code = function('scripts/common_functions.sh', 'install_config') + '\n'
        code += function('scripts/common_functions.sh', 'install_config_cached') + '\n'
        code += 'install_config_cached ' + shlex.quote(str(cfg))
        self.assertEqual(run(code).returncode, 0)
        cfg.write_text('CUSTOM=2\n')
        stamp = cfg.stat().st_mtime_ns
        self.assertEqual(run(code).returncode, 0)
        self.assertEqual(cfg.read_text(encoding="utf-8"), 'CUSTOM=2\n')
        self.assertEqual(cfg.stat().st_mtime_ns, stamp)

    def test_config_rewrite_noop_and_duplicate_keys(self):
        cfg = self.base / 'test.conf'
        code = function('scripts/common_functions.sh', 'rewrite_config')
        code += '\nsync() { echo SYNC; }; rewrite_config ' + shlex.quote(str(cfg)) + ' KEY 1'
        cfg.write_text('# unchanged comment\n  KEY=1\nOTHER=2\n')
        stamp = cfg.stat().st_mtime_ns
        r = run(code)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout, b'')
        self.assertEqual(cfg.stat().st_mtime_ns, stamp)
        cfg.write_text('KEY=1\nKEY=2\n')
        r = run(code)
        self.assertEqual(r.stdout, b'SYNC\n')
        self.assertEqual(cfg.read_text(encoding="utf-8"), 'KEY=1\nKEY=1\n')

    def guard_code(self):
        token = self.base / 'csrf_token'
        token.write_text('aabbcc\n')
        return function('www/cgi-bin/func.cgi', 'csrf_guard').replace('/tmp/csrf_token', str(token)) + '\n' + function('www/cgi-bin/func.cgi', 'mutation_guard')

    def test_mutations_require_post_and_token(self):
        for method, token, marker in [('GET', 'aabbcc', b'405'), ('POST', '', b'403'), ('POST', 'aabbcc', b'PASSED')]:
            with self.subTest(method=method, token=token):
                r = run(self.guard_code() + '\nREQUEST_METHOD=' + method + '; HTTP_X_CSRF_TOKEN=' + shlex.quote(token) + '; mutation_guard; echo PASSED')
                self.assertIn(marker, r.stdout)
                if marker != b'PASSED':
                    self.assertNotIn(b'PASSED', r.stdout)

    def editor(self, data, length=None, method='POST'):
        s = (ROOT / 'www/cgi-bin/configeditor.cgi').read_text(encoding="utf-8")
        a, b = s.index('if [ -r /mnt/www/cgi-bin/func.cgi ]'), s.index('CONFIG_ROOT=')
        prelude = 'timeout() { :; }; . ' + shlex.quote(str(ROOT / 'www/cgi-bin/func.cgi')) + '\n'
        prelude += 'rate_limit_check() { :; }; audit_log_event() { :; }; sync() { :; };\n'
        prelude += self.guard_code() + '\n'
        s = s[:a] + prelude + s[b:]
        s = s.replace('/mnt/config', str(self.base)).replace('/tmp/configeditor-', str(self.base / 'configeditor-'))
        env = dict(os.environ, REQUEST_METHOD=method, QUERY_STRING='cmd=save&file=boot.conf',
                   CONTENT_LENGTH=str(len(data) if length is None else length), HTTP_X_CSRF_TOKEN='aabbcc',
                   CONFIG_TX_LIB=str(ROOT / 'scripts/config-transaction.sh'),
                   TC100_SECRET_MODES=str(ROOT / 'scripts/secret-modes.sh'),
                   TC100_CFG_LOCK_LIB=str(ROOT / 'scripts/cfg-lock.sh'), CFG_LOCK_DIR=str(self.base))
        return run(s, data, env)

    def test_editor_preserves_exact_body_and_bounded_backup(self):
        cfg = self.base / 'boot.conf'
        cfg.write_text('ORIGINAL=1\n')
        body = b'# comment\nLIGHTWEIGHT_MODE=1\n'
        r = self.editor(body)
        self.assertIn(b'"ok":true', r.stdout, (r.stdout, r.stderr))
        self.assertEqual(cfg.read_bytes(), body)
        self.assertEqual((self.base / 'configeditor-backup-boot.conf').read_bytes(), b'ORIGINAL=1\n')
        stamp = cfg.stat().st_mtime_ns
        r = self.editor(body)
        self.assertIn(b'Unchanged', r.stdout)
        self.assertEqual(cfg.stat().st_mtime_ns, stamp)
        self.assertEqual(len(list(self.base.glob('configeditor-backup-*'))), 1)
        self.assertFalse(list(self.base.glob('*.lock')))

    def test_editor_rejects_truncation_invalid_syntax_get_and_oversize(self):
        cfg = self.base / 'boot.conf'
        original = b'ORIGINAL=1\n'
        for body, length, method, marker in [
            (b'NEW=2\n', 20, 'POST', b'Incomplete'),
            (b"KEY='unterminated\n", None, 'POST', b'Invalid configuration syntax'),
            (b'NEW=2\n', None, 'GET', b'405'),
            (b'NEW=2\n', 65537, 'POST', b'Content too large')]:
            with self.subTest(marker=marker):
                cfg.write_bytes(original)
                r = self.editor(body, length, method)
                self.assertIn(marker, r.stdout, (r.stdout, r.stderr))
                self.assertEqual(cfg.read_bytes(), original)

    def test_config_transaction_rejects_all_files_before_commit(self):
        stage, target, backup = (self.base / name for name in ('stage', 'target', 'backup'))
        stage.mkdir(); target.mkdir()
        (stage / 'boot.conf').write_text((ROOT / 'config/boot.conf.dist').read_text(encoding="utf-8").replace('REBOOT_SCHEDULE_HOUR=4', 'REBOOT_SCHEDULE_HOUR=99'))
        (stage / 'mqtt.conf').write_text((ROOT / 'config/mqtt.conf.dist').read_text(encoding="utf-8").replace('MQTT_QOS=0', 'MQTT_QOS=9'))
        original_boot = 'REBOOT_SCHEDULE_HOUR=4\n'
        original_mqtt = 'MQTT_ENABLE=0\nMQTT_PORT=1883\nMQTT_QOS=0\n'
        (target / 'boot.conf').write_text(original_boot)
        (target / 'mqtt.conf').write_text(original_mqtt)
        code = '. ' + shlex.quote(str(ROOT / 'scripts/config-transaction.sh'))
        code += '; tc_commit_config_files ' + ' '.join(map(shlex.quote, [str(stage), str(target), str(backup), 'boot.conf mqtt.conf']))
        r = run(code)
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual((target / 'boot.conf').read_text(encoding="utf-8"), original_boot)
        self.assertEqual((target / 'mqtt.conf').read_text(encoding="utf-8"), original_mqtt)

    def test_config_transaction_commits_valid_candidates_and_ini_sections(self):
        stage, target, backup = (self.base / name for name in ('stage', 'target', 'backup'))
        stage.mkdir(); target.mkdir()
        for name in ('boot.conf', 'mqtt.conf'):
            (stage / name).write_text((ROOT / ('config/' + name + '.dist')).read_text(encoding="utf-8"))
            (target / name).write_text((ROOT / ('config/' + name + '.dist')).read_text(encoding="utf-8"))
        rtsp = self.base / 'rtsp.conf'
        rtsp.write_text((ROOT / 'config/rtspserver.conf.dist').read_text(encoding="utf-8"))
        code = '. ' + shlex.quote(str(ROOT / 'scripts/config-transaction.sh'))
        code += '; tc_set_flat ' + shlex.quote(str(stage / 'boot.conf')) + ' REBOOT_SCHEDULE_HOUR 5'
        code += '; tc_set_ini ' + shlex.quote(str(rtsp)) + ' 0 fps 12'
        code += '; tc_set_ini ' + shlex.quote(str(rtsp)) + ' root imageflip 1'
        code += '; tc_validate_candidate rtspserver.conf ' + shlex.quote(str(rtsp))
        code += '; tc_commit_config_files ' + ' '.join(map(shlex.quote, [str(stage), str(target), str(backup), 'boot.conf mqtt.conf']))
        code += '; printf "%s" "$TC_COMMIT_COUNT"'
        r = run(code)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout, b'1')
        self.assertIn('REBOOT_SCHEDULE_HOUR=5', (target / 'boot.conf').read_text(encoding="utf-8"))
        data = rtsp.read_text(encoding="utf-8")
        self.assertNotIn('0_fps=', data)
        self.assertRegex(data, r'(?s)\[0\].*?\nfps=12\n')
        self.assertIn('\nimageflip=1\n', data)

    def test_json_import_uses_real_config_keys_and_transaction(self):
        source = (ROOT / 'www/cgi-bin/config_exchange.cgi').read_text(encoding="utf-8")
        self.assertIn('FUNC_CGI_SKIP_BODY=1', source)
        self.assertIn('tc_commit_config_files', source)
        for expected in [
            '"0";"codec"', '"1";"fps"', '"2";"codec"', '"3";"codec"',
            '"imageflip"', '"RTSPLOGENABLED"', '"REC_LOCAL"', '"REC_WHEN"', '"REC_SEGMENT_SEC"',
            '"REC_RESERVE_MB"', '"REC_POSTROLL_SEC"', '"REC_OFFLINE_SEC"', '"REC_CLIENT"', '"REC_RING_KB"',
            '"LUMA_NIGHT"', '"DAYNIGHT_SOURCE"', '"NTFY_AUTH"', '"VOX_MODE"', '"TAMPER_HOLD_SEC"',
            '"WIFI_RESCUE_PSK"', '"MQTT_PASSWORD"', '"BRIGHTNESS"', '"BOOT_GUARD"']:
            self.assertIn(expected, source)
        # dead or removed settings must not come back
        for obsolete in ['"0_codec"', '"audioCodec0"', '"postrec";"record_post"', '"rec_postrecord_sec"',
                         '"rec_file_duration_sec"', '"rec_reserverd_disk_mb"', '"daynightlum"', '"nightdaylum"',
                         '"daynightawb"', '"nightdayawb"', 'PRIVACY_MODE']:
            self.assertNotIn(obsolete, source)
        self.assertIn('res && res.ok === true', (ROOT / 'www/backup.html').read_text(encoding="utf-8"))

    def config_exchange_code(self, entry='_ce_import'):
        names = ['_ce_cleanup', '_ce_fail', '_ce_truthy', '_ce_add_file',
                 '_ce_prepare_file', '_ce_row_table', '_ce_build_rows', '_ce_build_wpa', '_ce_export', '_ce_import']
        code = '. ' + shlex.quote(str(ROOT / 'scripts/config-transaction.sh')) + '\n'
        code += function('www/cgi-bin/func.cgi', 'urldecode') + '\n'
        code += 'json_body_err() { printf \'{"ok":false,"error":"%s","message":"%s"}\\n\' "$1" "$2"; }\n'
        code += '\n'.join(function('www/cgi-bin/config_exchange.cgi', name) for name in names)
        return code + '\n' + entry

    def exchange_env(self, cfg, **extra):
        env = dict(os.environ, CONFIG_ROOT=str(cfg), TC_CONFIG_ROOT=str(cfg), JSONFLAT=str(ROOT / 'scripts/jsonflat.awk'),
                   F_exclude_network='0', F_exclude_credentials='0', F_include_secrets='0')
        env.update(extra)
        return env

    def seed_config(self, names=None):
        cfg = self.base / 'config'; cfg.mkdir(exist_ok=True)
        for f in sorted((ROOT / 'config').glob('*.dist')):
            if names is None or f.name[:-5] in names:
                (cfg / f.name[:-5]).write_text(f.read_text(encoding="utf-8"))
        return cfg

    def import_json(self, cfg, doc, **extra):
        body = json.dumps(doc).encode()
        env = self.exchange_env(cfg, CONTENT_LENGTH=str(len(body)), **extra)
        r = run(self.config_exchange_code(), body, env, timeout=20)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_json_import_applies_sections_and_rejects_whole_invalid_batch(self):
        cfg = self.seed_config()
        good = {'video': {'main': {'fps': 12, 'bitrate': 1000}},
                'recording': {'segment_sec': 600, 'when': 'always'},
                'secrets': {'telegram_token': '123:abc$def'}}
        res = self.import_json(cfg, good)
        self.assertTrue(res['transactional'], res)
        rtsp = (cfg / 'rtspserver.conf').read_text(encoding="utf-8")
        self.assertRegex(rtsp, r'(?s)\[0\].*?\nbps=1000\n.*?\nfps=12\n')
        boot = (cfg / 'boot.conf').read_text(encoding="utf-8")
        self.assertIn('\nREC_SEGMENT_SEC=600\n', boot)
        self.assertIn('\nREC_WHEN=always\n', boot)
        self.assertIn("apiToken='123:abc$def'", (cfg / 'telegram.conf').read_text(encoding="utf-8"))

        before_rtsp = rtsp
        bad = {'video': {'main': {'fps': 10}}, 'recording': {'segment_sec': 2}}
        self.assertEqual(self.import_json(cfg, bad)['error'], 'VALIDATION_FAILED')
        self.assertEqual((cfg / 'rtspserver.conf').read_text(encoding="utf-8"), before_rtsp)

    def test_json_import_ignores_the_removed_web_mode_keys(self):
        # a backup made by an older version still carries boot.web_mode / boot.ultralite_port: it imports fine
        cfg = self.seed_config()
        res = self.import_json(cfg, {'boot': {'web_mode': 'full', 'ultralite_port': 8080, 'topology': 'dual'},
                                     'recording': {'segment_sec': 600}})
        self.assertTrue(res.get('ok'), res)
        boot = (cfg / 'boot.conf').read_text(encoding="utf-8")
        self.assertIn('\nREC_SEGMENT_SEC=600\n', boot)
        self.assertNotIn('WEB_MODE', boot)
        self.assertNotIn('ULTRALITE_HTTP_PORT', boot)

    def test_camera_https_only_through_httpsd(self):
        # The web server itself serves plain HTTP on port 80 only. Since 3.2.1 (owner, 2026-11-28) the camera may serve
        # HTTPS, but only through tc100-httpsd (controlscripts/https-server, on by default: HTTPS=1) and the read-only
        # security_status of the web UI: those two are the only places allowed to name port 443. No script builds an
        # https:// URL to the camera itself, and the 2.x HTTPS keys stay gone.
        # Outgoing https:// to third parties (ntfy, GitHub, Telegram, webhooks) is client TLS and allowed.
        files = [ROOT / 'v3/autorun-linux66.sh']
        for d in ('scripts', 'controlscripts', 'www/cgi-bin', 'src/webui/index'):
            files += [p for p in sorted((ROOT / d).rglob('*')) if p.is_file() and p.suffix not in ('.png', '.bin', '.gz')]
        own = re.compile(r'https://(\$|127\.|localhost|10\.42\.|192\.168\.|"\s*\+\s*(location|window)|\$\{?(AP_IP|primary_ip|web_host))', re.I)
        port443 = re.compile(r'(?<![0-9A-Za-z.])443(?![0-9])')
        bad = []
        for p in files:
            for n, line in enumerate(p.read_text(encoding='utf-8', errors='replace').splitlines(), 1):
                rel = p.relative_to(ROOT).as_posix()
                p443 = port443.search(line) and rel not in ('controlscripts/https-server', 'scripts/action.d/system.sh')
                if own.search(line) or p443 or (p.name != 'migrate-rc32-unused-keys.sh' and re.search(r'WEB_MODE|ULTRALITE_HTTP_PORT|lighttpd\.pem', line)):   # (the R20-U4 migration has to name the 2.x keys it comments out)
                    bad.append('%s:%d: %s' % (p.relative_to(ROOT), n, line.strip()[:120]))
        self.assertEqual(bad, [])
        # the one place that used to build the base URL
        self.assertIn('web_base_url="http://${web_host}"', (ROOT / 'scripts/state.d/integrationmanifest.sh').read_text(encoding="utf-8"))

    def test_json_import_validates_every_new_setting_strictly(self):
        cfg = self.seed_config()
        good = {
            'recording': {'local': 1, 'when': 'offline', 'stream': 'sub', 'segment_sec': 300, 'reserve_mb': 256,
                          'postroll_sec': 30, 'offline_sec': 5, 'client': '192.168.1.10', 'ring_kb': 1024, 'audio': 1},
            'daynight': {'luma_night': 30, 'luma_day': 90, 'source': 'ae', 'ae_night_above': 7000, 'ae_day_below': 2000,
                         'night_hold': 10, 'day_hold': 60, 'vendor_night_lum': 3584, 'vendor_day_lum': 1536,
                         'ir_led_max_on': 50400, 'night_style': 1, 'lowlight_fps': 0, 'ir_led_mode': 'auto'},
            'notify': {'ntfy_enabled': 1, 'ntfy_url': 'https://ntfy.sh', 'ntfy_priority': 'high', 'cooldown_sec': 30,
                       'events': 'motion tamper', 'webhook_method': 'PUT', 'attach_snapshot': 0},
            'tamper': {'enabled': 1, 'hold_sec': 8, 'jpeg_drop_pct': 40, 'luma_min': 12},
            'services': {'sound_det_threshold': -30, 'sound_det_interval': 3, 'sound_det_min_loud': 2, 'vox_mode': 1,
                         'vox_hold': 9, 'alarm_detect': 1, 'alarm_hold': 20},
            'isp': {'brightness': -5, 'contrast': 10, 'power_hz': 50, 'exposure_max_pct': 80, 'mask_color': 'gray',
                    'mask1': '0,0,25,30'},
            'wifi_rescue': {'enabled': 1, 'after_min': 10, 'manual_min': 15, 'ssid': 'Rescue cam'},
            'boot': {'boot_guard': 1, 'log_persist': 0, 'log_persist_min': 20, 'wifi_quality': 1, 'wifi_country': 'FR'}}
        res = self.import_json(cfg, good)
        self.assertTrue(res.get('ok'), res)
        for name, lines in {
            'daynight.conf': ['LUMA_NIGHT=30', 'DAYNIGHT_SOURCE=ae', 'AE_NIGHT_ABOVE=7000', 'IR_LED_MODE=auto'],
            'notify.conf': ['NTFY_PRIORITY="high"', 'NOTIFY_EVENTS="motion tamper"', 'NOTIFY_COOLDOWN_SECONDS=30',
                            'WEBHOOK_METHOD="PUT"'],
            'tamper.conf': ['ENABLE=1', 'TAMPER_HOLD_SEC=8'],
            'sound_detection.conf': ['THRESHOLD_DB=-30', 'VOX_MODE=1', 'ALARM_HOLD_SECONDS=20', 'MIN_LOUD_SECONDS=2'],
            'isp_tune.conf': ['BRIGHTNESS=-5', 'POWER_HZ=50', 'MASK1=0,0,25,30', 'MASK_COLOR=gray'],
            'boot.conf': ['REC_CLIENT=192.168.1.10', 'REC_STREAM=sub', 'WIFI_RESCUE_SSID="Rescue cam"', 'LOG_PERSIST=0',
                          'BOOT_GUARD=1', 'WIFI_COUNTRY=FR']}.items():
            text = (cfg / name).read_text(encoding="utf-8")
            for line in lines:
                self.assertIn('\n' + line + '\n', '\n' + text, (name, line))
            self.assertEqual(subprocess.run(['/bin/sh', '-n', str(cfg / name)]).returncode, 0, name)

        # every one of these must be refused, and the files must not move
        snapshot = {f.name: f.read_bytes() for f in cfg.iterdir()}
        for bad in [
            {'recording': {'when': 'never'}}, {'recording': {'client': '999.1.1.1'}},
            {'recording': {'client': '1.2.3.4;reboot'}}, {'recording': {'ring_kb': 64}},
            {'daynight': {'source': 'x; id'}}, {'daynight': {'luma_day': 20, 'luma_night': 30}},
            {'notify': {'ntfy_url': 'https://x/$(id)'}}, {'notify': {'ntfy_url': 'ftp://host/'}},
            {'notify': {'events': 'motion; id'}}, {'notify': {'events': 'fire'}},
            {'secrets': {'telegram_token': "a'b"}},
            {'notify': {'ntfy_topic': 'a b'}}, {'notify': {'webhook_url': 'http://h/`id`'}},
            {'services': {'sound_det_threshold': 5}}, {'services': {'vox_hold': 0}},
            {'isp': {'brightness': 60}}, {'isp': {'mask1': '10,10,5,5'}}, {'isp': {'mask_color': 'red'}},
            {'wifi_rescue': {'ssid': 'a$(id)'}}, {'secrets': {'wifi_rescue_psk': 'pa"ss1234'}},
            {'wifi_rescue': {'after_min': 1}}, {'boot': {'log_persist': 'maybe'}},
            {'boot': {'wifi_country': 'fr'}}, {'boot': {'wifi_country': 'FRA'}}, {'boot': {'wifi_country': '$(id)'}}]:
            res = self.import_json(cfg, bad, F_include_secrets='1')
            self.assertIn(res.get('error'), ('VALIDATION_FAILED', 'TRANSACTION_FAILED'), bad)
            self.assertEqual({f.name: f.read_bytes() for f in cfg.iterdir()}, snapshot, bad)

    def test_json_import_secrets_and_exclude_credentials(self):
        cfg = self.seed_config()
        doc = {'secrets': {'mqtt_user': 'user1', 'mqtt_password': 'pw:with$chars', 'telegram_chat_id': '-1001',
                           'wifi_rescue_psk': 'rescue-psk-1',
                           'wifi': [{'ssid': 'Home net', 'psk': 'secret-psk-1'}, {'ssid': 'Open', 'psk': ''}]},
               'notify': {'ntfy_auth': 'Bearer tk_abc'}}
        doc['secrets']['camera_password'] = 'longpass1'
        # excluded: nothing credential-like is written (and the import has nothing left to apply)
        res = self.import_json(cfg, dict(doc, mqtt={'enabled': 1}), F_exclude_credentials='1')
        self.assertTrue(res['ok'], res)
        self.assertEqual(res['skipped'], 10, res)
        self.assertNotIn('pw:with', (cfg / 'mqtt.conf').read_text(encoding="utf-8"))
        self.assertFalse((cfg / 'wpa_supplicant.conf').exists())
        res = self.import_json(cfg, doc)
        self.assertTrue(res['ok'], res)
        self.assertIn("MQTT_PASSWORD='pw:with$chars'", (cfg / 'mqtt.conf').read_text(encoding="utf-8"))
        self.assertIn('WIFI_RESCUE_PSK="rescue-psk-1"', (cfg / 'boot.conf').read_text(encoding="utf-8"))
        wpa = (cfg / 'wpa_supplicant.conf').read_text(encoding="utf-8")
        self.assertIn('ssid="Home net"', wpa)
        self.assertIn('psk="secret-psk-1"', wpa)
        self.assertRegex(wpa, r'ssid="Open"\n\tscan_ssid=1\n\tkey_mgmt=NONE')
        self.assertLess(wpa.index('Home net'), wpa.index('"Open"'))
        for bad in [{'secrets': {'wifi': [{'ssid': 'a"b', 'psk': 'secret-psk-1'}]}},
                    {'secrets': {'wifi': [{'ssid': 'ok', 'psk': 'short'}]}},
                    {'secrets': {'wifi': [{'psk': 'secret-psk-1'}]}},
                    {'secrets': {'camera_password': 'a b c d'}}, {'secrets': {'camera_password': 'abc'}},
                    {'secrets': {'camera_password': 'p"wd1'}}]:
            before = (cfg / 'wpa_supplicant.conf').read_bytes()
            res = self.import_json(cfg, bad)
            self.assertFalse(res.get('ok'), bad)
            self.assertEqual((cfg / 'wpa_supplicant.conf').read_bytes(), before, bad)

    def export_json(self, cfg, secrets):
        env = self.exchange_env(cfg, F_include_secrets='1' if secrets else '0')
        r = run(self.config_exchange_code('_ce_export'), None, env, timeout=20)
        self.assertEqual(r.returncode, 0, r.stderr)
        def no_dupes(pairs):
            keys = [k for k, _ in pairs]
            self.assertEqual(len(keys), len(set(keys)), keys)
            return dict(pairs)
        return json.loads(r.stdout, object_pairs_hook=no_dupes), r.stdout.decode()

    def test_json_export_has_no_secrets_unless_asked_and_round_trips(self):
        cfg = self.seed_config()
        (cfg / 'mqtt.conf').write_text((cfg / 'mqtt.conf').read_text(encoding="utf-8").replace('MQTT_USER=\n', "MQTT_USER='cam1'\n")
                                       .replace('MQTT_PASSWORD=\n', "MQTT_PASSWORD='mqttpw1'\n"))
        (cfg / 'telegram.conf').write_text('apiToken="777:TOKEN$X"\nuserChatId="4242"\nTELEGRAM_ENABLE=1\n')
        (cfg / 'user.pwd').write_text('camerapw1\n')
        (cfg / 'wpa_supplicant.conf').write_text(
            'ctrl_interface=/var/run/wpa_supplicant\nnetwork={\n\tssid="Home"\n\tscan_ssid=1\n\tkey_mgmt=WPA-PSK\n'
            '\tpsk="homepass123"\n\tpriority=2\n}\nnetwork={\n\tssid="Old"\n\tkey_mgmt=NONE\n\tpriority=1\n}\n')
        (cfg / 'notify.conf').write_text((cfg / 'notify.conf').read_text(encoding="utf-8").replace('NTFY_AUTH=""', 'NTFY_AUTH="Bearer tk_9"')
                                         .replace('NTFY_TOPIC=""', 'NTFY_TOPIC="mytopic"'))
        plain, text = self.export_json(cfg, False)
        for secret in ['mqttpw1', 'cam1', 'TOKEN', '4242', 'camerapw1', 'homepass123', 'Home', 'tk_9', 'mytopic', 'tc100rescue']:
            self.assertNotIn(secret, text)
        self.assertNotIn('secrets', plain)
        self.assertFalse(plain['includes_secrets'])
        self.assertEqual(plain['telegram'], {'enabled': 1})
        self.assertEqual(plain['recording']['when'], 'offline')
        self.assertIn('segment_sec', plain['recording'])
        self.assertNotIn('privacy', plain.get('peripherals', {}))
        full, text = self.export_json(cfg, True)
        self.assertTrue(full['includes_secrets'])
        sec = full['secrets']
        self.assertEqual((sec['mqtt_user'], sec['mqtt_password'], sec['telegram_token'], sec['telegram_chat_id']),
                         ('cam1', 'mqttpw1', '777:TOKEN$X', '4242'))
        self.assertEqual(sec['camera_password'], 'camerapw1')
        self.assertEqual(sec['wifi'], [{'ssid': 'Home', 'psk': 'homepass123'}, {'ssid': 'Old', 'psk': ''}])
        self.assertEqual(sec['wifi_rescue_psk'], 'tc100rescue')
        self.assertEqual(full['notify']['ntfy_auth'], 'Bearer tk_9')
        self.assertEqual(full['notify']['ntfy_topic'], 'mytopic')

        # what one camera exports another camera imports, secrets included, and exports again unchanged
        cfg2 = self.base / 'config2'; cfg2.mkdir()
        for f in cfg.iterdir():
            (cfg2 / f.name).write_bytes(f.read_bytes())
        for name in ('mqtt.conf', 'telegram.conf', 'wpa_supplicant.conf', 'notify.conf'):
            (cfg2 / name).unlink()
        for f in (ROOT / 'config').glob('*.dist'):
            if f.name[:-5] in ('mqtt.conf', 'telegram.conf', 'notify.conf'):
                (cfg2 / f.name[:-5]).write_text(f.read_text(encoding="utf-8"))
        res = self.import_json(cfg2, full)
        self.assertTrue(res.get('ok'), res)
        again, _ = self.export_json(cfg2, True)
        self.assertEqual(again, full)

    def test_json_push_reads_its_form_and_sends_token_and_credentials(self):
        source = (ROOT / 'www/cgi-bin/config_exchange.cgi').read_text(encoding="utf-8")
        push = source[source.index('  push)'):]
        self.assertIn('_ce_form_get target', push)
        self.assertIn('_ce_form_get user', push)
        self.assertIn('_ce_form_get password', push)
        self.assertIn('F_include_secrets=0', push)
        self.assertIn('exclude_network=1&exclude_credentials=1', push)
        self.assertIn('-H "X-CSRF-Token: $_tok"', push)
        self.assertIn('-u "${_push_user}:${_push_password}"', push)
        html = (ROOT / 'www/backup.html').read_text(encoding="utf-8")
        self.assertIn('X-CSRF-Token', html[html.index('syncBtn.addEventListener'):])
        # the CGIs of the old tar backup are gone; the full backup of 2026-11-05 is config_exchange.cgi cmd=archive/restore
        for gone in ('configbackup', 'upload_backup', 'conf-export', 'conf-import'):
            self.assertNotIn(gone, html)
            self.assertNotIn(gone, (ROOT / 'www/settings.html').read_text(encoding="utf-8"))
        self.assertIn('config_exchange.cgi?cmd=archive', html)

    def test_ptt_plays_through_alsa_and_leaves_rtsp_running(self):
        # The speaker is an ALSA playback substream: the microphone of the RTSP stream keeps going.
        source = (ROOT / 'www/cgi-bin/upload_audio.cgi').read_text(encoding="utf-8")
        self.assertNotIn('rtsp-h26x', source)
        play = source.index('sh "$SPEAKER_PLAY" "$pcm_file" "$ptt_volume"')
        unlock = source.index('rmdir "$PTT_LOCK_DIR"', play)
        transfer = source.index('lock_acquired=0', unlock)
        self.assertLess(unlock, transfer)


    def test_stream_profile_health_uses_raw_rtsp_describe(self):
        source = action_cgi_text()
        start = source.index('rtsp_strict_describe_check() {')
        end = source.index('AUTO_STREAM_SELFTEST_BLOCKING_FAIL=', start)
        probe = source[start:end]
        self.assertIn("printf 'DESCRIBE %s RTSP/1.0", probe)
        self.assertIn('| nc -w "$rtsp_timeout"', probe)
        self.assertIn("*'RTSP/1.0 401 Unauthorized'*", probe)
        self.assertNotIn('/mnt/bin/curl', probe)

    def test_frigate_light_profile_matches_ak3918_budget(self):
        code = function('scripts/action-stream.sh', 'select_compat_profile_values')
        code += '\nselect_compat_profile_values frigate-light-ak3918'
        code += '\nprintf "%s|%s|%s|%s|%s|%s|%s|%s|%s" "$codec0" "$width0" "$height0" "$fps0" "$bps0" "$codec1" "$fps1" "$bps1" "$rtsp_audio"'
        r = run(code)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout, b'2|1280|720|12|1000|2|8|320|0')


    def decoder(self, data):
        s = (ROOT / 'scripts/mqtt.d/daemon.sh').read_text(encoding="utf-8")
        dec = re.search(r"_mqtt_frame_decoder='(.*?)'\n", s, re.S).group(1)
        return subprocess.run(['awk', '-v', 'max_frame=4096', dec],
                              input=' '.join(str(b) for b in data).encode(),
                              capture_output=True, timeout=5, env=dict(os.environ, LC_ALL='C'))

    def test_mqtt_fragmentation_and_multiple_packets(self):
        one, two = publish(b'{"cmd":"front_led"}'), publish(b'{"cmd":"nightmode"}')
        self.assertIn(b'#CONSUMED 0', self.decoder(one[:-1]).stdout)
        r = self.decoder(b'\x20\x02\x00\x00' + one + two)
        self.assertEqual(r.stdout.count(b'#PAYLOAD'), 2)
        self.assertIn(('CONSUMED ' + str(4 + len(one) + len(two))).encode(), r.stdout)
        self.assertNotIn(b'#INVALID', r.stdout)

    def test_mqtt_rejects_bad_lengths_and_bounded_frames(self):
        for frame in [b'\x30\xff\xff\xff\xff', publish(b'x' * 4097), b'\x30\x01\x00', publish(b'\x00')]:
            with self.subTest(frame=frame[:8]):
                self.assertIn(b'#INVALID', self.decoder(frame).stdout)
        self.assertIn(b'#PAYLOAD {  "cmd":"x" }', self.decoder(publish(b'{\r\n"cmd":"x"\n}')).stdout)

    def test_mqtt_retained_command_is_not_delivered(self):
        # audit 2026-11-24 R3: a PUBLISH with RETAIN set comes from the broker's store at subscribe time (MQTT 3.1.1
        # 3.3.1.3), at every reconnection: a retained reboot command looped. The live one after it is delivered.
        retained, live = b'\x31' + publish(b'{"cmd":"reboot"}')[1:], publish(b'{"cmd":"front_led"}')
        r = self.decoder(retained + live)
        self.assertEqual(r.stdout.count(b'#RETAINED'), 1)
        self.assertEqual(r.stdout.count(b'#PAYLOAD'), 1)
        self.assertIn(b'#PAYLOAD {"cmd":"front_led"}', r.stdout)
        self.assertNotIn(b'reboot', r.stdout)
        self.assertIn(('#CONSUMED ' + str(len(retained) + len(live))).encode(), r.stdout)
        (self.base / 'spool.1').write_bytes(retained + live)
        r = run(self.mqtt_prefix().replace('log_msg() { :; }', 'log_msg() { printf "LOG %s\\n" "$1"; }') +
                'MQTT_TOPIC_COMMAND=camera/command\necho 1 > "${MQTT_STREAM_RAW}.session"\ndrain_command_spool\n')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.split(b'\n')[:2], [b'LOG MQTT retained command ignored: clear it with an empty retained '
                                                     b'message on camera/command', b'DELIVERED {"cmd":"front_led"}'])
        # the windowed subscriber (MQTT_PERSISTENT_SUBSCRIBE=0) skips it as well
        s = (ROOT / 'scripts/mqtt.d/daemon.sh').read_text(encoding="utf-8")
        once = re.search(r"_sub_payload=\"\$\(awk '(.*?)' \"\$_sub_resp\"", s, re.S).group(1)
        r = subprocess.run(['awk', once], input=' '.join(str(b) for b in b'\x20\x02\x00\x00' + retained + live).encode(),
                           capture_output=True, timeout=5, env=dict(os.environ, LC_ALL='C'))
        self.assertEqual(r.stdout, b'{"cmd":"front_led"}\n')

    def mqtt_prefix(self):
        s = (ROOT / 'scripts/mqtt.d/daemon.sh').read_text(encoding="utf-8")
        start = s.index('MQTT_STREAM_RAW="/tmp/mqtt_stream.bin"')
        end = s.index('\nstream_mode_enabled()', start)
        code = s[start:end]
        code += '\nMQTT_STREAM_RAW=' + shlex.quote(str(self.base / 'spool')) + '\n'
        code += 'handle_command_payload() { printf "DELIVERED %s\\n" "$1"; }; log_msg() { :; };\n'
        return code

    def test_mqtt_session_offsets_and_unread_bytes(self):
        one, two = publish(b'{"cmd":"front_led"}'), publish(b'{"cmd":"nightmode"}')
        self.assertEqual(len(one), len(two))
        (self.base / 'spool.1').write_bytes(one)
        (self.base / 'spool.2').write_bytes(two)
        code = self.mqtt_prefix() + '''
        echo 1 > "${MQTT_STREAM_RAW}.session"
        drain_command_spool
        drain_command_spool
        echo 2 > "${MQTT_STREAM_RAW}.session"
        drain_command_spool
        drain_command_spool
        '''
        r = run(code)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.count(b'DELIVERED'), 2, r.stdout)
        self.assertIn(b'front_led', r.stdout)
        self.assertIn(b'nightmode', r.stdout)

    def test_mqtt_spool_batch_limit_and_partial_completion(self):
        frame = publish(b'X' * 2000)
        (self.base / 'spool.1').write_bytes(frame * 10 + frame[:10])
        (self.base / 'rest').write_bytes(frame[10:])
        code = self.mqtt_prefix() + '''
        echo 1 > "${MQTT_STREAM_RAW}.session"
        drain_command_spool
        echo OFFSET=$MQTT_STREAM_OFFSET
        drain_command_spool
        cat "''' + str(self.base / 'rest') + '''" >> "${MQTT_STREAM_RAW}.1"
        drain_command_spool
        drain_command_spool
        '''
        r = run(code)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.count(b'DELIVERED'), 11)
        offset = int(re.search(rb'OFFSET=(\d+)', r.stdout).group(1))
        self.assertLessEqual(offset, 16384)
        self.assertGreater(offset, 0)

    def test_mqtt_will_and_retained_online_packets(self):
        code = '\n'.join(function(MQTT, name) for name in ['_mqtt_str', '_mqtt_varint', 'mqtt_listener_packets'])
        for username in ['', 'user']:
            with self.subTest(username=username):
                env = dict(os.environ, MQTT_USER=username, MQTT_PASSWORD='pass', MQTT_CLIENT_ID='camera',
                           MQTT_TOPIC_ROOT='root', MQTT_TOPIC_COMMAND='root/command', MQTT_LISTENER_MAX_PINGS='0')
                r = run(code + '\nmqtt_listener_packets', env=env)
                self.assertEqual(r.returncode, 0, r.stderr)
                ps = packets(r.stdout)
                self.assertEqual([p[0] for p in ps], [0x10, 0x82, 0x31, 0xe0])
                self.assertEqual(ps[0][1][:7], b'\x00\x04MQTT\x04')
                self.assertEqual(ps[0][1][7], 0xe6 if username else 0x26)
                self.assertIn(b'\x00\x11root/availability\x00\x07offline', ps[0][1])
                self.assertTrue(ps[2][1].endswith(b'online'))
                self.assertEqual(ps[3][1], b'')

    def test_listener_captures_reply_and_cleans_children(self):
        nc = self.base / 'nc'
        nc.write_text('#!/bin/sh\ncat > "$CAPTURE"\nprintf "\\040\\002\\000\\000"\n')
        nc.chmod(0o755)
        code = self.mqtt_prefix()
        code += '\n' + function(MQTT, '_mqtt_str') + '\n' + function(MQTT, '_mqtt_varint')
        code += '\nmqtt_listener_once; result=$?; echo RESULT=$result; test ! -p "${MQTT_STREAM_RAW}.input"'
        env = dict(os.environ, PATH=str(self.base) + ':' + os.environ['PATH'], CAPTURE=str(self.base / 'sent'),
                   MQTT_USER='', MQTT_PASSWORD='', MQTT_CLIENT_ID='camera', MQTT_TOPIC_ROOT='root',
                   MQTT_TOPIC_COMMAND='root/command', MQTT_LISTENER_MAX_PINGS='0', MQTT_HOST='unused', MQTT_PORT='1883')
        r = run(code, env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(b'RESULT=0', r.stdout)
        self.assertEqual((self.base / 'spool.1').read_bytes(), b'\x20\x02\x00\x00')
        self.assertEqual(len(packets((self.base / 'sent').read_bytes())), 4)

    def test_listener_capture_file_size_is_bounded(self):
        nc = self.base / 'nc'
        nc.write_text('#!/bin/sh\nexec head -c 524288 /dev/zero\n')
        nc.chmod(0o755)
        code = self.mqtt_prefix()
        code += '\n' + function(MQTT, '_mqtt_str') + '\n' + function(MQTT, '_mqtt_varint')
        code += '\nmqtt_listener_once; test ! -p "${MQTT_STREAM_RAW}.input"'
        env = dict(os.environ, PATH=str(self.base) + ':' + os.environ['PATH'],
                   MQTT_USER='', MQTT_PASSWORD='', MQTT_CLIENT_ID='camera', MQTT_TOPIC_ROOT='root',
                   MQTT_TOPIC_COMMAND='root/command', MQTT_LISTENER_MAX_PINGS='100',
                   MQTT_KEEPALIVE_PING_SECONDS='30', MQTT_HOST='unused', MQTT_PORT='1883')
        r = run(code, env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        size = (self.base / 'spool.1').stat().st_size
        self.assertGreater(size, 0)
        self.assertLessEqual(size, 131072)

    def test_deep_health_failure_is_not_running(self):
        svc = self.base / 'rtsp-h26x'
        svc.write_text('#!/bin/sh\ncase "$1" in health) exit 1;; status) echo "PID: $$";; esac\n')
        svc.chmod(0o755)
        gate = self.base / 'gate'
        gate.write_text(str(os.getpid()))
        code = function('scripts/health-probe.sh', 'probe_service_fast').replace('/mnt/controlscripts', str(self.base)).replace('/var/run/v4l2rtspserver.pid', str(gate))
        r = run(code + '\nprobe_service_fast rtsp-h26x')
        self.assertEqual(r.stdout, b'unhealthy\n', r.stderr)

    def test_memory_estimate_subtracts_shmem(self):
        info = self.base / 'meminfo'
        info.write_text('MemTotal:     65536 kB\nMemFree:       2048 kB\nBuffers:  1024 kB\nCached:  16384 kB\nSReclaimable: 512 kB\nShmem: 8192 kB\n')
        for path in ['scripts/health-snapshot.sh', 'www/cgi-bin/health.cgi']:
            s = (ROOT / path).read_text(encoding="utf-8")
            a = s.index('_memtotal=0;')
            b = s.index('read -r _loadavg', a)
            code = s[a:b].replace('/proc/meminfo', str(info))
            if path.endswith('health.cgi'):
                code = code[:code.rfind('_loadavg=')]
            r = run(code + '\necho "$_memavail"')
            self.assertEqual(r.stdout, b'11776\n', (path, r.stderr))


class LogForwarder(unittest.TestCase):
    """src/logfwd/tc100-logfwd.c built for the host: filter, repeats, rate limit, rotation."""

    @unittest.skipUnless(shutil.which('gcc'), 'gcc')
    def setUp(self):
        import socket
        self.tmp = tempfile.TemporaryDirectory(); d = self.d = Path(self.tmp.name)
        self.bin = d / 'logfwd'
        subprocess.run(['gcc', '-O2', '-Wall', '-Wextra', '-Werror', '-o', str(self.bin),
                        str(ROOT / 'src/logfwd/tc100-logfwd.c')], check=True)
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(('127.0.0.1', 0)); self.sock.settimeout(0.3)
        self.log = d / 'messages'; self.log.write_text('')
        self.proc = None

    def tearDown(self):
        if self.proc:
            self.proc.terminate(); self.proc.wait(5)
        self.sock.close(); self.tmp.cleanup()

    def start(self, *extra):
        port = self.sock.getsockname()[1]
        self.proc = subprocess.Popen([str(self.bin), '-r', '127.0.0.1:%d' % port, '-f', str(self.log), '-b', *extra])
        time.sleep(0.3)

    def write(self, *lines):
        with open(self.log, 'a') as f:
            for l in lines:
                f.write('Oct 18 09:10:%02d CAM %s\n' % (len(l) % 60, l))

    def received(self, wait=1.0):
        out, end = [], time.time() + wait
        while time.time() < end:
            try:
                out.append(self.sock.recv(2048).decode())
            except OSError:
                pass
        return out

    def test_filter_repeats_and_pri(self):
        self.start('-w', '2')
        self.write('kern.info usb 1-1: new device', 'user.err tag: get frame failed',
                   'authpriv.info login[123]: root login on pts/0')
        for i in range(5):
            self.write('kern.err >50, sjf:46191%02d, ul:10' % i)
        got = self.received()
        self.assertFalse(any('usb 1-1' in g for g in got))                 # info: not forwarded
        self.assertIn('<11>', ''.join(got))                                 # user.err = 1*8+3
        self.assertTrue(any(g.startswith('<86>') and 'root login' in g for g in got))   # authpriv.info kept
        self.assertEqual(sum('sjf:' in g for g in got), 1)                 # digits ignored: one line
        self.assertTrue(got[0].startswith('<') and ' CAM ' in got[0])
        later = self.received(3.0)
        self.assertTrue(any('repeated 4 times' in g and 'sjf:' in g for g in later), later)

    def test_rate_limit(self):
        self.start('-m', '3')
        self.write(*['user.err tag: distinct message %s' % chr(65 + i) for i in range(6)])
        self.assertEqual(len(self.received()), 3)

    def test_follows_rotation_and_starts_at_the_end_without_b(self):
        self.write('user.err tag: before start')
        port = self.sock.getsockname()[1]
        self.proc = subprocess.Popen([str(self.bin), '-r', '127.0.0.1:%d' % port, '-f', str(self.log)])
        time.sleep(0.3)
        self.write('user.err tag: first')
        os.rename(self.log, str(self.log) + '.0')
        with open(str(self.log) + '.0', 'a') as f:
            f.write('Oct 18 09:10:59 CAM user.err tag: tail of the old file\n')
        time.sleep(0.2)
        self.log.write_text('Oct 18 09:11:00 CAM user.crit tag: after rotation\n')
        got = ''.join(self.received(3.5))
        self.assertNotIn('before start', got)
        for m in ('first', 'tail of the old file', 'after rotation'):
            self.assertIn(m, got)


if __name__ == '__main__':
    unittest.main()
