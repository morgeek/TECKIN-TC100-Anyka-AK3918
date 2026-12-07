/* bearer.h: the read-only API token of httpfront (roadmap 3.5.0 R3, test-queue APITOKEN-01), with no C library.
 *
 * Off until the admin creates a token (Settings -> Backup & update -> Security, action.cgi set_api_token, scripts/api-token.sh):
 * the camera then keeps only SHA-256(token) as 64 lower-case hex digits in /mnt/config/api-token.hash (mode 600). A request
 * carrying "Authorization: Bearer <token>" is decided here, before anything else sees it:
 *   - the token's hash does not match (or there is no hash file: the token is off) -> 401, counted as a failed login;
 *   - it matches but the request is not a GET of the allow-list (bt_route) -> 403;
 *   - it matches and the request is allowed -> busybox httpd runs it with a configuration that has no login line
 *     (httpfront execs "httpd -i -c /dev/null"), so the admin credential is never needed, never copied, never sent.
 * A bearer request never reaches httpd with its normal configuration: whatever is not allowed is answered here.
 * The token is never in a query string, never logged and never written anywhere by httpfront.
 * Included by httpfront.c and by its host test (tests/test_httpfront_apitoken.py), after sha256.h. */
#ifndef HF_BEARER_H
#define HF_BEARER_H

#define BT_MAX 128	/* token characters; the camera makes 64 (32 random bytes in hex) */
#define BT_QMAX 256	/* query string bytes */

static int bt_lc(int c) { return c >= 'A' && c <= 'Z' ? c + 32 : c; }
static int bt_ipfx(const char *s, const char *p) { for (; *p; s++, p++) if (bt_lc((unsigned char)*s) != *p) return 0; return 1; }
static int bt_pfx(const char *s, const char *p) { while (*p) if (*s++ != *p++) return 0; return 1; }

/* the Authorization header of the request (header lines of b, up to the empty line): 1 = a Bearer token, copied to tok;
 * -1 = "Bearer" with a malformed token (empty, too long, a character outside RFC 6750 b64token); 0 = no Authorization
 * header or another scheme (Basic: the login path of httpfront as before). The first Authorization line only: httpfront
 * refuses a request with two (auth_count). */
static int bt_hdr(const char *b, char *tok, int max)
{
	const char *h = b, *v;
	int n = 0;

	for (;;) {
		while (*h && *h != '\n') h++;
		if (!*h) return 0;
		h++;
		if (*h == '\n' || (*h == '\r' && h[1] == '\n')) return 0;
		if (bt_ipfx(h, "authorization:")) break;
	}
	v = h + 14;
	while (*v == ' ' || *v == '\t') v++;
	if (!bt_ipfx(v, "bearer") || (v[6] != ' ' && v[6] != '\t')) return 0;
	v += 6;
	while (*v == ' ' || *v == '\t') v++;
	for (; *v && *v != '\r' && *v != '\n' && *v != ' ' && *v != '\t'; v++) {
		char c = *v;

		if (!((c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '-' || c == '.' ||
		      c == '_' || c == '~' || c == '+' || c == '/' || c == '=')) return -1;
		if (n >= max - 1 || n >= BT_MAX) return -1;
		tok[n++] = c;
	}
	while (*v == ' ' || *v == '\t') v++;
	if (*v && *v != '\r' && *v != '\n') return -1;	/* a second word */
	tok[n] = 0;
	return n ? 1 : -1;
}

/* 0 when the n bytes of a and b are equal, in a time that does not depend on where they differ */
static int bt_neq(const unsigned char *a, const unsigned char *b, int n)
{
	unsigned int d = 0;

	for (int i = 0; i < n; i++) d |= (unsigned int)(a[i] ^ b[i]);
	return d != 0;
}

/* 1 when SHA-256(tok) is the hash of the file (its first 64 bytes, lower-case hex, then the end or a newline); 0 for a
 * wrong token, an empty / malformed / missing file (the token is off) */
static int bt_check(const char *tok, const char *stored, int len)
{
	static const char H[] = "0123456789abcdef";
	unsigned char d[32];
	char hx[64];
	struct sha256 c;
	int i, n = 0;

	if (len < 64 || (len > 64 && stored[64] != '\n' && stored[64] != '\r')) return 0;
	for (i = 0; i < 64; i++)
		if (!((stored[i] >= '0' && stored[i] <= '9') || (stored[i] >= 'a' && stored[i] <= 'f'))) return 0;
	while (tok[n]) n++;
	if (!n) return 0;
	sha256_init(&c);
	sha256_update(&c, tok, (unsigned int)n);
	sha256_final(&c, d);
	for (i = 0; i < 32; i++) { hx[2 * i] = H[d[i] >> 4]; hx[2 * i + 1] = H[d[i] & 15]; }
	return !bt_neq((const unsigned char *)hx, (const unsigned char *)stored, 64);
}

/* the state.cgi commands a token may run: reads that print no secret. Left out: fullconfig (the settings), frigateyaml
 * and integrationmanifest (stream URLs with the RTSP login), integrationtest, load_preset (moves the picture), statusline
 * and healthsnapshot (they carry the CSRF token of the web UI). */
static const char *const bt_state_cmds[] = { "hostname", "daynight", "lumawb", "sysusage", "isp_tune", "dashinfo",
					     "perfprofile", "get_events", "list_presets", 0 };

/* 1 when the request line of b is a GET the token may make: /cgi-bin/metrics.cgi, /cgi-bin/currentpic.cgi (the
 * snapshot) or /cgi-bin/state.cgi with a read command (bt_state_cmds), an optional query of [A-Za-z0-9_=&.,-] (no %, no
 * +: what httpfront checks is what the CGI decodes) and then " HTTP/1.". Anything else: 0 (403). For state.cgi the
 * command is read as func.cgi reads it: the query split on &, a name up to the first = (the whole item without one), the
 * value after it, the last "cmd" wins. */
static int bt_route(const char *b)
{
	const char *p = b, *q, *cmd = 0;
	int st = 0, cl = 0, i;

	if (!bt_pfx(p, "GET /cgi-bin/")) return 0;
	p += 13;
	if (bt_pfx(p, "state.cgi")) { st = 1; p += 9; }
	else if (bt_pfx(p, "metrics.cgi")) p += 11;
	else if (bt_pfx(p, "currentpic.cgi")) p += 14;
	else return 0;
	if (*p == '?') {
		p++;
		for (q = p; *q && *q != ' '; q++) {
			char c = *q;

			if (q - p >= BT_QMAX) return 0;
			if (!((c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '_' || c == '=' ||
			      c == '&' || c == '.' || c == ',' || c == '-')) return 0;
		}
		if (st) {
			const char *it = p;

			while (it < q) {
				const char *e = it, *eq;

				while (e < q && *e != '&') e++;
				for (eq = it; eq < e && *eq != '='; eq++) ;
				if (eq - it == 3 && bt_pfx(it, "cmd")) {
					cmd = eq < e ? eq + 1 : it;
					cl = (int)(eq < e ? e - eq - 1 : e - it);
				}
				it = e < q ? e + 1 : e;
			}
		}
		p = q;
	} else if (*p != ' ') return 0;
	if (!bt_pfx(p, " HTTP/1.")) return 0;
	if (!st) return 1;
	if (!cmd) return 0;
	for (i = 0; bt_state_cmds[i]; i++) {
		const char *w = bt_state_cmds[i];
		int k = 0;

		while (w[k] && k < cl && w[k] == cmd[k]) k++;
		if (k == cl && !w[k]) return 1;
	}
	return 0;
}

#endif
