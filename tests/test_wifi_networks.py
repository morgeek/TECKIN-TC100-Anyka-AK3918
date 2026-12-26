"""Several saved Wi-Fi networks: scripts/wifi-networks.sh (the list), scripts/wifi-failover.sh (change and way back)."""
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SH = ['busybox', 'sh'] if shutil.which('busybox') else ['sh']
NETS = str(ROOT / 'scripts/wifi-networks.sh')
FAIL = str(ROOT / 'scripts/wifi-failover.sh')
CONF = '''country=FR
ctrl_interface=/var/run/wpa_supplicant
network={
	ssid="old"
	psk="made-up-old"
	priority=1
}
network={
	ssid="main"
	scan_ssid=1
	key_mgmt=WPA-PSK
	psk="made-up-main"
	priority=2
}
'''


class Networks(unittest.TestCase):
    def setUp(self):
        self.t = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.t, True)
        self.c = self.t / 'wpa.conf'
        self.c.write_text(CONF)

    def run_(self, op, *a):
        return subprocess.run(SH + [NETS, op, str(self.c), *a], capture_output=True, text=True, timeout=20)

    def add(self, ssid, psk):
        (self.t / 'cred').write_text(ssid + '\n' + psk + '\n')
        return self.run_('add', str(self.t / 'cred')).returncode

    def names(self, live=''):
        r = self.run_('list', live)
        self.assertNotIn('made-up', r.stdout)                 # no password in the answer
        d = json.loads(r.stdout)
        self.assertEqual([x['n'] for x in d], list(range(len(d))))
        self.live = [x['ssid'] for x in d if x['connected']]
        return [x['ssid'] for x in d]

    def test_order_is_the_priority_and_the_live_id_is_the_file_order(self):
        self.assertEqual(self.names('0'), ['main', 'old'])
        self.assertEqual(self.live, ['old'])                  # wpa_supplicant numbers in file order
        self.assertEqual(self.names(''), ['main', 'old'])
        self.assertEqual(self.live, [])

    def test_add_goes_last_and_everything_else_is_kept(self):
        self.assertEqual(self.add('Réseau $1 & co', "p&ss' $0 #1"), 0)
        self.assertEqual(self.names(), ['main', 'old', 'Réseau $1 & co'])
        s = self.c.read_text(encoding='utf-8')
        self.assertTrue(s.startswith('country=FR\nctrl_interface=/var/run/wpa_supplicant\nnetwork={'))
        self.assertIn('psk="p&ss\'' + ' $0 #1"', s)
        self.assertEqual(re.findall(r'priority=(\d)', s), ['3', '2', '1'])
        self.assertEqual(s.count('network={'), s.count('\n}'))
        self.assertEqual(self.c.stat().st_mode & 0o777, 0o600)
        self.assertEqual(list(self.t.glob('*.tmp.*')), [])

    def test_add_a_known_network_changes_its_password_in_place(self):
        self.assertEqual(self.add('main', 'made-up-new'), 0)
        self.assertEqual(self.names(), ['main', 'old'])
        self.assertIn('psk="made-up-new"', self.c.read_text())
        self.assertNotIn('made-up-main', self.c.read_text())

    def test_first_up_del(self):
        self.add('third', 'made-up-3')
        self.assertEqual(self.run_('first', '2', 'third').returncode, 0)
        self.assertEqual(self.names(), ['third', 'main', 'old'])
        self.assertEqual(self.run_('up', '2', 'old').returncode, 0)
        self.assertEqual(self.names(), ['third', 'old', 'main'])
        self.assertEqual(self.run_('del', '0', 'third').returncode, 0)
        self.assertEqual(self.names(), ['old', 'main'])

    def test_refusals_write_nothing(self):
        before = self.c.read_text()
        for a, rc in ((('del', '0', 'old'), 3), (('del', '9', 'main'), 3), (('first', '-1', 'main'), 3), (('up', '', 'main'), 3)):
            self.assertEqual(self.run_(*a).returncode, rc, a)
        self.assertEqual(self.c.read_text(), before)
        self.add('c', 'made-up-c'); self.add('d', 'made-up-d')
        before = self.c.read_text()
        self.assertEqual(self.add('e', 'made-up-e'), 4)
        self.assertEqual(self.c.read_text(), before)
        for n in ('main', 'old', 'c'):
            self.assertEqual(self.run_('del', '0', n).returncode, 0)
        self.assertEqual(self.run_('del', '0', 'd').returncode, 5)

    def test_name_is_escaped_for_json(self):
        self.c.write_text('network={\n\tssid=6d61696e\n\tkey_mgmt=NONE\n}\nnetwork={\n\tssid="a\tb</b>"\n\tpsk="made-up-x"\n}\n')
        self.assertEqual(self.names(), ['6d61696e', 'ab</b>'])


class Failover(unittest.TestCase):
    """a stub wpa_cli: the files id, state and scan are the radio; every command is recorded"""

    def setUp(self):
        d = self.d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, True)
        (d / 'conf').write_text(CONF)
        (d / 'boot').write_text('WIFI_FAILBACK=1\nWIFI_FAILBACK_MIN=10\n')
        (d / 'wpa').write_text('''#!/bin/sh
cd "$(dirname "$0")"; shift 2; echo "$*" >> calls
case "$1" in
  status) printf 'bssid=x\nssid=%s\nid=%s\nwpa_state=%s\n' "$(sed -n "$(($(cat id) - $(cat base) + 1))p" names)" "$(cat id)" "$(cat state)" ;;
  list_networks) b=$(cat base); printf 'network id / ssid / bssid / flags\n%d\told\tany\t\n%d\tmain\tany\t[CURRENT]\n' $b $((b + 1)) ;;
  scan_results) printf 'bssid / frequency / signal level / flags / ssid\n'; cat scan ;;
  disable_network) : > off$2; [ -f lonely ] || [ "$(cat id)" != $2 ] || echo $((2 * $(cat base) + 1 - $2)) > id ;;
  enable_network) if [ "$2" = all ]; then rm -f off*; else rm -f off$2; fi ;;
  scan) m=$(($(cat base) + 1)); if [ ! -f off$m ] && { grep -q main scan || [ -f hidden ]; }; then echo $m > id; fi ;;
  reassociate) [ -f lonely ] || [ -f off$(($(cat base) + 1)) ] || echo $(($(cat base) + 1)) > id ;;
esac
''')
        (d / 'wpa').chmod(0o755)
        (d / 'names').write_text('old\nmain\n')
        (d / 'base').write_text('4\n')                      # the ids go on counting at each reconfigure (IPCAM1)
        self.radio(1); (d / 'scan').write_text('')
        self.env = dict(os.environ, WF_CONF=str(d / 'conf'), WF_BOOT=str(d / 'boot'), WF_STATE=str(d / 'st'), WF_WPA_CLI=str(d / 'wpa'),
                        WF_SCAN_WAIT='0', WF_STEP='0', WF_WAIT='6', WF_WR_RUN=str(d / 'none'), WF_GW_OK='true',
                        WF_LEASE='touch %s/leased' % d)

    def radio(self, i, state='COMPLETED'):
        (self.d / 'id').write_text('%d\n' % (i + 4)); (self.d / 'state').write_text(state + '\n')

    def seen(self, dbm):
        (self.d / 'scan').write_text('' if dbm is None else 'aa\t2412\t%d\t[ESS]\tmain\nbb\t2412\t-20\t[ESS]\tother\n' % dbm)

    def once(self, minute, **env):
        subprocess.run(SH + [FAIL, 'once'], env=dict(self.env, WF_NOW=str(1000 + minute * 60), **env), timeout=20, check=True)

    def calls(self, name=None):
        c = (self.d / 'calls').read_text().splitlines() if (self.d / 'calls').exists() else []
        return [x for x in c if name is None or x.startswith(name)]

    def test_one_network_asks_nothing(self):
        (self.d / 'conf').write_text('network={\n\tssid="main"\n}\n')
        self.once(0)
        self.assertEqual(self.calls(), [])
        self.assertEqual(subprocess.run(SH + [FAIL, 'multi'], env=self.env).returncode, 1)

    def test_on_the_main_network_never_scans(self):
        for m in range(0, 60, 5):
            self.once(m)
        self.assertEqual(self.calls('scan'), [])
        self.assertFalse((self.d / 'leased').exists())

    def test_back_after_ten_minutes_and_two_looks(self):
        self.once(0); self.radio(0); self.seen(-60)
        self.once(1); self.once(10)
        self.assertEqual(self.calls('scan'), [])
        self.once(11); self.assertEqual(self.calls('reassociate'), [])
        self.once(12); self.assertEqual(self.calls('reassociate'), ['reassociate'])

    def test_a_weak_or_absent_main_network_is_left_alone(self):
        for dbm in (-80, None):
            self.setUp(); self.once(0); self.radio(0); self.seen(dbm)
            for m in range(1, 40):
                self.once(m)
            self.assertEqual(self.calls('reassociate'), [])
            self.assertLessEqual(len([c for c in self.calls('scan') if c == 'scan']), 8 if dbm else 22)    # every 5 min, not every minute
            self.assertEqual((self.d / 'id').read_text().strip(), '4')

    def test_wait_doubles_when_the_main_network_does_not_hold(self):
        self.once(0); self.radio(0); self.seen(-60)
        for m in range(1, 13):
            self.once(m)
        self.assertEqual(len(self.calls('reassociate')), 1)
        self.once(13); self.radio(0)                          # joined again, lost again
        for m in range(14, 34):
            self.once(m)
        self.assertEqual(len(self.calls('reassociate')), 1)
        for m in range(34, 37):
            self.once(m)
        self.assertEqual(len(self.calls('reassociate')), 2)

    def test_a_scan_that_misses_it_is_tried_again(self):
        self.once(0); self.radio(0); self.once(1)
        w = self.d / 'wpa'                                    # the first list is empty, the next ones are right
        w.write_text(w.read_text().replace('cat scan ;;', '[ -f late ] && cat scan; : > late ;;'))
        self.seen(-60); self.once(11); self.once(12)
        self.assertEqual(self.calls('reassociate'), ['reassociate'])

    def test_switch_off(self):
        (self.d / 'boot').write_text('WIFI_FAILBACK=0\n')
        self.once(0); self.radio(0); self.seen(-40)
        for m in range(1, 30):
            self.once(m)
        self.assertEqual(self.calls('reassociate'), [])

    def test_new_address_only_when_the_gateway_is_silent(self):
        self.once(0); self.radio(0); self.once(1)
        self.assertFalse((self.d / 'leased').exists())
        self.radio(1); self.once(2, WF_GW_OK='false')
        self.assertTrue((self.d / 'leased').exists())

    def test_next_leaves_a_dead_access_point_and_sets_it_aside(self):
        self.assertEqual(subprocess.run(SH + [FAIL, 'next'], env=self.env).returncode, 0)
        self.assertEqual((self.d / 'id').read_text().strip(), '4')
        c = self.calls()
        self.assertNotIn('enable_network 5', c)               # set aside until the way back
        self.assertTrue((self.d / 'st/parked').exists())
        self.assertEqual(self.calls('reassociate'), [])

    def test_next_with_no_other_access_point_in_range_comes_back(self):
        (self.d / 'lonely').write_text('')
        self.assertEqual(subprocess.run(SH + [FAIL, 'next'], env=self.env).returncode, 1)
        self.assertEqual([x for x in self.calls() if x != 'status'], ['enable_network all', 'disable_network 5', 'enable_network 5', 'reassociate'])

    def test_scan_of_another_script_does_not_bring_it_back_early(self):
        self.once(0); self.radio(0); self.seen(-40); self.once(1)
        subprocess.run([str(self.d / 'wpa'), '-i', 'wlan0', 'scan'], check=True)      # wifi-roam.sh
        self.assertEqual((self.d / 'id').read_text().strip(), '4')
        self.assertTrue((self.d / 'off5').exists())

    def test_backup_lost_allows_the_main_network_at_once(self):
        self.once(0); self.radio(0); self.once(1)
        self.radio(0, 'SCANNING'); self.once(2)
        self.assertFalse((self.d / 'off5').exists())

    def test_nothing_stays_aside_on_the_main_network(self):
        self.once(0); self.radio(0); self.once(1); self.radio(1); self.once(2)
        self.assertEqual(list(self.d.glob('off*')), [])

    def test_hidden_main_network_is_called_from_time_to_time(self):
        (self.d / 'hidden').write_text('')
        self.once(0); self.radio(0); self.seen(None)
        for m in range(1, 45):
            self.once(m)
        self.assertEqual((self.d / 'id').read_text().strip(), '5')

    def test_reconfigure_alone_is_not_a_change_of_network(self):
        self.once(0); (self.d / 'base').write_text('8\n'); (self.d / 'id').write_text('9\n')
        self.once(1, WF_GW_OK='false')
        self.assertFalse((self.d / 'leased').exists())
        self.assertEqual(self.calls('scan'), [])


class Wiring(unittest.TestCase):
    def test_guard_job_api(self):
        g = (ROOT / 'scripts/net-guard.sh').read_text()
        self.assertIn('sh "$_wf" multi; then sh "$_wf" next', g)
        self.assertIn('job add wifi-failover bg 60 150 - sh /mnt/scripts/wifi-failover.sh once', (ROOT / 'v3/autorun-linux66.sh').read_text())
        a = (ROOT / 'www/cgi-bin/action.cgi').read_text()
        reads = re.search(r'ACTION_GET_READS="([^"]*)"', a).group(1).split()
        self.assertIn('wifi_networks_info', reads)
        for op in ('add', 'first', 'up', 'del'):
            self.assertNotIn('wifi_network_' + op, reads)     # they change something: POST and token
            self.assertIn('wifi_network_%s|' % op, a)

    def test_page_shows_names_as_text(self):
        h = (ROOT / 'www/settings.html').read_text(encoding='utf-8')
        f = h[h.index('function loadWifiNetworks'):h.index('function initWifiAdd')]
        self.assertNotIn('innerHTML', f)
        self.assertIn('name.textContent = w.ssid', f)


if __name__ == '__main__':
    unittest.main()
