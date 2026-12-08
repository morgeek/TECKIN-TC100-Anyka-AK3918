"""HOSTNAME-SD (2026-12-08, IPCAM1, 3.5.0-rc4 from the card): in SD mode autorun-linux66.sh starts from /mnt/sd/v3 and
mounted the card at /mnt only at step 0b, so everything before it read an empty /mnt: config/hostname.conf gave nothing,
the host name fell back to "tc100" (and the DHCP request went out again with it), and the boot milestones, the Wi-Fi
country, WIFI_AMPDU_TX, VM_TUNE and the privilege hardening were skipped on the card. The mount now comes first."""
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
AUTORUN = (ROOT / 'v3/autorun-linux66.sh').read_text(encoding='utf-8')


def code_lines():
    return [(i, l) for i, l in enumerate(AUTORUN.splitlines()) if l.strip() and not l.lstrip().startswith('#')]


class CardFirst(unittest.TestCase):
    def test_the_card_is_mounted_before_any_read_of_mnt(self):
        lines = code_lines()
        mount = [i for i, l in lines if 'mount -t vfat -o rw,noatime /dev/mmcblk0p1 /mnt &&' in l]
        self.assertEqual(len(mount), 1, 'one SD-mode mount of the card at /mnt')
        first_read = min(i for i, l in lines if re.search(r'/mnt/(config|scripts|ext|v3)\b', l))
        self.assertLess(mount[0], first_read)

    def test_mount_conditions_unchanged(self):
        """flash mode (/tmp/flashmode) and a /mnt that is already the card are left alone, as before"""
        self.assertIn("if [ ! -f /tmp/flashmode ] && ! grep -q ' /mnt vfat ' /proc/mounts && [ -b /dev/mmcblk0p1 ]; then",
                      AUTORUN)
        self.assertEqual(AUTORUN.count('mount -t vfat -o rw,noatime /dev/mmcblk0p1 /mnt'), 2)   # /mnt, then /mnt/sd

    def test_host_name_still_read_from_the_settings(self):
        lines = [l for _, l in code_lines()]
        h = next(i for i, l in enumerate(lines) if '/mnt/config/hostname.conf' in l)
        self.assertIn('hostname "$H"', lines[h + 2])


if __name__ == '__main__':
    unittest.main()
