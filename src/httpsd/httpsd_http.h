/* httpsd_http.h: pure-C HTTP/1.1 framing, CIDR ACL, 401 lockout, and ASN.1 SAN helpers for tc100-httpsd.
 * Kept free of Mbed TLS headers so host tests and libFuzzer compile directly with plain cc/clang. */
#ifndef HTTPSD_HTTP_H
#define HTTPSD_HTTP_H

#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define HTTPSD_MAX_HDR    16384
#define HTTPSD_MAX_BODY   (12U * 1024U * 1024U)
#define HTTPSD_MAX_CONNS  6
#define HTTPSD_MAX_HS     2
#define HTTPSD_IDLE_MS    30000ULL	/* keep-alive connection without a request byte, from accept or the last response */
#define HTTPSD_HDR_MS     10000ULL	/* request headers complete within this, from their first byte (AU-02) */
#define HTTPSD_BODY_MS    10000ULL	/* request body: this grace, plus 1 s for each ... */
#define HTTPSD_BODY_RATE  32768ULL	/* ... HTTPSD_BODY_RATE bytes of its Content-Length (AU-19 b) */
/* per-slot buffers (AU-24): ibuf holds the request headers (read up to HTTPSD_MAX_HDR); obuf the backend response
 * headers (up to HTTPSD_MAX_HDR), then one received piece of the body; txbuf a rewritten header (a request one gains
 * at most the 160-byte tail, a response one the tail and a CR for each bare LF a CGI wrote: 864 of them in a 16 KiB
 * header), a 408/411/431/502 page, or one piece of obuf with its chunk framing (at most 20 bytes) */
#define HTTPSD_IBUF       HTTPSD_MAX_HDR
#define HTTPSD_OBUF       HTTPSD_MAX_HDR
#define HTTPSD_TXBUF      (HTTPSD_MAX_HDR + 1024)
_Static_assert(HTTPSD_TXBUF >= HTTPSD_OBUF + 20, "txbuf must hold a whole obuf piece with its chunk framing");
_Static_assert(HTTPSD_TXBUF >= HTTPSD_MAX_HDR + 160, "txbuf must hold the largest rewritten request header");
#define HTTPSD_LOCK_FAILS 10
#define HTTPSD_LOCK_WIN   300
#define HTTPSD_LOCK_SEC   300
#define HTTPSD_NLOCK      64
#define HTTPSD_OV_WIN     60	/* shared budget of the addresses outside a full table: HTTPSD_LOCK_FAILS failures per window ... */
#define HTTPSD_OV_SEC     60	/* ... then those addresses are refused this long (AU-19 d) */
#define HTTPSD_MAXNET     16

enum {
	HTTPSD_BODY_NONE = 0,
	HTTPSD_BODY_CL = 1,
	HTTPSD_BODY_CHUNKED_OUT = 2,
	HTTPSD_BODY_CLOSE = 3
};

struct httpsd_req {
	int is_head;
	int http_minor;
	int keepalive;
	int has_cl;
	int is_chunked;
	int has_host;
	char host[128];
	size_t content_length;
	int has_auth;		/* an Authorization header came with it: only then a 401 is a wrong login */
};

struct httpsd_resp {
	int status;
	int has_cl;
	int is_chunked;
	int conn_close;
	size_t content_length;
};

struct httpsd_net {
	uint32_t net, mask;
};

struct httpsd_nets {
	struct httpsd_net a[HTTPSD_MAXNET];
	int n;
};

struct httpsd_lock_ent {
	uint32_t ip;
	int fails;
	uint64_t win_start;
	uint64_t blocked_until;
};

struct httpsd_lockout {
	struct httpsd_lock_ent e[HTTPSD_NLOCK];
	uint64_t full_until;	/* table full of locked entries and the shared overflow budget spent: addresses not in the
				 * table are refused until then (AU-03, AU-19 d) */
	uint64_t ov_start;	/* overflow bucket: one shared failure counter for every address not in a full table */
	int ov_fails;
};

static inline int httpsd_lc(int c) { return (c >= 'A' && c <= 'Z') ? c + 32 : c; }

static inline int httpsd_ieq_n(const char *a, size_t alen, const char *b)
{
	size_t blen = strlen(b), i;

	if (alen != blen) return 0;
	for (i = 0; i < alen; i++) if (httpsd_lc((unsigned char)a[i]) != httpsd_lc((unsigned char)b[i])) return 0;
	return 1;
}

static inline int httpsd_has_token_ci(const char *val, size_t vlen, const char *tok)
{
	size_t tlen = strlen(tok), i = 0;

	while (i < vlen) {
		size_t s, e;

		while (i < vlen && (val[i] == ' ' || val[i] == '\t' || val[i] == ',')) i++;
		s = i;
		while (i < vlen && val[i] != ',') i++;
		e = i;
		while (e > s && (val[e - 1] == ' ' || val[e - 1] == '\t')) e--;
		if (e - s == tlen && httpsd_ieq_n(val + s, e - s, tok)) return 1;
	}
	return 0;
}

static inline int httpsd_is_tchar(unsigned char c)
{
	if ((c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9')) return 1;
	return strchr("!#$%&'*+-.^_`|~", (int)c) != NULL;
}

/* name equal to want the way busybox httpd turns a request header into a CGI variable: letters in upper case, digits
 * kept, any other byte '_' ("X_Forwarded-For" is HTTP_X_FORWARDED_FOR to a CGI as well); want is upper case and '_' */
static inline int httpsd_cgi_name_eq(const char *name, size_t len, const char *want)
{
	size_t i;

	if (len != strlen(want)) return 0;
	for (i = 0; i < len; i++) {
		unsigned char c = (unsigned char)name[i];

		if (c >= 'a' && c <= 'z') c = (unsigned char)(c - 32);
		else if (!((c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9'))) c = '_';
		if (c != (unsigned char)want[i]) return 0;
	}
	return 1;
}

/* Certificate serial number (DER INTEGER content, as given to mbedtls_x509write_crt_set_serial_raw, which stores the
 * bytes as they are). A first byte 0x00 followed by a byte below 0x80 is a non-minimal encoding: Mbed TLS accepts it,
 * OpenSSL (Python, curl) and Go (go2rtc) refuse the certificate. Random serials made that 1 time in 256 (audit
 * 2026-12-07). httpsd_serial_fix: positive (bit 7 clear) and minimal (bit 6 set). httpsd_serial_minimal: 0 for a
 * stored serial that clients refuse (the certificate is made again). */
static inline void httpsd_serial_fix(unsigned char *s)
{
	s[0] = (unsigned char)((s[0] & 0x7f) | 0x40);
}

static inline int httpsd_serial_minimal(const unsigned char *p, size_t len)
{
	return !(len > 1 && p[0] == 0 && !(p[1] & 0x80));
}

/* share of one address when every slot is taken: fewer than the slots, so that one host cannot keep them all against
 * the others (AU-02) */
static inline int httpsd_per_ip_max(int max_conns)
{
	return max_conns / 2 < 1 ? 1 : max_conns / 2;
}

/* Every one of the n slots is taken (AU-02): the slot a new connection from ip may take, -1 to refuse it. ips[i] is the
 * address of slot i, idle[i] whether it waits for a request with nothing received, t_idle[i] since when. An address
 * under its share takes the oldest idle connection of an address over its share; an address at or over its share only
 * its own oldest idle connection. A free slot is not decided here: it goes to anyone. */
static inline int httpsd_pick_reclaim(const uint32_t *ips, const int *idle, const uint64_t *t_idle, int n, uint32_t ip)
{
	int share = httpsd_per_ip_max(n), mine = 0, i, j, best = -1;

	for (i = 0; i < n; i++) mine += ips[i] == ip;
	for (i = 0; i < n; i++) {
		int cnt = 0;

		if (!idle[i]) continue;
		if (mine >= share) {
			if (ips[i] != ip) continue;
		} else {
			for (j = 0; j < n; j++) cnt += ips[j] == ips[i];
			if (cnt <= share) continue;
		}
		if (best < 0 || t_idle[i] < t_idle[best]) best = i;
	}
	return best;
}

/* A connection waiting for a request (S_REQ_HDR), times in ms: 0 keep waiting; 1 no request byte for HTTPSD_IDLE_MS
 * since accept or the last response (idle keep-alive: closed quietly); 2 headers not complete HTTPSD_HDR_MS after their
 * first byte (AU-02: absolute, not renewed by each read, so a client sending one byte at a time cannot hold the slot). */
static inline int httpsd_hdr_timeout(size_t ibuf_len, uint64_t t_idle, uint64_t t_hdr, uint64_t now)
{
	if (!ibuf_len) return now - t_idle > HTTPSD_IDLE_MS ? 1 : 0;
	return now - t_hdr > HTTPSD_HDR_MS ? 2 : 0;
}

/* AU-19 (b): a request body announced by Content-Length must be received within HTTPSD_BODY_MS plus 1 s per
 * HTTPSD_BODY_RATE bytes, counted from the end of its headers (absolute, not renewed by each read; the 30 s inactivity
 * limit still applies as well). 12 MiB (HTTPSD_MAX_BODY, update.cgi MAX_BYTES): 394 s, an average of 32 KiB/s, while a
 * firmware package sent at 200 KB/s over Wi-Fi takes about 63 s. Returns 1 when the body is late. */
static inline uint64_t httpsd_body_budget_ms(size_t len)
{
	if (len > HTTPSD_MAX_BODY) len = HTTPSD_MAX_BODY;
	return HTTPSD_BODY_MS + (uint64_t)len * 1000ULL / HTTPSD_BODY_RATE;
}

static inline int httpsd_body_timeout(size_t len, uint64_t t_body, uint64_t now)
{
	return now - t_body > httpsd_body_budget_ms(len) ? 1 : 0;
}

/* status to answer instead of forwarding a parsed request, 0 to forward it. A chunked request body would not be
 * forwarded (the body length comes from Content-Length only, and busybox httpd reads no chunked body): 411 (AU-15). */
static inline int httpsd_req_reject(const struct httpsd_req *req)
{
	return req->is_chunked ? 411 : 0;
}

static inline int httpsd_find_hdr_end(const char *buf, size_t len)
{
	size_t i;

	for (i = 0; i + 3 < len && i < HTTPSD_MAX_HDR; i++) {
		if (buf[i] == '\r' && buf[i + 1] == '\n' && buf[i + 2] == '\r' && buf[i + 3] == '\n')
			return (int)(i + 4);
	}
	return 0;
}

/* BusyBox httpd CGI scripts emit bare LF headers (\n and \n\n) after the status line. */
static inline int httpsd_find_resp_hdr_end(const char *buf, size_t len)
{
	size_t i = 0;
	size_t scan = len < HTTPSD_MAX_HDR ? len : HTTPSD_MAX_HDR;

	while (i < scan) {
		size_t ls = i;

		while (i < scan && buf[i] != '\n') i++;
		if (i >= scan) return 0;
		if (i == ls || (i == ls + 1 && buf[ls] == '\r')) return (int)(i + 1);
		i++;
	}
	return 0;
}

static inline int httpsd_parse_u32_ipv4(const char *s, size_t len, uint32_t *out)
{
	uint32_t v = 0;
	int part = 0;
	size_t i = 0;

	if (!s || !len) return -1;
	for (part = 0; part < 4; part++) {
		uint32_t oct = 0;
		int dig = 0;

		if (part > 0) {
			if (i >= len || s[i] != '.') return -1;
			i++;
		}
		while (i < len && s[i] >= '0' && s[i] <= '9') {
			oct = oct * 10u + (uint32_t)(s[i] - '0');
			if (oct > 255u) return -1;
			dig++;
			i++;
		}
		if (!dig) return -1;
		v = (v << 8) | oct;
	}
	if (i != len) return -1;
	*out = v;
	return 0;
}

/* Returns: 0 need more data, >0 header length (incl. \r\n\r\n), -1 bad request (400), -2 too large (413/431). */
static inline int httpsd_parse_req(const char *buf, size_t len, struct httpsd_req *req)
{
	int hdr_end;
	size_t pos = 0, i;
	const char *rl;
	size_t rllen;
	const char *sp1, *sp2;
	int conn_close = 0, conn_ka = 0;

	memset(req, 0, sizeof *req);
	if (!buf) return -1;
	hdr_end = httpsd_find_hdr_end(buf, len);
	{
		size_t scan = hdr_end ? (size_t)hdr_end : (len < HTTPSD_MAX_HDR ? len : HTTPSD_MAX_HDR);
		for (i = 0; i < scan; i++) {
			if (buf[i] == '\0') return -1;
			if (buf[i] == '\n' && (i == 0 || buf[i - 1] != '\r')) return -1;
		}
	}
	if (!hdr_end) return (len >= HTTPSD_MAX_HDR) ? -2 : 0;

	/* First line */
	rl = buf;
	for (pos = 0; pos + 1 < (size_t)hdr_end; pos++) {
		if (buf[pos] == '\n') return -1; /* bare LF */
		if (buf[pos] == '\r' && buf[pos + 1] == '\n') break;
	}
	if (pos == 0 || pos + 1 >= (size_t)hdr_end) return -1;
	rllen = pos;
	sp1 = memchr(rl, ' ', rllen);
	if (!sp1 || sp1 == rl || (size_t)(sp1 - rl) > 15) return -1;
	for (i = 0; i < (size_t)(sp1 - rl); i++) {
		if (!httpsd_is_tchar((unsigned char)rl[i])) return -1;
	}
	req->is_head = ((sp1 - rl) == 4 && memcmp(rl, "HEAD", 4) == 0);

	sp2 = memchr(sp1 + 1, ' ', rllen - (size_t)(sp1 + 1 - rl));
	if (!sp2 || sp2 == sp1 + 1) return -1;
	if (sp1[1] != '/' && !((sp2 - (sp1 + 1)) == 1 && sp1[1] == '*')) return -1;
	for (i = (size_t)(sp1 + 1 - rl); i < (size_t)(sp2 - rl); i++) {
		unsigned char ch = (unsigned char)rl[i];
		if (ch <= 0x20 || ch == 0x7f) return -1;
	}
	if ((size_t)(rl + rllen - (sp2 + 1)) != 8 || memcmp(sp2 + 1, "HTTP/1.", 7) != 0) return -1;
	if (sp2[8] == '0') req->http_minor = 0;
	else if (sp2[8] == '1') req->http_minor = 1;
	else return -1;

	pos += 2;
	while (pos < (size_t)hdr_end - 2) {
		size_t lend = pos, colon = 0, vstart, vend;

		while (lend + 1 < (size_t)hdr_end) {
			if (buf[lend] == '\n') return -1; /* bare LF */
			if (buf[lend] == '\r' && buf[lend + 1] == '\n') break;
			lend++;
		}
		if (lend + 1 >= (size_t)hdr_end) return -1;
		if (lend == pos) break;
		if (buf[pos] == ' ' || buf[pos] == '\t') return -1; /* obs-fold */
		for (i = pos; i < lend; i++) {
			if (buf[i] == ':') { colon = i; break; }
			if (!httpsd_is_tchar((unsigned char)buf[i])) return -1;
		}
		if (!colon || colon == pos) return -1;
		vstart = colon + 1;
		while (vstart < lend && (buf[vstart] == ' ' || buf[vstart] == '\t')) vstart++;
		vend = lend;
		while (vend > vstart && (buf[vend - 1] == ' ' || buf[vend - 1] == '\t')) vend--;
		for (i = vstart; i < vend; i++) {
			unsigned char ch = (unsigned char)buf[i];
			if ((ch < 0x20 && ch != '\t') || ch == 0x7f) return -1;
		}

		if (httpsd_ieq_n(buf + pos, colon - pos, "Content-Length")) {
			uint64_t cl = 0;

			if (req->has_cl) return -1; /* reject duplicate Content-Length */
			if (vstart == vend) return -1;
			for (i = vstart; i < vend; i++) {
				if (buf[i] < '0' || buf[i] > '9') return -1;
				cl = cl * 10ULL + (uint64_t)(buf[i] - '0');
				if (cl > HTTPSD_MAX_BODY) return -2;
			}
			req->has_cl = 1;
			req->content_length = (size_t)cl;
		} else if (httpsd_ieq_n(buf + pos, colon - pos, "Transfer-Encoding")) {
			if (httpsd_has_token_ci(buf + vstart, vend - vstart, "chunked")) {
				req->is_chunked = 1;
			} else if (vstart != vend) {
				return -1;
			}
		} else if (httpsd_ieq_n(buf + pos, colon - pos, "Connection")) {
			if (httpsd_has_token_ci(buf + vstart, vend - vstart, "close")) conn_close = 1;
			if (httpsd_has_token_ci(buf + vstart, vend - vstart, "keep-alive")) conn_ka = 1;
		} else if (httpsd_ieq_n(buf + pos, colon - pos, "Host")) {
			size_t hlen = vend - vstart;
			if (req->has_host || hlen == 0 || hlen >= sizeof req->host) return -1;
			memcpy(req->host, buf + vstart, hlen);
			req->host[hlen] = '\0';
			req->has_host = 1;
		} else if (httpsd_ieq_n(buf + pos, colon - pos, "Authorization")) {
			req->has_auth = 1;
		}
		pos = lend + 2;
	}
	if (req->has_cl && req->is_chunked) return -1; /* CL + TE smuggling */
	req->keepalive = (req->http_minor == 1) ? !conn_close : (conn_ka && !conn_close);
	return hdr_end;
}

/* AU-17 (DNS rebinding guard): allow IPv4 literal, localhost, camera hostname, <hostname>.local, or an entry in
 * extra_csv (comma/space-separated allow-list for reverse proxies). Returns 1 if allowed, 0 if rejected (421). */
static inline int httpsd_host_allowed(const char *host, const char *hostname, const char *extra_csv)
{
	const char *colon;
	size_t hlen, nlen;
	uint32_t ipv4;

	if (!host || !host[0]) return 1; /* HTTP/1.0 without Host */
	colon = strchr(host, ':');
	if (colon) {
		const char *p;
		hlen = (size_t)(colon - host);
		if (!colon[1]) return 0;
		for (p = colon + 1; *p; p++) {
			if (*p < '0' || *p > '9') return 0;
		}
	} else {
		hlen = strlen(host);
	}
	if (hlen == 0) return 0;
	if (httpsd_parse_u32_ipv4(host, hlen, &ipv4) == 0) return 1;
	if (httpsd_ieq_n(host, hlen, "localhost")) return 1;
	if (hostname && hostname[0]) {
		nlen = strlen(hostname);
		if (httpsd_ieq_n(host, hlen, hostname)) return 1;
		if (hlen == nlen + 6 && httpsd_ieq_n(host, nlen, hostname) &&
		    httpsd_ieq_n(host + nlen, 6, ".local")) return 1;
	}
	if (extra_csv && extra_csv[0]) {
		const char *s = extra_csv;
		while (*s) {
			const char *e;
			while (*s == ',' || *s == ' ' || *s == '\t') s++;
			e = s;
			while (*e && *e != ',' && *e != ' ' && *e != '\t') e++;
			if (e > s && (size_t)(e - s) == hlen) {
				size_t k;
				int eq = 1;
				for (k = 0; k < hlen; k++) {
					if (httpsd_lc((unsigned char)host[k]) != httpsd_lc((unsigned char)s[k])) { eq = 0; break; }
				}
				if (eq) return 1;
			}
			s = e;
		}
	}
	return 0;
}

static inline int httpsd_rewrite_req(const char *buf, size_t hdr_len, const char *peer_ip, char *out, size_t out_cap)
{
	size_t pos = 0, op = 0, lend;
	char tail[160];
	int tlen;

	if (!buf || hdr_len < 4 || !peer_ip || !out) return -1;
	/* Copy request line */
	for (lend = 0; lend + 1 < hdr_len; lend++) {
		if (buf[lend] == '\r' && buf[lend + 1] == '\n') break;
	}
	if (lend + 2 > hdr_len || lend + 2 > out_cap) return -1;
	memcpy(out, buf, lend + 2);
	op = lend + 2;
	pos = lend + 2;

	while (pos + 2 < hdr_len) {
		size_t colon = 0, i;

		for (lend = pos; lend + 1 < hdr_len; lend++) {
			if (buf[lend] == '\r' && buf[lend + 1] == '\n') break;
		}
		if (lend == pos || lend + 2 > hdr_len) break;
		for (i = pos; i < lend; i++) if (buf[i] == ':') { colon = i; break; }
		if (colon > pos &&
		    !httpsd_ieq_n(buf + pos, colon - pos, "Connection") &&
		    !httpsd_ieq_n(buf + pos, colon - pos, "Keep-Alive") &&
		    !httpsd_ieq_n(buf + pos, colon - pos, "Proxy-Connection") &&
		    /* any spelling busybox httpd would pass to the CGIs as HTTP_X_FORWARDED_* (AU-04) */
		    !httpsd_cgi_name_eq(buf + pos, colon - pos, "X_FORWARDED_FOR") &&
		    !httpsd_cgi_name_eq(buf + pos, colon - pos, "X_FORWARDED_PROTO")) {
			size_t line_n = lend - pos + 2;
			if (op + line_n >= out_cap) return -1;
			memcpy(out + op, buf + pos, line_n);
			op += line_n;
		}
		pos = lend + 2;
	}
	tlen = snprintf(tail, sizeof tail,
			"Connection: close\r\nX-Forwarded-Proto: https\r\nX-Forwarded-For: %s\r\n\r\n",
			peer_ip);
	if (tlen < 0 || (size_t)tlen >= sizeof tail || op + (size_t)tlen > out_cap) return -1;
	memcpy(out + op, tail, (size_t)tlen);
	op += (size_t)tlen;
	return (int)op;
}

static inline int httpsd_parse_resp(const char *buf, size_t len, struct httpsd_resp *resp)
{
	int hdr_end;
	size_t pos = 0, lend, next, i;

	memset(resp, 0, sizeof *resp);
	if (!buf) return -1;
	hdr_end = httpsd_find_resp_hdr_end(buf, len);
	if (!hdr_end) return (len >= HTTPSD_MAX_HDR) ? -1 : 0;

	for (lend = 0; lend < (size_t)hdr_end; lend++) {
		if (buf[lend] == '\n') break;
	}
	if (lend >= (size_t)hdr_end) return -1;
	next = lend + 1;
	if (lend > 0 && buf[lend - 1] == '\r') lend--;
	if (lend < 12 || memcmp(buf, "HTTP/1.", 7) != 0 || (buf[7] != '0' && buf[7] != '1') || buf[8] != ' ')
		return -1;
	if (buf[9] < '1' || buf[9] > '5' || buf[10] < '0' || buf[10] > '9' || buf[11] < '0' || buf[11] > '9')
		return -1;
	if (lend > 12 && buf[12] != ' ') return -1;
	resp->status = (buf[9] - '0') * 100 + (buf[10] - '0') * 10 + (buf[11] - '0');

	pos = next;
	while (pos < (size_t)hdr_end) {
		size_t colon = 0, vstart, vend;

		for (lend = pos; lend < (size_t)hdr_end; lend++) {
			if (buf[lend] == '\n') break;
		}
		if (lend >= (size_t)hdr_end) break;
		next = lend + 1;
		if (lend > pos && buf[lend - 1] == '\r') lend--;
		if (lend == pos) break;
		for (i = pos; i < lend; i++) if (buf[i] == ':') { colon = i; break; }
		if (colon > pos) {
			vstart = colon + 1;
			while (vstart < lend && (buf[vstart] == ' ' || buf[vstart] == '\t')) vstart++;
			vend = lend;
			while (vend > vstart && (buf[vend - 1] == ' ' || buf[vend - 1] == '\t')) vend--;
			if (httpsd_ieq_n(buf + pos, colon - pos, "Content-Length") && !resp->has_cl && vstart < vend) {
				uint64_t cl = 0;
				int ok = 1;
				for (i = vstart; i < vend; i++) {
					if (buf[i] < '0' || buf[i] > '9') { ok = 0; break; }
					cl = cl * 10ULL + (uint64_t)(buf[i] - '0');
					if (cl > 0x7fffffffULL) { ok = 0; break; }
				}
				if (ok) { resp->has_cl = 1; resp->content_length = (size_t)cl; }
			} else if (httpsd_ieq_n(buf + pos, colon - pos, "Transfer-Encoding") &&
				   httpsd_has_token_ci(buf + vstart, vend - vstart, "chunked")) {
				resp->is_chunked = 1;
			} else if (httpsd_ieq_n(buf + pos, colon - pos, "Connection") &&
				   httpsd_has_token_ci(buf + vstart, vend - vstart, "close")) {
				resp->conn_close = 1;
			}
		}
		pos = next;
	}
	return hdr_end;
}

static inline int httpsd_rewrite_resp(const char *buf, size_t hdr_len, int req_is_head, int client_keepalive,
				      const struct httpsd_resp *resp, char *out, size_t out_cap, int *body_mode)
{
	size_t pos = 0, op = 0, lend, next;
	int no_body;
	char tail[160];
	int tlen, bm;

	if (!buf || hdr_len < 14 || !resp || !out || !body_mode) return -1;
	no_body = req_is_head || (resp->status >= 100 && resp->status < 200) || resp->status == 204 || resp->status == 304;
	if (no_body) bm = HTTPSD_BODY_NONE;
	else if (resp->has_cl) bm = HTTPSD_BODY_CL;
	else if (!resp->is_chunked && client_keepalive) bm = HTTPSD_BODY_CHUNKED_OUT;
	else bm = HTTPSD_BODY_CLOSE;
	*body_mode = bm;

	for (lend = 0; lend < hdr_len; lend++) {
		if (buf[lend] == '\n') break;
	}
	if (lend >= hdr_len) return -1;
	next = lend + 1;
	if (lend > 0 && buf[lend - 1] == '\r') lend--;
	if (lend < 12 || lend + 2 > out_cap) return -1;
	memcpy(out, buf, lend);
	out[7] = '1'; /* upgrade status line to HTTP/1.1 for persistent connections + chunked */
	out[lend] = '\r';
	out[lend + 1] = '\n';
	op = lend + 2;
	pos = next;

	while (pos < hdr_len) {
		size_t colon = 0, i;

		for (lend = pos; lend < hdr_len; lend++) {
			if (buf[lend] == '\n') break;
		}
		if (lend >= hdr_len) break;
		next = lend + 1;
		if (lend > pos && buf[lend - 1] == '\r') lend--;
		if (lend == pos) break;
		for (i = pos; i < lend; i++) if (buf[i] == ':') { colon = i; break; }
		if (colon > pos &&
		    !httpsd_ieq_n(buf + pos, colon - pos, "Connection") &&
		    !httpsd_ieq_n(buf + pos, colon - pos, "Keep-Alive") &&
		    !httpsd_ieq_n(buf + pos, colon - pos, "Proxy-Connection")) {
			size_t line_n = lend - pos;
			if (op + line_n + 2 >= out_cap) return -1;
			memcpy(out + op, buf + pos, line_n);
			out[op + line_n] = '\r';
			out[op + line_n + 1] = '\n';
			op += line_n + 2;
		}
		pos = next;
	}

	if (bm == HTTPSD_BODY_CHUNKED_OUT) {
		tlen = snprintf(tail, sizeof tail,
				"Transfer-Encoding: chunked\r\nConnection: keep-alive\r\nKeep-Alive: timeout=30, max=100\r\n\r\n");
	} else if (client_keepalive && bm != HTTPSD_BODY_CLOSE) {
		tlen = snprintf(tail, sizeof tail,
				"Connection: keep-alive\r\nKeep-Alive: timeout=30, max=100\r\n\r\n");
	} else {
		tlen = snprintf(tail, sizeof tail, "Connection: close\r\n\r\n");
	}
	if (tlen < 0 || (size_t)tlen >= sizeof tail || op + (size_t)tlen > out_cap) return -1;
	memcpy(out + op, tail, (size_t)tlen);
	op += (size_t)tlen;
	return (int)op;
}

static inline void httpsd_nets_parse(struct httpsd_nets *nets, const char *s)
{
	nets->n = 0;
	if (!s) return;
	while (*s && nets->n < HTTPSD_MAXNET) {
		uint32_t a, mask = 0xffffffffu;
		const char *tok, *sl = NULL, *end;

		while (*s == ' ' || *s == '\t' || *s == ',') s++;
		if (!*s) break;
		tok = s;
		while (*s && *s != ' ' && *s != '\t' && *s != ',') {
			if (*s == '/' && !sl) sl = s;
			s++;
		}
		end = sl ? sl : s;
		if (httpsd_parse_u32_ipv4(tok, (size_t)(end - tok), &a) == 0) {
			unsigned bits = 32u;
			int ok = 1;

			if (sl) {
				const char *p = sl + 1;
				if (p == s) ok = 0;
				bits = 0;
				for (; p < s; p++) {
					if (*p < '0' || *p > '9') { ok = 0; break; }
					bits = bits * 10u + (unsigned)(*p - '0');
					if (bits > 32u) { ok = 0; break; }
				}
			}
			if (ok) {
				mask = (bits == 0u) ? 0u : (0xffffffffu << (32u - bits));
				nets->a[nets->n].net = a & mask;
				nets->a[nets->n].mask = mask;
				nets->n++;
			}
		}
	}
}

static inline int httpsd_nets_allow(const struct httpsd_nets *nets, uint32_t host_ip)
{
	int i;

	if ((host_ip >> 24) == 127u) return 1;
	if (!nets || nets->n == 0) return 1;
	for (i = 0; i < nets->n; i++) {
		if ((host_ip & nets->a[i].mask) == nets->a[i].net) return 1;
	}
	return 0;
}

static inline void httpsd_lockout_init(struct httpsd_lockout *l)
{
	memset(l, 0, sizeof *l);
}

/* now_s: CLOCK_MONOTONIC seconds (an NTP step must not shorten or stretch a lockout) */
static inline int httpsd_lockout_blocked(const struct httpsd_lockout *l, uint32_t host_ip, uint64_t now_s)
{
	int i;

	if ((host_ip >> 24) == 127u || !host_ip) return 0;
	for (i = 0; i < HTTPSD_NLOCK; i++) {
		if (l->e[i].ip == host_ip) return l->e[i].blocked_until > now_s;
	}
	return l->full_until > now_s;
}

/* returns 1 when this failure locked the address out, 2 when it armed the shared refusal of a full table, else 0 (the
 * caller logs one line for each, read by scripts/security-alert.sh, P36-06) */
static inline int httpsd_lockout_fail(struct httpsd_lockout *l, uint32_t host_ip, uint64_t now_s)
{
	int i, free_idx = -1, oldest_idx = -1;

	if ((host_ip >> 24) == 127u || !host_ip) return 0;
	for (i = 0; i < HTTPSD_NLOCK; i++) {
		if (l->e[i].ip == host_ip) {
			struct httpsd_lock_ent *e = &l->e[i];
			if (now_s >= e->win_start + HTTPSD_LOCK_WIN) {
				e->fails = 0;
				e->win_start = now_s;
			}
			e->fails++;
			if (e->fails >= HTTPSD_LOCK_FAILS) {
				e->blocked_until = now_s + HTTPSD_LOCK_SEC;
				e->fails = 0;
				return 1;
			}
			return 0;
		}
		if (!l->e[i].ip) {
			if (free_idx < 0) free_idx = i;
		} else if (l->e[i].blocked_until <= now_s &&
			   (oldest_idx < 0 || l->e[i].win_start < l->e[oldest_idx].win_start)) {
			/* the oldest entry that is not locked now: evicting a locked address would unlock it, and more
			 * guessing addresses than entries would then guess without limit (AU-03) */
			oldest_idx = i;
		}
	}
	i = (free_idx >= 0) ? free_idx : oldest_idx;
	if (i < 0) {
		/* AU-19 d. Every entry is locked. A locked entry is never evicted (an address must not unlock itself by
		 * making others fail), and a new address must neither guess without limit nor be refused for the whole
		 * HTTPSD_LOCK_SEC because 64 other addresses misbehaved (65 hosts on the LAN used to shut HTTPS for
		 * everybody). So the addresses outside the table are not tracked one by one: they SHARE one bucket of
		 * HTTPSD_LOCK_FAILS failures per HTTPSD_OV_WIN, and only when it is spent are they refused, for
		 * HTTPSD_OV_SEC (short, renewed only while failures go on). Trade-off: with a full table a quiet user is
		 * served, and guessing through the untracked addresses is capped at 10 tries per 60 s in all (the
		 * per-address rule gives 10 per 5 min to each of 64 addresses); an attacker who keeps failing can still
		 * refuse the others, but only as long as it keeps failing, no longer for 5 min after the 65th address
		 * appears. Fixed memory: two words. 127/8 is never counted nor refused. */
		if (now_s >= l->ov_start + HTTPSD_OV_WIN) {
			l->ov_start = now_s;
			l->ov_fails = 0;
		}
		if (++l->ov_fails >= HTTPSD_LOCK_FAILS) {
			l->full_until = now_s + HTTPSD_OV_SEC;
			l->ov_fails = 0;
			l->ov_start = now_s + HTTPSD_OV_SEC;	/* the next window starts when the refusal ends */
			return 2;
		}
		return 0;
	}
	l->e[i].ip = host_ip;
	l->e[i].fails = 1;
	l->e[i].win_start = now_s;
	l->e[i].blocked_until = 0;
	return 0;
}

static inline int httpsd_add_san_dns(uint8_t *dst, size_t *pos, size_t cap, const char *name,
				     const char (*seen)[80], int *nseen)
{
	size_t n, j;
	int i;

	if (!name || !name[0]) return 0;
	n = strlen(name);
	if (n > 64) return 0;
	for (j = 0; j < n; j++) {
		unsigned char c = (unsigned char)name[j];
		if (!((c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '-' || c == '.'))
			return 0;
	}
	for (i = 0; i < *nseen; i++) {
		if (httpsd_ieq_n(name, n, seen[i])) return 0;
	}
	if (*pos + 2 + n > cap) return -1;
	dst[(*pos)++] = 0x82; /* dNSName [2] IMPLICIT IA5String */
	dst[(*pos)++] = (uint8_t)n;
	memcpy(dst + *pos, name, n);
	*pos += n;
	return 1;
}

/* Builds DER ASN.1 SubjectAltName extension value (SEQUENCE of GeneralName). */
static inline int httpsd_build_san_der(const char *host, const char *ip_str, uint8_t *out, size_t out_cap)
{
	uint8_t inner[512];
	size_t ilen = 0, hdr_sz, n;
	char seen[6][80];
	int nseen = 0;
	const char *cands[4];
	char host_local[80];
	int i;
	uint32_t ip4 = 0;

	host_local[0] = 0;
	if (host && host[0]) {
		n = strlen(host);
		if (n < 64) {
			/* n < 64 and ".local" + NUL is 7 bytes: always fits in 80. Copied by length (not snprintf "%s.local"):
			 * GCC cannot see the bound through %s and -Werror=format-truncation stopped the build (3.2.1-rc1 CI) */
			memcpy(host_local, host, n);
			if (n > 6 && httpsd_ieq_n(host + n - 6, 6, ".local"))
				host_local[n] = 0;
			else
				memcpy(host_local + n, ".local", 7);
		}
	}
	cands[0] = (host && host[0]) ? host : NULL;
	cands[1] = host_local[0] ? host_local : NULL;
	cands[2] = "tc100";
	cands[3] = "tc100.local";

	for (i = 0; i < 4 && nseen < 6; i++) {
		int r;
		if (!cands[i]) continue;
		r = httpsd_add_san_dns(inner, &ilen, sizeof inner, cands[i], (const char (*)[80])seen, &nseen);
		if (r < 0) return -1;
		if (r > 0) snprintf(seen[nseen++], sizeof seen[0], "%s", cands[i]);
	}
	if (ip_str && ip_str[0] && httpsd_parse_u32_ipv4(ip_str, strlen(ip_str), &ip4) == 0) {
		if (ilen + 6 > sizeof inner) return -1;
		inner[ilen++] = 0x87; /* iPAddress [7] IMPLICIT OCTET STRING */
		inner[ilen++] = 4;
		inner[ilen++] = (uint8_t)(ip4 >> 24);
		inner[ilen++] = (uint8_t)(ip4 >> 16);
		inner[ilen++] = (uint8_t)(ip4 >> 8);
		inner[ilen++] = (uint8_t)(ip4);
	}
	if (ilen > 255) return -1;
	hdr_sz = (ilen < 128) ? 2 : 3;
	if (hdr_sz + ilen > out_cap) return -1;
	out[0] = 0x30;
	if (ilen < 128) {
		out[1] = (uint8_t)ilen;
	} else {
		out[1] = 0x81;
		out[2] = (uint8_t)ilen;
	}
	memcpy(out + hdr_sz, inner, ilen);
	return (int)(hdr_sz + ilen);
}

/* P36-01: the PEM bundle of a certificate import (the certificate chain, leaf first, then the private key, in one
 * upload). No Mbed TLS here, so the host tests run it (httpsd_test.c); the library only sees the blocks that pass.
 * Blocks: CERTIFICATE (1..HTTPSD_CHAIN_MAX), one PRIVATE KEY / RSA PRIVATE KEY / EC PRIVATE KEY; EC PARAMETERS and the
 * text between blocks (openssl -text) are ignored; an encrypted key, a second key, a CRL or any other label is refused,
 * so is a block without its END line. The upload is at most HTTPSD_BUNDLE_MAX bytes. */
#define HTTPSD_BUNDLE_MAX 32768
#define HTTPSD_CHAIN_MAX 5
enum {
	HTTPSD_PEM_OK = 0, HTTPSD_PEM_EMPTY, HTTPSD_PEM_TOOBIG, HTTPSD_PEM_BAD, HTTPSD_PEM_NOCERT, HTTPSD_PEM_NOKEY,
	HTTPSD_PEM_TWOKEYS, HTTPSD_PEM_CHAIN, HTTPSD_PEM_ENCRYPTED, HTTPSD_PEM_OTHER
};

struct httpsd_bundle {
	int ncerts;
	size_t cert_off[HTTPSD_CHAIN_MAX], cert_len[HTTPSD_CHAIN_MAX];	/* each block, up to and with its END line */
	int has_key;
	size_t key_off, key_len;
};

static inline int httpsd_pem_bundle(const char *buf, size_t len, struct httpsd_bundle *b)
{
	size_t pos = 0;
	int anything = 0;

	memset(b, 0, sizeof *b);
	if (len > HTTPSD_BUNDLE_MAX) return HTTPSD_PEM_TOOBIG;
	while (pos < len) {
		const char *p = buf + pos, *lab, *e;
		size_t ll, left = len - pos, i, end_len;
		char label[40], endmark[64];
		int kind;

		/* a block starts at a line start; anything else is text between blocks */
		if (left < 11 || memcmp(p, "-----BEGIN ", 11) != 0) {
			const char *nl = memchr(p, '\n', left);

			pos += nl ? (size_t)(nl - p) + 1 : left;
			continue;
		}
		anything = 1;
		lab = p + 11;
		e = memchr(lab, '-', left - 11);
		if (!e || (size_t)(e - lab) >= sizeof label || (size_t)(buf + len - e) < 5 || memcmp(e, "-----", 5) != 0)
			return HTTPSD_PEM_BAD;
		ll = (size_t)(e - lab);
		memcpy(label, lab, ll);
		label[ll] = 0;
		for (i = 0; i < ll; i++)
			if (!((label[i] >= 'A' && label[i] <= 'Z') || (label[i] >= '0' && label[i] <= '9') || label[i] == ' '))
				return HTTPSD_PEM_BAD;
		end_len = (size_t)snprintf(endmark, sizeof endmark, "-----END %s-----", label);
		{
			size_t j, found = 0, from = (size_t)(e + 5 - buf);

			for (j = from; j + end_len <= len; j++)
				if (buf[j] == '-' && memcmp(buf + j, endmark, end_len) == 0) { found = j; break; }
			if (!found) return HTTPSD_PEM_BAD;
			end_len += found - pos;	/* the block, from its BEGIN line to the end of its END line */
			/* a second BEGIN inside the block: truncated certificate followed by another one */
			for (j = from; j < found; j++)
				if (buf[j] == '-' && j + 11 <= found && memcmp(buf + j, "-----BEGIN ", 11) == 0) return HTTPSD_PEM_BAD;
			/* the legacy encrypted form: "Proc-Type: 4,ENCRYPTED" in the block */
			for (j = from; j + 9 <= found; j++)
				if (memcmp(buf + j, "ENCRYPTED", 9) == 0) return HTTPSD_PEM_ENCRYPTED;
		}
		if (strcmp(label, "CERTIFICATE") == 0) kind = 1;
		else if (strcmp(label, "PRIVATE KEY") == 0 || strcmp(label, "RSA PRIVATE KEY") == 0 ||
			 strcmp(label, "EC PRIVATE KEY") == 0) kind = 2;
		else if (strcmp(label, "EC PARAMETERS") == 0) kind = 0;
		else if (strcmp(label, "ENCRYPTED PRIVATE KEY") == 0) return HTTPSD_PEM_ENCRYPTED;
		else return HTTPSD_PEM_OTHER;
		if (kind == 1) {
			if (b->ncerts >= HTTPSD_CHAIN_MAX) return HTTPSD_PEM_CHAIN;
			b->cert_off[b->ncerts] = pos;
			b->cert_len[b->ncerts++] = end_len;
		} else if (kind == 2) {
			if (b->has_key) return HTTPSD_PEM_TWOKEYS;
			b->has_key = 1;
			b->key_off = pos;
			b->key_len = end_len;
		}
		pos += end_len;
	}
	if (!anything) return HTTPSD_PEM_EMPTY;
	if (b->ncerts == 0) return HTTPSD_PEM_NOCERT;
	if (!b->has_key) return HTTPSD_PEM_NOKEY;
	return HTTPSD_PEM_OK;
}

#endif
