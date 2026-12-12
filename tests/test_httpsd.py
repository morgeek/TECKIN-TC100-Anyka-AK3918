"""Unit, static-hardening, packaging, and shell-control tests for tc100-httpsd (3.2.1 HTTPS proxy)."""
from pathlib import Path
import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
SH = ['busybox', 'ash'] if shutil.which('busybox') else ['sh']


def read(rel):
    return (ROOT / rel).read_text(encoding='utf-8')


class HttpsdCTests(unittest.TestCase):
    def test_c_unit_suite(self):
        with tempfile.TemporaryDirectory(prefix='httpsd-unit-') as td:
            bin_path = Path(td) / 'httpsd_test'
            cc = shutil.which('cc') or shutil.which('gcc') or shutil.which('clang')
            if cc is None and os.name == 'nt':
                self.skipTest('POSIX tools needed: run sh tests/docker/local-ci.sh tests')
            self.assertIsNotNone(cc, 'C compiler required to run src/httpsd/httpsd_test.c')
            res = subprocess.run(
                [cc, '-O2', '-Wall', '-Wextra', '-Werror', '-Wno-unused-function', '-o', str(bin_path), str(ROOT / 'src/httpsd/httpsd_test.c')],
                capture_output=True,
                text=True,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            run = subprocess.run([str(bin_path)], capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)

    def test_keepalive_rechecks_lockout(self):
        src = read('src/httpsd/tc100_httpsd.c')
        fn = src[src.index('static void conn_reset_ka('):src.index('static int send_http_err(')]
        self.assertIn('httpsd_lockout_blocked(&G.lockout, c->ip', fn)
        self.assertIn('c->state = S_CLOSE', fn)

    def test_low_cpu_and_hardening_design(self):
        src = read('src/httpsd/tc100_httpsd.c')
        hdr = read('src/httpsd/httpsd_http.h')
        # Zero per-connection dynamic heap allocation
        for fn in ('malloc(', 'calloc(', 'realloc('):
            self.assertNotIn(fn, src, f'unexpected dynamic allocation {fn} in tc100_httpsd.c')
            self.assertNotIn(fn, hdr, f'unexpected dynamic allocation {fn} in httpsd_http.h')
        # ChaCha20-Poly1305 ordered before AES-GCM for ARM926EJ-S without AES-NI (TLS 1.3 and TLS 1.2)
        chacha13_pos = src.index('MBEDTLS_TLS1_3_CHACHA20_POLY1305_SHA256')
        aes13_pos = src.index('MBEDTLS_TLS1_3_AES_128_GCM_SHA256')
        self.assertLess(chacha13_pos, aes13_pos)
        self.assertIn('MBEDTLS_SSL_VERSION_TLS1_3', src)
        self.assertIn('HTTPSD_TLS13', src)
        chacha_pos = src.index('MBEDTLS_TLS_ECDHE_ECDSA_WITH_CHACHA20_POLY1305_SHA256')
        aes_pos = src.index('MBEDTLS_TLS_ECDHE_ECDSA_WITH_AES_128_GCM_SHA256')
        self.assertLess(chacha_pos, aes_pos)
        self.assertIn('MBEDTLS_SSL_IANA_TLS_GROUP_X25519', src)
        # Session resumption + Keep-Alive + chunked streaming + CPU yield + privdrop
        self.assertIn('mbedtls_ssl_ticket_setup', src)
        self.assertIn('mbedtls_ssl_cache_set_max_entries', src)
        self.assertIn('HTTPSD_BODY_CHUNKED_OUT', src)
        self.assertIn('nice(G.nice_val)', src)
        self.assertIn('#include "priv_drop.h"', src)
        self.assertIn('setuid(0) == 0', read('src/common/priv_drop.h'))
        self.assertIn('HTTPSD_MAX_HS', src)


class HttpsdAudit1203Tests(unittest.TestCase):
    """[httpsd-1203] AU-02, AU-03, AU-04, AU-15 of the audit of 2026-12-03 (the C unit suite above runs the helpers;
    tests/httpsd_interop.py runs the real binary in whep-interop)"""

    def test_daemon_uses_the_fixed_helpers(self):
        src = read('src/httpsd/tc100_httpsd.c')
        # AU-02: free slots to anyone, the per-address share only with the table full, header deadline from the first byte
        self.assertIn('httpsd_pick_reclaim(ips, idle, ti, G.max_conns, ip)', src)
        self.assertIn('mbedtls_ssl_check_pending(&c->ssl)', src)
        self.assertNotIn('HTTPSD_PER_IP', src + read('src/httpsd/httpsd_http.h'))
        self.assertIn('httpsd_hdr_timeout(c->ibuf_len, c->t_idle, c->t_hdr, now)', src)
        self.assertIn('if (c->ibuf_len == 0) c->t_hdr = now;', src)
        self.assertIn('send_http_err(c, 408, "Request Timeout")', src)
        self.assertIn('idle[i] = conn_idle(&G.conns[i]);', src)
        # AU-03: monotonic lockout clock (time(NULL) moves with an NTP step)
        self.assertNotIn('time(NULL)', src)
        self.assertEqual(src.count('now / 1000ULL'), 2)
        # AU-15
        self.assertIn('send_http_err(c, 411, "Length Required")', src)

    def test_1204_resident_buffers_and_body_deadline(self):
        # [httpsd-1204] AU-24: buffers last, not zeroed at accept, pages dropped when a slot closes, smaller obuf/txbuf
        src = read('src/httpsd/tc100_httpsd.c')
        self.assertNotIn('memset(c, 0, sizeof *c)', src)
        self.assertIn('memset(c, 0, CONN_ZERO_LEN);', src)
        self.assertIn('#define CONN_ZERO_LEN offsetof(struct conn, ibuf)', src)
        s = src.index('struct conn {')
        body = src[s:src.index('};', s)]
        tail = [ln.strip() for ln in body.splitlines() if ln.strip() and not ln.strip().startswith(('/*', '*'))][-3:]
        self.assertEqual(tail, ['char ibuf[HTTPSD_IBUF];', 'char obuf[HTTPSD_OBUF];', 'char txbuf[HTTPSD_TXBUF];'])
        self.assertIn('madvise((void *)a, (size_t)(e - a), MADV_DONTNEED)', src)
        self.assertIn('if (was_used) conn_drop_bufs(c);', src)
        # AU-19 (b): body deadline from the end of the headers, 408
        self.assertIn('c->t_body = now;', src)
        self.assertIn('c->state == S_REQ_BODY && httpsd_body_timeout(c->req.content_length, c->t_body, now)', src)
        self.assertEqual(src.count('send_http_err(c, 408, "Request Timeout")'), 2)

    def _client_addr(self, env, *args):
        src = read('www/cgi-bin/func.cgi')
        a = src.index('_tc100_dotted_quad() {')
        b = src.index('export REMOTE_ADDR\nfi\n', a) + len('export REMOTE_ADDR\nfi\n')
        code = src[a:b] + 'printf "%s|%s" "$REMOTE_ADDR" "$*"\n'
        base = {k: v for k, v in os.environ.items() if k not in ('REMOTE_ADDR', 'HTTP_X_FORWARDED_FOR')}
        r = subprocess.run(SH + ['-c', code, 'sh'] + list(args), capture_output=True, text=True, env=dict(base, **env))
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def test_cgi_client_address_from_httpsd_only(self):
        # AU-04: busybox httpd (1.37 httpd.c) passes every request header to the CGIs as HTTP_<NAME>; REMOTE_ADDR is
        # the TCP peer, 127.0.0.1 for every HTTPS client (httpsd -> httpfront -> httpd)
        lo = {'REMOTE_ADDR': '127.0.0.1'}
        self.assertEqual(self._client_addr(dict(lo, HTTP_X_FORWARDED_FOR='192.168.1.50'), 'a', 'b c'), '192.168.1.50|a b c')
        self.assertEqual(self._client_addr(dict(lo, HTTP_X_FORWARDED_FOR='10.0.0.255')), '10.0.0.255|')
        # from any other peer the header is the client's own claim: ignored
        self.assertEqual(self._client_addr({'REMOTE_ADDR': '192.168.1.9', 'HTTP_X_FORWARDED_FOR': '192.168.1.50'}),
                         '192.168.1.9|')
        self.assertEqual(self._client_addr({'HTTP_X_FORWARDED_FOR': '192.168.1.50'}), '|')
        # only a plain dotted quad
        for bad in ('', '1.2.3', '1.2.3.4.5', '1.2.3.4.', '.1.2.3.4', '1..2.3', '256.1.1.1', '1.2.3.1000',
                    '1.2.3.4, 5.6.7.8', '1.2.3.4 ', '*.*.*.*', '$(id).1.1.1', 'fe80::1', '1.2.3.-4'):
            self.assertEqual(self._client_addr(dict(lo, HTTP_X_FORWARDED_FOR=bad), 'x'), '127.0.0.1|x', bad)

    def test_func_cgi_client_address_runs_before_its_users(self):
        src = read('www/cgi-bin/func.cgi')
        fix = src.index('REMOTE_ADDR=$HTTP_X_FORWARDED_FOR')
        self.assertLess(fix, src.index('rate_limit_check() {'))
        self.assertIn('. /mnt/www/cgi-bin/func.cgi', read('www/cgi-bin/action.cgi'))

    @unittest.skipUnless(shutil.which('cc') or shutil.which('gcc'), 'needs a C compiler')
    def test_httpfront_no_perip_for_loopback(self):
        # AU-04: every HTTPS client reaches httpfront from 127.0.0.1: PERIP must not apply to it (MAXKIDS still does)
        src = read('src/httpfront/httpfront.c')
        a = src.index('static int perip_full(')
        fn = src[a:src.index('\n}\n', a) + 3]
        self.assertIn('if (slot < 0 || perip_full(ip, same))', src)
        prog = ('#include <stdio.h>\ntypedef unsigned int u32;\n#define PERIP 8\n' + fn +
                'int main(void){printf("%d%d%d%d%d", perip_full(0x7f000001u, 8), perip_full(0x7f000001u, 15),'
                ' perip_full(0xc0a80132u, 7), perip_full(0xc0a80132u, 8), perip_full(0x0a000001u, 9));return 0;}\n')
        with tempfile.TemporaryDirectory() as td:
            c = Path(td) / 'p.c'
            c.write_text(prog)
            cc = shutil.which('cc') or shutil.which('gcc')
            subprocess.run([cc, '-Wall', '-Werror', '-o', str(Path(td) / 'p'), str(c)], check=True)
            self.assertEqual(subprocess.run([str(Path(td) / 'p')], capture_output=True, text=True).stdout, '00011')


class HttpsdPackagingAndWiringTests(unittest.TestCase):
    def test_buildroot_and_stack_wiring(self):
        self.assertIn('package/tc100-httpsd/Config.in', read('v3/buildroot/Config.in'))
        self.assertIn('BR2_PACKAGE_TC100_HTTPSD=y', read('v3/buildroot/configs/tc100_defconfig'))
        mk = read('v3/buildroot/package/tc100-httpsd/tc100-httpsd.mk')
        self.assertIn('TC100_HTTPSD_DEPENDENCIES = mbedtls4', mk)
        self.assertIn('-lmbedtls -lmbedx509 -ltfpsacrypto', mk)
        # [mbedtls4] the library package checks what httpsd offers first (ChaCha20-Poly1305, X25519), tickets and cache
        lib = read('v3/buildroot/package/mbedtls4/mbedtls4.mk')
        for sym in ('PSA_WANT_ALG_CHACHA20_POLY1305', 'PSA_WANT_ECC_MONTGOMERY_255', 'MBEDTLS_SSL_SESSION_TICKETS', 'MBEDTLS_SSL_CACHE_C'):
            self.assertIn(sym, lib.split('MBEDTLS4_REQUIRED =', 1)[1].split('\n\n', 1)[0])
        self.assertIn('usr/bin/tc100-httpsd', read('v3/initramfs-prune.txt').splitlines())
        self.assertIn('usr/bin/tc100-httpsd', read('v3/build-stack.sh'))
        self.assertIn("'tc100-httpsd'", read('scripts/sbom.py'))

    def test_runtime_config_and_boot_wiring(self):
        boot_dist = read('config/boot.conf.dist')
        self.assertRegex(boot_dist, r'(?m)^HTTPS=1$')          # on by default (owner 2026-11-28)
        self.assertIn('HTTPS_PORT=443', boot_dist)
        self.assertIn('https-server) SW_FILE=$_sw_d/boot.conf; SW_KEY=HTTPS; SW_DEF=1 ;;', read('scripts/service-switch.sh'))
        self.assertIn('https-key.pem', read('scripts/secret-modes.sh'))
        auto = read('v3/autorun-linux66.sh')
        self.assertIn('svc_on https-server', auto)
        self.assertIn('https-server)', auto)
        diag = read('www/diagnostics.html')
        self.assertIn('cgi-bin/httpscert.cgi', diag)
        cs = read('controlscripts/https-server')
        self.assertIn('privdrop_opt net', cs)
        self.assertIn('netacl_allow_list', cs)


class HttpsdShellBehaviorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='httpsd-sh-'))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_httpscert_cgi_missing_and_present(self):
        cgi = str(ROOT / 'www/cgi-bin/httpscert.cgi')
        cert = self.tmp / 'https-cert.pem'
        env = dict(os.environ, HTTPS_CERT_FILE=str(cert))

        r_miss = subprocess.run(SH + [cgi], capture_output=True, env=env)
        self.assertEqual(r_miss.returncode, 0)
        self.assertIn(b'Status: 404 Not Found', r_miss.stdout)

        pem = b'-----BEGIN CERTIFICATE-----\nTESTCERT\n-----END CERTIFICATE-----\n'
        cert.write_bytes(pem)
        r_ok = subprocess.run(SH + [cgi], capture_output=True, env=env)
        self.assertEqual(r_ok.returncode, 0)
        self.assertIn(b'Content-Type: application/x-pem-file', r_ok.stdout)
        self.assertIn(b'filename="tc100-https-cert.pem"', r_ok.stdout)
        self.assertTrue(r_ok.stdout.endswith(pem))
        self.assertNotIn('https-key.pem', read('www/cgi-bin/httpscert.cgi'))

    def test_controlscript_passes_the_tls13_switch(self):
        """[rc13] HTTPS_TLS13 in boot.conf reaches tc100-httpsd as HTTPSD_TLS13 (0 = TLS 1.2 only; absent/1 = TLS 1.3)"""
        cs = str(ROOT / 'controlscripts/https-server')
        conf = self.tmp / 'boot.conf'
        pidf = self.tmp / 'https-server.pid'
        envf = self.tmp / 'env.txt'
        fake = self.tmp / 'tc100-httpsd'
        fake.write_text(f'#!/bin/sh\necho "t13=$HTTPSD_TLS13" > "{envf}"\nsleep 30\n')
        os.chmod(fake, 0o755)
        env = dict(os.environ, HTTPSD_BIN=str(fake), HTTPSD_CONF=str(conf), HTTPSD_CERTDIR=str(self.tmp),
                   HTTPSD_PIDFILE=str(pidf), HTTPSD_LOG=str(self.tmp / 'https-server.log'))
        for text, want in (('HTTPS=1\nHTTPS_TLS13=0\n', 't13=0'), ('HTTPS=1\n', 't13=1'), ('HTTPS=1\nHTTPS_TLS13=x\n', 't13=1')):
            conf.write_text(text)
            envf.unlink(missing_ok=True)
            try:
                r = subprocess.run(SH + [cs, 'start'], capture_output=True, text=True, env=env)
                self.assertEqual(r.returncode, 0, r.stderr)
                deadline = time.time() + 2.0
                while time.time() < deadline and (not envf.exists() or envf.stat().st_size == 0):
                    time.sleep(0.05)
                self.assertEqual(envf.read_text(encoding='utf-8').strip(), want, text)
            finally:
                subprocess.run(SH + [cs, 'stop'], capture_output=True, env=env)
        self.assertRegex(read('config/boot.conf.dist'), r'(?m)^HTTPS_TLS13=1$')

    def test_controlscript_disabled_and_start_stop(self):
        cs = str(ROOT / 'controlscripts/https-server')
        conf = self.tmp / 'boot.conf'
        pidf = self.tmp / 'https-server.pid'
        logf = self.tmp / 'https-server.log'
        fake = self.tmp / 'tc100-httpsd'
        args_file = self.tmp / 'args.txt'
        fake.write_text(f'#!/bin/sh\necho "$*" > "{args_file}"\nsleep 30\n')
        os.chmod(fake, 0o755)

        conf.write_text('HTTPS=0\n')
        env = dict(
            os.environ,
            HTTPSD_BIN=str(fake),
            HTTPSD_CONF=str(conf),
            HTTPSD_CERTDIR=str(self.tmp),
            HTTPSD_PIDFILE=str(pidf),
            HTTPSD_LOG=str(logf),
        )
        r_dis = subprocess.run(SH + [cs, 'start'], capture_output=True, text=True, env=env)
        self.assertEqual(r_dis.returncode, 0, r_dis.stderr)
        self.assertIn('disabled in boot.conf', r_dis.stdout)
        self.assertFalse(pidf.exists())

        # Empty boot.conf (e.g. upgraded 3.0 config without HTTPS key) starts on default port 443
        conf.write_text('')
        try:
            r_def = subprocess.run(SH + [cs, 'start'], capture_output=True, text=True, env=env)
            self.assertEqual(r_def.returncode, 0, r_def.stderr)
            self.assertTrue(pidf.exists())
            deadline = time.time() + 2.0
            while time.time() < deadline and (not args_file.exists() or args_file.stat().st_size == 0):
                time.sleep(0.05)
            self.assertIn('-p 443', args_file.read_text(encoding='utf-8'))
        finally:
            subprocess.run(SH + [cs, 'stop'], capture_output=True, env=env)
            self.assertFalse(pidf.exists())
            args_file.unlink(missing_ok=True)

        conf.write_text('HTTPS=1\nHTTPS_PORT=8443\nHTTPS_MAX_CONNS=3\nHTTPS_NICE=6\nWEB_LOCKOUT=1\n')
        try:
            r_st = subprocess.run(SH + [cs, 'start'], capture_output=True, text=True, env=env)
            self.assertEqual(r_st.returncode, 0, r_st.stderr)
            self.assertTrue(pidf.exists())
            deadline = time.time() + 2.0
            while time.time() < deadline and (not args_file.exists() or args_file.stat().st_size == 0):
                time.sleep(0.05)
            recorded = args_file.read_text(encoding='utf-8')
            self.assertIn('-p 8443', recorded)
            self.assertIn('-b 80', recorded)
            self.assertIn('-m 3', recorded)
            self.assertIn('-n 6', recorded)
            self.assertIn('-L', recorded)
        finally:
            subprocess.run(SH + [cs, 'stop'], capture_output=True, env=env)
            self.assertFalse(pidf.exists())


class WebUi32ImprovementsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='webui32-'))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_cpuprofile_cgi_removed(self):
        self.assertFalse((ROOT / 'www/cgi-bin/cpuprofile.cgi').exists())
        self.assertNotIn('/cgi-bin/cpuprofile.cgi', read('docs/api.md'))
        self.assertNotIn('cpuprofile.cgi', read('docs/linux-port/performance.md'))

    def test_ui_security_sd_trial_and_support_bundle_links(self):
        idx = read('www/index.html')
        self.assertIn('id="sd_trial_badge"', idx)
        self.assertIn('data-tab="tab-backup"', idx)
        self.assertIn('sdt.hidden = st.storage === "flash"', read('src/webui/index/10-status.js'))
        diag = read('www/diagnostics.html')
        self.assertIn('id="sec32_diag_facts"', diag)
        self.assertIn('cmd=security_status&format=json', diag)
        sett = read('www/settings.html')
        self.assertIn('href="cgi-bin/supportbundle.cgi"', sett)
        self.assertIn('href="cgi-bin/httpscert.cgi"', sett)
        self.assertIn('id="secSigForm"', sett)
        self.assertIn('name="require_sig"', sett)
        self.assertEqual(sett.count('initSecurityPolicy'), 1)

    def test_i18n_complete_after_ui_changes(self):
        r = subprocess.run(['python3', str(ROOT / 'src/webui/i18n-strings.py'), '--missing'], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip(), '', f'missing French i18n keys:\n{r.stdout}')

    def test_security_status_and_policy_handlers(self):
        action_cgi = read('www/cgi-bin/action.cgi')
        self.assertIn('security_status', action_cgi.split('ACTION_GET_READS="')[1].split('"')[0].split())
        self.assertNotIn('set_update_sig_policy', action_cgi.split('ACTION_GET_READS="')[1].split('"')[0].split())

        sys_sh = read('scripts/action.d/system.sh')
        sec_block = sys_sh[sys_sh.index('    security_status)'):sys_sh.rindex('  esac')]
        boot = self.tmp / 'boot.conf'
        boot.write_text('PRIVDROP=1\nUPDATE_REQUIRE_SIG=0\nHTTPS=1\nHTTPS_PORT=8443\n')
        vkeys = self.tmp / 'vkeys'
        vkeys.mkdir()
        (vkeys / 'owner.pub').write_text('00' * 32)
        ckeys = self.tmp / 'ckeys'
        ckeys.mkdir()
        cert = self.tmp / 'https-cert.pem'
        cert.write_text('CERT')
        flash = self.tmp / 'flashmode'
        flash.write_text('1')

        helpers = (
            'wants_json_response() { return 0; }\n'
            'json_body_ok() { printf \'{"ok":true,"message":"%s"}\\n\' "$1"; }\n'
            'json_body_err() { printf \'{"ok":false,"error":"%s","message":"%s"}\\n\' "$1" "$2"; }\n'
            'install_config() { :; }\n'
            'rewrite_config() { grep -q "^$2=" "$1" && sed -i.bak "s/^$2=.*/$2=$3/" "$1" || echo "$2=$3" >> "$1"; }\n'
        )
        env = dict(
            os.environ,
            TC100_BOOT_CONF=str(boot),
            TC100_VENDOR_KEYS=str(vkeys),
            TC100_USER_KEYS=str(ckeys),
            HTTPS_CERT_FILE=str(cert),
            TC100_FLASHMODE_FILE=str(flash),
        )
        st_cmd = f'{helpers}case "security_status" in\n{sec_block}\nesac\n'
        r1 = subprocess.run(SH + ['-c', st_cmd], capture_output=True, text=True, env=env)
        self.assertEqual(r1.returncode, 0, r1.stderr)
        d1 = json.loads(r1.stdout)
        self.assertEqual((d1['privdrop'], d1['update_require_sig'], d1['sig_keys'], d1['https_enabled'], d1['https_port'], d1['https_cert'], d1['flashmode']),
                         (1, 0, 1, 1, 8443, 1, 1))
        self.assertEqual(d1['sig_key_ids'], 'owner')

        # Absent HTTPS key reports enabled (1), explicit HTTPS=0 reports disabled (0)
        boot.write_text('PRIVDROP=1\nUPDATE_REQUIRE_SIG=0\n')
        r_abs = subprocess.run(SH + ['-c', st_cmd], capture_output=True, text=True, env=env)
        self.assertEqual(r_abs.returncode, 0, r_abs.stderr)
        self.assertEqual(json.loads(r_abs.stdout)['https_enabled'], 1)

        boot.write_text('PRIVDROP=1\nUPDATE_REQUIRE_SIG=0\nHTTPS=0\n')
        r_off = subprocess.run(SH + ['-c', st_cmd], capture_output=True, text=True, env=env)
        self.assertEqual(r_off.returncode, 0, r_off.stderr)
        self.assertEqual(json.loads(r_off.stdout)['https_enabled'], 0)

        set_cmd = f'{helpers}F_require_sig=1\ncase "set_update_sig_policy" in\n{sec_block}\nesac\n'
        r2 = subprocess.run(SH + ['-c', set_cmd], capture_output=True, text=True, env=env)
        self.assertEqual(r2.returncode, 0, r2.stderr)
        d2 = json.loads(r2.stdout)
        self.assertEqual((d2['ok'], d2['update_require_sig'], d2['sig_keys'], d2['effective']), (True, 1, 1, 1))
        self.assertIn('UPDATE_REQUIRE_SIG=1', boot.read_text(encoding="utf-8"))


if __name__ == '__main__':
    unittest.main()
