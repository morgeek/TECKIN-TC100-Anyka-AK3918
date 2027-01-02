/*
 * tc100-fetch: a small curl-compatible HTTP / HTTPS client (flash item F3).
 *
 * It implements exactly the curl options the camera's scripts use (docs/linux-port/a-faire-implementeur.md F3):
 *   -s -S -f -m -o -w '%{http_code}' -D -I -X -H -d --data-binary -T -u -k -L
 *   --connect-timeout --cacert --max-redirs --aws-sigv4 (and -4, --http1.1, -N, which change nothing here);
 *   TC100_FETCH_USER in the environment stands for -u (out of the process list, audit DA-11)
 * IPv4 only (the kernel has no IPv6), HTTP/1.1 with "Connection: close", HTTPS through Mbed TLS with the
 * certificate chain and the host name verified, SNI sent.
 *
 * Anything else (another option, rtsp://, mqtt://, an IPv6 literal, -F, -d @file ...) is refused with exit code 2
 * and the reason, logged once in /tmp/logs/tc100-fetch.log: it never fails silently. curl itself left the image in
 * 3.5.0 (roadmap R2, docs/linux-port/upgrade-3.5/mbedtls4.md); until then it was run instead. Exit codes and error
 * texts follow curl's.
 *
 * [p36-07] --aws-sigv4 "aws:amz:REGION:SERVICE" (curl's syntax): the request is signed with AWS Signature Version 4
 * (S3, MinIO, Garage...) with the "ACCESS_KEY:SECRET_KEY" of -u / TC100_FETCH_USER instead of Basic authentication;
 * for the s3 service the SHA-256 of the body is sent and signed (x-amz-content-sha256). The signature needs a set clock.
 * Network-facing parser: the response header block is limited to HDR_MAX bytes, a chunk-size line to 80, a
 * Content-Length to 18 digits, redirects to MAX_REDIR. No heap allocation in this file: fixed buffers only.
 * Build: cc -Os -o tc100-fetch tc100_fetch.c -lmbedtls -lmbedx509 -lmbedcrypto
 *   -DFETCH_NO_TLS: HTTP only, https:// URLs are refused (host tests without Mbed TLS).
 */
#define _GNU_SOURCE
#include <ctype.h>
#include <errno.h>
#include <fcntl.h>
#include <netdb.h>
#include <netinet/in.h>
#include <signal.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/time.h>
#include <time.h>
#include <unistd.h>

#ifndef FETCH_NO_TLS
#include "tc100_tls.h"	/* Mbed TLS 3.6 LTS and 4.x: RNG, the required mechanisms */
#include "mbedtls/x509_crt.h"
/* a client also meets RSA certificates (most public CAs): their signatures must verify */
#if !defined(PSA_WANT_KEY_TYPE_RSA_PUBLIC_KEY) || !defined(PSA_WANT_ALG_RSA_PKCS1V15_SIGN) || !defined(PSA_WANT_ALG_RSA_PSS)
#error "tc100-fetch: Mbed TLS without RSA signature verification"
#endif
#endif

#ifndef MSG_NOSIGNAL
#define MSG_NOSIGNAL 0
#endif

#define HDR_MAX 16384	/* response header block, also the read buffer */
#define REQ_MAX 16384	/* request header block */
#define URL_MAX 4096
#define MAX_HDRS 32
#define MAX_REDIR 20	/* hard cap of --max-redirs (curl: 50 by default) */
#define DEF_REDIR 10
#define DEF_CONNECT_S 300	/* curl's default connect timeout */
#define DEF_CA "/mnt/ext/etc/ssl/certs/ca-certificates.crt"
#define DEF_CA2 "/etc/ssl/certs/ca-certificates.crt"

/* ---- options ---- */
static struct {
	int silent, showerr, fail, head, insecure, follow, maxredir;
	double maxtime, ctimeout;
	const char *out, *dumph, *wfmt, *method, *user, *cacert, *url;
	const char *data, *datafile, *upfile;
	size_t datalen;
	int sigv4;			/* [p36-07] --aws-sigv4 */
	char region[32], service[32];
	const char *hdrs[MAX_HDRS];
	int nh;
} O;

static int g_loc_overflow;	/* a Location header that did not fit */
static int g_httpcode;	/* last status, 0 = none: -w prints 000 */
static unsigned long long g_got;
static struct timespec g_t0;
static int g_outfd = -1, g_dumpfd = -1;

/* ---- what this client does not do ---- */
static void log_once(const char *why)
{
	char line[256], old[4096];
	const char *p = getenv("TC100_FETCH_LOG");
	int fd, n = 0;
	if (!p)
		p = "/tmp/logs/tc100-fetch.log";
	snprintf(line, sizeof line, "unsupported: %s\n", why);
	fd = open(p, O_RDWR | O_CREAT | O_APPEND, 0644);
	if (fd < 0)
		return;
	if (lseek(fd, 0, SEEK_SET) == 0)
		n = (int)read(fd, old, sizeof old - 1);
	if (n < 0)
		n = 0;
	old[n] = 0;
	if (!strstr(old, line) && n < (int)sizeof old - 1) {
		if (write(fd, line, strlen(line)) < 0) { /* best effort */ }
	}
	close(fd);
}

/* curl's "failed to initialize" (2): there is no other client to hand the request to since curl left the image */
static void unsupported(const char *why)
{
	log_once(why);
	if (!O.silent)	/* with -s nothing may reach stderr: config_exchange.cgi reads it with 2>&1 */
		fprintf(stderr, "tc100-fetch: %s: not supported\n", why);
	exit(2);
}

/* ---- errors, -w ---- */
static void wr1(const char *p, size_t n)
{
	if (write(1, p, n) < 0) { /* nothing more to do */ }
}

/* the -w text with the status filled in; no libc call, so the timer handler can use it too */
static size_t render_w(char *o, size_t max)
{
	const char *f = O.wfmt;
	size_t n = 0;
	if (!f)
		return 0;
	for (; *f && n + 4 < max; f++) {
		if (*f == '%' && f[1] == '{') {
			int c = g_httpcode;
			o[n++] = (char)('0' + (c / 100) % 10);
			o[n++] = (char)('0' + (c / 10) % 10);
			o[n++] = (char)('0' + c % 10);
			while (*f && *f != '}')
				f++;
			if (!*f)
				break;
		} else if (*f == '%' && f[1] == '%') {
			o[n++] = '%';
			f++;
		} else if (*f == '\\' && f[1]) {
			o[n++] = f[1] == 'n' ? '\n' : f[1] == 'r' ? '\r' : f[1] == 't' ? '\t' : f[1];
			f++;
		} else
			o[n++] = *f;
	}
	return n;
}

static void print_w(void)
{
	char b[512];
	size_t n = render_w(b, sizeof b);
	if (n)
		wr1(b, n);
}

static void die(int code, const char *fmt, ...)
{
	if (!O.silent || O.showerr) {
		char m[256];
		va_list ap;
		va_start(ap, fmt);
		vsnprintf(m, sizeof m, fmt, ap);
		va_end(ap);
		fprintf(stderr, "curl: (%d) %s\n", code, m);
	}
	print_w();
	exit(code);
}

static long elapsed_ms(void)
{
	struct timespec t;
	clock_gettime(CLOCK_MONOTONIC, &t);
	return (long)((t.tv_sec - g_t0.tv_sec) * 1000 + (t.tv_nsec - g_t0.tv_nsec) / 1000000);
}

static void on_alarm(int s)
{
	static const char m[] = "curl: (28) Operation timed out\n";
	char b[512];
	size_t n;
	(void)s;
	if (!O.silent || O.showerr) {
		if (write(2, m, sizeof m - 1) < 0) { }
	}
	n = render_w(b, sizeof b);	/* only write(), no stdio: safe in a signal handler */
	if (n)
		wr1(b, n);
	_exit(28);
}

/* the timer: the time left of --max-time, shortened to --connect-timeout while connecting (DNS included) */
static void arm(int connecting)
{
	struct itimerval it;
	double left = 0;
	int have = 0;
	if (O.maxtime > 0) {
		left = O.maxtime - elapsed_ms() / 1000.0;
		if (left < 0.001)
			left = 0.001;
		have = 1;
	}
	if (connecting) {
		double c = O.ctimeout > 0 ? O.ctimeout : DEF_CONNECT_S;
		if (!have || c < left)
			left = c;
		have = 1;
	}
	memset(&it, 0, sizeof it);
	if (have) {
		it.it_value.tv_sec = (time_t)left;
		it.it_value.tv_usec = (suseconds_t)((left - (double)(time_t)left) * 1e6);
		if (!it.it_value.tv_sec && !it.it_value.tv_usec)
			it.it_value.tv_usec = 1000;
	}
	setitimer(ITIMER_REAL, &it, NULL);
}

/* ---- the connection: plain or TLS ---- */
static int g_fd = -1;
#ifndef FETCH_NO_TLS
static int g_tls;
static mbedtls_ssl_context g_ssl;
static mbedtls_ssl_config g_conf;
static mbedtls_x509_crt g_ca;
static int g_tls_ready;

static int bio_send(void *c, const unsigned char *b, size_t n)
{
	ssize_t r = send(*(int *)c, b, n, MSG_NOSIGNAL);
	if (r < 0)
		return (errno == EINTR || errno == EAGAIN) ? MBEDTLS_ERR_SSL_WANT_WRITE : MBEDTLS_ERR_SSL_INTERNAL_ERROR;
	return (int)r;
}

static int bio_recv(void *c, unsigned char *b, size_t n)
{
	ssize_t r = recv(*(int *)c, b, n, 0);
	if (r < 0)
		return (errno == EINTR || errno == EAGAIN) ? MBEDTLS_ERR_SSL_WANT_READ : MBEDTLS_ERR_SSL_INTERNAL_ERROR;
	return (int)r;
}

static void tls_setup(void)
{
	const char *ca = O.cacert;
	int r;
	if (g_tls_ready)
		return;
	/* the PSA core is the random generator of Mbed TLS 4.x (and of this program on 3.6): before any TLS call */
	if (psa_crypto_init() != PSA_SUCCESS)
		die(35, "SSL connect error: crypto init failed (no entropy?)");
	mbedtls_ssl_config_init(&g_conf);
	mbedtls_x509_crt_init(&g_ca);
	if (mbedtls_ssl_config_defaults(&g_conf, MBEDTLS_SSL_IS_CLIENT, MBEDTLS_SSL_TRANSPORT_STREAM,
					MBEDTLS_SSL_PRESET_DEFAULT))
		die(35, "SSL connect error: configuration");
	mbedtls_ssl_conf_min_tls_version(&g_conf, MBEDTLS_SSL_VERSION_TLS1_2);
	tc_tls_conf_rng(&g_conf);
	if (O.insecure) {
		mbedtls_ssl_conf_authmode(&g_conf, MBEDTLS_SSL_VERIFY_NONE);
	} else {
		if (!ca || !*ca)
			ca = getenv("CURL_CA_BUNDLE");
		if (!ca || !*ca)
			ca = access(DEF_CA, R_OK) == 0 ? DEF_CA : DEF_CA2;
		r = mbedtls_x509_crt_parse_file(&g_ca, ca);
		if (r < 0 || g_ca.version == 0)
			die(77, "error setting certificate file: %s", ca);
		mbedtls_ssl_conf_ca_chain(&g_conf, &g_ca, NULL);
		mbedtls_ssl_conf_authmode(&g_conf, MBEDTLS_SSL_VERIFY_REQUIRED);
	}
	g_tls_ready = 1;
}

static void tls_open(const char *host)
{
	int r;
	tls_setup();
	mbedtls_ssl_init(&g_ssl);
	if (mbedtls_ssl_setup(&g_ssl, &g_conf))
		die(35, "SSL connect error: setup");
	if (mbedtls_ssl_set_hostname(&g_ssl, host))
		die(35, "SSL connect error: host name");
	mbedtls_ssl_set_bio(&g_ssl, &g_fd, bio_send, bio_recv, NULL);
	while ((r = mbedtls_ssl_handshake(&g_ssl)) != 0) {
		if (r == MBEDTLS_ERR_SSL_WANT_READ || r == MBEDTLS_ERR_SSL_WANT_WRITE)
			continue;
		if (r == MBEDTLS_ERR_X509_CERT_VERIFY_FAILED)
			die(60, "SSL certificate problem (verify result 0x%x)", (unsigned)mbedtls_ssl_get_verify_result(&g_ssl));
		die(35, "SSL connect error (-0x%x)", (unsigned)-r);
	}
	g_tls = 1;
}
#endif

static void conn_close(void)
{
#ifndef FETCH_NO_TLS
	if (g_tls) {
		mbedtls_ssl_close_notify(&g_ssl);
		mbedtls_ssl_free(&g_ssl);
		g_tls = 0;
	}
#endif
	if (g_fd >= 0)
		close(g_fd);
	g_fd = -1;
}

static void net_write(const void *buf, size_t n)
{
	const unsigned char *p = buf;
	while (n) {
		ssize_t r;
#ifndef FETCH_NO_TLS
		if (g_tls) {
			r = mbedtls_ssl_write(&g_ssl, p, n);
			if (r == MBEDTLS_ERR_SSL_WANT_READ || r == MBEDTLS_ERR_SSL_WANT_WRITE)
				continue;
			if (r < 0)
				die(55, "Send failure: TLS error -0x%x", (unsigned)-r);
		} else
#endif
		{
			r = send(g_fd, p, n, MSG_NOSIGNAL);
			if (r < 0 && errno == EINTR)
				continue;
			if (r < 0)
				die(55, "Send failure: %s", strerror(errno));
		}
		p += r;
		n -= (size_t)r;
	}
}

/* > 0 bytes, 0 end of the stream, -1 error */
static int net_read(void *buf, size_t max)
{
	for (;;) {
#ifndef FETCH_NO_TLS
		if (g_tls) {
			int r = mbedtls_ssl_read(&g_ssl, buf, max);
			/* a TLS 1.3 NewSessionTicket: Mbed TLS 4.x reports it by default (3.6 discards it), this client does not
			 * resume sessions */
			if (r == MBEDTLS_ERR_SSL_WANT_READ || r == MBEDTLS_ERR_SSL_WANT_WRITE ||
			    r == MBEDTLS_ERR_SSL_RECEIVED_NEW_SESSION_TICKET)
				continue;
			if (r == MBEDTLS_ERR_SSL_PEER_CLOSE_NOTIFY || r == MBEDTLS_ERR_SSL_CONN_EOF)
				return 0;
			return r < 0 ? -1 : r;
		}
#endif
		{
			ssize_t r = recv(g_fd, buf, max, 0);
			if (r < 0 && errno == EINTR)
				continue;
			return r < 0 ? -1 : (int)r;
		}
	}
}

/* ---- URLs ---- */
struct url {
	int tls, port;
	char host[256];
	char path[URL_MAX];
};

/* 0 ok, 1 malformed, 2 not handled here (refused) */
static int parse_url(const char *u, struct url *o)
{
	const char *a, *e, *c;
	size_t n, i, k = 0;
	if (strlen(u) >= URL_MAX)
		return 1;
	if (!strncasecmp(u, "http://", 7)) {
		o->tls = 0; o->port = 80; a = u + 7;
	} else if (!strncasecmp(u, "https://", 8)) {
		o->tls = 1; o->port = 443; a = u + 8;
	} else
		return 2;
	e = a + strcspn(a, "/?#");
	if (memchr(a, '@', (size_t)(e - a)) || memchr(a, '[', (size_t)(e - a)))
		return 2;
	c = memchr(a, ':', (size_t)(e - a));
	n = (size_t)((c ? c : e) - a);
	if (!n || n >= sizeof o->host)
		return 1;
	for (i = 0; i < n; i++)
		if (!isalnum((unsigned char)a[i]) && a[i] != '.' && a[i] != '-' && a[i] != '_')
			return 1;
	memcpy(o->host, a, n);
	o->host[n] = 0;
	if (c) {
		long p = 0;
		const char *d = c + 1;
		if (d == e)
			return 1;
		for (; d < e; d++) {
			if (*d < '0' || *d > '9' || (p = p * 10 + (*d - '0')) > 65535)
				return 1;
		}
		if (p < 1)
			return 1;
		o->port = (int)p;
	}
	if (*e == '?')
		o->path[k++] = '/';
	for (; *e && *e != '#'; e++) {
		unsigned char ch = (unsigned char)*e;
		if (ch == '\r' || ch == '\n')
			return 1;
		if (ch <= 0x20 || ch >= 0x7f) {
			if (k + 3 >= sizeof o->path)
				return 1;
			o->path[k++] = '%';
			o->path[k++] = "0123456789ABCDEF"[ch >> 4];
			o->path[k++] = "0123456789ABCDEF"[ch & 15];
		} else {
			if (k + 1 >= sizeof o->path)
				return 1;
			o->path[k++] = (char)ch;
		}
	}
	if (!k)
		o->path[k++] = '/';
	o->path[k] = 0;
	return 0;
}

static void rq(const char *fmt, ...);

/* ---- [p36-07] AWS Signature Version 4: SHA-256 (FIPS 180-4) and HMAC-SHA-256 (RFC 2104), no library ---- */
struct sha256 { unsigned int h[8]; unsigned char b[64]; unsigned long long n; };

static const unsigned int SHA_K[64] = {
	0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5, 0xd807aa98, 0x12835b01,
	0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174, 0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc,
	0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da, 0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147,
	0x06ca6351, 0x14292967, 0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
	0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070, 0x19a4c116, 0x1e376c08,
	0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3, 0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208,
	0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2 };

#define ROR(x, n) (((x) >> (n)) | ((x) << (32 - (n))))
static void sha_block(struct sha256 *c, const unsigned char *p)
{
	unsigned int w[64], a, b, d, e, f, g, h, k, t1, t2, cc;
	int i;
	for (i = 0; i < 16; i++)
		w[i] = (unsigned int)p[4 * i] << 24 | (unsigned int)p[4 * i + 1] << 16 | (unsigned int)p[4 * i + 2] << 8 | p[4 * i + 3];
	for (; i < 64; i++)
		w[i] = w[i - 16] + (ROR(w[i - 15], 7) ^ ROR(w[i - 15], 18) ^ (w[i - 15] >> 3)) + w[i - 7] +
		       (ROR(w[i - 2], 17) ^ ROR(w[i - 2], 19) ^ (w[i - 2] >> 10));
	a = c->h[0]; b = c->h[1]; cc = c->h[2]; d = c->h[3]; e = c->h[4]; f = c->h[5]; g = c->h[6]; h = c->h[7];
	for (i = 0; i < 64; i++) {
		t1 = h + (ROR(e, 6) ^ ROR(e, 11) ^ ROR(e, 25)) + ((e & f) ^ (~e & g)) + SHA_K[i] + w[i];
		t2 = (ROR(a, 2) ^ ROR(a, 13) ^ ROR(a, 22)) + ((a & b) ^ (a & cc) ^ (b & cc));
		h = g; g = f; f = e; e = d + t1; d = cc; cc = b; b = a; a = t1 + t2;
	}
	k = 0;
	c->h[k++] += a; c->h[k++] += b; c->h[k++] += cc; c->h[k++] += d;
	c->h[k++] += e; c->h[k++] += f; c->h[k++] += g; c->h[k] += h;
}

static void sha_init(struct sha256 *c)
{
	static const unsigned int H0[8] = { 0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19 };
	memcpy(c->h, H0, sizeof H0);
	c->n = 0;
}

static void sha_update(struct sha256 *c, const void *data, size_t n)
{
	const unsigned char *p = data;
	while (n) {
		size_t used = (size_t)(c->n % 64), take = 64 - used < n ? 64 - used : n;
		memcpy(c->b + used, p, take);
		c->n += take; p += take; n -= take;
		if (c->n % 64 == 0)
			sha_block(c, c->b);
	}
}

static void sha_final(struct sha256 *c, unsigned char out[32])
{
	unsigned long long bits = c->n * 8;
	unsigned char pad = 0x80, z = 0, len[8];
	int i;
	sha_update(c, &pad, 1);
	while (c->n % 64 != 56)
		sha_update(c, &z, 1);
	for (i = 0; i < 8; i++)
		len[i] = (unsigned char)(bits >> (56 - 8 * i));
	sha_update(c, len, 8);
	for (i = 0; i < 32; i++)
		out[i] = (unsigned char)(c->h[i / 4] >> (24 - 8 * (i % 4)));
}

static void hmac256(const unsigned char *key, size_t kn, const char *msg, size_t mn, unsigned char out[32])
{
	unsigned char k[64], pad[64], inner[32];
	struct sha256 c;
	int i;
	memset(k, 0, sizeof k);
	if (kn > 64) { sha_init(&c); sha_update(&c, key, kn); sha_final(&c, k); } else memcpy(k, key, kn);
	for (i = 0; i < 64; i++) pad[i] = k[i] ^ 0x36;
	sha_init(&c); sha_update(&c, pad, 64); sha_update(&c, msg, mn); sha_final(&c, inner);
	for (i = 0; i < 64; i++) pad[i] = k[i] ^ 0x5c;
	sha_init(&c); sha_update(&c, pad, 64); sha_update(&c, inner, 32); sha_final(&c, out);
	memset(k, 0, sizeof k); memset(pad, 0, sizeof pad);
}

static void hexs(const unsigned char *b, size_t n, char *o)
{
	size_t i;
	for (i = 0; i < n; i++) { o[2 * i] = "0123456789abcdef"[b[i] >> 4]; o[2 * i + 1] = "0123456789abcdef"[b[i] & 15]; }
	o[2 * n] = 0;
}

static char g_payload_hex[65];	/* SHA-256 of the body, hex (main) */

/* RFC 3986 encoding of AWS: unreserved bytes as they are, a valid %XX kept (upper case), the rest %XX; keep_slash for
 * the path. 0, or -1 when it does not fit */
static int aws_enc(const char *s, size_t n, int keep_slash, char *o, size_t *k, size_t max)
{
	size_t i;
	for (i = 0; i < n; i++) {
		unsigned char ch = (unsigned char)s[i];
		if (*k + 4 >= max)
			return -1;
		if (isalnum(ch) || ch == '-' || ch == '_' || ch == '.' || ch == '~' || (keep_slash && ch == '/'))
			o[(*k)++] = (char)ch;
		else if (ch == '%' && i + 2 < n && isxdigit((unsigned char)s[i + 1]) && isxdigit((unsigned char)s[i + 2])) {
			o[(*k)++] = '%'; o[(*k)++] = (char)toupper((unsigned char)s[i + 1]); o[(*k)++] = (char)toupper((unsigned char)s[i + 2]);
			i += 2;
		} else {
			o[(*k)++] = '%'; o[(*k)++] = "0123456789ABCDEF"[ch >> 4]; o[(*k)++] = "0123456789ABCDEF"[ch & 15];
		}
	}
	o[*k] = 0;
	return 0;
}

static int qcmp(const void *a, const void *b) { return strcmp(*(char *const *)a, *(char *const *)b); }

/* the Authorization, x-amz-date and x-amz-content-sha256 lines of request (method, host header value, path?query) */
static void sigv4_headers(const char *method, const char *host, const char *pathq, const char *user)
{
	static char canon[URL_MAX * 3 + 2048], qbuf[URL_MAX * 3], qparts[URL_MAX * 3 + 64];
	char amzdate[20], day[9], scope[128], sts[512], hx[65], sig[65], *qs[64], akid[128];
	const char *q = strchr(pathq, '?'), *colon = strchr(user, ':'), *secret;
	unsigned char h[32], kd[32];
	size_t k = 0, nq = 0, i, cn;
	int s3 = !strcmp(O.service, "s3");
	struct sha256 c;
	struct tm tmv;
	time_t now = time(NULL);
#ifdef FETCH_TEST_CLOCK
	{	/* host tests only: a fixed time "YYYYMMDDTHHMMSSZ" (the published test vectors) */
		const char *t = getenv("TC100_FETCH_AWS_DATE");
		if (t && strlen(t) == 16) {
			memset(&tmv, 0, sizeof tmv);
			sscanf(t, "%4d%2d%2dT%2d%2d%2dZ", &tmv.tm_year, &tmv.tm_mon, &tmv.tm_mday, &tmv.tm_hour, &tmv.tm_min, &tmv.tm_sec);
			tmv.tm_year -= 1900; tmv.tm_mon -= 1;
			now = timegm(&tmv);
		}
	}
#endif
	if (!colon || colon == user || !colon[1] || (size_t)(colon - user) >= sizeof akid)
		unsupported("--aws-sigv4 without -u ACCESS_KEY:SECRET_KEY");
	memcpy(akid, user, (size_t)(colon - user));
	akid[colon - user] = 0;
	secret = colon + 1;
	gmtime_r(&now, &tmv);
	strftime(amzdate, sizeof amzdate, "%Y%m%dT%H%M%SZ", &tmv);
	memcpy(day, amzdate, 8);
	day[8] = 0;
	/* canonical query: each name=value encoded, sorted by byte */
	qbuf[0] = 0;
	if (q && q[1]) {
		const char *p = q + 1;
		size_t used = 0;
		while (*p) {
			const char *e = p + strcspn(p, "&"), *eq = memchr(p, '=', (size_t)(e - p));
			size_t start = used;
			if (e > p) {
				if (nq >= sizeof qs / sizeof qs[0])
					unsupported("more than 64 query parameters with --aws-sigv4");
				if (aws_enc(p, (size_t)((eq ? eq : e) - p), 0, qparts, &used, sizeof qparts - 2) < 0)
					unsupported("a query too long for --aws-sigv4");
				qparts[used++] = '=';
				if (eq && aws_enc(eq + 1, (size_t)(e - eq - 1), 0, qparts, &used, sizeof qparts - 2) < 0)
					unsupported("a query too long for --aws-sigv4");
				qparts[used++] = 0;
				qs[nq++] = qparts + start;
			}
			p = *e ? e + 1 : e;
		}
		qsort(qs, nq, sizeof qs[0], qcmp);
		for (i = 0, k = 0; i < nq; i++) {
			cn = strlen(qs[i]);
			if (k + cn + 2 >= sizeof qbuf)
				unsupported("a query too long for --aws-sigv4");
			if (i) qbuf[k++] = '&';
			memcpy(qbuf + k, qs[i], cn);
			k += cn;
			qbuf[k] = 0;
		}
	}
	/* canonical request */
	k = (size_t)snprintf(canon, sizeof canon, "%s\n", method);
	if (aws_enc(pathq, q ? (size_t)(q - pathq) : strlen(pathq), 1, canon, &k, sizeof canon - 1024) < 0)
		unsupported("a path too long for --aws-sigv4");
	cn = (size_t)snprintf(canon + k, sizeof canon - k, "\n%s\nhost:%s\n%s%s%sx-amz-date:%s\n\nhost;%sx-amz-date\n%s",
			      qbuf, host, s3 ? "x-amz-content-sha256:" : "", s3 ? g_payload_hex : "", s3 ? "\n" : "", amzdate,
			      s3 ? "x-amz-content-sha256;" : "", g_payload_hex);
	if (cn >= sizeof canon - k)
		unsupported("a request too long for --aws-sigv4");
	k += cn;
	sha_init(&c); sha_update(&c, canon, k); sha_final(&c, h); hexs(h, 32, hx);
	snprintf(scope, sizeof scope, "%s/%s/%s/aws4_request", day, O.region, O.service);
	cn = (size_t)snprintf(sts, sizeof sts, "AWS4-HMAC-SHA256\n%s\n%s\n%s", amzdate, scope, hx);
	/* signing key: HMAC chain from "AWS4" + secret */
	{
		char k0[300];
		size_t sl = strlen(secret);
		if (sl > 250)
			unsupported("a secret key over 250 bytes");
		memcpy(k0, "AWS4", 4); memcpy(k0 + 4, secret, sl);
		hmac256((unsigned char *)k0, 4 + sl, day, 8, kd);
		memset(k0, 0, sizeof k0);
	}
	hmac256(kd, 32, O.region, strlen(O.region), kd);
	hmac256(kd, 32, O.service, strlen(O.service), kd);
	hmac256(kd, 32, "aws4_request", 12, kd);
	hmac256(kd, 32, sts, cn, h);
	memset(kd, 0, sizeof kd);
	hexs(h, 32, sig);
	rq("x-amz-date: %s\r\n", amzdate);
	if (s3)
		rq("x-amz-content-sha256: %s\r\n", g_payload_hex);
	rq("Authorization: AWS4-HMAC-SHA256 Credential=%s/%s, SignedHeaders=host;%sx-amz-date, Signature=%s\r\n",
	   akid, scope, s3 ? "x-amz-content-sha256;" : "", sig);
}

/* ---- request ---- */
static char req[REQ_MAX];
static size_t reqn;
static int reqover;

static void rq(const char *fmt, ...)
{
	va_list ap;
	int n;
	if (reqover)
		return;
	va_start(ap, fmt);
	n = vsnprintf(req + reqn, sizeof req - reqn, fmt, ap);
	va_end(ap);
	if (n < 0 || (size_t)n >= sizeof req - reqn)
		reqover = 1;
	else
		reqn += (size_t)n;
}

static void b64(const char *in, size_t n, char *out)
{
	static const char T[] = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
	size_t i;
	for (i = 0; i + 2 < n; i += 3) {
		unsigned v = ((unsigned char)in[i] << 16) | ((unsigned char)in[i + 1] << 8) | (unsigned char)in[i + 2];
		*out++ = T[v >> 18]; *out++ = T[(v >> 12) & 63]; *out++ = T[(v >> 6) & 63]; *out++ = T[v & 63];
	}
	if (n - i == 1) {
		unsigned v = (unsigned char)in[i] << 16;
		*out++ = T[v >> 18]; *out++ = T[(v >> 12) & 63]; *out++ = '='; *out++ = '=';
	} else if (n - i == 2) {
		unsigned v = ((unsigned char)in[i] << 16) | ((unsigned char)in[i + 1] << 8);
		*out++ = T[v >> 18]; *out++ = T[(v >> 12) & 63]; *out++ = T[(v >> 6) & 63]; *out++ = '=';
	}
	*out = 0;
}

/* does a user header (-H) have this name? */
static int has_hdr(const char *name)
{
	size_t l = strlen(name);
	int i;
	for (i = 0; i < O.nh; i++)
		if (!strncasecmp(O.hdrs[i], name, l) && (O.hdrs[i][l] == ':' || O.hdrs[i][l] == ';'))
			return 1;
	return 0;
}

static int g_strip;	/* after a redirect to another host, port or scheme: no Authorization, no Cookie */

static int sensitive(const char *h)
{
	if (!strncasecmp(h, "Authorization", 13) && (h[13] == ':' || h[13] == ';'))
		return 1;
	return !strncasecmp(h, "Cookie", 6) && (h[6] == ':' || h[6] == ';');
}

static void build_request(const struct url *u, const char *method, int body, unsigned long long blen, const char *user)
{
	int i, defport = u->tls ? 443 : 80;
	reqn = 0; reqover = 0;
	rq("%s %s HTTP/1.1\r\n", method, u->path);
	if (!has_hdr("Host")) {
		if (u->port == defport)
			rq("Host: %s\r\n", u->host);
		else
			rq("Host: %s:%d\r\n", u->host, u->port);
	}
	if (!has_hdr("User-Agent"))
		rq("User-Agent: tc100-fetch/1\r\n");
	if (!has_hdr("Accept"))
		rq("Accept: */*\r\n");
	if (user && O.sigv4 && !has_hdr("Authorization")) {
		char hv[300];
		if (u->port == defport)
			snprintf(hv, sizeof hv, "%s", u->host);
		else
			snprintf(hv, sizeof hv, "%s:%d", u->host, u->port);
		sigv4_headers(method, hv, u->path, user);
	} else if (user && !has_hdr("Authorization")) {
		char tok[400], cred[260];
		if (strlen(user) > 250)
			unsupported("a user name and password over 250 bytes");
		/* curl without a terminal sends an empty password for "-u user" */
		snprintf(cred, sizeof cred, "%s%s", user, strchr(user, ':') ? "" : ":");
		b64(cred, strlen(cred), tok);
		rq("Authorization: Basic %s\r\n", tok);
	}
	for (i = 0; i < O.nh; i++) {
		const char *h = O.hdrs[i], *s = strpbrk(h, ":;");
		const char *v;
		char line[2048];
		size_t k, j;
		if (!s)
			continue;	/* curl ignores a header without a colon too */
		if (g_strip && sensitive(h))
			continue;
		v = s + 1;
		while (*v == ' ' || *v == '\t')
			v++;
		if (*s == ':' && !*v)
			continue;	/* "Name:" removes the header */
		k = (size_t)snprintf(line, sizeof line, "%.*s:%s%s", (int)(s - h), h, *v ? " " : "", v);
		if (k >= sizeof line)
			unsupported("a header over 2 KB");
		for (j = 0; j < k; j++)
			if (line[j] == '\r' || line[j] == '\n')
				line[j] = ' ';	/* no header injection through a message text */
		rq("%s\r\n", line);
	}
	if (body) {
		if ((O.data || O.datafile) && !has_hdr("Content-Type"))
			rq("Content-Type: application/x-www-form-urlencoded\r\n");
		rq("Content-Length: %llu\r\n", blen);
	} else if (!strcmp(method, "POST") || !strcmp(method, "PUT"))
		rq("Content-Length: 0\r\n");
	rq("Connection: close\r\n\r\n");
	if (reqover)
		unsupported("a request over 16 KB");
}

/* ---- output ---- */
static void write_all(int fd, const void *buf, size_t n)
{
	const char *p = buf;
	while (n) {
		ssize_t r = write(fd, p, n);
		if (r < 0 && errno == EINTR)
			continue;
		if (r <= 0)
			die(23, "Failure writing output to destination");
		p += r;
		n -= (size_t)r;
	}
}

static int out_fd(void)
{
	if (g_outfd < 0) {
		if (O.out && strcmp(O.out, "-")) {
			g_outfd = open(O.out, O_WRONLY | O_CREAT | O_TRUNC, 0644);
			if (g_outfd < 0)
				die(23, "Failed to open the file %s: %s", O.out, strerror(errno));
		} else
			g_outfd = 1;
	}
	return g_outfd;
}

static void dump_headers(const void *b, size_t n)
{
	if (O.head)
		write_all(out_fd(), b, n);
	if (O.dumph) {
		if (g_dumpfd < 0) {
			g_dumpfd = !strcmp(O.dumph, "-") ? 1 : open(O.dumph, O_WRONLY | O_CREAT | O_TRUNC, 0644);
			if (g_dumpfd < 0)
				die(23, "Failed to open the file %s: %s", O.dumph, strerror(errno));
		}
		write_all(g_dumpfd, b, n);
	}
}

/* ---- response ---- */
static unsigned char ib[HDR_MAX];
static size_t ib_len, ib_pos;

/* 1 data available, 0 end of the stream, -1 error */
static int fill(void)
{
	int n;
	if (ib_pos < ib_len)
		return 1;
	ib_pos = ib_len = 0;
	n = net_read(ib, sizeof ib);
	if (n > 0) {
		ib_len = (size_t)n;
		return 1;
	}
	return n;
}

/* the header block at ib[0..*hl); 1 ok, 0 closed before any byte, -1 error, -2 too large */
static int read_head(size_t *hl)
{
	size_t i = 0;
	if (ib_pos) {
		memmove(ib, ib + ib_pos, ib_len - ib_pos);
		ib_len -= ib_pos;
		ib_pos = 0;
	}
	for (;;) {
		int n;
		for (; i < ib_len; i++)
			if (ib[i] == '\n' && i >= 1 &&
			    (ib[i - 1] == '\n' || (i >= 3 && ib[i - 1] == '\r' && ib[i - 2] == '\n' && ib[i - 3] == '\r'))) {
				*hl = i + 1;
				return 1;
			}
		if (ib_len >= sizeof ib)
			return -2;
		n = net_read(ib + ib_len, sizeof ib - ib_len);
		if (n == 0)
			return ib_len ? -1 : 0;
		if (n < 0)
			return -1;
		ib_len += (size_t)n;
	}
}

static void emit(const unsigned char *p, size_t n, int sink)
{
	g_got += n;
	if (sink)
		write_all(out_fd(), p, n);
}

static int cget(void)
{
	if (fill() <= 0)
		return -1;
	return ib[ib_pos++];
}

/* one line of a chunked body without its CR LF: its length, or -1 (too long, closed) */
static int cline(char *b, size_t max)
{
	size_t n = 0;
	for (;;) {
		int c = cget();
		if (c < 0)
			return -1;
		if (c == '\n') {
			if (n && b[n - 1] == '\r')
				n--;
			b[n] = 0;
			return (int)n;
		}
		if (n + 1 >= max)
			return -1;
		b[n++] = (char)c;
	}
}

static void body_length(unsigned long long len, int sink)
{
	while (len) {
		size_t n;
		int r = fill();
		if (r < 0)
			die(56, "Recv failure: Connection reset by peer");
		if (r == 0)
			die(18, "end of response with %llu bytes missing", len);
		n = ib_len - ib_pos;
		if ((unsigned long long)n > len)
			n = (size_t)len;
		emit(ib + ib_pos, n, sink);
		ib_pos += n;
		len -= n;
	}
}

static void body_chunked(int sink)
{
	char line[80];
	int lines;
	for (;;) {
		unsigned long long sz = 0;
		int n = cline(line, sizeof line), i;
		if (n < 0)
			die(56, "Illegal or missing hexadecimal sequence in chunked-encoding");
		for (i = 0; i < n && isxdigit((unsigned char)line[i]); i++) {
			if (i >= 16)
				die(56, "Illegal or missing hexadecimal sequence in chunked-encoding");
			sz = sz * 16 + (unsigned long long)(isdigit((unsigned char)line[i]) ? line[i] - '0' : (tolower((unsigned char)line[i]) - 'a' + 10));
		}
		if (!i || (i < n && line[i] != ';' && line[i] != ' ' && line[i] != '\t'))
			die(56, "Illegal or missing hexadecimal sequence in chunked-encoding");
		if (!sz)
			break;
		while (sz) {
			size_t m;
			int r = fill();
			if (r <= 0)
				die(18, "transfer closed with outstanding read data remaining");
			m = ib_len - ib_pos;
			if ((unsigned long long)m > sz)
				m = (size_t)sz;
			emit(ib + ib_pos, m, sink);
			ib_pos += m;
			sz -= m;
		}
		if (cline(line, sizeof line) != 0)
			die(56, "Improper chunk terminator");
	}
	/* trailers until the empty line: at most 64 lines of 1 KB */
	for (lines = 0; lines < 64; lines++) {
		char t[1024];
		if (cline(t, sizeof t) < 0)
			return;	/* a server that closes after the last chunk */
		if (!t[0])
			return;
	}
	die(56, "Too many trailer lines");
}

static void body_close(int sink)
{
	for (;;) {
		int r = fill();
		if (r < 0)
			die(56, "Recv failure: Connection reset by peer");
		if (!r)
			return;
		emit(ib + ib_pos, ib_len - ib_pos, sink);
		ib_pos = ib_len;
	}
}

static int g_body_fd = -1;	/* -T / --data-binary @file, opened once */
static unsigned long long g_body_len;

static void send_body(void)
{
	if (g_body_fd >= 0) {
		unsigned char buf[4096];
		unsigned long long left = g_body_len;
		if (lseek(g_body_fd, 0, SEEK_SET) < 0)
			die(26, "Failed to read local data");
		while (left) {
			ssize_t r = read(g_body_fd, buf, left < sizeof buf ? (size_t)left : sizeof buf);
			if (r < 0 && errno == EINTR)
				continue;
			if (r <= 0)
				die(26, "Failed to read local data");
			net_write(buf, (size_t)r);
			left -= (unsigned long long)r;
		}
	} else if (O.data && O.datalen)
		net_write(O.data, O.datalen);
}

static int sconnect(const struct url *u)
{
	struct addrinfo hints, *res, *ai;
	char ps[8];
	int fd = -1;
	memset(&hints, 0, sizeof hints);
	hints.ai_family = AF_INET;
	hints.ai_socktype = SOCK_STREAM;
	snprintf(ps, sizeof ps, "%d", u->port);
	if (getaddrinfo(u->host, ps, &hints, &res))
		die(6, "Could not resolve host: %s", u->host);
	for (ai = res; ai; ai = ai->ai_next) {
		fd = socket(ai->ai_family, ai->ai_socktype, ai->ai_protocol);
		if (fd < 0)
			continue;
		if (connect(fd, ai->ai_addr, ai->ai_addrlen) == 0)
			break;
		close(fd);
		fd = -1;
	}
	freeaddrinfo(res);
	if (fd < 0)
		die(7, "Failed to connect to %s port %d after %ld ms: Couldn't connect to server", u->host, u->port, elapsed_ms());
	return fd;
}

static int is_redirect(int st)
{
	return st == 301 || st == 302 || st == 303 || st == 307 || st == 308;
}

/* The response on the open connection (ib is empty): status line, header fields, body. Returns the final status; a
 * redirect to follow leaves its target in loc. Split from transact() so that tests/fuzz/fuzz_fetch.c can feed it bytes. */
static int read_response(int may_follow, char *loc, size_t locmax)
{
	size_t hl = 0;	/* set by read_head(); GCC 13 -Os (musl) cannot see it */
	int st = 0, sink;
	for (;;) {
		int r = read_head(&hl), clen_set = 0, chunked = 0;
		unsigned long long clen = 0;
		size_t ls;
		loc[0] = 0;
		g_loc_overflow = 0;
		if (r == 0)
			die(52, "Empty reply from server");
		if (r == -2)
			die(56, "Too large response headers");
		if (r < 0)
			die(56, "Recv failure: Connection reset by peer");
		if (hl < 12 || strncmp((char *)ib, "HTTP/1.", 7) || (ib[7] != '0' && ib[7] != '1') || ib[8] != ' ' ||
		    !isdigit(ib[9]) || !isdigit(ib[10]) || !isdigit(ib[11]))
			die(8, "Weird server reply");
		st = (ib[9] - '0') * 100 + (ib[10] - '0') * 10 + (ib[11] - '0');
		/* the header fields, line by line, in place */
		for (ls = 0; ls < hl;) {
			size_t le = ls;
			char *l;
			while (le < hl && ib[le] != '\n')
				le++;
			l = (char *)ib + ls;
			if (memchr(l, 0, le - ls))
				die(8, "Weird server reply");
			if (ls) {	/* not the status line */
				size_t n = le - ls, vs;
				while (n && (l[n - 1] == '\r'))
					n--;
				if (n && l[0] != ' ' && l[0] != '\t') {
					const char *col = memchr(l, ':', n);
					if (col) {
						size_t nl = (size_t)(col - l);
						const char *v = col + 1;
						size_t vl = n - nl - 1;
						while (vl && (*v == ' ' || *v == '\t')) { v++; vl--; }
						while (vl && (v[vl - 1] == ' ' || v[vl - 1] == '\t')) vl--;
						if (nl == 14 && !strncasecmp(l, "Content-Length", 14)) {
							unsigned long long c = 0;
							if (!vl || vl > 18)
								die(8, "Invalid Content-Length");
							for (vs = 0; vs < vl; vs++) {
								if (v[vs] < '0' || v[vs] > '9')
									die(8, "Invalid Content-Length");
								c = c * 10 + (unsigned long long)(v[vs] - '0');
							}
							if (clen_set && c != clen)
								die(8, "Different Content-Length headers");
							clen = c; clen_set = 1;
						} else if (nl == 17 && !strncasecmp(l, "Transfer-Encoding", 17)) {
							/* chunked when it is the last coding of the list */
							if (vl >= 7 && !strncasecmp(v + vl - 7, "chunked", 7))
								chunked = 1;
						} else if (nl == 8 && !strncasecmp(l, "Location", 8)) {
							if (vl < locmax) {
								memcpy(loc, v, vl);
								loc[vl] = 0;
							} else
								g_loc_overflow = 1;
						}
					}
				}
			}
			ls = le + 1;
		}
		if (st >= 100 && st < 200 && st != 101) {	/* 100 Continue etc.: another header block follows */
			dump_headers(ib, hl);
			ib_pos = hl;
			continue;
		}
		g_httpcode = st;
		dump_headers(ib, hl);
		ib_pos = hl;
		sink = !(O.fail && st >= 400) && !(may_follow && is_redirect(st) && (loc[0] || g_loc_overflow));
		if (O.head || st == 101 || st == 204 || st == 304)
			break;
		if (chunked)
			body_chunked(sink);
		else if (clen_set)
			body_length(clen, sink);
		else
			body_close(sink);
		break;
	}
	return st;
}

/* One request on a new connection. Returns the final status; a redirect to follow leaves its target in loc. */
static int transact(const struct url *u, const char *method, int body, const char *user, int may_follow, char *loc, size_t locmax)
{
	int st;
	build_request(u, method, body, g_body_fd >= 0 ? g_body_len : O.datalen, user);
	arm(1);
	g_fd = sconnect(u);
	if (u->tls) {
#ifndef FETCH_NO_TLS
		tls_open(u->host);
#else
		die(1, "Protocol \"https\" not supported");
#endif
	}
	arm(0);
	net_write(req, reqn);
	if (body)
		send_body();
	ib_len = ib_pos = 0;
	st = read_response(may_follow, loc, locmax);
	conn_close();
	return st;
}

/* the target of a Location header, resolved against the current URL; 0 ok, 1 malformed */
static int resolve(const struct url *cur, const char *loc, struct url *nu)
{
	char abs[URL_MAX + 300];
	int n = 0;
	if (!strncasecmp(loc, "http://", 7) || !strncasecmp(loc, "https://", 8))
		n = snprintf(abs, sizeof abs, "%s", loc);
	else if (loc[0] == '?') {	/* only a new query: the current path */
		char pa[URL_MAX];
		snprintf(pa, sizeof pa, "%s", cur->path);
		pa[strcspn(pa, "?")] = 0;
		n = snprintf(abs, sizeof abs, "%s://%s:%d%s%s", cur->tls ? "https" : "http", cur->host, cur->port, pa, loc);
	}
	else if (loc[0] == '/' && loc[1] == '/')
		n = snprintf(abs, sizeof abs, "%s:%s", cur->tls ? "https" : "http", loc);
	else if (loc[0] == '/')
		n = snprintf(abs, sizeof abs, "%s://%s:%d%s", cur->tls ? "https" : "http", cur->host, cur->port, loc);
	else if (strchr(loc, ':') && strchr(loc, ':') < loc + strcspn(loc, "/?#"))
		die(1, "Protocol of the redirect not supported");
	else {
		char dir[URL_MAX];
		char *sl;
		snprintf(dir, sizeof dir, "%s", cur->path);
		dir[strcspn(dir, "?")] = 0;
		sl = strrchr(dir, '/');
		if (sl)
			sl[1] = 0;
		n = snprintf(abs, sizeof abs, "%s://%s:%d%s%s", cur->tls ? "https" : "http", cur->host, cur->port, dir, loc);
	}
	if (n < 0 || n >= URL_MAX)
		return 1;
	{	/* user:pass@ in the target is dropped, not turned into a Basic header */
		char *a = strstr(abs, "://") + 3, *e = a + strcspn(a, "/?#"), *at = NULL, *c;
		for (c = a; c < e; c++)
			if (*c == '@')
				at = c;
		if (at)
			memmove(a, at + 1, strlen(at + 1) + 1);
	}
	return parse_url(abs, nu) ? 1 : 0;
}

/* ---- command line ---- */
struct lopt { const char *name; int code; int arg; };
#define C_CONNECT 128
#define C_DATABIN 129
#define C_CACERT 130
#define C_MAXREDIR 131
#define C_NOOP 132
#define C_AWSSIGV4 133
static const struct lopt LO[] = {
	{"s", 's', 0}, {"silent", 's', 0}, {"S", 'S', 0}, {"show-error", 'S', 0}, {"f", 'f', 0}, {"fail", 'f', 0},
	{"m", 'm', 1}, {"max-time", 'm', 1}, {"connect-timeout", C_CONNECT, 1},
	{"o", 'o', 1}, {"output", 'o', 1}, {"w", 'w', 1}, {"write-out", 'w', 1}, {"D", 'D', 1}, {"dump-header", 'D', 1},
	{"I", 'I', 0}, {"head", 'I', 0}, {"X", 'X', 1}, {"request", 'X', 1}, {"H", 'H', 1}, {"header", 'H', 1},
	{"d", 'd', 1}, {"data", 'd', 1}, {"data-binary", C_DATABIN, 1}, {"T", 'T', 1}, {"upload-file", 'T', 1},
	{"u", 'u', 1}, {"user", 'u', 1}, {"k", 'k', 0}, {"insecure", 'k', 0}, {"L", 'L', 0}, {"location", 'L', 0},
	{"cacert", C_CACERT, 1}, {"max-redirs", C_MAXREDIR, 1}, {"aws-sigv4", C_AWSSIGV4, 1},
	{"4", C_NOOP, 0}, {"ipv4", C_NOOP, 0}, {"http1.1", C_NOOP, 0}, {"N", C_NOOP, 0}, {"no-buffer", C_NOOP, 0},
	{NULL, 0, 0}
};

static int parse_secs(const char *s, double *d)
{
	char *e;
	double v;
	errno = 0;
	v = strtod(s, &e);
	if (e == s || *e || errno || v < 0 || v > 86400 * 365)
		return -1;
	*d = v;
	return 0;
}

static void validate_w(void)
{
	const char *f = O.wfmt;
	for (; f && *f; f++)
		if (*f == '%' && f[1] == '{') {
			if (strncmp(f, "%{http_code}", 12))
				unsupported("-w variable other than %{http_code}");
			f += 11;
		}
}

static void set_opt(int code, const char *a)
{
	switch (code) {
	case 's': O.silent = 1; break;
	case 'S': O.showerr = 1; break;
	case 'f': O.fail = 1; break;
	case 'I': O.head = 1; break;
	case 'k': O.insecure = 1; break;
	case 'L': O.follow = 1; break;
	case C_NOOP: break;
	case 'm':
		if (parse_secs(a, &O.maxtime))
			unsupported("a --max-time value that is not a number of seconds");
		break;
	case C_CONNECT:
		if (parse_secs(a, &O.ctimeout))
			unsupported("a --connect-timeout value that is not a number of seconds");
		break;
	case C_MAXREDIR: {
		char *e;
		long v = strtol(a, &e, 10);
		if (e == a || *e || v < 0)
			unsupported("a --max-redirs value that is not a count");
		O.maxredir = v > MAX_REDIR ? MAX_REDIR : (int)v;
		break;
	}
	case 'o': O.out = a; break;
	case 'D': O.dumph = a; break;
	case 'w': O.wfmt = a; break;
	case 'u': O.user = a; break;
	case C_CACERT: O.cacert = a; break;
	case C_AWSSIGV4: {	/* curl: provider1[:provider2[:region[:service]]]; region and service are needed here */
		const char *r = strchr(a, ':'), *sv = NULL;
		size_t i;
		if (!r || !(r = strchr(r + 1, ':')) || !(sv = strchr(r + 1, ':')) || sv == r + 1 || !sv[1] ||
		    (size_t)(sv - r - 1) >= sizeof O.region || strlen(sv + 1) >= sizeof O.service)
			unsupported("an --aws-sigv4 value that is not provider1:provider2:region:service");
		memcpy(O.region, r + 1, (size_t)(sv - r - 1));
		O.region[sv - r - 1] = 0;
		strcpy(O.service, sv + 1);
		for (i = 0; O.region[i]; i++)
			if (!isalnum((unsigned char)O.region[i]) && O.region[i] != '-' && O.region[i] != '_')
				unsupported("an --aws-sigv4 region with odd characters");
		for (i = 0; O.service[i]; i++)
			if (!isalnum((unsigned char)O.service[i]) && O.service[i] != '-' && O.service[i] != '_')
				unsupported("an --aws-sigv4 service with odd characters");
		O.sigv4 = 1;
		break;
	}
	case 'X': {
		size_t i;
		for (i = 0; a[i]; i++)
			if (!isalpha((unsigned char)a[i]) && a[i] != '-' && a[i] != '_')
				unsupported("a -X method with odd characters");
		if (!i)
			unsupported("an empty -X method");
		O.method = a;
		break;
	}
	case 'H':
		if (O.nh >= MAX_HDRS)
			unsupported("more than 32 -H headers");
		if (!strncasecmp(a, "Content-Length", 14) || !strncasecmp(a, "Transfer-Encoding", 17) || !strncasecmp(a, "Connection", 10))
			unsupported("a Content-Length, Transfer-Encoding or Connection header");
		O.hdrs[O.nh++] = a;
		break;
	case 'd':
		if (O.data || O.datafile || O.upfile)
			unsupported("several data options");
		if (a[0] == '@')
			unsupported("-d @file (curl strips its newlines)");
		O.data = a; O.datalen = strlen(a);
		break;
	case C_DATABIN:
		if (O.data || O.datafile || O.upfile)
			unsupported("several data options");
		if (a[0] == '@') {
			if (!strcmp(a, "@-"))
				unsupported("--data-binary @-");
			O.datafile = a + 1;
		} else {
			O.data = a; O.datalen = strlen(a);
		}
		break;
	case 'T':
		if (O.data || O.datafile || O.upfile)
			unsupported("several data options");
		if (!strcmp(a, "-"))
			unsupported("-T - (upload from stdin)");
		O.upfile = a;
		break;
	}
}

static void parse_args(int argc, char **argv)
{
	int i, endopts = 0;
	for (i = 1; i < argc; i++) {	/* -s first: a refusal on a later option must stay quiet too */
		const char *a = argv[i], *q;
		if (!strcmp(a, "--silent"))
			O.silent = 1;
		else if (a[0] == '-' && a[1] && a[1] != '-') {
			for (q = a + 1; isalpha((unsigned char)*q); q++)
				;
			if (!*q && strchr(a, 's'))
				O.silent = 1;
		}
	}
	for (i = 1; i < argc; i++) {
		const char *a = argv[i];
		if (endopts || a[0] != '-' || !a[1]) {
			if (O.url)
				unsupported("several URLs");
			O.url = a;
			continue;
		}
		if (!strcmp(a, "--")) {
			endopts = 1;
			continue;
		}
		if (a[1] == '-') {
			const struct lopt *l;
			for (l = LO; l->name; l++)
				if (strlen(l->name) > 1 && !strcmp(l->name, a + 2))
					break;
			if (!l->name) {
				char w[160];
				snprintf(w, sizeof w, "the option %.100s", a);
				unsupported(w);
			}
			if (l->arg) {
				if (++i >= argc)
					unsupported("an option without its value");
				set_opt(l->code, argv[i]);
			} else
				set_opt(l->code, NULL);
		} else {	/* a cluster of short options: -sS, -m5, -o file */
			const char *p;
			for (p = a + 1; *p; p++) {
				const struct lopt *l;
				for (l = LO; l->name; l++)
					if (l->name[0] == *p && !l->name[1])
						break;
				if (!l->name) {
					char w[64];
					snprintf(w, sizeof w, "the option -%c", *p);
					unsupported(w);
				}
				if (l->arg) {
					if (p[1])
						set_opt(l->code, p + 1);
					else if (++i < argc)
						set_opt(l->code, argv[i]);
					else
						unsupported("an option without its value");
					break;
				}
				set_opt(l->code, NULL);
			}
		}
	}
}

int main(int argc, char **argv)
{
	struct url u, nu;
	const char *method, *user;
	char loc[URL_MAX];
	int rc, st, hop, body = 0;
	char firsthost[256];
	int firstport, firsttls;

	O.maxredir = DEF_REDIR;
	parse_args(argc, argv);
	/* audit DA-11: the scripts pass a stored "user:password" in TC100_FETCH_USER instead of -u, so that it is not in the
	 * process list (argv is world-readable in /proc, the environment only to the owner). -u, when given, wins. Read
	 * only here: an empty value is no credential. Only for the run it is set on (scripts prefix the one command). */
	if (!O.user) {
		const char *eu = getenv("TC100_FETCH_USER");
		if (eu && *eu)
			O.user = eu;
	}
	if (!O.url)
		unsupported("no URL");
	if (O.head && (O.data || O.datafile || O.upfile))
		unsupported("-I together with a body");
	validate_w();
	rc = parse_url(O.url, &u);
	if (rc == 2)
		unsupported("a URL that is not http:// or https:// (or has a user name or an IPv6 address)");
#ifdef FETCH_NO_TLS
	if (rc == 0 && u.tls)
		unsupported("https:// in a build without TLS");
#endif
	signal(SIGPIPE, SIG_IGN);
	signal(SIGALRM, on_alarm);
	clock_gettime(CLOCK_MONOTONIC, &g_t0);
	if (rc)
		die(3, "URL rejected: Malformed input to a URL function");
	if (O.datafile || O.upfile) {
		struct stat sb;
		const char *f = O.datafile ? O.datafile : O.upfile;
		g_body_fd = open(f, O_RDONLY);
		if (g_body_fd < 0 || fstat(g_body_fd, &sb) < 0 || !S_ISREG(sb.st_mode))
			die(26, "Failed to open/read local data from file/application");
		g_body_len = (unsigned long long)sb.st_size;
	}
	body = g_body_fd >= 0 || O.data != NULL;
	if (O.sigv4) {	/* [p36-07] the SHA-256 of the body (empty when none), read once before the request */
		struct sha256 c;
		unsigned char h[32];
		if (!O.user)
			unsupported("--aws-sigv4 without -u ACCESS_KEY:SECRET_KEY");
		if (has_hdr("Host") || has_hdr("x-amz-date") || has_hdr("x-amz-content-sha256"))
			unsupported("a Host or x-amz- header together with --aws-sigv4");
		sha_init(&c);
		if (g_body_fd >= 0) {
			unsigned char buf[4096];
			ssize_t r;
			while ((r = read(g_body_fd, buf, sizeof buf)) != 0) {
				if (r < 0 && errno == EINTR)
					continue;
				if (r < 0)
					die(26, "Failed to read local data");
				sha_update(&c, buf, (size_t)r);
			}
		} else if (O.data)
			sha_update(&c, O.data, O.datalen);
		sha_final(&c, h);
		hexs(h, 32, g_payload_hex);
	}
	method = O.method ? O.method : O.head ? "HEAD" : O.upfile ? "PUT" : body ? "POST" : "GET";
	user = O.user;
	snprintf(firsthost, sizeof firsthost, "%s", u.host);
	firstport = u.port;
	firsttls = u.tls;

	for (hop = 0;; hop++) {
		st = transact(&u, method, body, user, O.follow, loc, sizeof loc);
		if (O.follow && is_redirect(st) && (loc[0] || g_loc_overflow)) {
			if (g_loc_overflow)
				die(47, "Redirect location too long");
			if (hop >= O.maxredir)
				die(47, "Maximum (%d) redirects followed", O.maxredir);
			if (resolve(&u, loc, &nu))
				die(3, "URL rejected: Malformed input to a URL function");
			/* never from https down to http (curl would follow it): no caller needs it, and the one-click update
			 * (update.cgi fetch) must stay on TLS to the end; curl's "unsupported protocol" code */
			if (u.tls && !nu.tls)
				die(1, "Redirect from https to http refused");
			/* credentials stay with the host, port and scheme that asked for them (curl without --location-trusted) */
			g_strip = strcasecmp(nu.host, firsthost) || nu.port != firstport || nu.tls != firsttls;
			user = g_strip ? NULL : O.user;
			if (!O.method && ((st == 303 && strcmp(method, "HEAD")) ||
					  ((st == 301 || st == 302) && !strcmp(method, "POST")))) {
				method = O.head ? "HEAD" : "GET";
				body = 0;
			}
			u = nu;
			continue;
		}
		break;
	}
	if (O.fail && st >= 400)
		die(22, "The requested URL returned error: %d", st);
	if (g_outfd < 0 && O.out)
		(void)out_fd();	/* an empty body still creates the file */
	print_w();
	return 0;
}
