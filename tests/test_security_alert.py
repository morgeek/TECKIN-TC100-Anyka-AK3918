"""P36-06, active security alerts (off by default, NOTIFY_SECURITY=1 in notify.conf): scripts/security-alert.sh turns the
one line each web front writes when it locks an address (httpfront :80, tc100-httpsd :443) into one notify.sh event
"security" (and one MQTT event), rate limited; the CGI paths that change the password / the signature policy / the API
token call it with the name of the change. Never a password, a token or a user name.
Run: python3 -m unittest tests/test_security_alert.py
"""
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BB = shutil.which('busybox')
SH = [BB, 'ash'] if BB else ['sh']
SA = str(ROOT / 'scripts/security-alert.sh')
SECRET = 'S3cretPassw0rd'
LOCK = 'httpfront: login failures, %s locked out for 5 min'
LOCKS = 'tc100-httpsd: login failures, %s locked out for 300 s'


def read(p):
    p = Path(p)
    return p.read_text(encoding='utf-8') if p.exists() else ''


class Base(unittest.TestCase):
    def setUp(self):
        self.t = Path(tempfile.mkdtemp())
        t = self.t
        (t / 'notify').write_text('#!/bin/sh\necho "$*" >> %s/notified\n' % t, newline='\n')
        (t / 'mqtt').write_text('#!/bin/sh\necho "$*" >> %s/mqtt.out\n' % t, newline='\n')
        for f in ('notify', 'mqtt'):
            (t / f).chmod(0o755)
        self.front, self.https = t / 'httpfront.log', t / 'https-server.log'
        self.conf = t / 'notify.conf'
        self.up = t / 'uptime'
        self.set_up(1000)
        self.set_conf(1)

    def tearDown(self):
        shutil.rmtree(self.t, ignore_errors=True)

    def set_conf(self, on):
        self.conf.write_text('WEBHOOK_ENABLE=0\nNOTIFY_SECURITY=%s\n' % on, newline='\n')

    def set_up(self, s):
        self.up.write_text('%d.00 0.00\n' % s)

    def env(self, **kw):
        e = dict(os.environ, NOTIFY_CONF=str(self.conf), SA_STATE=str(self.t / 'st'), SA_NOTIFY='/bin/sh %s' % (self.t / 'notify'),
                 SA_MQTT=str(self.t / 'mqtt'), SA_LOGS='%s %s' % (self.front, self.https), SA_UPTIME=str(self.up),
                 SA_SYNC='1')
        e.update(kw)
        return e

    def run_sa(self, *args, **kw):
        # SA_NOTIFY is run as `sh $SA_NOTIFY ...`: point it at the stub file
        env = self.env(**kw)
        env['SA_NOTIFY'] = str(self.t / 'notify')
        r = subprocess.run(SH + [SA] + list(args), env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r

    def log(self, p, *lines):
        with open(p, 'a', newline='\n') as f:
            for ln in lines:
                f.write(ln + '\n')

    def notified(self):
        return [ln for ln in read(self.t / 'notified').splitlines() if ln]


@unittest.skipUnless(BB, 'busybox needed')
class Watch(Base):
    def test_one_lock_line_one_alert_with_the_address_only(self):
        self.log(self.front, LOCK % '192.168.1.77')
        self.run_sa('watch')
        n = self.notified()
        self.assertEqual(len(n), 1)
        self.assertRegex(n[0], r'^security Login lockout: 192\.168\.1\.77 was locked out for 5 min after repeated wrong logins$')
        m = read(self.t / 'mqtt.out')
        self.assertRegex(m, r'^publish event \{"type":"security","reason":"lockout","detail":"192\.168\.1\.77","ts":1000\} 0$')
        self.run_sa('watch')                       # nothing new: the cursor holds
        self.assertEqual(len(self.notified()), 1)

    def test_off_by_default_no_alert_and_no_replay_when_turned_on(self):
        self.set_conf(0)
        self.log(self.front, LOCK % '10.0.0.5')
        self.run_sa('watch')
        self.assertEqual(self.notified(), [])
        self.set_conf(1)
        self.run_sa('watch')                       # the cursor moved while off: the old lock is not replayed
        self.assertEqual(self.notified(), [])
        os.remove(self.conf)                       # no file at all = off
        self.log(self.front, LOCK % '10.0.0.6')
        self.run_sa('watch')
        self.assertEqual(self.notified(), [])

    def test_missing_key_means_off(self):
        self.conf.write_text('WEBHOOK_ENABLE=1\n', newline='\n')
        self.log(self.front, LOCK % '10.0.0.5')
        self.run_sa('watch')
        self.assertEqual(self.notified(), [])

    def test_arm_skips_the_old_lines(self):
        self.log(self.front, LOCK % '10.0.0.5')
        self.run_sa('arm')
        self.run_sa('watch')
        self.assertEqual(self.notified(), [])
        self.log(self.front, LOCK % '10.0.0.6')
        self.run_sa('watch')
        self.assertEqual(len(self.notified()), 1)

    def test_same_address_once_per_lock_period_both_fronts(self):
        self.log(self.front, LOCK % '10.0.0.5')
        self.log(self.https, LOCKS % '10.0.0.5', LOCKS % '10.0.0.9')
        self.run_sa('watch')
        n = self.notified()
        self.assertEqual(len(n), 2)                # .5 once (http and https are the same attacker), .9
        self.set_up(1200)                          # 200 s later: still inside the 300 s lock period
        self.log(self.front, LOCK % '10.0.0.5')
        self.run_sa('watch')
        self.assertEqual(len(self.notified()), 2)
        self.set_up(1301)                          # the lock is over: a new lock is a new alert
        self.log(self.front, LOCK % '10.0.0.5')
        self.run_sa('watch')
        self.assertEqual(len(self.notified()), 3)

    def test_at_most_six_an_hour_then_again(self):
        for i in range(1, 9):
            self.log(self.front, LOCK % ('10.1.0.%d' % i))
        self.run_sa('watch')
        self.assertEqual(len(self.notified()), 6)
        self.set_up(1000 + 3601)
        self.log(self.front, LOCK % '10.1.0.99')
        self.run_sa('watch')
        self.assertEqual(len(self.notified()), 7)

    def test_other_lines_and_bad_addresses_are_ignored(self):
        self.log(self.front, 'httpfront: something else', 'httpfront: login failures, an address is locked out for 5 min',
                 LOCK % 'admin:' + SECRET, LOCK % '1.2.3.4.5', LOCK % '1.2.3', LOCK % '$(id)')
        self.run_sa('watch')
        self.assertEqual(self.notified(), [])

    def test_log_that_shrinks_does_not_replay(self):
        self.log(self.front, LOCK % '10.0.0.5', LOCK % '10.0.0.6')
        self.run_sa('watch')
        self.front.write_text(LOCK % '10.0.0.6' + '\n', newline='\n')     # log-cap kept the last lines
        self.run_sa('watch')
        self.assertEqual(len(self.notified()), 2)

    def test_log_cap_rewrite_is_rescanned(self):
        self.log(self.front, *[LOCK % ('10.2.0.%d' % i) for i in range(1, 6)])
        self.run_sa('watch')
        self.assertEqual(len(self.notified()), 5)
        # log-cap keeps the last 2 lines, then a new lock arrives: the count (3) is below the cursor (5)
        self.front.write_text(LOCK % '10.2.0.4' + '\n' + LOCK % '10.2.0.5' + '\n' + LOCK % '10.2.0.77' + '\n', newline='\n')
        self.run_sa('watch')
        n = self.notified()
        self.assertEqual(len(n), 6)
        self.assertIn('10.2.0.77', n[-1])
        # rewritten and regrown past the old cursor: the line at the cursor is no longer the last one read
        self.front.write_text(''.join(LOCK % ('10.3.0.%d' % i) + '\n' for i in range(1, 9)), newline='\n')
        self.set_up(1000 + 4000)                    # a new hour: the budget is not the point here
        self.run_sa('watch')
        self.assertEqual(len(self.notified()), 12)  # the 6 of the new hour (budget), none of the old lines replayed
        self.assertNotIn('10.2.0.1 ', ' '.join(self.notified()[6:]))

    def test_many_addresses_line_alerts_once(self):
        self.log(self.front, 'httpfront: login failures from many addresses, new addresses refused for 60 s')
        self.log(self.https, 'tc100-httpsd: login failures from many addresses, new addresses refused for 60 s')
        self.run_sa('watch')
        n = self.notified()
        self.assertEqual(len(n), 1)
        self.assertIn('many addresses', n[0])

    def test_no_secret_in_what_is_sent(self):
        self.log(self.front, LOCK % '192.168.1.77')
        self.run_sa('watch')
        blob = read(self.t / 'notified') + read(self.t / 'mqtt.out')
        for bad in ('pass', 'user', 'admin', 'token', SECRET):
            self.assertNotIn(bad, blob.lower())


@unittest.skipUnless(BB, 'busybox needed')
class Change(Base):
    def test_password_change_emits_one_event_without_the_password(self):
        r = self.run_sa('change', 'password')
        self.assertEqual(self.notified(), ['security The web password was changed'])
        self.assertIn('"reason":"password"', read(self.t / 'mqtt.out'))
        self.assertNotIn(SECRET, r.stdout + r.stderr + read(self.t / 'notified') + read(self.t / 'mqtt.out'))

    def test_kinds(self):
        for k, txt in (('update_policy', 'signature policy'), ('api_token_create', 'created'), ('api_token_revoke', 'revoked')):
            self.run_sa('change', k)
            self.assertIn(txt, self.notified()[-1])
        self.assertEqual(len(self.notified()), 3)
        self.run_sa('change', 'rm -rf /')           # an unknown kind is ignored
        self.run_sa('change', 'user.pwd=%s' % SECRET)
        self.assertEqual(len(self.notified()), 3)

    def test_off_no_event(self):
        self.set_conf(0)
        self.run_sa('change', 'password')
        self.assertEqual(self.notified(), [])
        self.assertEqual(read(self.t / 'mqtt.out'), '')

    def test_change_rate_limit_is_per_kind(self):
        for _ in range(9):
            self.run_sa('change', 'update_policy')
        self.assertEqual(len(self.notified()), 6)
        self.run_sa('change', 'password')           # a flood of one kind does not hide a password change
        self.run_sa('change', 'api_token_create')
        self.assertEqual(len(self.notified()), 8)


@unittest.skipUnless(BB, 'busybox needed')
class NotifyScript(Base):
    """scripts/notify.sh: the event goes out only with NOTIFY_SECURITY=1, never with a picture, not held by the cooldown"""

    def run_notify(self, extra, msg='Login lockout: 10.0.0.5 was locked out', presence=None, event='security'):
        t = self.t
        (t / 'curl').write_text('#!/bin/sh\necho "curl $*" >> %s/curl.out\n' % t, newline='\n')
        (t / 'curl').chmod(0o755)
        (t / 'snap').write_text('#!/bin/sh\necho SNAP >> %s/snap.out\necho JPEG > "$1"\n' % t, newline='\n')
        (t / 'snap').chmod(0o755)
        (t / 'n.conf').write_text('WEBHOOK_ENABLE=1\nWEBHOOK_URL="http://ha/hook"\nNTFY_ENABLE=1\nNTFY_TOPIC=cam\n'
                                  'NOTIFY_ATTACH_SNAPSHOT=1\nNOTIFY_EVENTS="motion"\n' + extra, newline='\n')
        env = dict(os.environ, NOTIFY_CONF=str(t / 'n.conf'), NOTIFY_CURL=str(t / 'curl'), NOTIFY_SNAPSHOT_CMD=str(t / 'snap'),
                   NOTIFY_STATE_DIR=str(t), NOTIFY_UPTIME=str(self.up), PRESENCE_MODE_SCRIPT=presence or str(t / 'none'))
        r = subprocess.run(SH + [str(ROOT / 'scripts/notify.sh'), event, msg], env=env, capture_output=True, text=True,
                           timeout=40)
        self.assertEqual(r.returncode, 0, r.stderr)
        import time
        time.sleep(0.5)                             # the webhook call is a background job
        return read(t / 'curl.out')

    def test_off_nothing_goes_out_even_when_events_list_it(self):
        self.assertEqual(self.run_notify('NOTIFY_SECURITY=0\nNOTIFY_EVENTS="motion security"\n'), '')
        self.assertEqual(self.run_notify(''), '')

    def test_presence_off_does_not_hold_a_security_alert(self):
        (self.t / 'presence').write_text('#!/bin/sh\necho 0\n', newline='\n')
        (self.t / 'presence').chmod(0o755)
        os.environ['PRESENCE_TEST'] = str(self.t / 'presence')
        try:
            out = self.run_notify('NOTIFY_SECURITY=1\n', presence=str(self.t / 'presence'))
            self.assertIn('http://ha/hook', out)
            (self.t / 'curl.out').unlink()
            out = self.run_notify('NOTIFY_SECURITY=1\nNOTIFY_EVENTS="motion security"\n', presence=str(self.t / 'presence'), event='motion')
            self.assertEqual(out, '')               # other events are still held by the presence profile
        finally:
            os.environ.pop('PRESENCE_TEST', None)

    def test_on_webhook_and_ntfy_without_picture_and_without_cooldown(self):
        out = self.run_notify('NOTIFY_SECURITY=1\n')
        self.assertIn('http://ha/hook', out)
        self.assertIn('ntfy.sh/cam', out)
        self.assertIn('Login lockout: 10.0.0.5', out)
        self.assertNotIn('image', out)
        self.assertFalse((self.t / 'snap.out').exists(), 'no picture for a security event')
        out2 = self.run_notify('NOTIFY_SECURITY=1\n', msg='second alert at once')   # the 15 s cooldown does not hide it
        self.assertEqual(out2.count('second alert at once') >= 1, True)
        self.assertNotIn(SECRET, out + out2)


class Wiring(unittest.TestCase):
    def text(self, p):
        return (ROOT / p).read_text(encoding='utf-8')

    def test_default_off_everywhere(self):
        self.assertRegex(self.text('config/notify.conf.dist'), r'(?m)^NOTIFY_SECURITY=0$')
        self.assertRegex(self.text('scripts/notify.sh'), r'(?m)^NOTIFY_SECURITY=0$')
        self.assertIn('_ev_sec=0', self.text('scripts/action.d/events.sh'))

    def test_settings_card_and_exchange_and_transaction(self):
        h = self.text('www/settings.html')
        self.assertIn('id="notify_security" name="notify_security" type="checkbox"', h)
        self.assertIn("put('notify_security', n.security)", h)
        self.assertIn('NOTIFY_SECURITY";"bool";"general";.notify.security', self.text('www/cgi-bin/config_exchange.cgi'))
        self.assertIn('tc_check_flat "$_tc_file" NOTIFY_SECURITY bool', self.text('scripts/config-transaction.sh'))
        ev = self.text('scripts/action.d/events.sh')
        self.assertIn('rewrite_config "$N" NOTIFY_SECURITY "$_sec"', ev)
        self.assertIn('"clip_min_s":%s,"security":%s}', ev)
        self.assertIn('job add security-alert', ev)
        self.assertIn('job del security-alert', ev)
        self.assertIn('NOTIFY_SECURITY 0', self.text('v3/autorun-linux66.sh'))

    def test_cgi_paths_call_the_alert_with_a_name_only(self):
        s = self.text('scripts/action.d/system.sh')
        kinds = re.findall(r'security-alert\.sh\}" change (\w+) </dev/null', s)
        self.assertEqual(sorted(kinds), ['api_token_create', 'api_token_revoke', 'password', 'update_policy'])
        self.assertEqual(len(re.findall(r'env -i PATH="\$PATH" sh "\$\{TC100_SECURITY_ALERT', s)), 4)
        self.assertIn('[ "$_sec_old" = "$_sec_req" ] || env -i', s)
        for m in re.finditer(r'security-alert\.sh\}" change [^\n]*', s):
            self.assertNotRegex(m.group(0), r'\$(password|F_|_at_new|_sec_req)')

    def test_background_hook_inherits_no_form_value(self):
        s = self.text('scripts/action.d/system.sh')
        m = re.search(r'(env -i PATH="\$PATH" sh "\$\{TC100_SECURITY_ALERT:-[^}]*\}" change password </dev/null >/dev/null 2>&1 &)', s)
        stub = Path(tempfile.mkdtemp())
        try:
            (stub / 'sa.sh').write_text('#!/bin/sh\nenv > %s/env.out\necho "$@" > %s/args.out\n' % (stub, stub), newline='\n')
            (stub / 'sa.sh').chmod(0o755)
            env = dict(os.environ, F_password=SECRET, password=SECRET, F_allpassword=SECRET, TC100_SECURITY_ALERT=str(stub / 'sa.sh'))
            subprocess.run(['sh', '-c', m.group(1) + '\nwait'], env=env, check=True, timeout=30)
            import time
            for _ in range(50):
                if (stub / 'args.out').exists():
                    break
                time.sleep(0.1)
            got = (stub / 'env.out').read_text() + (stub / 'args.out').read_text()
            self.assertNotIn(SECRET, got)
            self.assertNotIn('F_password', got)
            self.assertEqual((stub / 'args.out').read_text().strip(), 'change password')
        finally:
            shutil.rmtree(stub, ignore_errors=True)

    def test_overflow_lines_in_both_fronts(self):
        self.assertIn('login failures from many addresses, new addresses refused for 60 s', self.text('src/httpfront/httpfront.c'))
        self.assertIn('login failures from many addresses, new addresses refused for %d s', self.text('src/httpsd/tc100_httpsd.c'))

    def test_fronts_write_the_address_in_the_lock_line(self):
        f = self.text('src/httpfront/httpfront.c')
        self.assertIn('"httpfront: login failures, "', f)
        self.assertIn('" locked out for 5 min\\n"', f)
        d = self.text('src/httpsd/tc100_httpsd.c')
        self.assertIn('LOG("login failures, %u.%u.%u.%u locked out for %d s"', d)
        # one line per lock, written where the lock is decided: no process is started by the fronts
        self.assertNotIn('execve', f.split('static void lock_note')[1].split('static int locked')[0])


if __name__ == '__main__':
    unittest.main()
