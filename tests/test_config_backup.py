"""Scheduled off-site config backup (scripts/config-backup.sh) over WebDAV or S3/MinIO SigV4."""

import os
import shutil
import pathlib
import stat
import subprocess
import tarfile
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent


class ConfigBackupTests(unittest.TestCase):
    def test_off_by_default_does_nothing(self):
        with tempfile.TemporaryDirectory() as td:
            d = pathlib.Path(td)
            conf = d / "backup.conf"
            conf.write_text((ROOT / "config/backup.conf.dist").read_text(encoding="utf-8"), encoding="utf-8")
            log = d / "fetch.log"
            fake = d / "fetch"
            fake.write_text(f'#!/bin/sh\necho "$*" >> "{log}"\nprintf 200\n', encoding="utf-8")
            fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
            env = os.environ.copy()
            env.update({"BACKUP_CONF": str(conf), "BACKUP_CFG_DIR": str(d), "BACKUP_FETCH": str(fake), "BACKUP_TMP_DIR": str(d)})
            res = subprocess.run(["sh", str(ROOT / "scripts/config-backup.sh"), "run"], env=env, capture_output=True)
            self.assertEqual(res.returncode, 3)      # [rc10-predeploy] off: nothing sent, status 3 ("Back up now" says so)
            self.assertFalse(log.exists())

    def test_back_up_now_reports_off(self):
        s = (ROOT / "scripts/action.d/backup.sh").read_text(encoding="utf-8")
        self.assertIn('3) json_body_err "BACKUP_OFF"', s)

    def test_s3_upload_excludes_secrets_by_default(self):
        with tempfile.TemporaryDirectory() as td:
            d = pathlib.Path(td)
            cfg = d / "cfg"
            cfg.mkdir()
            (cfg / "boot.conf").write_text("HOSTNAME=cam1\n", encoding="utf-8")
            (cfg / "motion.conf").write_text("MOTION_FILTER=1\n", encoding="utf-8")
            (cfg / "user.pwd").write_text("secret\n", encoding="utf-8")
            (cfg / "wireguard.conf").write_text("WG_PRIVATE_KEY=xxx\n", encoding="utf-8")
            (cfg / "backup.conf").write_text('BACKUP_AUTH="AK:SK"\n', encoding="utf-8")
            # [rc10] secret files the first list missed: the RTSP password and the API token hash
            (cfg / "rtspserver.conf").write_text("password=rtsp\n", encoding="utf-8")
            (cfg / "api-token.hash").write_text("abc\n", encoding="utf-8")

            captured_tar = d / "uploaded.tar.gz"
            log = d / "fetch.log"
            fake = d / "fetch"
            fake.write_text(
                f"""#!/bin/sh
printf 'ENV=%s ARGS=%s\\n' "${{TC100_FETCH_USER:-}}" "$*" >> "{log}"
while [ $# -gt 0 ]; do
  if [ "$1" = "-T" ]; then cp "$2" "{captured_tar}"; fi
  shift
done
printf '200'
""",
                encoding="utf-8",
            )
            fake.chmod(fake.stat().st_mode | stat.S_IXUSR)

            conf = d / "backup.conf"
            conf.write_text(
                'BACKUP_ENABLE=1\n'
                'BACKUP_URL="http://nas:9000/tc100-backups"\n'
                'BACKUP_AUTH="AKIA:SECRET"\n'
                'BACKUP_SIGV4="aws:amz:us-east-1:s3"\n'
                'BACKUP_INCLUDE_SECRETS=0\n',
                encoding="utf-8",
            )
            status = d / "status"
            env = os.environ.copy()
            env.update(
                {
                    "BACKUP_CONF": str(conf),
                    "BACKUP_CFG_DIR": str(cfg),
                    "BACKUP_FETCH": str(fake),
                    "BACKUP_TMP_DIR": str(d),
                    "BACKUP_STATUS_FILE": str(status),
                    "BACKUP_HOSTNAME": "IPCAM1",
                    "BACKUP_DATE": "20261210",
                    "BACKUP_SECRET_MODES": str(ROOT / "scripts/secret-modes.sh"),
                }
            )
            res = subprocess.run(["sh", str(ROOT / "scripts/config-backup.sh"), "run"], env=env, capture_output=True)
            self.assertEqual(res.returncode, 0, res.stderr.decode())
            self.assertEqual(status.read_text(encoding="utf-8").strip(), "ok 20261210")

            line = log.read_text(encoding="utf-8").strip()
            self.assertIn("ENV=AKIA:SECRET ", line)
            self.assertIn("--aws-sigv4 aws:amz:us-east-1:s3", line)
            self.assertIn("http://nas:9000/tc100-backups/IPCAM1_config_20261210.tar.gz", line)
            self.assertNotIn("-u AKIA:SECRET", line)

            with tarfile.open(captured_tar, "r:gz") as tf:
                names = {pathlib.Path(m.name).name for m in tf.getmembers() if m.isfile()}
            self.assertIn("boot.conf", names)
            self.assertIn("motion.conf", names)
            self.assertNotIn("user.pwd", names)
            self.assertNotIn("wireguard.conf", names)
            self.assertNotIn("backup.conf", names)
            self.assertNotIn("rtspserver.conf", names)
            self.assertNotIn("api-token.hash", names)

    def test_daily_job_follows_the_switch(self):
        """[rc10] a housekeeper job once a day when on and an address is set, removed otherwise; registered at boot"""
        with tempfile.TemporaryDirectory() as td:
            d = pathlib.Path(td)
            hk = d / "hk.sh"
            hk.write_text('echo "$*" >> "%s"\n' % (d / "hk.log"), encoding="utf-8")
            conf = d / "backup.conf"
            env = dict(os.environ, BACKUP_CONF=str(conf), BACKUP_HK=str(hk))
            for content, want in (('BACKUP_ENABLE=1\nBACKUP_URL="https://nas/b"\n', "job add config-backup bg 86400 900 - sh /mnt/scripts/config-backup.sh run"),
                                  ('BACKUP_ENABLE=1\nBACKUP_URL=""\n', "job del config-backup"),
                                  ('BACKUP_ENABLE=0\nBACKUP_URL="https://nas/b"\n', "job del config-backup")):
                conf.write_text(content, encoding="utf-8")
                (d / "hk.log").unlink(missing_ok=True)
                r = subprocess.run(["sh", str(ROOT / "scripts/config-backup.sh"), "job"], env=env, capture_output=True)
                self.assertEqual(r.returncode, 0)
                self.assertEqual((d / "hk.log").read_text(encoding="utf-8").strip(), want, content)
        self.assertIn("sh /mnt/scripts/config-backup.sh job", (ROOT / "v3/autorun-linux66.sh").read_text(encoding="utf-8"))
        self.assertIn("config-backup.sh job", (ROOT / "scripts/action.d/backup.sh").read_text(encoding="utf-8"))
        self.assertIn(" backup.conf\"", (ROOT / "scripts/secret-modes.sh").read_text(encoding="utf-8"))

    def test_config_transaction_validates_backup_conf(self):
        with tempfile.TemporaryDirectory() as td:
            f = pathlib.Path(td) / "backup.conf"
            f.write_text(
                'BACKUP_ENABLE=1\nBACKUP_URL="https://nas/b"\nBACKUP_AUTH="a:b"\n'
                'BACKUP_SIGV4="aws:amz:us-east-1:s3"\nBACKUP_INCLUDE_SECRETS=0\n',
                encoding="utf-8",
            )
            res = subprocess.run(
                [
                    "sh",
                    "-c",
                    f'. "{ROOT}/scripts/config-transaction.sh" && '
                    'tc_check_flat "$1" BACKUP_ENABLE bool backup.conf && '
                    'tc_check_flat "$1" BACKUP_URL url_optional backup.conf && '
                    'tc_check_flat "$1" BACKUP_AUTH ntfy_auth backup.conf && '
                    'tc_check_flat "$1" BACKUP_SIGV4 sigv4_optional backup.conf && '
                    'tc_check_flat "$1" BACKUP_INCLUDE_SECRETS bool backup.conf',
                    "x",
                    str(f),
                ],
                capture_output=True,
            )
            self.assertEqual(res.returncode, 0, res.stderr.decode())




class BusyboxTar(unittest.TestCase):
    def test_no_tar_z(self):
        """[rc10-predeploy] the camera's busybox tar has no -z: the archive is built with tar | gzip"""
        s = (ROOT / "scripts/config-backup.sh").read_text(encoding="utf-8")
        code = "\n".join(l for l in s.splitlines() if not l.lstrip().startswith("#"))
        self.assertNotRegex(code, r"tar +-[a-zA-Z]*z")
        self.assertIn("tar cf - . ) 2>/dev/null | gzip -c", code)

    def test_runs_with_a_tar_without_z(self):
        """a fake tar that refuses -z, as busybox 1.37 on the camera: the backup is still built and uploaded"""
        with tempfile.TemporaryDirectory() as td:
            d = pathlib.Path(td)
            cfg = d / "cfg"
            cfg.mkdir()
            (cfg / "boot.conf").write_text("HOSTNAME=cam1\n", encoding="utf-8")
            (cfg / "user.pwd").write_text("secret\n", encoding="utf-8")
            # [rc10-predeploy] what went out from IPCAM1's card: copies of a secret file, the SSH host key, the rescue PSK
            for n in ("rtspserver.conf.bak-nr3d02", "dropbear_ed25519_host_key", "wifi_rescue.psk", "user.pwd.tmp.123",
                      "mqtt.conf.old", "ssh_host_rsa_key", "update.key"):
                (cfg / n).write_text("secret\n", encoding="utf-8")
            (cfg / "rtspserver.conf.dist").write_text("RTSP_PASS=\n", encoding="utf-8")   # a template: kept
            conf = d / "backup.conf"
            conf.write_text('BACKUP_ENABLE=1\nBACKUP_URL="http://nas/b"\n', encoding="utf-8")
            bindir = d / "bin"
            bindir.mkdir()
            real_tar = shutil.which("tar")
            (bindir / "tar").write_text(f'#!/bin/sh\nfor a in "$@"; do case "$a" in -*z*) echo "tar: unrecognized option: z" >&2; exit 1 ;; esac; done\nexec {real_tar} "$@"\n', encoding="utf-8")
            (bindir / "tar").chmod(0o755)
            got = d / "got.tgz"
            fake = d / "fetch"
            fake.write_text(f'#!/bin/sh\nwhile [ $# -gt 0 ]; do [ "$1" = -T ] && cp "$2" "{got}"; shift; done\nprintf 201\n', encoding="utf-8")
            fake.chmod(0o755)
            env = os.environ.copy()
            env.update({"PATH": f"{bindir}:{env['PATH']}", "BACKUP_CONF": str(conf), "BACKUP_CFG_DIR": str(cfg),
                        "BACKUP_FETCH": str(fake), "BACKUP_TMP_DIR": str(d), "BACKUP_STATUS_FILE": str(d / "st"),
                        "BACKUP_SECRET_MODES": str(ROOT / "scripts/secret-modes.sh")})
            res = subprocess.run(["sh", str(ROOT / "scripts/config-backup.sh"), "run"], env=env, capture_output=True)
            self.assertEqual(res.returncode, 0, (d / "st").read_text(encoding="utf-8") if (d / "st").exists() else "")
            with tarfile.open(got, "r:gz") as tf:
                names = {pathlib.Path(m.name).name for m in tf.getmembers() if m.isfile()}
            self.assertEqual(names, {"boot.conf", "rtspserver.conf.dist"})


if __name__ == "__main__":
    unittest.main()
