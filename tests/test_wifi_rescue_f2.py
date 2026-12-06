#!/usr/bin/env python3
"""Item F2 (implementer list): the rescue access point runs on wpa_supplicant (mode=2, built with CONFIG_AP) instead of
hostapd. hostapd is still used with WIFI_RESCUE_HOSTAPD=1 and when wpa_supplicant does not bring the access point up.
The script is sourced (its case does nothing when $0 is not its own name); wpa_supplicant, wpa_cli and hostapd are small
stub scripts; the network commands are shell functions."""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# dash: busybox ash would run its own applets (killall, ip, ifconfig, udhcpd) before the functions of the driver
SHELL = ['sh']

DRIVER = r'''. "$SCRIPT"
killall() { :; }
ip() { :; }
ifconfig() { echo "ifconfig $*" >> "$OUT/calls"; }
udhcpd() { :; }
sleep() { :; }
_wr_channel() { echo 11; }
wr_start_ap test
echo "rc=$?"
'''

# wpa_supplicant stub: records its arguments, writes the pid file of -P (the pid of a process that stays alive)
WPAS = r'''#!/bin/sh
echo "wpas $*" >> "$OUT/calls"
while [ $# -gt 0 ]; do case "$1" in -P) shift; P=$1 ;; -c) shift; C=$1 ;; esac; shift; done
cp "$C" "$OUT/wpa-ap.conf.seen"
sh -c 'exec sleep 30' >/dev/null 2>&1 &
echo $! > "$P"
'''
HOSTAPD = r'''#!/bin/sh
echo "hostapd $*" >> "$OUT/calls"
[ "$1" = -B ] && [ "$2" = -P ] || exit 1
sh -c 'exec sleep 30' >/dev/null 2>&1 &
echo $! > "$3"
'''


def wpa_cli(state):
    return '#!/bin/sh\necho "wpa_cli $*" >> "$OUT/calls"\nprintf \'%s\'\n' % state


AP_UP = 'bssid=02:00:00:00:00:01\\nfreq=2462\\nssid=TC100-ABCD\\nid=0\\nmode=AP\\nwpa_state=COMPLETED\\n'
AP_NOT_UP = 'wpa_state=DISCONNECTED\\n'


class RescueApTool(unittest.TestCase):
    def run_ap(self, cli_state, boot='', with_hostapd=True):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            run = d / 'run'; run.mkdir()
            (d / 'sys/wlan0').mkdir(parents=True)
            (d / 'sys/wlan0/address').write_text('aa:bb:cc:dd:ab:cd\n')
            (d / 'boot.conf').write_text('WIFI_RESCUE_PSK=secret-pass\nWIFI_COUNTRY=FR\n' + boot)
            for name, body in (('wpas', WPAS), ('wpa_cli', wpa_cli(cli_state)), ('hostapd', HOSTAPD)):
                (d / name).write_text(body)
                (d / name).chmod(0o755)
            (d / 'drv.sh').write_text(DRIVER)
            env = dict(os.environ, SCRIPT=str(ROOT / 'scripts/wifi-rescue.sh'), OUT=str(d), WR_RUN=str(run),
                       WR_BOOT_CONF=str(d / 'boot.conf'), WR_SYS_NET=str(d / 'sys'), WR_WPAS=str(d / 'wpas'),
                       WR_WPA_CLI=str(d / 'wpa_cli'), WR_AP_WAIT='2',
                       WR_HOSTAPD=str(d / 'hostapd') if with_hostapd else str(d / 'none'),
                       WR_WIFI_APPLY=str(d / 'none'), WR_PSK_FILE=str(d / 'psk'))
            r = subprocess.run(SHELL + [str(d / 'drv.sh')], capture_output=True, text=True, env=env, timeout=60)
            calls = (d / 'calls').read_text(encoding="utf-8") if (d / 'calls').exists() else ''
            conf = (d / 'wpa-ap.conf.seen').read_text(encoding="utf-8") if (d / 'wpa-ap.conf.seen').exists() else ''
            tool = (run / 'ap.tool').read_text(encoding="utf-8").strip() if (run / 'ap.tool').exists() else ''
            log = (run / 'log').read_text(encoding="utf-8") if (run / 'log').exists() else ''
            pid = (run / 'hostapd.pid').read_text(encoding="utf-8").strip() if (run / 'hostapd.pid').exists() else ''
            if pid:
                try:
                    os.kill(int(pid), 15)
                except OSError:
                    pass
            return r, calls, conf, tool, log

    def test_default_is_wpa_supplicant_in_ap_mode(self):
        r, calls, conf, tool, log = self.run_ap(AP_UP)
        self.assertIn('rc=0', r.stdout, r.stderr)
        self.assertEqual(tool, 'wpa_supplicant')
        self.assertNotIn('hostapd ', calls)
        self.assertRegex(calls, r'wpas -B -D nl80211 -i wlan0 -P \S+/hostapd.pid -c \S+/wpa-ap.conf')
        self.assertIn('wpa_cli -p ', calls)
        for line in ('\tmode=2\n', '\tfrequency=2462\n', '\tkey_mgmt=WPA-PSK\n', '\tproto=RSN\n', '\tpairwise=CCMP\n',
                     '\tgroup=CCMP\n', '\tpsk="secret-pass"\n', '\tssid="TC100-ABCD"\n', 'country=FR\n', 'max_num_sta=4\n'):
            self.assertIn(line, conf)
        self.assertIn('ifconfig wlan0 10.42.0.1 netmask 255.255.255.0 up', calls)
        self.assertIn('channel 11 with wpa_supplicant', log)

    def test_falls_back_to_hostapd_when_the_ap_does_not_come_up(self):
        r, calls, conf, tool, log = self.run_ap(AP_NOT_UP)
        self.assertIn('rc=0', r.stdout, r.stderr)
        self.assertEqual(tool, 'hostapd')
        self.assertIn('wpas ', calls)
        self.assertIn('hostapd -B -P', calls)
        self.assertIn('wpa_supplicant did not bring the access point up (state: DISCONNECTED)', log)

    def test_switch_uses_hostapd_only(self):
        r, calls, conf, tool, log = self.run_ap(AP_UP, boot='WIFI_RESCUE_HOSTAPD=1\n')
        self.assertIn('rc=0', r.stdout, r.stderr)
        self.assertEqual(tool, 'hostapd')
        self.assertNotIn('wpas ', calls)

    def test_no_access_point_at_all(self):
        r, calls, conf, tool, log = self.run_ap(AP_NOT_UP, with_hostapd=False)
        self.assertIn('rc=1', r.stdout)
        self.assertIn('the access point did not start', log)

    def test_the_psk_and_ssid_are_written_as_given(self):
        """printf %s: a backslash or a percent sign in the password stays as typed (a quote never comes through _wr_kv,
        and wpa_supplicant would read it anyway: it takes a quoted string up to its last quote)"""
        r, calls, conf, tool, log = self.run_ap(AP_UP, boot='WIFI_RESCUE_PSK=a\\b%sxyz12\n')
        self.assertIn('\tpsk="a\\b%sxyz12"\n', conf)

    def test_build_and_switch_are_shipped(self):
        self.assertIn('BR2_PACKAGE_WPA_SUPPLICANT_AP_SUPPORT=y', (ROOT / 'v3/buildroot/configs/tc100_defconfig').read_text(encoding="utf-8"))
        self.assertIn('\nWIFI_RESCUE_HOSTAPD=0\n', (ROOT / 'config/boot.conf.dist').read_text(encoding='utf-8'))
        # Buildroot turns Wi-Fi Direct on with the AP mode: kept off
        mk = (ROOT / 'v3/buildroot/external.mk').read_text(encoding='utf-8')
        self.assertIn('WPA_SUPPLICANT_CONFIG_ENABLE := $(filter-out CONFIG_P2P,$(WPA_SUPPLICANT_CONFIG_ENABLE))', mk)
        self.assertIn('WPA_SUPPLICANT_CONFIG_DISABLE += CONFIG_P2P', mk)
        # wpa_cli is not in the initramfs: found on PATH or in the flash image (DEV audit 01/12)
        self.assertIn('WPA_CLI=/mnt/ext/bin/wpa_cli', (ROOT / 'scripts/wifi-rescue.sh').read_text(encoding='utf-8'))
        # the pid file name the other scripts read is the same for both programs
        for p in ('scripts/net-guard.sh', 'scripts/wifi-try.sh'):
            self.assertIn('hostapd.pid', (ROOT / p).read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
