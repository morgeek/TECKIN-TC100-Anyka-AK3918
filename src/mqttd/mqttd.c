/* tc100-mqttd: the MQTT side of the camera in one small process (replaces the four shell processes of
 * scripts/mqtt-bridge.sh run, which forged packets into nc).
 *
 * What it does (MQTT 5 or 3.1.1 over plain TCP, QoS 0, one connection, one poll loop):
 *   - MQTT_PROTOCOL (print-config, mqtt.conf): "auto" (default) sends an MQTT 5 CONNECT and, when the broker answers
 *     that it speaks only 3.1.1 (3.1.1 CONNACK with code 1, or any 3.1.1-style CONNACK, MQTT 5 reason 0x84), tries
 *     3.1.1 at once; the level that worked is kept for this process and in a hint file (-V, /tmp: a restart starts
 *     with it, a reboot probes MQTT 5 again). A close or no CONNACK in time at MQTT 5 is only a guess (proto_guess):
 *     3.1.1 for that one connection, MQTT 5 first again at the next, 3.1.1 remembered after 3 such connections. "5" and "3.1.1" force one level. A refused
 *     login (3.1.1 codes 4/5, MQTT 5 reasons 134/135) never switches the level: it is reported and retried with the
 *     backoff, as before. MQTT 5 details: the CONNECT announces Maximum Packet Size = what parse_in accepts (the
 *     broker drops bigger messages instead of sending them) and no Topic Alias Maximum (a topic alias received is a
 *     protocol error); the subscription asks No Local and Retain Handling 2 (the broker does not replay a retained
 *     command at each connection: same outcome as the RETAIN check below in 3.1.1); the CONNACK's Server Keep Alive,
 *     Maximum Packet Size and Retain Available are honoured; a DISCONNECT from the broker is logged with its reason and
 *     followed by a reconnection with a growing delay; AUTH (enhanced authentication) is not supported. Every property
 *     block is walked with its length checked against the packet (props_parse);
 *   - CONNECT as "<client id>-sub" with a retained Will "<root>/availability" = offline, publishes "online" and
 *     subscribes the command topic; reconnects with the backoff / circuit breaker of config/mqtt.conf;
 *   - every payload it receives on the command topic is handed to `mqtt-bridge.sh command <payload> mqtt`
 *     (the one place that knows the commands: same handlers as the web UI), as an argument, never through a shell
 *     string, with a time limit;
 *   - the discovery payloads, the health JSON, the integration manifest and the results of the commands are still
 *     produced by mqtt-bridge.sh (one implementation, byte for byte the same topics and payloads). That script runs
 *     with MQTT_SINK=1 and writes what it would have sent to file descriptor 3 as records
 *         P<retain><topic> NUL <payload> NUL        (publish this)
 *         F<retain><topic> NUL <file>    NUL        (publish the content of this file, e.g. the snapshot)
 *     which this program publishes over its own connection. It runs only when there is something to do (once after
 *     connecting, every MQTT_HEALTH_INTERVAL_SECONDS, once per command), one job at a time.
 *   - MQTT_DISCOVERY_IMPL=c (config/mqtt.conf, on by default): the Home Assistant discovery topics are built here
 *     (discovery_publish, byte for byte what publish_homeassistant_discovery of the script gives) and the startup job
 *     is run as `startup nodisc`; with `sh` (the default) the script does it as before;
 *   - `mqtt-bridge.sh publish ...` called by the other scripts (motion, sound, tamper...) writes the same records to
 *     the FIFO this program reads (a record is below PIPE_BUF: atomic), instead of opening a connection of its own;
 *   - the live status read by the web UI is /tmp/mqtt_last_pub.status: "<time> ok", "<time> fail", or
 *     "<time> fail <CONNACK code>" when the broker refuses the connection (3.1.1 return code 1-5, or MQTT 5 reason
 *     code in decimal, e.g. 134 bad user name or password, 135 not authorized).
 *
 * usage: tc100-mqttd [-s SCRIPT] [-l LOG] [-t STATUS] [-f FIFO] [-p PIDFILE] [-V HINT] [-D FILE]
 * -D FILE (tests): write the discovery records of the C implementation to FILE and exit, no connection.
 * The connection settings come from `SCRIPT print-config` (KEY=VALUE lines, defaults and auto-detection already
 * applied by load_config): this program never reads mqtt.conf itself and never logs the password.
 *
 * Built like src/tc100rtsp: glibc cross compiler, linked to run under the uClibc loader of the camera (Makefile).
 * Only plain, old libc calls on purpose (no stat, no time64, no C2x redirects). Host build for the tests:
 *   cc -O1 -Wall -Wextra -o tc100-mqttd mqttd.c
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <arpa/inet.h>
#include <netdb.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <poll.h>
#include <signal.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

#define KEEPALIVE 60		/* announced in CONNECT; PINGREQ every MQTT_KEEPALIVE_PING_SECONDS (30) */
#define CONNECT_TIMEOUT_MS 10000
#define PONG_TIMEOUT_MS 20000	/* no answer to a PINGREQ: the link is dead */
#define MAX_FRAME 4096		/* incoming packet limit, as the shell decoder had */
#define MAX_OUT (2 << 20)	/* bytes waiting for a slow broker */
#define MAX_PEND (128 << 10)	/* publishes made while there is no connection (sent after the next CONNACK) */
#define MAX_REC (1 << 20)	/* one record of a job (the manifest, a snapshot) */
#define MAX_QUEUE 16
#define LOG_MAX 65536		/* the log lives in RAM: keep the last 100 lines past this size */
#define LOG_KEEP 100

static const char *g_script = "/mnt/scripts/mqtt-bridge.sh";
static const char *g_log = "/tmp/log/mqtt-bridge.log";
static const char *g_status = "/tmp/mqtt_last_pub.status";
static const char *g_fifo = "/tmp/mqtt-bridge.pub";
static const char *g_pidfile = "/var/run/tc100-mqttd.pid";
static const char *g_hint = "/tmp/tc100-mqttd.proto";	/* the protocol level that worked last ("5" or "3.1.1") */
static const char *g_dump;

static struct {
	char host[128], port[8], user[128], pass[128], cid[140], root[160], cmd[256], proto[8];
	char dprefix[128], node[140], devname[256], sw[64];	/* discovery (print-config HA_*) */
	int disc_c, ha_on, ha_camera, ha_isp, ha_noadmin;
	int enable, health_s, ping_s, bo_init, bo_max, bo_mul, cb_thresh, cb_cool;
} C;

struct buf { unsigned char *p; size_t len, cap; };

enum { DISC, CONNECTING, CONNACKWAIT, UP };
enum { J_STARTUP, J_HEALTH, J_COMMAND, J_LOGEVENT };

struct job { int kind; char *a, *b; };

static int g_state = DISC, g_sock = -1, g_fifofd = -1, g_sigpipe[2] = { -1, -1 };
static struct buf g_in, g_out, g_pend, g_fin, g_cin;
static long long g_deadline, g_next_try, g_next_ping, g_next_health, g_pong_due, g_last_ok_write;
static int g_failures, g_backoff, g_started;
static volatile sig_atomic_t g_stop, g_chld;
static struct job g_q[MAX_QUEUE];
static int g_qn;
static pid_t g_child;
static int g_cpipe = -1;
static long long g_child_deadline;
static int g_pend_warned;

/* protocol level: 4 = MQTT 3.1.1, 5 = MQTT 5 */
static int g_pmode;		/* MQTT_PROTOCOL: 0 = auto, 4 or 5 = forced */
static int g_lvl = 5;		/* level of the current / next CONNECT */
static int g_lvl0 = 5;		/* where a round of attempts starts: the forced level, else the hint, else 5 */
static int g_lvl_known;		/* a CONNACK of this process came at g_lvl: the broker speaks it */
static int g_switched;		/* auto: the other level was already tried at once in this round */
static int g_hint_lvl;		/* content of the hint file (0 = none) */
static int g_noretain;		/* this MQTT 5 connection: no RETAIN (Retain Available 0, or the retry after CONNACK 0x9A) */
static int g_noretain_next;	/* CONNACK 0x9A: the next CONNECT (MQTT 5 only) goes without a retained Will */
static int g_tentative;		/* auto: 3.1.1 was chosen from a close / silence, not from an answer of the broker */
static int g_guessed;		/* connections that worked at 3.1.1 after such a guess (MQTT 5 is tried again, 3 times) */
static int g_big_drops;		/* publishes over the broker's Maximum Packet Size on this connection */
static unsigned long g_srv_maxpkt;	/* MQTT 5 CONNACK Maximum Packet Size, 0 = none */
static long long g_ping_ms = 30000;	/* PINGREQ period (MQTT_KEEPALIVE_PING_SECONDS, or half the Server Keep Alive) */
static long long g_up_since;
static int g_srv_disc;		/* server DISCONNECTs in a row: the delay before the next attempt grows */
static int g_sub_warned;

static long long now_ms(void)
{
	struct timespec t;

	clock_gettime(CLOCK_MONOTONIC, &t);
	return (long long)t.tv_sec * 1000 + t.tv_nsec / 1000000;
}

/* ---- log (same file and "<epoch> text" lines as log_msg of the shell bridge) ---- */

static void log_rotate(const char *path)
{
	char t2[300], *tmp = malloc(LOG_MAX + 1024);
	int f = open(path, O_RDONLY);
	long n, k = 0;
	char *s, *e;
	int lines = 0;
	off_t sz;

	if (f < 0 || !tmp) { if (f >= 0) close(f); free(tmp); return; }
	sz = lseek(f, 0, SEEK_END);
	lseek(f, sz > LOG_MAX + 1023 ? sz - (LOG_MAX + 1023) : 0, SEEK_SET);
	while (k < LOG_MAX + 1023 && (n = read(f, tmp + k, LOG_MAX + 1023 - k)) > 0) k += n;
	close(f);
	e = tmp + k;
	for (s = e; s > tmp; s--)	/* start of the last LOG_KEEP lines */
		if (s[-1] == '\n' && s != e && ++lines == LOG_KEEP) break;
	snprintf(t2, sizeof t2, "%s.tmp", path);
	f = open(t2, O_WRONLY | O_CREAT | O_TRUNC | O_NOFOLLOW, 0644);
	if (f >= 0) {
		if (write(f, s, e - s) == e - s) { close(f); rename(t2, path); } else { close(f); unlink(t2); }
	}
	free(tmp);
}

static void logf_(const char *fmt, ...)
{
	char line[400];
	va_list ap;
	int n, f;
	off_t sz;

	n = snprintf(line, sizeof line, "%ld ", (long)time(NULL));
	va_start(ap, fmt);
	n += vsnprintf(line + n, sizeof line - n - 1, fmt, ap);
	va_end(ap);
	if (n > (int)sizeof line - 2) n = sizeof line - 2;
	line[n++] = '\n';
	f = open(g_log, O_WRONLY | O_APPEND | O_CREAT | O_NOFOLLOW, 0644);
	if (f < 0) return;
	sz = lseek(f, 0, SEEK_END);
	if (write(f, line, n) < 0) { /* RAM log: nothing to do */ }
	close(f);
	if (sz > LOG_MAX) log_rotate(g_log);
}

/* ---- the status file of the web UI ---- */

static void status(int ok, int code, int throttle)
{
	char s[64];
	int n, f;
	long long t = now_ms();

	if (throttle && t - g_last_ok_write < 1000) return;	/* one write per second is plenty */
	g_last_ok_write = t;
	if (ok) n = snprintf(s, sizeof s, "%ld ok\n", (long)time(NULL));
	else if (code > 0) n = snprintf(s, sizeof s, "%ld fail %d\n", (long)time(NULL), code);
	else n = snprintf(s, sizeof s, "%ld fail\n", (long)time(NULL));
	f = open(g_status, O_WRONLY | O_CREAT | O_TRUNC | O_NOFOLLOW, 0644);
	if (f < 0) return;
	if (write(f, s, n) < 0) { /* nothing to do */ }
	close(f);
}

/* ---- growing buffers ---- */

static int bput(struct buf *b, const void *d, size_t n, size_t max)
{
	if (b->len + n > max) return -1;
	if (b->len + n > b->cap) {
		size_t c = b->cap ? b->cap : 512;
		unsigned char *p;

		while (c < b->len + n) c *= 2;
		p = realloc(b->p, c);
		if (!p) return -1;
		b->p = p;
		b->cap = c;
	}
	memcpy(b->p + b->len, d, n);
	b->len += n;
	return 0;
}

static void bdrop(struct buf *b, size_t n)
{
	if (n >= b->len) { b->len = 0; return; }
	memmove(b->p, b->p + n, b->len - n);
	b->len -= n;
}

static void bfree(struct buf *b)	/* give the memory back: these buffers are empty most of the time */
{
	free(b->p);
	b->p = NULL;
	b->len = b->cap = 0;
}

/* ---- MQTT 3.1.1 / 5 packets ---- */

static const char *lvl_name(int l) { return l == 5 ? "5" : "3.1.1"; }

/* variable byte integer at p[0..n): at most 4 bytes; returns the bytes it takes, 0 when it is cut or longer */
static size_t get_varint(const unsigned char *p, size_t n, size_t *v)
{
	size_t i = 0, mult = 1, r = 0;

	for (;;) {
		if (i >= n || i >= 4) return 0;
		r += (p[i] & 127) * mult;
		mult *= 128;
		if (!(p[i++] & 128)) break;
	}
	*v = r;
	return i;
}

/* what the camera keeps of the MQTT 5 properties of a packet from the broker */
struct props { unsigned long maxpkt; int keep, alias, retain_av; char reason[72]; };

/* walks the n bytes of properties at p (n already checked against the packet): -1 on an unknown identifier or a
 * property that overruns, else 0. The broker controls every byte: nothing is read past p + n. */
static int props_parse(const unsigned char *p, size_t n, struct props *o)
{
	size_t i = 0;

	memset(o, 0, sizeof *o);
	o->keep = -1;
	o->retain_av = 1;
	while (i < n) {
		unsigned id = p[i++];
		size_t len, v;

		switch (id) {
		case 0x01: case 0x17: case 0x19: case 0x24: case 0x25: case 0x28: case 0x29: case 0x2A:	/* byte */
			len = 1; break;
		case 0x13: case 0x21: case 0x22: case 0x23:	/* two-byte integer */
			len = 2; break;
		case 0x02: case 0x11: case 0x18: case 0x27:	/* four-byte integer */
			len = 4; break;
		case 0x0B:	/* Subscription Identifier: variable byte integer */
			len = get_varint(p + i, n - i, &v);
			if (!len) return -1;
			break;
		case 0x03: case 0x08: case 0x09: case 0x12: case 0x15: case 0x16: case 0x1A: case 0x1C: case 0x1F:	/* string, binary */
			if (n - i < 2) return -1;
			len = 2 + ((size_t)p[i] << 8 | p[i + 1]);
			break;
		case 0x26:	/* User Property: string pair */
			if (n - i < 2) return -1;
			len = 2 + ((size_t)p[i] << 8 | p[i + 1]);
			if (n - i < len + 2) return -1;
			len += 2 + ((size_t)p[i + len] << 8 | p[i + len + 1]);
			break;
		default:
			return -1;
		}
		if (n - i < len) return -1;
		if (id == 0x27) o->maxpkt = (unsigned long)p[i] << 24 | (unsigned long)p[i + 1] << 16 | p[i + 2] << 8 | p[i + 3];
		else if (id == 0x13) o->keep = p[i] << 8 | p[i + 1];
		else if (id == 0x23) o->alias = 1;
		else if (id == 0x25) o->retain_av = p[i];
		else if (id == 0x1F) {	/* Reason String: for the log, printable ASCII only */
			size_t k = 0;

			for (size_t j = 2; j < len && k + 1 < sizeof o->reason; j++)
				o->reason[k++] = p[i + j] >= 32 && p[i + j] < 127 && p[i + j] != '%' ? p[i + j] : '?';
			o->reason[k] = 0;
		}
		i += len;
	}
	return 0;
}

/* property block (length, then the properties) at p[0..n): the bytes it takes, 0 when malformed */
static size_t props_block(const unsigned char *p, size_t n, struct props *o)
{
	size_t v, k = get_varint(p, n, &v);

	if (!k || v > n - k || props_parse(p + k, v, o)) return 0;
	return k + v;
}

static void put_varint(unsigned char *o, size_t *n, size_t v)
{
	do {
		unsigned char d = v % 128;

		v /= 128;
		o[(*n)++] = v ? d | 128 : d;
	} while (v);
}

static int put_str(struct buf *b, const char *s)
{
	size_t l = strlen(s);
	unsigned char h[2] = { l >> 8, l & 255 };

	return bput(b, h, 2, MAX_OUT) | bput(b, s, l, MAX_OUT);
}

static void pkt_connect(struct buf *b)
{
	char cid[160], will[200];
	struct buf p = { 0 };
	unsigned char h[24] = { 0x10 };
	size_t n = 1;
	int v5 = g_lvl == 5;
	unsigned char flags = 0x02 | 0x04 | (g_noretain && v5 ? 0 : 0x20);	/* clean session/start + will + retained will, QoS 0 */

	snprintf(cid, sizeof cid, "%s-sub", C.cid);
	snprintf(will, sizeof will, "%s/availability", C.root);
	put_str(&p, cid);
	if (v5) bput(&p, "", 1, MAX_OUT);	/* Will Properties: none */
	put_str(&p, will);
	put_str(&p, "offline");
	if (*C.user) {
		flags |= 0x80 | 0x40;
		put_str(&p, C.user);
		put_str(&p, C.pass);
	}
	/* MQTT 5: 6 bytes of properties, Maximum Packet Size = the biggest packet parse_in takes (fixed header of a
	 * MAX_FRAME packet included); no Topic Alias Maximum (= 0: the broker must not send aliases), no Session Expiry
	 * Interval (= 0: with Clean Start, the 3.1.1 clean session) */
	put_varint(h, &n, (v5 ? 16 : 10) + p.len);
	memcpy(h + n, "\x00\x04MQTT", 6);
	n += 6;
	h[n++] = v5 ? 5 : 4;
	h[n++] = flags;
	h[n++] = 0;
	h[n++] = KEEPALIVE;
	if (v5) {
		static const unsigned char pr[6] = { 5, 0x27, 0, 0, (MAX_FRAME + 3) >> 8, (MAX_FRAME + 3) & 255 };

		memcpy(h + n, pr, 6);
		n += 6;
	}
	bput(b, h, n, MAX_OUT);
	bput(b, p.p, p.len, MAX_OUT);
	free(p.p);
}

static void pkt_subscribe(struct buf *b, const char *topic)
{
	unsigned char h[8] = { 0x82 };
	size_t n = 1, l = strlen(topic);
	int v5 = g_lvl == 5;

	put_varint(h, &n, 2 + v5 + 2 + l + 1);
	h[n++] = 0; h[n++] = 1;		/* packet id 1 */
	if (v5) h[n++] = 0;		/* properties: none */
	bput(b, h, n, MAX_OUT);
	put_str(b, topic);
	/* QoS 0; MQTT 5 subscription options: No Local (0x04: never our own publishes back), Retain As Published 0 (a
	 * live message always comes with RETAIN clear), Retain Handling 2 (0x20: no retained message replayed at the
	 * subscription, so a retained command does not run again at each connection, audit R3) */
	bput(b, v5 ? "\x24" : "\0", 1, MAX_OUT);
}

/* encoded PUBLISH (QoS 0) of a topic of tl bytes; returns -1 when it does not fit the buffer, -2 when it is over the
 * broker's Maximum Packet Size */
static int pkt_pub(struct buf *b, int retain, const char *topic, size_t tl, const void *pl, size_t pn, size_t max)
{
	unsigned char h[8] = { 0x30 | (retain && !(g_noretain && g_lvl == 5) ? 1 : 0) };
	size_t n = 1, v5 = g_lvl == 5;
	unsigned char t[2] = { tl >> 8, tl & 255 };

	if (tl > 65535) return -1;	/* the topic length field has 16 bits (audit M1: it was truncated) */
	if (b->len + 8 + tl + pn > max) return -1;
	put_varint(h, &n, 2 + tl + v5 + pn);
	if (g_srv_maxpkt && n + 2 + tl + v5 + pn > g_srv_maxpkt) return -2;
	bput(b, h, n, max);
	bput(b, t, 2, max);
	bput(b, topic, tl, max);
	if (v5) bput(b, "", 1, max);	/* properties: none */
	return bput(b, pl, pn, max);
}

static int pkt_publish(struct buf *b, int retain, const char *topic, const void *pl, size_t pn, size_t max)
{
	return pkt_pub(b, retain, topic, strlen(topic), pl, pn, max);
}

static void pub_failed(int r, const char *topic, size_t tl, size_t pn)
{
	/* over the broker's limit: the first one is logged, the others counted (conn_close says how many): a CONNACK
	 * with a tiny Maximum Packet Size must not write thousands of lines */
	if (r == -2 && ++g_big_drops == 1)
		logf_("publish of %.*s dropped (%zu bytes, over the broker's maximum packet size %lu)", (int)tl, topic, pn, g_srv_maxpkt);
	else if (r == -1) logf_("publish of %.*s dropped (%zu bytes, buffer full)", (int)tl, topic, pn);
}

/* publish: straight into the send buffer when connected, else kept for the next connection. The waiting ones are
 * kept as records (retain, topic length, payload length, topic, payload) and encoded after the CONNACK, when the
 * protocol level and the broker's limits are known */
static void send_publish(int retain, const char *topic, const void *pl, size_t pn)
{
	size_t tl = strlen(topic);
	int r;

	if (g_state == UP) {
		r = pkt_pub(&g_out, retain, topic, tl, pl, pn, MAX_OUT);
	} else {
		unsigned char h[7] = { retain ? 1 : 0, tl >> 8, tl & 255, pn >> 24, pn >> 16, pn >> 8, pn };

		r = tl > 65535 || g_pend.len + 7 + tl + pn > MAX_PEND ? -1 : 0;
		if (!r) { bput(&g_pend, h, 7, MAX_PEND); bput(&g_pend, topic, tl, MAX_PEND); r = bput(&g_pend, pl, pn, MAX_PEND); }
		if (r && !g_pend_warned) { g_pend_warned = 1; logf_("publish queue full while disconnected: dropping"); }
	}
	pub_failed(r, topic, tl, pn);
}

static void pend_flush(void)
{
	for (size_t i = 0; i + 7 <= g_pend.len; ) {
		const unsigned char *r = g_pend.p + i;
		size_t tl = (size_t)r[1] << 8 | r[2], pn = (size_t)r[3] << 24 | (size_t)r[4] << 16 | (size_t)r[5] << 8 | r[6];

		if (i + 7 + tl + pn > g_pend.len) break;	/* cannot happen: written above */
		pub_failed(pkt_pub(&g_out, r[0], (const char *)r + 7, tl, r + 7 + tl, pn, MAX_OUT), (const char *)r + 7, tl, pn);
		i += 7 + tl + pn;
	}
	bfree(&g_pend);
	g_pend_warned = 0;
}

/* ---- jobs: the shell script as a worker, one at a time ---- */

static void job_free(struct job *j) { free(j->a); free(j->b); }

static void queue_job(int kind, const char *a, const char *b)
{
	if (kind == J_HEALTH)	/* one is enough */
		for (int i = 0; i < g_qn; i++) if (g_q[i].kind == J_HEALTH) return;
	if (g_qn >= MAX_QUEUE) { logf_("job queue full: dropping a job"); return; }
	g_q[g_qn].kind = kind;
	g_q[g_qn].a = a ? strdup(a) : NULL;
	g_q[g_qn].b = b ? strdup(b) : NULL;
	g_qn++;
}

static pid_t spawn(char *const argv[], int *rfd, int on_stdout)
{
	int pfd[2];
	pid_t pid;

	if (pipe(pfd) < 0) return -1;
	pid = fork();
	if (pid < 0) { close(pfd[0]); close(pfd[1]); return -1; }
	if (pid == 0) {
		int dn = open("/dev/null", O_RDWR);

		setsid();	/* one process group: the whole job can be killed on a timeout */
		signal(SIGPIPE, SIG_DFL);
		signal(SIGHUP, SIG_DFL);
		dup2(dn, 0); dup2(dn, 1); dup2(dn, 2);
		if (on_stdout) dup2(pfd[1], 1);	/* print-config answers on standard output */
		if (pfd[1] != 3) { dup2(pfd[1], 3); }
		for (int i = 4; i < 64; i++) close(i);
		setenv("MQTT_SINK", "1", 1);
		setenv("MQTT_HOST_RESOLVED", C.host, 1);
		execv(argv[0], argv);
		_exit(127);
	}
	close(pfd[1]);
	fcntl(pfd[0], F_SETFD, FD_CLOEXEC);
	fcntl(pfd[0], F_SETFL, O_NONBLOCK);
	*rfd = pfd[0];
	return pid;
}

static void start_job(void)
{
	struct job j = g_q[0];
	char *argv[6];
	int tmo = 120;

	memmove(g_q, g_q + 1, (--g_qn) * sizeof g_q[0]);
	argv[0] = (char *)g_script;
	switch (j.kind) {
	case J_STARTUP: argv[1] = "startup"; argv[2] = C.disc_c ? "nodisc" : NULL; argv[3] = NULL; tmo = 300; break;
	case J_HEALTH: argv[1] = "health-cycle"; argv[2] = NULL; break;
	case J_COMMAND: argv[1] = "command"; argv[2] = j.a; argv[3] = "mqtt"; argv[4] = NULL; break;
	default: argv[1] = "log-event"; argv[2] = j.a; argv[3] = j.b; argv[4] = NULL; tmo = 20; break;
	}
	g_child = spawn(argv, &g_cpipe, 0);
	if (g_child < 0) { logf_("cannot start %s", argv[1]); g_child = 0; }
	else g_child_deadline = now_ms() + tmo * 1000LL;
	job_free(&j);
}

/* records written by the job (or by `mqtt-bridge.sh publish` into the FIFO): P<r>topic NUL payload NUL, F<r>... */
static void file_publish(int retain, const char *topic, const char *path)
{
	struct buf d = { 0 };
	unsigned char tmp[4096];
	int f = open(path, O_RDONLY);
	long n;

	if (f < 0) { logf_("cannot read %s for %s", path, topic); return; }
	while ((n = read(f, tmp, sizeof tmp)) > 0)
		if (bput(&d, tmp, n, MAX_REC) < 0) { logf_("%s is too big to publish", path); n = -1; break; }
	close(f);
	if (n == 0 && d.len) send_publish(retain, topic, d.p, d.len);
	free(d.p);
}

static void parse_records(struct buf *b)
{
	for (;;) {
		unsigned char *t, *pl, *e;

		if (b->len < 3) return;
		if (b->p[0] != 'P' && b->p[0] != 'F') { logf_("bad record, dropping %zu bytes", b->len); b->len = 0; return; }
		t = memchr(b->p + 2, 0, b->len - 2);
		if (!t) break;
		pl = t + 1;
		e = memchr(pl, 0, b->len - (pl - b->p));
		if (!e) break;
		if (t - b->p - 2 > 0) {
			if (b->p[0] == 'P') send_publish(b->p[1] == '1', (char *)b->p + 2, pl, e - pl);
			else file_publish(b->p[1] == '1', (char *)b->p + 2, (char *)pl);
		}
		bdrop(b, e + 1 - b->p);
	}
	if (b->len > MAX_REC) { logf_("record too long, dropping"); b->len = 0; }
}

static void drain_child(void)
{
	unsigned char tmp[4096];
	long n;

	if (g_cpipe < 0) return;
	while ((n = read(g_cpipe, tmp, sizeof tmp)) > 0)
		if (bput(&g_cin, tmp, n, 2 * MAX_REC) < 0) { logf_("job output too big, dropping"); g_cin.len = 0; }
	parse_records(&g_cin);
	if (n == 0 || (n < 0 && errno != EAGAIN && errno != EINTR)) {	/* end of output */
		close(g_cpipe);
		g_cpipe = -1;
		g_cin.len = 0;
	}
}

static void reap(void)
{
	int st;
	pid_t p;

	g_chld = 0;
	while ((p = waitpid(-1, &st, WNOHANG)) > 0) {
		if (p != g_child) continue;
		drain_child();	/* whatever it wrote before it left */
		if (g_cpipe >= 0) { close(g_cpipe); g_cpipe = -1; }	/* a background child may keep the pipe open: not waited for */
		bfree(&g_cin);
		g_child = 0;
	}
}

/* ---- Home Assistant discovery (MQTT_DISCOVERY_IMPL=c) ----
 * The same retained <prefix>/<component>/<node id>/<object>/config topics and payloads, in the same order, as
 * publish_homeassistant_discovery of scripts/mqtt-bridge.sh (its printf formats are copied here: keep both in step;
 * tests/test_mqttd.py compares them record by record). The values it depends on (enable, prefix, node id, device
 * name, version, camera and ISP entities) come from `SCRIPT print-config`, so the script stays the one place that
 * reads mqtt.conf and the system. An empty payload removes an entity that older versions announced. */

static int g_dumpfd = -1;	/* -D FILE: write the records (P<retain><topic> NUL <payload> NUL) there instead of publishing */

/* json_escape of the shell, quirks included: the first kind found in the order backslash, quote, newline, tab is
 * handled at its first position, so a string with a backslash is copied raw up to it */
static void json_esc(char *o, size_t n, const char *s)
{
	size_t k = 0;

	while (*s && k + 3 < n) {
		const char *p = NULL, *q;
		const char *e = "";
		static const char K[4] = { '\\', '"', '\n', '\t' };
		static const char *const R[4] = { "\\\\", "\\\"", "\\n", "\\t" };

		for (int i = 0; i < 4 && !p; i++)
			if ((q = strchr(s, K[i]))) { p = q; e = R[i]; }
		if (!p) p = s + strlen(s);
		while (s < p && k + 1 < n) o[k++] = *s++;
		if (*s) { for (; *e && k + 1 < n; e++) o[k++] = *e; s++; }
	}
	o[k] = 0;
}

static void dpub_raw(const char *comp, const char *obj, const char *payload)
{
	char topic[600];
	int n = snprintf(topic, sizeof topic, "%s/%s/%s/%s/config", C.dprefix, comp, C.node, obj);

	if (n >= (int)sizeof topic) { logf_("discovery topic too long, skipped"); return; }
	if (g_dumpfd >= 0) {
		char hd[3] = { 'P', '1', 0 };

		if (write(g_dumpfd, hd, 2) < 0 || write(g_dumpfd, topic, n + 1) < 0 ||
		    write(g_dumpfd, payload, strlen(payload) + 1) < 0) { /* the test notices */ }
		return;
	}
	send_publish(1, topic, payload, strlen(payload));
}

static void dpub(const char *comp, const char *obj, const char *fmt, ...) __attribute__((format(printf, 3, 4)));

static void dpub(const char *comp, const char *obj, const char *fmt, ...)
{
	static char pl[4096];
	va_list ap;
	int n;

	va_start(ap, fmt);
	n = vsnprintf(pl, sizeof pl, fmt, ap);
	va_end(ap);
	if (n >= (int)sizeof pl) { logf_("discovery payload of %s too long, skipped", obj); return; }
	dpub_raw(comp, obj, pl);
}

#define DEV "\"dev\":{\"ids\":[\"%s\"],\"name\":\"%s\",\"mf\":\"Morgeek\",\"mdl\":\"TC100/AK3918\"}"
#define AVTY "\"avty_t\":\"%s\",\"pl_avail\":\"online\",\"pl_not_avail\":\"offline\""

static void discovery_publish(void)
{
	char dn[600], di[300], ht[400], av[400], cj[600], sw[160], mo[400], bb[400], tp[400], al[400], fos[400], fol[400], ist[400];
	char devj[1000], avtyj[700], tmp[400];
	static const struct { const char *id, *name, *tpl, *extra; } diag[] = {
#define DG(id, name, tpl, extra) { id, name, "{{ value_json.diag." tpl " }}", extra },
		DG("wifi_signal", "Wi-Fi Signal", "wifi_rssi_dbm", "\"unit_of_meas\":\"dBm\",\"dev_cla\":\"signal_strength\",\"stat_cla\":\"measurement\",\"ent_cat\":\"diagnostic\",\"ic\":\"mdi:wifi\"")
		DG("mem_available", "Memory Available", "mem_available_kb", "\"unit_of_meas\":\"kB\",\"dev_cla\":\"data_size\",\"stat_cla\":\"measurement\",\"ent_cat\":\"diagnostic\",\"ic\":\"mdi:memory\"")
		DG("wifi_rx_drop", "Wi-Fi Dropped Packets", "wifi_rx_drop", "\"stat_cla\":\"total_increasing\",\"ent_cat\":\"diagnostic\",\"ic\":\"mdi:wifi-alert\"")
		DG("tcp_paws_drop", "Refused Connections", "tcp_paws_drop", "\"stat_cla\":\"total_increasing\",\"ent_cat\":\"diagnostic\",\"ic\":\"mdi:lan-disconnect\"")
		DG("sound_level", "Sound Level", "sound_db", "\"unit_of_meas\":\"dBFS\",\"stat_cla\":\"measurement\",\"ic\":\"mdi:volume-high\"")
		DG("light_level", "Light Level", "light_level", "\"stat_cla\":\"measurement\",\"ic\":\"mdi:brightness-5\"")
		DG("sd_state", "SD Card State", "sd_state", "\"ent_cat\":\"diagnostic\",\"ic\":\"mdi:sd\"")
		DG("rtsp_clients", "RTSP Clients", "rtsp_clients", "\"stat_cla\":\"measurement\",\"ent_cat\":\"diagnostic\",\"ic\":\"mdi:cctv\"")
		DG("rtsp_drops", "RTSP Skipped Frames", "rtsp_drops", "\"stat_cla\":\"measurement\",\"ent_cat\":\"diagnostic\",\"ic\":\"mdi:video-off\"")
		DG("last_boot", "Last Restart Cause", "last_boot", "\"ent_cat\":\"diagnostic\",\"ic\":\"mdi:restart\"")
		DG("unexpected_restarts", "Unexpected Restarts (history)", "unexpected_restarts", "\"stat_cla\":\"measurement\",\"ent_cat\":\"diagnostic\",\"ic\":\"mdi:restart-alert\"")
		DG("wifi_loss", "Wi-Fi Packet Loss (1 h)", "wifi_loss_pct", "\"unit_of_meas\":\"%\",\"stat_cla\":\"measurement\",\"ent_cat\":\"diagnostic\",\"ic\":\"mdi:wifi-alert\"")
		DG("wifi_retries", "Wi-Fi Transmit Retries (1 h)", "wifi_tx_retries", "\"stat_cla\":\"measurement\",\"ent_cat\":\"diagnostic\",\"ic\":\"mdi:wifi-sync\"")
		DG("wifi_signal_min", "Wi-Fi Weakest Signal (1 h)", "wifi_rssi_min", "\"unit_of_meas\":\"dBm\",\"dev_cla\":\"signal_strength\",\"stat_cla\":\"measurement\",\"ent_cat\":\"diagnostic\",\"ic\":\"mdi:wifi-strength-1\"")
		DG("wifi_network", "Wi-Fi Network", "wifi_ssid", "\"ent_cat\":\"diagnostic\",\"ic\":\"mdi:wifi-settings\"")
		DG("last_outage", "Last Network Outage", "last_outage_s", "\"unit_of_meas\":\"s\",\"dev_cla\":\"duration\",\"ent_cat\":\"diagnostic\",\"ic\":\"mdi:lan-disconnect\"")
		DG("settings_used", "Settings Memory Used", "settings_used_pct", "\"unit_of_meas\":\"%\",\"stat_cla\":\"measurement\",\"ent_cat\":\"diagnostic\",\"ic\":\"mdi:content-save-cog\"")
#undef DG
	};
	static const struct { const char *cmd, *name, *ic, *field; } sw_tab[] = {
		{ "ir_led", "IR LED", "mdi:eye-outline", "ir_led_on" },
		{ "front_led", "Front LED", "mdi:led-on", "front_led_on" },
		{ "red_led", "Red LED", "mdi:led-variant-on", "red_led_on" },
		{ "motion_detection", "Motion Detection", "mdi:motion-sensor", "motion_enabled" },
		{ "night_mode", "Night Vision", "mdi:weather-night", "night_mode_on" },
		{ "auto_night_mode", "Auto Night Mode", "mdi:theme-light-dark", "auto_night_enabled" },
		{ "privacy", "Privacy Mode", "mdi:eye-off", "privacy_on" },
	};
	static const struct { const char *cmd, *name, *ic, *field; } sw2_tab[] = {
		{ "local_recording", "Local Recording", "mdi:record-rec", "rec_local_on" },
		{ "flip", "Flip Vertical", "mdi:flip-vertical", "flip_on" },
		{ "mirror", "Mirror Horizontal", "mdi:flip-horizontal", "mirror_on" },
	};
	static const struct { const char *key, *name, *ic, *tpl; int min, max, step; } isp_tab[] = {
		{ "brightness", "Brightness", "mdi:brightness-6", "{{ value_json.conf.BRIGHTNESS }}", -50, 50, 1 },
		{ "contrast", "Contrast", "mdi:contrast-box", "{{ value_json.conf.CONTRAST }}", -50, 50, 1 },
		{ "saturation", "Saturation", "mdi:palette", "{{ value_json.conf.SATURATION }}", -50, 50, 1 },
		{ "sharpness", "Sharpness", "mdi:image-filter-center-focus", "{{ value_json.conf.SHARPNESS }}", -50, 50, 1 },
		{ "denoise", "Noise Reduction", "mdi:blur", "{{ value_json.conf.DENOISE or 0 }}", -50, 50, 1 },
		{ "hue", "Hue", "mdi:palette-swatch", "{{ value_json.conf.HUE }}", -50, 50, 1 },
		{ "exposure_max_pct", "Exposure Cap", "mdi:camera-timer", "{{ value_json.conf.EXPOSURE_MAX_PCT or 0 }}", 0, 100, 5 },
	};

	json_esc(dn, sizeof dn, C.devname);
	json_esc(di, sizeof di, C.node);
	json_esc(sw, sizeof sw, C.sw);
	json_esc(cj, sizeof cj, C.cmd);
	snprintf(tmp, sizeof tmp, "%s/health", C.root); json_esc(ht, sizeof ht, tmp);
	snprintf(tmp, sizeof tmp, "%s/availability", C.root); json_esc(av, sizeof av, tmp);
	snprintf(tmp, sizeof tmp, "%s/motion/state", C.root); json_esc(mo, sizeof mo, tmp);
	snprintf(tmp, sizeof tmp, "%s/babyphone/state", C.root); json_esc(bb, sizeof bb, tmp);
	snprintf(tmp, sizeof tmp, "%s/tamper/state", C.root); json_esc(tp, sizeof tp, tmp);
	snprintf(tmp, sizeof tmp, "%s/alarm/state", C.root); json_esc(al, sizeof al, tmp);
	snprintf(tmp, sizeof tmp, "%s/rec_failover/state", C.root); json_esc(fos, sizeof fos, tmp);
	snprintf(tmp, sizeof tmp, "%s/rec_failover/last", C.root); json_esc(fol, sizeof fol, tmp);
	snprintf(devj, sizeof devj, DEV, di, dn);
	snprintf(avtyj, sizeof avtyj, AVTY, av);

	dpub("sensor", "cpu", "{\"name\":\"%s CPU\",\"uniq_id\":\"%s_cpu\",\"stat_t\":\"%s\",\"unit_of_meas\":\"%%\",\"stat_cla\":\"measurement\",\"val_tpl\":\"{{ value_json.cpu }}\"," AVTY ",\"ic\":\"mdi:chip\",\"dev\":{\"ids\":[\"%s\"],\"name\":\"%s\",\"mf\":\"Morgeek\",\"mdl\":\"TC100/AK3918\",\"sw\":\"%s\"}}", dn, di, ht, av, di, dn, sw);
	dpub("sensor", "ram", "{\"name\":\"%s RAM\",\"uniq_id\":\"%s_ram\",\"stat_t\":\"%s\",\"unit_of_meas\":\"%%\",\"stat_cla\":\"measurement\",\"val_tpl\":\"{{ value_json.ram_percent }}\"," AVTY ",\"ic\":\"mdi:memory\"," DEV "}", dn, di, ht, av, di, dn);
	dpub("sensor", "chip_temp", "{\"name\":\"%s Chip Temp\",\"uniq_id\":\"%s_chip_temp\",\"stat_t\":\"%s\",\"unit_of_meas\":\"°C\",\"dev_cla\":\"temperature\",\"stat_cla\":\"measurement\",\"val_tpl\":\"{{ value_json.chip_temp_c if value_json.chip_temp_c is number else none }}\"," AVTY ",\"ic\":\"mdi:thermometer\"," DEV "}", dn, di, ht, av, di, dn);
	dpub("sensor", "power_draw", "{\"name\":\"%s Power Draw\",\"uniq_id\":\"%s_power\",\"stat_t\":\"%s\",\"unit_of_meas\":\"W\",\"dev_cla\":\"power\",\"stat_cla\":\"measurement\",\"val_tpl\":\"{{ (value_json.power_estimated_mw | float(0) / 1000) | round(2) if value_json.power_estimated_mw is number else none }}\"," AVTY ",\"ic\":\"mdi:flash\"," DEV "}", dn, di, ht, av, di, dn);
	dpub("sensor", "uptime", "{\"name\":\"%s Uptime\",\"uniq_id\":\"%s_uptime\",\"stat_t\":\"%s\",\"unit_of_meas\":\"s\",\"dev_cla\":\"duration\",\"stat_cla\":\"measurement\",\"val_tpl\":\"{{ value_json.uptime_seconds }}\"," AVTY ",\"ic\":\"mdi:clock-outline\"," DEV "}", dn, di, ht, av, di, dn);

	for (size_t i = 0; i < sizeof diag / sizeof diag[0]; i++)
		dpub("sensor", diag[i].id, "{\"name\":\"%s %s\",\"uniq_id\":\"%s_%s\",\"stat_t\":\"%s\",\"val_tpl\":\"%s\",%s,%s,%s}",
		     dn, diag[i].name, di, diag[i].id, ht, diag[i].tpl, diag[i].extra, avtyj, devj);
	dpub("binary_sensor", "sd_problem", "{\"name\":\"%s SD Card Problem\",\"uniq_id\":\"%s_sd_problem\",\"stat_t\":\"%s\",\"val_tpl\":\"{{ \\\"ON\\\" if value_json.diag.sd_problem == 1 else \\\"OFF\\\" }}\",\"dev_cla\":\"problem\",\"ent_cat\":\"diagnostic\",\"ic\":\"mdi:sd\",%s,%s}", dn, di, ht, avtyj, devj);
	dpub("binary_sensor", "unexpected_restart", "{\"name\":\"%s Unexpected Restart\",\"uniq_id\":\"%s_unexpected_restart\",\"stat_t\":\"%s\",\"val_tpl\":\"{{ \\\"ON\\\" if value_json.diag.last_boot == \\\"unexpected\\\" else \\\"OFF\\\" }}\",\"dev_cla\":\"problem\",\"ent_cat\":\"diagnostic\",\"ic\":\"mdi:restart-alert\",%s,%s}", dn, di, ht, avtyj, devj);
	dpub("binary_sensor", "night_mode", "{\"name\":\"%s Night Mode\",\"uniq_id\":\"%s_night_mode\",\"stat_t\":\"%s\",\"val_tpl\":\"{{ \\\"ON\\\" if value_json.diag.day_mode == 0 else \\\"OFF\\\" }}\",\"ic\":\"mdi:weather-night\",%s,%s}", dn, di, ht, avtyj, devj);

	if (C.ha_camera)
		dpub("camera", "live", "{\"name\":\"%s Live\",\"uniq_id\":\"%s_camera\",\"topic\":\"%s/snapshot/image\",\"avty_t\":\"%s\",\"pl_avail\":\"online\",\"pl_not_avail\":\"offline\"," DEV "}", dn, di, C.root, av, di, dn);
	dpub("binary_sensor", "motion", "{\"name\":\"%s Motion\",\"uniq_id\":\"%s_motion\",\"stat_t\":\"%s\",\"dev_cla\":\"motion\",\"pl_on\":\"ON\",\"pl_off\":\"OFF\"," AVTY ",\"ic\":\"mdi:motion-sensor\"," DEV "}", dn, di, mo, av, di, dn);
	dpub("binary_sensor", "babyphone", "{\"name\":\"%s Babyphone\",\"uniq_id\":\"%s_babyphone\",\"stat_t\":\"%s\",\"dev_cla\":\"sound\",\"pl_on\":\"ON\",\"pl_off\":\"OFF\"," AVTY ",\"ic\":\"mdi:baby\"," DEV "}", dn, di, bb, av, di, dn);
	dpub("binary_sensor", "tamper", "{\"name\":\"%s Tamper\",\"uniq_id\":\"%s_tamper\",\"stat_t\":\"%s\",\"dev_cla\":\"problem\",\"pl_on\":\"ON\",\"pl_off\":\"OFF\"," AVTY ",\"ic\":\"mdi:shield-alert\"," DEV "}", dn, di, tp, av, di, dn);
	dpub("binary_sensor", "alarm", "{\"name\":\"%s Smoke/Siren Alarm\",\"uniq_id\":\"%s_alarm\",\"stat_t\":\"%s\",\"dev_cla\":\"safety\",\"pl_on\":\"ON\",\"pl_off\":\"OFF\"," AVTY ",\"ic\":\"mdi:fire-alert\"," DEV "}", dn, di, al, av, di, dn);
	/* scripts/rec-failover-event.sh (called by tc100_rtsp): ON while the card records because the recorder is away; "problem": something is wrong elsewhere */
	dpub("binary_sensor", "rec_failover", "{\"name\":\"%s Recording Failover\",\"uniq_id\":\"%s_rec_failover\",\"stat_t\":\"%s\",\"dev_cla\":\"problem\",\"pl_on\":\"ON\",\"pl_off\":\"OFF\",\"ent_cat\":\"diagnostic\",\"ic\":\"mdi:sd\",%s,%s}", dn, di, fos, avtyj, devj);
	dpub("sensor", "rec_failover_last", "{\"name\":\"%s Recording Failover Last Change\",\"uniq_id\":\"%s_rec_failover_last\",\"stat_t\":\"%s\",\"dev_cla\":\"timestamp\",\"ent_cat\":\"diagnostic\",\"ic\":\"mdi:sd\",%s,%s}", dn, di, fol, avtyj, devj);

	for (size_t i = 0; i < sizeof sw_tab / sizeof sw_tab[0]; i++) {
		/* the uniq_id and the names are not JSON-escaped in the shell either (fixed strings, the node id is a slug) */
		char uid[400];

		snprintf(uid, sizeof uid, "%s_%s", C.node, sw_tab[i].cmd);
		dpub("switch", sw_tab[i].cmd, "{\"name\":\"%s %s\",\"uniq_id\":\"%s\",\"stat_t\":\"%s\",\"val_tpl\":\"{{ \\\"ON\\\" if value_json.%s == 1 else \\\"OFF\\\" }}\",\"cmd_t\":\"%s\",\"pl_on\":\"{\\\"cmd\\\":\\\"%s\\\",\\\"value\\\":\\\"on\\\"}\",\"pl_off\":\"{\\\"cmd\\\":\\\"%s\\\",\\\"value\\\":\\\"off\\\"}\",\"stat_on\":\"ON\",\"stat_off\":\"OFF\",\"avty_t\":\"%s\",\"ic\":\"%s\"," DEV "}",
		     dn, sw_tab[i].name, uid, ht, sw_tab[i].field, cj, sw_tab[i].cmd, sw_tab[i].cmd, av, sw_tab[i].ic, di, dn);
	}
	dpub_raw("switch", "privacy_shield", "");	/* removed on 3.0: drops what older versions announced */
	for (size_t i = 0; i < sizeof sw2_tab / sizeof sw2_tab[0]; i++) {
		char uid[400];

		snprintf(uid, sizeof uid, "%s_%s", C.node, sw2_tab[i].cmd);
		dpub("switch", sw2_tab[i].cmd, "{\"name\":\"%s %s\",\"uniq_id\":\"%s\",\"stat_t\":\"%s\",\"val_tpl\":\"{{ \\\"ON\\\" if value_json.%s == 1 else \\\"OFF\\\" }}\",\"cmd_t\":\"%s\",\"pl_on\":\"{\\\"cmd\\\":\\\"%s\\\",\\\"value\\\":\\\"on\\\"}\",\"pl_off\":\"{\\\"cmd\\\":\\\"%s\\\",\\\"value\\\":\\\"off\\\"}\",\"stat_on\":\"ON\",\"stat_off\":\"OFF\",\"avty_t\":\"%s\",\"ic\":\"%s\"," DEV "}",
		     dn, sw2_tab[i].name, uid, ht, sw2_tab[i].field, cj, sw2_tab[i].cmd, sw2_tab[i].cmd, av, sw2_tab[i].ic, di, dn);
	}

	dpub("sensor", "wifi_quality", "{\"name\":\"%s Wi-Fi Quality\",\"uniq_id\":\"%s_wifi_quality\",\"stat_t\":\"%s\",\"val_tpl\":\"{{ value_json.diag.wifi_quality }}\",\"unit_of_meas\":\"%%\",\"stat_cla\":\"measurement\",\"ent_cat\":\"diagnostic\",\"ic\":\"mdi:wifi-check\",%s,%s}", dn, di, ht, avtyj, devj);
	dpub("sensor", "storage_used", "{\"name\":\"%s Storage Used\",\"uniq_id\":\"%s_storage_used\",\"stat_t\":\"%s\",\"val_tpl\":\"{{ value_json.storage_used_percent }}\",\"unit_of_meas\":\"%%\",\"stat_cla\":\"measurement\",\"ent_cat\":\"diagnostic\",\"ic\":\"mdi:harddisk\",%s,%s}", dn, di, ht, avtyj, devj);
	dpub("sensor", "ip_address", "{\"name\":\"%s IP Address\",\"uniq_id\":\"%s_ip_address\",\"stat_t\":\"%s\",\"val_tpl\":\"{{ value_json.primary_ip }}\",\"ent_cat\":\"diagnostic\",\"ic\":\"mdi:ip-network\",%s,%s}", dn, di, ht, avtyj, devj);

	if (C.ha_isp) {
		snprintf(tmp, sizeof tmp, "%s/isp/state", C.root); json_esc(ist, sizeof ist, tmp);
		for (size_t i = 0; i < sizeof isp_tab / sizeof isp_tab[0]; i++) {
			char key[64];

			snprintf(key, sizeof key, "isp_%s", isp_tab[i].key);
			dpub("number", key, "{\"name\":\"%s %s\",\"uniq_id\":\"%s_isp_%s\",\"stat_t\":\"%s\",\"val_tpl\":\"%s\",\"cmd_t\":\"%s\",\"cmd_tpl\":\"{\\\"cmd\\\":\\\"isp_%s\\\",\\\"value\\\":\\\"{{ value | int }}\\\"}\",\"min\":%d,\"max\":%d,\"step\":%d,\"mode\":\"slider\",\"ent_cat\":\"config\"%s,\"avty_t\":\"%s\",\"ic\":\"%s\",\"dev\":{\"ids\":[\"%s\"],\"name\":\"%s\",\"mf\":\"Morgeek\",\"mdl\":\"TC100/AK3918\"}}",
			     dn, isp_tab[i].name, di, isp_tab[i].key, ist, isp_tab[i].tpl, cj, isp_tab[i].key, isp_tab[i].min, isp_tab[i].max, isp_tab[i].step,
			     !strcmp(isp_tab[i].key, "exposure_max_pct") ? ",\"unit_of_meas\":\"%\"" : "", av, isp_tab[i].ic, di, dn);
		}
		dpub("select", "isp_power_hz", "{\"name\":\"%s Anti-flicker\",\"uniq_id\":\"%s_isp_power_hz\",\"stat_t\":\"%s\",\"val_tpl\":\"{{ value_json.conf.POWER_HZ | string if value_json.conf.POWER_HZ else 'unchanged' }}\",\"cmd_t\":\"%s\",\"cmd_tpl\":\"{\\\"cmd\\\":\\\"isp_power_hz\\\",\\\"value\\\":\\\"{{ value }}\\\"}\",\"options\":[\"unchanged\",\"50\",\"60\",\"auto\"],\"ent_cat\":\"config\",\"avty_t\":\"%s\",\"ic\":\"mdi:sine-wave\"," DEV "}",
		     dn, di, ist, cj, av, di, dn);
		dpub("switch", "isp_tune", "{\"name\":\"%s Image Tuning\",\"uniq_id\":\"%s_isp_tune\",\"stat_t\":\"%s\",\"val_tpl\":\"{{ 'ON' if value_json.enabled == 1 else 'OFF' }}\",\"cmd_t\":\"%s\",\"pl_on\":\"{\\\"cmd\\\":\\\"isp_tune\\\",\\\"value\\\":\\\"on\\\"}\",\"pl_off\":\"{\\\"cmd\\\":\\\"isp_tune\\\",\\\"value\\\":\\\"off\\\"}\",\"stat_on\":\"ON\",\"stat_off\":\"OFF\",\"ent_cat\":\"config\",\"avty_t\":\"%s\",\"ic\":\"mdi:tune\"," DEV "}", dn, di, ist, cj, av, di, dn);
	}

	if (C.ha_noadmin)
		dpub_raw("button", "reboot", "");	/* MQTT_ADMIN_CMDS=0: the button would only be refused, withdrawn */
	else
		dpub("button", "reboot", "{\"name\":\"%s Reboot\",\"uniq_id\":\"%s_reboot\",\"cmd_t\":\"%s\",\"payload_press\":\"{\\\"cmd\\\":\\\"reboot\\\"}\",\"avty_t\":\"%s\",\"ic\":\"mdi:restart\"," DEV "}", dn, di, cj, av, di, dn);
	dpub("button", "snapshot", "{\"name\":\"%s Take Snapshot\",\"uniq_id\":\"%s_snapshot\",\"cmd_t\":\"%s\",\"payload_press\":\"{\\\"cmd\\\":\\\"snapshot\\\"}\",\"avty_t\":\"%s\",\"ic\":\"mdi:camera\"," DEV "}", dn, di, cj, av, di, dn);
	dpub_raw("button", "chime", "");	/* the chime was removed on 2026-11-06: drops the button older versions announced */
	dpub("button", "siren", "{\"name\":\"%s Sound Siren\",\"uniq_id\":\"%s_siren\",\"cmd_t\":\"%s\",\"payload_press\":\"{\\\"cmd\\\":\\\"play_sound\\\",\\\"value\\\":\\\"siren\\\"}\",\"avty_t\":\"%s\",\"ic\":\"mdi:bullhorn\"," DEV "}", dn, di, cj, av, di, dn);
	dpub("update", "firmware", "{\"name\":\"%s Firmware\",\"uniq_id\":\"%s_update\",\"stat_t\":\"%s/update/state\",\"val_tpl\":\"{{ value_json.update_status if value_json.update_status is defined else \\\"none\\\" }}\",\"cmd_t\":\"%s\",\"pl_inst\":\"{\\\"cmd\\\":\\\"update_install\\\"}\",\"avty_t\":\"%s\"," DEV "}", dn, di, C.root, cj, av, di, dn);
	dpub("select", "profile", "{\"name\":\"%s Profile Preset\",\"uniq_id\":\"%s_profile_select\",\"cmd_t\":\"%s\",\"stat_t\":\"%s\",\"options\":[\"balanced\",\"low-cpu\",\"rtsp-only\"],\"val_tpl\":\"{{ value_json.perfprofile }}\",\"cmd_tpl\":\"{\\\"cmd\\\":\\\"profile\\\",\\\"value\\\":\\\"{{ value }}\\\"}\",\"avty_t\":\"%s\",\"pl_avail\":\"online\",\"pl_not_avail\":\"offline\",\"ic\":\"mdi:tune-variant\"," DEV "}", dn, di, cj, ht, av, di, dn);
	dpub("select", "presence_mode", "{\"name\":\"%s Presence Mode\",\"uniq_id\":\"%s_presence_mode\",\"cmd_t\":\"%s\",\"stat_t\":\"%s\",\"options\":[\"present\",\"away\",\"night\",\"custom\"],\"val_tpl\":\"{{ value_json.presence_mode }}\",\"cmd_tpl\":\"{\\\"cmd\\\":\\\"presence\\\",\\\"value\\\":\\\"{{ value }}\\\"}\",\"avty_t\":\"%s\",\"pl_avail\":\"online\",\"pl_not_avail\":\"offline\",\"ic\":\"mdi:home-account\"," DEV "}", dn, di, cj, ht, av, di, dn);
}

/* ---- connection ---- */

static void conn_close(void)
{
	if (g_big_drops > 1) logf_("%d publishes dropped on this connection: over the broker's maximum packet size %lu", g_big_drops, g_srv_maxpkt);
	g_big_drops = 0;
	if (g_sock >= 0) close(g_sock);
	g_sock = -1;
	bfree(&g_in);
	bfree(&g_out);
}

static void schedule_retry(int was_up)
{
	long long t = now_ms();

	conn_close();
	g_state = DISC;
	/* a new round of attempts: auto may switch the level once again; while no CONNACK has told the level, the round
	 * starts again at the first level (an early close taken for a 3.1.1 broker was perhaps only a broker restarting) */
	g_switched = 0;
	if (!g_lvl_known) g_lvl = g_lvl0;
	g_tentative = 0;	/* a guess holds for the one connection that followed it */
	if (was_up) {	/* a connection that lasted: start again quickly */
		g_failures = 0;
		g_backoff = C.bo_init;
		g_next_try = t + C.bo_init * 1000LL;
		return;
	}
	g_failures++;
	if (g_failures == 1 || g_failures % 5 == 0) {
		char m[120];

		logf_("MQTT connection failed (attempt %d, backoff %ds)", g_failures, g_backoff);
		snprintf(m, sizeof m, "MQTT connection failed (attempt %d, backoff %ds)", g_failures, g_backoff);
		queue_job(J_LOGEVENT, "error", m);
	}
	if (g_failures >= C.cb_thresh) {
		char m[160];

		logf_("MQTT circuit breaker tripped (%d consecutive failures) - pausing %ds", g_failures, C.cb_cool);
		snprintf(m, sizeof m, "MQTT circuit breaker tripped after %d failures; cooling down %ds", g_failures, C.cb_cool);
		queue_job(J_LOGEVENT, "critical", m);
		g_failures = 0;
		g_backoff = C.bo_init;
		g_next_try = t + C.cb_cool * 1000LL;
		return;
	}
	g_next_try = t + g_backoff * 1000LL;
	if (g_backoff < C.bo_max) {
		g_backoff *= C.bo_mul;
		if (g_backoff > C.bo_max) g_backoff = C.bo_max;
	}
}

/* the broker's address (audit M1: getaddrinfo, which can block for seconds on DNS, ran at every reconnection and froze
 * the loop): a numeric address needs no lookup; a name is resolved once, kept, and resolved again only after a
 * failed connection */
static struct sockaddr_in g_addr;
static int g_addr_ok;

static int broker_addr(void)
{
	struct addrinfo hints, *ai = NULL;

	if (g_addr_ok) return 0;
	memset(&g_addr, 0, sizeof g_addr);
	g_addr.sin_family = AF_INET;
	g_addr.sin_port = htons((unsigned short)atoi(C.port));
	if (inet_aton(C.host, &g_addr.sin_addr)) { g_addr_ok = 1; return 0; }
	memset(&hints, 0, sizeof hints);
	hints.ai_family = AF_INET;
	hints.ai_socktype = SOCK_STREAM;
	if (getaddrinfo(C.host, C.port, &hints, &ai) != 0 || !ai) return -1;
	memcpy(&g_addr, ai->ai_addr, sizeof g_addr);
	freeaddrinfo(ai);
	g_addr_ok = 1;
	return 0;
}

/* auto: the broker said (or showed) it does not speak g_lvl; try the other level at once, once per round */
static int proto_switch(const char *why)
{
	if (g_pmode || g_switched) return 0;
	logf_("MQTT broker %s at MQTT %s: trying MQTT %s", why, lvl_name(g_lvl), lvl_name(g_lvl == 5 ? 4 : 5));
	g_lvl = g_lvl == 5 ? 4 : 5;
	g_switched = 1;
	g_lvl_known = 0;
	g_tentative = 0;
	return 1;
}

/* auto: no answer to our MQTT 5 CONNECT (closed before any CONNACK, or no CONNACK in time): perhaps a 3.1.1 broker,
 * perhaps a broker restarting or a forged reset. 3.1.1 is tried at once, but only as a guess: it is not written to
 * the hint file and MQTT 5 is tried first again at the next connection, until 3.1.1 has worked 3 times this way */
static int proto_guess(const char *why)
{
	if (g_lvl != 5 || g_guessed >= 3 || !proto_switch(why)) return 0;
	g_tentative = 1;
	return 1;
}

/* a new attempt at once, not counted as a failure (protocol switch, broker without retained messages) */
static void retry_now(void)
{
	conn_close();
	g_state = DISC;
	g_next_try = now_ms();
}

/* the broker sent DISCONNECT: reconnect, with a delay that grows while it keeps doing so (two cameras with the same
 * client id, session taken over: 0x8E) and resets once a connection lasted a minute */
static void srv_disc_retry(void)
{
	long long d;

	schedule_retry(1);
	if (g_srv_disc < 8) g_srv_disc++;
	d = (long long)C.bo_init << g_srv_disc;
	if (d > C.bo_max) d = C.bo_max;
	g_next_try = now_ms() + d * 1000;
}

static int hint_read(void)
{
	char s[8] = "";
	int f = open(g_hint, O_RDONLY | O_NOFOLLOW);

	if (f < 0) return 0;
	if (read(f, s, sizeof s - 1) < 0) s[0] = 0;
	close(f);
	return s[0] == '5' ? 5 : s[0] == '3' ? 4 : 0;
}

static void hint_write(int l)
{
	char s[8];
	int f, n;

	if (g_pmode || l == g_hint_lvl) return;
	f = open(g_hint, O_WRONLY | O_CREAT | O_TRUNC | O_NOFOLLOW, 0644);
	if (f < 0) return;
	n = snprintf(s, sizeof s, "%s\n", lvl_name(l));
	if (write(f, s, n) == n) g_hint_lvl = l;
	close(f);
}

/* the limits of the previous CONNACK do not hold for a new connection */
static void conn_limits_reset(void)
{
	g_srv_maxpkt = 0;
	g_noretain = g_noretain_next && g_lvl == 5;
	g_noretain_next = 0;
	g_big_drops = 0;
}

static void conn_start(void)
{
	int r, fl;

	conn_limits_reset();
	g_ping_ms = C.ping_s * 1000LL;
	if (broker_addr()) {
		status(0, 0, 0);
		schedule_retry(0);
		return;
	}
	g_sock = socket(AF_INET, SOCK_STREAM, 0);
	if (g_sock < 0) { status(0, 0, 0); schedule_retry(0); return; }
	fcntl(g_sock, F_SETFD, FD_CLOEXEC);
	fl = fcntl(g_sock, F_GETFL);
	fcntl(g_sock, F_SETFL, fl | O_NONBLOCK);
	r = 1;
	setsockopt(g_sock, IPPROTO_TCP, TCP_NODELAY, &r, sizeof r);
	r = connect(g_sock, (struct sockaddr *)&g_addr, sizeof g_addr);
	if (r < 0 && errno != EINPROGRESS) { g_addr_ok = 0; status(0, 0, 0); schedule_retry(0); return; }
	g_state = CONNECTING;
	g_deadline = now_ms() + CONNECT_TIMEOUT_MS;
}

static void on_connected(void)
{
	pkt_connect(&g_out);
	g_state = CONNACKWAIT;
	g_deadline = now_ms() + CONNECT_TIMEOUT_MS;
}

static void on_up(void)
{
	char t[200];
	long long n = now_ms();

	g_state = UP;
	g_up_since = n;
	g_switched = 0;
	if (g_tentative && g_lvl == 4 && ++g_guessed < 3) {	/* a guess (proto_guess): kept for this connection only */
		logf_("MQTT 3.1.1 used for this connection only (the broker gave no answer at MQTT 5): MQTT 5 is tried again at the next one");
		g_lvl_known = 0;
	} else {
		g_lvl_known = 1;
		g_tentative = 0;
		if (!g_pmode) g_lvl0 = g_lvl;	/* the next rounds start at the level that worked */
		hint_write(g_lvl);
	}
	pkt_subscribe(&g_out, C.cmd);
	snprintf(t, sizeof t, "%s/availability", C.root);
	pub_failed(pkt_publish(&g_out, 1, t, "online", 6, MAX_OUT), t, strlen(t), 6);	/* paired with this session's Will */
	if (g_pend.len) pend_flush();
	if (g_failures > 0) logf_("MQTT connection recovered after %d error(s)", g_failures);
	g_failures = 0;
	g_backoff = C.bo_init;
	g_next_ping = n + g_ping_ms;
	g_pong_due = 0;
	status(1, 0, 0);
	logf_("MQTT connected host=%s:%s protocol=%s root=%s command topic=%s", C.host, C.port, lvl_name(g_lvl), C.root, C.cmd);
	if (!g_started) {	/* first connection of this run: manifest, discovery, start event, then health */
		g_started = 1;
		if (C.disc_c && C.ha_on) discovery_publish();
		queue_job(J_STARTUP, NULL, NULL);
		queue_job(J_HEALTH, NULL, NULL);
		g_next_health = n + C.health_s * 1000LL;
	}
}

/* what on_packet asks of the loop */
enum { PK_OK = 0, PK_DROP = -1, PK_REFUSED = -2, PK_NOW = -3, PK_SRVDISC = -4 };

static void refused(int code, int status_code, const char *reason)
{
	logf_("MQTT broker refused the connection (CONNACK %d, MQTT %s%s%s)", code, lvl_name(g_lvl),
	      reason && *reason ? ": " : "", reason ? reason : "");
	status(0, status_code, 0);
}

/* the CONNACK, at either level; p[0..rem) */
static int on_connack(const unsigned char *p, size_t rem)
{
	struct props pr;
	size_t k;

	if (rem < 2) return PK_DROP;
	if (rem == 2) {	/* a 3.1.1 CONNACK */
		if (g_lvl == 5) {	/* to our MQTT 5 CONNECT: a 3.1.1 broker (code 1, or one that took it for 3.1.1) */
			if (proto_switch(p[1] == 1 ? "speaks only 3.1.1 (CONNACK 1)" : "answered with a 3.1.1 CONNACK")) return PK_NOW;
			if (g_pmode == 5) logf_("MQTT broker speaks only MQTT 3.1.1 (MQTT_PROTOCOL=5 forbids it)");
			refused(p[1], p[1] >= 1 && p[1] <= 5 ? p[1] : 0, NULL);
			return PK_REFUSED;
		}
		if (p[1] == 0) { on_up(); return PK_OK; }
		if (p[1] == 1 && proto_switch("refused MQTT 3.1.1 (CONNACK 1)")) return PK_NOW;
		g_lvl_known = p[1] != 1;	/* 4 / 5 (login): the broker speaks 3.1.1, the level stays */
		refused(p[1], p[1] >= 1 && p[1] <= 5 ? p[1] : 0, NULL);
		return PK_REFUSED;
	}
	if (g_lvl != 5) {	/* an MQTT 5 CONNACK to our 3.1.1 CONNECT: an MQTT 5 broker refusing 3.1.1 (0x84) */
		if (proto_switch("refused MQTT 3.1.1 (MQTT 5 CONNACK)")) return PK_NOW;
		refused(p[1], p[1], NULL);
		return PK_REFUSED;
	}
	k = props_block(p + 2, rem - 2, &pr);
	if ((p[0] & 0xFE) || !k || 2 + k != rem) { logf_("MQTT broker sent a malformed CONNACK"); return PK_DROP; }
	if (p[1] == 0) {
		if (pr.maxpkt) g_srv_maxpkt = pr.maxpkt;
		if (!pr.retain_av) { g_noretain = 1; logf_("MQTT broker keeps no retained messages: availability and discovery are sent without RETAIN on this connection"); }
		if (pr.keep > 0 && pr.keep * 500LL < g_ping_ms) {	/* Server Keep Alive: ping at half of it */
			g_ping_ms = pr.keep < 2 ? 1000 : pr.keep * 500LL;
			logf_("MQTT broker asks for a keep alive of %ds", pr.keep);
		}
		on_up();
		return PK_OK;
	}
	if (p[1] == 0x84 && proto_switch("refused MQTT 5 (reason 132)")) return PK_NOW;
	if (p[1] == 0x9A && !g_noretain) {	/* Retain not supported: the retained Will was refused, again without */
		g_noretain_next = 1;
		logf_("MQTT broker keeps no retained messages (CONNACK 154): connecting again without them");
		return PK_NOW;
	}
	g_lvl_known = p[1] != 0x84;	/* 134 / 135 (login) and the others: the broker speaks MQTT 5 */
	refused(p[1], p[1], pr.reason);
	return PK_REFUSED;
}

/* returns PK_OK to go on, else what the loop must do with the connection */
static int on_packet(int type, int flags, const unsigned char *p, size_t rem)
{
	struct props pr;

	if (g_state == CONNACKWAIT) {
		if (type != 2) return PK_DROP;
		return on_connack(p, rem);
	}
	switch (type) {
	case 3: {	/* PUBLISH: only QoS 0 can arrive (that is all we subscribed to) */
		size_t tl, pn, off;
		char pay[MAX_FRAME + 1];

		if (((flags >> 1) & 3) != 0 || rem < 2) return PK_DROP;
		tl = (p[0] << 8) | p[1];
		if (tl < 1 || 2 + tl > rem) return PK_DROP;
		off = 2 + tl;
		if (g_lvl == 5) {	/* properties before the payload */
			size_t k = props_block(p + off, rem - off, &pr);

			if (!k) { logf_("MQTT frame rejected (malformed properties)"); return PK_DROP; }
			if (pr.alias) { logf_("MQTT broker sent a topic alias (none was allowed): reconnecting"); return PK_DROP; }
			off += k;
		}
		/* audit 2026-11-24 R3: RETAIN set = a message from the broker's retained store, sent because we just
		 * subscribed (MQTT 3.1.1 3.3.1.3; a live message to an existing subscription always has it clear, even when
		 * it was published retained). A retained {"cmd":"reboot"} ran again at every connection: a reboot loop.
		 * Not executed, one line without the payload (it may carry settings). MQTT 5 asks Retain Handling 2: the
		 * broker does not send them at all; a broker that does anyway meets the same check. */
		if (flags & 1) {
			logf_("MQTT retained command ignored (%u bytes): clear it with an empty retained message on %s",
			      (unsigned)(rem - off), C.cmd);
			return PK_OK;
		}
		pn = rem - off;
		memcpy(pay, p + off, pn);
		for (size_t i = 0; i < pn; i++) {
			if (pay[i] == 0) { logf_("MQTT command frame rejected (invalid or over 4 KiB)"); return PK_DROP; }
			if (pay[i] == '\r' || pay[i] == '\n') pay[i] = ' ';	/* one record per packet, also for pretty-printed JSON */
		}
		pay[pn] = 0;
		for (size_t i = 0; i < pn; i++)
			if (pay[i] != ' ' && pay[i] != '\t') { queue_job(J_COMMAND, pay, NULL); break; }
		return PK_OK;
	}
	case 9: {	/* SUBACK: 3.1.1 return code 0x80, MQTT 5 reason codes from 0x80 = refused */
		size_t off = 2;

		if (g_lvl == 5) {
			size_t k = rem >= 2 ? props_block(p + 2, rem - 2, &pr) : 0;

			if (!k) { logf_("MQTT broker sent a malformed SUBACK"); return PK_DROP; }
			off += k;
		}
		if (off >= rem) return PK_OK;
		if (p[off] < 0x80) { g_sub_warned = 0; return PK_OK; }
		if (!g_sub_warned) {	/* once, not at every connection: publishing still works, only the commands are lost */
			char m[400];

			g_sub_warned = 1;
			snprintf(m, sizeof m, "MQTT broker refused the subscription to %s (code %d): MQTT commands will not arrive, check the broker's access rules", C.cmd, p[off]);
			logf_("%s", m);
			queue_job(J_LOGEVENT, "error", m);
		}
		return PK_OK;
	}
	case 13:	/* PINGRESP */
		g_pong_due = 0;
		status(1, 0, 1);
		return PK_OK;
	case 14: {	/* DISCONNECT from the broker (MQTT 5): reason code, then properties */
		int rc = rem >= 1 ? p[0] : 0;

		pr.reason[0] = 0;
		if (rem >= 2 && !props_block(p + 1, rem - 1, &pr)) pr.reason[0] = 0;
		logf_("MQTT broker closed the connection (DISCONNECT %d%s%s)%s", rc, *pr.reason ? ": " : "", pr.reason,
		      rc == 0x8C || rc == 0x9C || rc == 0x9D ? ": server moved, connecting again to the configured one" : "");
		return PK_SRVDISC;
	}
	case 15:	/* AUTH: enhanced authentication was not asked for */
		logf_("MQTT broker sent AUTH (enhanced authentication is not supported): disconnecting");
		return PK_DROP;
	default:
		return PK_OK;
	}
}

static int parse_in(void)
{
	while (g_in.len >= 2) {
		size_t i = 1, rem = 0, mult = 1;
		int d;

		do {
			if (i >= g_in.len) return 0;
			d = g_in.p[i++];
			rem += (d & 127) * mult;
			mult *= 128;
		} while ((d & 128) && i < 5);
		if ((d & 128) || rem > MAX_FRAME) { logf_("MQTT frame rejected (invalid or over 4 KiB)"); return -1; }
		if (g_in.len < i + rem) return 0;
		{
			int r = on_packet(g_in.p[0] >> 4, g_in.p[0] & 15, g_in.p + i, rem);

			if (r) return r;
		}
		bdrop(&g_in, i + rem);
	}
	return 0;
}

/* ---- start up ---- */

static void cfg_set(const char *k, const char *v)
{
	int n = atoi(v);

#define S(name, field) if (!strcmp(k, name)) { snprintf(C.field, sizeof C.field, "%s", v); return; }
#define I(name, field) if (!strcmp(k, name)) { C.field = n; return; }
	S("MQTT_HOST", host) S("MQTT_PORT", port) S("MQTT_USER", user) S("MQTT_PASSWORD", pass)
	S("MQTT_CLIENT_ID", cid) S("MQTT_TOPIC_ROOT", root) S("MQTT_TOPIC_COMMAND", cmd) S("MQTT_PROTOCOL", proto)
	S("HA_DISCOVERY_PREFIX", dprefix) S("HA_NODE_ID", node) S("HA_DEVICE_NAME", devname) S("HA_SW", sw)
	if (!strcmp(k, "HA_ADMIN_CMDS")) { C.ha_noadmin = !n; return; }	/* MQTT_ADMIN_CMDS=0: no reboot button */
	I("HA_DISCOVERY", ha_on) I("HA_CAMERA", ha_camera) I("HA_ISP", ha_isp)
	if (!strcmp(k, "MQTT_DISCOVERY_IMPL")) { C.disc_c = !strcmp(v, "c"); return; }
	I("MQTT_ENABLE", enable) I("MQTT_HEALTH_INTERVAL_SECONDS", health_s) I("MQTT_KEEPALIVE_PING_SECONDS", ping_s)
	I("MQTT_SUBSCRIBE_BACKOFF_INITIAL_SECONDS", bo_init) I("MQTT_SUBSCRIBE_BACKOFF_MAX_SECONDS", bo_max)
	I("MQTT_SUBSCRIBE_BACKOFF_MULTIPLIER", bo_mul) I("MQTT_CIRCUIT_BREAKER_THRESHOLD", cb_thresh)
	I("MQTT_CIRCUIT_BREAKER_COOLDOWN_SECONDS", cb_cool)
#undef S
#undef I
}

/* `SCRIPT print-config`, up to 30 s (it may ping the usual Home Assistant names) */
static int load_config(void)
{
	char *argv[3] = { (char *)g_script, "print-config", NULL };
	struct buf o = { 0 };
	int fd, st, got = 0;
	pid_t pid;
	long long end = now_ms() + 30000;
	char *line, *nl;

	pid = spawn(argv, &fd, 1);
	if (pid < 0) return -1;
	while (!g_stop) {
		struct pollfd pf = { fd, POLLIN, 0 };
		unsigned char tmp[1024];
		long n;

		if (now_ms() > end) { kill(-pid, SIGKILL); break; }
		if (poll(&pf, 1, 500) <= 0) continue;
		n = read(fd, tmp, sizeof tmp);
		if (n > 0) { if (bput(&o, tmp, n, 16384) < 0) break; }
		else if (n == 0 || (errno != EAGAIN && errno != EINTR)) break;
	}
	close(fd);
	if (g_stop) kill(-pid, SIGKILL);
	waitpid(pid, &st, 0);
	if (!WIFEXITED(st) || WEXITSTATUS(st) != 0 || g_stop) { free(o.p); return -1; }
	bput(&o, "", 1, 16385);
	for (line = (char *)o.p; line && *line; line = nl ? nl + 1 : NULL) {
		char *eq;

		nl = strchr(line, '\n');
		if (nl) *nl = 0;
		eq = strchr(line, '=');
		if (!eq) continue;
		*eq = 0;
		cfg_set(line, eq + 1);
		got++;
	}
	free(o.p);
	return got ? 0 : -1;
}

static void sig_handler(int s)
{
	if (s == SIGCHLD) g_chld = 1; else g_stop = 1;
	if (write(g_sigpipe[1], "x", 1) < 0) { /* the pipe is full: the loop wakes up anyway */ }
}

static void shutdown_now(void)
{
	char t[200];
	long long end = now_ms() + 1500;

	if (g_child > 0) kill(-g_child, SIGKILL);
	if (g_state == UP) {	/* a clean DISCONNECT does not fire the Will: say offline ourselves */
		snprintf(t, sizeof t, "%s/availability", C.root);
		pkt_publish(&g_out, 1, t, "offline", 7, MAX_OUT);
		bput(&g_out, "\xe0\x00", 2, MAX_OUT);
		while (g_out.len && now_ms() < end) {
			struct pollfd pf = { g_sock, POLLOUT, 0 };
			long n;

			if (poll(&pf, 1, 200) <= 0) continue;
			n = send(g_sock, g_out.p, g_out.len, MSG_NOSIGNAL);
			if (n > 0) bdrop(&g_out, n); else if (n < 0 && errno != EAGAIN && errno != EINTR) break;
		}
	}
	logf_("MQTT bridge stopping");
	conn_close();
	unlink(g_fifo);
	unlink(g_pidfile);
}

static void write_pidfile(void)
{
	char s[24];
	int f = open(g_pidfile, O_WRONLY | O_CREAT | O_TRUNC | O_NOFOLLOW, 0644);

	if (f < 0) return;
	if (write(f, s, snprintf(s, sizeof s, "%d\n", (int)getpid())) < 0) { /* nothing to do */ }
	close(f);
}

int main(int argc, char **argv)
{
	struct sigaction sa;

	/* by hand: no getopt/optarg/stderr (data imports do not survive the stand-in libc of the Makefile) */
	for (int i = 1; i < argc; i += 2) {
		const char **dst = NULL;

		if (argv[i][0] == '-' && argv[i][1] && !argv[i][2] && i + 1 < argc) {
			switch (argv[i][1]) {
			case 's': dst = &g_script; break;
			case 'l': dst = &g_log; break;
			case 't': dst = &g_status; break;
			case 'f': dst = &g_fifo; break;
			case 'p': dst = &g_pidfile; break;
			case 'V': dst = &g_hint; break;
			case 'D': dst = &g_dump; break;
			}
		}
		if (!dst) {
			static const char u[] = "usage: tc100-mqttd [-s SCRIPT] [-l LOG] [-t STATUS] [-f FIFO] [-p PIDFILE] [-V HINT] [-D FILE]\n";

			if (write(2, u, sizeof u - 1) < 0) { /* nothing to do */ }
			return 2;
		}
		*dst = argv[i + 1];
	}
	C.health_s = 300; C.ping_s = 30; C.bo_init = 2; C.bo_max = 20; C.bo_mul = 2; C.cb_thresh = 50; C.cb_cool = 300;
	if (pipe(g_sigpipe) < 0) return 1;
	fcntl(g_sigpipe[0], F_SETFL, O_NONBLOCK);
	fcntl(g_sigpipe[1], F_SETFL, O_NONBLOCK);
	memset(&sa, 0, sizeof sa);
	sa.sa_handler = sig_handler;
	sigaction(SIGTERM, &sa, NULL);
	sigaction(SIGINT, &sa, NULL);
	sigaction(SIGCHLD, &sa, NULL);
	signal(SIGPIPE, SIG_IGN);
	signal(SIGHUP, SIG_IGN);

	if (load_config() < 0) {
		if (g_stop) return 0;
		logf_("cannot read the MQTT settings from %s print-config", g_script);
		return 1;
	}
	if (g_dump) {	/* test hook: the discovery of the C implementation as records, nothing else */
		g_dumpfd = open(g_dump, O_WRONLY | O_CREAT | O_TRUNC, 0644);
		if (g_dumpfd < 0) return 1;
		if (C.ha_on) discovery_publish();
		close(g_dumpfd);
		return 0;
	}
	if (!C.enable) { logf_("MQTT bridge disabled in config"); return 0; }
	if (!*C.host || !*C.cid || !*C.root || !*C.cmd) { logf_("MQTT settings incomplete (host, client id, topics)"); return 1; }
	if (C.health_s < 10) C.health_s = 10;
	if (C.ping_s < 5 || C.ping_s > 55) C.ping_s = 30;
	if (C.bo_init < 1) C.bo_init = 1;
	if (C.bo_max < C.bo_init) C.bo_max = C.bo_init;
	if (C.bo_mul < 1) C.bo_mul = 1;
	if (C.cb_thresh < 1) C.cb_thresh = 50;
	if (C.cb_cool < 1) C.cb_cool = 300;
	g_backoff = C.bo_init;
	g_ping_ms = C.ping_s * 1000LL;
	/* MQTT_PROTOCOL: auto (default, also for an empty or unknown value), 5, 3.1.1 */
	if (!strcmp(C.proto, "5")) g_pmode = 5;
	else if (!strcmp(C.proto, "3.1.1") || !strcmp(C.proto, "4")) g_pmode = 4;
	else if (*C.proto && strcmp(C.proto, "auto")) logf_("MQTT_PROTOCOL=%s is not auto, 5 or 3.1.1: auto", C.proto);
	if (!g_pmode) g_hint_lvl = hint_read();
	g_lvl0 = g_lvl = g_pmode ? g_pmode : g_hint_lvl ? g_hint_lvl : 5;

	unlink(g_fifo);
	if (mkfifo(g_fifo, 0600) == 0) g_fifofd = open(g_fifo, O_RDWR | O_NONBLOCK | O_CLOEXEC);
	if (g_fifofd < 0) logf_("cannot create %s: other scripts will publish over their own connections", g_fifo);
	write_pidfile();
	logf_("MQTT bridge started (tc100-mqttd) host=%s:%s root=%s protocol=%s%s%s", C.host, C.port, C.root,
	      g_pmode ? lvl_name(g_pmode) : "auto", g_pmode ? "" : ", first try MQTT ", g_pmode ? "" : lvl_name(g_lvl));
	queue_job(J_LOGEVENT, "info", "MQTT bridge started");

	for (;;) {
		struct pollfd pf[4];
		int np = 0, isig, ifif = -1, isock = -1, ich = -1;
		long long t = now_ms(), wake = t + 1000;

		if (g_stop) break;
		if (g_chld) reap();

		/* timers */
		if (g_state == DISC && t >= g_next_try) conn_start();
		if (g_state == CONNACKWAIT && t >= g_deadline && proto_guess("did not answer the MQTT 5 CONNECT in time"))
			retry_now();
		if ((g_state == CONNECTING || g_state == CONNACKWAIT) && t >= g_deadline) {
			if (g_state == CONNECTING) g_addr_ok = 0;	/* no answer from that address: a name is resolved again */
			status(0, 0, 0);
			schedule_retry(0);
		}
		if (g_state == UP) {
			if (g_srv_disc && t - g_up_since > 60000) g_srv_disc = 0;	/* this connection lasted */
			if (t >= g_next_ping) {
				bput(&g_out, "\xc0\x00", 2, MAX_OUT);
				g_next_ping = t + g_ping_ms;
				if (!g_pong_due) g_pong_due = t + PONG_TIMEOUT_MS;
			}
			if (g_pong_due && t >= g_pong_due) {
				logf_("MQTT broker does not answer: connection dropped");
				status(0, 0, 0);
				schedule_retry(1);
			}
			if (g_state == UP && t >= g_next_health) {
				queue_job(J_HEALTH, NULL, NULL);
				g_next_health = t + C.health_s * 1000LL;
			}
		}
		if (g_child && t >= g_child_deadline) {
			logf_("job timed out: killed");
			kill(-g_child, SIGKILL);
			g_child_deadline = t + 60000;	/* reap() finishes it */
		}
		/* jobs need the connection, except the log lines */
		if (!g_child && g_qn && (g_state == UP || g_q[0].kind == J_LOGEVENT)) start_job();

		if (g_state == DISC && g_next_try < wake) wake = g_next_try;
		if (g_state == UP && g_next_ping < wake) wake = g_next_ping;
		if (g_state == UP && g_next_health < wake) wake = g_next_health;
		pf[np].fd = g_sigpipe[0]; pf[np].events = POLLIN; isig = np++;
		if (g_fifofd >= 0) { pf[np].fd = g_fifofd; pf[np].events = POLLIN; ifif = np++; }
		if (g_sock >= 0) {
			pf[np].fd = g_sock;
			pf[np].events = POLLIN | ((g_state == CONNECTING || g_out.len) ? POLLOUT : 0);
			isock = np++;
		}
		if (g_cpipe >= 0) { pf[np].fd = g_cpipe; pf[np].events = POLLIN; ich = np++; }
		if (wake < t) wake = t;
		if (poll(pf, np, (int)(wake - t)) < 0 && errno != EINTR) continue;

		if (pf[isig].revents) {
			char junk[32];

			while (read(g_sigpipe[0], junk, sizeof junk) > 0) { }
		}
		if (ifif >= 0 && (pf[ifif].revents & POLLIN)) {
			unsigned char tmp[4096];
			long n = read(g_fifofd, tmp, sizeof tmp);

			if (n > 0 && bput(&g_fin, tmp, n, 2 * MAX_REC) < 0) { logf_("FIFO input too big, dropping"); g_fin.len = 0; }
			parse_records(&g_fin);
			if (!g_fin.len) bfree(&g_fin);
		}
		if (ich >= 0 && (pf[ich].revents & (POLLIN | POLLHUP))) drain_child();
		if (isock >= 0 && g_sock >= 0) {
			int re = pf[isock].revents;

			if (g_state == CONNECTING && (re & (POLLOUT | POLLERR | POLLHUP))) {
				int e = 0;
				socklen_t l = sizeof e;

				getsockopt(g_sock, SOL_SOCKET, SO_ERROR, &e, &l);
				if (e) { g_addr_ok = 0; status(0, 0, 0); schedule_retry(0); }
				else on_connected();
			}
			if (g_sock >= 0 && (re & POLLIN)) {
				unsigned char tmp[2048];
				long n = recv(g_sock, tmp, sizeof tmp, 0);
				int was_up = g_state == UP;

				if (n > 0) {
					int r;

					bput(&g_in, tmp, n, 8 * MAX_FRAME);
					r = parse_in();
					if (r == PK_REFUSED) { schedule_retry(0); }	/* refused: the status says why */
					else if (r == PK_NOW) retry_now();
					else if (r == PK_SRVDISC) { status(0, 0, 0); srv_disc_retry(); }
					else if (r < 0) {
						if (was_up) { status(0, 0, 0); logf_("MQTT connection lost"); }
						schedule_retry(was_up);
					}
				} else if (n == 0 || (errno != EAGAIN && errno != EINTR)) {
					/* closed after our MQTT 5 CONNECT, before any CONNACK: what some 3.1.1 brokers do (auto) */
					if (g_state == CONNACKWAIT && proto_guess("closed the connection before any CONNACK"))
						retry_now();
					else {
						if (was_up) { status(0, 0, 0); logf_("MQTT connection lost"); }
						else status(0, 0, 0);
						schedule_retry(was_up);
					}
				}
			}
			if (g_sock >= 0 && g_out.len && g_state != CONNECTING) {
				long n = send(g_sock, g_out.p, g_out.len, MSG_NOSIGNAL);

				if (n > 0) { bdrop(&g_out, n); if (g_state == UP) status(1, 0, 1); }
				else if (n < 0 && errno != EAGAIN && errno != EINTR) {
					int was_up = g_state == UP;

					if (was_up) { status(0, 0, 0); logf_("MQTT connection lost"); }
					schedule_retry(was_up);
				}
				if (!g_out.len && g_out.cap > 65536) bfree(&g_out);
			}
		}
	}
	shutdown_now();
	return 0;
}
