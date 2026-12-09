"""Signed temporary snapshot links (scripts/share-snap.sh): generation, expiry, tamper refusal, revoke."""

import os
import pathlib
import re
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "share-snap.sh"


class ShareSnapTests(unittest.TestCase):
    def _run(self, args, env_extra):
        env = os.environ.copy()
        env.update(env_extra)
        return subprocess.run(["sh", str(SCRIPT), *args], env=env, capture_output=True, text=True)

    def test_make_verify_expire_tamper_and_revoke(self):
        with tempfile.TemporaryDirectory() as td:
            key = str(pathlib.Path(td) / "share.key")
            r = self._run(["make", "10"], {"SHARE_SNAP_KEY": key, "SHARE_SNAP_NOW": "1000"})
            self.assertEqual(r.returncode, 0, r.stderr)
            m = re.match(r"^/cgi-bin/currentpic\.cgi\?exp=(\d+)&sig=([0-9a-f]{64})$", r.stdout.strip())
            self.assertIsNotNone(m, r.stdout)
            exp, sig = m.group(1), m.group(2)
            self.assertEqual(exp, "1600")
            self.assertEqual(os.stat(key).st_mode & 0o777, 0o600)

            # Valid before expiry
            self.assertEqual(self._run(["verify", exp, sig], {"SHARE_SNAP_KEY": key, "SHARE_SNAP_NOW": "1599"}).returncode, 0)
            # Refused after expiry
            self.assertNotEqual(self._run(["verify", exp, sig], {"SHARE_SNAP_KEY": key, "SHARE_SNAP_NOW": "1601"}).returncode, 0)
            # Refused if signature or expiry tampered
            bad_sig = ("0" if sig[0] != "0" else "1") + sig[1:]
            self.assertNotEqual(self._run(["verify", exp, bad_sig], {"SHARE_SNAP_KEY": key, "SHARE_SNAP_NOW": "1200"}).returncode, 0)
            self.assertNotEqual(self._run(["verify", "1700", sig], {"SHARE_SNAP_KEY": key, "SHARE_SNAP_NOW": "1200"}).returncode, 0)
            # Revoke invalidates existing link
            self.assertEqual(self._run(["revoke"], {"SHARE_SNAP_KEY": key}).returncode, 0)
            self.assertNotEqual(self._run(["verify", exp, sig], {"SHARE_SNAP_KEY": key, "SHARE_SNAP_NOW": "1200"}).returncode, 0)


if __name__ == "__main__":
    unittest.main()
