"""[cgi-1203] Defects of the shell CGIs found by the audit of 2026-12-03, run in busybox ash (the camera's shell):

1. update.cgi: a refused upload after the services were stopped (no SD card) restarts the camera (it stayed without
   video until a manual restart); a staged package that is not installed restarts it after UPDATE66_IDLE_S; never during
   an install or after one that failed half way.
2. configeditor.cgi and wizard.cgi set_conf keep the mode of the secret files (secret_file_attrs, scripts/secret-modes.sh).
3. configeditor.cgi saves only what the import validator accepts (tc_validate_candidate).
4. set_http_password is set_all_password: no password in the reply, no second URL decode.
6. wizard.cgi: the MQTT host and user are one line (no line of their own in the sourced mqtt.conf).
7. json_escape (func.cgi) and the configeditor read: every control byte escaped.
8. showlog: dmesg and the video log are HTML-escaped.
(5, whep.cgi and application/sdp: tests/test_whep.py.)
"""
from pathlib import Path
import io
import json
import os
import re
import shutil
import stat
import subprocess
import tarfile
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
ASH = shutil.which("busybox")
CSRF = "0123456789abcdef0123456789abcdef"


def ash_file(path, env, data=b"", timeout=30):
    return subprocess.run([ASH, "ash", str(path)], input=data, capture_output=True, env=env, timeout=timeout)


def ash(code, env=None, data=None, timeout=20):
    e = dict(os.environ)
    e.update(env or {})
    return subprocess.run([ASH, "ash", "-c", code], input=data, capture_output=True, env=e, timeout=timeout)


def wait_for(path, seconds):
    end = time.time() + seconds
    while time.time() < end:
        if path.exists():
            return True
        time.sleep(0.1)
    return path.exists()


def body_json(out):
    text = out.decode()
    return json.loads(text[text.index("{"):])


def mode(p):
    return stat.S_IMODE(p.stat().st_mode)


@unittest.skipUnless(ASH, "needs busybox")
class UpdateRestoresServices(unittest.TestCase):
    """update.cgi with /tmp and /mnt moved into a temporary folder, reboot / killall / sync as shell functions"""

    def setUp(self):
        self.t = Path(tempfile.mkdtemp())
        t = self.t
        for d in ("tmp", "mnt/controlscripts", "mnt/scripts", "mnt/v3/install"):
            (t / d).mkdir(parents=True)
        (t / "tmp/flashmode").write_text("")
        (t / "tmp/csrf_token").write_text(CSRF + "\n")
        (t / "meminfo").write_text("MemAvailable:   1000 kB\n")	# short of room: the services are stopped
        self.calls = t / "calls.log"
        for sv in ("recording", "motion-detection", "auto-night-detection", "rtsp-h26x", "mqtt-bridge", "onvif"):
            p = t / "mnt/controlscripts" / sv
            extra = f'printf "MemAvailable: 99999 kB\\n" > {t}/meminfo\n' if sv == "rtsp-h26x" else ""
            p.write_text(f'#!/bin/sh\necho "{sv} $1" >> {self.calls}\n{extra}')
            os.chmod(p, 0o755)
        (t / "mnt/scripts/reboot-tracker.sh").write_text(f'#!/bin/sh\nprintf "%s\\n" "$2" >> {t}/intent\n')
        (t / "mnt/v3/install/update66.sh").write_text('#!/bin/sh\nprintf "%s" "${CHECK_RESULT:-ok}"\n')
        src = (ROOT / "www/cgi-bin/update.cgi").read_text(encoding="utf-8")
        src = re.sub(r"/(tmp|mnt)/", lambda m: f"{t}/{m.group(1)}/", src)
        src = src.replace("/proc/meminfo", f"{t}/meminfo").replace("/proc/sys/vm/drop_caches", f"{t}/drop_caches")
        prelude = (f'reboot() {{ : > {t}/rebooted; }}\nkillall() {{ :; }}\nsync() {{ :; }}\n')
        src = src.replace("#!/bin/sh\n", "#!/bin/sh\n" + prelude, 1)
        self.cgi = t / "update.cgi"
        self.cgi.write_text(src)

    def tearDown(self):
        # the background watchers of a test end on their own (token gone); give them no folder to write to
        (self.t / "tmp/update66.idle").unlink(missing_ok=True)
        shutil.rmtree(self.t, ignore_errors=True)

    def post(self, cmd, data=b"", **env):
        e = {"PATH": os.environ["PATH"], "REQUEST_METHOD": "POST", "QUERY_STRING": f"cmd={cmd}",
             "CONTENT_LENGTH": str(len(data)), "HTTP_X_CSRF_TOKEN": CSRF}
        e.update(env)
        r = ash_file(self.cgi, e, data)
        self.assertEqual(r.returncode, 0, r.stderr)
        return body_json(r.stdout)

    @staticmethod
    def package(version=b"3.2.9\n"):
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w") as tf:
            for name, content in (("VERSION", version), ("MD5SUMS", b"x\n"), ("c66.img", b"k" * 64)):
                info = tarfile.TarInfo(name)
                info.size = len(content)
                tf.addfile(info, io.BytesIO(content))
        return buf.getvalue()

    def test_incomplete_upload_after_stop_restarts(self):
        d = self.post("upload", b"not a tar file at all" * 10)
        self.assertEqual(d["error"], "upload")
        self.assertTrue(d.get("restarting"), d)
        self.assertIn("The camera restarts now", d["message"])
        self.assertIn("rtsp-h26x stop", self.calls.read_text(encoding="utf-8"))
        self.assertIn("recording halt", self.calls.read_text(encoding="utf-8"))
        self.assertTrue(wait_for(self.t / "rebooted", 8), "no restart")
        self.assertIn("package refused (upload)", (self.t / "intent").read_text(encoding="utf-8"))
        # the install lock is held by the restart: no install can start in the 2 s before it
        self.assertTrue((self.t / "tmp/update66.running/pid").exists())
        self.assertFalse((self.t / "tmp/update66").exists())

    def test_refused_package_after_stop_restarts(self):
        d = self.post("upload", self.package(), CHECK_RESULT="the signature of the package is not valid")
        self.assertEqual(d["error"], "invalid")
        self.assertTrue(d.get("restarting"), d)
        self.assertIn("the signature of the package is not valid", d["message"])
        self.assertTrue(wait_for(self.t / "rebooted", 8), "no restart")

    def test_no_restart_when_nothing_was_stopped(self):
        (self.t / "meminfo").write_text("MemAvailable:   99999 kB\n")
        d = self.post("upload", b"garbage" * 10)
        self.assertEqual(d["error"], "upload")
        self.assertNotIn("restarting", d)
        self.assertFalse(self.calls.exists())
        time.sleep(3)
        self.assertFalse((self.t / "rebooted").exists())
        d = self.post("upload", self.package())
        self.assertTrue(d["ok"], d)
        self.assertNotIn("idle_restart", d)

    def test_staged_package_not_installed_restarts_after_the_delay(self):
        d = self.post("upload", self.package(), UPDATE66_IDLE_S="1")
        self.assertTrue(d["ok"], d)
        self.assertEqual(d["idle_restart"], 1)
        self.assertTrue((self.t / "tmp/update66/ok").exists())
        self.assertTrue(wait_for(self.t / "rebooted", 10), "no restart after the delay")
        self.assertIn("not installed within", (self.t / "intent").read_text(encoding="utf-8"))

    def test_new_upload_or_discard_ends_the_watcher(self):
        d = self.post("upload", self.package(), UPDATE66_IDLE_S="2")
        self.assertTrue(d["ok"], d)
        (self.t / "tmp/update66.idle").write_text("another upload\n")
        time.sleep(5)
        self.assertFalse((self.t / "rebooted").exists())
        d = self.post("discard")
        self.assertTrue(d["ok"] and d.get("restarting"), d)
        self.assertTrue(wait_for(self.t / "rebooted", 8))

    def test_watcher_does_nothing_during_an_install(self):
        d = self.post("upload", self.package(), UPDATE66_IDLE_S="1")
        self.assertTrue(d["ok"], d)
        lock = self.t / "tmp/update66.running"
        lock.mkdir()
        (lock / "pid").write_text(f"{os.getpid()}\n")		# a live install run
        with open("/proc/uptime") as f:
            (lock / "ts").write_text(f.read().split(".")[0] + "\n")
        time.sleep(4)
        self.assertFalse((self.t / "rebooted").exists(), "restarted during an install")

    def test_watcher_ends_after_a_failed_install(self):
        d = self.post("upload", self.package(), UPDATE66_IDLE_S="1")
        self.assertTrue(d["ok"], d)
        (self.t / "tmp/update66.failed").write_text("")		# the install failed half way: B1, no automatic restart
        time.sleep(4)
        self.assertFalse((self.t / "rebooted").exists(), "restarted after a failed install")

    def test_discard_without_stopped_services_does_not_restart(self):
        (self.t / "meminfo").write_text("MemAvailable:   99999 kB\n")
        d = self.post("discard")
        self.assertEqual(d, {"ok": True})
        time.sleep(3)
        self.assertFalse((self.t / "rebooted").exists())

    def test_restart_stopped_refuses_during_an_install(self):
        (self.t / "tmp/update66.stopped").write_text("")
        (self.t / "tmp/update66.running").mkdir()
        src = self.cgi.read_text(encoding="utf-8")
        fn = src[src.index("restart_stopped() {"):src.index("\n}\n", src.index("restart_stopped() {")) + 3]
        code = f'reboot() {{ : > {self.t}/rebooted; }}\n' + fn + '\nrestart_stopped why && echo STARTED || echo REFUSED'
        r = ash(code)
        self.assertIn(b"REFUSED", r.stdout, r.stderr)
        (self.t / "tmp/update66.running").rmdir()
        (self.t / "tmp/update66.failed").write_text("")		# B1: never after an install that failed half way
        r = ash(code)
        self.assertIn(b"REFUSED", r.stdout, r.stderr)
        (self.t / "tmp/update66.failed").unlink()
        r = ash(code)
        self.assertIn(b"STARTED", r.stdout, r.stderr)
        self.assertTrue(wait_for(self.t / "rebooted", 8))

    def test_page_follows_the_restart(self):
        html = (ROOT / "www/settings.html").read_text(encoding="utf-8")
        # the upload answer and the result of a one-click download ([ota-3.5]) share showResult
        self.assertIn("showResult(d, xhr.status)", html[html.index("xhr.onload = function()"):html.index("xhr.onerror")])
        self.assertIn("showResult(d.result, 200)", html)
        up = html[html.index("function showResult(d, http)"):html.index("file.addEventListener('change'")]
        self.assertLess(up.index("d.restarting"), up.index("d.ok && d.kind === 'linux66'"))
        self.assertIn("waitForReboot(", up[up.index("d.restarting"):up.index("d.ok && d.kind === 'linux66'")])
        self.assertIn("d.idle_restart", up)


@unittest.skipUnless(ASH, "needs busybox")
class ConfigEditor(unittest.TestCase):
    def setUp(self):
        self.t = Path(tempfile.mkdtemp())
        self.cfg = self.t / "config"
        self.cfg.mkdir()
        s = (ROOT / "www/cgi-bin/configeditor.cgi").read_text(encoding="utf-8")
        a, b = s.index("if [ -r /mnt/www/cgi-bin/func.cgi ]"), s.index("CONFIG_ROOT=")
        prelude = ". " + str(ROOT / "www/cgi-bin/func.cgi") + "\n"
        prelude += "rate_limit_check() { :; }; audit_log_event() { :; }; sync() { :; }; mutation_guard() { :; }\n"
        s = s[:a] + prelude + s[b:]
        s = s.replace("/mnt/config", str(self.cfg)).replace("/tmp/configeditor-", str(self.t / "configeditor-"))
        self.cgi = self.t / "configeditor.cgi"
        self.cgi.write_text(s)

    def tearDown(self):
        shutil.rmtree(self.t, ignore_errors=True)

    def run_cgi(self, query, data=b"", method="POST", **env):
        e = {"PATH": os.environ["PATH"], "REQUEST_METHOD": method, "QUERY_STRING": query,
             "CONTENT_LENGTH": str(len(data)), "HTTP_X_CSRF_TOKEN": CSRF, "FUNC_CGI_SKIP_BODY": "1",
             "CONFIG_TX_LIB": str(ROOT / "scripts/config-transaction.sh"),
             "TC100_SECRET_MODES": str(ROOT / "scripts/secret-modes.sh"),
             "TC100_SCHEDULES_SH": str(ROOT / "scripts/schedules.sh"),
             "TC100_CFG_LOCK_LIB": str(ROOT / "scripts/cfg-lock.sh"), "CFG_LOCK_DIR": str(self.t)}
        e.update(env)
        r = ash_file(self.cgi, e, data)
        return body_json(r.stdout)

    def save(self, name, data, **env):
        return self.run_cgi(f"cmd=save&file={name}", data, **env)

    def test_secret_files_keep_their_mode(self):
        (self.cfg / "boot.conf").write_text("PRIVDROP=0\n")
        for name, body in (("mqtt.conf", b"MQTT_ENABLE=0\nMQTT_PORT=1883\nMQTT_PASSWORD=x\n"),
                           ("telegram.conf", b"TELEGRAM_ENABLE=0\n"),
                           ("notify.conf", b"WEBHOOK_ENABLE=0\n")):
            with self.subTest(name=name):
                p = self.cfg / name
                p.write_text("OLD=1\n")
                os.chmod(p, 0o644)
                d = self.save(name, body)
                self.assertTrue(d["ok"], d)
                self.assertEqual(p.read_bytes(), body)
                self.assertEqual(mode(p), 0o600)
                backup = self.t / f"configeditor-backup-{name}"
                self.assertEqual(backup.read_text(encoding="utf-8"), "OLD=1\n")
                self.assertEqual(mode(backup) & 0o077, 0, "the backup copy of a secret file is private too")
        # a file that holds no secret keeps the mode of the file it replaces
        p = self.cfg / "onvif.conf"
        p.write_text("ONVIF_PORT=8000\n")
        os.chmod(p, 0o664)
        self.assertTrue(self.save("onvif.conf", b"ONVIF_PORT=8080\n")["ok"])
        self.assertEqual(mode(p), 0o664)
        self.assertFalse(list(self.cfg.glob("*.write.*")))

    def test_save_refused_unless_the_import_validator_accepts(self):
        for name, body in (("notify.conf", b"WEBHOOK_URL='unterminated\n"),		# sh -n was not run on it
                           ("onvif.conf", b"ONVIF_PORT=99999\n"),
                           ("boot.conf", b"RTSP_AUDIO=7\n"),
                           ("mqtt.conf", b"MQTT_ENABLE=1\n"),					# MQTT_PORT required
                           ("tamper.conf", b"ENABLE=1\nTAMPER_HOLD_SEC=0\n"),
                           ("presence.conf", b"PRESENCE_MODE=(\n"),
                           ("sound_detection.conf", b"ENABLE=maybe\n"),
                           ("hostname.conf", b"bad host name;reboot\n"),
                           ("rtspserver.conf", b"this is not a key\n")):
            with self.subTest(name=name):
                p = self.cfg / name
                p.write_bytes(b"ORIGINAL=1\n")
                d = self.save(name, body)
                self.assertFalse(d["ok"], d)
                self.assertIn("Invalid configuration syntax or value", d["error"])
                self.assertEqual(p.read_bytes(), b"ORIGINAL=1\n")
        self.assertFalse(list(self.cfg.glob("*.write.*")))

    def test_without_the_validator_nothing_is_saved(self):
        p = self.cfg / "boot.conf"
        p.write_text("ORIGINAL=1\n")
        d = self.save("boot.conf", b"NEW=1\n", CONFIG_TX_LIB=str(self.t / "missing.sh"))
        self.assertFalse(d["ok"])
        self.assertEqual(p.read_text(encoding="utf-8"), "ORIGINAL=1\n")

    def test_every_default_file_passes(self):
        """the editor must still save the files as they ship (config/*.dist)"""
        allowed = re.search(r"is_allowed_file\(\) \{\n  case \"\$1\" in\n(.*?)\)\n", self.cgi.read_text(encoding="utf-8"), re.S).group(1)
        names = [n.strip(" \\\n") for n in re.split(r"\|", allowed)]
        checked = 0
        for name in names:
            dist = ROOT / "config" / (name + ".dist")
            if not dist.exists():
                continue
            with self.subTest(name=name):
                d = self.save(name, dist.read_bytes())
                self.assertTrue(d["ok"], d)
                checked += 1
        self.assertGreaterEqual(checked, 12)

    def test_read_escapes_every_control_byte(self):
        content = 'A="x\ty"\r\nB=1\x01\x1b[0m\\ "q"\nC=\x7f'
        (self.cfg / "boot.conf").write_bytes(content.encode())
        d = self.run_cgi("file=boot.conf", method="GET")
        self.assertTrue(d["ok"], d)
        self.assertEqual(d["content"], content)


@unittest.skipUnless(ASH, "needs busybox")
class JsonEscape(unittest.TestCase):
    def test_control_bytes(self):
        fn = re.search(r"^json_escape\(\)\s*\{.*?^}", (ROOT / "www/cgi-bin/func.cgi").read_text(encoding="utf-8"),
                       re.M | re.S).group(0)
        for raw in ("a\x01b", "\x1b[31mred", "t\tu\rv\nw", "q\"\\\x1f", "bell\x07", "plain-text_1"):
            with self.subTest(raw=raw):
                r = ash(fn + '\nprintf \'{"v":"%s"}\' "$(json_escape "$1")"'.replace('"$1"', '"$V"'), {"V": raw})
                out = r.stdout.decode()
                self.assertEqual(json.loads(out)["v"], raw, out)
                self.assertFalse(re.search(r"[\x00-\x1f]", out), out)
        r = ash(fn + '\njson_escape "$V"', {"V": "a\x01"})
        self.assertEqual(r.stdout, b"a\\u0001")


@unittest.skipUnless(ASH, "needs busybox")
class WizardMqttAndModes(unittest.TestCase):
    def setUp(self):
        self.t = Path(tempfile.mkdtemp())
        self.cfg = self.t / "config"
        self.cfg.mkdir()
        (self.t / "first_boot").write_text("")
        (self.t / "csrf").write_text(CSRF + "\n")
        (self.cfg / "boot.conf").write_text("PRIVDROP=0\nINTEGRATION_PROFILE=default\n")
        for name in ("mqtt.conf", "telegram.conf"):
            p = self.cfg / name
            p.write_text("MQTT_ENABLE=0\nMQTT_HOST=old\nMQTT_USER=\nMQTT_PASSWORD=\n" if name == "mqtt.conf" else "TELEGRAM_ENABLE=1\n")
            os.chmod(p, 0o644)

    def tearDown(self):
        shutil.rmtree(self.t, ignore_errors=True)

    def post(self, body):
        e = {"PATH": os.environ["PATH"], "REQUEST_METHOD": "POST", "CONTENT_LENGTH": str(len(body)),
             "HTTP_X_CSRF_TOKEN": CSRF, "WZ_FIRST_BOOT_FLAG": str(self.t / "first_boot"), "WZ_CSRF_FILE": str(self.t / "csrf"),
             "WZ_CONFIG": str(self.cfg), "WZ_CARD": str(self.t / "card"), "WZ_SCRIPTS": str(ROOT / "scripts"),
             "WZ_FLASHMODE": str(self.t / "flashmode"), "TC100_STORAGE_FILE": str(self.t / "storage"),
             "WZ_WIFI_CONF": str(self.t / "wpa.conf")}
        r = ash_file(ROOT / "www/cgi-bin/wizard.cgi", e, body.encode())
        return body_json(r.stdout)

    def test_mqtt_user_and_host_are_one_line_and_secret_modes_stay(self):
        d = self.post("profile=frigate_ha&mqtt_host=broker.lan%0Areboot&mqtt_port=1883%0A9&mqtt_user=x%0Areboot&mqtt_pass=abc")
        self.assertTrue(d["ok"], d)
        mq = (self.cfg / "mqtt.conf").read_text(encoding="utf-8")
        self.assertIn("MQTT_USER=x\n", mq)
        self.assertIn("MQTT_HOST=broker.lan\n", mq)
        self.assertIn("MQTT_PORT=1883\n", mq)
        self.assertNotIn("reboot", mq)
        self.assertEqual(mq.count("\n"), len([l for l in mq.splitlines() if "=" in l]))
        for name in ("mqtt.conf", "telegram.conf"):
            self.assertEqual(mode(self.cfg / name), 0o600, name)
        self.assertIn("TELEGRAM_ENABLE=0", (self.cfg / "telegram.conf").read_text(encoding="utf-8"))
        # boot.conf holds no secret: it keeps its mode
        self.assertEqual(mode(self.cfg / "boot.conf") & 0o044, 0o044)
        self.assertFalse(list(self.cfg.glob("*.wztmp.*")))


@unittest.skipUnless(ASH, "needs busybox")
class PasswordCommand(unittest.TestCase):
    def arm(self):
        src = (ROOT / "scripts/action.d/system.sh").read_text(encoding="utf-8")
        i = src.index("    set_http_password|set_all_password)")
        j = src.index("\n    ;;\n", i)
        return src[i:j + 8]

    def run_cmd(self, **fields):
        t = Path(tempfile.mkdtemp())
        try:
            rec = t / "all_password"
            code = (f'all_password() {{ printf "%s" "$1" > {rec}; }}\nhttp_password() {{ echo HTTP_ONLY; }}\n'
                    'restart_service_if_need() { :; }\nschedule_rtsp_restart() { :; }\nwants_json_response() { return 1; }\n'
                    'case "$F_cmd" in\n' + self.arm() + '\nesac\n')
            r = ash(code, fields)
            return r.stdout.decode(), (rec.read_text(encoding="utf-8") if rec.exists() else None)
        finally:
            shutil.rmtree(t, ignore_errors=True)

    def test_http_password_is_the_all_password_command_and_never_echoed(self):
        for cmd, field in (("set_http_password", "F_password"), ("set_http_password", "F_httppassword"),
                           ("set_all_password", "F_password"), ("set_all_password", "F_allpassword")):
            with self.subTest(cmd=cmd, field=field):
                out, got = self.run_cmd(F_cmd=cmd, **{field: "Good-pass1"})
                self.assertEqual(got, "Good-pass1")
                self.assertNotIn("Good-pass1", out)
                self.assertNotIn("HTTP_ONLY", out)
                self.assertIn("Password changed", out)

    def test_no_second_decode(self):
        # func.cgi already decoded the form: a "%41" or a "\x41" typed in the field must be refused, not turned into "A"
        for pw in ("ab%41cd", "ab\\x41cd", "ab%2541"):
            with self.subTest(pw=pw):
                out, got = self.run_cmd(F_cmd="set_http_password", F_password=pw)
                self.assertIsNone(got, out)
                self.assertIn("Refused", out)

    def test_source_has_no_printf_b_decode(self):
        self.assertNotIn("printf '%b' \"${password_raw//%/\\\\x}\"", self.arm())
        self.assertNotIn("Setting http password to", (ROOT / "scripts/action.d/system.sh").read_text(encoding="utf-8"))


@unittest.skipUnless(ASH, "needs busybox")
class ShowlogEscaped(unittest.TestCase):
    def test_dmesg_and_video_log_are_html_escaped(self):
        t = Path(tempfile.mkdtemp())
        try:
            dm = t / "dmesg"
            dm.write_text('#!/bin/sh\necho "usb <script>alert(1)</script> & more"\n')
            os.chmod(dm, 0o755)
            vlog = t / "tc100_rtsp.log"
            vlog.write_text('client <img src=x onerror=alert(2)> & co\n')
            src = (ROOT / "scripts/action.d/logs.sh").read_text(encoding="utf-8")
            src = src.replace("/bin/dmesg", str(dm)).replace("/tmp/logs/tc100_rtsp.log", str(vlog))
            pre = "wants_json_response() { return 1; }\nLOG_DMESG_TAIL_LINES=50\nLOG_VIDEO_TAIL_LINES=50\n"
            for logname, want in (("2", "usb &lt;script&gt;alert(1)&lt;/script&gt; &amp; more"),
                                  ("3", "client &lt;img src=x onerror=alert(2)&gt; &amp; co")):
                with self.subTest(logname=logname):
                    r = ash(pre + src, {"F_cmd": "showlog", "F_logname": logname})
                    out = r.stdout.decode()
                    self.assertIn(want, out)
                    self.assertNotIn("<script>", out)
                    self.assertNotIn("<img", out)
        finally:
            shutil.rmtree(t, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
