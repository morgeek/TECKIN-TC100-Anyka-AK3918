"""[ota-3.5] One-click signed update from the web UI (roadmap 3.5.0 R3, docs/linux-port/upgrade-3.5/r3-clips-failover-ota.md (c),
owner's decisions of 2026-12-07), run in busybox ash with /tmp and /mnt moved into a temporary folder:

  - scripts/update-check.sh keeps the asset URL of tc100-<version>-update.tar only when it is the exact release download
    address of the fixed repository;
  - update.cgi cmd=check / fetch / fetchstatus with the REAL v3/install/update66.sh check (signature policy, SHA256SUMS,
    md5, sizes), a stub tc100-sigcheck (the "signature" is the sha256 of SHA256SUMS) and a stub client (/mnt/bin/curl)
    serving a fixture package: refused without the signature policy or a key, refused on a foreign URL, a tampered
    package refused before anything is staged (and nothing ever reaches flashw), the no-card path stops the services and
    brings them back with a restart, the fetchstatus states;
  - the page wiring, the CA bundle filter, MQTT never downloading.
Nothing here touches a flash, U-Boot or its environment.
Run: python3 -m unittest tests.test_update_fetch -v
"""
from pathlib import Path
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
ASH = shutil.which("busybox")
CSRF = "0123456789abcdef0123456789abcdef"
PREFIX = "https://github.com/morgeek/TECKIN-TC100-Anyka-AK3918/releases/download/"
NAMES = ("VERSION", "stack.sqfs", "c66.img", "c66rd.gz", "MD5SUMS")


def make_tar(version="3.5.0", signed=True, tamper=None, sign_bad=False):
    files = {"VERSION": (version + "\n").encode(), "stack.sqfs": b"hsqs" + os.urandom(2000),
             "c66.img": os.urandom(1500), "c66rd.gz": os.urandom(1500)}
    files["MD5SUMS"] = "".join("%s  %s\n" % (hashlib.md5(files[n]).hexdigest(), n)
                               for n in ("stack.sqfs", "c66.img", "c66rd.gz", "VERSION")).encode()
    files["SHA256SUMS"] = "".join("%s  %s\n" % (hashlib.sha256(files[n]).hexdigest(), n) for n in NAMES).encode()
    if signed:
        files["SHA256SUMS.sig"] = (hashlib.sha256(files["SHA256SUMS"]).hexdigest() + ("0" if sign_bad else "")).encode() + b"\n"
    if tamper:		# one byte changed after signing
        b = bytearray(files[tamper])
        b[len(b) // 2] ^= 1
        files[tamper] = bytes(b)
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.USTAR_FORMAT) as tf:
        for name in ("VERSION", "stack.sqfs", "c66.img", "c66rd.gz", "MD5SUMS", "SHA256SUMS", "SHA256SUMS.sig"):
            if name in files:
                info = tarfile.TarInfo(name)
                info.size = len(files[name])
                tf.addfile(info, io.BytesIO(files[name]))
    return buf.getvalue()


def api_json(tag="v3.5.0", size=12345, url=None, name=None):
    ver = tag[1:] if tag.startswith("v") else tag
    name = name or "tc100-%s-update.tar" % ver
    return json.dumps({"tag_name": tag, "html_url": "https://github.com/morgeek/TECKIN-TC100-Anyka-AK3918/releases/tag/" + tag,
                       "body": "notes", "assets": [
                           {"name": "tc100-%s-sd.zip" % ver, "size": 99, "browser_download_url": PREFIX + tag + "/tc100-%s-sd.zip" % ver},
                           {"name": name, "size": size, "browser_download_url": url or (PREFIX + tag + "/" + name)}]})


def body_json(out):
    text = out.decode()
    return json.loads(text[text.index("{"):])


def wait_for(path, seconds):
    end = time.time() + seconds
    while time.time() < end:
        if path.exists():
            return True
        time.sleep(0.1)
    return path.exists()


@unittest.skipUnless(ASH, "needs busybox")
class OneClickUpdate(unittest.TestCase):
    def setUp(self):
        self.t = t = Path(tempfile.mkdtemp())
        for d in ("tmp", "mnt/controlscripts", "mnt/scripts", "mnt/v3/install/update-keys", "mnt/config/update-keys",
                  "mnt/bin", "mnt/sd", "mnt/v3/linux66-sd", "mtd"):
            (t / d).mkdir(parents=True)
        (t / "tmp/flashmode").write_text("")
        (t / "tmp/csrf_token").write_text(CSRF + "\n")
        (t / "mnt/VERSION").write_text("3.4.0\n")
        (t / "mnt/config/boot.conf").write_text("UPDATE_REQUIRE_SIG=1\n")
        (t / "mnt/v3/install/update-keys/b0b2065e.pub").write_text("ab" * 32 + " test\n")
        (t / "meminfo").write_text("MemAvailable:   99999 kB\n")
        (t / "mounts").write_text("rootfs / rootfs rw 0 0\n")
        self.calls = t / "calls.log"
        for sv in ("recording", "motion-detection", "auto-night-detection", "rtsp-h26x", "mqtt-bridge", "onvif"):
            p = t / "mnt/controlscripts" / sv
            extra = f'printf "MemAvailable: 99999 kB\\n" > {t}/meminfo\n' if sv == "rtsp-h26x" else ""
            p.write_text(f'#!/bin/sh\necho "{sv} $1" >> {self.calls}\n{extra}')
            os.chmod(p, 0o755)
        (t / "mnt/scripts/reboot-tracker.sh").write_text(f'#!/bin/sh\nprintf "%s\\n" "$2" >> {t}/intent\n')
        shutil.copy(ROOT / "scripts/jsonflat.awk", t / "mnt/scripts/jsonflat.awk")
        # anything that would write the flash leaves a trace
        for fw in ("mnt/v3/linux66-sd/flashw", "mnt/bin/flashw"):
            (t / fw).write_text(f'#!/bin/sh\necho "flashw $*" >> {t}/flashw.log\n')
            os.chmod(t / fw, 0o755)
        # tc100-sigcheck stand-in: "keys" counts the .pub files, "verify" accepts the sha256 of SHA256SUMS as the signature
        sc = t / "mnt/bin/tc100-sigcheck"
        sc.write_text('#!/bin/sh\ncase "$1" in\n'
                      'keys) shift; n=0; for d in "$@"; do for f in "$d"/*.pub; do [ -f "$f" ] && n=$((n + 1)); done; done; echo $n ;;\n'
                      f'verify) [ -f {t}/verify4 ] && exit 4; w=$(sha256sum "$2" | cut -d" " -f1); [ "$(cat "$3")" = "$w" ] && {{ echo "signed b0b2065e"; exit 0; }}; exit 1 ;;\n'
                      '*) exit 2 ;;\nesac\n')
        os.chmod(sc, 0o755)
        # the HTTPS client: the GitHub API answer, else the package (or an error exit code, or a pause while "hold" exists)
        self.api = t / "api.json"
        self.asset = t / "asset.tar"
        cl = t / "mnt/bin/curl"
        cl.write_text(f'#!/bin/sh\nprintf "%s\\n" "$*" >> {t}/curl.log\nurl=; for a; do url=$a; done\n'
                      f'case "$url" in https://api.github.com/*) cat {self.api}; exit 0 ;; esac\n'
                      f'[ -f {t}/fail_rc ] && {{ echo "tc100-fetch: simulated failure" >&2; exit $(cat {t}/fail_rc); }}\n'
                      f'head -c 1024 {self.asset}; while [ -f {t}/hold ]; do sleep 0.1; done; tail -c +1025 {self.asset}\n')
        os.chmod(cl, 0o755)
        mtd = t / "mtd"
        for i, (n, size) in enumerate((("stack", 6291456), ("kernel", 2097152), ("initrd", 2097152), ("vendor", 131072))):
            (mtd / ("mtd%d" % i)).mkdir()
            (mtd / ("mtd%d" % i) / "name").write_text(n + "\n")
            (mtd / ("mtd%d" % i) / "size").write_text("%d\n" % size)
        (t / "mnt/v3/install/imgcheck.sh").write_text("initrd_img_check() { echo ok; }\nkernel_img_check() { echo ok; }\n")

        def moved(src):
            src = re.sub(r"/(tmp|mnt)/", lambda m: f"{t}/{m.group(1)}/", src)
            return (src.replace("/proc/meminfo", f"{t}/meminfo").replace("/proc/sys/vm/drop_caches", f"{t}/drop_caches")
                    .replace("/proc/mounts", f"{t}/mounts").replace("/sys/class/mtd", str(mtd)))
        (t / "mnt/v3/install/update66.sh").write_text(moved((ROOT / "v3/install/update66.sh").read_text(encoding="utf-8")))
        (t / "mnt/scripts/update-check.sh").write_text(moved((ROOT / "scripts/update-check.sh").read_text(encoding="utf-8")))
        src = moved((ROOT / "www/cgi-bin/update.cgi").read_text(encoding="utf-8"))
        prelude = f'reboot() {{ : > {t}/rebooted; }}\nkillall() {{ :; }}\nsync() {{ :; }}\n'
        self.cgi_path = t / "update.cgi"
        self.cgi_path.write_text(src.replace("#!/bin/sh\n", "#!/bin/sh\n" + prelude, 1))
        self.release()

    def tearDown(self):
        (self.t / "hold").unlink(missing_ok=True)
        (self.t / "tmp/update66.idle").unlink(missing_ok=True)
        end = time.time() + 10
        while (self.t / "tmp/update66.fetching").exists() and time.time() < end:
            time.sleep(0.1)
        shutil.rmtree(self.t, ignore_errors=True)

    def release(self, tar=None, **kw):
        data = tar if tar is not None else make_tar()
        self.asset.write_bytes(data)
        kw.setdefault("size", len(data))
        self.api.write_text(api_json(**kw))

    def env(self, method, cmd):
        return {"PATH": os.environ["PATH"], "REQUEST_METHOD": method, "QUERY_STRING": f"cmd={cmd}",
                "CONTENT_LENGTH": "0", "HTTP_X_CSRF_TOKEN": CSRF}

    def cgi(self, method, cmd, data=b"", **extra):
        e = self.env(method, cmd)
        e["CONTENT_LENGTH"] = str(len(data))
        e.update(extra)
        r = subprocess.run([ASH, "ash", str(self.cgi_path)], input=data, capture_output=True, env=e, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return body_json(r.stdout)

    def fetch_done(self, seconds=30):
        end = time.time() + seconds
        while time.time() < end:
            d = self.cgi("GET", "fetchstatus")
            if d["state"] == "done":
                return d["result"]
            time.sleep(0.2)
        self.fail("the download did not end")

    def downloads(self):
        log = self.t / "curl.log"
        return [l for l in (log.read_text().splitlines() if log.exists() else []) if "api.github.com" not in l]

    def assert_nothing_written(self):
        self.assertFalse((self.t / "flashw.log").exists(), "flashw was called")
        self.assertFalse((self.t / "tmp/update66.running").exists() and not (self.t / "rebooted").exists())

    # ---- update-check.sh
    def test_check_keeps_the_asset_of_the_fixed_repository(self):
        d = self.cgi("POST", "check")
        self.assertTrue(d["ok"], d)
        self.assertEqual((d["latest"], d["ota"], d["asset_size"]), ("v3.5.0", "ok", self.asset.stat().st_size), d)
        self.assertTrue(d["release_url"].startswith("https://github.com/morgeek/TECKIN-TC100-Anyka-AK3918/releases/"))
        st = json.loads((self.t / "tmp/update_status.json").read_text())
        self.assertEqual(st["asset_url"], PREFIX + "v3.5.0/tc100-3.5.0-update.tar")
        self.assertEqual((st["update_available"], st["latest_version"]), (1, "v3.5.0"))
        self.assertEqual(self.downloads(), [])		# a check never downloads the package

    def test_foreign_asset_url_is_not_kept(self):
        for url in ("https://github.com/evil/TECKIN-TC100-Anyka-AK3918/releases/download/v3.5.0/tc100-3.5.0-update.tar",
                    "http://github.com/morgeek/TECKIN-TC100-Anyka-AK3918/releases/download/v3.5.0/tc100-3.5.0-update.tar",
                    PREFIX + "v3.4.9/tc100-3.5.0-update.tar", "https://example.com/tc100-3.5.0-update.tar"):
            self.release(url=url)
            d = self.cgi("POST", "check")
            self.assertNotIn("asset_url", (self.t / "tmp/update_status.json").read_text(), url)
            # [sign-release] R4c: a release without its canonical asset is not offered at all
            self.assertEqual(d["ota"], "noupdate", (url, d))
            self.assertEqual(self.cgi("POST", "fetch")["error"], "noupdate")
        self.assertEqual(self.downloads(), [])

    def test_release_not_offered_before_the_owner_signs_it(self):
        """[sign-release] R4c: the CI publishes tc100-<version>-update-unsigned.tar; until the owner's signing step adds
        tc100-<version>-update.tar the cameras see no update (no "package refused"); once it is there, it is offered"""
        self.release(name="tc100-3.5.0-update-unsigned.tar")
        d = self.cgi("POST", "check")
        st = json.loads((self.t / "tmp/update_status.json").read_text())
        self.assertEqual((st["update_available"], st["latest_version"]), (0, "3.4.0"), st)
        self.assertNotIn("asset_url", st)
        self.assertNotIn("release_url", st)
        self.assertEqual(d["ota"], "noupdate", d)
        self.assertEqual(self.cgi("POST", "fetch")["error"], "noupdate")
        self.release()		# signed: the canonical name now exists
        d = self.cgi("POST", "check")
        st = json.loads((self.t / "tmp/update_status.json").read_text())
        self.assertEqual((st["update_available"], st["latest_version"], d["ota"]), (1, "v3.5.0", "ok"), (st, d))
        self.assertEqual(st["asset_url"], PREFIX + "v3.5.0/tc100-3.5.0-update.tar")
        self.assertEqual(self.downloads(), [])

    def test_planted_status_file_cannot_redirect_the_download(self):
        evil = "https://example.com/morgeek/TECKIN-TC100-Anyka-AK3918/releases/download/v3.5.0/tc100-3.5.0-update.tar"
        (self.t / "tmp/update_status.json").write_text(
            '{"update_available":1,"latest_version":"v3.5.0","current_version":"3.4.0","last_check":1,"asset_url":"%s","asset_size":5000}\n' % evil)
        d = self.cgi("POST", "fetch")
        self.assertEqual(d["error"], "url", d)
        self.assertEqual(self.downloads(), [])

    def test_f7_auto_selects_f7_asset_and_reports_layout(self):
        """F7 A/B cameras (stack_a + stack_b) offer and accept only tc100-<ver>-f7-update.tar, and report layout/cfg size."""
        mtd = self.t / "mtd"
        shutil.rmtree(mtd)
        mtd.mkdir()
        for i, (n, size) in enumerate((("stack_a", 1896448), ("stack_b", 1896448), ("kernel", 2097152), ("initrd", 2097152), ("vendor", 28672))):
            (mtd / ("mtd%d" % i)).mkdir()
            (mtd / ("mtd%d" % i) / "name").write_text(n + "\n")
            (mtd / ("mtd%d" % i) / "size").write_text("%d\n" % size)
        (self.t / "tmp/ab-slot").write_text("b\n")
        # Release carrying only the F6 asset must NOT be offered to an F7 camera
        self.release(name="tc100-3.5.0-update.tar")
        d = self.cgi("POST", "check")
        self.assertEqual((d["ota"], d["flash_layout"], d["ab_slot"], d["cfg_cap_kb"]), ("noupdate", "f7", "b", 64), d)
        # Release carrying the F7 asset is accepted and selected automatically
        self.release(name="tc100-3.5.0-f7-update.tar")
        d = self.cgi("POST", "check")
        self.assertEqual((d["ota"], d["flash_layout"], d["ab_slot"], d["ab_confirmed"], d["cfg_cap_kb"]), ("ok", "f7", "b", True, 64), d)
        st = json.loads((self.t / "tmp/update_status.json").read_text())
        self.assertEqual(st["asset_url"], PREFIX + "v3.5.0/tc100-3.5.0-f7-update.tar")
        # A planted F6 URL in status file must be rejected on F7
        (self.t / "tmp/update_status.json").write_text(
            json.dumps({"update_available": 1, "latest_version": "v3.5.0", "current_version": "3.4.0",
                        "last_check": 1, "asset_url": PREFIX + "v3.5.0/tc100-3.5.0-update.tar", "asset_size": 5000},
                       separators=(",", ":")) + "\n")
        self.assertEqual(self.cgi("POST", "fetch")["error"], "url")
        # F6 status reports f6 / 32 KiB
        shutil.rmtree(mtd)
        mtd.mkdir()
        (mtd / "mtd0").mkdir()
        (mtd / "mtd0/name").write_text("stack\n")
        d = self.cgi("GET", "status")
        self.assertEqual((d["flash_layout"], d["cfg_cap_kb"]), ("f6", 32), d)

    def test_status_without_asset_url_is_refused_as_noasset(self):
        """the guard stays (a status file of another format or planted): no asset_url = refused, nothing downloaded"""
        (self.t / "tmp/update_status.json").write_text(
            '{"update_available":1,"latest_version":"v3.5.0","current_version":"3.4.0","last_check":1}\n')
        d = self.cgi("POST", "fetch")
        self.assertEqual(d["error"], "noasset", d)
        self.assertEqual(self.downloads(), [])

    # ---- refusals of the owner's decisions
    def test_refused_without_the_signature_policy(self):
        (self.t / "mnt/config/boot.conf").write_text("UPDATE_REQUIRE_SIG=0\n")
        self.assertEqual(self.cgi("POST", "check")["ota"], "nosig")
        d = self.cgi("POST", "fetch")
        self.assertEqual(d["error"], "nosig", d)
        self.assertIn("upload the package by hand", d["message"])
        self.assertEqual(self.downloads(), [])

    def test_refused_without_a_key(self):
        (self.t / "mnt/v3/install/update-keys/b0b2065e.pub").unlink()
        self.assertEqual(self.cgi("POST", "fetch")["error"], "nokey")
        (self.t / "mnt/config/update-keys/mine.pub").write_text("cd" * 32 + "\n")	# the owner's own key counts
        self.cgi("POST", "check")
        self.assertEqual(self.cgi("GET", "status")["ota"], "ok")
        self.assertEqual(self.downloads(), [])

    def test_refused_when_not_newer_or_clock_wrong_or_sd_trial(self):
        (self.t / "mnt/VERSION").write_text("3.5.0\n")
        self.assertEqual(self.cgi("POST", "fetch")["error"], "noupdate")
        (self.t / "mnt/VERSION").write_text("3.4.0\n")
        future = time.time() + 86400 * 400
        os.utime(self.t / "mnt/VERSION", (future, future))		# the clock is before the build of the firmware
        self.assertEqual(self.cgi("POST", "fetch")["error"], "clock")
        os.utime(self.t / "mnt/VERSION", None)
        (self.t / "tmp/flashmode").unlink()
        self.assertEqual(self.cgi("POST", "fetch")["error"], "sd_mode")
        self.assertEqual(self.downloads(), [])

    def test_post_needs_the_csrf_token(self):
        e = self.env("POST", "fetch")
        e["HTTP_X_CSRF_TOKEN"] = "00"
        r = subprocess.run([ASH, "ash", str(self.cgi_path)], capture_output=True, env=e, timeout=30)
        self.assertEqual(body_json(r.stdout)["error"], "csrf_invalid")

    # ---- the download
    def test_signed_package_is_staged_never_installed(self):
        self.assertEqual(self.cgi("GET", "fetchstatus")["state"], "idle")
        for card in (False, True):
            with self.subTest(card=card):
                if card:
                    (self.t / "mounts").write_text(f" {self.t}/mnt/sd vfat rw 0 0\n")
                d = self.cgi("POST", "fetch")
                self.assertEqual((d["ok"], d["started"], d["version"]), (True, "fetch", "v3.5.0"), d)
                r = self.fetch_done()
                self.assertTrue(r["ok"], r)
                self.assertEqual((r["version"], r["sig"], r["sig_info"]), ("3.5.0", "signed", "b0b2065e"), r)
                self.assertNotIn("idle_restart", r)		# enough memory: nothing was stopped
                s = self.cgi("GET", "status")
                self.assertEqual((s["state"], s["staged"]), ("staged", "3.5.0"), s)
                work = self.t / ("mnt/sd/tc100-3/update" if card else "tmp/update66")
                self.assertTrue((work / "ok").exists())
                self.assertFalse((self.t / "rebooted").exists())
                self.assert_nothing_written()
                self.assertFalse((self.t / "tmp/update66.running").exists())
        args = self.downloads()[-1]
        self.assertIn("-L", args.split())
        self.assertIn("-o - " + PREFIX + "v3.5.0/tc100-3.5.0-update.tar", args)
        self.assertIn("--max-redirs 5", args)

    def test_tampered_package_refused_before_any_write(self):
        for what, err in (("stack.sqfs", "sha256"), ("c66.img", "sha256"), ("SHA256SUMS", "signature")):
            with self.subTest(what=what):
                self.release(make_tar(tamper=what))
                self.assertTrue(self.cgi("POST", "fetch")["ok"])
                r = self.fetch_done()
                self.assertEqual(r["error"], "invalid", r)
                self.assertIn(err, r["message"])
                self.assertEqual(r.get("sig"), "refused", r)
                self.assertFalse((self.t / "tmp/update66").exists())
                self.assertNotEqual(self.cgi("GET", "status")["state"], "staged")
                self.assert_nothing_written()

    def test_unsigned_or_badly_signed_or_mismatched_refused(self):
        for tar, err in ((make_tar(signed=False), "invalid"), (make_tar(sign_bad=True), "invalid"),
                         (make_tar(version="3.5.1"), "mismatch")):
            self.release(tar)
            self.assertTrue(self.cgi("POST", "fetch")["ok"])
            r = self.fetch_done()
            self.assertEqual(r["error"], err, r)
            self.assertNotEqual(self.cgi("GET", "status")["state"], "staged")
        self.assert_nothing_written()

    def test_package_accepted_by_check_but_not_signed_is_refused(self):
        # update66.sh check says ok for an "unsigned" verdict (sigcheck: no usable key, exit 4): the download still needs "signed"
        (self.t / "verify4").write_text("")
        self.assertTrue(self.cgi("POST", "fetch")["ok"])
        r = self.fetch_done()
        self.assertEqual((r["error"], r.get("sig")), ("unsigned", "unsigned"), r)
        self.assertNotEqual(self.cgi("GET", "status")["state"], "staged")
        self.assert_nothing_written()

    def test_tag_with_a_path_is_refused(self):
        for tag in ("9.0.0/../../x", "v9.0.0..x", "9.0.0%2f"):
            url = PREFIX + tag + "/tc100-" + tag.lstrip("v") + "-update.tar"
            (self.t / "tmp/update_status.json").write_text(
                '{"update_available":1,"latest_version":"%s","current_version":"3.4.0","last_check":1,"asset_url":"%s","asset_size":5000}\n' % (tag, url))
            d = self.cgi("POST", "fetch")
            self.assertFalse(d["ok"], (tag, d))
            self.assertIn(d["error"], ("url", "nocheck"), (tag, d))
        self.assertEqual(self.downloads(), [])
        self.assertFalse((self.t / "tmp/update66.fetching").exists())

    def test_install_during_the_check_window_of_a_fetch_is_refused(self):
        self.assertTrue(self.cgi("POST", "fetch")["ok"])
        self.assertTrue(self.fetch_done()["ok"])			# a staged package an install could take
        chk = self.t / "mnt/scripts/update-check.sh"
        chk.rename(self.t / "mnt/scripts/update-check.real")
        chk.write_text(f"sleep 3\nexec sh {self.t}/mnt/scripts/update-check.real \"$@\"\n")
        old = time.time() - 3600
        os.utime(self.t / "tmp/update_status.json", (old, old))	# fetch asks GitHub again: seconds with the lock held
        e = self.env("POST", "fetch")
        p = subprocess.Popen([ASH, "ash", str(self.cgi_path)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=e)
        try:
            self.assertTrue(wait_for(self.t / "tmp/update66.fetching/pid", 5))
            d = self.cgi("POST", "install&nobackup=1")
            self.assertEqual(d["error"], "fetching", d)
            self.assertFalse((self.t / "tmp/update66.running").exists(), "the install lock was left or the install started")
            for cmd in ("upload", "discard", "fetch"):
                self.assertEqual(self.cgi("POST", cmd, b"x" if cmd == "upload" else b"")["error"], "fetching", cmd)
        finally:
            out, _ = p.communicate(timeout=60)
        self.assertTrue(body_json(out)["ok"], out)
        self.assertTrue(self.fetch_done()["ok"])
        self.assert_nothing_written()

    def test_fetch_during_an_install_is_refused(self):
        lock = self.t / "tmp/update66.running"
        lock.mkdir()
        (lock / "pid").write_text(f"{os.getpid()}\n")
        with open("/proc/uptime") as f:
            (lock / "ts").write_text(f.read().split(".")[0] + "\n")
        self.assertEqual(self.cgi("POST", "fetch")["error"], "busy")
        self.assertFalse((self.t / "tmp/update66.fetching").exists())
        self.assertEqual(self.downloads(), [])
        lock.joinpath("pid").unlink(); lock.joinpath("ts").unlink(); lock.rmdir()

    def test_network_errors_are_told_apart(self):
        for rc, err in (("6", "network"), ("60", "tls"), ("22", "http"), ("28", "timeout"), ("18", "download")):
            (self.t / "fail_rc").write_text(rc)
            self.assertTrue(self.cgi("POST", "fetch")["ok"])
            r = self.fetch_done()
            self.assertEqual(r["error"], err, (rc, r))
            self.assertIn("Nothing was written to the flash", r["message"])
            self.assertIn("simulated failure", r["detail"])
        self.assertFalse((self.t / "tmp/update66").exists())
        self.assert_nothing_written()

    def test_truncated_or_oversized_download(self):
        self.release(make_tar()[:3000])
        self.assertTrue(self.cgi("POST", "fetch")["ok"])
        self.assertFalse(self.fetch_done()["ok"])
        self.release(size=13 * 1024 * 1024)		# the API announces more than MAX_BYTES
        self.assertEqual(self.cgi("POST", "check")["ota"], "size")
        self.assertEqual(self.cgi("POST", "fetch")["error"], "size")
        self.assert_nothing_written()

    def test_no_card_stops_the_services_and_restores_them_on_refusal(self):
        (self.t / "meminfo").write_text("MemAvailable:   1000 kB\n")
        self.release(make_tar(tamper="stack.sqfs"))
        self.assertTrue(self.cgi("POST", "fetch")["ok"])
        r = self.fetch_done()
        self.assertEqual(r["error"], "invalid", r)
        self.assertTrue(r.get("restarting"), r)
        calls = self.calls.read_text()
        self.assertIn("rtsp-h26x stop", calls)
        self.assertIn("recording halt", calls)
        self.assertTrue(wait_for(self.t / "rebooted", 8), "no restart after the refusal")
        self.assertIn("package refused (invalid)", (self.t / "intent").read_text())
        self.assertFalse((self.t / "flashw.log").exists())

    def test_no_card_staged_package_restarts_when_not_installed(self):
        (self.t / "meminfo").write_text("MemAvailable:   1000 kB\n")
        self.cgi_path.write_text(self.cgi_path.read_text().replace("IDLE_S=${UPDATE66_IDLE_S:-900}", "IDLE_S=1"))
        self.assertTrue(self.cgi("POST", "fetch")["ok"])
        r = self.fetch_done()
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["idle_restart"], 1)
        self.assertTrue(wait_for(self.t / "rebooted", 10), "no restart after the idle delay")
        self.assertIn("not installed within", (self.t / "intent").read_text())
        self.assertFalse((self.t / "flashw.log").exists())

    def test_fetchstatus_running_and_locks(self):
        (self.t / "hold").write_text("")
        self.assertTrue(self.cgi("POST", "fetch")["ok"])
        end = time.time() + 15
        while time.time() < end:
            d = self.cgi("GET", "fetchstatus")
            if d.get("phase") == "download":
                break
            time.sleep(0.1)
        self.assertEqual((d["state"], d["phase"], d["version"]), ("running", "download", "v3.5.0"), d)
        self.assertEqual(d["total_kb"], self.asset.stat().st_size // 1024)
        self.assertTrue(self.cgi("GET", "status").get("fetching"))
        # no second download, no upload, discard or install while it runs
        self.assertEqual(self.cgi("POST", "fetch")["error"], "fetching")
        self.assertEqual(self.cgi("POST", "upload", make_tar())["error"], "fetching")
        self.assertEqual(self.cgi("POST", "discard")["error"], "fetching")
        (self.t / "hold").unlink()
        self.assertTrue(self.fetch_done()["ok"])
        self.assertNotIn("fetching", self.cgi("GET", "status"))

    def test_dead_worker_is_reaped(self):
        lock = self.t / "tmp/update66.fetching"
        lock.mkdir()
        (lock / "pid").write_text("999999\n")
        (self.t / "tmp/update66").mkdir()
        (self.t / "tmp/update66.stopped").write_text("")
        r = self.cgi("GET", "fetchstatus")
        self.assertEqual((r["state"], r["result"]["error"]), ("done", "interrupted"), r)
        self.assertTrue(r["result"].get("restarting"))
        self.assertFalse(lock.exists())
        self.assertFalse((self.t / "tmp/update66").exists())
        self.assertTrue(wait_for(self.t / "rebooted", 8))

    def uptime(self):
        return int(float(Path("/proc/uptime").read_text().split()[0]))

    def test_live_but_hung_lock_is_taken_over_when_old(self):
        """[followups-3.5] a worker that hangs (live pid) no longer blocks later updates for ever: after
        UPDATE66_FLOCK_MAX_S the lock is reaped and the worker stopped; a young live lock is respected"""
        sleeper = subprocess.Popen(["sleep", "60"])
        self.addCleanup(sleeper.kill)
        lock = self.t / "tmp/update66.fetching"
        lock.mkdir()
        (lock / "pid").write_text("%d\n" % sleeper.pid)
        (lock / "ts").write_text("%d\n" % self.uptime())
        self.assertEqual(self.cgi("GET", "fetchstatus")["state"], "running")
        self.assertEqual(self.cgi("POST", "discard")["error"], "fetching")
        # older than the limit: a limit of 0 s and a lock made at uptime 0 (a fresh CI runner has less than 4000 s of
        # uptime: "uptime - 4000" was negative there, not a number for the CGI, and the lock was kept)
        (lock / "ts").write_text("0\n")
        r = self.cgi("GET", "fetchstatus", UPDATE66_FLOCK_MAX_S="0")
        self.assertEqual((r["state"], r["result"]["error"]), ("done", "interrupted"), r)
        self.assertFalse(lock.exists())
        self.assertTrue(self.cgi("POST", "discard")["ok"])
        time.sleep(0.3)
        self.assertIsNotNone(sleeper.poll())                      # stopped

    def test_dead_cgi_pid_of_a_killed_upload_is_taken_over(self):
        lock = self.t / "tmp/update66.fetching"
        lock.mkdir()
        (lock / "pid").write_text("999999\n")
        (lock / "ts").write_text("%d\n" % self.uptime())
        self.assertTrue(self.cgi("POST", "discard")["ok"])
        self.assertFalse(lock.exists())

    def test_worker_writes_its_own_pid_first(self):
        """a CGI killed between the fork and the CGI's own flock_pid must not leave its dead pid under a live worker"""
        cgi = (ROOT / "www/cgi-bin/update.cgi").read_text(encoding="utf-8")
        i = cgi.index("read -r _wp _ < /proc/self/stat")
        self.assertLess(i, cgi.index("( fetch_run )"))
        self.assertIn('flock_pid "$_wp" w || exit 0', cgi[i:i + 80])
        (self.t / "hold").write_text("")
        self.assertTrue(self.cgi("POST", "fetch")["ok"])
        pid = int((self.t / "tmp/update66.fetching/pid").read_text())
        self.assertTrue(Path("/proc/%d" % pid).exists())
        self.assertEqual(self.cgi("GET", "fetchstatus")["state"], "running")
        (self.t / "hold").unlink()
        self.assertTrue(self.fetch_done()["ok"])

    def test_pid_file_is_replaced_atomically(self):
        cgi = (ROOT / "www/cgi-bin/update.cgi").read_text(encoding="utf-8")
        fp = cgi[cgi.index("flock_pid() {"):cgi.index("\n", cgi.index("flock_pid() {"))]
        self.assertIn("pid.new", fp)
        self.assertIn('mv -f "$_ft" "$FLOCK/pid"', fp)
        self.assertNotIn('> "$FLOCK/pid"', cgi)
        # the worker and the CGI write through different temporary names (one shared pid.new was a race)
        self.assertIn('flock_pid "$_wp" w', cgi)
        # while a download runs, the pid file is always a whole live pid
        (self.t / "hold").write_text("")
        self.assertTrue(self.cgi("POST", "fetch")["ok"])
        lock = self.t / "tmp/update66.fetching"
        for _ in range(50):
            p = (lock / "pid").read_text().strip()
            self.assertTrue(p.isdigit(), repr(p))
            time.sleep(0.02)
        self.assertEqual(self.cgi("GET", "fetchstatus")["state"], "running")
        (self.t / "hold").unlink()
        self.assertTrue(self.fetch_done()["ok"])


class Wiring(unittest.TestCase):
    def text(self, rel):
        return (ROOT / rel).read_text(encoding="utf-8")

    def test_page_buttons_and_commands(self):
        s = self.text("www/settings.html")
        for needle in ('id="btnFwuCheck"', 'id="btnFwuFetch"', 'id="fwuLatest"', "cmd=fetchstatus", "'fetch'", "'check'"):
            self.assertIn(needle, s)
        block = s[s.index("(function initFirmwareUpdate()"):s.index("(function initSecurityPolicy()")]
        # POSTs go through csrfFetch (cf); the fetch button only stages: the install stays the existing button
        self.assertRegex(block, r"cf\('cgi-bin/update\.cgi\?cmd=' \+ cmd")
        self.assertNotIn("cmd=install", block[block.index("function fetchPoll"):block.index("function fetchPoll") + 2500])

    def test_repository_is_fixed_and_the_same_in_both_scripts(self):
        cgi, chk = self.text("www/cgi-bin/update.cgi"), self.text("scripts/update-check.sh")
        self.assertIn('OTA_PREFIX="' + PREFIX + '"', cgi)
        self.assertIn('REPO="morgeek/TECKIN-TC100-Anyka-AK3918"', chk)
        self.assertIn('OTA_PREFIX="https://github.com/$REPO/releases/download/"', chk)
        self.assertNotIn("UPDATE_FETCH_BASE", cgi + chk)		# no configurable source
        self.assertNotIn("OTA_URL", self.text("config/boot.conf.dist"))

    def test_fetch_checks_before_staging_and_shares_the_upload_tail(self):
        cgi = self.text("www/cgi-bin/update.cgi")
        run = cgi[cgi.index("fetch_run() {"):cgi.index("\n}\n", cgi.index("fetch_run() {"))]
        self.assertIn('make_room "$OTA_SIZE"', run)
        self.assertIn("stage_tail download", run)
        self.assertNotIn("apply", run)
        up = cgi[cgi.index("POST:upload)"):cgi.index("POST:install)")]
        self.assertIn('make_room "$n"', up)
        self.assertIn("stage_tail upload", up)
        tail = cgi[cgi.index("stage_tail() {"):cgi.index("\n}\n", cgi.index("stage_tail() {"))]
        self.assertLess(tail.index("sh $U check"), tail.index(': > "$WORK/ok"'))
        self.assertLess(tail.index("[ \"$_s\" = signed ]"), tail.index(': > "$WORK/ok"'))

    def test_lock_order_fetch_then_install(self):
        # fetch / upload / discard: package lock first (atomic mkdir), then look for an install; install: its lock first,
        # then look for the package lock. Whichever comes second sees the other.
        cgi = self.text("www/cgi-bin/update.cgi")
        tf = cgi[cgi.index("take_flock() {"):cgi.index("\n}\n", cgi.index("take_flock() {"))]
        self.assertLess(tf.index('mkdir "$FLOCK"'), tf.index("[ -e /tmp/update66.running ]"))
        fe = cgi[cgi.index("POST:fetch)"):cgi.index("POST:upload)")]
        self.assertLess(fe.index("take_flock keep"), fe.index("update-check.sh --force"))
        self.assertLess(fe.index("take_flock keep"), fe.index("fetch_run"))
        for cmd in ("POST:upload)", "POST:discard)"):
            b = cgi[cgi.index(cmd):]
            self.assertLess(b.index("take_flock"), b.index('rm -rf "$WORK"'), cmd)
        ins = cgi[cgi.index("POST:install)"):cgi.index("POST:discard)")]
        self.assertLess(ins.index("mkdir /tmp/update66.running"), ins.index('[ -d "$FLOCK" ]'))
        self.assertLess(ins.index('[ -d "$FLOCK" ]'), ins.index("sh $U apply"))
        run = cgi[cgi.index("fetch_run() {"):]
        self.assertLess(run.index("[ -e /tmp/update66.running ]"), run.index('rm -rf "$WORK"'))

    def test_client_refuses_a_downgrade(self):
        src = self.text("src/fetch/tc100_fetch.c")
        self.assertIn("if (u.tls && !nu.tls)", src)

    def test_mqtt_never_downloads(self):
        for rel in ("scripts/mqtt-bridge.sh",):
            p = ROOT / rel
            if p.exists():
                self.assertNotIn("cmd=fetch", p.read_text(encoding="utf-8"))
                self.assertNotIn("fetch_run", p.read_text(encoding="utf-8"))

    def test_ca_bundle_keeps_the_github_roots(self):
        # api.github.com / github.com: Sectigo Public Server Authentication Root E46, cross-signed by USERTrust ECC;
        # release-assets.githubusercontent.com: Let's Encrypt, ISRG Root X1 (checked 2026-12-07, study (c) 3.2)
        m = re.search(r"^KEEP_RE='([^']+)'", self.text("v3/trim-ca-bundle.sh"), re.M)
        keep = re.compile(m.group(1), re.I)
        for subj in ("subject=C = GB, O = Sectigo Limited, CN = Sectigo Public Server Authentication Root E46",
                     "subject=C = US, ST = New Jersey, L = Jersey City, O = The USERTRUST Network, CN = USERTrust ECC Certification Authority",
                     "subject=C = US, ST = New Jersey, L = Jersey City, O = The USERTRUST Network, CN = USERTrust RSA Certification Authority",
                     "subject=C = US, O = Internet Security Research Group, CN = ISRG Root X1",
                     "subject=C = US, O = Internet Security Research Group, CN = ISRG Root X2"):
            self.assertTrue(keep.search(subj), subj)


if __name__ == "__main__":
    unittest.main()
