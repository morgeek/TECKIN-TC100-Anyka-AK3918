"""[cfglock-1204] AU-18: one lock per settings file (scripts/cfg-lock.sh, the same rules in src/rwconf), run in busybox
ash (the camera's shell):
1. cfg_lock / cfg_unlock: a live lock is waited for (bounded) then refused; a lock of a dead pid, one older than
   CFG_LOCK_MAX_S and one still without pid at the end of the wait are taken over.
2. Concurrent writers (rewrite_config, rwconf, the wizard's set_conf) do not lose a change.
3. configeditor.cgi: the read gives the rev (md5) of the file, a save with an older rev is refused ("stale"), a save
   without rev (an old page) is accepted, a held lock makes the save answer busy; the page sends the rev back.
"""
from pathlib import Path
import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
ASH = shutil.which("busybox")
CC = shutil.which("cc") or shutil.which("gcc")
LOCKLIB = ROOT / "scripts/cfg-lock.sh"


def text(p):
    return (ROOT / p).read_text(encoding="utf-8")


def dead_pid():
    p = subprocess.Popen(["true"])
    p.wait()
    return p.pid


@unittest.skipUnless(ASH, "needs busybox")
class Base(unittest.TestCase):
    def setUp(self):
        self.t = Path(tempfile.mkdtemp())
        self.locks = self.t / "locks"
        self.locks.mkdir()
        self.env = dict(os.environ, CFG_LOCK_DIR=str(self.locks), TC100_CFG_LOCK_LIB=str(LOCKLIB))

    def tearDown(self):
        shutil.rmtree(self.t, ignore_errors=True)

    def ash(self, code, timeout=30, **env):
        e = dict(self.env)
        e.update(env)
        return subprocess.run([ASH, "ash", "-c", code], capture_output=True, text=True, env=e, timeout=timeout)

    def hold(self, name, pid, ts=None):
        d = self.locks / ("cfglock." + name)
        d.mkdir()
        if pid is not None:
            (d / "pid").write_text("%d\n" % pid)
        if ts is not None:
            (d / "ts").write_text("%d\n" % ts)
        return d


class Helper(Base):
    def lock(self, name, wait=1, **env):
        return self.ash('. %s; cfg_lock /x/%s; echo "rc=$?"' % (LOCKLIB, name), CFG_LOCK_WAIT=str(wait), **env)

    def test_lock_unlock(self):
        r = self.ash('. %s; cfg_lock /mnt/config/boot.conf || exit 9; d="$CFG_LOCK_DIR/cfglock.boot.conf"; '
                     '[ -d "$d" ] && read p < "$d/pid" && read t < "$d/ts" && echo "held $p $t"; '
                     'cfg_unlock /mnt/config/boot.conf; [ -e "$d" ] || echo released' % LOCKLIB)
        self.assertIn("held ", r.stdout, r.stderr)
        self.assertIn("released", r.stdout)
        self.assertEqual(list(self.locks.iterdir()), [])

    def test_live_lock_waited_for_then_refused(self):
        d = self.hold("boot.conf", os.getpid())
        t0 = time.time()
        r = self.lock("boot.conf", wait=1)
        self.assertIn("rc=1", r.stdout)
        self.assertGreaterEqual(time.time() - t0, 0.9)
        self.assertLess(time.time() - t0, 6)
        self.assertIn("nothing written", r.stderr)
        self.assertEqual((d / "pid").read_text(encoding="utf-8").strip(), str(os.getpid()))      # left alone

    def test_live_lock_released_during_the_wait(self):
        d = self.hold("boot.conf", os.getpid())
        p = subprocess.Popen([ASH, "ash", "-c", '. %s; cfg_lock /a/boot.conf; echo "rc=$?"' % LOCKLIB],
                             stdout=subprocess.PIPE, text=True, env=dict(self.env, CFG_LOCK_WAIT="5"))
        time.sleep(0.6)
        shutil.rmtree(d)
        out, _ = p.communicate(timeout=10)
        self.assertIn("rc=0", out)

    def test_dead_pid_taken_over(self):
        self.hold("boot.conf", dead_pid(), 1)
        r = self.lock("boot.conf", wait=0)
        self.assertIn("rc=0", r.stdout, r.stderr)
        self.assertIn("taken over", r.stderr)
        self.assertEqual([p.name for p in self.locks.iterdir()], ["cfglock.boot.conf"])  # no .stale left

    def test_old_lock_taken_over(self):
        up = self.t / "uptime"
        up.write_text("1000.42 5.00\n")
        self.hold("boot.conf", os.getpid(), 100)
        self.assertIn("rc=0", self.lock("boot.conf", wait=0, CFG_LOCK_UPTIME=str(up)).stdout)
        shutil.rmtree(self.locks / "cfglock.boot.conf")
        self.hold("boot.conf", os.getpid(), 995)                                 # 5 s old: live
        self.assertIn("rc=1", self.lock("boot.conf", wait=0, CFG_LOCK_UPTIME=str(up)).stdout)

    def test_lock_without_pid_taken_over_after_the_wait(self):
        self.hold("boot.conf", None)
        t0 = time.time()
        self.assertIn("rc=0", self.lock("boot.conf", wait=1).stdout)
        self.assertGreaterEqual(time.time() - t0, 0.9)

    def test_unlock_leaves_a_lock_of_another_process(self):
        d = self.hold("boot.conf", os.getpid())
        self.ash('. %s; cfg_unlock /a/boot.conf; cfg_unlock_all' % LOCKLIB)
        self.assertTrue(d.exists())

    def test_cfg_unlock_all(self):
        r = self.ash('. %s; cfg_lock /a/one.conf; cfg_lock /a/two.conf; ls "$CFG_LOCK_DIR" | wc -l; cfg_unlock_all; '
                     'ls "$CFG_LOCK_DIR" | wc -l' % LOCKLIB)
        self.assertEqual(r.stdout.split(), ["2", "0"])


class ConcurrentWriters(Base):
    N = 12

    def start_all(self, cmds):
        go = self.t / "go"
        procs = [subprocess.Popen([ASH, "ash", "-c", 'while [ ! -e "$GO" ]; do sleep 0.05; done; ' + c],
                                  env=dict(self.env, GO=str(go)), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                 for c in cmds]
        time.sleep(0.5)
        go.write_text("")
        for p in procs:
            p.wait(60)
        return procs

    def rewrite(self, f, k, v):
        return '. %s; rewrite_config %s %s %s' % (ROOT / "scripts/common_functions.sh", f, k, v)

    def check_all(self, f, keys):
        body = f.read_text(encoding="utf-8")
        for k in keys:
            self.assertIn("%s=new" % k, body, body)
        self.assertEqual(list(self.locks.iterdir()), [])

    def test_rewrite_config_writers_lose_nothing(self):
        f = self.t / "boot.conf"
        keys = ["K%d" % i for i in range(self.N)]
        f.write_text("".join("%s=old\n" % k for k in keys))
        procs = self.start_all([self.rewrite(f, k, "new") for k in keys])
        self.assertEqual([p.returncode for p in procs], [0] * self.N)
        self.check_all(f, keys)

    @unittest.skipUnless(CC, "needs a C compiler")
    def test_rwconf_and_rewrite_config_together_lose_nothing(self):
        exe = self.t / "rwconf"
        subprocess.run([CC, "-O1", "-Wall", "-Wextra", "-o", str(exe), str(ROOT / "src/rwconf/rwconf.c")], check=True)
        f = self.t / "rtspserver.conf"
        keys = ["K%d" % i for i in range(self.N)]
        f.write_text("".join("%s=old\n" % k for k in keys))
        cmds = [("%s %s w ' ' %s new" % (exe, f, k)) if i % 2 else self.rewrite(f, k, "new")
                for i, k in enumerate(keys)]
        procs = self.start_all(cmds)
        self.assertEqual([p.returncode for p in procs], [0] * self.N)
        self.check_all(f, keys)

    def test_wizard_set_conf_takes_the_lock(self):
        s = text("www/cgi-bin/wizard.cgi")
        fn = s[s.index("set_conf() {"):]
        fn = fn[:fn.index("\n}\n") + 3]
        f = self.t / "boot.conf"
        keys = ["K%d" % i for i in range(self.N)]
        f.write_text("".join("%s=old\n" % k for k in keys))
        lib = self.t / "setconf.sh"
        lib.write_text(". %s\n%s" % (LOCKLIB, fn))
        procs = self.start_all(['. %s; set_conf %s %s new' % (lib, f, k) for k in keys])
        self.assertEqual([p.returncode for p in procs], [0] * self.N)
        self.check_all(f, keys)
        # a live holder: refused after the wait, the file untouched
        self.hold("boot.conf", os.getpid())
        r = self.ash('. %s; set_conf %s K0 later' % (lib, f), CFG_LOCK_WAIT="0")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("K0=new", f.read_text(encoding="utf-8"))

    def test_rewrite_config_refuses_while_held_and_skips_the_lock_when_unchanged(self):
        f = self.t / "boot.conf"
        f.write_text("A=1\n")
        self.hold("boot.conf", os.getpid())
        self.assertEqual(self.ash(self.rewrite(f, "A", "1"), CFG_LOCK_WAIT="0").returncode, 0)   # no change: no lock
        self.assertEqual(self.ash(self.rewrite(f, "A", "2"), CFG_LOCK_WAIT="0").returncode, 1)
        self.assertEqual(f.read_text(encoding="utf-8"), "A=1\n")

    @unittest.skipUnless(CC, "needs a C compiler")
    def test_rwconf_lock_rules(self):
        exe = self.t / "rwconf"
        subprocess.run([CC, "-O1", "-Wall", "-Wextra", "-o", str(exe), str(ROOT / "src/rwconf/rwconf.c")], check=True)
        f = self.t / "rtspserver.conf"
        f.write_text("PORT=554\n")
        d = self.hold("rtspserver.conf", os.getpid())
        r = subprocess.run([str(exe), str(f), "w", " ", "PORT", "8554"], capture_output=True, text=True,
                           env=dict(self.env, CFG_LOCK_WAIT="0"))
        self.assertEqual(r.returncode, 1)
        self.assertEqual(f.read_text(encoding="utf-8"), "PORT=554\n")
        # a read takes no lock
        r = subprocess.run([str(exe), str(f), "r", " ", "PORT"], capture_output=True, text=True, env=self.env)
        self.assertEqual(r.stdout, "554\n")
        shutil.rmtree(d)
        self.hold("rtspserver.conf", dead_pid())
        r = subprocess.run([str(exe), str(f), "w", " ", "PORT", "8554"], capture_output=True, text=True,
                           env=dict(self.env, CFG_LOCK_WAIT="0"))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(f.read_text(encoding="utf-8"), "PORT=8554\n")
        self.assertEqual(list(self.locks.iterdir()), [])


class Editor(Base):
    def setUp(self):
        super().setUp()
        self.cfg = self.t / "config"
        self.cfg.mkdir()
        s = text("www/cgi-bin/configeditor.cgi")
        a, b = s.index("if [ -r /mnt/www/cgi-bin/func.cgi ]"), s.index("CONFIG_ROOT=")
        prelude = ". " + str(ROOT / "www/cgi-bin/func.cgi") + "\n"
        prelude += "rate_limit_check() { :; }; audit_log_event() { :; }; sync() { :; }; mutation_guard() { :; }\n"
        s = s[:a] + prelude + s[b:]
        s = s.replace("/mnt/config", str(self.cfg)).replace("/tmp/configeditor-", str(self.t / "configeditor-"))
        s = s.replace("sh /mnt/scripts/presence-mode.sh", ":")
        self.cgi = self.t / "configeditor.cgi"
        self.cgi.write_text(s)

    def run_cgi(self, query, data=b"", method="POST", **env):
        e = dict(self.env, REQUEST_METHOD=method, QUERY_STRING=query, CONTENT_LENGTH=str(len(data)),
                 FUNC_CGI_SKIP_BODY="1", CONFIG_TX_LIB=str(ROOT / "scripts/config-transaction.sh"),
                 TC100_SECRET_MODES=str(ROOT / "scripts/secret-modes.sh"))
        e.update(env)
        r = subprocess.run([ASH, "ash", str(self.cgi)], input=data, capture_output=True, env=e, timeout=30)
        out = r.stdout.decode()
        return json.loads(out[out.index("{"):])

    def test_stale_save_refused_fresh_and_old_page_saves_accepted(self):
        p = self.cfg / "onvif.conf"
        p.write_text("ONVIF_PORT=8000\n")
        d = self.run_cgi("cmd=read&file=onvif.conf", method="GET")
        self.assertTrue(d["ok"], d)
        rev = d["rev"]
        self.assertRegex(rev, "^[0-9a-f]{32}$")
        # another writer (MQTT through rewrite_config) changes the file after the page loaded it
        r = self.ash('. %s; rewrite_config %s ONVIF_PORT 8001' % (ROOT / "scripts/common_functions.sh", p))
        self.assertEqual(r.returncode, 0, r.stderr)
        d = self.run_cgi("cmd=save&file=onvif.conf&rev=" + rev, b"ONVIF_PORT=8080\n")
        self.assertFalse(d["ok"])
        self.assertEqual(d.get("code"), "stale")
        self.assertIn("reload", d["error"])
        self.assertEqual(p.read_text(encoding="utf-8"), "ONVIF_PORT=8001\n")
        # reloaded: the save goes through and gives the next rev
        rev = self.run_cgi("cmd=read&file=onvif.conf", method="GET")["rev"]
        d = self.run_cgi("cmd=save&file=onvif.conf&rev=" + rev, b"ONVIF_PORT=8080\n")
        self.assertTrue(d["ok"], d)
        self.assertEqual(p.read_bytes(), b"ONVIF_PORT=8080\n")
        self.assertEqual(d["rev"], self.run_cgi("cmd=read&file=onvif.conf", method="GET")["rev"])
        # a page of an older version sends no rev: no check, as before
        d = self.run_cgi("cmd=save&file=onvif.conf", b"ONVIF_PORT=8081\n")
        self.assertTrue(d["ok"], d)
        self.assertEqual(list(self.locks.iterdir()), [])

    def test_template_rev_and_busy(self):
        (self.cfg / "onvif.conf.dist").write_text("ONVIF_PORT=8000\n")
        d = self.run_cgi("cmd=read&file=onvif.conf", method="GET")
        self.assertEqual((d["source"], d["rev"]), ("dist", "none"))
        p = self.cfg / "onvif.conf"
        p.write_text("ONVIF_PORT=8000\n")                     # created since: "none" is stale now
        self.assertEqual(self.run_cgi("cmd=save&file=onvif.conf&rev=none", b"ONVIF_PORT=1\n").get("code"), "stale")
        lock = self.hold("onvif.conf", os.getpid())
        d = self.run_cgi("cmd=save&file=onvif.conf", b"ONVIF_PORT=8080\n", CFG_LOCK_WAIT="0")
        self.assertEqual(d.get("code"), "busy")
        self.assertEqual(p.read_text(encoding="utf-8"), "ONVIF_PORT=8000\n")
        self.assertTrue(lock.exists())
        self.assertFalse(list(self.cfg.glob("*.write.*")))

    def test_page_sends_the_rev_back(self):
        h = text("www/configeditor.html")
        self.assertIn("lastRev = typeof d.rev === 'string' ? d.rev : '';", h)
        self.assertIn("(lastRev ? '&rev=' + encodeURIComponent(lastRev) : '')", h)
        self.assertIn("d.code === 'stale'", h)


class Wiring(unittest.TestCase):
    def test_writers_use_the_lock(self):
        cf = text("scripts/common_functions.sh")
        rc = cf[cf.index("rewrite_config(){"):cf.index("install_config()")]
        self.assertLess(rc.index('cfg_lock "$cfg_path"'), rc.index('grep -q "^[[:space:]]*${cfg_key}='))
        self.assertLess(rc.index('cfg_unlock "$cfg_path"'), rc.index('[ "${CFG_NO_SYNC:-0}" = 1 ] || sync'))
        self.assertIn("/mnt/scripts/cfg-lock.sh", cf[:cf.index("rewrite_config(){")])
        pm = text("scripts/presence-mode.sh")
        ps = pm[pm.index("presence_configure()"):pm.index("presence_apply()")]
        self.assertLess(ps.index('cfg_lock "$PRESENCE_CONFIG"'), ps.index('cp "$PRESENCE_CONFIG" "$_pr_tmp"'))
        self.assertLess(ps.index('mv -f "$_pr_tmp" "$PRESENCE_CONFIG"'), ps.rindex('cfg_unlock "$PRESENCE_CONFIG"'))
        ce = text("www/cgi-bin/configeditor.cgi")
        self.assertNotIn("/tmp/configeditor-${_file}.lock", ce)
        sv = ce[ce.index("  save)"):]
        self.assertLess(sv.index('cfg_unlock "$_path"'), sv.index("sh /mnt/scripts/presence-mode.sh current"))
        self.assertIn("cfg_unlock_all", text("scripts/mqtt.d/daemon.sh"))

    def test_every_rwconf_write_of_the_actions_is_checked(self):
        """a busy (or failed) rwconf write ends the web action with an error, never a silent success"""
        for f in sorted((ROOT / "scripts/action.d").glob("*.sh")):
            lines = f.read_text(encoding="utf-8").split("\n")
            for i, line in enumerate(lines):
                if "/mnt/bin/rwconf" not in line or " w " not in line + " " or line.lstrip().startswith("#"):
                    continue
                if " r " in line:
                    continue
                j = i
                while lines[j].rstrip().endswith("\\"):
                    j += 1
                with self.subTest(file=f.name, line=i + 1):
                    self.assertTrue("if ! /mnt/bin/rwconf" in line or lines[j].rstrip().endswith("|| config_write_failed"),
                                    lines[i])


class RefusedWrites(Base):
    """AU-18 follow-up: a refused write reaches the user (web action error, MQTT "failed"); presence keeps the lock short"""

    def test_action_answers_an_error_and_stops(self):
        a = text("www/cgi-bin/action.cgi")
        fn = a[a.index("  config_write_failed() {"):]
        fn = fn[:fn.index("\n  }\n") + 5]
        f = self.t / "boot.conf"
        f.write_text("A=1\n")
        lib = self.t / "act.sh"
        lib.write_text("wants_json_response() { true; }\n"
                       "json_body_err() { printf '{\"ok\":false,\"code\":\"%s\",\"error\":\"%s\"}\\n' \"$1\" \"$2\"; }\n"
                       + fn + "CFG_REFUSED_HOOK=config_write_failed\n")
        self.hold("boot.conf", os.getpid())
        cf = ROOT / "scripts/common_functions.sh"
        r = self.ash('. %s; . %s; rewrite_config %s A 2; echo AFTER-REWRITE' % (cf, lib, f), CFG_LOCK_WAIT="0")
        self.assertIn('"code":"CONFIG_WRITE_FAILED"', r.stdout)
        self.assertNotIn("AFTER-REWRITE", r.stdout)
        self.assertEqual(f.read_text(encoding="utf-8"), "A=1\n")
        # a busy rwconf: the same answer, nothing after it runs (no restart scheduled)
        r = self.ash('. %s; . %s; false || config_write_failed; echo RESTART' % (cf, lib))
        self.assertIn('"code":"CONFIG_WRITE_FAILED"', r.stdout)
        self.assertNotIn("RESTART", r.stdout)

    def test_mqtt_not_applied_when_a_write_was_refused(self):
        m = text("scripts/mqtt.d/commands.sh")
        fn = m[m.index("publish_command_result()\n{"):]
        fn = fn[:fn.index("\n}\n") + 3]
        log = self.t / "pub.log"
        lib = self.t / "pub.sh"
        lib.write_text("_get_now_ts() { _gts_now=1; }\njson_escape() { JSON_ESCAPE_VAL=$1; }\n"
                       "mqtt_publish_topic_suffix() { printf '%%s %%s\\n' \"$1\" \"$2\" >> %s; }\n%s" % (log, fn))
        r = self.ash('. %s; command_rc=0; CFG_WRITE_REFUSED=1; publish_command_result flip applied "Applied flip=on." 1 '
                     'mqtt command; echo "rc=$command_rc"' % lib)
        self.assertIn("rc=1", r.stdout)
        res = json.loads(log.read_text(encoding="utf-8").split("\n")[0].split(" ", 1)[1])
        self.assertEqual((res["status"], res["ok"]), ("failed", 0))
        log.unlink()
        self.ash('. %s; CFG_WRITE_REFUSED=; publish_command_result flip applied "Applied flip=on." 1 mqtt command' % lib)
        res = json.loads(log.read_text(encoding="utf-8").split("\n")[0].split(" ", 1)[1])
        self.assertEqual((res["status"], res["ok"]), ("applied", 1))
        self.assertIn("CFG_WRITE_REFUSED=\t", m[m.index("handle_command_payload()"):])
        self.assertIn('imageflip "$_fm_new" || CFG_WRITE_REFUSED=1', m)

    def test_presence_save_keeps_the_lock_short_and_loses_nothing(self):
        conf = self.t / "presence.conf"
        conf.write_text(text("config/presence.conf.dist") + "OTHER=old\n")
        boot, rtsp = self.t / "boot.conf", self.t / "rtspserver.conf"
        boot.write_text("PRIVACY_SCREEN=0\nREC_LOCAL=0\n")
        rtsp.write_text("mdenabled=0\n")
        log = self.t / "sync.log"
        wrap = self.t / "presence-run.sh"
        # each inner rewrite takes 0.4 s (secret_file_attrs), so the save holds the presence.conf lock for ~2 s; a
        # sync while that lock is held is logged
        wrap.write_text('. %s\nsecret_file_attrs() { sleep 0.4; }\n'
                        'sync() { _cfg_lock_self; _sp=; read -r _sp < "$CFG_LOCK_DIR/cfglock.presence.conf/pid" 2>/dev/null; '
                        '[ "$_sp" = "$CFG_LOCK_PID" ] && echo UNDER-LOCK >> %s; :; }\n'
                        'set -- configure away 1 0 0 0\n. %s\n' % (ROOT / "scripts/common_functions.sh", log,
                                                                  ROOT / "scripts/presence-mode.sh"))
        env = dict(self.env, PRESENCE_CONFIG=str(conf), PRESENCE_DEFAULTS=str(self.t / "none.dist"),
                   PRESENCE_LOCK=str(self.t / "presence.lock"), PRESENCE_BOOT_CONFIG=str(boot),
                   PRESENCE_RTSP_CONFIG=str(rtsp))
        p = subprocess.Popen([ASH, "ash", str(wrap)], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             text=True)
        time.sleep(0.6)
        self.assertTrue((self.locks / "cfglock.presence.conf").exists(), "the save holds the lock")
        # another writer (MQTT) waits for it, then writes: neither change is lost and no lock is robbed
        r = self.ash('. %s; rewrite_config %s OTHER new' % (ROOT / "scripts/common_functions.sh", conf),
                     CFG_LOCK_WAIT="5")
        out, err = p.communicate(timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("taken over", r.stderr + err)
        self.assertIn('"saved":true', out, err)
        body = conf.read_text(encoding="utf-8")
        self.assertIn("OTHER=new", body)
        self.assertIn("PRESENCE_AWAY_CONFIGURED=1", body)
        self.assertIn("PRESENCE_AWAY_MOTION=0", body)
        self.assertIn("PRESENCE_AWAY_PRIVACY=1", body)
        self.assertFalse(log.exists(), "no sync while the presence.conf lock is held")
        self.assertEqual(list(self.locks.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
