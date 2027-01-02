/* tc100_httpsd.c: lightweight non-blocking TLS 1.2 reverse proxy for BusyBox httpd + httpfront.
 * Designed for low CPU overhead on ARM926EJ-S (480 MHz, no AES hardware):
 *   - Single-process poll() event loop, zero-malloc connection slots
 *   - HTTP/1.1 Keep-Alive (+ chunked framing for CGI responses without Content-Length) so dashboards only handshake once
 *   - TLS session tickets (RFC 5077) + 32-entry server session cache across reconnects
 *   - ChaCha20-Poly1305 preferred before AES-128-GCM, X25519 + ECDSA P-256 self-signed cert cached in /mnt/config
 *   - An imported certificate (P36-01, Settings -> Security): https-cert-custom.pem + https-key-custom.pem in the settings
 *     folder win over the generated pair while they load, match and are not expired; the generated files are never
 *     touched by an import and an import never by the regeneration. The CLI modes (--check-cert, --install-cert,
 *     --cert-info, below) validate and install it for www/cgi-bin/httpscert_admin.cgi.
 *   - Drops root to uid:gid (-D) after loading https-key.pem and binding port 443; nice(+5) yields CPU to tc100_rtsp. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <grp.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <poll.h>
#include <signal.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stddef.h>
#include <sys/file.h>
#include <sys/mman.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>
#include <arpa/inet.h>

#include "tc100_tls.h"	/* Mbed TLS 3.6 LTS and 4.x: RNG, key generation, the required mechanisms */
#include "mbedtls/oid.h"
#include "mbedtls/x509_crt.h"
#ifdef MBEDTLS_SSL_SESSION_TICKETS
#include "mbedtls/ssl_ticket.h"
#endif
#ifdef MBEDTLS_SSL_CACHE_C
#include "mbedtls/ssl_cache.h"
#endif

#include "httpsd_http.h"

/* the cipher suite and the group offered first (ARM926: ChaCha20-Poly1305 and X25519 are 3-5 times faster than AES-GCM
 * and P-256 in software, docs/linux-port/upgrade-3.2/https.md): a library without them must not build a slower daemon */
#if !defined(PSA_WANT_ALG_CHACHA20_POLY1305) || !defined(PSA_WANT_KEY_TYPE_CHACHA20) || !defined(PSA_WANT_ECC_MONTGOMERY_255)
#error "tc100-httpsd: Mbed TLS without ChaCha20-Poly1305 or X25519"
#endif

#ifndef MSG_NOSIGNAL
#define MSG_NOSIGNAL 0
#endif

enum {
	S_FREE = 0,
	S_HS_WAIT,
	S_HS,
	S_REQ_HDR,
	S_BE_CONN,
	S_REQ_SEND,
	S_REQ_BODY,
	S_RESP_HDR,
	S_RESP_BODY,
	S_CLOSE
};

struct conn {
	int state;
	int cfd, bfd;
	uint32_t ip;
	char ip_str[20];
	uint64_t t_last, t_idle;
	uint64_t t_hdr;		/* first byte of the request being read (S_REQ_HDR): header deadline, AU-02 */
	uint64_t t_body;	/* end of the request headers: body deadline, AU-19 (b) */
	int ssl_on, hs_counted, hs_want;
	mbedtls_ssl_context ssl;

	size_t ibuf_len, req_hdr_len, req_body_rem;
	struct httpsd_req req;

	size_t obuf_len, resp_hdr_len, resp_body_rem;
	struct httpsd_resp resp;
	int body_mode;
	int be_eof;
	int chunk_done;

	size_t tx_off, tx_len;
	int req_sent_off;
	int req_sent_len;

	/* AU-24: the three buffers stay last and together. accept zeroes only the fields above (CONN_ZERO_LEN) and a
	 * closed slot gives their whole pages back (conn_drop_bufs), so a slot does not keep ~48 KiB resident while it
	 * waits; every reader is bounded by the matching *_len, never by a zero byte */
	char ibuf[HTTPSD_IBUF];
	char obuf[HTTPSD_OBUF];
	char txbuf[HTTPSD_TXBUF];
};
#define CONN_ZERO_LEN offsetof(struct conn, ibuf)

static struct {
	int lfd, debug, lockout_on, max_conns, nice_val;
	uintptr_t pgsz;		/* page size, for conn_drop_bufs */
	unsigned port, be_port;
	char cdir[128], hostname[80], ip_str[32];
	struct httpsd_nets nets;
	struct httpsd_lockout lockout;
	mbedtls_x509_crt crt;
	mbedtls_pk_context key;
	/* P36-01: an imported certificate is in crt/key (custom = 1) and the camera's own pair is kept ready in own_*, to be
	 * swapped in place if the import turns out expired once the clock is set (custom_recheck) */
	int custom, own_ready;
	mbedtls_x509_crt own_crt;
	mbedtls_pk_context own_key;
	uint64_t next_recheck, recheck_ms;
	mbedtls_ssl_config conf;
#ifdef MBEDTLS_SSL_SESSION_TICKETS
	mbedtls_ssl_ticket_context ticket;
#endif
#ifdef MBEDTLS_SSL_CACHE_C
	mbedtls_ssl_cache_context cache;
#endif
	struct conn conns[8];
	unsigned long hs_total, hs_resumed, req_total;
	volatile sig_atomic_t quit;
} G;

static const int CIPHERS[] = {
#ifdef MBEDTLS_SSL_PROTO_TLS1_3
	MBEDTLS_TLS1_3_CHACHA20_POLY1305_SHA256,
	MBEDTLS_TLS1_3_AES_128_GCM_SHA256,
#endif
	MBEDTLS_TLS_ECDHE_ECDSA_WITH_CHACHA20_POLY1305_SHA256,
	MBEDTLS_TLS_ECDHE_ECDSA_WITH_AES_128_GCM_SHA256,
#ifdef MBEDTLS_KEY_EXCHANGE_ECDHE_RSA_ENABLED
	/* P36-01: only used when an imported certificate has an RSA key (the camera's own is ECDSA) */
	MBEDTLS_TLS_ECDHE_RSA_WITH_CHACHA20_POLY1305_SHA256,
	MBEDTLS_TLS_ECDHE_RSA_WITH_AES_128_GCM_SHA256,
#endif
	0
};

static const uint16_t GROUPS[] = {
	MBEDTLS_SSL_IANA_TLS_GROUP_X25519,
	MBEDTLS_SSL_IANA_TLS_GROUP_SECP256R1,
	0
};

static uint64_t now_ms(void)
{
	struct timespec t;

	clock_gettime(CLOCK_MONOTONIC, &t);
	return (uint64_t)t.tv_sec * 1000ULL + (uint64_t)t.tv_nsec / 1000000ULL;
}

static void logf_(const char *fmt, ...)
{
	va_list ap;
	char b[320];
	int n;

	va_start(ap, fmt);
	n = vsnprintf(b, sizeof b - 1, fmt, ap);
	va_end(ap);
	if (n < 0) return;
	if (n > (int)sizeof b - 2) n = (int)sizeof b - 2;
	b[n++] = '\n';
	(void)!write(2, b, (size_t)n);
}
#define LOG(...) logf_("tc100-httpsd: " __VA_ARGS__)
#define DBG(...) do { if (G.debug) logf_("tc100-httpsd: " __VA_ARGS__); } while (0)

static void on_term(int sig) { (void)sig; G.quit = 1; }

static void set_nonblock(int fd)
{
	int fl = fcntl(fd, F_GETFL, 0);

	if (fl >= 0) (void)fcntl(fd, F_SETFL, fl | O_NONBLOCK);
}

static void set_nodelay(int fd)
{
	int one = 1;

	(void)setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, &one, sizeof one);
}

static int bio_send(void *ctx, const unsigned char *buf, size_t len)
{
	int fd = *(int *)ctx;
	ssize_t r = send(fd, buf, len, MSG_NOSIGNAL);

	if (r < 0) {
		if (errno == EAGAIN || errno == EWOULDBLOCK || errno == EINTR)
			return MBEDTLS_ERR_SSL_WANT_WRITE;
		return MBEDTLS_ERR_SSL_INTERNAL_ERROR;
	}
	return (int)r;
}

static int bio_recv(void *ctx, unsigned char *buf, size_t len)
{
	int fd = *(int *)ctx;
	ssize_t r = recv(fd, buf, len, 0);

	if (r < 0) {
		if (errno == EAGAIN || errno == EWOULDBLOCK || errno == EINTR)
			return MBEDTLS_ERR_SSL_WANT_READ;
		return MBEDTLS_ERR_SSL_INTERNAL_ERROR;
	}
	if (r == 0) return 0;
	return (int)r;
}

static int write_atomic(const char *path, const char *data, mode_t mode)
{
	char tmp[200];
	int fd;
	size_t n = strlen(data);

	snprintf(tmp, sizeof tmp, "%s.tmp", path);
	/* the name is predictable and the folder may be /tmp (the state file), the caller root: never follow a planted link,
	 * never reuse a file that is already there (unlink, then O_EXCL | O_NOFOLLOW), mode on the descriptor */
	unlink(tmp);
	fd = open(tmp, O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW, 0600);
	if (fd < 0) return -1;
	if (write(fd, data, n) != (ssize_t)n) { close(fd); unlink(tmp); return -1; }
	fsync(fd);
	if (fchmod(fd, mode) < 0) { close(fd); unlink(tmp); return -1; }
	close(fd);
	return rename(tmp, path);
}

/* ---- P36-01: imported certificate ---------------------------------------------------------------------------------
 * Files (settings folder, kept by cfg-persist like https-cert.pem): https-cert-custom.pem (chain, leaf first, 0644) and
 * https-key-custom.pem (0600). Their presence is the switch: no file, nothing changes. The pair is installed with two
 * renames (key first, certificate last); a crash between them leaves a pair that does not match, which is refused at
 * the next start (the camera's own certificate is used, the files stay for the admin to see and remove). */
#define CUSTOM_CERT "https-cert-custom.pem"
#define CUSTOM_KEY "https-key-custom.pem"
#define CUSTOM_MAX 16384	/* cert chain + key as installed: the settings slots hold 36000 bytes packed in all */
#define CLOCK_MIN 1735689600LL	/* 2025-01-01: an earlier clock is not set yet (no NTP), validity is not judged */
#define EXPIRY_WARN_DAYS 30

static int clock_ok(void)
{
	struct timespec t;

	return clock_gettime(CLOCK_REALTIME, &t) == 0 && t.tv_sec >= CLOCK_MIN;
}

static const char *g_reason = "NONE";

/* what the daemon serves, for the settings page (the CGI cannot know it from the files: an expired or unreadable import
 * is skipped): "state=custom|own", "reason=OK|NONE|EXPIRED|MISMATCH|UNREADABLE". Written at the start, as root. */
static void write_state(const char *state, const char *reason)
{
	char b[96], path[160];
	const char *e = getenv("TC100_HTTPSD_STATE");

	snprintf(b, sizeof b, "state=%s\nreason=%s\n", state, reason);
	snprintf(path, sizeof path, "%s", e && *e ? e : "/tmp/https-cert.state");
	(void)write_atomic(path, b, 0644);
}

static unsigned char g_pem_c[65536], g_pem_k[16384];

static void zero_buf(unsigned char *p, size_t n)
{
	volatile unsigned char *v = p;

	while (n--) *v++ = 0;
}

static int read_pem_nofollow(const char *path, unsigned char *buf, size_t cap, size_t *out_len, int *enoent)
{
	struct stat sb;
	size_t sz, got = 0;
	int fd;

	*out_len = 0;
	if (enoent) *enoent = 0;
	fd = open(path, O_RDONLY | O_NOFOLLOW);
	if (fd < 0) {
		if (enoent && errno == ENOENT) *enoent = 1;
		return -1;
	}
	if (fstat(fd, &sb) != 0 || !S_ISREG(sb.st_mode) || sb.st_size <= 0 || (size_t)sb.st_size >= cap) {
		close(fd);
		return -1;
	}
	sz = (size_t)sb.st_size;
	while (got < sz) {
		ssize_t r = read(fd, buf + got, sz - got);

		if (r < 0 && errno == EINTR) continue;
		if (r <= 0) { zero_buf(buf, got); close(fd); return -1; }
		got += (size_t)r;
	}
	close(fd);
	buf[got] = 0;
	*out_len = got + 1;
	return 0;
}

static int custom_try(const char *kp, const char *cp, int *cert_missing)
{
	size_t clen = 0, klen = 0;
	int c_enoent = 0, pk_r, crt_r;

	if (cert_missing) *cert_missing = 0;
	if (read_pem_nofollow(cp, g_pem_c, sizeof g_pem_c, &clen, &c_enoent) != 0) {
		if (c_enoent) {
			if (cert_missing) *cert_missing = 1;
			return 0;
		}
		g_reason = "UNREADABLE";
		LOG("imported certificate in %s cannot be read: using the camera's own certificate", G.cdir);
		return 0;
	}
	if (read_pem_nofollow(kp, g_pem_k, sizeof g_pem_k, &klen, NULL) != 0) {
		zero_buf(g_pem_c, clen);
		g_reason = "UNREADABLE";
		LOG("imported certificate in %s cannot be read: using the camera's own certificate", G.cdir);
		return 0;
	}
	mbedtls_pk_init(&G.key);
	mbedtls_x509_crt_init(&G.crt);
	pk_r = mbedtls_pk_parse_key(&G.key, g_pem_k, klen, NULL, 0 TC_RNG);
	zero_buf(g_pem_k, klen);
	crt_r = pk_r ? -1 : mbedtls_x509_crt_parse(&G.crt, g_pem_c, clen);
	zero_buf(g_pem_c, clen);
	if (pk_r || crt_r) {
		g_reason = "UNREADABLE";
		LOG("imported certificate in %s cannot be read: using the camera's own certificate", G.cdir);
	} else if (mbedtls_pk_check_pair(&G.crt.pk, &G.key TC_RNG)) {
		g_reason = "MISMATCH";
		LOG("imported certificate and key in %s do not match: using the camera's own certificate", G.cdir);
	} else if (clock_ok() && mbedtls_x509_time_is_past(&G.crt.valid_to)) {
		g_reason = "EXPIRED";
		LOG("imported certificate in %s has expired: using the camera's own certificate (import a new one)", G.cdir);
	} else {
		g_reason = "OK";
		return 1;
	}
	mbedtls_pk_free(&G.key);
	mbedtls_x509_crt_free(&G.crt);
	return 0;
}

static int custom_load(void)
{
	char kp[160], cp[160], np[170];
	int c_missing = 0, np_missing = 0, kfd;

	snprintf(kp, sizeof kp, "%s/" CUSTOM_KEY, G.cdir);
	snprintf(cp, sizeof cp, "%s/" CUSTOM_CERT, G.cdir);
	snprintf(np, sizeof np, "%s.new", cp);
	if (custom_try(kp, cp, &c_missing)) return 1;
	if (c_missing) {
		kfd = open(kp, O_RDONLY | O_NOFOLLOW);
		if (kfd >= 0) {
			close(kfd);
			LOG("ignoring " CUSTOM_KEY " in %s: no " CUSTOM_CERT, G.cdir);
		}
		return 0;
	}
	/* an install cut between its two renames (new key, old certificate, new certificate still as .new): finish it */
	if (strcmp(g_reason, "MISMATCH") == 0 && custom_try(kp, np, &np_missing)) {
		LOG("completing an interrupted certificate import in %s", G.cdir);
		if (rename(np, cp) != 0) LOG("could not rename " CUSTOM_CERT ".new (using it as it is)");
		return 1;
	}
	return 0;
}

struct cinfo {
	char subject[200], issuer[200], nb[24], na[24], sha[96], ktype[16];
	int self_signed, nchain, bits, expired, notyet, have_days;
	long days_left;
};
struct verdict {
	const char *code;
	char msg[200];
};
static int vfail(struct verdict *v, const char *code, const char *fmt, ...)
{
	va_list ap;

	v->code = code;
	va_start(ap, fmt);
	vsnprintf(v->msg, sizeof v->msg, fmt, ap);
	va_end(ap);
	return -1;
}

static void fmt_time(char *o, size_t n, const mbedtls_x509_time *t)
{
	snprintf(o, n, "%04d-%02d-%02dT%02d:%02d:%02dZ", t->year, t->mon, t->day, t->hour, t->min, t->sec);
}

static void cert_describe(const mbedtls_x509_crt *c, struct cinfo *ci)
{
	static const char hx[] = "0123456789ABCDEF";
	unsigned char h[32];
	size_t hl = 0, i;

	memset(ci, 0, sizeof *ci);
	if (mbedtls_x509_dn_gets(ci->subject, sizeof ci->subject, &c->subject) < 0) ci->subject[0] = 0;
	if (mbedtls_x509_dn_gets(ci->issuer, sizeof ci->issuer, &c->issuer) < 0) ci->issuer[0] = 0;
	for (i = 0; ci->subject[i]; i++) if ((unsigned char)ci->subject[i] < 32) ci->subject[i] = '?';
	for (i = 0; ci->issuer[i]; i++) if ((unsigned char)ci->issuer[i] < 32) ci->issuer[i] = '?';
	fmt_time(ci->nb, sizeof ci->nb, &c->valid_from);
	fmt_time(ci->na, sizeof ci->na, &c->valid_to);
	if (psa_hash_compute(PSA_ALG_SHA_256, c->raw.p, c->raw.len, h, sizeof h, &hl) == PSA_SUCCESS && hl == 32) {
		for (i = 0; i < 32; i++) {
			ci->sha[i * 3] = hx[h[i] >> 4];
			ci->sha[i * 3 + 1] = hx[h[i] & 15];
			ci->sha[i * 3 + 2] = i < 31 ? ':' : 0;
		}
	}
	ci->self_signed = c->subject_raw.len == c->issuer_raw.len && memcmp(c->subject_raw.p, c->issuer_raw.p, c->subject_raw.len) == 0;
	for (; c; c = c->next) ci->nchain++;
}

/* what depends on the clock and on the key of the leaf certificate */
static void cert_describe_leaf(const mbedtls_x509_crt *c, struct cinfo *ci)
{
	struct tm tm;
	struct timespec now;

	cert_describe(c, ci);
	ci->bits = (int)mbedtls_pk_get_bitlen(&c->pk);
	snprintf(ci->ktype, sizeof ci->ktype, tc_tls_pk_kind(&c->pk) == 1 ? "RSA" : "EC");
	if (clock_ok() && clock_gettime(CLOCK_REALTIME, &now) == 0) {
		memset(&tm, 0, sizeof tm);
		tm.tm_year = c->valid_to.year - 1900; tm.tm_mon = c->valid_to.mon - 1; tm.tm_mday = c->valid_to.day;
		tm.tm_hour = c->valid_to.hour; tm.tm_min = c->valid_to.min; tm.tm_sec = c->valid_to.sec;
		ci->have_days = 1;
		ci->days_left = (long)((timegm(&tm) - now.tv_sec) / 86400);
		ci->expired = mbedtls_x509_time_is_past(&c->valid_to);
		ci->notyet = mbedtls_x509_time_is_future(&c->valid_from);
	}
}

static void emit(const char *k, const char *v)
{
	printf("%s=", k);
	for (; *v; v++) putchar((unsigned char)*v < 32 || *v == 127 ? '?' : *v);
	putchar('\n');
}

static void emit_info(const struct cinfo *ci)
{
	char b[48];

	emit("subject", ci->subject);
	emit("issuer", ci->issuer);
	emit("not_before", ci->nb);
	emit("not_after", ci->na);
	emit("sha256", ci->sha);
	emit("self_signed", ci->self_signed ? "1" : "0");
	if (ci->ktype[0]) {
		snprintf(b, sizeof b, ci->ktype[0] == 'R' ? "RSA %d" : "EC P-%d", ci->bits);
		emit("key", b);
	}
	snprintf(b, sizeof b, "%d", ci->nchain);
	emit("chain", b);
	if (ci->have_days) {
		snprintf(b, sizeof b, "%ld", ci->days_left);
		emit("days_left", b);
		emit("expired", ci->expired ? "1" : "0");
	}
}

static char s_in[HTTPSD_BUNDLE_MAX + 2], s_blk[HTTPSD_BUNDLE_MAX + 2], s_out_c[CUSTOM_MAX + 8], s_out_k[CUSTOM_MAX + 8];

static void wipe(void *p, size_t n)
{
	volatile unsigned char *v = p;

	while (n--) *v++ = 0;
}

/* Validate a bundle (certificate chain, leaf first, then the key). 0, or -1 with the verdict. Never prints the key. */
static int bundle_validate(size_t n, struct httpsd_bundle *b, struct cinfo *ci, struct verdict *v, int *warn_notyet, int *warn_clock)
{
	static const char *const perr[] = { "OK", "EMPTY", "TOO_LARGE", "BAD_PEM", "NO_CERT", "NO_KEY", "TWO_KEYS",
					    "TOO_MANY_CERTS", "ENCRYPTED_KEY", "UNSUPPORTED_BLOCK" };
	static const char *const pmsg[] = {
		"", "nothing to import", "the upload is larger than 32 KB", "a PEM block is malformed or cut",
		"no certificate in the upload", "no private key in the upload (certificate and key go together)",
		"more than one private key in the upload", "more than 5 certificates in the chain",
		"the private key is encrypted: remove its passphrase first", "a block other than CERTIFICATE / PRIVATE KEY in the upload"
	};
	mbedtls_x509_crt crt;
	mbedtls_pk_context key;
	size_t tot = 0, i;
	int r, rc = -1;

	*warn_notyet = *warn_clock = 0;
	r = httpsd_pem_bundle(s_in, n, b);
	if (r) return vfail(v, perr[r], "%s", pmsg[r]);
	for (i = 0; i < (size_t)b->ncerts; i++) tot += b->cert_len[i] + 1;
	if (tot + b->key_len + 1 > CUSTOM_MAX)
		return vfail(v, "TOO_LARGE", "certificate chain and key together are larger than %d bytes", CUSTOM_MAX);

	mbedtls_x509_crt_init(&crt);
	mbedtls_pk_init(&key);
	for (i = 0; i < (size_t)b->ncerts; i++) {
		memcpy(s_blk, s_in + b->cert_off[i], b->cert_len[i]);
		s_blk[b->cert_len[i]] = '\n';
		s_blk[b->cert_len[i] + 1] = 0;
		if (mbedtls_x509_crt_parse(&crt, (unsigned char *)s_blk, b->cert_len[i] + 2)) {
			vfail(v, "CERT_PARSE", "certificate %d of the upload cannot be parsed", (int)i + 1);
			goto out;
		}
	}
	memcpy(s_blk, s_in + b->key_off, b->key_len);
	s_blk[b->key_len] = '\n';
	s_blk[b->key_len + 1] = 0;
	r = mbedtls_pk_parse_key(&key, (unsigned char *)s_blk, b->key_len + 2, NULL, 0 TC_RNG);
	wipe(s_blk, sizeof s_blk);
	if (r) {
		vfail(v, "KEY_PARSE", "the private key cannot be read (RSA 2048-4096 or EC P-256 / P-384, PEM, no passphrase)");
		goto out;
	}
	if (tc_tls_pk_kind(&key) == 1) {
		size_t bits = mbedtls_pk_get_bitlen(&key);

		if (bits < 2048 || bits > 4096) {
			vfail(v, "KEY_SIZE", "RSA key of %d bits: 2048 to 4096 are accepted", (int)bits);
			goto out;
		}
	} else if (tc_tls_pk_kind(&key) == 2) {
		size_t bits = mbedtls_pk_get_bitlen(&key);

		if (bits != 256 && bits != 384) {
			vfail(v, "KEY_SIZE", "EC key of %d bits: only P-256 and P-384 are accepted", (int)bits);
			goto out;
		}
	} else {
		vfail(v, "KEY_TYPE", "key type not supported (RSA or EC P-256 / P-384)");
		goto out;
	}
	if (mbedtls_pk_check_pair(&crt.pk, &key TC_RNG)) {
		const mbedtls_x509_crt *c;

		for (c = crt.next; c; c = c->next) {
			if (mbedtls_pk_check_pair(&c->pk, &key TC_RNG) == 0) {
				vfail(v, "LEAF_ORDER", "the key matches a later certificate: put the server certificate first, then the chain");
				goto out;
			}
		}
		vfail(v, "KEY_MISMATCH", "the private key does not match the first certificate");
		goto out;
	}
	cert_describe_leaf(&crt, ci);
	if (mbedtls_x509_crt_check_key_usage(&crt, MBEDTLS_X509_KU_DIGITAL_SIGNATURE) ||
	    mbedtls_x509_crt_check_extended_key_usage(&crt, MBEDTLS_OID_SERVER_AUTH, MBEDTLS_OID_SIZE(MBEDTLS_OID_SERVER_AUTH))) {
		vfail(v, "NOT_FOR_SERVER", "the certificate's key usage does not allow a TLS server (digitalSignature, serverAuth)");
		goto out;
	}
	if (!ci->have_days) {
		*warn_clock = 1;	/* clock not set: validity cannot be judged */
	} else if (ci->expired) {
		vfail(v, "EXPIRED", "the certificate expired on %s", ci->na);
		goto out;
	} else if (ci->notyet) {
		*warn_notyet = 1;
	}
	rc = 0;
out:
	wipe(s_blk, sizeof s_blk);
	mbedtls_pk_free(&key);
	mbedtls_x509_crt_free(&crt);
	return rc;
}

static ssize_t read_input(const char *path)
{
	size_t n = 0;
	int failed = 0;
	int fd = strcmp(path, "-") == 0 ? 0 : open(path, O_RDONLY | O_NOFOLLOW);
	size_t lim = sizeof s_in - 1;

	if (fd < 0) return -1;
	/* standard input of a CGI is not always closed after the body: CONTENT_LENGTH, when set, ends the read */
	if (fd == 0 && getenv("CONTENT_LENGTH") && *getenv("CONTENT_LENGTH")) {
		char *e;
		unsigned long cl = strtoul(getenv("CONTENT_LENGTH"), &e, 10);

		if (*e == 0 && cl < lim) lim = cl;
	}
	alarm(10);	/* an upload that stalls does not hold the process */
	for (;;) {
		ssize_t r;
		size_t want;

		if (n >= lim) break;
		/* bounded by the buffer as well as by lim (lim never exceeds it): with _FORTIFY_SOURCE the compiler checks the
		 * size given to read() against s_in, and the old "n = (size_t)-1" error value made it see a wrapped size */
		want = lim - n;
		if (want > sizeof s_in - 1 - n) want = sizeof s_in - 1 - n;
		r = read(fd, s_in + n, want);
		if (r < 0) { if (errno == EINTR) continue; failed = 1; break; }
		if (r == 0) break;
		n += (size_t)r;
	}
	alarm(0);
	if (fd != 0) close(fd);
	return failed ? -1 : (ssize_t)n;
}

/* the new file is made 0600, mode set after the write; the old one stays until the rename */
static int write_new(char *tmp, size_t tsz, const char *path, const char *data, size_t n, mode_t mode)
{
	int fd;
	size_t off = 0;

	snprintf(tmp, tsz, "%s.new", path);
	unlink(tmp);
	fd = open(tmp, O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW, 0600);
	if (fd < 0) return -1;
	while (off < n) {
		ssize_t w = write(fd, data + off, n - off);

		if (w < 0 && errno == EINTR) continue;
		if (w <= 0) { close(fd); unlink(tmp); return -1; }
		off += (size_t)w;
	}
	if (fchmod(fd, mode) < 0 || fsync(fd) < 0) { close(fd); unlink(tmp); return -1; }
	close(fd);
	return 0;
}

static int install_pair(const struct httpsd_bundle *b, const char *dir)
{
	char kp[160], cp[160], kt[176], ct[176];
	size_t cl = 0, kl;
	int i, rc = -1, lfd;

	for (i = 0; i < b->ncerts; i++) {
		memcpy(s_out_c + cl, s_in + b->cert_off[i], b->cert_len[i]);
		cl += b->cert_len[i];
		s_out_c[cl++] = '\n';
	}
	memcpy(s_out_k, s_in + b->key_off, b->key_len);
	kl = b->key_len;
	s_out_k[kl++] = '\n';
	snprintf(kp, sizeof kp, "%s/" CUSTOM_KEY, dir);
	snprintf(cp, sizeof cp, "%s/" CUSTOM_CERT, dir);
	/* one install at a time (the CGI serialises install and revert too); the lock goes with the process */
	lfd = open("/tmp/.tc100-httpsd-cert.lock", O_RDWR | O_CREAT | O_NOFOLLOW, 0600);
	if (lfd < 0 || flock(lfd, LOCK_EX | LOCK_NB) != 0) {
		if (lfd >= 0) close(lfd);
		wipe(s_out_k, sizeof s_out_k);
		return -1;
	}
	if (write_new(kt, sizeof kt, kp, s_out_k, kl, 0600) == 0) {
		if (write_new(ct, sizeof ct, cp, s_out_c, cl, 0644) == 0) {
			if (rename(kt, kp) == 0) {
				/* if this second rename fails the certificate stays as .new: the next start completes it */
				if (rename(ct, cp) == 0) rc = 0;
			} else {
				unlink(kt);
				unlink(ct);
			}
		} else {
			unlink(kt);
		}
	}
	wipe(s_out_k, sizeof s_out_k);
	close(lfd);
	return rc;
}

/* --check-cert FILE|-  and  --install-cert FILE|- DIR: one `key=value` per line on standard output, never the key.
 * exit 0 accepted (installed), 3 refused (error=CODE, message=...), 4 could not write, 2 usage */
static int cli_import(const char *path, const char *dir)
{
	struct httpsd_bundle b;
	struct cinfo ci;
	struct verdict v = { NULL, "" };
	ssize_t n = read_input(path);
	int wn, wc, rc;

	if (n < 0) { emit("error", "READ_FAILED"); emit("message", "the upload cannot be read"); rc = 3; goto out; }
	if ((size_t)n > HTTPSD_BUNDLE_MAX) { emit("error", "TOO_LARGE"); emit("message", "the upload is larger than 32 KB"); rc = 3; goto out; }
	if (bundle_validate((size_t)n, &b, &ci, &v, &wn, &wc)) {
		emit("error", v.code);
		emit("message", v.msg);
		rc = 3;
		goto out;
	}
	if (dir && install_pair(&b, dir)) {
		emit("error", "WRITE_FAILED");
		emit("message", "the certificate could not be written to the settings folder");
		rc = 4;
		goto out;
	}
	emit("ok", "1");
	emit_info(&ci);
	if (wn) emit("warn", "NOT_YET_VALID");
	if (wc) emit("warn", "CLOCK_UNSET");
	if (ci.have_days && ci.days_left <= EXPIRY_WARN_DAYS) emit("warn", "EXPIRES_SOON");
	rc = 0;
out:
	wipe(s_in, sizeof s_in);
	wipe(s_out_k, sizeof s_out_k);
	return rc;
}

/* --cert-info FILE: the same facts about a certificate file (the camera's own, or the imported chain) */
static int cli_info(const char *path)
{
	mbedtls_x509_crt crt;
	struct cinfo ci;

	mbedtls_x509_crt_init(&crt);
	if (mbedtls_x509_crt_parse_file(&crt, path)) {
		emit("error", "CERT_PARSE");
		emit("message", "the certificate file cannot be read");
		mbedtls_x509_crt_free(&crt);
		return 3;
	}
	cert_describe_leaf(&crt, &ci);
	emit("ok", "1");
	emit_info(&ci);
	if (ci.have_days && ci.days_left <= EXPIRY_WARN_DAYS) emit("warn", "EXPIRES_SOON");
	mbedtls_x509_crt_free(&crt);
	return 0;
}

static int cli_main(int argc, char **argv)
{
	int rc = 2;

	if (psa_crypto_init() != PSA_SUCCESS) { emit("error", "NO_ENTROPY"); emit("message", "crypto library not ready"); return 4; }
	if (strcmp(argv[1], "--check-cert") == 0 && argc == 3) rc = cli_import(argv[2], NULL);
	else if (strcmp(argv[1], "--install-cert") == 0 && argc == 4) rc = cli_import(argv[2], argv[3]);
	else if (strcmp(argv[1], "--cert-info") == 0 && argc == 3) rc = cli_info(argv[2]);
	else fprintf(stderr, "usage: tc100-httpsd --check-cert FILE|- | --install-cert FILE|- DIR | --cert-info CERTFILE\n");
	fflush(stdout);
	return rc;
}

static int own_cert_load(void)
{
	char kp[160], cp[160], subj[128];
	static char kpem[1024], cpem[2048];
	mbedtls_x509write_cert w;
	mbedtls_pk_context k;
	unsigned char serial[8], san[512];
	int slen, r;

	snprintf(kp, sizeof kp, "%s/https-key.pem", G.cdir);
	snprintf(cp, sizeof cp, "%s/https-cert.pem", G.cdir);
	mbedtls_pk_init(&G.key);
	mbedtls_x509_crt_init(&G.crt);
	if (!mbedtls_pk_parse_keyfile(&G.key, kp, NULL TC_RNG) &&
	    !mbedtls_x509_crt_parse_file(&G.crt, cp)) {
		if (G.crt.valid_to.year - G.crt.valid_from.year > 3) {
			LOG("upgrading legacy long-lived CA:TRUE certificate in %s to leaf cert (AU-49)", G.cdir);
		} else if (mbedtls_x509_time_is_past(&G.crt.valid_to)) {
			LOG("renewing expired certificate in %s", G.cdir);
		} else if (!httpsd_serial_minimal(G.crt.serial.p, G.crt.serial.len)) {
			LOG("renewing the certificate in %s: its serial number is not minimally encoded (OpenSSL and Go clients refuse it)", G.cdir);
		} else {
			return 0;
		}
	}
	mbedtls_pk_free(&G.key);
	mbedtls_x509_crt_free(&G.crt);
	mbedtls_pk_init(&G.key);
	mbedtls_x509_crt_init(&G.crt);

	mbedtls_pk_init(&k);
	if ((r = tc_tls_gen_p256(&k)) || (r = tc_tls_random(serial, sizeof serial))) {
		LOG("ECDSA keygen failed (-0x%x)", -r);
		mbedtls_pk_free(&k);
		return -1;
	}
	httpsd_serial_fix(serial);

	snprintf(subj, sizeof subj, "CN=%s", G.hostname[0] ? G.hostname : "tc100");
	slen = httpsd_build_san_der(G.hostname, G.ip_str, san, sizeof san);

	static const unsigned char eku_server_auth[] = {
		0x30, 0x0a, 0x06, 0x08, 0x2b, 0x06, 0x01, 0x05, 0x05, 0x07, 0x03, 0x01
	};
	char nb[16] = "20250101000000", na[16] = "20270401000000";
	struct timespec ts_now;

	/* AU-49: leaf certificate (CA:FALSE, digitalSignature, EKU serverAuth, <= 820 days for Safari/Firefox). */
	if (clock_gettime(CLOCK_REALTIME, &ts_now) == 0 && ts_now.tv_sec >= 1735689600) {
		struct tm tmb, tma;
		time_t tb = ts_now.tv_sec - 86400;
		time_t ta = ts_now.tv_sec + 820LL * 86400LL;
		if (gmtime_r(&tb, &tmb) && gmtime_r(&ta, &tma)) {
			strftime(nb, sizeof nb, "%Y%m%d%H%M%S", &tmb);
			strftime(na, sizeof na, "%Y%m%d%H%M%S", &tma);
		}
	}

	mbedtls_x509write_crt_init(&w);
	mbedtls_x509write_crt_set_md_alg(&w, MBEDTLS_MD_SHA256);
	mbedtls_x509write_crt_set_subject_key(&w, &k);
	mbedtls_x509write_crt_set_issuer_key(&w, &k);
	mbedtls_x509write_crt_set_version(&w, MBEDTLS_X509_CRT_VERSION_3);
	r = mbedtls_x509write_crt_set_subject_name(&w, subj) ||
	    mbedtls_x509write_crt_set_issuer_name(&w, subj) ||
	    mbedtls_x509write_crt_set_serial_raw(&w, serial, sizeof serial) ||
	    mbedtls_x509write_crt_set_validity(&w, nb, na) ||
	    mbedtls_x509write_crt_set_basic_constraints(&w, 0, -1) ||
	    mbedtls_x509write_crt_set_key_usage(&w, MBEDTLS_X509_KU_DIGITAL_SIGNATURE) ||
	    mbedtls_x509write_crt_set_extension(&w, MBEDTLS_OID_EXTENDED_KEY_USAGE,
						MBEDTLS_OID_SIZE(MBEDTLS_OID_EXTENDED_KEY_USAGE),
						0, eku_server_auth, sizeof eku_server_auth);
	if (!r && slen > 0) {
		r = mbedtls_x509write_crt_set_extension(&w, MBEDTLS_OID_SUBJECT_ALT_NAME,
							MBEDTLS_OID_SIZE(MBEDTLS_OID_SUBJECT_ALT_NAME),
							0, san, (size_t)slen);
	}
	if (!r) r = mbedtls_x509write_crt_pem(&w, (unsigned char *)cpem, sizeof cpem TC_RNG);
	if (!r) r = mbedtls_pk_write_key_pem(&k, (unsigned char *)kpem, sizeof kpem);
	mbedtls_x509write_crt_free(&w);
	mbedtls_pk_free(&k);
	if (r) { LOG("certificate write failed (-0x%x)", -r); return -1; }

	if (write_atomic(kp, kpem, 0600) || write_atomic(cp, cpem, 0644)) {
		LOG("warning: could not save certificate in %s", G.cdir);
	} else {
		LOG("generated persistent ECDSA P-256 certificate in %s", G.cdir);
	}
	if (mbedtls_pk_parse_key(&G.key, (unsigned char *)kpem, strlen(kpem) + 1, NULL, 0 TC_RNG) ||
	    mbedtls_x509_crt_parse(&G.crt, (unsigned char *)cpem, strlen(cpem) + 1)) {
		LOG("generated certificate failed self-parse");
		memset(kpem, 0, sizeof kpem);
		return -1;
	}
	memset(kpem, 0, sizeof kpem);
	return 0;
}

static int cert_init(void)
{
	if (custom_load()) {
		/* the camera's own pair is made ready too (shallow copies of the contexts are swapped around it) */
		mbedtls_x509_crt c = G.crt;
		mbedtls_pk_context kk = G.key;

		G.custom = 1;
		mbedtls_x509_crt_init(&G.crt);
		mbedtls_pk_init(&G.key);
		if (own_cert_load() == 0) {
			G.own_crt = G.crt;
			G.own_key = G.key;
			G.own_ready = 1;
		} else {
			/* a half-parsed own pair must not be overwritten below without being freed */
			mbedtls_x509_crt_free(&G.crt);
			mbedtls_pk_free(&G.key);
			LOG("the camera's own certificate could not be made: no fallback if the import expires");
		}
		G.crt = c;
		G.key = kk;
		LOG("using the imported certificate in %s", G.cdir);
		write_state("custom", "OK");
		return 0;
	}
	if (own_cert_load()) return -1;
	write_state("own", g_reason);
	return 0;
}

/* the clock is often set after the start (NTP): an import that expired, or that was judged on a wrong clock, is checked
 * again every few minutes and replaced in place by the camera's own pair (the TLS configuration points at G.crt / G.key).
 * A handshake that is cut across two loop iterations exactly at the swap can fail once (the client retries). The state
 * file is rewritten on a best-effort basis: by then root is dropped and /tmp is root-only, so the settings page also
 * derives "expired" from the certificate itself (httpscert_admin.cgi). */
static void custom_recheck(void)
{
	if (!G.custom || !clock_ok() || !mbedtls_x509_time_is_past(&G.crt.valid_to)) return;
	G.custom = 0;
	if (!G.own_ready) {
		LOG("imported certificate has expired and no own certificate is ready: still serving it");
		return;
	}
	mbedtls_x509_crt_free(&G.crt);
	mbedtls_pk_free(&G.key);
	G.crt = G.own_crt;
	G.key = G.own_key;
	G.own_ready = 0;
	LOG("imported certificate has expired: now serving the camera's own certificate");
	write_state("own", "EXPIRED");
}

static int tls_init(void)
{
	int r;

	mbedtls_ssl_config_init(&G.conf);
	if ((r = mbedtls_ssl_config_defaults(&G.conf, MBEDTLS_SSL_IS_SERVER,
					     MBEDTLS_SSL_TRANSPORT_STREAM,
					     MBEDTLS_SSL_PRESET_DEFAULT))) {
		LOG("ssl_config_defaults failed (-0x%x)", -r);
		return -1;
	}
	mbedtls_ssl_conf_min_tls_version(&G.conf, MBEDTLS_SSL_VERSION_TLS1_2);
#ifdef MBEDTLS_SSL_PROTO_TLS1_3
	{
		const char *t13 = getenv("HTTPSD_TLS13");
		mbedtls_ssl_conf_max_tls_version(&G.conf,
						 (t13 && t13[0] == '0') ? MBEDTLS_SSL_VERSION_TLS1_2
									: MBEDTLS_SSL_VERSION_TLS1_3);
	}
#else
	mbedtls_ssl_conf_max_tls_version(&G.conf, MBEDTLS_SSL_VERSION_TLS1_2);
#endif
	tc_tls_conf_rng(&G.conf);
	mbedtls_ssl_conf_ciphersuites(&G.conf, CIPHERS);
	mbedtls_ssl_conf_groups(&G.conf, GROUPS);
	if ((r = mbedtls_ssl_conf_own_cert(&G.conf, &G.crt, &G.key))) {
		LOG("ssl_conf_own_cert failed (-0x%x)", -r);
		return -1;
	}
#ifdef MBEDTLS_SSL_SESSION_TICKETS
	mbedtls_ssl_ticket_init(&G.ticket);
	if ((r = mbedtls_ssl_ticket_setup(&G.ticket, TC_TICKET_AEAD, 86400)) == 0) {
		mbedtls_ssl_conf_session_tickets_cb(&G.conf, mbedtls_ssl_ticket_write,
						    mbedtls_ssl_ticket_parse, &G.ticket);
	}
#endif
#ifdef MBEDTLS_SSL_CACHE_C
	mbedtls_ssl_cache_init(&G.cache);
	mbedtls_ssl_cache_set_max_entries(&G.cache, 32);
	mbedtls_ssl_cache_set_timeout(&G.cache, 3600);
	mbedtls_ssl_conf_session_cache(&G.conf, &G.cache, mbedtls_ssl_cache_get, mbedtls_ssl_cache_set);
#endif
	return 0;
}

#include "priv_drop.h"

static int listen_tcp(unsigned port)
{
	int fd = socket(AF_INET, SOCK_STREAM, 0), one = 1;
	struct sockaddr_in a;

	if (fd < 0) return -1;
	setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &one, sizeof one);
	memset(&a, 0, sizeof a);
	a.sin_family = AF_INET;
	a.sin_port = htons((uint16_t)port);
	a.sin_addr.s_addr = htonl(INADDR_ANY);
	if (bind(fd, (struct sockaddr *)&a, sizeof a) < 0 || listen(fd, 16) < 0) {
		close(fd);
		return -1;
	}
	set_nonblock(fd);
	return fd;
}

static void conn_close_be(struct conn *c)
{
	if (c->bfd >= 0) { close(c->bfd); c->bfd = -1; }
}

/* AU-24: the whole pages of a closed slot's buffers go back to the kernel (G.conns is in .bss, private anonymous
 * memory: they read as zero when touched again). Only pages that lie entirely inside ibuf..txbuf are dropped. */
static void conn_drop_bufs(struct conn *c)
{
	uintptr_t a, e;

	if (!G.pgsz) return;
	a = ((uintptr_t)c->ibuf + G.pgsz - 1) & ~(G.pgsz - 1);
	e = ((uintptr_t)c->txbuf + sizeof c->txbuf) & ~(G.pgsz - 1);
	if (e > a) (void)madvise((void *)a, (size_t)(e - a), MADV_DONTNEED);
}

static void conn_free(struct conn *c)
{
	int was_used = c->state != S_FREE;

	conn_close_be(c);
	if (c->ssl_on) {
		mbedtls_ssl_free(&c->ssl);
		c->ssl_on = 0;
	}
	if (c->cfd >= 0) { close(c->cfd); c->cfd = -1; }
	c->state = S_FREE;
	if (was_used) conn_drop_bufs(c);
}

static void conn_reset_ka(struct conn *c, uint64_t now)
{
	size_t left = c->ibuf_len > c->req_hdr_len ? c->ibuf_len - c->req_hdr_len : 0;

	conn_close_be(c);
	if (left > 0) memmove(c->ibuf, c->ibuf + c->req_hdr_len, left);
	c->ibuf_len = left;
	c->req_hdr_len = 0;
	c->req_body_rem = 0;
	c->obuf_len = 0;
	c->resp_hdr_len = 0;
	c->resp_body_rem = 0;
	c->tx_off = 0;
	c->tx_len = 0;
	c->be_eof = 0;
	c->chunk_done = 0;
	c->t_last = now;
	c->t_idle = now;
	c->t_hdr = now;		/* a pipelined tail left in ibuf is the start of the next request */
	c->state = S_REQ_HDR;
	/* the lockout was only checked at accept: a kept-alive connection could send wrong logins without limit, even
	 * from an address locked meanwhile. A blocked address gets no further request on this connection (the pipelined
	 * tail is dropped with it). */
	if (G.lockout_on && httpsd_lockout_blocked(&G.lockout, c->ip, now / 1000)) {
		c->ibuf_len = 0;
		c->state = S_CLOSE;
	}
}

static int send_http_err(struct conn *c, int code, const char *msg)
{
	int n = snprintf(c->txbuf, sizeof c->txbuf,
			 "HTTP/1.1 %d %s\r\nContent-Type: text/plain\r\nContent-Length: %zu\r\nConnection: close\r\n\r\n%s",
			 code, msg, strlen(msg), msg);
	if (n < 0 || (size_t)n >= sizeof c->txbuf) return -1;
	c->tx_off = 0;
	c->tx_len = (size_t)n;
	c->req.keepalive = 0;
	c->body_mode = HTTPSD_BODY_NONE;
	c->state = S_CLOSE;
	return 0;
}

/* Returns: 0 still sending, 1 all sent, -1 fatal error */
static int tls_flush(struct conn *c, uint64_t now)
{
	while (c->tx_off < c->tx_len) {
		int r = mbedtls_ssl_write(&c->ssl, (const unsigned char *)c->txbuf + c->tx_off, c->tx_len - c->tx_off);

		if (r > 0) {
			c->tx_off += (size_t)r;
			c->t_last = now;
		} else if (r == MBEDTLS_ERR_SSL_WANT_WRITE || r == MBEDTLS_ERR_SSL_WANT_READ) {
			return 0;
		} else {
			return -1;
		}
	}
	c->tx_off = 0;
	c->tx_len = 0;
	return 1;
}

static int active_handshakes(void)
{
	int i, n = 0;

	for (i = 0; i < G.max_conns; i++) if (G.conns[i].state == S_HS) n++;
	return n;
}

/* waiting for a request with nothing received: no header byte, nothing buffered in TLS (decrypted or a partly read
 * record) or in the socket. Only such a keep-alive connection may be closed to make room (AU-02). */
static int conn_idle(struct conn *c)
{
	char b;

	if (c->state != S_REQ_HDR || c->ibuf_len > 0 || c->tx_len > 0) return 0;
	if (c->ssl_on && (mbedtls_ssl_get_bytes_avail(&c->ssl) > 0 || mbedtls_ssl_check_pending(&c->ssl))) return 0;
	if (c->cfd >= 0 && recv(c->cfd, &b, 1, MSG_PEEK | MSG_DONTWAIT) > 0) return 0;
	return 1;
}

static void accept_clients(uint64_t now)
{
	for (;;) {
		struct sockaddr_in a;
		socklen_t al = sizeof a;
		int cfd = accept(G.lfd, (struct sockaddr *)&a, &al);
		uint32_t ip;
		int i, free_slot = -1;

		if (cfd < 0) break;
		ip = ntohl(a.sin_addr.s_addr);
		if (!httpsd_nets_allow(&G.nets, ip)) {
			close(cfd);
			continue;
		}
		if (G.lockout_on && httpsd_lockout_blocked(&G.lockout, ip, now / 1000ULL)) {
			close(cfd);
			continue;
		}
		for (i = 0; i < G.max_conns && free_slot < 0; i++)
			if (G.conns[i].state == S_FREE) free_slot = i;
		if (free_slot < 0) {
			/* a free slot goes to anyone; with the table full the per-address share applies (AU-02): an idle
			 * keep-alive connection of an address over its share, or of this address when it holds its share,
			 * makes room; otherwise refused */
			uint32_t ips[8];
			int idle[8], v;
			uint64_t ti[8];

			for (i = 0; i < G.max_conns; i++) {
				ips[i] = G.conns[i].ip;
				idle[i] = conn_idle(&G.conns[i]);
				ti[i] = G.conns[i].t_idle;
			}
			v = httpsd_pick_reclaim(ips, idle, ti, G.max_conns, ip);
			if (v < 0) {
				close(cfd);
				continue;
			}
			DBG("conn[%d] (%s) idle, closed for a new connection from %08x", v, G.conns[v].ip_str, ip);
			(void)mbedtls_ssl_close_notify(&G.conns[v].ssl);
			conn_free(&G.conns[v]);
			free_slot = v;
		}
		set_nonblock(cfd);
		set_nodelay(cfd);
		{
			struct conn *c = &G.conns[free_slot];

			memset(c, 0, CONN_ZERO_LEN);	/* not the buffers (AU-24) */
			c->state = S_HS_WAIT;
			c->cfd = cfd;
			c->bfd = -1;
			c->ip = ip;
			inet_ntop(AF_INET, &a.sin_addr, c->ip_str, sizeof c->ip_str);
			c->t_last = now;
			c->t_idle = now;
			mbedtls_ssl_init(&c->ssl);
			if (mbedtls_ssl_setup(&c->ssl, &G.conf) != 0) {
				mbedtls_ssl_free(&c->ssl);
				close(cfd);
				c->state = S_FREE;
				continue;
			}
			mbedtls_ssl_set_bio(&c->ssl, &c->cfd, bio_send, bio_recv, NULL);
			c->ssl_on = 1;
			DBG("conn[%d] from %s", free_slot, c->ip_str);
		}
	}
}

static void start_backend_connect(struct conn *c, uint64_t now)
{
	int fd = socket(AF_INET, SOCK_STREAM, 0);
	struct sockaddr_in a;
	int r, rw;

	if (fd < 0) { send_http_err(c, 502, "Bad Gateway"); return; }
	set_nonblock(fd);
	set_nodelay(fd);
	memset(&a, 0, sizeof a);
	a.sin_family = AF_INET;
	a.sin_port = htons((uint16_t)G.be_port);
	a.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
	r = connect(fd, (struct sockaddr *)&a, sizeof a);
	if (r < 0 && errno != EINPROGRESS) {
		close(fd);
		send_http_err(c, 502, "Bad Gateway");
		return;
	}
	rw = httpsd_rewrite_req(c->ibuf, c->req_hdr_len, c->ip_str, c->txbuf, sizeof c->txbuf);
	if (rw < 0) {
		close(fd);
		send_http_err(c, 431, "Headers Too Large");
		return;
	}
	c->bfd = fd;
	c->req_sent_off = 0;
	c->req_sent_len = rw;
	c->t_last = now;
	c->state = (r == 0) ? S_REQ_SEND : S_BE_CONN;
}

static void handle_conn(struct conn *c, uint64_t now)
{
	int r;

	if (c->state == S_HS_WAIT) {
		if (active_handshakes() < HTTPSD_MAX_HS) c->state = S_HS;
		else return;
	}

	if (c->state == S_HS) {
		r = mbedtls_ssl_handshake(&c->ssl);
		if (r == 0) {
			G.hs_total++;
			c->hs_want = 0;
			if (!c->hs_counted) c->hs_counted = 1;
			c->t_last = now;
			c->t_idle = now;
			c->state = S_REQ_HDR;
			DBG("handshake ok (%lu total)", G.hs_total);
		} else if (r == MBEDTLS_ERR_SSL_WANT_READ || r == MBEDTLS_ERR_SSL_WANT_WRITE) {
			c->hs_want = r;
		} else {
			conn_free(c);
			return;
		}
	}

	if (c->state == S_REQ_HDR) {
		for (;;) {
			int pr;

			if (c->ibuf_len > 0) {
				pr = httpsd_parse_req(c->ibuf, c->ibuf_len, &c->req);
				if (pr > 0 && httpsd_req_reject(&c->req) == 411) {
					/* chunked request body: never forwarded (AU-15) */
					send_http_err(c, 411, "Length Required");
					break;
				}
				if (pr > 0) {
					const char *hc = getenv("HTTPSD_HOST_CHECK");
					if ((!hc || hc[0] != '0') &&
					    !httpsd_host_allowed(c->req.host, G.hostname, getenv("HTTPSD_ALLOWED_HOSTS"))) {
						/* AU-17: DNS rebinding guard */
						send_http_err(c, 421, "Misdirected Request");
						break;
					}
				}
				if (pr > 0) {
					c->req_hdr_len = (size_t)pr;
					c->req_body_rem = c->req.has_cl ? c->req.content_length : 0;
					c->t_body = now;	/* the body deadline starts here (AU-19 b) */
					G.req_total++;
					start_backend_connect(c, now);
					break;
				}
				if (pr == -1) { send_http_err(c, 400, "Bad Request"); break; }
				if (pr == -2) { send_http_err(c, 413, "Payload Too Large"); break; }
			}
			if (c->ibuf_len >= HTTPSD_MAX_HDR) { send_http_err(c, 431, "Headers Too Large"); break; }
			r = mbedtls_ssl_read(&c->ssl, (unsigned char *)c->ibuf + c->ibuf_len, HTTPSD_MAX_HDR - c->ibuf_len);
			if (r > 0) {
				if (c->ibuf_len == 0) c->t_hdr = now;	/* the header deadline starts at the first byte */
				c->ibuf_len += (size_t)r;
				c->t_last = now;
			} else if (r == MBEDTLS_ERR_SSL_WANT_READ || r == MBEDTLS_ERR_SSL_WANT_WRITE) {
				break;
			} else {
				conn_free(c);
				return;
			}
		}
	}

	if (c->state == S_BE_CONN) {
		int err = 0;
		socklen_t el = sizeof err;
		struct pollfd p = { c->bfd, POLLOUT, 0 };

		if (poll(&p, 1, 0) > 0 && (p.revents & (POLLOUT | POLLERR | POLLHUP))) {
			if (getsockopt(c->bfd, SOL_SOCKET, SO_ERROR, &err, &el) < 0 || err != 0) {
				conn_close_be(c);
				send_http_err(c, 502, "Bad Gateway");
				return;
			}
			c->state = S_REQ_SEND;
		}
	}

	if (c->state == S_REQ_SEND) {
		while (c->req_sent_off < c->req_sent_len) {
			ssize_t w = send(c->bfd, c->txbuf + c->req_sent_off,
					 (size_t)(c->req_sent_len - c->req_sent_off), MSG_NOSIGNAL);
			if (w > 0) { c->req_sent_off += (int)w; c->t_last = now; }
			else if (w < 0 && (errno == EAGAIN || errno == EWOULDBLOCK || errno == EINTR)) return;
			else { conn_close_be(c); send_http_err(c, 502, "Bad Gateway"); return; }
		}
		c->tx_off = 0;
		c->tx_len = 0;
		/* Move buffered request body tail out of ibuf */
		if (c->ibuf_len > c->req_hdr_len && c->req_body_rem > 0) {
			size_t avail = c->ibuf_len - c->req_hdr_len;
			size_t take = avail < c->req_body_rem ? avail : c->req_body_rem;
			if (take > sizeof c->txbuf) take = sizeof c->txbuf;
			memcpy(c->txbuf, c->ibuf + c->req_hdr_len, take);
			c->tx_off = 0;
			c->tx_len = take;
			c->req_body_rem -= take;
			if (avail > take) memmove(c->ibuf + c->req_hdr_len, c->ibuf + c->req_hdr_len + take, avail - take);
			c->ibuf_len -= take;
		} else {
			/* Discard request headers, preserve any pipelined tail */
			size_t left = c->ibuf_len > c->req_hdr_len ? c->ibuf_len - c->req_hdr_len : 0;
			if (left > 0) memmove(c->ibuf, c->ibuf + c->req_hdr_len, left);
			c->ibuf_len = left;
			c->req_hdr_len = 0;
		}
		c->state = (c->req_body_rem > 0 || c->tx_len > 0) ? S_REQ_BODY : S_RESP_HDR;
	}

	if (c->state == S_REQ_BODY) {
		for (;;) {
			while (c->tx_off < c->tx_len) {
				ssize_t w = send(c->bfd, c->txbuf + c->tx_off, c->tx_len - c->tx_off, MSG_NOSIGNAL);
				if (w > 0) { c->tx_off += (size_t)w; c->t_last = now; }
				else if (w < 0 && (errno == EAGAIN || errno == EWOULDBLOCK || errno == EINTR)) return;
				else { conn_close_be(c); send_http_err(c, 502, "Bad Gateway"); return; }
			}
			c->tx_off = 0;
			c->tx_len = 0;
			if (c->req_body_rem == 0) {
				size_t left = c->ibuf_len > c->req_hdr_len ? c->ibuf_len - c->req_hdr_len : 0;
				if (left > 0) memmove(c->ibuf, c->ibuf + c->req_hdr_len, left);
				c->ibuf_len = left;
				c->req_hdr_len = 0;
				c->state = S_RESP_HDR;
				break;
			}
			if (c->ibuf_len > c->req_hdr_len) {
				size_t avail = c->ibuf_len - c->req_hdr_len;
				size_t take = avail < c->req_body_rem ? avail : c->req_body_rem;
				if (take > sizeof c->txbuf) take = sizeof c->txbuf;
				memcpy(c->txbuf, c->ibuf + c->req_hdr_len, take);
				c->tx_len = take;
				c->req_body_rem -= take;
				if (avail > take) memmove(c->ibuf + c->req_hdr_len, c->ibuf + c->req_hdr_len + take, avail - take);
				c->ibuf_len -= take;
				continue;
			}
			{
				size_t want = c->req_body_rem < sizeof c->txbuf ? c->req_body_rem : sizeof c->txbuf;
				r = mbedtls_ssl_read(&c->ssl, (unsigned char *)c->txbuf, want);
				if (r > 0) {
					c->tx_len = (size_t)r;
					c->req_body_rem -= (size_t)r;
					c->t_last = now;
				} else if (r == MBEDTLS_ERR_SSL_WANT_READ || r == MBEDTLS_ERR_SSL_WANT_WRITE) {
					return;
				} else {
					conn_free(c);
					return;
				}
			}
		}
	}

	if (c->state == S_RESP_HDR) {
		for (;;) {
			if (c->obuf_len > 0) {
				int pr = httpsd_parse_resp(c->obuf, c->obuf_len, &c->resp);
				if (pr > 0) {
					int rw = httpsd_rewrite_resp(c->obuf, (size_t)pr, c->req.is_head,
								     c->req.keepalive, &c->resp,
								     c->txbuf, sizeof c->txbuf, &c->body_mode);
					if (rw < 0) { conn_close_be(c); send_http_err(c, 502, "Bad Gateway"); break; }
					/* a request without login gets a 401 too (the first one of any browser, a script): it guesses
					 * nothing, and counted it locked out the owner's own devices (found 2026-12-24) */
					if (G.lockout_on && c->resp.status == 401 && c->req.has_auth) {
						int lf = httpsd_lockout_fail(&G.lockout, c->ip, now / 1000ULL);	/* P36-06: one line, read by security-alert.sh */

						if (lf == 1)
							LOG("login failures, %u.%u.%u.%u locked out for %d s", c->ip >> 24, (c->ip >> 16) & 255,
							    (c->ip >> 8) & 255, c->ip & 255, HTTPSD_LOCK_SEC);
						else if (lf == 2)
							LOG("login failures from many addresses, new addresses refused for %d s", HTTPSD_OV_SEC);
					}
					c->resp_hdr_len = (size_t)pr;
					c->resp_body_rem = (c->body_mode == HTTPSD_BODY_CL) ? c->resp.content_length : 0;
					c->tx_off = 0;
					c->tx_len = (size_t)rw;
					if (c->obuf_len > c->resp_hdr_len) {
						memmove(c->obuf, c->obuf + c->resp_hdr_len, c->obuf_len - c->resp_hdr_len);
						c->obuf_len -= c->resp_hdr_len;
					} else {
						c->obuf_len = 0;
					}
					c->state = S_RESP_BODY;
					break;
				}
				if (pr < 0) { conn_close_be(c); send_http_err(c, 502, "Bad Gateway"); break; }
			}
			if (c->obuf_len >= HTTPSD_MAX_HDR) { conn_close_be(c); send_http_err(c, 502, "Bad Gateway"); break; }
			{
				ssize_t rr = recv(c->bfd, c->obuf + c->obuf_len, HTTPSD_MAX_HDR - c->obuf_len, 0);
				if (rr > 0) {
					c->obuf_len += (size_t)rr;
					c->t_last = now;
				} else if (rr < 0 && (errno == EAGAIN || errno == EWOULDBLOCK || errno == EINTR)) {
					break;
				} else {
					conn_close_be(c);
					send_http_err(c, 502, "Bad Gateway");
					break;
				}
			}
		}
	}

	if (c->state == S_RESP_BODY) {
		for (;;) {
			if (c->tx_off < c->tx_len) {
				int f = tls_flush(c, now);
				if (f < 0) { conn_free(c); return; }
				if (f == 0) return;
			}
			if (c->body_mode == HTTPSD_BODY_NONE) {
				if (c->req.keepalive) conn_reset_ka(c, now);
				else c->state = S_CLOSE;
				break;
			}
			if (c->body_mode == HTTPSD_BODY_CL && c->resp_body_rem == 0) {
				if (c->req.keepalive) conn_reset_ka(c, now);
				else c->state = S_CLOSE;
				break;
			}
			if (c->body_mode == HTTPSD_BODY_CHUNKED_OUT && c->chunk_done) {
				conn_reset_ka(c, now);
				break;
			}
			if (c->body_mode == HTTPSD_BODY_CLOSE && c->be_eof && c->obuf_len == 0) {
				c->state = S_CLOSE;
				break;
			}

			if (c->obuf_len > 0) {
				if (c->body_mode == HTTPSD_BODY_CL) {
					size_t take = c->obuf_len < c->resp_body_rem ? c->obuf_len : c->resp_body_rem;
					if (take > sizeof c->txbuf) take = sizeof c->txbuf;
					memcpy(c->txbuf, c->obuf, take);
					c->tx_off = 0;
					c->tx_len = take;
					c->resp_body_rem -= take;
					if (c->obuf_len > take) memmove(c->obuf, c->obuf + take, c->obuf_len - take);
					c->obuf_len -= take;
				} else if (c->body_mode == HTTPSD_BODY_CHUNKED_OUT) {
					size_t max_payload = sizeof c->txbuf - 20;
					size_t take = c->obuf_len < max_payload ? c->obuf_len : max_payload;
					int hn = snprintf(c->txbuf, sizeof c->txbuf, "%zx\r\n", take);
					memcpy(c->txbuf + hn, c->obuf, take);
					c->txbuf[hn + (int)take] = '\r';
					c->txbuf[hn + (int)take + 1] = '\n';
					c->tx_off = 0;
					c->tx_len = (size_t)hn + take + 2;
					if (c->obuf_len > take) memmove(c->obuf, c->obuf + take, c->obuf_len - take);
					c->obuf_len -= take;
				} else {
					size_t take = c->obuf_len < sizeof c->txbuf ? c->obuf_len : sizeof c->txbuf;
					memcpy(c->txbuf, c->obuf, take);
					c->tx_off = 0;
					c->tx_len = take;
					if (c->obuf_len > take) memmove(c->obuf, c->obuf + take, c->obuf_len - take);
					c->obuf_len -= take;
				}
				continue;
			}

			if (c->bfd < 0 || c->be_eof) {
				if (c->body_mode == HTTPSD_BODY_CHUNKED_OUT && !c->chunk_done) {
					memcpy(c->txbuf, "0\r\n\r\n", 5);
					c->tx_off = 0;
					c->tx_len = 5;
					c->chunk_done = 1;
					continue;
				}
				if (c->body_mode == HTTPSD_BODY_CL && c->resp_body_rem > 0) {
					/* Truncated backend response: must close TLS */
					c->req.keepalive = 0;
				}
				c->state = S_CLOSE;
				break;
			}

			{
				ssize_t rr = recv(c->bfd, c->obuf, sizeof c->obuf, 0);
				if (rr > 0) {
					c->obuf_len = (size_t)rr;
					c->t_last = now;
				} else if (rr == 0) {
					c->be_eof = 1;
					conn_close_be(c);
				} else if (errno == EAGAIN || errno == EWOULDBLOCK || errno == EINTR) {
					return;
				} else {
					c->be_eof = 1;
					conn_close_be(c);
					c->req.keepalive = 0;
				}
			}
		}
	}

	if (c->state == S_CLOSE) {
		if (c->tx_off < c->tx_len) {
			if (tls_flush(c, now) == 0) return;
		}
		(void)mbedtls_ssl_close_notify(&c->ssl);
		conn_free(c);
	}
}

int main(int argc, char **argv)
{
	int o, i;
	const char *drop = NULL;

	if (argc >= 2 && strncmp(argv[1], "--", 2) == 0) return cli_main(argc, argv);
	G.port = 443;
	G.be_port = 80;
	G.max_conns = HTTPSD_MAX_CONNS;
	G.nice_val = 5;
	{
		long pg = sysconf(_SC_PAGESIZE);

		/* a power of two, or conn_drop_bufs stays off */
		if (pg > 0 && !(pg & (pg - 1))) G.pgsz = (uintptr_t)pg;
	}
	snprintf(G.cdir, sizeof G.cdir, "/mnt/config");
	snprintf(G.hostname, sizeof G.hostname, "tc100");
	if (getenv("TC100_WEB_LOCKOUT") && strcmp(getenv("TC100_WEB_LOCKOUT"), "1") == 0)
		G.lockout_on = 1;

	while ((o = getopt(argc, argv, "p:b:c:H:I:m:D:n:Ld")) != -1) {
		switch (o) {
		case 'p': G.port = (unsigned)atoi(optarg); break;
		case 'b': G.be_port = (unsigned)atoi(optarg); break;
		case 'c': snprintf(G.cdir, sizeof G.cdir, "%s", optarg); break;
		case 'H': snprintf(G.hostname, sizeof G.hostname, "%s", optarg); break;
		case 'I': snprintf(G.ip_str, sizeof G.ip_str, "%s", optarg); break;
		case 'm': G.max_conns = atoi(optarg); break;
		case 'D': drop = optarg; break;
		case 'n': G.nice_val = atoi(optarg); break;
		case 'L': G.lockout_on = 1; break;
		case 'd': G.debug = 1; break;
		default:
			fprintf(stderr, "usage: tc100-httpsd [-p port] [-b backend] [-c certdir] [-H host] [-I ipv4] [-m max] [-D uid:gid] [-n nice] [-L] [-d]\n");
			return 2;
		}
	}
	if (G.max_conns < 1) G.max_conns = 1;
	if (G.max_conns > 8) G.max_conns = 8;
	for (i = 0; i < 8; i++) { G.conns[i].cfd = -1; G.conns[i].bfd = -1; }

	signal(SIGPIPE, SIG_IGN);
	signal(SIGTERM, on_term);
	signal(SIGINT, on_term);
	httpsd_nets_parse(&G.nets, getenv("TC100_NET_ALLOW"));
	httpsd_lockout_init(&G.lockout);

	/* before any key, certificate or TLS call; also seeds the PSA random generator (both Mbed TLS lines) */
	if (psa_crypto_init() != PSA_SUCCESS) { LOG("psa_crypto_init failed (no entropy?)"); return 1; }
	{
		const char *rs = getenv("TC100_HTTPSD_RECHECK_S");
		long v = rs ? atol(rs) : 0;

		G.recheck_ms = (v > 0 ? (uint64_t)v : 300ULL) * 1000ULL;
		G.next_recheck = now_ms() + G.recheck_ms;
	}
	if (cert_init() || tls_init()) return 1;

	G.lfd = listen_tcp(G.port);
	if (G.lfd < 0) {
		LOG("cannot listen on port %u: %s", G.port, strerror(errno));
		return 1;
	}
	if (priv_drop(drop)) {
		LOG("cannot drop root (-D %s): stopping", drop);
		return 1;
	}
	if (G.nice_val != 0 && nice(G.nice_val) < 0) {}
	LOG("ready on :%u -> 127.0.0.1:%u (max=%d, lockout=%d, nice=%d)", G.port, G.be_port, G.max_conns, G.lockout_on, G.nice_val);

	while (!G.quit) {
		struct pollfd pf[1 + 16];
		int nf = 1, to = 1000;
		uint64_t now = now_ms();

		if (now >= G.next_recheck) {
			G.next_recheck = now + G.recheck_ms;
			custom_recheck();
		}
		pf[0].fd = G.lfd;
		pf[0].events = POLLIN;

		for (i = 0; i < G.max_conns; i++) {
			struct conn *c = &G.conns[i];
			short cev = 0, bev = 0;

			if (c->state == S_FREE) continue;
			if (c->state == S_HS_WAIT && active_handshakes() < HTTPSD_MAX_HS) to = 0;
			if (c->state == S_HS) {
				cev = (c->hs_want == MBEDTLS_ERR_SSL_WANT_WRITE) ? POLLOUT : POLLIN;
			} else if (c->state == S_REQ_HDR) {
				cev = POLLIN;
				if (c->ssl_on && mbedtls_ssl_get_bytes_avail(&c->ssl) > 0) to = 0;
			} else if (c->state == S_BE_CONN || c->state == S_REQ_SEND) {
				bev = POLLOUT;
			} else if (c->state == S_REQ_BODY) {
				if (c->tx_off < c->tx_len) {
					bev = POLLOUT;
				} else {
					cev = POLLIN;
					if (c->ssl_on && mbedtls_ssl_get_bytes_avail(&c->ssl) > 0) to = 0;
				}
			} else if (c->state == S_RESP_HDR) {
				bev = POLLIN;
			} else if (c->state == S_RESP_BODY) {
				if (c->tx_off < c->tx_len) cev = POLLOUT;
				if (c->bfd >= 0 && c->obuf_len == 0 && !c->be_eof) bev |= POLLIN;
			} else if (c->state == S_CLOSE) {
				if (c->tx_off < c->tx_len) cev = POLLOUT;
				else to = 0;
			}
			if (c->cfd >= 0 && cev) {
				pf[nf].fd = c->cfd; pf[nf].events = cev; nf++;
			}
			if (c->bfd >= 0 && bev) {
				pf[nf].fd = c->bfd; pf[nf].events = bev; nf++;
			}
		}

		if (poll(pf, (nfds_t)nf, to) < 0 && errno != EINTR) break;
		now = now_ms();
		if (pf[0].revents & POLLIN) accept_clients(now);

		for (i = 0; i < G.max_conns; i++) {
			struct conn *c = &G.conns[i];

			if (c->state == S_FREE) continue;
			handle_conn(c, now);
			if (c->state == S_FREE) continue;
			if (c->state == S_REQ_HDR) {
				int t = httpsd_hdr_timeout(c->ibuf_len, c->t_idle, c->t_hdr, now);

				if (t == 1) {
					c->state = S_CLOSE;
					handle_conn(c, now);
				} else if (t == 2) {
					/* headers still incomplete HTTPSD_HDR_MS after their first byte (AU-02, slowloris) */
					DBG("request headers from %s not complete in time", c->ip_str);
					send_http_err(c, 408, "Request Timeout");
					handle_conn(c, now);
				}
			} else if (c->state == S_REQ_BODY && httpsd_body_timeout(c->req.content_length, c->t_body, now)) {
				/* body not received in its budget (AU-19 b, a body sent slowly): the backend is closed (the CGI
				 * sees a short body), the client gets 408 and the connection is closed */
				DBG("request body from %s not complete in time (%zu left)", c->ip_str, c->req_body_rem);
				conn_close_be(c);
				send_http_err(c, 408, "Request Timeout");
				handle_conn(c, now);
			} else if (c->state == S_HS && (now - c->t_last) > 5000ULL) {
				conn_free(c);
			} else if (c->state != S_REQ_HDR && (now - c->t_last) > 30000ULL) {
				conn_free(c);
			}
		}
	}

	LOG("stopping (reqs=%lu hs=%lu)", G.req_total, G.hs_total);
	for (i = 0; i < G.max_conns; i++) conn_free(&G.conns[i]);
	if (G.lfd >= 0) close(G.lfd);
#ifdef MBEDTLS_SSL_SESSION_TICKETS
	mbedtls_ssl_ticket_free(&G.ticket);
#endif
#ifdef MBEDTLS_SSL_CACHE_C
	mbedtls_ssl_cache_free(&G.cache);
#endif
	mbedtls_ssl_config_free(&G.conf);
	mbedtls_x509_crt_free(&G.crt);
	mbedtls_pk_free(&G.key);
	if (G.own_ready) {
		mbedtls_x509_crt_free(&G.own_crt);
		mbedtls_pk_free(&G.own_key);
	}
	mbedtls_psa_crypto_free();
	return 0;
}
