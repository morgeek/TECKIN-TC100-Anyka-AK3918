"""[rc10-predeploy] Review of the rc10 additions before deployment (2026-12-10).

1. Away siren (notify.sh): runs before the channel / event filter / presence-notification gates (no channel on is the
   common case for a siren-only setup), one every NOTIFY_SIREN_COOLDOWN s, held by a snooze, custom siren first.
2. Telegram /siren: the custom siren of Settings -> Sounds (sound_path), as the Siren button and MQTT.
3. Telegram /privacy30: its timer ends the privacy only while its token is still in place.
4. Upload login (events.sh): no control character.
5. tc100_rtsp: /tmp/md_active_zones follows the zones hit (removed when none), written on change only.
6. onvifd: a Subscribe to one of the camera's own addresses is refused (getifaddrs), 127/8 left to its own rule.
"""
import os
import pathlib
import subprocess
import tempfile
import time
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
NOTIFY = ROOT / "scripts" / "notify.sh"


class AwaySiren(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.td = pathlib.Path(self._td.name)
        self.conf = self.td / "notify.conf"
        # no channel at all: only the siren
        self.conf.write_text('NOTIFY_SIREN_AWAY=1\nNOTIFY_EVENTS="sound"\n', encoding="utf-8")
        self.presence = self.td / "presence.conf"
        self.presence.write_text('PRESENCE_MODE="away"\n', encoding="utf-8")
        self.sounds = self.td / "sounds"
        self.sounds.mkdir()
        (self.sounds / "siren.pcm").write_bytes(b"\x01\x02" * 64)
        self.played = self.td / "played"
        self.player = self.td / "player.sh"
        self.player.write_text(f'#!/bin/sh\necho "$1 $2" >> "{self.played}"\n', encoding="utf-8")
        self.player.chmod(0o755)
        self.uptime = self.td / "uptime"
        self.state = self.td / "state"
        self.state.mkdir()

    def tearDown(self):
        self._td.cleanup()

    def run_notify(self, up, event="motion"):
        self.uptime.write_text(f"{up}.00 1.00\n", encoding="utf-8")
        env = dict(os.environ, NOTIFY_CONF=str(self.conf), NOTIFY_PRESENCE_CONF=str(self.presence),
                   NOTIFY_STATE_DIR=str(self.state), NOTIFY_UPTIME=str(self.uptime), NOTIFY_SOUNDS_SD=str(self.sounds),
                   NOTIFY_SPEAKER=str(self.player), PRESENCE_MODE_SCRIPT=str(self.td / "none.sh"))
        subprocess.run(["sh", str(NOTIFY), event, "Motion detected", ""], env=env, timeout=20, check=False,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(0.3)  # the player runs in the background

    def plays(self):
        return self.played.read_text(encoding="utf-8").splitlines() if self.played.exists() else []

    def test_siren_without_any_channel_and_custom_sound_first(self):
        self.run_notify(1000)
        self.assertEqual(self.plays(), [f"{self.sounds / 'siren.pcm'} 90"])

    def test_cooldown_then_again(self):
        self.run_notify(1000)
        self.run_notify(1030)
        self.assertEqual(len(self.plays()), 1)
        self.run_notify(1061)
        self.assertEqual(len(self.plays()), 2)

    def test_not_when_present_nor_for_other_events_nor_switch_off(self):
        self.run_notify(1000, event="sound")
        self.presence.write_text('PRESENCE_MODE="present"\n', encoding="utf-8")
        self.run_notify(2000)
        self.presence.write_text('PRESENCE_MODE="away"\n', encoding="utf-8")
        self.conf.write_text('NOTIFY_SIREN_AWAY=0\n', encoding="utf-8")
        self.run_notify(3000)
        self.assertEqual(self.plays(), [])

    def test_snooze_holds_the_siren(self):
        (self.state / ".notify_snooze_until").write_text("1600\n", encoding="utf-8")
        self.run_notify(1000)
        self.assertEqual(self.plays(), [])
        self.run_notify(1700)
        self.assertEqual(len(self.plays()), 1)

    def test_builtin_when_no_custom(self):
        (self.sounds / "siren.pcm").unlink()
        self.run_notify(1000)
        # /mnt/sounds does not exist on the host: no sound, nothing played, no error
        self.assertEqual(self.plays(), [])

    def test_old_block_after_the_gates_is_gone(self):
        s = NOTIFY.read_text(encoding="utf-8")
        self.assertNotIn("/mnt/config/sounds/siren.alaw", s)
        self.assertLess(s.index("[rc10-predeploy] Away siren"), s.index("# Fast check: any channel enabled?"))


class StaticChecks(unittest.TestCase):
    def test_telegram_siren_uses_sound_path_and_privacy_token(self):
        s = (ROOT / "scripts" / "telegram-bot-daemon.sh").read_text(encoding="utf-8")
        self.assertIn("sound_path siren", s)
        self.assertNotIn("/mnt/config/sounds/siren.alaw", s)
        self.assertIn('[ "$_c" = "$_pt" ] || exit 0', s)
        self.assertEqual(s.count('rm -f "$PRIV_TIMER" 2>/dev/null'), 2)  # privacyOn and privacyOff

    def test_upload_login_control_chars_refused(self):
        s = (ROOT / "scripts" / "action.d" / "events.sh").read_text(encoding="utf-8")
        self.assertIn('case "$_up_auth" in *[[:cntrl:]]*)', s)
        r = subprocess.run(["sh", "-c", 'x="$(printf "a\\nb")"; case "$x" in *[[:cntrl:]]*) echo bad ;; esac'],
                           capture_output=True, text=True)
        self.assertEqual(r.stdout.strip(), "bad")

    def test_rtsp_active_zones_follow_the_hits(self):
        s = (ROOT / "src" / "tc100rtsp" / "rtsp_motion.c").read_text(encoding="utf-8")
        self.assertIn('unlink("/tmp/md_active_zones");', s)
        self.assertIn("strcmp(zn, md_zones_last)", s)

    def test_clip_failure_reason_logged(self):
        """[rc11 test] the log said "clip not sent: fail 0": the reason (no-h264-sub, ...) was replaced by 0"""
        s = NOTIFY.read_text(encoding="utf-8")
        self.assertIn('_cwhy="$_cb"', s)
        self.assertIn('clip not sent: ${_cst:-no answer from tc100_rtsp} ${_cwhy}', s)
        h = (ROOT / "www" / "settings.html").read_text(encoding="utf-8")
        self.assertIn("which must be on and in H.264", h)

    def test_onvifd_refuses_own_addresses(self):
        s = (ROOT / "src" / "onvifd" / "onvif_events.c").read_text(encoding="utf-8")
        self.assertIn("is_own_ipv4(s->dst_ip)", s)
        self.assertIn("getifaddrs(&ifa)", s)


class TelegramPrivacyTimer(unittest.TestCase):
    """[rc11] /privacy30 then /privacy: the timer of the first must not end the privacy asked after it (functions run
    for real, the 30 min shortened to seconds, fake controlscripts and Telegram sender)"""

    def run_sh(self, td, body):
        src = (ROOT / "scripts" / "telegram-bot-daemon.sh").read_text(encoding="utf-8")
        start = src.index("# [rc10-predeploy] /privacy30 leaves a token")
        end = src.index("snoozeAlerts()")
        funcs = (src[start:end].replace("/mnt/controlscripts/privacy", f"{td}/privacy")
                 .replace("/mnt/scripts/presence-mode.sh", f"{td}/presence.sh")
                 .replace("PRIV_TIMER=/tmp/.tg_privacy_timer", f"PRIV_TIMER={td}/timer")
                 .replace("sleep $(($1 * 60))", "sleep $1"))
        script = f'TELEGRAM={td}/tg\n{funcs}\n{body}\n'
        subprocess.run(["sh", "-c", script], timeout=30, check=True)

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.td = pathlib.Path(self._td.name)
        (self.td / "privacy").write_text(f'#!/bin/sh\necho "$1" >> {self.td}/log\n', encoding="utf-8")
        (self.td / "presence.sh").write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        (self.td / "tg").write_text(f'#!/bin/sh\necho "msg $2" >> {self.td}/msgs\n', encoding="utf-8")
        for n in ("privacy", "presence.sh", "tg"):
            (self.td / n).chmod(0o755)

    def tearDown(self):
        self._td.cleanup()

    def log(self):
        return (self.td / "log").read_text(encoding="utf-8").split()

    def test_timer_ends_its_own_privacy(self):
        self.run_sh(self.td, "privacyOn 1")
        time.sleep(2.0)
        self.assertEqual(self.log(), ["start", "stop"])

    def test_later_privacy_cancels_the_timer(self):
        self.run_sh(self.td, "privacyOn 1; privacyOn 0")
        time.sleep(2.0)
        self.assertEqual(self.log(), ["start", "start"])          # no stop: the later /privacy has no end

    def test_privacy_off_then_new_timer(self):
        self.run_sh(self.td, "privacyOn 1; privacyOff; privacyOn 3")
        time.sleep(1.8)
        self.assertEqual(self.log(), ["start", "stop", "start"])  # the first timer does not end the second privacy
        time.sleep(2.0)
        self.assertEqual(self.log(), ["start", "stop", "start", "stop"])


if __name__ == "__main__":
    unittest.main()
