/* httpsd_test.c: host unit tests for src/httpsd/httpsd_http.h (no Mbed TLS dependency). */
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "httpsd_http.h"

static void test_req_parsing_and_smuggling(void)
{
	struct httpsd_req r;
	char out[512];
	const char *p1 = "GET /cgi-bin/statusline.cgi HTTP/1.1\r\nHost: tc100\r\nX-Forwarded-Proto: http\r\nConnection: keep-alive\r\n\r\n";
	int hl = httpsd_parse_req(p1, strlen(p1), &r);
	assert(hl == (int)strlen(p1));
	assert(r.http_minor == 1 && r.keepalive == 1 && !r.is_head && !r.has_cl);

	int rw = httpsd_rewrite_req(p1, (size_t)hl, "192.168.1.50", out, sizeof out);
	assert(rw > 0);
	out[rw] = 0;
	assert(strstr(out, "Connection: close\r\n") != NULL);
	assert(strstr(out, "X-Forwarded-Proto: https\r\n") != NULL);
	assert(strstr(out, "X-Forwarded-For: 192.168.1.50\r\n") != NULL);
	assert(strstr(out, "X-Forwarded-Proto: http\r\n") == NULL);

	/* Partial read returns 0 */
	assert(httpsd_parse_req("GET / HTTP/1.1\r\nHost: a\r\n", 25, &r) == 0);

	/* Dual / conflicting Content-Length rejected */
	const char *dup_cl = "POST /x HTTP/1.1\r\nContent-Length: 5\r\nContent-Length: 5\r\n\r\n";
	assert(httpsd_parse_req(dup_cl, strlen(dup_cl), &r) == -1);

	/* CL + TE smuggling rejected */
	const char *cl_te = "POST /x HTTP/1.1\r\nContent-Length: 5\r\nTransfer-Encoding: chunked\r\n\r\n";
	assert(httpsd_parse_req(cl_te, strlen(cl_te), &r) == -1);

	/* Oversized Content-Length rejected with -2 (413) */
	const char *big_cl = "POST /x HTTP/1.1\r\nContent-Length: 99999999\r\n\r\n";
	assert(httpsd_parse_req(big_cl, strlen(big_cl), &r) == -2);

	/* Bad method / bare LF / obs-fold rejected */
	assert(httpsd_parse_req("BAD / HTTP/1.1\r\nHost: a\n\r\n", 26, &r) == -1);
	assert(httpsd_parse_req("GET / HTTP/1.1\r\n fold: 1\r\n\r\n", 28, &r) == -1);
	{
		const char *a1 = "GET / HTTP/1.1\r\nHost: a\r\naUTHORIZATION:Basic x\r\n\r\n", *a0 = "GET /?Authorization: HTTP/1.1\r\nHost: a\r\nX-Authorization: b\r\n\r\n";

		assert(httpsd_parse_req(a1, strlen(a1), &r) > 0 && r.has_auth == 1);
		assert(httpsd_parse_req(a0, strlen(a0), &r) > 0 && r.has_auth == 0);
	}
	assert(httpsd_parse_req("GET / HTTP/2.0\r\nHost: a\r\n\r\n", 27, &r) == -1);

	/* HTTP/1.0 Keep-Alive logic */
	const char *h10_ka = "GET /a HTTP/1.0\r\nConnection: keep-alive\r\n\r\n";
	assert(httpsd_parse_req(h10_ka, strlen(h10_ka), &r) > 0 && r.http_minor == 0 && r.keepalive == 1);
	const char *h10_no = "GET /a HTTP/1.0\r\nHost: a\r\n\r\n";
	assert(httpsd_parse_req(h10_no, strlen(h10_no), &r) > 0 && r.http_minor == 0 && r.keepalive == 0);
}

static void test_resp_rewriting(void)
{
	struct httpsd_resp rp;
	char out[512];
	int bm = -1, rl, hl;

	/* Backend Content-Length: upgraded to HTTP/1.1 keep-alive */
	const char *r_cl = "HTTP/1.0 200 OK\r\nContent-Type: application/json\r\nContent-Length: 4\r\nConnection: close\r\n\r\n";
	hl = httpsd_parse_resp(r_cl, strlen(r_cl), &rp);
	assert(hl == (int)strlen(r_cl) && rp.status == 200 && rp.has_cl && rp.content_length == 4);
	rl = httpsd_rewrite_resp(r_cl, (size_t)hl, 0, 1, &rp, out, sizeof out, &bm);
	assert(rl > 0 && bm == HTTPSD_BODY_CL);
	out[rl] = 0;
	assert(strncmp(out, "HTTP/1.1 200 OK\r\n", 17) == 0);
	assert(strstr(out, "Connection: keep-alive\r\n") != NULL);
	assert(strstr(out, "Connection: close") == NULL);

	/* Backend CGI without Content-Length on Keep-Alive client -> chunked */
	const char *r_cgi = "HTTP/1.0 200 OK\r\nContent-Type: text/plain\r\n\r\n";
	hl = httpsd_parse_resp(r_cgi, strlen(r_cgi), &rp);
	assert(hl == (int)strlen(r_cgi) && !rp.has_cl);
	rl = httpsd_rewrite_resp(r_cgi, (size_t)hl, 0, 1, &rp, out, sizeof out, &bm);
	assert(rl > 0 && bm == HTTPSD_BODY_CHUNKED_OUT);
	out[rl] = 0;
	assert(strstr(out, "Transfer-Encoding: chunked\r\n") != NULL);
	assert(strstr(out, "Connection: keep-alive\r\n") != NULL);

	/* HEAD request -> BODY_NONE */
	rl = httpsd_rewrite_resp(r_cl, strlen(r_cl), 1, 1, &rp, out, sizeof out, &bm);
	assert(rl > 0 && bm == HTTPSD_BODY_NONE);

	/* No keepalive -> Connection: close */
	rl = httpsd_rewrite_resp(r_cgi, strlen(r_cgi), 0, 0, &rp, out, sizeof out, &bm);
	assert(rl > 0 && bm == HTTPSD_BODY_CLOSE);
	out[rl] = 0;
	assert(strstr(out, "Connection: close\r\n") != NULL);

	/* BusyBox CGI bare-LF headers after CRLF status line (currentpic.cgi / state.cgi) */
	const char *r_bb = "HTTP/1.1 200 OK\r\nContent-type: image/jpeg\nCache-Control: no-store\n\n\xff\xd8\xff\xe0";
	hl = httpsd_parse_resp(r_bb, strlen(r_bb), &rp);
	assert(hl == 67 && rp.status == 200 && !rp.has_cl);
	rl = httpsd_rewrite_resp(r_bb, (size_t)hl, 0, 1, &rp, out, sizeof out, &bm);
	assert(rl > 0 && bm == HTTPSD_BODY_CHUNKED_OUT);
	out[rl] = 0;
	assert(strstr(out, "Content-type: image/jpeg\r\n") != NULL);
	assert(strstr(out, "Cache-Control: no-store\r\n") != NULL);
	assert(strstr(out, "Transfer-Encoding: chunked\r\n") != NULL);
	for (int k = 0; k < rl; k++) {
		if (out[k] == '\n') assert(k > 0 && out[k - 1] == '\r');
	}

	/* All-LF 503 response and incomplete LF header */
	const char *r_503 = "HTTP/1.0 503 Service Unavailable\nContent-type: text/plain\n\nno picture yet";
	hl = httpsd_parse_resp(r_503, strlen(r_503), &rp);
	assert(hl == 59 && rp.status == 503);
	rl = httpsd_rewrite_resp(r_503, (size_t)hl, 0, 1, &rp, out, sizeof out, &bm);
	assert(rl > 0 && strncmp(out, "HTTP/1.1 503 Service Unavailable\r\nContent-type: text/plain\r\n", 60) == 0);

	const char *r_lf_cl = "HTTP/1.0 200 OK\nContent-Length: 5\nConnection: close\n\nhello";
	hl = httpsd_parse_resp(r_lf_cl, strlen(r_lf_cl), &rp);
	assert(hl == 53 && rp.status == 200 && rp.has_cl && rp.content_length == 5);
	rl = httpsd_rewrite_resp(r_lf_cl, (size_t)hl, 0, 1, &rp, out, sizeof out, &bm);
	assert(rl > 0 && bm == HTTPSD_BODY_CL);
	out[rl] = 0;
	assert(strstr(out, "Connection: keep-alive\r\n") != NULL);
	assert(strstr(out, "Connection: close") == NULL);

	assert(httpsd_parse_resp("HTTP/1.1 200 OK\r\nContent-type: image/jpeg\n", 42, &rp) == 0);
}

static void test_acl_and_lockout_and_san(void)
{
	struct httpsd_nets nets;
	struct httpsd_lockout lo;
	uint8_t der[256];
	int i, n;
	uint32_t lan = (192U << 24) | (168U << 16) | (77U << 8) | 10U;
	uint32_t wan = (8U << 24) | 8U;
	uint32_t lo_ip = (127U << 24) | 1U;

	httpsd_nets_parse(&nets, "192.168.77.0/24 10.0.0.0/8");
	assert(httpsd_nets_allow(&nets, lan) == 1);
	assert(httpsd_nets_allow(&nets, lo_ip) == 1);
	assert(httpsd_nets_allow(&nets, wan) == 0);
	httpsd_nets_parse(&nets, "");
	assert(httpsd_nets_allow(&nets, wan) == 1);

	httpsd_lockout_init(&lo);
	for (i = 0; i < HTTPSD_LOCK_FAILS - 1; i++) {
		assert(httpsd_lockout_fail(&lo, lan, 1000) == 0);	/* P36-06: 1 only on the locking failure */
		assert(httpsd_lockout_blocked(&lo, lan, 1001) == 0);
	}
	assert(httpsd_lockout_fail(&lo, lan, 1002) == 1);
	assert(httpsd_lockout_blocked(&lo, lan, 1002) == 1);
	assert(httpsd_lockout_blocked(&lo, lan, 1002 + HTTPSD_LOCK_SEC) == 0);
	/* Loopback exempt from lockout */
	for (i = 0; i < HTTPSD_LOCK_FAILS + 2; i++) assert(httpsd_lockout_fail(&lo, lo_ip, 2000) == 0);
	assert(httpsd_lockout_blocked(&lo, lo_ip, 2000) == 0);

	n = httpsd_build_san_der("cam1", "192.168.77.24", der, sizeof der);
	assert(n > 10 && der[0] == 0x30);
	/* Check IPv4 [7] 0x87 0x04 192 168 77 24 at tail */
	assert(der[n - 6] == 0x87 && der[n - 5] == 0x04 &&
	       der[n - 4] == 192 && der[n - 3] == 168 && der[n - 2] == 77 && der[n - 1] == 24);
}

/* AU-03: a locked address is never evicted, a full table gives new addresses a shared, short-lived budget (AU-19 d, httpfront lock_note) */
static void test_lockout_no_eviction(void)
{
	static struct httpsd_lockout lo;
	uint32_t base = (10U << 24) | (1U << 16), newcomer = (10U << 24) | (2U << 16) | 1U, unlocked;
	int i, k;

	/* 63 addresses locked at t=1000, one more with a single failure at t=1005 (younger, not locked) */
	httpsd_lockout_init(&lo);
	for (i = 0; i < HTTPSD_NLOCK - 1; i++)
		for (k = 0; k < HTTPSD_LOCK_FAILS; k++) httpsd_lockout_fail(&lo, base + (uint32_t)i, 1000);
	unlocked = base + (uint32_t)(HTTPSD_NLOCK - 1);
	httpsd_lockout_fail(&lo, unlocked, 1005);
	for (i = 0; i < HTTPSD_NLOCK - 1; i++) assert(httpsd_lockout_blocked(&lo, base + (uint32_t)i, 1010) == 1);
	/* a new address takes the entry of the unlocked one, never one of the (older) locked ones */
	httpsd_lockout_fail(&lo, newcomer, 1010);
	for (i = 0; i < HTTPSD_NLOCK - 1; i++) assert(httpsd_lockout_blocked(&lo, base + (uint32_t)i, 1010) == 1);
	for (i = 0; i < HTTPSD_NLOCK; i++) assert(lo.e[i].ip != unlocked);
	assert(httpsd_lockout_blocked(&lo, newcomer, 1010) == 0 && lo.full_until == 0);

	/* 65 addresses x 10 wrong logins (AU-19 d). The first 64 stay locked (never evicted); the 65th is not tracked,
	 * it goes to the shared overflow bucket: a new address is still served, not refused for 300 s */
	httpsd_lockout_init(&lo);
	for (i = 0; i < HTTPSD_NLOCK; i++)
		for (k = 0; k < HTTPSD_LOCK_FAILS; k++) httpsd_lockout_fail(&lo, base + (uint32_t)i, 2000 + (uint64_t)i);
	assert(lo.full_until == 0);
	httpsd_lockout_fail(&lo, newcomer, 2100);
	for (i = 0; i < HTTPSD_NLOCK; i++) assert(lo.e[i].ip != newcomer);
	for (i = 0; i < HTTPSD_NLOCK; i++) assert(httpsd_lockout_blocked(&lo, base + (uint32_t)i, 2100) == 1);
	assert(lo.full_until == 0 && lo.ov_fails == 1);
	assert(httpsd_lockout_blocked(&lo, newcomer, 2100) == 0);	/* not in the table, table full: served */
	assert(httpsd_lockout_blocked(&lo, newcomer + 7, 2101) == 0);
	assert(httpsd_lockout_blocked(&lo, (127U << 24) | 1U, 2101) == 0);
	/* the untracked addresses together spend LOCK_FAILS failures: refused for HTTPSD_OV_SEC only */
	for (k = 1; k < HTTPSD_LOCK_FAILS; k++)	/* P36-06: 2 on the failure that arms the refusal (one log line), 0 before */
		assert(httpsd_lockout_fail(&lo, newcomer + (uint32_t)k, 2102) == (k == HTTPSD_LOCK_FAILS - 1 ? 2 : 0));
	assert(lo.full_until == 2102 + HTTPSD_OV_SEC);
	assert(httpsd_lockout_blocked(&lo, newcomer, 2103) == 1);
	assert(httpsd_lockout_blocked(&lo, (127U << 24) | 1U, 2103) == 0);
	for (i = 0; i < HTTPSD_NLOCK; i++) assert(httpsd_lockout_blocked(&lo, base + (uint32_t)i, 2103) == 1);
	assert(httpsd_lockout_blocked(&lo, newcomer, 2102 + HTTPSD_OV_SEC) == 0);	/* short refusal ends */
	/* the locked ones are still locked and still never evicted, even after the overflow refusal ended */
	for (i = 0; i < HTTPSD_NLOCK; i++) assert(httpsd_lockout_blocked(&lo, base + (uint32_t)i, 2200) == 1);
	httpsd_lockout_fail(&lo, newcomer, 2200);
	for (i = 0; i < HTTPSD_NLOCK; i++) assert(lo.e[i].ip == base + (uint32_t)i);
	/* a slow trickle of failures (under the budget per window) never refuses anybody */
	httpsd_lockout_init(&lo);
	for (i = 0; i < HTTPSD_NLOCK; i++)
		for (k = 0; k < HTTPSD_LOCK_FAILS; k++) httpsd_lockout_fail(&lo, base + (uint32_t)i, 3000);
	for (k = 0; k < 4; k++) httpsd_lockout_fail(&lo, newcomer + (uint32_t)k, 3000 + (uint64_t)k * HTTPSD_OV_WIN);
	assert(lo.full_until == 0 && httpsd_lockout_blocked(&lo, newcomer, 3000 + 4 * HTTPSD_OV_WIN) == 0);
	httpsd_lockout_init(&lo);
	for (i = 0; i < HTTPSD_NLOCK; i++)
		for (k = 0; k < HTTPSD_LOCK_FAILS; k++) httpsd_lockout_fail(&lo, base + (uint32_t)i, 3000);
	/* the locks expire after LOCK_SEC; the freed entries are evictable again */
	assert(httpsd_lockout_blocked(&lo, base, 3000 + HTTPSD_LOCK_SEC) == 0);
	httpsd_lockout_fail(&lo, newcomer, 3000 + HTTPSD_LOCK_SEC);
	for (k = 0, i = 0; i < HTTPSD_NLOCK; i++) k += lo.e[i].ip == newcomer;
	assert(k == 1 && lo.e[0].ip == newcomer);
}

/* AU-19 d renewal: after the overflow refusal ends, it is armed again only by a new budget of failures; and AU-19 keep-alive:
 * a connection that sends wrong logins is cut by the re-check conn_reset_ka makes before the next request */
static void test_lockout_overflow_renewal_and_keepalive(void)
{
	static struct httpsd_lockout lo;
	uint32_t base = (10U << 24) | (1U << 16), nc = (10U << 24) | (2U << 16) | 1U, ip = (10U << 24) | (3U << 16) | 9U;
	uint64_t t;
	int i, k, forwarded;

	httpsd_lockout_init(&lo);
	for (i = 0; i < HTTPSD_NLOCK; i++)
		for (k = 0; k < HTTPSD_LOCK_FAILS; k++) httpsd_lockout_fail(&lo, base + (uint32_t)i, 5000);
	for (k = 0; k < HTTPSD_LOCK_FAILS; k++) httpsd_lockout_fail(&lo, nc + (uint32_t)k, 5001);
	assert(httpsd_lockout_blocked(&lo, nc, 5002) == 1);
	t = 5001 + HTTPSD_OV_SEC;
	assert(httpsd_lockout_blocked(&lo, nc, t) == 0);
	for (k = 0; k < HTTPSD_LOCK_FAILS - 1; k++) httpsd_lockout_fail(&lo, nc + (uint32_t)k, t);	/* 9: not enough */
	assert(httpsd_lockout_blocked(&lo, nc, t + 1) == 0);
	httpsd_lockout_fail(&lo, nc, t + 1);							/* the 10th: refused again */
	assert(httpsd_lockout_blocked(&lo, nc, t + 2) == 1 && lo.full_until == t + 1 + HTTPSD_OV_SEC);
	assert(httpsd_lockout_blocked(&lo, nc, t + 1 + HTTPSD_OV_SEC) == 0);			/* and not for longer */

	/* one kept-alive connection, wrong logins: each is forwarded only if the address is not blocked */
	httpsd_lockout_init(&lo);
	for (forwarded = 0; forwarded < 100; forwarded++) {
		if (httpsd_lockout_blocked(&lo, ip, 6000)) break;
		httpsd_lockout_fail(&lo, ip, 6000);
	}
	assert(forwarded == HTTPSD_LOCK_FAILS);
}

/* AU-15: chunked request bodies are refused (411), never half forwarded */
static void test_chunked_request_refused(void)
{
	struct httpsd_req r;
	const char *te = "POST /cgi-bin/action.cgi HTTP/1.1\r\nHost: a\r\nTransfer-Encoding: chunked\r\n\r\n5\r\nhello\r\n0\r\n\r\n";
	const char *te_ci = "POST /x HTTP/1.1\r\nTransfer-Encoding: gzip, CHUNKED\r\n\r\n";
	const char *cl = "POST /x HTTP/1.1\r\nContent-Length: 5\r\n\r\nhello";
	const char *get = "GET /x HTTP/1.1\r\nHost: a\r\n\r\n";

	assert(httpsd_parse_req(te, strlen(te), &r) > 0 && r.is_chunked && httpsd_req_reject(&r) == 411);
	assert(httpsd_parse_req(te_ci, strlen(te_ci), &r) > 0 && httpsd_req_reject(&r) == 411);
	assert(httpsd_parse_req(cl, strlen(cl), &r) > 0 && httpsd_req_reject(&r) == 0);
	assert(httpsd_parse_req(get, strlen(get), &r) > 0 && httpsd_req_reject(&r) == 0);
}

/* AU-02: absolute header deadline from the first byte, idle keep-alive limit, per-address share below the slots */
static void test_header_deadline_and_share(void)
{
	int m;

	/* nothing received: the 30 s idle limit from accept / last response, as before */
	assert(httpsd_hdr_timeout(0, 1000, 0, 1000 + HTTPSD_IDLE_MS) == 0);
	assert(httpsd_hdr_timeout(0, 1000, 0, 1001 + HTTPSD_IDLE_MS) == 1);
	/* part of a request: 10 s from its first byte, whatever came since (reads do not renew it) */
	assert(httpsd_hdr_timeout(1, 1000, 5000, 5000 + HTTPSD_HDR_MS) == 0);
	assert(httpsd_hdr_timeout(1, 1000, 5000, 5001 + HTTPSD_HDR_MS) == 2);
	assert(httpsd_hdr_timeout(9000, 1000, 5000, 5001 + HTTPSD_HDR_MS) == 2);
	/* a keep-alive client that starts its next request late still gets the whole 10 s */
	assert(httpsd_hdr_timeout(1, 1000, 1000 + 25000, 1000 + 25000 + 9000) == 0);
	assert(HTTPSD_HDR_MS < HTTPSD_IDLE_MS);

	assert(httpsd_per_ip_max(1) == 1);
	for (m = 2; m <= 8; m++) assert(httpsd_per_ip_max(m) >= 1 && httpsd_per_ip_max(m) < m);
	assert(httpsd_per_ip_max(4) == 2 && httpsd_per_ip_max(6) == 3 && httpsd_per_ip_max(8) == 4);
}

/* AU-02 with the table full (free slots go to anyone, the daemon does not call this then) */
static void test_full_table_reclaim(void)
{
	const uint32_t A = 0x0a000001u, B = 0x0a000002u, C = 0x0a000003u;
	uint32_t ips[4];
	int idle[4], k;
	uint64_t t[4] = { 40, 10, 30, 20 };

	/* one host on every slot, all idle: a second host takes A's oldest idle (slot 1), A itself its own oldest */
	for (k = 0; k < 4; k++) { ips[k] = A; idle[k] = 1; }
	assert(httpsd_pick_reclaim(ips, idle, t, 4, B) == 1);
	assert(httpsd_pick_reclaim(ips, idle, t, 4, A) == 1);
	/* one host trickling headers on every slot (none idle): refused until the 10 s deadline cuts them */
	for (k = 0; k < 4; k++) idle[k] = 0;
	assert(httpsd_pick_reclaim(ips, idle, t, 4, B) == -1 && httpsd_pick_reclaim(ips, idle, t, 4, A) == -1);
	/* A 2, B 2, all idle: nobody over the share (2), C is refused; A and B only reclaim their own */
	ips[0] = A; ips[1] = B; ips[2] = A; ips[3] = B;
	for (k = 0; k < 4; k++) idle[k] = 1;
	assert(httpsd_pick_reclaim(ips, idle, t, 4, C) == -1);
	assert(httpsd_pick_reclaim(ips, idle, t, 4, A) == 2 && httpsd_pick_reclaim(ips, idle, t, 4, B) == 1);
	/* A 3 (over), B 1 (under, idle and oldest): B takes A's oldest idle, never its own; C the same; A its own */
	ips[0] = A; ips[1] = B; ips[2] = A; ips[3] = A;
	assert(httpsd_pick_reclaim(ips, idle, t, 4, B) == 3);
	assert(httpsd_pick_reclaim(ips, idle, t, 4, C) == 3);
	assert(httpsd_pick_reclaim(ips, idle, t, 4, A) == 3);
	idle[3] = 0;						/* A's oldest got a request byte: the next idle one */
	assert(httpsd_pick_reclaim(ips, idle, t, 4, B) == 2);
}

/* AU-04: no spelling of X-Forwarded-For / -Proto from the client reaches the CGIs (busybox maps any non-alnum to '_') */
static void test_forwarded_spellings_stripped(void)
{
	struct httpsd_req r;
	char out[1024];
	const char *p = "GET /cgi-bin/action.cgi HTTP/1.1\r\nHost: a\r\nX_Forwarded-For: 6.6.6.6\r\nx-forwarded-for: 7.7.7.7\r\n"
			"X.Forwarded.For: 8.8.8.8\r\nX-FORWARDED_PROTO: http\r\nX-Forwarded-Host: keep\r\nX-Forwarded-For2: keep2\r\n\r\n";
	int hl = httpsd_parse_req(p, strlen(p), &r), rw;

	assert(hl == (int)strlen(p));
	rw = httpsd_rewrite_req(p, (size_t)hl, "192.168.1.77", out, sizeof out);
	assert(rw > 0);
	out[rw] = 0;
	assert(!strstr(out, "6.6.6.6") && !strstr(out, "7.7.7.7") && !strstr(out, "8.8.8.8") && !strstr(out, ": http\r\n"));
	assert(strstr(out, "X-Forwarded-Host: keep\r\n") && strstr(out, "X-Forwarded-For2: keep2\r\n"));
	assert(strstr(out, "X-Forwarded-For: 192.168.1.77\r\n\r\n"));
	assert(httpsd_cgi_name_eq("x-FORWARDED_for", 15, "X_FORWARDED_FOR") == 1);
	assert(httpsd_cgi_name_eq("X-Forwarded-Fo", 14, "X_FORWARDED_FOR") == 0);
	assert(httpsd_cgi_name_eq("X-Forwarded-Fox", 15, "X_FORWARDED_FOR") == 0);
}

/* AU-19 (b): body deadline proportional to Content-Length; AU-24: the smaller txbuf still holds what it held */
static void test_body_deadline_and_buffers(void)
{
	const uint64_t t0 = 1000;
	const size_t mb12 = 12U * 1024U * 1024U;
	static char big[HTTPSD_MAX_HDR], out[HTTPSD_TXBUF];
	struct httpsd_req r;
	size_t n;
	int rw;

	/* small body: the 10 s grace */
	assert(httpsd_body_budget_ms(0) == HTTPSD_BODY_MS);
	assert(httpsd_body_timeout(100, t0, t0 + HTTPSD_BODY_MS) == 0);
	assert(httpsd_body_timeout(100, t0, t0 + HTTPSD_BODY_MS + 4) == 1);
	/* proportional: 1 s more per 32 KiB */
	assert(httpsd_body_budget_ms(32768) == HTTPSD_BODY_MS + 1000);
	assert(httpsd_body_budget_ms(65536) == HTTPSD_BODY_MS + 2000);
	/* a 12 MiB firmware package (update.cgi MAX_BYTES): 394 s, never cut at 200 KB/s (63 s) nor at 40 KB/s (315 s) */
	assert(mb12 == HTTPSD_MAX_BODY);
	assert(httpsd_body_budget_ms(mb12) == 394000ULL);
	assert(httpsd_body_timeout(mb12, t0, t0 + (uint64_t)mb12 * 1000ULL / 200000ULL) == 0);
	assert(httpsd_body_timeout(mb12, t0, t0 + (uint64_t)mb12 * 1000ULL / 40000ULL) == 0);
	assert(httpsd_body_timeout(mb12, t0, t0 + 394001ULL) == 1);
	/* capped at HTTPSD_MAX_BODY (the parser refuses more with 413 anyway) */
	assert(httpsd_body_budget_ms((size_t)HTTPSD_MAX_BODY * 4U) == 394000ULL);
	/* clock values near the start of CLOCK_MONOTONIC */
	assert(httpsd_body_timeout(10, 0, 0) == 0);

	/* the largest request header ibuf can hold (HTTPSD_MAX_HDR) still fits txbuf once rewritten */
	n = (size_t)snprintf(big, sizeof big, "POST /cgi-bin/x.cgi HTTP/1.1\r\nHost: a\r\nContent-Length: 5\r\nX-Pad: ");
	memset(big + n, 'p', sizeof big - n - 4);
	memcpy(big + sizeof big - 4, "\r\n\r\n", 4);
	assert(httpsd_parse_req(big, sizeof big, &r) == (int)sizeof big && r.has_cl && r.content_length == 5);
	rw = httpsd_rewrite_req(big, sizeof big, "255.255.255.255", out, sizeof out);
	assert(rw > (int)sizeof big - 4 && rw <= (int)sizeof out);
	assert(memcmp(out + rw - 4, "\r\n\r\n", 4) == 0);
}

static void test_host_rebinding_guard(void)
{
	struct httpsd_req r;
	const char *ok = "GET / HTTP/1.1\r\nHost: 192.168.77.11:443\r\n\r\n";
	const char *dup = "GET / HTTP/1.1\r\nHost: 192.168.77.11\r\nHost: evil.example\r\n\r\n";

	assert(httpsd_parse_req(ok, strlen(ok), &r) > 0 && r.has_host && strcmp(r.host, "192.168.77.11:443") == 0);
	assert(httpsd_parse_req(dup, strlen(dup), &r) == -1);

	assert(httpsd_host_allowed("", "IPCAMERA1", NULL) == 1);
	assert(httpsd_host_allowed("192.168.77.11", "IPCAMERA1", NULL) == 1);
	assert(httpsd_host_allowed("192.168.77.11:443", "IPCAMERA1", NULL) == 1);
	assert(httpsd_host_allowed("localhost:443", "IPCAMERA1", NULL) == 1);
	assert(httpsd_host_allowed("ipcamera1", "IPCAMERA1", NULL) == 1);
	assert(httpsd_host_allowed("IPCAMERA1.local:443", "IPCAMERA1", NULL) == 1);
	assert(httpsd_host_allowed("cam.home.arpa", "IPCAMERA1", "cam.home.arpa,other.lan") == 1);
	assert(httpsd_host_allowed("evil.example", "IPCAMERA1", "cam.home.arpa") == 0);
	assert(httpsd_host_allowed("192.168.77.11:badport", "IPCAMERA1", NULL) == 0);
}

static void test_serial_encoding(void)
{
	unsigned char s[8];
	int b;

	for (b = 0; b < 256; b++) {
		memset(s, 0, sizeof s);
		s[0] = (unsigned char)b;
		httpsd_serial_fix(s);
		assert(!(s[0] & 0x80) && s[0] != 0 && httpsd_serial_minimal(s, sizeof s));
	}
	{
		const unsigned char bad[] = { 0x00, 0x12, 0x34 }, pad[] = { 0x00, 0x92 }, one[] = { 0x00 }, ok[] = { 0x52, 0x00 };
		assert(!httpsd_serial_minimal(bad, sizeof bad));
		assert(httpsd_serial_minimal(pad, sizeof pad));	/* 0x00 needed before a byte with bit 7 set */
		assert(httpsd_serial_minimal(one, sizeof one));
		assert(httpsd_serial_minimal(ok, sizeof ok));
	}
}

/* P36-01: the PEM bundle of a certificate import */
#define CRT "-----BEGIN CERTIFICATE-----\nMIIBAAAA\n-----END CERTIFICATE-----\n"
#define KEY "-----BEGIN PRIVATE KEY-----\nMIIBAAAA\n-----END PRIVATE KEY-----\n"

static int bundle(const char *s, struct httpsd_bundle *b)
{
	return httpsd_pem_bundle(s, strlen(s), b);
}

static void test_pem_bundle(void)
{
	struct httpsd_bundle b;
	char big[HTTPSD_BUNDLE_MAX + 64], six[HTTPSD_CHAIN_MAX * 64 + 200] = "";
	int i;

	assert(bundle(CRT KEY, &b) == HTTPSD_PEM_OK && b.ncerts == 1 && b.has_key);
	assert(b.cert_off[0] == 0 && b.cert_len[0] == strlen(CRT) - 1 && b.key_off == strlen(CRT) && b.key_len == strlen(KEY) - 1);
	assert(bundle(KEY CRT CRT, &b) == HTTPSD_PEM_OK && b.ncerts == 2);	/* the order is free; the leaf is the first certificate */
	assert(bundle("text\r\n" CRT "Bag Attributes\n" CRT KEY "-----BEGIN EC PARAMETERS-----\nBggq\n-----END EC PARAMETERS-----\n", &b)
	       == HTTPSD_PEM_OK && b.ncerts == 2);
	assert(bundle("-----BEGIN EC PRIVATE KEY-----\nAAAA\n-----END EC PRIVATE KEY-----\n" CRT, &b) == HTTPSD_PEM_OK);
	assert(bundle("-----BEGIN RSA PRIVATE KEY-----\nAAAA\n-----END RSA PRIVATE KEY-----\n" CRT, &b) == HTTPSD_PEM_OK);
	assert(httpsd_pem_bundle("", 0, &b) == HTTPSD_PEM_EMPTY);
	assert(bundle("hello, not a PEM\n", &b) == HTTPSD_PEM_EMPTY);
	assert(bundle(CRT, &b) == HTTPSD_PEM_NOKEY);
	assert(bundle(KEY, &b) == HTTPSD_PEM_NOCERT);
	assert(bundle(CRT KEY KEY, &b) == HTTPSD_PEM_TWOKEYS);
	assert(bundle(CRT "-----BEGIN ENCRYPTED PRIVATE KEY-----\nAAAA\n-----END ENCRYPTED PRIVATE KEY-----\n", &b) == HTTPSD_PEM_ENCRYPTED);
	assert(bundle(CRT "-----BEGIN RSA PRIVATE KEY-----\nProc-Type: 4,ENCRYPTED\nDEK-Info: AES-128-CBC,00\n\nAAAA\n-----END RSA PRIVATE KEY-----\n", &b)
	       == HTTPSD_PEM_ENCRYPTED);
	assert(bundle(CRT KEY "-----BEGIN X509 CRL-----\nAAAA\n-----END X509 CRL-----\n", &b) == HTTPSD_PEM_OTHER);
	assert(bundle(CRT "-----BEGIN CERTIFICATE-----\nAAAA\n", &b) == HTTPSD_PEM_BAD);	/* no END line */
	assert(bundle("-----BEGIN CERTIFICATE-----\nAAAA\n" CRT KEY, &b) == HTTPSD_PEM_BAD);	/* truncated, then another block */
	assert(bundle("-----BEGIN CERTIFICATE\nAAAA\n", &b) == HTTPSD_PEM_BAD);
	assert(bundle("-----BEGIN cert-----\nAAAA\n-----END cert-----\n", &b) == HTTPSD_PEM_BAD);
	for (i = 0; i < HTTPSD_CHAIN_MAX; i++) strcat(six, CRT);
	strcat(six, KEY);
	assert(bundle(six, &b) == HTTPSD_PEM_OK && b.ncerts == HTTPSD_CHAIN_MAX);	/* 5: the limit */
	strcat(six, CRT);
	assert(bundle(six, &b) == HTTPSD_PEM_CHAIN);					/* 6: refused */
	memset(big, 'A', sizeof big);
	assert(httpsd_pem_bundle(big, HTTPSD_BUNDLE_MAX + 1, &b) == HTTPSD_PEM_TOOBIG);
	assert(httpsd_pem_bundle(big, HTTPSD_BUNDLE_MAX, &b) == HTTPSD_PEM_EMPTY);
}

int main(void)
{
	test_pem_bundle();
	test_serial_encoding();
	test_req_parsing_and_smuggling();
	test_resp_rewriting();
	test_acl_and_lockout_and_san();
	test_lockout_no_eviction();
	test_lockout_overflow_renewal_and_keepalive();
	test_chunked_request_refused();
	test_header_deadline_and_share();
	test_full_table_reclaim();
	test_forwarded_spellings_stripped();
	test_body_deadline_and_buffers();
	test_host_rebinding_guard();
	printf("httpsd_test: all checks passed\n");
	return 0;
}
