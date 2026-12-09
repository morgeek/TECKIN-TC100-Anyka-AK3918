/*
 * tc100-mdnsbrowse: the TC100 cameras of the local network, from one DNS-SD browse (P36-05, the fleet page).
 *
 * Sends one mDNS query "_http._tcp.local PTR" from an ephemeral port (legacy unicast, RFC 6762 section 6.7: each
 * responder answers this socket directly) to 224.0.0.251:5353 and reads the answers for -t milliseconds (default
 * 1500). An answer counts when it carries the TXT record "model=TC100" that tc100-mdnsd -s -v gives (MDNS_SERVICES=1 and
 * MDNS_INFO=1, the default); its sender's address is the camera's. Prints a JSON array on standard output:
 *   [{"host":"ipcam1","ip":"192.168.x.y","port":80,"fw":"3.5.0-rc7","load":"0.42","up":"3600","rssi":"-51"}, ...]
 * fields missing from an older camera are empty strings. At most 32 cameras; nothing is resolved by name, nothing is
 * kept. Names come from the packet (mdns_pkt.h of src/mdnsd, the parser the responder uses): bounded, compression
 * loops refused.
 *
 *   tc100-mdnsbrowse [-t MS] [-i A.B.C.D] [-d A.B.C.D:PORT]
 *     -i: the address of the interface to send from (default: the route); -d: ask that address instead of the mDNS group
 *     (host tests: a fake responder on 127.0.0.1)
 * Exit: 0 (also when no camera answered), 2 usage, 3 network error.
 */
#define _GNU_SOURCE
#include <arpa/inet.h>
#include <errno.h>
#include <netinet/in.h>
#include <poll.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <time.h>
#include <unistd.h>

#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wunused-function"	/* the responder's half of the shared packet code */
#include "../mdnsd/mdns_pkt.h"
#pragma GCC diagnostic pop

#define MAXCAM 32
#define SVC "_http._tcp.local"

struct cam { unsigned int ip; int port; char host[64], fw[40], load[16], up[16], rssi[8], mem[12], drop[12]; };
static struct cam cams[MAXCAM];
static int ncam;

static long long now_ms(void)
{
	struct timespec t;

	clock_gettime(CLOCK_MONOTONIC, &t);
	return (long long)t.tv_sec * 1000 + t.tv_nsec / 1000000;
}

static void put_json(const char *s)
{
	putchar('"');
	for (; *s; s++) {
		unsigned char c = (unsigned char)*s;

		if (c == '"' || c == '\\') printf("\\%c", c);
		else if (c < 0x20 || c > 0x7e) printf("\\u%04x", c);
		else putchar(c);
	}
	putchar('"');
}

/* kv = key + value: the value into dst (cut to its size) */
static void field(const char *kv, const char *key, char *dst, size_t max)
{
	size_t kl = strlen(key), vl;

	if (strncmp(kv, key, kl)) return;
	vl = strlen(kv + kl);
	if (vl >= max) vl = max - 1;
	memcpy(dst, kv + kl, vl);
	dst[vl] = 0;
}

/* one TXT rdata: "key=value" strings; the camera's fields */
static int txt_fields(const unsigned char *d, int n, struct cam *c)
{
	int i = 0, tc100 = 0;

	while (i < n) {
		int l = d[i++];
		char kv[96];

		if (l > n - i) return 0;
		if (l >= (int)sizeof kv) { i += l; continue; }
		memcpy(kv, d + i, (size_t)l);
		kv[l] = 0;
		i += l;
		if (!strcmp(kv, "model=TC100")) tc100 = 1;
		field(kv, "fw=", c->fw, sizeof c->fw);
		field(kv, "load=", c->load, sizeof c->load);
		field(kv, "up=", c->up, sizeof c->up);
		field(kv, "rssi=", c->rssi, sizeof c->rssi);
		field(kv, "mem=", c->mem, sizeof c->mem);
		field(kv, "drop=", c->drop, sizeof c->drop);
	}
	return tc100;
}

/* one answer packet from src: a camera when it has the TC100 TXT; the SRV gives the port and the host name */
static void take(const unsigned char *q, int qn, unsigned int src)
{
	struct cam c;
	int p = 12, nq, nr, tc100 = 0;
	char name[256];

	if (qn < 12 || !(q[2] & 0x80)) return;			/* not a response */
	nq = q[4] << 8 | q[5];
	nr = (q[6] << 8 | q[7]) + (q[8] << 8 | q[9]) + (q[10] << 8 | q[11]);
	memset(&c, 0, sizeof c);
	c.ip = src;
	c.port = 80;
	for (int i = 0; i < nq; i++) {
		if (mdns_get_name(q, qn, &p, name, sizeof name) < 0 || p + 4 > qn) return;
		p += 4;
	}
	for (int i = 0; i < nr && i < 64; i++) {
		int type, rdl;

		if (mdns_get_name(q, qn, &p, name, sizeof name) < 0 || p + 10 > qn) return;
		type = q[p] << 8 | q[p + 1];
		rdl = q[p + 8] << 8 | q[p + 9];
		p += 10;
		if (rdl > qn - p) return;
		if (type == 16 && txt_fields(q + p, rdl, &c)) tc100 = 1;		/* TXT */
		else if (type == 33 && rdl >= 7) {					/* SRV: prio, weight, port, target */
			int t = p + 6;
			char tgt[256];

			c.port = q[p + 4] << 8 | q[p + 5];
			if (mdns_get_name(q, qn, &t, tgt, sizeof tgt) > 0) {
				char *dot = strstr(tgt, ".local");

				if (dot) *dot = 0;
				tgt[sizeof c.host - 1] = 0;	/* a host label is 63 bytes at most */
				memcpy(c.host, tgt, strlen(tgt) + 1);
			}
		}
		p += rdl;
	}
	if (!tc100) return;
	for (int i = 0; i < ncam; i++)
		if (cams[i].ip == c.ip) { cams[i] = c; return; }	/* the same camera twice: the latest answer */
	if (ncam < MAXCAM) cams[ncam++] = c;
}

int main(int argc, char **argv)
{
	unsigned char q[512], pkt[1500];
	struct sockaddr_in dst = { 0 }, from;
	struct in_addr ifa = { 0 };
	int ms = 1500, s, n = 0, opt, dport = 5353;
	struct in_addr dhost = { 0 };
	long long end;
	unsigned char ttl = 255;

	while ((opt = getopt(argc, argv, "t:i:d:")) != -1) {
		if (opt == 't') { ms = atoi(optarg); if (ms < 100 || ms > 10000) return 2; }
		else if (opt == 'i') { if (!inet_aton(optarg, &ifa)) return 2; }
		else if (opt == 'd') {
			char h[32], *c = strchr(optarg, ':');

			if (!c || c - optarg >= (int)sizeof h) return 2;
			memcpy(h, optarg, (size_t)(c - optarg));
			h[c - optarg] = 0;
			dport = atoi(c + 1);
			if (!inet_aton(h, &dhost) || dport < 1 || dport > 65535) return 2;
		}
		else return 2;
	}
	s = socket(AF_INET, SOCK_DGRAM, 0);
	if (s < 0) return 3;
	setsockopt(s, IPPROTO_IP, IP_MULTICAST_TTL, &ttl, sizeof ttl);
	if (ifa.s_addr) setsockopt(s, IPPROTO_IP, IP_MULTICAST_IF, &ifa, sizeof ifa);
	/* the query: id 0x7c64, one question _http._tcp.local PTR IN */
	memset(q, 0, 12);
	q[0] = 0x7c; q[1] = 0x64; q[5] = 1;
	n = mdns_put_dotted(q, 12, (int)sizeof q - 4, SVC);
	if (n < 0) return 3;
	q[n++] = 0; q[n++] = 12; q[n++] = 0; q[n++] = 1;
	dst.sin_family = AF_INET;
	dst.sin_port = htons((unsigned short)dport);
	dst.sin_addr.s_addr = dhost.s_addr ? dhost.s_addr : htonl(0xe00000fbu);
	if (sendto(s, q, (size_t)n, 0, (struct sockaddr *)&dst, sizeof dst) < 0) { close(s); return 3; }
	end = now_ms() + ms;
	for (;;) {
		struct pollfd pf = { s, POLLIN, 0 };
		long long left = end - now_ms();
		socklen_t fl = sizeof from;
		ssize_t r;

		if (left <= 0) break;
		if (poll(&pf, 1, (int)left) <= 0) continue;
		r = recvfrom(s, pkt, sizeof pkt, 0, (struct sockaddr *)&from, &fl);
		if (r > 0 && from.sin_port == htons((unsigned short)dport)) take(pkt, (int)r, from.sin_addr.s_addr);
	}
	close(s);
	putchar('[');
	for (int i = 0; i < ncam; i++) {
		struct in_addr a = { cams[i].ip };

		printf("%s{\"host\":", i ? "," : "");
		put_json(cams[i].host);
		printf(",\"ip\":\"%s\",\"port\":%d,\"fw\":", inet_ntoa(a), cams[i].port);
		put_json(cams[i].fw);
		printf(",\"load\":");
		put_json(cams[i].load);
		printf(",\"up\":");
		put_json(cams[i].up);
		printf(",\"rssi\":");
		put_json(cams[i].rssi);
		printf(",\"mem\":");
		put_json(cams[i].mem);
		printf(",\"drop\":");
		put_json(cams[i].drop);
		putchar('}');
	}
	printf("]\n");
	return 0;
}
