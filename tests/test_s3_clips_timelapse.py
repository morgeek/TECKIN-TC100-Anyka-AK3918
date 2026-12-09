"""S3 / MinIO (AWS SigV4) for alert MP4 clips (notify.sh) and daily timelapse export (timelapse.sh)."""

import os
import pathlib
import stat
import subprocess
import tempfile
import threading
import time
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent


def _make_fake_fetch(path: pathlib.Path, log: pathlib.Path):
    path.write_text(
        f"""#!/bin/sh
printf 'ENV=%s ARGS=%s\\n' "${{TC100_FETCH_USER:-}}" "$*" >> "{log}"
printf '200'
exit 0
""",
        encoding="utf-8",
    )
    path.chmod(path.stat().st_mode | stat.S_IXUSR)


class S3ClipsAndTimelapseTests(unittest.TestCase):
    def test_notify_uploads_mp4_clip_with_sigv4(self):
        with tempfile.TemporaryDirectory() as td:
            d = pathlib.Path(td)
            log = d / "fetch.log"
            fake_fetch = d / "tc100-fetch"
            _make_fake_fetch(fake_fetch, log)

            conf = d / "notify.conf"
            conf.write_text(
                'NOTIFY_UPLOAD_URL="http://nas:9000/tc100-clips"\n'
                'NOTIFY_UPLOAD_AUTH="AKIA:SECRET"\n'
                'NOTIFY_UPLOAD_SIGV4="aws:amz:us-east-1:s3"\n'
                'NOTIFY_CLIP=1\n'
                'NOTIFY_CLIP_MIN_S=60\n'
                'NOTIFY_COOLDOWN_SECONDS=0\n',
                encoding="utf-8",
            )
            clip_dir = d / "clips"
            clip_dir.mkdir()
            clip_req = d / "clip_request"
            meminfo = d / "meminfo"
            meminfo.write_text("MemAvailable:   16000 kB\n", encoding="utf-8")
            uptime = d / "uptime"
            uptime.write_text("500.00 400.00\n", encoding="utf-8")

            # Background producer simulating tc100_rtsp answering clip_request
            stop = threading.Event()

            def responder():
                while not stop.is_set():
                    if clip_req.exists():
                        (clip_dir / "last.mp4").write_bytes(b"\x00\x00\x00\x18ftypisom" + b"0" * 64)
                        (clip_dir / "last.done").write_text("ok 88 4000 640 360 40\n", encoding="utf-8")
                        return
                    time.sleep(0.05)

            t = threading.Thread(target=responder, daemon=True)
            t.start()
            env = os.environ.copy()
            env.update(
                {
                    "NOTIFY_CONF": str(conf),
                    "NOTIFY_STATE_DIR": str(d / "tmp"),
                    "NOTIFY_UPTIME": str(uptime),
                    "NOTIFY_CURL": str(fake_fetch),
                    "NOTIFY_CLIP_DIR": str(clip_dir),
                    "NOTIFY_CLIP_REQ": str(clip_req),
                    "NOTIFY_CLIP_WAIT": "5",
                    "NOTIFY_MEMINFO": str(meminfo),
                    "NOTIFY_HOSTNAME": "IPCAM1",
                    "NOTIFY_TELEGRAM": str(d / "no-tg"),
                }
            )
            (d / "tmp").mkdir()
            try:
                res = subprocess.run(
                    ["sh", str(ROOT / "scripts" / "notify.sh"), "motion", "test"],
                    env=env,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    timeout=15,
                )
            finally:
                stop.set()
                t.join(timeout=2)

            self.assertEqual(res.returncode, 0, res.stderr.decode())
            lines = log.read_text(encoding="utf-8").splitlines()
            mp4_lines = [l for l in lines if ".mp4" in l]
            self.assertEqual(len(mp4_lines), 1, f"expected 1 mp4 upload, got: {lines}")
            self.assertIn("ENV=AKIA:SECRET ", mp4_lines[0])
            self.assertIn("--aws-sigv4 aws:amz:us-east-1:s3", mp4_lines[0])
            self.assertNotIn("-u AKIA:SECRET", mp4_lines[0])
            self.assertIn("http://nas:9000/tc100-clips/", mp4_lines[0])
            self.assertTrue(mp4_lines[0].endswith("_motion.mp4"), mp4_lines[0])

    def test_timelapse_export_sigv4_skips_mkcol_and_signs_puts(self):
        with tempfile.TemporaryDirectory() as td:
            d = pathlib.Path(td)
            log = d / "fetch.log"
            fake_fetch = d / "tc100-fetch"
            _make_fake_fetch(fake_fetch, log)

            tl_root = d / "timelapse"
            day = tl_root / "2026-12-08"
            day.mkdir(parents=True)
            (day / "120000.jpg").write_bytes(b"\xff\xd8\xff\xe0jpeg1")
            (day / "120010.jpg").write_bytes(b"\xff\xd8\xff\xe0jpeg2")

            conf = d / "timelapse.conf"
            conf.write_text(
                'TIMELAPSE_EXPORT_URL="http://nas:9000/tc100-tl"\n'
                'TIMELAPSE_EXPORT_AUTH="AKIA:SECRET"\n'
                'TIMELAPSE_EXPORT_SIGV4="aws:amz:us-east-1:s3"\n',
                encoding="utf-8",
            )
            env = os.environ.copy()
            env.update(
                {
                    "TL_CONF": str(conf),
                    "TL_ROOT": str(tl_root),
                    "TL_LOCK": str(d / "tl.lock"),
                    "TL_FETCH": str(fake_fetch),
                    "TL_CAM": "IPCAM1",
                    "TL_EXPORT_PAUSE": "0",
                    "TL_TODAY": "2026-12-09",
                }
            )
            res = subprocess.run(
                ["sh", str(ROOT / "scripts" / "timelapse.sh"), "export"],
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=15,
            )
            self.assertEqual(res.returncode, 0, res.stderr.decode())
            self.assertTrue((day / ".exported").exists())
            lines = log.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 2, f"expected 2 PUTs and 0 MKCOLs, got: {lines}")
            for line in lines:
                self.assertNotIn("MKCOL", line)
                self.assertIn("ENV=AKIA:SECRET ", line)
                self.assertIn("--aws-sigv4 aws:amz:us-east-1:s3", line)
                self.assertIn("http://nas:9000/tc100-tl/IPCAM1/2026-12-08/", line)

    def test_config_transaction_validates_timelapse_sigv4(self):
        for val, ok in (
            ("", True),
            ("aws:amz:us-east-1:s3", True),
            ("bad-value", False),
            ("aws:amz:us-east-1:s3;id", False),
        ):
            with tempfile.TemporaryDirectory() as td:
                f = pathlib.Path(td) / "timelapse.conf"
                f.write_text(f'TIMELAPSE_EXPORT_SIGV4="{val}"\n', encoding="utf-8")
                res = subprocess.run(
                    [
                        "sh",
                        "-c",
                        f'. "{ROOT}/scripts/config-transaction.sh" && '
                        'tc_check_flat "$1" TIMELAPSE_EXPORT_SIGV4 sigv4_optional timelapse.conf',
                        "x",
                        str(f),
                    ],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                )
                self.assertEqual(res.returncode == 0, ok, f"val={val!r} rc={res.returncode} err={res.stderr.decode()}")


if __name__ == "__main__":
    unittest.main()
