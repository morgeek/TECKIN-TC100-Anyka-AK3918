#include "rtsp_internal.h"

static const char b64t[] = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";

int b64(char *o, const unsigned char *d, int n)
{
	int i, k = 0;

	for (i = 0; i + 2 < n; i += 3) {
		o[k++] = b64t[d[i] >> 2];
		o[k++] = b64t[((d[i] & 3) << 4) | (d[i + 1] >> 4)];
		o[k++] = b64t[((d[i + 1] & 15) << 2) | (d[i + 2] >> 6)];
		o[k++] = b64t[d[i + 2] & 63];
	}
	if (n - i == 1) {
		o[k++] = b64t[d[i] >> 2];
		o[k++] = b64t[(d[i] & 3) << 4];
		o[k++] = '='; o[k++] = '=';
	} else if (n - i == 2) {
		o[k++] = b64t[d[i] >> 2];
		o[k++] = b64t[((d[i] & 3) << 4) | (d[i + 1] >> 4)];
		o[k++] = b64t[(d[i + 1] & 15) << 2];
		o[k++] = '=';
	}
	o[k] = 0;
	return k;
}

/* ---- MD5 (for RTSP Digest) and Base64 decoding (for Basic) ---- */
struct md5 { uint32_t a, b, c, d; uint64_t n; unsigned char buf[64]; };

static const uint32_t K5[64] = {
	0xd76aa478, 0xe8c7b756, 0x242070db, 0xc1bdceee, 0xf57c0faf, 0x4787c62a, 0xa8304613, 0xfd469501,
	0x698098d8, 0x8b44f7af, 0xffff5bb1, 0x895cd7be, 0x6b901122, 0xfd987193, 0xa679438e, 0x49b40821,
	0xf61e2562, 0xc040b340, 0x265e5a51, 0xe9b6c7aa, 0xd62f105d, 0x02441453, 0xd8a1e681, 0xe7d3fbc8,
	0x21e1cde6, 0xc33707d6, 0xf4d50d87, 0x455a14ed, 0xa9e3e905, 0xfcefa3f8, 0x676f02d9, 0x8d2a4c8a,
	0xfffa3942, 0x8771f681, 0x6d9d6122, 0xfde5380c, 0xa4beea44, 0x4bdecfa9, 0xf6bb4b60, 0xbebfbc70,
	0x289b7ec6, 0xeaa127fa, 0xd4ef3085, 0x04881d05, 0xd9d4d039, 0xe6db99e5, 0x1fa27cf8, 0xc4ac5665,
	0xf4292244, 0x432aff97, 0xab9423a7, 0xfc93a039, 0x655b59c3, 0x8f0ccc92, 0xffeff47d, 0x85845dd1,
	0x6fa87e4f, 0xfe2ce6e0, 0xa3014314, 0x4e0811a1, 0xf7537e82, 0xbd3af235, 0x2ad7d2bb, 0xeb86d391 };
static const unsigned char R5[64] = {
	7, 12, 17, 22, 7, 12, 17, 22, 7, 12, 17, 22, 7, 12, 17, 22, 5, 9, 14, 20, 5, 9, 14, 20, 5, 9, 14, 20, 5, 9, 14, 20,
	4, 11, 16, 23, 4, 11, 16, 23, 4, 11, 16, 23, 4, 11, 16, 23, 6, 10, 15, 21, 6, 10, 15, 21, 6, 10, 15, 21, 6, 10, 15, 21 };

static void md5_block(struct md5 *m, const unsigned char *p)
{
	uint32_t w[16], a = m->a, b = m->b, c = m->c, d = m->d;
	int i;

	for (i = 0; i < 16; i++) w[i] = p[i * 4] | p[i * 4 + 1] << 8 | p[i * 4 + 2] << 16 | (uint32_t)p[i * 4 + 3] << 24;
	for (i = 0; i < 64; i++) {
		uint32_t f, t;
		int g;

		if (i < 16) { f = (b & c) | (~b & d); g = i; }
		else if (i < 32) { f = (d & b) | (~d & c); g = (5 * i + 1) & 15; }
		else if (i < 48) { f = b ^ c ^ d; g = (3 * i + 5) & 15; }
		else { f = c ^ (b | ~d); g = (7 * i) & 15; }
		t = d; d = c; c = b;
		f = a + f + K5[i] + w[g];
		b = b + ((f << R5[i]) | (f >> (32 - R5[i])));
		a = t;
	}
	m->a += a; m->b += b; m->c += c; m->d += d;
}

static void md5_init(struct md5 *m) { m->a = 0x67452301; m->b = 0xefcdab89; m->c = 0x98badcfe; m->d = 0x10325476; m->n = 0; }

static void md5_add(struct md5 *m, const void *d, size_t n)
{
	const unsigned char *p = d;

	while (n--) {
		m->buf[m->n++ & 63] = *p++;
		if (!(m->n & 63)) md5_block(m, m->buf);
	}
}

static void md5_hex(struct md5 *m, char *out)
{
	uint64_t bits = m->n * 8;
	unsigned char z = 0x80, pad = 0, r[16];
	uint32_t v[4];
	int i;

	md5_add(m, &z, 1);
	while ((m->n & 63) != 56) md5_add(m, &pad, 1);
	for (i = 0; i < 8; i++) { unsigned char c = bits >> (8 * i); md5_add(m, &c, 1); }
	v[0] = m->a; v[1] = m->b; v[2] = m->c; v[3] = m->d;
	for (i = 0; i < 16; i++) r[i] = v[i / 4] >> (8 * (i % 4));
	for (i = 0; i < 16; i++) { out[i * 2] = "0123456789abcdef"[r[i] >> 4]; out[i * 2 + 1] = "0123456789abcdef"[r[i] & 15]; }
	out[32] = 0;
}

static void md5s(char *out, int n, const char *a, const char *b, const char *c)
{
	struct md5 m;
	const char *p[3] = { a, b, c };

	md5_init(&m);
	for (int i = 0; i < n; i++) {
		if (i) md5_add(&m, ":", 1);
		md5_add(&m, p[i], strlen(p[i]));
	}
	md5_hex(&m, out);
}

static int b64dec(char *o, int osz, const char *s)
{
	int k = 0, bits = 0;
	unsigned acc = 0;

	for (; *s && *s != '='; s++) {
		const char *q = strchr(b64t, *s);

		if (!q) continue;
		acc = (acc << 6 | (unsigned)(q - b64t)) & 0xffffu; bits += 6;	/* masked: only the last 16 bits are ever read */
		if (bits >= 8) { bits -= 8; if (k < osz - 1) o[k++] = (acc >> bits) & 255; }
	}
	o[k] = 0;
	return k;
}

/* ---- authentication: user and password from a file (one password for the camera); none = open ---- */
char au_user[64] = "root", au_pass[128];
int au_on;

static int field(const char *h, const char *key, char *o, int osz)
{
	const char *p = strstr(h, key);
	int n = 0;

	/* the name must start a token: "nonce=" is also inside "cnonce=", and "uri=" can sit inside another value */
	while (p && p > h && p[-1] != ',' && p[-1] != ' ' && p[-1] != '\t' && p[-1] != '\r' && p[-1] != '\n') p = strstr(p + 1, key);
	if (!p) return 0;
	p += strlen(key);
	if (*p == '"') { p++; while (*p && *p != '"' && n < osz - 1) o[n++] = *p++; }
	else while (*p && *p != ',' && *p != ' ' && *p != '\r' && n < osz - 1) o[n++] = *p++;
	o[n] = 0;
	return 1;
}

/* the same comparison time whatever the first differing byte (a LAN host timing the password check) */
static int ct_eq(const char *a, const char *b)
{
	size_t la = strlen(a), lb = strlen(b), n = la > lb ? la : lb;
	unsigned d = (unsigned)(la ^ lb);

	for (size_t i = 0; i < n; i++) d |= (unsigned)((unsigned char)(i < la ? a[i] : 0) ^ (unsigned char)(i < lb ? b[i] : 0));
	return d == 0;
}

/* the path of an RTSP URL: "rtsp://host:port/video0/track1" and "/video0/track1" give the same; one trailing '/' is ignored */
static void url_path(const char *u, char *o, int osz)
{
	int n;

	if (!strncasecmp(u, "rtsp://", 7)) { u += 7; while (*u && *u != '/') u++; }
	snprintf(o, osz, "%s", *u ? u : "/");
	n = (int)strlen(o);
	if (n > 1 && o[n - 1] == '/') o[n - 1] = 0;
}

/* live555 (VLC) computes uri= from its base URL for every method: the request path may be the uri path or below it,
 * at a '/' boundary ("/video0/" covers "/video0/track1", never "/video01" or "/video1") */
static int uri_covers(const char *u, const char *r)
{
	size_t n = strlen(u);

	if (!strcmp(u, r)) return 1;
	return !strncmp(u, r, n) && (n == 1 || r[n] == '/');
}

/* Digest nonces: random per connection (a key read from /dev/urandom at start, a counter, the clock), never repeated */
static unsigned char au_key[16];
static unsigned long long au_ctr;

void au_rand_init(void)
{
	FILE *f = fopen("/dev/urandom", "r");
	size_t n = f ? fread(au_key, 1, sizeof au_key, f) : 0;
	struct timespec ts;

	if (f) fclose(f);
	clock_gettime(CLOCK_MONOTONIC, &ts);	/* never the only source: also mixed in when the device is there */
	au_key[0] ^= (unsigned char)ts.tv_nsec; au_key[1] ^= (unsigned char)(ts.tv_nsec >> 8);
	au_key[2] ^= (unsigned char)getpid(); au_key[3] ^= (unsigned char)(time(NULL) >> 3);
	if (n < sizeof au_key) LOG("tc100_rtsp: no /dev/urandom: Digest nonces are weaker\n");
}

void au_nonce(char *out)	/* out: 33 bytes */
{
	struct md5 m;
	unsigned long long ctr = ++au_ctr;
	time_t t = time(NULL);
	struct timespec ts;

	clock_gettime(CLOCK_MONOTONIC, &ts);
	md5_init(&m);
	md5_add(&m, au_key, sizeof au_key); md5_add(&m, &ctr, sizeof ctr); md5_add(&m, &t, sizeof t); md5_add(&m, &ts, sizeof ts);
	md5_hex(&m, out);
}

/* url: the request-line URL; a Digest uri= for another one is refused (a captured response was good for any URL) */
int auth_ok(const char *req, const char *method, const char *url, const char *nonce)
{
	char a[512];

	if (!au_on) return 1;
	if (!hdr(req, "Authorization", a, sizeof a)) return 0;
	if (!strncasecmp(a, "Basic ", 6)) {
		char d[200], want[200];
		int ok;

		b64dec(d, sizeof d, a + 6);
		snprintf(want, sizeof want, "%s:%s", au_user, au_pass);
		ok = ct_eq(d, want);
		memset(d, 0, sizeof d);
		return ok;
	}
	if (!strncasecmp(a, "Digest ", 7)) {
		char u[64], n[64], uri[256], resp[40], ha1[33], ha2[33], exp[33], p1[256], p2[256];

		if (!field(a, "username=", u, sizeof u) || !field(a, "nonce=", n, sizeof n) ||
		    !field(a, "uri=", uri, sizeof uri) || !field(a, "response=", resp, sizeof resp))
			return 0;
		url_path(uri, p1, sizeof p1); url_path(url, p2, sizeof p2);
		if (!nonce[0] || !ct_eq(u, au_user) || !ct_eq(n, nonce) || !uri_covers(p1, p2)) return 0;
		md5s(ha1, 3, au_user, "TC100", au_pass);
		md5s(ha2, 2, method, uri, "");
		{
			struct md5 m;

			md5_init(&m);
			md5_add(&m, ha1, 32); md5_add(&m, ":", 1); md5_add(&m, n, strlen(n)); md5_add(&m, ":", 1); md5_add(&m, ha2, 32);
			md5_hex(&m, exp);
		}
		return ct_eq(exp, resp);
	}
	return 0;
}

/* wrong logins counted per source address (as src/onvifd): FAIL_MAX within a minute refuse that address for the rest of
 * its minute; 127/8 (the WHEP gateway, live.cgi, the recorder) is neither counted nor limited, and other addresses are
 * never affected. TC100_TEST_NO_EXEMPT=1 (host test build only) treats 127/8 like any address, to test with it. */
#define FAIL_MAX 20
#define FAIL_SLOTS 32
int perip_max = 3;	/* RTSP_PERIP (rtsp.env), 1..MAXCLI: concurrent connections from one source address */
static struct { uint32_t ip; int n; time_t t0; } g_fail[FAIL_SLOTS];
int no_exempt;

int ip_exempt(uint32_t ip_net)
{
	return !no_exempt && (ntohl(ip_net) >> 24) == 127;
}

static int fail_find(uint32_t ip, time_t t)
{
	for (int i = 0; i < FAIL_SLOTS; i++)
		if (g_fail[i].n && g_fail[i].ip == ip) {
			if (t - g_fail[i].t0 > 60) { g_fail[i].n = 0; return -1; }
			return i;
		}
	return -1;
}

int fail_locked(uint32_t ip, time_t t)
{
	int i = fail_find(ip, t);

	return !ip_exempt(ip) && i >= 0 && g_fail[i].n >= FAIL_MAX;
}

void fail_note(uint32_t ip, time_t t)
{
	int i = fail_find(ip, t), o = -1;

	if (ip_exempt(ip)) return;
	if (i < 0) {	/* a free or expired slot, else the oldest one not locked (a locked address is never evicted:
			 * cycling through more addresses than slots must not unlock one) */
		for (i = 0; i < FAIL_SLOTS && g_fail[i].n && t - g_fail[i].t0 <= 60; i++)
			if (g_fail[i].n < FAIL_MAX && (o < 0 || g_fail[i].t0 < g_fail[o].t0)) o = i;
		if (i == FAIL_SLOTS) {
			if (o < 0) return;	/* every slot holds a locked address */
			i = o;
		}
		g_fail[i].ip = ip; g_fail[i].n = 0; g_fail[i].t0 = t;
	}
	g_fail[i].n++;
}

/* ---- allowed networks: TC100_NET_ALLOW="a.b.c.d/n ..." (boot.conf NET_LAN_ONLY, rtsp-launch.sh); empty or missing:
 * no filter, never a camera its owner cannot reach; 127/8 always (the recorder, live.cgi) ---- */
#define MAXNET 16
static uint32_t net_a[MAXNET], net_m[MAXNET];
static int nnet;

/* "a.b.c.d/n a.b.c.d ..." read by hand: no sscanf (glibc 2.38 headers redirect it to __isoc23_sscanf, which the
 * camera's uClibc lacks); an unreadable entry is skipped, as libnetacl */
void net_init(void)
{
	const char *s = getenv("TC100_NET_ALLOW");

	while (s && *s && nnet < MAXNET) {
		uint32_t a = 0;
		int ok = 1, bits = 32, i;

		while (*s == ' ') s++;
		if (!*s) break;
		for (i = 0; i < 4 && ok; i++) {
			int v = 0, d = 0;

			while (*s >= '0' && *s <= '9' && d < 4) { v = v * 10 + *s++ - '0'; d++; }
			if (!d || v > 255) ok = 0;
			a = a << 8 | (uint32_t)v;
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
			uint32_t m = bits ? 0xffffffffu << (32 - bits) : 0;

			net_a[nnet] = a & m;
			net_m[nnet++] = m;
		}
		while (*s && *s != ' ') s++;
	}
	if (nnet) LOG("rtsp: local networks only (%d allowed)\n", nnet);
}

int net_allowed(uint32_t ip)
{
	if (!nnet || ip >> 24 == 127) return 1;
	for (int i = 0; i < nnet; i++)
		if ((ip & net_m[i]) == net_a[i]) return 1;
	return 0;
}
