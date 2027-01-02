/* httpfront: tiny front for busybox httpd on the Linux 6.6 system.
 *
 * The busybox httpd of the base image answers 404 for any directory URL, "/" included, so a browser
 * pointed at http://camera/ shows nothing. This listener accepts the connection, peeks (MSG_PEEK) at the
 * request line without consuming it, answers "GET /" with a redirect to /index.html and "GET /metrics" (the usual
 * Prometheus path) with a redirect to /cgi-bin/metrics.cgi, and hands every other connection to `httpd -i` (inetd
 * mode) as stdin/stdout.
 *
 * usage: httpfront [-p PORT] [-h HOME] [-r TARGET]    (defaults 80, /tmp/www, /index.html)
 *
 * Local network only (boot.conf NET_LAN_ONLY, audit 2026-11-04 W2): TC100_NET_ALLOW="a.b.c.d/n ..." in the
 * environment (scripts/common_functions.sh netacl_allow_list) lists the networks that may connect; a connection
 * from elsewhere is closed at once. 127/8 is always allowed (web-guard checks the server from the camera). An empty
 * or missing list: no filter, as libnetacl (never a camera its owner cannot reach).
 * Bounded (audit R2): at most MAXKIDS connections at once and PERIP from one address; beyond, "503" and close. 127/8 has
 * no PERIP (AU-04): every HTTPS client reaches us from tc100-httpsd on 127.0.0.1, which bounds itself (at most 8
 * connections, a share per client address). A connection that does not send its request line within 2 s is closed.
 * Password guessing (item 30, audit W3; TC100_WEB_LOCKOUT=1, boot.conf WEB_LOCKOUT): a request whose Basic login does
 * not match /etc/httpd.conf (MD5 crypt, md5crypt.h, or the plain text web-auth writes when httpd cannot hash) is
 * noted by its child in FAILFILE; at each new connection the parent counts them: LOCK_FAILS failures from one address
 * within LOCK_WINDOW s close its connections for LOCK_S s (127/8 never). httpd still answers the request itself (401
 * for a wrong login): this only counts. A login checked once is remembered by the MD5 of its header and of httpd.conf
 * (OKFILE), so the 1000-round crypt runs once, not at every request, and a new password forgets it. Only the header
 * part of the request is searched, and a token cut by the end of the peeked bytes is neither checked nor counted.
 *
 * Native status line (item 55; TC100_NATIVE_STATUS=1, boot.conf HTTPFRONT_NATIVE=1, on in boot.conf.dist, off when unset): "GET
 * /cgi-bin/statusline.cgi" with a right Basic login is answered by httpfront itself (status.h), the same JSON as the CGI,
 * without httpd and sh; anything it cannot answer exactly goes to httpd as before. Same for "GET /cgi-bin/dash.cgi" (the
 * dashboard poll, dash.h).
 * Same again for "GET /cgi-bin/state.cgi?cmd=daynight&format=json" and "GET /cgi-bin/action.cgi?cmd=hw_state&format=json"
 * (the Day/night and Hardware page polls), "GET /cgi-bin/state.cgi?cmd=isp_tune&format=json" and a fresh health.cgi
 * cache (poll.h).
 *
 * Read-only API token (roadmap 3.5.0 R3, bearer.h; off until the admin creates one in Settings): "Authorization: Bearer
 * <token>" whose SHA-256 is that of /mnt/config/api-token.hash may GET /cgi-bin/metrics.cgi, /cgi-bin/currentpic.cgi and
 * the read commands of /cgi-bin/state.cgi, run by httpd with a configuration without login ("-c /dev/null"); a wrong
 * token is a 401 counted as a failed login, a right one elsewhere a 403. A bearer request never reaches httpd otherwise.
 *
 * Freestanding (no C library: raw ARM EABI system calls), a few KB instead of 630 KB for the static glibc
 * build it replaces. Build: arm-linux-gnueabi-gcc -Os -marm -march=armv5te -nostdlib -static -fno-builtin
 *   -fno-pic -no-pie -s -o httpfront httpfront.c
 */
#include "../ssp-freestanding.h"	/* the canary of -fstack-protector-strong (HARDEN=0: nothing) */
typedef unsigned int u32;
typedef unsigned short u16;

/* ---- system calls (ARM EABI: number in r7, arguments in r0..r5, result in r0) */
#ifdef TC100_FUZZ_HOST	/* tests/fuzz/fuzz_httpfront.c (x86, libFuzzer): no ARM assembly there, the harness defines sc() */
static long sc(long n, long a, long b, long c, long d, long e);
#else
static long sc(long n, long a, long b, long c, long d, long e)
{
	register long r7 __asm__("r7") = n, r0 __asm__("r0") = a, r1 __asm__("r1") = b, r2 __asm__("r2") = c,
		r3 __asm__("r3") = d, r4 __asm__("r4") = e;

	__asm__ volatile ("svc 0" : "+r"(r0) : "r"(r7), "r"(r1), "r"(r2), "r"(r3), "r"(r4) : "memory");
	return r0;
}
#endif
#define SYS_exit 1
#define SYS_fork 2
#define SYS_read 3
#define SYS_write 4
#define SYS_open 5
#define SYS_close 6
#define SYS_unlink 10
#define SYS_execve 11
#define SYS_rename 38
#define SYS_dup2 63
#define SYS_wait4 114
#define SYS_nanosleep 162
#define SYS_rt_sigaction 174
#define SYS_socket 281
#define SYS_bind 282
#define SYS_listen 284
#define SYS_accept 285
#define SYS_recvfrom 292
#define SYS_setsockopt 294
#define SYS_clock_gettime 263

#define O_WRONLY 1
#define O_CREAT 0100
#define O_TRUNC 01000
#define O_APPEND 02000

#define EINTR 4
#define ECHILD 10
#define WNOHANG 1
#define AF_INET 2
#define SOCK_STREAM 1
#define SOL_SOCKET 1
#define SO_REUSEADDR 2
#define SO_RCVTIMEO 20
#define IPPROTO_TCP 6
#define TCP_NODELAY 1
#define MSG_PEEK 2
#define SIGPIPE 13
#define SIGCHLD 17

struct sockaddr_in { u16 family; u16 port; u32 addr; unsigned char zero[8]; };
struct ksigaction { long handler; unsigned long flags; long restorer; unsigned long mask[2]; };
struct ts { long sec, nsec; };

#define MAXKIDS 16	/* connections served at once (a browser opens up to 6) */
#define PERIP 8		/* from one address */
#define MAXNET 16
#define LOCK_FAILS 10	/* failed logins from one address ... */
#define LOCK_WINDOW 300	/* ... within this many seconds ... */
#define LOCK_S 300	/* ... close its connections this long */
#define NLOCK 64
#define OV_WINDOW 60	/* addresses outside a full table share LOCK_FAILS failures per this many seconds ... */
#define OV_S 60		/* ... then they are refused this long (AU-19 d) */
#define FAILFILE "/tmp/.httpfront-fail"
#define OKFILE "/tmp/.httpfront-ok"

#include "md5crypt.h"
#include "sha256.h"
#include "bearer.h"
#include "openpaths.h"

__attribute__((noreturn)) static void _exit_(int c) { for (;;) sc(SYS_exit, c, 0, 0, 0, 0); }
static void sigset(int sig, long h) { struct ksigaction a = { h, 0, 0, { 0, 0 } }; sc(SYS_rt_sigaction, sig, (long)&a, 0, 8, 0); }
static void ignore(int sig) { sigset(sig, 1 /* SIG_IGN */); }
static void sleep100ms(void) { struct ts t = { 0, 100000000 }; sc(SYS_nanosleep, (long)&t, 0, 0, 0, 0); }
static int slen(const char *s) { int n = 0; while (s[n]) n++; return n; }
static int pfx(const char *s, const char *p) { while (*p) if (*s++ != *p++) return 0; return 1; }
/* p (lower case) at the start of s, ASCII letters in any case */
static int ipfx(const char *s, const char *p)
{
	for (; *p; s++, p++) if ((*s >= 'A' && *s <= 'Z' ? *s + 32 : *s) != *p) return 0;
	return 1;
}
static int num(const char *s) { int n = 0; while (*s >= '0' && *s <= '9') n = n * 10 + *s++ - '0'; return n; }
static int has_nl(const char *b, int n) { for (int i = 0; i < n; i++) if (b[i] == '\n') return 1; return 0; }
/* the end of the headers: an empty line, "\n" then an optional "\r" then "\n" (bare-LF clients included). A one-character
 * line ("\nX\n") is not one: it would let filler push the Authorization line past the peek unseen. */
static int has_end(const char *b, int n)
{
	for (int i = 0; i < n; i++)
		if (b[i] == '\n') {
			int j = i + 1;

			if (j < n && b[j] == '\r') j++;
			if (j < n && b[j] == '\n') return 1;
		}
	return 0;
}
static void cat(char *d, int *l, int max, const char *s) { while (*s && *l < max) d[(*l)++] = *s++; }
static int slen_eq(const char *a, const char *b) { while (*a && *a == *b) { a++; b++; } return *a != *b; }	/* 0: equal */
static int cred_cmp(const char *a, const char *b, int n) { while (n--) if (*a++ != *b++) return 1; return 0; }

/* ---- allowed networks (host order) */
static u32 net_a[MAXNET], net_m[MAXNET];
static int nnet;

static const char *getenv_(char **envp, const char *k)
{
	for (; envp && *envp; envp++) {
		const char *e = *envp, *p = k;

		while (*p && *e == *p) { e++; p++; }
		if (!*p && *e == '=') return e + 1;
	}
	return 0;
}

/* "a.b.c.d/n a.b.c.d ..." ; an unreadable entry is skipped (as libnetacl) */
static void parse_allow(const char *s)
{
	while (s && *s && nnet < MAXNET) {
		u32 a = 0;
		int ok = 1, bits = 32;

		while (*s == ' ') s++;
		if (!*s) break;
		for (int i = 0; i < 4 && ok; i++) {
			int v = 0, d = 0;

			while (*s >= '0' && *s <= '9' && d < 4) { v = v * 10 + *s++ - '0'; d++; }
			if (!d || v > 255) ok = 0;
			a = a << 8 | (u32)v;
			if (ok && i < 3) { if (*s == '.') s++; else ok = 0; }
		}
		if (ok && *s == '/') {
			int d = 0;

			s++;
			bits = 0;
			while (*s >= '0' && *s <= '9' && d < 3) { bits = bits * 10 + *s++ - '0'; d++; }
			if (!d || bits > 32) ok = 0;
		}
		if (ok && *s && *s != ' ') ok = 0;
		if (ok) {
			u32 m = bits ? 0xffffffffu << (32 - bits) : 0;

			net_a[nnet] = a & m;
			net_m[nnet] = m;
			nnet++;
		}
		while (*s && *s != ' ') s++;
	}
}

/* this address already holds its PERIP connections; 127/8 never (AU-04: tc100-httpsd, web-guard, the camera itself) */
static int perip_full(u32 ip, int same)
{
	return same >= PERIP && (ip >> 24) != 127;
}

static int allowed(u32 ip)
{
	if (!nnet || (ip >> 24) == 127) return 1;
	for (int i = 0; i < nnet; i++)
		if ((ip & net_m[i]) == net_a[i]) return 1;
	return 0;
}

/* ---- AU-17: DNS rebinding Host header guard (same policy as tc100-httpsd) */
static int host_check = 1;
static char host_name[80];
static const char *host_allow_csv;

static int lc_(int c) { return c >= 'A' && c <= 'Z' ? c + 32 : c; }

static int ieq_n_(const char *a, int alen, const char *b)
{
	int i = 0;

	while (i < alen && b[i]) {
		if (lc_((unsigned char)a[i]) != lc_((unsigned char)b[i])) return 0;
		i++;
	}
	return i == alen && !b[i];
}

static int is_ipv4_n_(const char *s, int len)
{
	int i = 0;

	if (len <= 0) return 0;
	for (int part = 0; part < 4; part++) {
		int v = 0, d = 0;

		if (part > 0) {
			if (i >= len || s[i] != '.') return 0;
			i++;
		}
		while (i < len && s[i] >= '0' && s[i] <= '9') {
			v = v * 10 + (s[i++] - '0');
			if (v > 255) return 0;
			d++;
		}
		if (!d) return 0;
	}
	return i == len;
}

static int host_val_ok_(const char *h, int len)
{
	int hlen = len, nlen;

	for (int i = 0; i < len; i++) {
		if (h[i] == ':') {
			hlen = i;
			if (i + 1 >= len) return 0;
			for (int j = i + 1; j < len; j++)
				if (h[j] < '0' || h[j] > '9') return 0;
			break;
		}
	}
	if (hlen <= 0) return 0;
	if (is_ipv4_n_(h, hlen)) return 1;
	if (ieq_n_(h, hlen, "localhost")) return 1;
	if (host_name[0]) {
		nlen = (int)slen(host_name);
		if (ieq_n_(h, hlen, host_name)) return 1;
		if (hlen == nlen + 6 && ieq_n_(h, nlen, host_name) && ieq_n_(h + nlen, 6, ".local")) return 1;
	}
	if (host_allow_csv && host_allow_csv[0]) {
		const char *s = host_allow_csv;

		while (*s) {
			const char *e;
			while (*s == ',' || *s == ' ' || *s == '\t') s++;
			e = s;
			while (*e && *e != ',' && *e != ' ' && *e != '\t') e++;
			if (e > s && (int)(e - s) == hlen) {
				int eq = 1;
				for (int k = 0; k < hlen; k++)
					if (lc_((unsigned char)h[k]) != lc_((unsigned char)s[k])) { eq = 0; break; }
				if (eq) return 1;
			}
			s = e;
		}
	}
	return 0;
}

/* Returns 1 if no Host header (HTTP/1.0) or single allowed Host header; 0 on disallowed/duplicate Host. */
static int host_hdr_ok(const char *b, int n)
{
	int pos = 0, found = 0;

	while (pos < n && b[pos] != '\n') pos++;
	if (pos >= n) return 1;
	pos++;
	while (pos < n) {
		int ls = pos, le;

		while (pos < n && b[pos] != '\n') pos++;
		le = pos;
		if (le > ls && b[le - 1] == '\r') le--;
		if (pos < n) pos++;
		if (le == ls) break;
		if (le - ls >= 5 && ieq_n_(b + ls, 4, "Host") && b[ls + 4] == ':') {
			int vs = ls + 5, ve = le;

			if (found) return 0;
			found = 1;
			while (vs < ve && (b[vs] == ' ' || b[vs] == '\t')) vs++;
			while (ve > vs && (b[ve - 1] == ' ' || b[ve - 1] == '\t')) ve--;
			if (!host_val_ok_(b + vs, ve - vs)) return 0;
		}
	}
	return 1;
}

/* ---- children: pid and address, reaped without blocking before each new connection */
static struct { long pid; u32 ip; } kid[MAXKIDS];

static void reap(void)
{
	for (;;) {
		long p = sc(SYS_wait4, -1, 0, WNOHANG, 0, 0);

		if (p == -ECHILD) {	/* no child left: whatever the table says */
			for (int i = 0; i < MAXKIDS; i++) kid[i].pid = 0;
			return;
		}
		if (p <= 0) return;
		for (int i = 0; i < MAXKIDS; i++)
			if (kid[i].pid == p) kid[i].pid = 0;
	}
}

/* ---- password guessing (item 30) ---- */
static int lockout;	/* TC100_WEB_LOCKOUT=1 */
static const char *httpd_conf = "/etc/httpd.conf", *fail_file = FAILFILE, *ok_file = OKFILE;
static struct { u32 ip; long first, until; int n; } lk[NLOCK];
static long full_until;	/* table full of locked addresses and the shared overflow budget spent: addresses not in the table are refused until */
static long ov_first;	/* overflow bucket: one shared failure counter for every address not in a full table */
static int ov_n;

/* Canonical header block, checked before login_ok/auth_count read it, so that what they match is what busybox httpd
 * reads (httpd drops every CR of a line, keeps a NUL inside it, takes continuation lines...): 1 for a request whose
 * header lines (up to the empty line) hold a NUL, a CR not followed by LF, another control byte but TAB, a
 * continuation line (starts with a blank) or "Authorization" followed by a blank before the colon. Browsers send none of
 * these; refused with 400 instead of mirroring each quirk of httpd. */
static int hdr_bad(const char *b, int n)
{
	int ls = 1, first = 1;

	for (int i = 0; i < n; i++) {
		unsigned char c = (unsigned char)b[i];

		if (c == 0) return 1;
		if (c == '\n') { if (ls) return 0; ls = 1; first = 0; continue; }	/* an empty line: the end */
		if (c == '\r') { if (i + 1 < n && b[i + 1] != '\n') return 1; continue; }
		if ((c < 32 && c != '\t') || c == 127) return 1;
		if (ls && !first) {
			if (c == ' ' || c == '\t') return 1;
			if (ipfx(b + i, "authorization") && (b[i + 13] == ' ' || b[i + 13] == '\t')) return 1;
		}
		ls = 0;
	}
	return 0;
}

static long now_s(void)
{
	struct ts t = { 0, 0 };

	sc(SYS_clock_gettime, 1 /* CLOCK_MONOTONIC */, (long)&t, 0, 0, 0);
	return t.sec;
}

static int read_file(const char *path, char *buf, int max)
{
	long fd = sc(SYS_open, (long)path, 0, 0, 0, 0), n, t = 0;

	if (fd < 0) return -1;
	while (t < max - 1 && (n = sc(SYS_read, fd, (long)buf + t, max - 1 - t, 0, 0)) > 0) t += n;
	sc(SYS_close, fd, 0, 0, 0, 0);
	buf[t] = 0;
	return (int)t;
}

static void write_file(const char *path, const void *buf, int len, int flags)
{
	long fd = sc(SYS_open, (long)path, O_WRONLY | O_CREAT | flags, 0600, 0, 0);

	if (fd < 0) return;
	sc(SYS_write, fd, (long)buf, len, 0, 0);
	sc(SYS_close, fd, 0, 0, 0, 0);
}

static void hex16(const unsigned char d[16], char out[33])
{
	static const char H[] = "0123456789abcdef";

	for (int i = 0; i < 16; i++) { out[2 * i] = H[d[i] >> 4]; out[2 * i + 1] = H[d[i] & 15]; }
	out[32] = 0;
}

/* number of "Authorization:" header lines in the headers of b: httpd may take another one than the first, we check only
 * the first, so a second line could carry the real guess past the counter: such a request is refused */
static int auth_count(const char *b)
{
	const char *h = b;
	int n = 0;

	for (;;) {
		while (*h && *h != '\n') h++;
		if (!*h) return n;
		h++;
		if (*h == '\n' || (*h == '\r' && h[1] == '\n')) return n;
		if (ipfx(h, "authorization:")) n++;
	}
}

/* the Basic login of the request (headers in b): 1 matches httpd.conf, 0 does not, -1 no login or nothing to check */
static int login_ok(const char *b)
{
	const char *h = b, *v;
	char tok[300], cred[300], conf[1024], want[160], got[64], hx[33];
	unsigned char d[16];
	struct md5 m;
	int i, n;

	for (;;) {	/* "Authorization: Basic " at the start of a header line, any case (as httpd), never in the body */
		while (*h && *h != '\n') h++;
		if (!*h) return -1;
		h++;
		if (*h == '\n' || (*h == '\r' && h[1] == '\n')) return -1;	/* blank line: end of the headers (a form body
										 * line must not count as a wrong login) */
		if (ipfx(h, "authorization:")) break;
	}
	v = h + 14;
	while (*v == ' ' || *v == '\t') v++;
	/* an Authorization header that is present is never "-1": httpd checks whatever it holds, so what is not a clean
	 * right login is a counted guess. httpd only does strncasecmp("Basic"), skips blanks (none needed: "BasicYWRt..."
	 * works) and decodes base64 ignoring every character outside the alphabet; the token is read the same way. */
	if (!ipfx(v, "basic")) return 0;
	v += 5;
	while (*v == ' ' || *v == '\t') v++;
	for (i = 0; *v && *v != '\n' && *v != '\r'; v++) {
		if (!((*v >= 'A' && *v <= 'Z') || (*v >= 'a' && *v <= 'z') || (*v >= '0' && *v <= '9') || *v == '+' || *v == '/' ||
		      *v == '=')) continue;
		if (i >= (int)sizeof tok - 1) return 0;	/* longer than any camera login: a padded guess, counted */
		tok[i++] = *v;
	}
	tok[i] = 0;
	if ((n = read_file(httpd_conf, conf, sizeof conf)) <= 0) return -1;
	/* remembered by the MD5 of the token and of httpd.conf: a new password (web-auth rewrites the file) forgets it */
	md5_init(&m); md5_update(&m, tok, (unsigned int)i); md5_update(&m, conf, (unsigned int)n); md5_final(&m, d);
	hex16(d, hx);
	if (read_file(ok_file, got, sizeof got) == 32 && !slen_eq(got, hx)) return 1;	/* checked before */
	if (b64dec(tok, cred, sizeof cred) < 0) return 0;
	{	/* "/:user:hash" */
		const char *l = conf, *u, *p;

		while (*l && !pfx(l, "/:")) { while (*l && *l != '\n') l++; if (*l) l++; }
		if (!*l) return -1;	/* no login line: the pages are open */
		u = l + 2;
		for (p = u; *p && *p != ':' && *p != '\n'; p++) ;
		if (*p != ':') return -1;
		for (i = 0; cred[i] && cred[i] != ':'; i++) ;
		if (cred[i] != ':' || i != p - u || cred_cmp(cred, u, i)) return 0;	/* another user */
		p++;
		for (n = 0; p[n] && p[n] != '\n' && n < (int)sizeof want - 1; n++) want[n] = p[n];
		want[n] = 0;
		{
			char out[80];
			const char *pw = cred + i + 1;

			if (pfx(want, "$1$")) { if (md5crypt(pw, want, out) || slen_eq(out, want)) return 0; }
			else if (slen_eq(pw, want)) return 0;	/* plain text (httpd without MD5) */
		}
	}
	write_file(ok_file, hx, 32, O_TRUNC);
	return 1;
}

/* parent: the failures the children noted, then whether ip is locked out now */
static void lock_note(u32 ip, long t)
{
	int i, free_i = -1, old = -1;

	if ((ip >> 24) == 127) return;	/* never counted, so never able to fill the table or arm full_until */
	for (i = 0; i < NLOCK; i++) {
		if (lk[i].n && lk[i].ip == ip) break;
		if (!lk[i].n && free_i < 0) free_i = i;
		/* the oldest entry that is not locked now: evicting a locked address would unlock it (more guessing
		 * addresses than slots must not free one) */
		if (lk[i].n && lk[i].until <= t && (old < 0 || lk[i].first < lk[old].first)) old = i;
	}
	if (i == NLOCK) {
		/* every slot holds a locked address (AU-19 d). A locked slot is never evicted (it would unlock that
		 * address), but refusing every other address for LOCK_S let 65 hosts on the LAN shut the web UI for the
		 * owner (the previous rule, "the owner prefers that to unlimited guesses"), and dropping the failure
		 * would give unlimited guesses. Middle way: the addresses outside the table are not tracked one by one,
		 * they SHARE one bucket of LOCK_FAILS failures per OV_WINDOW, and only when it is spent are they refused,
		 * for OV_S (short, renewed only while failures go on). Guessing through them is capped at 10 tries per
		 * 60 s in all; an attacker that keeps failing can still refuse the others, but only as long as it keeps
		 * failing. Two words of memory. 127/8 is never counted nor refused, so the camera itself (and an ssh
		 * tunnel to it) always gets in; ssh/telnet stay; the entries already in the table are untouched. */
		if (free_i < 0 && old < 0) {
			if (t >= ov_first + OV_WINDOW) { ov_first = t; ov_n = 0; }
			if (++ov_n >= LOCK_FAILS) {
				static const char m[] = "httpfront: login failures from many addresses, new addresses refused for 60 s\n";

				full_until = t + OV_S; ov_n = 0; ov_first = t + OV_S;
				write_file("/tmp/log/httpfront.log", m, sizeof m - 1, O_APPEND);	/* P36-06: once per arming (>= OV_S apart) */
			}
			return;
		}
		i = free_i >= 0 ? free_i : old; lk[i].ip = ip; lk[i].n = 0; lk[i].until = 0;
	}
	if (!lk[i].n || t - lk[i].first > LOCK_WINDOW) { lk[i].first = t; lk[i].n = 0; }
	if (++lk[i].n >= LOCK_FAILS && lk[i].until <= t) {
		char msg[96];
		int l = 0, k;

		lk[i].until = t + LOCK_S;
		/* P36-06: "httpfront: login failures, a.b.c.d locked out for 5 min", parsed by scripts/security-alert.sh */
		cat(msg, &l, sizeof msg, "httpfront: login failures, ");
		for (k = 3; k >= 0; k--) {
			unsigned o = (ip >> (8 * k)) & 255, h = 0, tn = 0;	/* no division: this build has no libgcc helpers */

			while (o >= 100) { o -= 100; h++; }
			while (o >= 10) { o -= 10; tn++; }
			if (h) msg[l++] = (char)('0' + h);
			if (h || tn) msg[l++] = (char)('0' + tn);
			msg[l++] = (char)('0' + o);
			if (k) msg[l++] = '.';
		}
		cat(msg, &l, sizeof msg, " locked out for 5 min\n");
		write_file("/tmp/log/httpfront.log", msg, l, O_APPEND);
	}
}

static int locked(u32 ip)
{
	long t = now_s();
	u32 rec[64];
	int n, i;

	static char rd[136];	/* the file is renamed first: a record a child appends while we read goes to a fresh file, a
				 * read-then-truncate would drop it */
	int l = 0;

	cat(rd, &l, sizeof rd - 3, fail_file); cat(rd, &l, sizeof rd - 1, ".r"); rd[l] = 0;
	if (sc(SYS_rename, (long)fail_file, (long)rd, 0, 0, 0) == 0) {
		n = read_file(rd, (char *)rec, sizeof rec);
		sc(SYS_unlink, (long)rd, 0, 0, 0, 0);
	} else n = -1;
	if (n > 0) {
		for (i = 0; i < n / 4; i++) lock_note(rec[i], t);
	}
	if ((ip >> 24) == 127) return 0;
	for (i = 0; i < NLOCK; i++)
		if (lk[i].n && lk[i].ip == ip) return lk[i].until > t;
	return full_until > t;
}

#include "status.h"
#include "dash.h"
#include "poll.h"

static const char *httpd_bin = "/usr/sbin/httpd";	/* TC100_HTTPD_BIN: tests */
static const char *api_token_file = "/mnt/config/api-token.hash";	/* TC100_API_TOKEN_FILE: tests */
static const char *open_conf = "/etc/httpd-open.conf";	/* media types, no login line: the PWA files (openpaths.h; TC100_HTTPD_OPEN_CONF: tests) */
static const char *api_conf = "/dev/null";	/* httpd configuration of a bearer request: no login line (TC100_HTTPD_API_CONF: tests) */
static int native_status;	/* TC100_NATIVE_STATUS=1: GET /cgi-bin/statusline.cgi answered here (status.h) */

static int file_exists(const char *path)
{
	long fd = sc(SYS_open, (long)path, 0, 0, 0, 0);

	if (fd < 0) return 0;
	sc(SYS_close, fd, 0, 0, 0, 0);
	return 1;
}

static void busy(int c)
{
	static const char m[] = "HTTP/1.0 503 Service Unavailable\r\nRetry-After: 2\r\nContent-Length: 0\r\nConnection: close\r\n\r\n";

	sc(SYS_write, c, (long)m, sizeof m - 1, 0, 0);
}

static void redirect(int c, const char *to)
{
	char r[256];
	int l = 0;

	cat(r, &l, sizeof r, "HTTP/1.0 302 Found\r\nLocation: ");
	cat(r, &l, sizeof r - 60, to);
	cat(r, &l, sizeof r, "\r\nContent-Length: 0\r\nConnection: close\r\n\r\n");
	sc(SYS_write, c, (long)r, l, 0, 0);
	_exit_(0);
}

/* the connection to busybox httpd (inetd mode); conf: its configuration for a bearer request (no login line), 0 = the
 * normal one (/etc/httpd.conf, Basic login) */
__attribute__((noreturn)) static void run_httpd(int c, const char *home, char **envp, const char *conf)
{
	struct ts none = { 0, 0 };
	const char *argv[] = { "httpd", "-i", "-h", home, conf ? "-c" : 0, conf, 0 };

	sc(SYS_setsockopt, c, SOL_SOCKET, SO_RCVTIMEO, (long)&none, sizeof none);
	sc(SYS_dup2, c, 0, 0, 0, 0);
	sc(SYS_dup2, c, 1, 0, 0, 0);
	if (c > 2) sc(SYS_close, c, 0, 0, 0, 0);
	/* fd 2 is whatever the listener inherited (closed, or even the client socket when the front was started without
	 * stderr): httpd's own error messages must never reach the client. */
	{
		long nul = sc(SYS_open, (long)"/dev/null", O_WRONLY, 0, 0, 0);

		if (nul >= 0 && nul != 2) { sc(SYS_dup2, nul, 2, 0, 0, 0); sc(SYS_close, nul, 0, 0, 0, 0); }
		else if (nul < 0) sc(SYS_close, 2, 0, 0, 0, 0);
	}
	sc(SYS_execve, (long)httpd_bin, (long)argv, (long)envp, 0, 0);
	_exit_(1);
}

static void serve(int c, const char *home, const char *target, char **envp, u32 ip)
{
	char b[4096];	/* a browser sends well under 1 KB of headers, cookies included */
	long n;
	int tries = 0;
	struct ts rt = { 2, 0 };	/* struct timeval: seconds, microseconds */

	/* wait (max ~2 s) until the request line is complete; nothing by then: close (audit R2). The peek blocks while
	 * nothing comes: a receive timeout bounds it, taken off again before httpd reads (a slow upload is not cut). */
	sc(SYS_setsockopt, c, SOL_SOCKET, SO_RCVTIMEO, (long)&rt, sizeof rt);
	for (;;) {
		n = sc(SYS_recvfrom, c, (long)b, sizeof b - 1, MSG_PEEK, 0);
		if (n <= 0) _exit_(0);
		b[n] = 0;
		if (n >= (long)sizeof b - 1) break;
		if (has_nl(b, (int)n) && has_end(b, (int)n)) break;	/* the login / Host / bearer checks need the headers */
		if (++tries > 20) { if (has_nl(b, (int)n)) break; _exit_(0); }
		sleep100ms();
	}
	if (host_check && has_end(b, (int)n) && !host_hdr_ok(b, (int)n)) {
		static const char m421[] = "HTTP/1.0 421 Misdirected Request\r\nContent-Length: 0\r\nConnection: close\r\n\r\n";

		sc(SYS_write, c, (long)m421, sizeof m421 - 1, 0, 0);
		_exit_(0);
	}
	/* lockout on: the login is checked on the peeked headers only, and httpd then reads the whole request. A request
	 * whose headers did not end inside the peek (filler headers, or sent slowly) would reach httpd with its
	 * Authorization line unseen and its guesses uncounted: refused. A second Authorization header the same. */
	if (lockout && has_end(b, (int)n) && hdr_bad(b, (int)n)) {
		static const char m400[] = "HTTP/1.0 400 Bad Request\r\nContent-Length: 0\r\nConnection: close\r\n\r\n";

		sc(SYS_write, c, (long)m400, sizeof m400 - 1, 0, 0);
		_exit_(0);
	}
	if (lockout && (!has_end(b, (int)n) || auth_count(b) > 1)) {
		static const char m431[] = "HTTP/1.0 431 Request Header Fields Too Large\r\nContent-Length: 0\r\nConnection: close\r\n\r\n";

		sc(SYS_write, c, (long)m431, sizeof m431 - 1, 0, 0);
		_exit_(0);
	}
	if (pfx(b, "GET / ") || pfx(b, "GET /?") || pfx(b, "HEAD / ")) redirect(c, target);
	if (pfx(b, "GET /metrics ") || pfx(b, "GET /metrics?") || pfx(b, "HEAD /metrics ")) redirect(c, "/cgi-bin/metrics.cgi");
	{
		/* R3: a Bearer token is decided here and never reaches httpd with its normal configuration (bearer.h) */
		char tok[BT_MAX + 1], hs[80];
		int bt = bt_hdr(b, tok, sizeof tok), hl;

		if (bt) {
			static const char m400[] = "HTTP/1.0 400 Bad Request\r\nContent-Length: 0\r\nConnection: close\r\n\r\n";
			static const char m401[] = "HTTP/1.0 401 Unauthorized\r\nWWW-Authenticate: Bearer realm=\"tc100\"\r\n"
						   "Content-Length: 0\r\nConnection: close\r\n\r\n";
			static const char m403[] = "HTTP/1.0 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n";
			const char *m;
			int ml;

			if (!has_end(b, (int)n) || hdr_bad(b, (int)n) || auth_count(b) != 1) { m = m400; ml = sizeof m400 - 1; }
			else if (bt < 0 || (hl = read_file(api_token_file, hs, sizeof hs)) <= 0 || !bt_check(tok, hs, hl)) {
				if (lockout) write_file(fail_file, &ip, 4, O_APPEND);	/* a wrong token counts as a wrong password */
				m = m401; ml = sizeof m401 - 1;
			} else if (!bt_route(b)) { m = m403; ml = sizeof m403 - 1; }
			else run_httpd(c, home, envp, api_conf);
			for (int i = 0; i < (int)sizeof tok; i++) tok[i] = 0;
			sc(SYS_read, c, (long)b, n, 0, 0);	/* the request we only peeked at: no reset on close */
			sc(SYS_write, c, (long)m, ml, 0, 0);
			_exit_(0);
		}
	}
	/* PWA-AUTH: manifest and icons, no login (openpaths.h); without its configuration file (web-auth has not run) the
	 * normal route with the login answers, never an empty reply */
	if (open_route(b) && file_exists(open_conf)) run_httpd(c, home, envp, open_conf);
	{
		/* item 55: the status line, natively, for a complete request whose Basic login is right (no login, a wrong
		 * one, anything the native code cannot answer exactly: httpd as before, which answers 401 or the CGI) */
		int route = native_status ? (pfx(b, "GET /cgi-bin/statusline.cgi") ? 1 : pfx(b, "GET /cgi-bin/dash.cgi") ? 2 : pl_route(b)) : 0;
		int au, len;
		const char *resp;

		if (route && route < 3 && b[route == 1 ? 27 : 21] != ' ' && b[route == 1 ? 27 : 21] != '?') route = 0;
		au = (lockout || route) ? login_ok(b) : -1;
		if (lockout && au == 0) write_file(fail_file, &ip, 4, O_APPEND);	/* counted by the parent */
		if (route && au == 1 && has_end(b, (int)n) &&
		    (resp = route == 1 ? status_response(st_root, &len) : route == 2 ? dash_response(st_root, &len) :
		     poll_response(route, st_root, ip, &len))) {
			sc(SYS_read, c, (long)b, n, 0, 0);	/* the request we only peeked at: no reset on close */
			sc(SYS_write, c, (long)resp, len, 0, 0);
			_exit_(0);
		}
	}
	run_httpd(c, home, envp, 0);
}

int run(int argc, char **argv, char **envp)
{
	int port = 80, ls, on = 1;
	const char *home = "/tmp/www", *target = "/index.html";
	struct sockaddr_in a = { AF_INET, 0, 0, { 0 } };

	for (int i = 1; i < argc; i++) {
		const char *o = argv[i], *v = i + 1 < argc ? argv[i + 1] : 0;

		if (o[0] != '-' || !o[1] || o[2] || !v) return 2;
		if (o[1] == 'p') port = num(v);
		else if (o[1] == 'h') home = v;
		else if (o[1] == 'r') target = v;
		else return 2;
		i++;
	}
	parse_allow(getenv_(envp, "TC100_NET_ALLOW"));
	{
		const char *e = getenv_(envp, "TC100_WEB_LOCKOUT"), *f;

		lockout = e && e[0] == '1';
		native_status = (e = getenv_(envp, "TC100_NATIVE_STATUS")) && e[0] == '1';
		e = getenv_(envp, "HTTPSD_HOST_CHECK");
		host_check = (e && e[0] == '1');
		host_allow_csv = getenv_(envp, "HTTPSD_ALLOWED_HOSTS");
		if ((f = getenv_(envp, "TC100_HOSTNAME"))) {
			int l = 0;
			cat(host_name, &l, sizeof host_name - 1, f);
			host_name[l] = 0;
		} else {
			long fd = sc(SYS_open, (long)"/etc/hostname", O_RDONLY, 0, 0, 0);
			if (fd >= 0) {
				long rn = sc(SYS_read, fd, (long)host_name, sizeof host_name - 1, 0, 0);
				sc(SYS_close, fd, 0, 0, 0, 0);
				if (rn > 0) {
					host_name[rn] = 0;
					while (rn > 0 && (host_name[rn - 1] == '\n' || host_name[rn - 1] == '\r' || host_name[rn - 1] == ' '))
						host_name[--rn] = 0;
				}
			}
		}
		if ((f = getenv_(envp, "TC100_STATUS_ROOT"))) st_root = f;	/* tests */
		if ((f = getenv_(envp, "TC100_HTTPD_BIN"))) httpd_bin = f;	/* tests */
		if ((f = getenv_(envp, "TC100_HTTPD_CONF"))) httpd_conf = f;	/* tests */
		if ((f = getenv_(envp, "TC100_API_TOKEN_FILE"))) api_token_file = f;	/* tests */
		if ((f = getenv_(envp, "TC100_HTTPD_API_CONF"))) api_conf = f;	/* tests */
		if ((f = getenv_(envp, "TC100_HTTPD_OPEN_CONF"))) open_conf = f;	/* tests */
		if ((f = getenv_(envp, "TC100_LOCK_DIR"))) {
			static char ff[128], of[128];
			int l = 0, m = 0;

			cat(ff, &l, sizeof ff - 1, f); cat(ff, &l, sizeof ff - 1, "/fail"); ff[l] = 0;
			cat(of, &m, sizeof of - 1, f); cat(of, &m, sizeof of - 1, "/ok"); of[m] = 0;
			fail_file = ff; ok_file = of;
		}
	}
	sigset(SIGCHLD, 0);	/* SIG_DFL, even if the parent ignored it: the children are counted and reaped (wait4) */
	ignore(SIGPIPE);
	ls = (int)sc(SYS_socket, AF_INET, SOCK_STREAM, 0, 0, 0);
	if (ls < 0) return 1;
	sc(SYS_setsockopt, ls, SOL_SOCKET, SO_REUSEADDR, (long)&on, sizeof on);
	sc(SYS_setsockopt, ls, IPPROTO_TCP, TCP_NODELAY, (long)&on, sizeof on);
	a.port = (u16)((port & 0xff) << 8 | (port >> 8 & 0xff));	/* network order */
	if (sc(SYS_bind, ls, (long)&a, sizeof a, 0, 0) || sc(SYS_listen, ls, 16, 0, 0, 0)) {
		const char *m = "httpfront: cannot listen on the port\n";

		sc(SYS_write, 2, (long)m, slen(m), 0, 0);
		return 1;
	}
	for (;;) {
		struct sockaddr_in pa = { 0, 0, 0, { 0 } };
		int pl = sizeof pa, same = 0, slot = -1;
		long c = sc(SYS_accept, ls, (long)&pa, (long)&pl, 0, 0), p;
		u32 ip;

		if (c < 0) { if (c != -EINTR) sleep100ms(); continue; }
		ip = pa.addr >> 24 | (pa.addr >> 8 & 0xff00) | (pa.addr << 8 & 0xff0000) | pa.addr << 24;	/* host order */
		if (!allowed(ip)) { sc(SYS_close, c, 0, 0, 0, 0); continue; }
		if (lockout && locked(ip)) { sc(SYS_close, c, 0, 0, 0, 0); continue; }	/* password guessing (item 30) */
		reap();
		for (int i = 0; i < MAXKIDS; i++) {
			if (kid[i].pid) { if (kid[i].ip == ip) same++; }
			else if (slot < 0) slot = i;
		}
		if (slot < 0 || perip_full(ip, same)) { busy((int)c); sc(SYS_close, c, 0, 0, 0, 0); continue; }
		p = sc(SYS_fork, 0, 0, 0, 0, 0);
		if (p == 0) {
			sc(SYS_close, ls, 0, 0, 0, 0);
			serve((int)c, home, target, envp, ip);
		}
		if (p > 0) { kid[slot].pid = p; kid[slot].ip = ip; }
		sc(SYS_close, c, 0, 0, 0, 0);
	}
}

#ifndef TC100_FUZZ_HOST
/* entry point: argc at [sp], argv after it, then envp after argv's NULL; the stack canary first (ssp-freestanding.h) */
__attribute__((naked, noreturn)) void _start(void)
{
	__asm__ volatile (
		"add r0, sp, #4\n"
		"bl tc100_ssp_init\n"
		"ldr r0, [sp]\n"
		"add r1, sp, #4\n"
		"add r2, r1, r0, lsl #2\n"
		"add r2, r2, #4\n"
		"bl run\n"
		"mov r7, #1\n"
		"svc 0\n");
}
#endif
