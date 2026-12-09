"""What the flash image (v3/build-stack.sh) leaves out must not be missed on the camera.

- bin/busybox (the 2.x uClibc busybox) is replaced in the image by a link to the system busybox of the 6.6
  initramfs: every applet the 3.0 scripts call through /mnt/bin/busybox or run_busybox must be in that busybox
  (tests/fixtures/busybox-6.6-applets.txt, from `busybox --list` of the CI initramfs; refresh it when the
  Buildroot busybox configuration changes).
- the build and development files left out of the image are not used by anything that runs on the camera.
- httpfront is freestanding (no C library) and small.
Run: python3 -m unittest tests.test_flash_image -v
"""
from pathlib import Path
import re
import shutil
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
APPLETS = set((ROOT / 'tests/fixtures/busybox-6.6-applets.txt').read_text(encoding="utf-8").split())
RUNTIME = ['scripts', 'controlscripts', 'www/cgi-bin', 'v3/linux66-sd', 'bin/setconf', 'v3/autorun-linux66.sh',
           'v3/install/install66.sh', 'v3/install/update66.sh', 'v3/install/inventory.sh', 'v3/install/hwcheck.sh',
           'v3/install/restore-stock.sh', 'v3/install/flash-lock.sh']


def runtime_files():
    skip = set(excluded())
    for p in RUNTIME:
        q = ROOT / p
        files = [q] if q.is_file() else sorted(f for f in q.rglob('*') if f.is_file() and not f.name.endswith('.gz'))
        for f in files:
            if '__pycache__' in f.parts or f.suffix == '.pyc':
                continue
            if f.relative_to(ROOT).as_posix() in skip:
                continue
            try:
                yield f, f.read_text(encoding='utf-8', errors='replace')
            except OSError:
                pass


def excluded():
    src = (ROOT / 'v3/build-stack.sh').read_text(encoding="utf-8")
    cmd = src[src.index('mksquashfs "$T" "$OUT/stack.sqfs"'):src.index('n=$(wc -c < "$OUT/stack.sqfs")')]
    return re.split(r'\s-e\s', cmd.replace('\\\n', ' '), maxsplit=1)[1].split()


class FlashImage(unittest.TestCase):
    def test_busybox_link_has_the_applets(self):
        calls = set()
        for f, text in runtime_files():
            code = '\n'.join(l for l in text.splitlines() if not l.lstrip().startswith('#'))     # not the comments
            for m in re.finditer(r'(?:/bin/busybox|/mnt/bin/busybox|run_busybox)\s+([a-z][a-z0-9_.-]*)', code):
                calls.add(m.group(1))
        calls -= {'return', 'then', 'else', 'fi', 'do', 'done', 'esac'}
        self.assertTrue(calls)
        self.assertEqual(sorted(c for c in calls if c not in APPLETS), [])

    def test_slimmed_applets_are_not_called(self):
        """v3/buildroot/board/tc100/busybox.fragment switches applets off; none of them may be called by the V3
        scripts, CGIs, init and install scripts (command position: line start, after ; & | { ` $( or busybox)."""
        frag = (ROOT / 'v3/buildroot/board/tc100/busybox.fragment').read_text(encoding="utf-8")
        off = {m.group(1).lower() for m in re.finditer(r'^# CONFIG_([A-Z0-9_]+) is not set$', frag, re.M)
               if not m.group(1).startswith('FEATURE_')}
        off = {a for a in off if a not in APPLETS}
        self.assertGreater(len(off), 50)
        # the applet list in the fixture is the list after slimming: nothing switched off may still be in it
        self.assertEqual(sorted(a for a in off if a in APPLETS), [])
        files = list(runtime_files()) + [(ROOT / 'v3/S39tc100-linux66', (ROOT / 'v3/S39tc100-linux66').read_text(encoding="utf-8"))]
        bad = []
        for f, text in files:
            for n, line in enumerate(text.splitlines(), 1):
                if line.lstrip().startswith('#'):
                    continue
                line = re.sub(r'"[^"]*"|\x27[^\x27]*\x27', '""', line)	# words inside quotes are text, not commands
                for a in off:
                    if re.search(r'(?:^|[;&|`{]|\$\()\s*(?:/mnt/bin/busybox\s+|run_busybox\s+|busybox\s+)?' + re.escape(a) + r'(?=\s|$|;)', line):
                        bad.append((a, str(f.relative_to(ROOT)), n))
        self.assertEqual(bad, [])

    def test_image_links_busybox(self):
        src = (ROOT / 'v3/build-stack.sh').read_text(encoding="utf-8")
        self.assertIn('-p "bin/busybox s 777 0 0 /bin/busybox"', src)
        self.assertIn('bin/busybox', excluded())

    def test_left_out_files_are_not_used_on_the_camera(self):
        for name in excluded():
            if name in (
                'bin/busybox', 'ext/bin/mksquashfs', 'ext/lib/liblzma.so.5',
                'ext/bin/hostapd', 'ext/bin/alsa', 'ext/lib/libasound.so.2', 'ext/share/alsa', 'ext/lib/libz.so.1',
                'v3/install/update-keys/README.txt',
            ):
                continue
            base = Path(name).name
            for f, text in runtime_files():
                if f.name == base:
                    continue
                code = '\n'.join(l for l in text.splitlines() if not l.lstrip().startswith('#'))
                self.assertNotIn(base, code, (name, str(f.relative_to(ROOT))))

    def test_mksquashfs_library_left_out_with_it(self):
        """liblzma is in ext/lib only for mksquashfs (install, from the card): the flash image drops both (3.2.3)"""
        exc = set(excluded())
        self.assertIn('ext/bin/mksquashfs', exc)
        self.assertIn('ext/lib/liblzma.so.5', exc)

    def test_host_and_dev_files_excluded_from_stack_and_sd_zip(self):
        exc = set(excluded())
        for rel in (
            'scripts/sbom.py', 'scripts/cve-report.py', 'scripts/cve-report.sh', 'scripts/lts-watch.py',
            'scripts/sign_update.py', 'scripts/sign-release.sh', 'v3/install/update-keys/README.txt',
        ):
            self.assertIn(rel, exc)
        rel_sh = (ROOT / 'v3/build-release.sh').read_text(encoding="utf-8")
        for rel in (
            '$C/scripts/build-kernel-docker.sh', '$C/scripts/flash_budget.py', '$C/scripts/generate_sounds.py',
            '$C/scripts/pcm2alaw.py', '$C/scripts/sbom.py', '$C/scripts/cve-report.py', '$C/scripts/cve-report.sh', '$C/scripts/lts-watch.py',
            '$C/scripts/sign_update.py', '$C/scripts/sign-release.sh', '$C/v3/install/envtool.c', '$C/v3/install/RELEASE-NOTES.md',
            '$C/v3/install/README-SD.txt', '$C/v3/install/LISEZ-MOI.txt', '$C/v3/install/LISEZ-MOI-INVENTAIRE.txt',
            '$C/v3/install/stock-hook.sh', '$C/v3/install/wifi.txt.dist', '$C/v3/install/known-stock.txt',
            '$C/v3/install/update-keys/README.txt', '$C/sounds/test-1k-m6.pcm', '$C/www/css/ui.css',
        ):
            self.assertIn(rel, rel_sh)
        for keep in ('$C/bin/busybox', '$C/ext/bin/mksquashfs', '$C/v3/install/anyka-wifi.awk'):
            self.assertNotIn(keep, rel_sh)

    def test_moved_programs_come_with_the_user_space(self):
        """What leaves the RAM initramfs for ext/ (initramfs-prune.txt, "3.0 (2026-10-30)") must be in the user space
        tree, and still be found by name (links in the initramfs, S50dropbear search path)."""
        prune = [l.strip() for l in (ROOT / 'v3/initramfs-prune.txt').read_text(encoding="utf-8").splitlines()
                 if l.strip() and not l.startswith('#')]
        stack = (ROOT / 'v3/build-stack.sh').read_text(encoding="utf-8")
        rootfs = (ROOT / 'v3/build-rootfs66.sh').read_text(encoding="utf-8")
        for b in ('usr/bin/aplay', 'usr/bin/arecord', 'usr/bin/amixer', 'usr/sbin/dropbear'):
            self.assertIn(b, prune)
            self.assertIn(b, stack)
        self.assertIn('usr/lib/libasound.so.2', prune)
        self.assertIn('usr/share/alsa', prune)
        self.assertIn('ext/share/alsa', stack)
        self.assertIn('for b in aplay arecord amixer; do ln -sf /mnt/ext/bin/$b usr/bin/$b; done', rootfs)
        self.assertIn('ln -sfn /mnt/ext/share/alsa usr/share/alsa', rootfs)
        self.assertIn('S50dropbear-linux66', rootfs)
        self.assertIn('/mnt/ext/lib', rootfs)       # musl search path baked in the initramfs
        # the initramfs boot needs wpa_supplicant and its libraries: they must stay
        for keep in ('usr/sbin/wpa_supplicant', 'usr/lib/libnl-3.so.200', 'usr/lib/libnl-genl-3.so.200', 'bin/busybox', 'lib/libc.so'):
            self.assertNotIn(keep, prune)
        # nobody calls the moved programs by their old absolute path
        for f, text in runtime_files():
            for old in ('/usr/bin/aplay', '/usr/bin/arecord', '/usr/bin/amixer', '/usr/sbin/dropbear', '/usr/share/alsa'):
                self.assertNotIn(old, text, (old, str(f.relative_to(ROOT))))

    def test_dropbear_start_script(self):
        s = (ROOT / 'v3/S50dropbear-linux66').read_text(encoding="utf-8")
        self.assertIn('/mnt/ext/bin/dropbear', s)
        self.assertIn('/mnt/sd/ext/bin/dropbear', s)    # SD mode: the card is at /mnt/sd before autorun mounts /mnt
        self.assertIn('--exec $DB', s)
        sh = shutil.which('busybox')
        cmd = [sh, 'ash', '-n', str(ROOT / 'v3/S50dropbear-linux66')] if sh else (['sh', '-n', str(ROOT / 'v3/S50dropbear-linux66')])
        self.assertEqual(subprocess.run(cmd, capture_output=True).returncode, 0)

    def test_httpfront_is_freestanding(self):
        src = (ROOT / 'src/httpfront/httpfront.c').read_text(encoding="utf-8")
        self.assertNotIn('#include <', src)                             # no C library header
        self.assertEqual(re.findall(r'#include "([^"]+)"', src), ['../ssp-freestanding.h', 'md5crypt.h', 'sha256.h', 'bearer.h', 'openpaths.h', 'status.h', 'dash.h', 'poll.h'])   # its own, freestanding too
        for h in ('md5crypt.h', 'sha256.h', 'bearer.h', 'openpaths.h', 'status.h', 'dash.h', 'poll.h', '../ssp-freestanding.h'):
            self.assertNotIn('#include <', (ROOT / 'src/httpfront' / h).read_text(encoding="utf-8"))
        b = ROOT / 'src/httpfront/httpfront'
        if b.exists():
            self.assertLess(b.stat().st_size, 30720)       # item 55: 21 KB with the native status line, 25 KB with dash.cgi too (+1.8 KB xz), 29 KB with poll.h (daynight, hw_state)
            out = subprocess.run(['file', str(b)], capture_output=True, text=True).stdout
            self.assertIn('statically linked', out)


if __name__ == '__main__':
    unittest.main()
