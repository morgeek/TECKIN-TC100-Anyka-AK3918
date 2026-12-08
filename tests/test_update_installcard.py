"""[update-installcard] UPDATE-INSTALLCARD (tester, 2026-12-08): in flash mode a boot / install card (wifitest/ at its
root) is not mounted at /mnt/sd, so the web update found no card for the backups of the flash and asked for an install
without a backup. v3/install/update66.sh now mounts such a card on a folder of its own, read-only first, read-write once
a boot file is found, for the backups only (tc100-3/backup), and unmounts it on every exit; any failure is the existing
"install without a backup" confirmation. update.cgi asks update66.sh (cardprobe) before it asks the user.

The whole apply run (apply, then apply-ram from its copy in RAM) runs here in busybox ash with /tmp, /mnt, /proc/mounts and
/sys/class/mtd moved into a temporary folder, mount / umount / reboot as shell functions and a stub flashw that records
its calls: the order of the calls is the proof (card mounted, backups, writes, card unmounted, restart).
"""
from pathlib import Path
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
ASH = shutil.which("busybox")
CSRF = "0123456789abcdef0123456789abcdef"
DEV = "/dev/mmcblk0p1"
PARTS = (("stack", 2830336), ("kernel", 1966080), ("initrd", 1048576), ("vendor", 131072))


def text(p):
    return (ROOT / p).read_text(encoding="utf-8")


@unittest.skipUnless(ASH, "needs busybox")
class ApplyWithInstallCard(unittest.TestCase):
    def setUp(self):
        self.t = Path(tempfile.mkdtemp())
        t = self.t
        for d in ("tmp", "mnt/sd", "mnt/v3/install", "mnt/v3/linux66-sd", "pkg", "card/wifitest"):
            (t / d).mkdir(parents=True)
        (t / "tmp/flashmode").write_text("")
        (t / "mnt/v3/install/imgcheck.sh").write_text("")
        self.mounts = t / "mounts"
        self.mounts.write_text(f"tmpfs {t}/mnt/sd tmpfs rw,size=16k 0 0\n")	# the RAM placeholder of flash mode
        self.calls = t / "calls"
        for i, (name, size) in enumerate(PARTS):
            m = t / f"mtd/mtd{i}"
            m.mkdir(parents=True)
            (m / "name").write_text(name + "\n")
            (m / "size").write_text(f"{size}\n")
        sums = []
        for f in ("stack.sqfs", "c66.img", "c66rd.gz"):
            (t / "pkg" / f).write_bytes(b"x" * 64)
            sums.append(f"{'a' * 32}  {f}")
        (t / "pkg/VERSION").write_text("3.4.1\n")
        (t / "pkg/MD5SUMS").write_text("\n".join(sums) + "\n")
        # flashw: records its calls; -B writes a backup file (BKFAIL=partition: that backup fails, exit 7)
        fw = t / "mnt/v3/linux66-sd/flashw"
        fw.write_text(
            f'echo "flashw $*" >> {self.calls}\n'
            'if [ "$1" = -B ]; then\n'
            '  [ "$3" = "$BKFAIL" ] && exit 7\n'
            f'  n=$(cat {t}/fwn 2>/dev/null || echo 0); n=$((n + 1)); echo $n > {t}/fwn\n'
            '  mkdir -p "$2" && echo backup > "$2/$3-20261208-12000$n.bin"; exit $?\n'
            'fi\nexit 0\n')
        # mount / umount: the card is the folder t/card, linked at the mount point while "mounted"
        prelude = f'''
CALLS={self.calls}; MOUNTS={self.mounts}; CARDDIR={t}/card
mount() {{
	echo "mount $*" >> $CALLS
	case "$1" in
	-t) [ -n "$MOUNT_FAIL" ] && return 32
	    [ -z "$MOUNT_DELAY" ] || command sleep "$MOUNT_DELAY"
	    [ "$5" = "{DEV}" ] && [ -d "$6" ] || return 32
	    rmdir "$6" && ln -s "$CARDDIR" "$6" || return 32
	    echo "$5 $6 $2 ro,noatime 0 0" >> $MOUNTS ;;
	-o) case "$2" in
	    remount,rw) [ -n "$REMOUNT_FAIL" ] && return 1; sed -i "s# $3 vfat ro# $3 vfat rw#" $MOUNTS ;;
	    remount,ro) sed -i "s# $3 vfat rw# $3 vfat ro#" $MOUNTS ;;
	    esac ;;
	esac
	return 0
}}
umount() {{
	echo "umount $1" >> $CALLS
	grep -qF " $1 " $MOUNTS || return 1
	grep -vF " $1 " $MOUNTS > $MOUNTS.new; mv $MOUNTS.new $MOUNTS
	[ -L "$1" ] && rm "$1" && mkdir "$1"
	return 0
}}
reboot() {{ echo reboot >> $CALLS; }}
sleep() {{ [ -z "$REAL_SLEEP" ] || command sleep "$@"; return 0; }}
killall() {{ :; }}
crond() {{ :; }}
pidof() {{ :; }}
'''
        src = re.sub(r"/(tmp|mnt)/", lambda m: f"{t}/{m.group(1)}/", text("v3/install/update66.sh"))
        src = src.replace("/proc/mounts", str(self.mounts)).replace("/sys/class/mtd", f"{t}/mtd")
        src = src.replace("/proc/sys/vm/drop_caches", f"{t}/drop_caches").replace("/dev/console", f"{t}/console")
        src = src.replace("exec /bin/sh $R/update66.sh", f"exec {ASH} ash $R/update66.sh")
        # the package checks have their own tests (test_update_sig, test_flash_*): accepted here
        self.assertEqual(src.count('r=$(check "$D") ||'), 1)
        src = src.replace('r=$(check "$D") ||', "r=$(echo ok) ||")
        src = src.replace("#!/bin/sh\n", "#!/bin/sh\n" + prelude, 1)
        self.script = t / "update66.sh"
        self.script.write_text(src)
        self.mnt = t / "tmp/update66.card"		# ICARD_MNT, moved with /tmp

    def tearDown(self):
        shutil.rmtree(self.t, ignore_errors=True)

    def run_u(self, *args, **env):
        e = {"PATH": os.environ["PATH"], "UPDATE66_SD_FREE_KB": "999999"}
        e.update(env)
        r = subprocess.run([ASH, "ash", str(self.script)] + list(args), capture_output=True, text=True, env=e, timeout=60)
        calls = self.calls.read_text().splitlines() if self.calls.exists() else []
        return r, calls

    def status(self):
        return (self.t / "tmp/update66.status").read_text().strip()

    def card_files(self):
        return sorted(str(p.relative_to(self.t / "card")).replace(os.sep, "/") for p in (self.t / "card").rglob("*"))

    def assert_card_released(self):
        self.assertNotIn(DEV, self.mounts.read_text())			# not mounted anywhere
        self.assertFalse(self.mnt.exists() or self.mnt.is_symlink())	# its folder removed
        self.assertNotIn(f"{self.t}/mnt/sd vfat", self.mounts.read_text())	# never at /mnt/sd (recordings)

    def test_install_card_takes_the_backups_then_is_unmounted(self):
        r, calls = self.run_u("apply", str(self.t / "pkg"))
        self.assertEqual(r.returncode, 0, r.stderr + "\n".join(calls))
        m = str(self.mnt)
        bk = f"{m}/tc100-3/backup"
        order = [c for c in calls if c.startswith(("mount", "umount", "flashw", "reboot"))]
        self.assertEqual(order[0], f"mount -t vfat -o ro,noatime,nodiratime,shortname=mixed {DEV} {m}")
        self.assertEqual(order[1], f"mount -o remount,rw {m}")
        self.assertEqual(order[2:5], [f"flashw -B {bk} stack", f"flashw -B {bk} kernel", f"flashw -B {bk} initrd"])
        # flushed and read-only before the first erase (review: a power cut during the writes leaves its FAT clean)
        self.assertEqual(order[5], f"mount -o remount,ro {m}")
        writes = order[6:9]
        self.assertEqual([w.split()[3] for w in writes], ["stack", "kernel", "initrd"])
        self.assertTrue(all(w.startswith("flashw -m " + "a" * 32) and " -b " not in w for w in writes), writes)
        self.assertEqual(order[9], f"umount {m}")
        self.assertEqual(order[-1], "reboot")
        self.assertLess(order.index(f"umount {m}"), order.index("reboot"))
        self.assert_card_released()
        # on the card: its own files and the backups (with the log of the run), nothing else
        files = self.card_files()
        self.assertEqual([f for f in files if not f.startswith(("wifitest", "tc100-3/backup"))], ["tc100-3"])
        for p in ("stack", "kernel", "initrd"):
            self.assertTrue([f for f in files if f.startswith(f"tc100-3/backup/{p}-20261208-")], files)
        log = (self.t / "card/tc100-3/backup/update66.log").read_text()
        self.assertIn("install card", log)
        self.assertIn("DONE: 3.4.1 written", self.status())

    def test_mount_failure_is_the_no_backup_confirmation(self):
        r, calls = self.run_u("apply", str(self.t / "pkg"), MOUNT_FAIL="1")
        self.assertEqual(r.returncode, 1)
        self.assertIn("FAILED: no SD card for the backup of the flash; confirm the install without a backup", self.status())
        self.assertFalse([c for c in calls if c.startswith("flashw")])
        self.assert_card_released()
        self.assertEqual(self.card_files(), ["wifitest"])

    def test_read_write_failure_unmounts_and_asks(self):
        r, calls = self.run_u("apply", str(self.t / "pkg"), REMOUNT_FAIL="1")
        self.assertEqual(r.returncode, 1)
        self.assertIn("confirm the install without a backup", self.status())
        self.assertIn(f"umount {self.mnt}", calls)
        self.assertFalse([c for c in calls if c.startswith("flashw")])
        self.assert_card_released()
        self.assertEqual(self.card_files(), ["wifitest"])

    def test_confirmed_without_backup_still_saves_to_an_install_card(self):
        r, calls = self.run_u("apply", str(self.t / "pkg"), UPDATE66_NOBACKUP="1")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(f"flashw -B {self.mnt}/tc100-3/backup stack", calls)
        self.assert_card_released()

    def test_card_without_boot_files_is_left_alone(self):
        (self.t / "card/wifitest").rmdir()
        r, calls = self.run_u("apply", str(self.t / "pkg"))
        self.assertEqual(r.returncode, 1)
        self.assertIn("no SD card for the backup", self.status())
        self.assertNotIn(f"mount -o remount,rw {self.mnt}", calls)	# looked at read-only only
        self.assertFalse([c for c in calls if c.startswith("flashw")])
        self.assert_card_released()
        self.assertEqual(self.card_files(), [])

    def test_failed_backup_writes_nothing_and_unmounts(self):
        r, calls = self.run_u("apply", str(self.t / "pkg"), BKFAIL="kernel")
        self.assertEqual(r.returncode, 1)
        self.assertIn("FAILED before writing (backup of kernel failed", self.status())
        self.assertFalse([c for c in calls if c.startswith("flashw -m")])
        self.assertIn(f"umount {self.mnt}", calls)
        self.assertNotIn("reboot", calls)
        self.assert_card_released()

    def test_card_mounted_at_mnt_sd_is_the_usual_path(self):
        self.mounts.write_text(f"{DEV} {self.t}/mnt/sd vfat rw,noatime 0 0\n")
        r, calls = self.run_u("apply", str(self.t / "pkg"))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse([c for c in calls if c.startswith("mount -t")])	# the install-card path is not taken
        self.assertIn(f"flashw -B {self.t}/mnt/sd/tc100-3/backup stack", calls)
        self.assertIn(f"mount -o remount,ro {self.t}/mnt/sd", calls)

    def test_card_mounted_elsewhere_is_not_touched(self):
        self.mounts.write_text(self.mounts.read_text() + f"{DEV} /media/x vfat ro 0 0\n")
        r, calls = self.run_u("apply", str(self.t / "pkg"))
        self.assertEqual(r.returncode, 1)
        self.assertFalse([c for c in calls if c.startswith(("mount", "umount", "flashw"))])

    def test_apply_ram_refuses_when_the_card_is_gone(self):
        # apply mounted the install card, then it went away before apply-ram: nothing stopped, nothing written
        r, calls = self.run_u("apply-ram", str(self.t / "pkg"), UPDATE66_ICARD="1")
        self.assertEqual(r.returncode, 1)
        self.assertIn("FAILED: the card for the backup of the flash is gone", self.status())
        self.assertFalse([c for c in calls if c.startswith("flashw")])

    def test_install_card_is_never_pruned(self):
        # the per-partition backups of the SD install (install66.sh -b): the stock firmware without a flash-stock.bin
        bk = self.t / "card/tc100-3/backup"
        bk.mkdir(parents=True)
        stock = [f"{p}-20261101-0000{i}0.bin" for p in ("stack", "kernel", "initrd") for i in (1, 2)]
        for f in stock:
            (bk / f).write_text("stock")
        for _ in range(2):
            r, calls = self.run_u("apply", str(self.t / "pkg"))
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("reboot", calls)
            self.calls.unlink()
        left = sorted(f.name for f in bk.iterdir())
        for f in stock:
            self.assertIn(f, left)
        self.assertEqual(len([f for f in left if "-20261208-" in f]), 6)		# both runs' backups kept too
        self.assert_card_released()

    def test_install_card_without_room_is_the_no_backup_question(self):
        r, calls = self.run_u("apply", str(self.t / "pkg"), UPDATE66_SD_FREE_KB="100")
        self.assertEqual(r.returncode, 1)
        self.assertIn("no SD card for the backup of the flash; confirm the install without a backup", self.status())
        self.assertFalse([c for c in calls if c.startswith("flashw")])
        self.assert_card_released()
        r, _ = self.run_u("cardprobe", "rw", UPDATE66_SD_FREE_KB="100")
        self.assertEqual((r.returncode, r.stdout.strip()), (1, "none"))
        self.assert_card_released()

    def test_concurrent_probes_never_stack_mounts(self):
        e = {"PATH": os.environ["PATH"], "UPDATE66_SD_FREE_KB": "999999", "MOUNT_DELAY": "0.4", "REAL_SLEEP": "1"}
        procs = [subprocess.Popen([ASH, "ash", str(self.script), "cardprobe", "rw"], stdout=subprocess.PIPE, text=True,
                                  env=e) for _ in range(2)]
        outs = [pr.communicate(timeout=60)[0].strip() for pr in procs]
        self.assertEqual(outs, ["installcard", "installcard"])		# one after the other, under the lock
        mounts = [c.split()[0] for c in self.calls.read_text().splitlines() if c.startswith(("mount -t", "umount"))]
        self.assertEqual(mounts, ["mount", "umount", "mount", "umount"])
        self.assert_card_released()
        self.assertFalse((self.t / "tmp/update66.card.lock").exists())

    def test_folder_that_is_a_link_or_not_empty_is_refused(self):
        (self.t / "elsewhere").mkdir()
        self.mnt.symlink_to(self.t / "elsewhere")
        r, calls = self.run_u("cardprobe", "rw")
        self.assertEqual((r.returncode, r.stdout.strip()), (1, "none"))
        self.assertFalse([c for c in calls if c.startswith("mount")])
        self.assertTrue(self.mnt.is_symlink())
        self.mnt.unlink()
        self.mnt.mkdir()
        (self.mnt / "x").write_text("")
        r, calls = self.run_u("cardprobe")
        self.assertEqual((r.returncode, r.stdout.strip()), (1, "none"))
        self.assertFalse([c for c in calls if c.startswith("mount")])
        (self.mnt / "x").unlink()
        r, _ = self.run_u("cardprobe")						# an empty folder of this user is fine
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "installcard"))

    def test_cardprobe(self):
        r, calls = self.run_u("cardprobe")
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "installcard"))
        self.assertNotIn(f"mount -o remount,rw {self.mnt}", calls)	# the upload's probe only reads
        self.assert_card_released()
        self.assertEqual(self.card_files(), ["wifitest"])
        r, calls = self.run_u("cardprobe", "rw")
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "installcard"))
        self.assert_card_released()
        self.assertEqual(self.card_files(), ["tc100-3", "tc100-3/backup", "wifitest"])
        r, _ = self.run_u("cardprobe", "rw", REMOUNT_FAIL="1")
        self.assertEqual((r.returncode, r.stdout.strip()), (1, "none"))
        self.assert_card_released()
        (self.t / "tmp/flashmode").unlink()					# SD (trial) mode: never
        r, calls = self.run_u("cardprobe")
        self.assertEqual((r.returncode, r.stdout.strip()), (1, "none"))


@unittest.skipUnless(ASH, "needs busybox")
class UpdateCgiAsksTheCardFirst(unittest.TestCase):
    """update.cgi: an install card (update66.sh cardprobe) counts as a card; no install card = the confirmation"""

    def setUp(self):
        self.t = Path(tempfile.mkdtemp())
        t = self.t
        for d in ("tmp/update66", "mnt/v3/install", "mnt/scripts"):
            (t / d).mkdir(parents=True)
        (t / "tmp/flashmode").write_text("")
        (t / "tmp/csrf_token").write_text(CSRF + "\n")
        (t / "mounts").write_text(f"tmpfs {t}/mnt/sd tmpfs rw 0 0\n")
        (t / "mnt/VERSION").write_text("3.4.0\n")
        (t / "tmp/update66/ok").write_text("")
        (t / "tmp/update66/VERSION").write_text("3.4.1\n")
        (t / "tmp/update66.staged").write_text(f"{t}/tmp/update66")
        self.calls = t / "calls"
        (t / "mnt/v3/install/update66.sh").write_text(
            f'#!/bin/sh\necho "$* NOBACKUP=$UPDATE66_NOBACKUP" >> {self.calls}\n'
            'case "$1" in cardprobe) echo "${PROBE:-none}"; [ "$PROBE" = installcard ]; exit $? ;; esac\n'
            'echo ok\n')
        src = re.sub(r"/(tmp|mnt)/", lambda m: f"{t}/{m.group(1)}/", text("www/cgi-bin/update.cgi"))
        src = src.replace("/proc/mounts", f"{t}/mounts")
        self.cgi = t / "update.cgi"
        self.cgi.write_text(src)

    def tearDown(self):
        shutil.rmtree(self.t, ignore_errors=True)

    def install(self, extra="", **env):
        e = {"PATH": os.environ["PATH"], "REQUEST_METHOD": "POST", "QUERY_STRING": "cmd=install" + extra,
             "CONTENT_LENGTH": "0", "HTTP_X_CSRF_TOKEN": CSRF}
        e.update(env)
        r = subprocess.run([ASH, "ash", str(self.cgi)], capture_output=True, text=True, env=e, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout[r.stdout.index("{"):])

    def wait_calls(self, word):
        import time
        for _ in range(100):
            if self.calls.exists() and word in self.calls.read_text():
                return self.calls.read_text()
            time.sleep(0.05)
        return self.calls.read_text() if self.calls.exists() else ""

    def test_install_card_needs_no_confirmation(self):
        d = self.install(PROBE="installcard")
        self.assertEqual(d, {"ok": True, "started": "install", "backup": "installcard"})
        calls = self.wait_calls("apply")
        self.assertIn("cardprobe rw", calls)
        self.assertIn(f"apply {self.t}/tmp/update66 NOBACKUP=0", calls)

    def test_no_install_card_asks_for_the_confirmation(self):
        d = self.install(PROBE="none")
        self.assertEqual(d["error"], "nobackup")
        self.assertFalse((self.t / "tmp/update66.running").exists())
        d = self.install("&nobackup=1", PROBE="none")
        self.assertEqual(d["backup"], "none")
        self.assertIn("NOBACKUP=1", self.wait_calls("apply"))

    def test_page_shows_where_the_backups_go(self):
        html = text("www/settings.html")
        self.assertIn('id="fwuBackup"', html)
        self.assertIn("d.backup === 'installcard'", html)
        s = "Before writing, the firmware now in the flash is saved to the install card (tc100-3/backup), then the card is unmounted."
        self.assertIn(s, html)
        self.assertIn(json.dumps(s), text("www/i18n/fr.js"))
        cgi = text("www/cgi-bin/update.cgi")
        self.assertIn('"$(sh $U cardprobe 2>/dev/null)" = installcard', cgi)		# upload: read-only probe
        self.assertIn('"$(sh $U cardprobe rw 2>/dev/null)" = installcard', cgi)	# install: read-write probe


class SameBootFilesAsTheRecorder(unittest.TestCase):
    def test_list(self):
        rec = re.search(r'^SD_BOOT_FILES="([^"]+)"', text("scripts/rec-storage.sh"), re.M).group(1)
        upd = re.search(r'^ICARD_FILES="([^"]+)"', text("v3/install/update66.sh"), re.M).group(1)
        self.assertEqual(rec, upd)


if __name__ == "__main__":
    unittest.main()
