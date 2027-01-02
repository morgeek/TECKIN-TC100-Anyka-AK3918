"""Item 55: the switch of the native status line. boot.conf HTTPFRONT_NATIVE (off by default) -> TC100_NATIVE_STATUS for
httpfront, the way WEB_LOCKOUT -> TC100_WEB_LOCKOUT does. The behaviour itself is tests/test_httpfront_native.py (it
needs the ARM compiler and qemu-arm)."""
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def text(p):
    return (ROOT / p).read_text(encoding="utf-8")


class Wiring(unittest.TestCase):

    def test_launchers_pass_the_switch(self):
        self.assertIn('TC100_NATIVE_STATUS=1', text('v3/autorun-linux66.sh'))
        cf = text('scripts/common_functions.sh')
        self.assertIn('TC100_NATIVE_STATUS=1; export TC100_NATIVE_STATUS', cf)
        self.assertLess(cf.index('export TC100_NATIVE_STATUS'), cf.index('exec /mnt/tc100test/httpfront'))

    def test_always_on_since_360(self):
        dist = text('config/boot.conf.dist')
        self.assertNotIn('\nHTTPFRONT_NATIVE=', dist)
        src = text('src/httpfront/httpfront.c')
        self.assertIn('native_status = (e = getenv_(envp, "TC100_NATIVE_STATUS")) && e[0] == \'1\';', src)

    def test_validator_and_exchange_row(self):
        ct = ROOT / 'scripts/config-transaction.sh'
        self.assertNotIn('HTTPFRONT_NATIVE', ct.read_text(encoding="utf-8"))
        self.assertNotIn('"HTTPFRONT_NATIVE"', text('www/cgi-bin/config_exchange.cgi'))

    def test_the_cgi_stays_the_fallback(self):
        self.assertIn('statusline_json', text('www/cgi-bin/statusline.cgi'))

    def test_second_route_dash(self):
        """dash.cgi (the dashboard poll) is answered natively under the same switch and stays the fallback"""
        src = text('src/httpfront/httpfront.c')
        self.assertIn('#include "dash.h"', src)
        self.assertIn('pfx(b, "GET /cgi-bin/dash.cgi") ? 2', src)
        self.assertIn('dash_response(st_root, &len)', src)
        self.assertIn('printf', text('www/cgi-bin/dash.cgi'))
        self.assertIn('cgi-bin/dash.cgi', text('src/webui/index/47-dashboard.js'))

    def test_listener_sets_tcp_nodelay(self):
        src = text('src/httpfront/httpfront.c')
        self.assertIn('#define TCP_NODELAY 1', src)
        self.assertIn('sc(SYS_setsockopt, ls, IPPROTO_TCP, TCP_NODELAY, (long)&on, sizeof on);', src)


if __name__ == '__main__':
    unittest.main()
