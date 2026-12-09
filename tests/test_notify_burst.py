"""Item 34: scripts/notify.sh: a fresh picture for an event without one, the burst for the chosen events, the PUT copy
off the camera, and a message with quotes passed as one argument (no eval)."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SH = ['busybox', 'ash'] if shutil.which('busybox') else ['sh']


class NotifyBurst(unittest.TestCase):
    def run_notify(self, conf, event='tamper', message="it's tampered", snap=''):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            (t / 'notify.conf').write_text(conf)
            calls = t / 'calls'
            # one write per call: the channels run in parallel and their lines must not interleave
            (t / 'curl').write_text('#!/bin/sh\nl=\nfor a; do l="$l[$a]"; done\n[ -n "$TC100_FETCH_USER" ] && l="$l{env:$TC100_FETCH_USER}"\n'
                                    'printf "%%s\\n" "$l" >> %s\n' % calls)   # printf: dash's echo would expand \\n
            (t / 'telegram').write_text('#!/bin/sh\necho "telegram $*" >> %s\n' % calls)
            (t / 'snap').write_text('#!/bin/sh\necho JPEG > "$1"\necho "snap $1" >> %s\n' % calls)
            for f in ('curl', 'telegram', 'snap'):
                (t / f).chmod(0o755)
            env = dict(os.environ, NOTIFY_CONF=str(t / 'notify.conf'), NOTIFY_CURL=str(t / 'curl'),
                       NOTIFY_TELEGRAM=str(t / 'telegram'), NOTIFY_SNAPSHOT_CMD=str(t / 'snap'), NOTIFY_STATE_DIR=str(t))
            r = subprocess.run(SH + [str(ROOT / 'scripts/notify.sh'), event, message, snap], env=env,
                               capture_output=True, text=True, timeout=30)
            self.assertEqual(r.returncode, 0, r.stderr)
            return calls.read_text(encoding="utf-8").splitlines() if calls.exists() else []

    def test_tamper_gets_a_picture_a_burst_and_the_upload(self):
        c = self.run_notify('NTFY_ENABLE=1\nNTFY_TOPIC=cam\nTELEGRAM_NOTIFY_ENABLE=1\nNOTIFY_BURST=2\n'
                            'NOTIFY_UPLOAD_URL="http://nas/webdav/tc100/"\nNOTIFY_UPLOAD_AUTH="u:p"\n')
        self.assertEqual(sum(1 for l in c if l.startswith('snap ')), 3)                    # 1 + burst of 2
        ntfy = [l for l in c if '[http://ntfy.sh/cam]' in l or 'ntfy.sh/cam' in l]
        self.assertEqual(len(ntfy), 3)
        self.assertTrue(all('[X-Message: it\'s tampered' in l for l in ntfy))              # one argument, quote kept
        self.assertEqual(sum(1 for l in c if l.startswith('telegram p ')), 3)
        up = [l for l in c if l.endswith('{env:u:p}')]                                  # DA-11: not in argv
        self.assertEqual(len(up), 3)
        self.assertFalse(any('[-u]' in l or '[u:p]' in l for l in c))
        self.assertFalse(any('{env:' in l for l in ntfy), 'the credential goes to the upload only')
        self.assertTrue(any('_tamper_0.jpg]' in l for l in up) and any('_tamper_2.jpg]' in l for l in up))

    def test_s3_upload_is_signed(self):
        """[p36-07] NOTIFY_UPLOAD_SIGV4: the PUT goes to the bucket with --aws-sigv4, the keys in the environment only;
        without it, the WebDAV PUT has no such option"""
        c = self.run_notify('NOTIFY_UPLOAD_URL="http://nas:9000/tc100-clips"\nNOTIFY_UPLOAD_AUTH="AKID:SECRET"\n'
                            'NOTIFY_UPLOAD_SIGV4="aws:amz:us-east-1:s3"\n', event='motion', message='m')
        up = [l for l in c if '[http://nas:9000/tc100-clips/' in l]
        self.assertEqual(len(up), 1, c)
        self.assertIn('[--aws-sigv4][aws:amz:us-east-1:s3][-T]', up[0])
        self.assertTrue(up[0].endswith('_motion_0.jpg]{env:AKID:SECRET}'), up[0])
        self.assertNotIn('[AKID:SECRET]', up[0])
        c = self.run_notify('NOTIFY_UPLOAD_URL="http://nas/webdav"\nNOTIFY_UPLOAD_AUTH="u:p"\n', event='motion', message='m')
        self.assertFalse(any('--aws-sigv4' in l for l in c))

    def test_sigv4_setting_validated(self):
        with tempfile.TemporaryDirectory() as t:
            for value, ok in (('', True), ('aws:amz:us-east-1:s3', True), ('aws:amz:eu-west-3:s3', True),
                              ('aws:amz:s3', False), ('aws:amz:us-east-1:s3:x', False), ('aws:amz:us east:s3', False),
                              ('aws:amz:$(id):s3', False)):
                f = Path(t, 'notify.conf')
                f.write_text('NOTIFY_UPLOAD_SIGV4="%s"\n' % value)
                r = subprocess.run(SH + ['-c', '. %s/scripts/config-transaction.sh >/dev/null 2>&1; '
                                         'tc_check_flat "$1" NOTIFY_UPLOAD_SIGV4 sigv4_optional notify.conf' % ROOT, 'x', str(f)],
                                   capture_output=True, text=True, timeout=30)
                self.assertEqual(r.returncode == 0, ok, value)

    def test_webhook_json_escapes_control_bytes(self):
        """[DA-09] a message with a tab, CR, newline, quote, backslash and other control bytes is valid JSON"""
        import json, re
        c = self.run_notify('WEBHOOK_ENABLE=1\nWEBHOOK_URL="http://ha/hook"\nNOTIFY_ATTACH_SNAPSHOT=0\n',
                            event='motion', message='a\tb\r"q" \\x\x01y\nline2')
        body = [l for l in c if '[http://ha/hook]' in l]
        self.assertEqual(len(body), 1, c)
        d = re.search(r'\[(\{"hostname".*\})\]', body[0]).group(1)
        self.assertEqual(json.loads(d)['message'], 'a b "q" \\xy\nline2')

    def test_motion_no_burst_and_nothing_when_all_off(self):
        c = self.run_notify('NTFY_ENABLE=1\nNTFY_TOPIC=cam\nNOTIFY_BURST=3\n', event='motion', message='m')
        self.assertEqual(sum(1 for l in c if l.startswith('snap ')), 1)                    # the picture, no burst
        self.assertEqual(self.run_notify('NTFY_ENABLE=0\n'), [])

    def test_alarm_tone_has_its_own_cooldown(self):
        """AU-14: `notify.sh sound MSG "" DB alarm` (the alarm tone of the sound detection) is not hidden by the sound
        notification sent just before it; each one keeps its own 15 s cooldown; the type stays "sound" for the
        filter and the title; a key that is not lower-case letters is the type's cooldown"""
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            (t / 'notify.conf').write_text('NTFY_ENABLE=1\nNTFY_TOPIC=cam\nNOTIFY_ATTACH_SNAPSHOT=0\nNOTIFY_EVENTS="sound"\n')
            calls = t / 'calls'
            (t / 'curl').write_text('#!/bin/sh\nl=\nfor a; do l="$l[$a]"; done\necho "$l" >> %s\n' % calls)
            (t / 'curl').chmod(0o755)
            env = dict(os.environ, NOTIFY_CONF=str(t / 'notify.conf'), NOTIFY_CURL=str(t / 'curl'), NOTIFY_STATE_DIR=str(t))

            def send(msg, *extra):
                r = subprocess.run(SH + [str(ROOT / 'scripts/notify.sh'), 'sound', msg, '', '-20'] + list(extra), env=env,
                                   capture_output=True, text=True, timeout=30)
                self.assertEqual(r.returncode, 0, r.stderr)

            send('loud')
            send('alarm 1', 'alarm')
            send('loud again')                                                      # inside the sound cooldown
            send('alarm 2', 'alarm')                                                # inside the alarm cooldown
            send('odd key', '../x')                                                 # not a key: the sound cooldown
            c = calls.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(c), 2, c)
            self.assertIn('[loud]', c[0])
            self.assertIn('[alarm 1]', c[1])
            self.assertTrue(all('[Title: [' in l and '] sound]' in l for l in c))
            self.assertTrue((t / '.notify_sound.last').exists() and (t / '.notify_sound_alarm.last').exists())
            self.assertEqual(sorted(p.name for p in t.glob('.notify_*')), ['.notify_sound.last', '.notify_sound_alarm.last'])

    def test_config_keys_validated_and_exported(self):
        t = (ROOT / 'scripts/config-transaction.sh').read_text(encoding="utf-8")
        self.assertIn('tc_check_flat "$_tc_file" NOTIFY_BURST u:0:5', t)
        self.assertIn('tc_check_flat "$_tc_file" NOTIFY_UPLOAD_URL url_optional', t)
        e = (ROOT / 'www/cgi-bin/config_exchange.cgi').read_text(encoding="utf-8")
        # ntfy_auth since 2026-11-11: notify.conf is sourced, the value between double quotes must not hold $ ` " \
        self.assertIn('"NOTIFY_UPLOAD_AUTH";"ntfy_auth";"credential"', e)


if __name__ == '__main__':
    unittest.main()
