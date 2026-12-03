"""[install-lock] AU-06 and AU-11 (audit of 2026-12-03).

AU-06: the SD install (v3/install/install66.sh) and the restore to stock (v3/install/restore-stock.sh) hold the
flash-write lock of the web update (/tmp/update66.running, a directory with pid and ts: v3/install/flash-lock.sh), which
the web restart / shutdown, the reset button and the scheduled-reboot cron line honour (scripts/update-locked.sh); the
lock is released on every exit (EXIT trap, INT / TERM); both stop the same services as update66.sh before the first
write (housekeeper, web-guard included). What is written, the offsets, the backups and the order of the writes do not
change.
AU-11: scripts/sd-format.sh refuses a card that holds the copy of the original flash (tc100-3/backup/ not empty,
flash-stock.bin) or that is not mounted, with a stub mkfs.fat.
Run: python3 -m unittest tests.test_install_lock -v
"""
import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SHELL = ['busybox', 'ash'] if shutil.which('busybox') else ['sh']
LIB = (ROOT / 'v3/install/flash-lock.sh').as_posix()
LOCKED = ROOT / 'scripts/update-locked.sh'


def text(rel):
    return (ROOT / rel).read_text(encoding='utf-8')


class Tmp(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        (self.d / 'bin').mkdir()
        self.lock = self.d / 'update66.running'
        (self.d / 'up').write_text('1000.42 5.00\n')
        self.env = dict(os.environ, UPDATE_LOCK=self.lock.as_posix(), FLASH_LOCK_SH=LOCKED.as_posix(),
                        UPDATE_LOCK_UPTIME=(self.d / 'up').as_posix(),
                        PATH=(self.d / 'bin').as_posix() + os.pathsep + os.environ['PATH'])

    def stub(self, name, body):
        f = self.d / 'bin' / name
        f.write_bytes(('#!/bin/sh\n' + body).encode())
        f.chmod(0o755)

    def sh(self, code, **kw):
        return subprocess.run(SHELL + ['-c', code], capture_output=True, text=True, env=self.env, timeout=30, **kw)

    def locked(self):
        """scripts/update-locked.sh, as the web reboot, the button and the cron line call it: 0 = a live write"""
        return subprocess.run(SHELL + [LOCKED.as_posix()], env=self.env, timeout=10).returncode


class FlashLock(Tmp):
    def test_take_writes_pid_and_ts_and_update_locked_honours_it(self):
        # a run that holds the lock: while it lives, update-locked.sh says "live"; once it ends the lock is gone
        p = subprocess.Popen(SHELL + ['-c', '. "%s"; flash_lock_take || exit 9; trap flash_lock_release EXIT; '
                                      'echo $$ > "%s/me"; sleep 3' % (LIB, self.d.as_posix())],
                             env=self.env)
        try:
            for _ in range(100):
                if (self.lock / 'ts').exists() and (self.d / 'me').exists():
                    break
                time.sleep(0.05)
            self.assertTrue(self.lock.is_dir())
            self.assertEqual((self.lock / 'pid').read_text().strip(), (self.d / 'me').read_text().strip())
            self.assertEqual((self.lock / 'ts').read_text().strip(), '1000')
            self.assertEqual(self.locked(), 0)
            # a second install / restore at the same time is refused, the lock stays the first one's
            r = self.sh('. "%s"; flash_lock_take && echo TAKEN || echo BUSY; flash_lock_release' % LIB)
            self.assertIn('BUSY', r.stdout)
            self.assertTrue(self.lock.is_dir())
        finally:
            self.assertEqual(p.wait(10), 0)
        self.assertFalse(self.lock.exists())
        self.assertEqual(self.locked(), 1)

    def test_stale_lock_is_taken_over_live_one_is_not(self):
        self.lock.mkdir()
        (self.lock / 'pid').write_text('999999\n')       # dead run
        (self.lock / 'ts').write_text('990\n')
        r = self.sh('. "%s"; flash_lock_take && echo TAKEN $$' % LIB)
        self.assertIn('TAKEN', r.stdout)
        self.assertEqual((self.lock / 'pid').read_text().strip(), r.stdout.split()[1])
        shutil.rmtree(self.lock)
        # a lock just made by update.cgi (no pid, no ts yet) is live
        self.lock.mkdir()
        r = self.sh('. "%s"; flash_lock_take && echo TAKEN || echo BUSY' % LIB)
        self.assertIn('BUSY', r.stdout)
        # without update-locked.sh a lock always counts
        (self.lock / 'pid').write_text('999999\n')
        r = self.sh('. "%s"; FLASH_LOCK_SH=/nonexistent; flash_lock_take && echo TAKEN || echo BUSY' % LIB)
        self.assertIn('BUSY', r.stdout)

    def test_release_only_removes_its_own_lock(self):
        # taken, then removed as stale and taken by another run (update.cgi): our release leaves theirs alone
        r = self.sh('. "%s"; flash_lock_take; echo 1 > "$FLASH_LOCK/pid"; flash_lock_touch; flash_lock_release; '
                    'echo done' % LIB)
        self.assertIn('done', r.stdout)
        self.assertTrue(self.lock.is_dir())
        self.assertEqual((self.lock / 'pid').read_text().strip(), '1')

    def test_touch_renews_the_ts(self):
        r = self.sh('. "%s"; flash_lock_take; echo "2000.9 1" > "$UPDATE_LOCK_UPTIME"; flash_lock_touch; '
                    'cat "$FLASH_LOCK/ts"; flash_lock_release' % LIB)
        self.assertEqual(r.stdout.strip(), '2000')

    def test_every_exit_path_releases(self):
        for tail in ('exit 1', 'false', 'kill -TERM $$; sleep 1', 'kill -INT $$; sleep 1', 'true'):
            r = self.sh('set -e; . "%s"; flash_lock_take; trap flash_lock_release EXIT; trap "exit 1" INT TERM; '
                        '[ -d "$FLASH_LOCK" ] && echo HELD; %s' % (LIB, tail))
            self.assertIn('HELD', r.stdout, tail)
            self.assertFalse(self.lock.exists(), tail)

    def test_the_web_reboot_refuses_while_held(self):
        """scripts/action.d/system.sh reboot, with the lock held by a running install (its own copy of the guard)"""
        s = text('scripts/action.d/system.sh')
        guard = [x.strip() for x in s.splitlines() if 'sh /mnt/scripts/update-locked.sh; }; then' in x][0]
        guard = guard.replace('/tmp/update66.running', self.lock.as_posix()).replace('/mnt/scripts/update-locked.sh',
                                                                                     LOCKED.as_posix())
        code = '. "%s"; flash_lock_take; %s echo REFUSED; else echo REBOOT; fi; flash_lock_release; %s echo REFUSED; ' \
               'else echo REBOOT; fi' % (LIB, guard, guard)
        self.assertEqual(self.sh(code).stdout.split(), ['REFUSED', 'REBOOT'])


def block(s, start, end):
    i = s.index(start)
    return s[i:s.index(end, i)]


def stub_functions(log, guard_pid=None):
    """the commands the stops call, as shell functions: the busybox-static ash of Debian runs its own applets (ps,
    killall, pidof, sleep, sync) before the PATH, so stand-in programs in the PATH would not be used"""
    ps = 'echo "  PID USER TIME COMMAND"'
    if guard_pid:
        ps += '; echo "%d root 0:00 /bin/sh /mnt/scripts/web-guard.sh run"' % guard_pid
    f = 'ps() { %s; }\npidof() { [ "$1" = crond ] && echo 4242; return 0; }\n' % ps
    for n in ('killall', 'sleep', 'sync', 'crond'):
        f += '%s() { echo "%s $*" >> "%s"; }\n' % (n, n, log.as_posix())
    return f


class Install66(Tmp):
    """the lock and the stops of install66.sh, run from its own text with stubs (busybox ash)"""

    def test_lock_before_any_build_stop_or_write(self):
        s = text('v3/install/install66.sh')
        self.assertIn('. "${INSTALL66_LIB:-$V/install}/flash-lock.sh"', s)
        take = s.index('flash_lock_take ||')
        self.assertLess(s.index('r=$(check) || fail'), take)
        for later in ('mksquashfs "$W/root"', 'housekeeper.sh stop', 'killall crond', 'BK="-b $K/backup"',
                      'w vendor "$K/vendor.sqfs"'):
            self.assertLess(take, s.index(later), later)
        self.assertLess(take, s.index('trap flash_lock_release EXIT'))
        self.assertLess(s.index('trap flash_lock_release EXIT'), s.index('mksquashfs "$W/root"'))
        # the check mode never takes it (flashinstall.cgi and wizard.cgi call it for the status)
        self.assertLess(s.index('check) check; exit $? ;;'), take)
        # restore_guards (the EXIT trap from the stops on) releases it too
        fn = block(s, 'restore_guards() {', '\n}\n')
        self.assertIn('flash_lock_release', fn)
        self.assertIn('trap restore_guards EXIT', s)
        # what is written and in which order: unchanged
        order = ['w vendor "$K/vendor.sqfs"', 'w stack "$K/stack.sqfs"', 'w kernel "$C/tc100test/c66.img"',
                 'w initrd "$C/tc100test/c66rd.gz"']
        pos = [s.index(o) for o in order]
        self.assertEqual(pos, sorted(pos))
        self.assertIn('FLASHW_ALLOW="vendor stack kernel initrd" sh $FLASHW -m "$_wm" $BK "$1" "$2"', s)
        self.assertLess(s.index('flash_lock_touch'), s.index('say "writing $1'))

    def test_same_stop_list_as_update66(self):
        s = text('v3/install/install66.sh')
        u = text('v3/install/update66.sh')
        stops = s[s.index('# stop what reads the card'):s.index('say "free memory before writing')]
        for line in ('sh /mnt/scripts/housekeeper.sh stop >/dev/null 2>&1',
                     "for p in $(ps 2>/dev/null | awk '/web-guard\\.sh run/ && !/awk/ { print $1 }'); do kill \"$p\" 2>/dev/null; done",
                     'for s in recording motion-detection auto-night-detection; do sh /mnt/controlscripts/$s halt >/dev/null 2>&1; done',
                     'for s in rtsp-h26x mqtt-bridge onvif; do sh /mnt/controlscripts/$s stop >/dev/null 2>&1; done',
                     'killall tc100_rtsp tc100-onvifd 2>/dev/null', 'killall crond 2>/dev/null',
                     'sh /mnt/controlscripts/button-actions stop >/dev/null 2>&1'):
            self.assertIn(line, stops, line)
            self.assertIn(line, u, line)

    def test_run_holds_the_lock_stops_web_guard_and_releases_on_failure(self):
        s = text('v3/install/install66.sh')
        take = block(s, '# AU-06: the flash-write lock', "trap 'exit 1' INT TERM\n") + "trap 'exit 1' INT TERM\n"
        stops = block(s, '# stop what reads the card', 'say "free memory before writing')
        guard = subprocess.Popen(['sleep', '30'])
        self.addCleanup(guard.kill)
        log = self.d / 'log'
        code = (stub_functions(log, guard.pid) + '. "%s"\nsay() { :; }\nfail() { echo "FAILED: $*"; exit 1; }\n' % LIB + take + stops +
                '[ -d "$FLASH_LOCK" ] && [ "$(cat "$FLASH_LOCK/pid")" = $$ ] && echo HELD\n'
                'fail "writing stack"\n')
        r = self.sh(code)
        self.assertIn('HELD', r.stdout, r.stderr)
        self.assertIn('FAILED: writing stack', r.stdout)
        self.assertFalse(self.lock.exists())                       # released by restore_guards (EXIT)
        guard.wait(5)                                               # web-guard was killed
        lg = log.read_text()
        self.assertIn('killall crond', lg)
        self.assertIn('crond -c /mnt/config/cron/crontabs', lg)     # a failed run puts crond back
        # a run that finds the lock live writes nothing and leaves it
        self.lock.mkdir()
        r = self.sh(code)
        self.assertIn('FAILED: another flash write is under way', r.stdout)
        self.assertNotIn('HELD', r.stdout)
        self.assertTrue(self.lock.is_dir())


class RestoreStock(Tmp):
    def test_lock_and_stops_after_the_checks_before_the_writes(self):
        s = text('v3/install/restore-stock.sh')
        check_exit = s.index('[ -n "$CHECK" ] && {')
        take = s.index('flash_lock_take ||')
        self.assertLess(check_exit, s.index('. "${RESTORE_STOCK_LIB:-/mnt/v3/install}/flash-lock.sh"'))
        self.assertLess(check_exit, take)
        first_write = s.index('FLASHW_ALLOW="kernel initrd stack vendor" sh $FLASHW')
        for o in ('trap restore_guards EXIT', 'housekeeper.sh stop', 'web-guard\\.sh run',
                  'for s in recording motion-detection auto-night-detection; do sh /mnt/controlscripts/$s halt',
                  'for s in rtsp-h26x mqtt-bridge onvif; do sh /mnt/controlscripts/$s stop', 'killall crond',
                  'controlscripts/button-actions stop', 'button-watch\\.sh'):
            self.assertLess(take, s.index(o), o)
            self.assertLess(s.index(o), first_write, o)
        # what is written, from where and in which order: unchanged
        for cut in ('cut_part kernel 0x39000 0x200000', 'cut_part initrd 0x23b000 0x200000',
                    'cut_part stack 0x43b000 0x2b3000', 'cut_part vendor 0x6ee000 0x100000',
                    'for p in kernel stack vendor initrd; do', 'for p in cfga cfgb; do sh $FLASHW "$p" "$W/blank.bin"'):
            self.assertIn(cut, s)
        self.assertLess(s.index('for p in kernel stack vendor initrd; do'), s.index('for p in cfga cfgb; do'))

    def test_run_holds_the_lock_and_every_exit_puts_the_guards_back(self):
        s = text('v3/install/restore-stock.sh')
        body = block(s, 'flash_lock_take ||', 'mkdir -p "$W"')
        log = self.d / 'log'
        pre = stub_functions(log) + '. "%s"\nfail() { echo "restore-stock: $*"; exit 1; }\n' % LIB
        for tail, rc in (('echo Done; exit 0', 0), ('fail "writing stack failed"', 1), ('kill -TERM $$; :', 1)):
            if log.exists():
                log.unlink()
            r = self.sh(pre + body + '[ -d "$FLASH_LOCK" ] && echo HELD\n' + tail + '\n')
            self.assertIn('HELD', r.stdout, (tail, r.stderr))
            self.assertEqual(r.returncode, rc, tail)
            self.assertFalse(self.lock.exists(), tail)
            lg = log.read_text()
            self.assertIn('killall crond', lg)
            self.assertIn('crond -c /mnt/config/cron/crontabs', lg, tail)
        self.lock.mkdir()
        r = self.sh(pre + body + 'echo HELD\n')
        self.assertIn('restore-stock: another flash write is under way', r.stdout)
        self.assertNotIn('HELD', r.stdout)
        self.assertTrue(self.lock.is_dir())


class SdFormat(unittest.TestCase):
    """AU-11: scripts/sd-format.sh with a stub mkfs.fat, the card as a directory and a /proc/mounts of our own"""

    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        self.card = self.d / 'sd'
        self.card.mkdir()
        (self.d / 'bin').mkdir()
        self.mkfs_log = self.d / 'mkfs.log'
        self.stub('mkfs.fat', 'echo "$*" >> "%s"\n' % self.mkfs_log.as_posix())
        for n in ('umount', 'mount', 'sleep'):
            self.stub(n, 'exit 0\n')
        (self.d / 'storage').write_text('flash\n')
        self.mounts(True)
        self.env = dict(os.environ, SD_FORMAT_MNT=self.card.as_posix(), SD_FORMAT_DEV='/dev/mmcblk0p1',
                        SD_FORMAT_PROC_MOUNTS=(self.d / 'mounts').as_posix(),
                        SD_FORMAT_REC_STORAGE=(self.d / 'no-rec-storage').as_posix(),
                        TC100_STORAGE_FILE=(self.d / 'storage').as_posix(),
                        PATH=(self.d / 'bin').as_posix() + os.pathsep + os.environ['PATH'])

    def stub(self, name, body):
        f = self.d / 'bin' / name
        f.write_bytes(('#!/bin/sh\n' + body).encode())
        f.chmod(0o755)

    def mounts(self, card, fs='vfat'):
        lines = ['/dev/root / squashfs ro 0 0']
        lines.append(('/dev/mmcblk0p1 %s %s rw,noatime 0 0' if card else 'tmpfs %s %s rw,size=16k 0 0')
                     % (self.card.as_posix(), fs if card else 'tmpfs'))
        (self.d / 'mounts').write_text('\n'.join(lines) + '\n')

    def run_fmt(self):
        r = subprocess.run(SHELL + [str(ROOT / 'scripts/sd-format.sh'), 'format'], capture_output=True, text=True,
                           env=self.env, timeout=20)
        res = json.loads(r.stdout.strip().splitlines()[-1])
        return res, self.mkfs_log.exists()

    def test_plain_mounted_card_is_formatted(self):
        (self.card / 'DCIM').mkdir()
        res, mkfs = self.run_fmt()
        self.assertTrue(res['ok'], res)
        self.assertTrue(mkfs)
        self.assertEqual(self.mkfs_log.read_text().split(), ['-F', '32', '-s', '64', '-n', 'TC100_SD', '/dev/mmcblk0p1'])

    def test_exfat_card_is_mounted_too(self):
        self.mounts(True, 'exfat')
        res, mkfs = self.run_fmt()
        self.assertTrue(res['ok'], res)

    def test_card_with_only_the_backup_is_refused(self):
        (self.card / 'tc100-3' / 'backup').mkdir(parents=True)
        (self.card / 'tc100-3' / 'backup' / 'flash-stock.bin').write_bytes(b'\xff' * 16)
        res, mkfs = self.run_fmt()
        self.assertFalse(res['ok'])
        self.assertFalse(mkfs)
        self.assertIn('tc100-3/backup', res['error'])
        self.assertIn('only way back', res['error'])

    def test_partition_backups_alone_are_refused(self):
        (self.card / 'tc100-3' / 'backup').mkdir(parents=True)
        (self.card / 'tc100-3' / 'backup' / 'stack-20261203.bin').write_bytes(b'x')
        res, mkfs = self.run_fmt()
        self.assertFalse(res['ok'])
        self.assertFalse(mkfs)

    def test_empty_backup_folder_does_not_block(self):
        (self.card / 'tc100-3' / 'backup').mkdir(parents=True)
        res, mkfs = self.run_fmt()
        self.assertTrue(res['ok'], res)
        self.assertTrue(mkfs)

    def test_flash_stock_at_the_root_is_refused(self):
        (self.card / 'flash-stock.bin').write_bytes(b'x')
        res, mkfs = self.run_fmt()
        self.assertFalse(res['ok'])
        self.assertFalse(mkfs)
        self.assertIn('flash-stock.bin', res['error'])

    def test_boot_files_are_still_refused(self):
        (self.card / 'wifitest').mkdir()
        res, mkfs = self.run_fmt()
        self.assertFalse(res['ok'])
        self.assertFalse(mkfs)
        self.assertIn('wifitest', res['error'])

    def test_card_not_mounted_is_refused(self):
        # rec-storage.sh leaves a small tmpfs on /mnt/sd when the card is ejected: the backup on the card is invisible
        self.mounts(False)
        res, mkfs = self.run_fmt()
        self.assertFalse(res['ok'])
        self.assertFalse(mkfs)
        self.assertIn('not mounted', res['error'])
        (self.d / 'mounts').write_text('/dev/root / squashfs ro 0 0\n')      # nothing at all on /mnt/sd
        res, mkfs = self.run_fmt()
        self.assertFalse(res['ok'])
        self.assertFalse(mkfs)

    def test_running_from_the_card_is_refused(self):
        if os.path.exists('/tmp/flashmode'):
            self.skipTest('/tmp/flashmode exists on this host')
        (self.d / 'storage').write_text('sd\n')
        res, mkfs = self.run_fmt()
        self.assertFalse(res['ok'])
        self.assertFalse(mkfs)
        self.assertIn('running from this SD card', res['error'])

    def test_web_action_passes_the_refusal_through(self):
        # Settings -> SD card -> Format shows d.error of action.cgi?cmd=sd_card_format, which prints the script's JSON
        st = text('scripts/action.d/storage.sh')
        body = st[st.index('    sd_card_format)'):st.index(';;', st.index('    sd_card_format)'))]
        self.assertIn('/mnt/scripts/sd-format.sh format', body)
        self.assertIn('printf \'%s\\n\' "$_fmt_res"', body)
        self.assertIn("d.error || 'Formatting failed'", text('www/settings.html'))


if __name__ == '__main__':
    unittest.main()
