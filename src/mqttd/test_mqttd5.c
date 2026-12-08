/* Host test of the MQTT 3.1.1 / 5 encoding and decoding of tc100-mqttd (mqttd.c is included, its main renamed):
 * CONNECT / SUBSCRIBE / PUBLISH bytes at both levels, the waiting publishes encoded after the CONNACK, the variable
 * byte integers, every MQTT 5 property type, every cut of a property block and of a PUBLISH (each copy is malloc'd at
 * its exact size, so AddressSanitizer sees any read past the end), CONNACK / PUBLISH / SUBACK / DISCONNECT / AUTH
 * from the broker, and the auto fallback decisions. Run by tests/test_mqttd.py:
 *   cc -O1 -g -fsanitize=address,undefined -Wall -Wextra -std=gnu11 -o t src/mqttd/test_mqttd5.c && ./t DIR */
#define main mqttd_main
#include "mqttd.c"
#undef main

static int fails;
#define CHECK(c) do { if (!(c)) { printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #c); fails++; } } while (0)

static char g_dir[300], g_stpath[340];

static unsigned char *exact(const void *p, size_t n)	/* a copy with nothing readable after it */
{
	unsigned char *c = malloc(n ? n : 1);

	if (!c) abort();
	memcpy(c, p, n);
	return c;
}

static int pkt(int state, int type, int flags, const void *p, size_t n)
{
	unsigned char *c = exact(p, n);
	int r;

	g_state = state;
	r = on_packet(type, flags, c, n);
	free(c);
	return r;
}

static void reset(void)
{
	for (int i = 0; i < g_qn; i++) job_free(&g_q[i]);
	g_qn = 0;
	bfree(&g_in); bfree(&g_out); bfree(&g_pend);
	g_started = 1;		/* no discovery, no startup job */
	g_pmode = 0; g_lvl = g_lvl0 = 5; g_lvl_known = 0; g_switched = 0; g_noretain = 0; g_srv_maxpkt = 0;
	g_ping_ms = 30000; g_sub_warned = 0; g_hint_lvl = 0; g_noretain_next = 0; g_tentative = 0; g_guessed = 0;
	g_big_drops = 0;
}

static int out_is(const char *s, size_t n)
{
	int ok = g_out.len == n && !memcmp(g_out.p, s, n);

	if (!ok) {
		printf("got %zu bytes:", g_out.len);
		for (size_t i = 0; i < g_out.len; i++) printf(" %02x", g_out.p[i]);
		printf("\n");
	}
	g_out.len = 0;
	return ok;
}
#define OUT_IS(lit) out_is(lit, sizeof lit - 1)

static int status_is(const char *s)
{
	char b[64] = "";
	FILE *f = fopen(g_stpath, "r");

	if (!f) return 0;
	if (!fgets(b, sizeof b, f)) b[0] = 0;
	fclose(f);
	return strstr(b, s) != NULL;
}

static void test_encoding(void)
{
	reset();
	snprintf(C.cid, sizeof C.cid, "cam");
	snprintf(C.root, sizeof C.root, "r");
	C.user[0] = C.pass[0] = 0;
	pkt_connect(&g_out);	/* MQTT 5: properties = Maximum Packet Size 4099, empty Will properties */
	CHECK(OUT_IS("\x10\x33" "\x00\x04" "MQTT" "\x05\x26\x00\x3c" "\x05\x27\x00\x00\x10\x03" "\x00\x07" "cam-sub" "\x00"
		     "\x00\x0e" "r/availability" "\x00\x07" "offline"));
	g_lvl = 4;
	snprintf(C.user, sizeof C.user, "u");
	snprintf(C.pass, sizeof C.pass, "p");
	pkt_connect(&g_out);
	CHECK(OUT_IS("\x10\x32" "\x00\x04" "MQTT" "\x04\xe6\x00\x3c" "\x00\x07" "cam-sub" "\x00\x0e" "r/availability"
		     "\x00\x07" "offline" "\x00\x01" "u" "\x00\x01" "p"));
	C.user[0] = C.pass[0] = 0;
	g_noretain = 1;	/* never applied at 3.1.1 */
	pkt_connect(&g_out);
	CHECK(g_out.len > 9 && g_out.p[9] == 0x26);
	g_out.len = 0;
	CHECK(pkt_publish(&g_out, 1, "t", "ab", 2, MAX_OUT) == 0 && g_out.p[0] == 0x31);
	g_out.len = 0;
	g_lvl = 5;	/* an MQTT 5 broker without retained messages: no retained Will */
	pkt_connect(&g_out);
	CHECK(g_out.len > 9 && g_out.p[9] == 0x06);
	g_out.len = 0;
	g_noretain = 0;
	g_lvl = 4;

	pkt_subscribe(&g_out, "r/c");
	CHECK(OUT_IS("\x82\x08\x00\x01" "\x00\x03" "r/c" "\x00"));
	g_lvl = 5;
	pkt_subscribe(&g_out, "r/c");	/* properties none; options No Local + Retain Handling 2 */
	CHECK(OUT_IS("\x82\x09\x00\x01\x00" "\x00\x03" "r/c" "\x24"));

	CHECK(pkt_publish(&g_out, 1, "t", "ab", 2, MAX_OUT) == 0);
	CHECK(OUT_IS("\x31\x06\x00\x01" "t" "\x00" "ab"));
	g_lvl = 4;
	CHECK(pkt_publish(&g_out, 1, "t", "ab", 2, MAX_OUT) == 0);
	CHECK(OUT_IS("\x31\x05\x00\x01" "t" "ab"));
	g_lvl = 5;
	g_noretain = 1;
	CHECK(pkt_publish(&g_out, 1, "t", "ab", 2, MAX_OUT) == 0);
	CHECK(OUT_IS("\x30\x06\x00\x01" "t" "\x00" "ab"));
	g_noretain = 0;
	g_srv_maxpkt = 7;	/* the packet takes 8 bytes */
	CHECK(pkt_publish(&g_out, 0, "t", "ab", 2, MAX_OUT) == -2 && g_out.len == 0);
	g_srv_maxpkt = 8;
	CHECK(pkt_publish(&g_out, 0, "t", "ab", 2, MAX_OUT) == 0 && g_out.len == 8);
	g_out.len = 0;
	g_state = UP;	/* over the limit: the first one logged, the others only counted, the count reset per connection */
	g_srv_maxpkt = 7;
	send_publish(0, "t", "ab", 2); send_publish(0, "t", "ab", 2); send_publish(0, "t", "abc", 3);
	CHECK(g_big_drops == 3 && g_out.len == 0);
	conn_close();
	CHECK(g_big_drops == 0);
	g_srv_maxpkt = 0;

	/* kept while disconnected (level unknown), encoded at the level of the connection that comes */
	g_state = DISC;
	g_lvl = 4;
	send_publish(1, "t", "ab", 2);
	send_publish(0, "u", "", 0);
	CHECK(g_out.len == 0 && g_pend.len == 7 + 1 + 2 + 7 + 1);
	g_lvl = 5;
	pend_flush();
	CHECK(OUT_IS("\x31\x06\x00\x01" "t" "\x00" "ab" "\x30\x04\x00\x01" "u" "\x00"));
	CHECK(g_pend.len == 0);
}

static void test_varint_and_properties(void)
{
	static const struct { const char *s; size_t n, v, used; } vi[] = {
		{ "\x00", 1, 0, 1 }, { "\x7f", 1, 127, 1 }, { "\x80\x01", 2, 128, 2 }, { "\xff\x7f", 2, 16383, 2 },
		{ "\xff\xff\xff\x7f", 4, 268435455, 4 },
		{ "\x80\x80\x80\x80\x01", 5, 0, 0 },	/* a fifth byte: refused */
		{ "\x80", 1, 0, 0 }, { "\x80\x80\x80", 3, 0, 0 }, { "", 0, 0, 0 },	/* cut */
	};
	/* every property type, one of each */
	static const struct { const char *s; size_t n; } pr[] = {
		{ "\x01\x00", 2 }, { "\x02\x00\x00\x00\x01", 5 }, { "\x03\x00\x01" "a", 4 }, { "\x08\x00\x00", 3 },
		{ "\x09\x00\x01" "x", 4 }, { "\x0b\x80\x01", 3 }, { "\x11\x00\x00\x00\x00", 5 }, { "\x12\x00\x00", 3 },
		{ "\x13\x00\x05", 3 }, { "\x15\x00\x00", 3 }, { "\x16\x00\x00", 3 }, { "\x17\x01", 2 },
		{ "\x18\x00\x00\x00\x00", 5 }, { "\x19\x00", 2 }, { "\x1a\x00\x00", 3 }, { "\x1c\x00\x00", 3 },
		{ "\x1f\x00\x03" "h\x01i", 6 }, { "\x21\x00\x01", 3 }, { "\x22\x00\x00", 3 }, { "\x23\x00\x01", 3 },
		{ "\x24\x00", 2 }, { "\x25\x00", 2 }, { "\x26\x00\x01" "k" "\x00\x01" "v", 7 },
		{ "\x27\x00\x00\x10\x03", 5 }, { "\x28\x01", 2 }, { "\x29\x01", 2 }, { "\x2a\x01", 2 },
	};
	static const char *const bad[] = { "\x00", "\x05\x00", "\x2b\x00", "\x0b\x80\x80\x80\x80\x01", "\x26\x00\x01" "k" "\x00\x05" "v",
					   "\x1f\x00\x09" "abc", "\x27\x00\x00", "\x13\x00" };
	static const size_t badn[] = { 1, 2, 2, 6, 7, 6, 3, 2 };
	unsigned char blob[256];
	size_t bn = 0, bound[64], nb = 0;
	struct props o;

	for (size_t i = 0; i < sizeof vi / sizeof vi[0]; i++) {
		unsigned char *c = exact(vi[i].s, vi[i].n);
		size_t v = 12345, k = get_varint(c, vi[i].n, &v);

		CHECK(k == vi[i].used);
		if (k) CHECK(v == vi[i].v);
		free(c);
	}
	bound[nb++] = 0;
	for (size_t i = 0; i < sizeof pr / sizeof pr[0]; i++) {
		memcpy(blob + bn, pr[i].s, pr[i].n);
		bn += pr[i].n;
		bound[nb++] = bn;
	}
	{
		unsigned char *c = exact(blob, bn);

		CHECK(props_parse(c, bn, &o) == 0);
		CHECK(o.keep == 5 && o.alias == 1 && o.retain_av == 0 && o.maxpkt == 0x1003 && !strcmp(o.reason, "h?i"));
		free(c);
	}
	for (size_t n = 0; n < bn; n++) {	/* every cut: accepted exactly at a property boundary, never read past n */
		unsigned char *c = exact(blob, n);
		int at = 0;

		for (size_t j = 0; j < nb; j++) at |= bound[j] == n;
		CHECK(props_parse(c, n, &o) == (at ? 0 : -1));
		free(c);
	}
	for (size_t i = 0; i < sizeof bad / sizeof bad[0]; i++) {
		unsigned char *c = exact(bad[i], badn[i]);

		CHECK(props_parse(c, badn[i], &o) == -1);
		free(c);
	}
	{	/* the block length against what is left */
		unsigned char *c = exact("\x05\x01\x00", 3);

		CHECK(props_block(c, 3, &o) == 0);
		free(c);
		c = exact("\x02\x01\x00", 3);
		CHECK(props_block(c, 3, &o) == 3);
		free(c);
		c = exact("\x80\x80\x80\x80\x01", 5);
		CHECK(props_block(c, 5, &o) == 0);
		free(c);
		c = exact("\x80", 1);
		CHECK(props_block(c, 1, &o) == 0);
		free(c);
	}
}

static void test_connack(void)
{
	/* accepted, Server Keep Alive 4 s and Maximum Packet Size 256 kept */
	reset();
	CHECK(pkt(CONNACKWAIT, 2, 0, "\x00\x00\x08\x13\x00\x04\x27\x00\x00\x01\x00", 11) == PK_OK);
	CHECK(g_state == UP && g_srv_maxpkt == 256 && g_ping_ms == 2000 && g_lvl_known && g_hint_lvl == 5);
	CHECK(status_is(" ok"));
	reset();	/* malformed: reserved flag, property length too long / too short, cut */
	CHECK(pkt(CONNACKWAIT, 2, 0, "\x02\x00\x00", 3) == PK_DROP);
	CHECK(pkt(CONNACKWAIT, 2, 0, "\x00\x00\x01", 3) == PK_DROP);
	CHECK(pkt(CONNACKWAIT, 2, 0, "\x00\x00\x00\x00", 4) == PK_DROP);
	CHECK(pkt(CONNACKWAIT, 2, 0, "\x00\x00\x80", 3) == PK_DROP);
	CHECK(pkt(CONNACKWAIT, 2, 0, "\x00", 1) == PK_DROP);
	CHECK(pkt(CONNACKWAIT, 3, 0, "\x00\x00", 2) == PK_DROP);	/* anything but a CONNACK first */
	CHECK(g_state == CONNACKWAIT);
	/* login refused at MQTT 5: reported in decimal, the level stays */
	reset();
	CHECK(pkt(CONNACKWAIT, 2, 0, "\x00\x86\x00", 3) == PK_REFUSED);
	CHECK(status_is(" fail 134") && g_lvl == 5 && g_lvl_known);
	CHECK(pkt(CONNACKWAIT, 2, 0, "\x00\x87\x06\x1f\x00\x03" "no!", 9) == PK_REFUSED);
	CHECK(status_is(" fail 135") && g_lvl == 5);
	/* auto: a 3.1.1 broker (CONNACK code 1) -> 3.1.1 at once; refused again -> no second switch in the round */
	reset();
	CHECK(pkt(CONNACKWAIT, 2, 0, "\x00\x01", 2) == PK_NOW && g_lvl == 4 && g_switched);
	CHECK(pkt(CONNACKWAIT, 2, 0, "\x00\x01", 2) == PK_REFUSED && status_is(" fail 1"));
	reset();	/* a 3.1.1 broker refusing the login: one switch, then the level is known */
	CHECK(pkt(CONNACKWAIT, 2, 0, "\x00\x01", 2) == PK_NOW && g_lvl == 4);
	CHECK(pkt(CONNACKWAIT, 2, 0, "\x00\x04", 2) == PK_REFUSED && status_is(" fail 4") && g_lvl_known && g_lvl == 4);
	reset();	/* a 3.1.1 CONNACK 0 to an MQTT 5 CONNECT: that broker parsed it as 3.1.1, switch */
	CHECK(pkt(CONNACKWAIT, 2, 0, "\x00\x00", 2) == PK_NOW && g_lvl == 4 && g_state == CONNACKWAIT);
	reset();	/* MQTT 5 reason 0x84 at MQTT 5: 3.1.1 */
	CHECK(pkt(CONNACKWAIT, 2, 0, "\x00\x84\x00", 3) == PK_NOW && g_lvl == 4);
	reset();	/* a 3.1.1 hint, an MQTT 5-only broker answering 0x84 in MQTT 5 format: MQTT 5 */
	g_lvl = g_lvl0 = 4;
	CHECK(pkt(CONNACKWAIT, 2, 0, "\x00\x84\x00", 3) == PK_NOW && g_lvl == 5);
	reset();	/* forced levels never switch */
	g_pmode = 5;
	CHECK(pkt(CONNACKWAIT, 2, 0, "\x00\x01", 2) == PK_REFUSED && g_lvl == 5 && status_is(" fail 1"));
	reset();
	g_pmode = g_lvl = g_lvl0 = 4;
	CHECK(pkt(CONNACKWAIT, 2, 0, "\x00\x84\x00", 3) == PK_REFUSED && g_lvl == 4 && status_is(" fail 132"));
	CHECK(pkt(CONNACKWAIT, 2, 0, "\x00\x00", 2) == PK_OK && g_state == UP && g_hint_lvl == 0);	/* forced: no hint */
	reset();	/* Retain not supported: once again without a retained Will, then a plain refusal */
	CHECK(pkt(CONNACKWAIT, 2, 0, "\x00\x9a\x00", 3) == PK_NOW && g_noretain_next && !g_noretain && g_lvl == 5);
	conn_limits_reset();	/* the retry: this connection only */
	CHECK(g_noretain && !g_noretain_next);
	CHECK(pkt(CONNACKWAIT, 2, 0, "\x00\x9a\x00", 3) == PK_REFUSED);
	conn_limits_reset();	/* the next connection has RETAIN again */
	CHECK(!g_noretain);
	g_noretain_next = 1;	/* never at 3.1.1 */
	g_lvl = 4;
	conn_limits_reset();
	CHECK(!g_noretain);
	reset();	/* Retain Available 0 in an accepting CONNACK */
	CHECK(pkt(CONNACKWAIT, 2, 0, "\x00\x00\x02\x25\x00", 5) == PK_OK && g_noretain);
	conn_limits_reset();
	CHECK(!g_noretain);
	/* a guess (close / silence at MQTT 5): 3.1.1 for that connection only, no hint, until it worked 3 times */
	reset();
	for (int i = 1; i <= 3; i++) {
		g_lvl = 5; g_switched = 0;
		CHECK(proto_guess("x") && g_lvl == 4 && g_tentative);
		CHECK(pkt(CONNACKWAIT, 2, 0, "\x00\x00", 2) == PK_OK && g_guessed == i);
		CHECK(g_lvl_known == (i == 3) && g_hint_lvl == (i == 3 ? 4 : 0));
	}
	g_lvl = 5; g_switched = 0;
	CHECK(!proto_guess("x") && g_lvl == 5);	/* bounded */
	reset();
	g_lvl = 4;
	CHECK(!proto_guess("x"));	/* only from MQTT 5 */
	reset();
	g_pmode = 5;
	CHECK(!proto_guess("x"));	/* never when forced */
}

static void test_up(void)
{
	unsigned char good[32];
	size_t gn;

	reset();
	g_lvl_known = 1;
	CHECK(pkt(UP, 3, 0, "\x00\x01" "t" "\x00" "hi", 6) == PK_OK && g_qn == 1 && !strcmp(g_q[0].a, "hi"));
	reset();
	CHECK(pkt(UP, 3, 0, "\x00\x01" "t" "\x05\x01", 5) == PK_DROP && g_qn == 0);	/* properties past the end */
	CHECK(pkt(UP, 3, 0, "\x00\x01" "t" "\x03\x23\x00\x01" "x", 8) == PK_DROP && g_qn == 0);	/* topic alias */
	CHECK(pkt(UP, 3, 0, "\x00\x01" "t" "\x80\x80\x80\x80\x01" "x", 9) == PK_DROP);	/* five-byte property length */
	CHECK(pkt(UP, 3, 1, "\x00\x01" "t" "\x00" "hi", 6) == PK_OK && g_qn == 0);	/* retained: never run */
	CHECK(pkt(UP, 3, 2, "\x00\x01" "t" "\x00\x00\x01" "hi", 8) == PK_DROP);	/* QoS 1 was never asked */
	/* a valid PUBLISH with properties: content type + user property "k" -> "" ; payload "hi" */
	memcpy(good, "\x00\x03" "c/x", 5);
	gn = 5;
	memcpy(good + gn, "\x0a\x03\x00\x01" "j" "\x26\x00\x01" "k" "\x00\x00", 11);
	gn += 11;
	memcpy(good + gn, "hi", 2);
	gn += 2;
	CHECK(pkt(UP, 3, 0, good, gn) == PK_OK && g_qn == 1 && !strcmp(g_q[0].a, "hi"));
	for (size_t n = 0; n < gn; n++) { reset(); (void)pkt(UP, 3, 0, good, n); }	/* every cut: no overread */
	reset();
	g_lvl = 4;	/* 3.1.1: no property block */
	CHECK(pkt(UP, 3, 0, "\x00\x01" "t" "hi", 5) == PK_OK && !strcmp(g_q[0].a, "hi"));
	reset();
	/* SUBACK */
	CHECK(pkt(UP, 9, 0, "\x00\x01\x00\x00", 4) == PK_OK && !g_sub_warned);
	CHECK(pkt(UP, 9, 0, "\x00\x01\x00\x87", 4) == PK_OK && g_sub_warned && g_qn == 1);
	CHECK(pkt(UP, 9, 0, "\x00\x01\x00\x87", 4) == PK_OK && g_qn == 1);	/* logged once */
	CHECK(pkt(UP, 9, 0, "\x00\x01\x05", 3) == PK_DROP);
	CHECK(pkt(UP, 9, 0, "\x00\x01", 2) == PK_DROP);
	CHECK(pkt(UP, 9, 0, "\x00\x01\x00\x00", 4) == PK_OK && !g_sub_warned);
	/* DISCONNECT from the broker, AUTH */
	CHECK(pkt(UP, 14, 0, "", 0) == PK_SRVDISC);
	CHECK(pkt(UP, 14, 0, "\x8e", 1) == PK_SRVDISC);
	CHECK(pkt(UP, 14, 0, "\x9c\x05\x1f", 3) == PK_SRVDISC);	/* bad properties: still a disconnect */
	CHECK(pkt(UP, 14, 0, "\x9d\x06\x1f\x00\x03" "a%b", 8) == PK_SRVDISC);
	CHECK(pkt(UP, 15, 0, "\x18\x00", 2) == PK_DROP);
	CHECK(pkt(UP, 13, 0, "", 0) == PK_OK);
	/* fixed header: five-byte remaining length, over MAX_FRAME */
	reset();
	g_state = UP;
	bput(&g_in, "\x30\x80\x80\x80\x80\x01", 6, 64);
	CHECK(parse_in() == PK_DROP);
	bfree(&g_in);
	bput(&g_in, "\x30\x81\x20", 3, 64);	/* 4097 */
	CHECK(parse_in() == PK_DROP);
	bfree(&g_in);
	bput(&g_in, "\x30\x80", 2, 64);	/* cut: wait for more */
	CHECK(parse_in() == 0);
	bfree(&g_in);
	reset();
}

int main(int argc, char **argv)
{
	snprintf(g_dir, sizeof g_dir, "%s", argc > 1 ? argv[1] : "/tmp");
	snprintf(g_stpath, sizeof g_stpath, "%s/status", g_dir);
	g_status = g_stpath;
	g_log = "/dev/null";
	{
		static char h[340];

		snprintf(h, sizeof h, "%s/hint", g_dir);
		g_hint = h;
	}
	snprintf(C.cmd, sizeof C.cmd, "c/x");
	snprintf(C.host, sizeof C.host, "127.0.0.1");
	C.ping_s = 30; C.bo_init = 1; C.bo_max = 2; C.bo_mul = 2; C.health_s = 300;
	test_encoding();
	test_varint_and_properties();
	test_connack();
	test_up();
	if (fails) { printf("test_mqttd5: %d failure(s)\n", fails); return 1; }
	printf("test_mqttd5: all ok\n");
	return 0;
}
