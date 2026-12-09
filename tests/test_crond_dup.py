"""[crond-dup] one crond for the camera's crontab folder (rc7 trial 2026-12-09): a crond started as "busybox crond" has
the process name busybox, so pidof/killall crond missed it. The Settings save restarted crond on top of it (every job
then ran twice, a scheduled reboot included) and the flash scripts did not stop it during a flash write. Both now find
it by its command line; restart_crond_if_enabled starts the applet by name. Run in busybox ash when installed.
"""
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SH = ['busybox', 'ash'] if shutil.which('busybox') else ['/bin/sh']
PS = ('  PID USER       VSZ STAT COMMAND\n'
      ' 3689 root     1480 S    /bin/busybox crond -c /mnt/config/cron/crontabs\n'
      ' 3783 root     1480 S    crond -c /mnt/config/cron/crontabs\n'
      '  900 root     1200 S    sh /mnt/scripts/other.sh\n')


def fn(text, name):
    i = text.index('%s() {' % name)
    return text[i:text.index('\n}\n', i) + 3]


class Crond(unittest.TestCase):
    def run_sh(self, script, extra_env=None):
        d = Path(tempfile.mkdtemp())
        try:
            log = d / 'log'
            stubs = ('ps() { printf "%%s" "$PS_OUT"; }\nkillall() { echo "killall $*" >> %s; }\n'
                     'kill() { echo "kill $*" >> %s; }\ncrond() { echo "crond $*" >> %s; }\n' % (log, log, log))
            env = dict(os.environ, PS_OUT=PS)
            env.update(extra_env or {})
            r = subprocess.run(SH + ['-c', stubs + script], capture_output=True, text=True, env=env, timeout=30)
            self.assertEqual(r.returncode, 0, r.stderr)
            return log.read_text().splitlines() if log.exists() else []
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_settings_restart_stops_every_crond_then_starts_one_by_name(self):
        a = (ROOT / 'www/cgi-bin/action.cgi').read_text()
        log = self.run_sh(fn(a, 'cron_busybox_bin') + fn(a, 'restart_crond_if_enabled') + 'restart_crond_if_enabled 1\n')
        self.assertEqual(log, ['killall crond', 'kill 3689', 'kill 3783', 'crond -c /mnt/config/cron/crontabs'])
        self.assertEqual(self.run_sh(fn(a, 'cron_busybox_bin') + fn(a, 'restart_crond_if_enabled') + 'restart_crond_if_enabled 0\n'), [])

    def test_flash_scripts_see_and_stop_a_busybox_crond(self):
        for f in ('v3/install/update66.sh', 'v3/install/install66.sh', 'v3/install/restore-stock.sh'):
            s = (ROOT / f).read_text()
            line = re.search(r'^CROND_WAS=.*$', s, re.M).group(0)
            self.assertNotIn('pidof', line, f)
            log = self.run_sh(line + '\necho "was=$CROND_WAS" >> "${LOGF:-/dev/null}"\nkillall crond 2>/dev/null\n'
                              'for _cp in $CROND_WAS; do kill "$_cp" 2>/dev/null; done\n')
            self.assertEqual(log, ['killall crond', 'kill 3689', 'kill 3783'], f)
            self.assertIn('killall crond 2>/dev/null\nfor _cp in $CROND_WAS; do kill "$_cp" 2>/dev/null; done', s, f)


    def test_schedules_starts_crond_only_when_none_runs(self):
        """DEV only (P36-02): scripts/schedules.sh sched_crond"""
        f = ROOT / 'scripts/schedules.sh'
        if not f.exists():
            self.skipTest('no schedules on this branch')
        s = f.read_text()
        i = s.index('sched_crond()\n{')
        body = s[i:s.index('\n}\n', i) + 3] + 'mkdir() { :; }\nsched_crond\n'
        self.assertEqual(self.run_sh(body), [])                                   # one runs (busybox crond): none more
        self.assertEqual(self.run_sh(body, {'PS_OUT': '  PID USER COMMAND\n'}), ['crond -c /mnt/config/cron/crontabs'])


    def test_boot_starts_no_second_crond(self):
        a = (ROOT / 'v3/autorun-linux66.sh').read_text()
        i = a.index('  # [crond-dup] schedules.sh apply above')
        block = a[i:a.index('\n  fi\n', i)] + '\n  fi\n'
        self.assertEqual(self.run_sh('_cron=1\n' + block), [])                            # one runs: none more
        self.assertEqual(self.run_sh('_cron=1\n' + block, {'PS_OUT': ''}), ['crond -c /mnt/config/cron/crontabs'])


if __name__ == '__main__':
    unittest.main()
