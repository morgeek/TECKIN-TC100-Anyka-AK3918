/*
 * wgctl: the WireGuard helper of the TC100 (owner's decisions of 2026-12-09: WireGuard built into the 6.18 kernel, this
 * small tool instead of iproute2, the camera dials its peer; docs/linux-port/upgrade-3.5/wireguard.md).
 *
 *   wgctl genkey                 a new private key (32 random bytes, X25519 clamped), base64, on standard output
 *   wgctl pubkey                 the public key of the private key read on standard input (base64 in, base64 out)
 *   wgctl up CONF                create the link (WG_IFACE, default wg0) when missing, then load the private key, the
 *                                listen port and the peers of CONF into it (WG_CMD_SET_DEVICE, peers replaced). The
 *                                address, the MTU and "link up" are set by controlscripts/wireguard with busybox ip.
 *   wgctl down [IFACE]           remove the link
 *   wgctl show [IFACE]           key=value lines for the web page and the status: the public key, the listen port and,
 *                                per peer, its public key, endpoint, seconds since the last handshake, bytes in and
 *                                out. Never the private key.
 *   wgctl --check CONF           parse CONF only: "ok peers=N" or an error (exit 3), nothing sent to the kernel
 *   wgctl --dump-set CONF        the WG_CMD_SET_DEVICE message for CONF in hex (host tests; no kernel needed)
 *
 * CONF is a KEY=VALUE file (config/wireguard.conf, 0600): WG_IFACE, WG_LISTEN_PORT (0 or empty = any), WG_PRIVATE_KEY
 * (base64), and for N = 1..8: WG_PEERN_PUBKEY (base64, the peer is skipped when empty), WG_PEERN_PSK (optional base64),
 * WG_PEERN_ALLOWED ("a.b.c.d/n" list, spaces or commas), WG_PEERN_ENDPOINT ("host:port", empty when the peer dials in),
 * WG_PEERN_KEEPALIVE (seconds, 0 = off). Other keys (WG_ENABLE, WG_ADDRESS, WG_MTU, WG_PEERN_NAME) belong to the
 * control script and the page and are ignored here. IPv4 only, as the camera.
 *
 * Exit: 0 done, 2 usage, 3 bad configuration or key, 4 kernel or network error. Keys never reach a command line: the
 * private key comes from the file or standard input. X25519 is Monocypher's (src/sigcheck, vendored unchanged).
 */
#include <errno.h>
#include <fcntl.h>
#include <netdb.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include <arpa/inet.h>
#include <net/if.h>
#include <netinet/in.h>
#include <sys/random.h>
#include <sys/socket.h>
#include <linux/netlink.h>
#include <linux/rtnetlink.h>
#include <linux/genetlink.h>
#include "../sigcheck/monocypher.h"

/* include/uapi/linux/wireguard.h (stable ABI since 5.6), written out so the camera's sysroot needs no new header */
#define WG_GENL_NAME "wireguard"
#define WG_GENL_VERSION 1
enum { WG_CMD_GET_DEVICE, WG_CMD_SET_DEVICE };
enum { WGDEVICE_F_REPLACE_PEERS = 1 };
enum { WGDEVICE_A_UNSPEC, WGDEVICE_A_IFINDEX, WGDEVICE_A_IFNAME, WGDEVICE_A_PRIVATE_KEY, WGDEVICE_A_PUBLIC_KEY,
       WGDEVICE_A_FLAGS, WGDEVICE_A_LISTEN_PORT, WGDEVICE_A_FWMARK, WGDEVICE_A_PEERS };
enum { WGPEER_F_REMOVE_ME = 1, WGPEER_F_REPLACE_ALLOWEDIPS = 2 };
enum { WGPEER_A_UNSPEC, WGPEER_A_PUBLIC_KEY, WGPEER_A_PRESHARED_KEY, WGPEER_A_FLAGS, WGPEER_A_ENDPOINT,
       WGPEER_A_PERSISTENT_KEEPALIVE_INTERVAL, WGPEER_A_LAST_HANDSHAKE_TIME, WGPEER_A_RX_BYTES, WGPEER_A_TX_BYTES,
       WGPEER_A_ALLOWEDIPS, WGPEER_A_PROTOCOL_VERSION };
enum { WGALLOWEDIP_A_UNSPEC, WGALLOWEDIP_A_FAMILY, WGALLOWEDIP_A_IPADDR, WGALLOWEDIP_A_CIDR_MASK };

#define KEYLEN 32
#define MAX_PEERS 8
#define MAX_ALLOWED 8
#define MSG_MAX 4096

struct allowed { uint32_t addr; uint8_t cidr; };	/* addr in network order */
struct peer {
	uint8_t pub[KEYLEN], psk[KEYLEN];
	int has_psk;
	struct allowed ips[MAX_ALLOWED];
	int n_ips;
	char endpoint[128];
	unsigned keepalive;
};
struct conf {
	char ifname[IFNAMSIZ];
	uint8_t priv[KEYLEN];
	int has_priv;
	unsigned port;
	struct peer peers[MAX_PEERS];
	int n_peers;
};

static void wipe(void *p, size_t n) { crypto_wipe(p, n); }

/* ------------------------------------------------------------------------------------------------- base64 (keys) */
static const char B64[] = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";

static void b64_key(const uint8_t k[KEYLEN], char out[45])
{
	int i, o = 0;
	uint32_t v;

	for (i = 0; i < 30; i += 3) {
		v = (uint32_t)k[i] << 16 | (uint32_t)k[i + 1] << 8 | k[i + 2];
		out[o++] = B64[v >> 18 & 63]; out[o++] = B64[v >> 12 & 63]; out[o++] = B64[v >> 6 & 63]; out[o++] = B64[v & 63];
	}
	v = (uint32_t)k[30] << 16 | (uint32_t)k[31] << 8;
	out[o++] = B64[v >> 18 & 63]; out[o++] = B64[v >> 12 & 63]; out[o++] = B64[v >> 6 & 63]; out[o++] = '=';
	out[o] = 0;
}

static int b64_val(int c)
{
	const char *p = c ? strchr(B64, c) : NULL;

	return p ? (int)(p - B64) : -1;
}

/* exactly 44 characters ending in one '=': 32 bytes; 0 or -1 */
static int key_b64(const char *s, uint8_t k[KEYLEN])
{
	int i, o = 0, a, b, c, d;
	uint32_t v;

	if (strlen(s) != 44 || s[43] != '=' || s[42] == '=') return -1;
	for (i = 0; i < 40; i += 4) {
		a = b64_val(s[i]); b = b64_val(s[i + 1]); c = b64_val(s[i + 2]); d = b64_val(s[i + 3]);
		if ((a | b | c | d) < 0) return -1;
		v = (uint32_t)a << 18 | (uint32_t)b << 12 | (uint32_t)c << 6 | (uint32_t)d;
		k[o++] = v >> 16; k[o++] = v >> 8; k[o++] = v;
	}
	a = b64_val(s[40]); b = b64_val(s[41]); c = b64_val(s[42]);
	if ((a | b | c) < 0 || (c & 3)) return -1;		/* the two spare bits must be zero (canonical form) */
	v = (uint32_t)a << 18 | (uint32_t)b << 12 | (uint32_t)c << 6;
	k[o++] = v >> 16; k[o++] = v >> 8;
	return 0;
}

/* ---------------------------------------------------------------------------------------------- configuration */
static char *trim(char *s)
{
	char *e;

	while (*s == ' ' || *s == '\t') s++;
	e = s + strlen(s);
	while (e > s && (e[-1] == ' ' || e[-1] == '\t' || e[-1] == '\r' || e[-1] == '\n')) *--e = 0;
	if (e - s >= 2 && ((*s == '"' && e[-1] == '"') || (*s == '\'' && e[-1] == '\''))) { e[-1] = 0; s++; }
	return s;
}

static int parse_uint(const char *s, unsigned max, unsigned *out)
{
	unsigned long v;
	char *e;

	if (!*s) { *out = 0; return 0; }
	if (*s < '0' || *s > '9') return -1;
	errno = 0;
	v = strtoul(s, &e, 10);
	if (errno || *e || v > max) return -1;
	*out = (unsigned)v;
	return 0;
}

/* "10.99.0.3/32, 192.168.77.0/24": 0 or -1 */
static int parse_allowed(char *s, struct peer *p)
{
	char *tok, *save = NULL, *slash;
	struct in_addr a;
	unsigned cidr;

	p->n_ips = 0;
	for (tok = strtok_r(s, " ,\t", &save); tok; tok = strtok_r(NULL, " ,\t", &save)) {
		if (p->n_ips >= MAX_ALLOWED) return -1;
		slash = strchr(tok, '/');
		if (!slash) return -1;
		*slash = 0;
		if (inet_pton(AF_INET, tok, &a) != 1 || parse_uint(slash + 1, 32, &cidr) || !slash[1]) return -1;
		p->ips[p->n_ips].addr = a.s_addr;
		p->ips[p->n_ips].cidr = (uint8_t)cidr;
		p->n_ips++;
	}
	return 0;
}

/* why: a short reason for the error line; 0 or -1 */
static int load_conf(const char *path, struct conf *c, const char **why)
{
	FILE *f = fopen(path, "r");
	char line[512], *k, *v, *eq;
	struct peer tmp[MAX_PEERS];
	int i, set[MAX_PEERS] = { 0 }, rc = -1;

	memset(c, 0, sizeof *c);
	memset(tmp, 0, sizeof tmp);
	strcpy(c->ifname, "wg0");
	if (!f) { *why = "cannot read the configuration"; return -1; }
	while (fgets(line, sizeof line, f)) {
		k = trim(line);
		if (!*k || *k == '#') continue;
		eq = strchr(k, '=');
		if (!eq) continue;
		*eq = 0;
		v = trim(eq + 1);
		k = trim(k);
		if (!strcmp(k, "WG_IFACE")) {
			if (!*v || strlen(v) >= IFNAMSIZ || strspn(v, "abcdefghijklmnopqrstuvwxyz0123456789") != strlen(v)) {
				*why = "WG_IFACE: a short lower-case name"; goto out;
			}
			strcpy(c->ifname, v);
		} else if (!strcmp(k, "WG_LISTEN_PORT")) {
			if (parse_uint(v, 65535, &c->port)) { *why = "WG_LISTEN_PORT: 0 to 65535"; goto out; }
		} else if (!strcmp(k, "WG_PRIVATE_KEY")) {
			if (*v && key_b64(v, c->priv)) { *why = "WG_PRIVATE_KEY: not a WireGuard key"; goto out; }
			c->has_priv = *v != 0;
		} else if (!strncmp(k, "WG_PEER", 7) && k[7] >= '1' && k[7] <= '8' && k[8] == '_') {
			struct peer *p = &tmp[k[7] - '1'];
			const char *f2 = k + 9;

			if (!strcmp(f2, "PUBKEY")) {
				if (*v && key_b64(v, p->pub)) { *why = "a peer public key is not a WireGuard key"; goto out; }
				set[k[7] - '1'] = *v != 0;
			} else if (!strcmp(f2, "PSK")) {
				if (*v && key_b64(v, p->psk)) { *why = "a peer preshared key is not a WireGuard key"; goto out; }
				p->has_psk = *v != 0;
			} else if (!strcmp(f2, "ALLOWED")) {
				if (parse_allowed(v, p)) { *why = "a peer allowed address is not a.b.c.d/n (8 at most)"; goto out; }
			} else if (!strcmp(f2, "ENDPOINT")) {
				if (strlen(v) >= sizeof p->endpoint) { *why = "a peer endpoint is too long"; goto out; }
				if (*v && (!strrchr(v, ':') || !strrchr(v, ':')[1])) { *why = "a peer endpoint is not host:port"; goto out; }
				strcpy(p->endpoint, v);
			} else if (!strcmp(f2, "KEEPALIVE")) {
				if (parse_uint(v, 65535, &p->keepalive)) { *why = "a peer keepalive is not 0 to 65535"; goto out; }
			}
		}
	}
	for (i = 0; i < MAX_PEERS; i++)
		if (set[i]) c->peers[c->n_peers++] = tmp[i];
	rc = 0;
out:
	wipe(tmp, sizeof tmp);
	wipe(line, sizeof line);
	fclose(f);
	if (rc) wipe(c, sizeof *c);
	return rc;
}

/* "host:port" -> IPv4 sockaddr (getaddrinfo, the DNS of the camera); 0 or -1 */
static int resolve(const char *ep, struct sockaddr_in *sa)
{
	char host[128], *colon;
	struct addrinfo hints, *res = NULL;
	unsigned port;

	strcpy(host, ep);
	colon = strrchr(host, ':');
	*colon = 0;
	if (parse_uint(colon + 1, 65535, &port) || !port) return -1;
	memset(&hints, 0, sizeof hints);
	hints.ai_family = AF_INET;
	hints.ai_socktype = SOCK_DGRAM;
	if (getaddrinfo(host, NULL, &hints, &res) || !res) return -1;
	memcpy(sa, res->ai_addr, sizeof *sa);
	sa->sin_port = htons((uint16_t)port);
	freeaddrinfo(res);
	return 0;
}

/* ------------------------------------------------------------------------------------------------------ netlink */
struct msg { uint8_t buf[MSG_MAX]; size_t len; int err; };

static struct nlattr *put(struct msg *m, uint16_t type, const void *data, size_t n)
{
	struct nlattr *a;
	size_t total = NLA_ALIGN(NLA_HDRLEN + n);

	if (m->err || m->len + total > sizeof m->buf) { m->err = 1; return NULL; }
	a = (struct nlattr *)(m->buf + m->len);
	a->nla_type = type;
	a->nla_len = (uint16_t)(NLA_HDRLEN + n);
	if (n) memcpy((uint8_t *)a + NLA_HDRLEN, data, n);
	memset((uint8_t *)a + NLA_HDRLEN + n, 0, total - NLA_HDRLEN - n);
	m->len += total;
	return a;
}

static void put_u16(struct msg *m, uint16_t t, uint16_t v) { put(m, t, &v, 2); }
static void put_u32(struct msg *m, uint16_t t, uint32_t v) { put(m, t, &v, 4); }
static void put_str(struct msg *m, uint16_t t, const char *s) { put(m, t, s, strlen(s) + 1); }
static size_t nest_start(struct msg *m, uint16_t t) { size_t o = m->len; put(m, t | NLA_F_NESTED, NULL, 0); return o; }
static void nest_end(struct msg *m, size_t o)
{
	if (!m->err) ((struct nlattr *)(m->buf + o))->nla_len = (uint16_t)(m->len - o);
}

/* the attributes of WG_CMD_SET_DEVICE (after the generic netlink header); endpoints resolved; 0 or -1 */
static int build_set(struct msg *m, const struct conf *c, int resolve_endpoints, const char **why)
{
	size_t peers, peer, ips, ip;
	int i, j;

	put_str(m, WGDEVICE_A_IFNAME, c->ifname);
	if (c->has_priv) put(m, WGDEVICE_A_PRIVATE_KEY, c->priv, KEYLEN);
	put_u16(m, WGDEVICE_A_LISTEN_PORT, (uint16_t)c->port);
	put_u32(m, WGDEVICE_A_FLAGS, WGDEVICE_F_REPLACE_PEERS);
	peers = nest_start(m, WGDEVICE_A_PEERS);
	for (i = 0; i < c->n_peers; i++) {
		const struct peer *p = &c->peers[i];

		peer = nest_start(m, (uint16_t)i);
		put(m, WGPEER_A_PUBLIC_KEY, p->pub, KEYLEN);
		if (p->has_psk) put(m, WGPEER_A_PRESHARED_KEY, p->psk, KEYLEN);
		put_u32(m, WGPEER_A_FLAGS, WGPEER_F_REPLACE_ALLOWEDIPS);
		if (p->endpoint[0]) {
			struct sockaddr_in sa;

			memset(&sa, 0, sizeof sa);
			if (resolve_endpoints) {
				if (resolve(p->endpoint, &sa)) { *why = "a peer endpoint does not resolve"; return -1; }
			} else {	/* --dump-set: a literal address only, nothing looked up */
				char h[128], *colon;
				unsigned port;

				strcpy(h, p->endpoint);
				colon = strrchr(h, ':');
				*colon = 0;
				sa.sin_family = AF_INET;
				if (inet_pton(AF_INET, h, &sa.sin_addr) != 1 || parse_uint(colon + 1, 65535, &port) || !port) {
					*why = "a peer endpoint is not a.b.c.d:port"; return -1;
				}
				sa.sin_port = htons((uint16_t)port);
			}
			put(m, WGPEER_A_ENDPOINT, &sa, sizeof sa);
		}
		put_u16(m, WGPEER_A_PERSISTENT_KEEPALIVE_INTERVAL, (uint16_t)p->keepalive);
		ips = nest_start(m, WGPEER_A_ALLOWEDIPS);
		for (j = 0; j < p->n_ips; j++) {
			ip = nest_start(m, (uint16_t)j);
			put_u16(m, WGALLOWEDIP_A_FAMILY, AF_INET);
			put(m, WGALLOWEDIP_A_IPADDR, &p->ips[j].addr, 4);
			put(m, WGALLOWEDIP_A_CIDR_MASK, &p->ips[j].cidr, 1);
			nest_end(m, ip);
		}
		nest_end(m, ips);
		nest_end(m, peer);
	}
	nest_end(m, peers);
	if (m->err) { *why = "the configuration does not fit one message"; return -1; }
	return 0;
}

static int nl_open(int proto)
{
	struct sockaddr_nl sa;
	int fd = socket(AF_NETLINK, SOCK_RAW | SOCK_CLOEXEC, proto);

	if (fd < 0) return -1;
	memset(&sa, 0, sizeof sa);
	sa.nl_family = AF_NETLINK;
	if (bind(fd, (struct sockaddr *)&sa, sizeof sa)) { close(fd); return -1; }
	return fd;
}

/* send header + payload; read until the ACK (or, with cb, the DONE of a dump); 0 or -errno */
static int nl_talk(int fd, uint16_t type, uint16_t flags, const void *fixed, size_t flen, const struct msg *attrs,
		   int (*cb)(const struct nlmsghdr *, void *), void *arg)
{
	static uint32_t seq = 1;
	uint8_t out[MSG_MAX + 64], in[16384];
	struct nlmsghdr *h = (struct nlmsghdr *)out;
	struct sockaddr_nl to;
	size_t len = NLMSG_HDRLEN + NLMSG_ALIGN(flen) + (attrs ? attrs->len : 0);
	ssize_t r;

	if (len > sizeof out) return -EMSGSIZE;
	memset(out, 0, sizeof out);
	h->nlmsg_len = (uint32_t)len;
	h->nlmsg_type = type;
	h->nlmsg_flags = (uint16_t)(NLM_F_REQUEST | NLM_F_ACK | flags);
	h->nlmsg_seq = ++seq;
	memcpy(out + NLMSG_HDRLEN, fixed, flen);
	if (attrs) memcpy(out + NLMSG_HDRLEN + NLMSG_ALIGN(flen), attrs->buf, attrs->len);
	memset(&to, 0, sizeof to);
	to.nl_family = AF_NETLINK;
	if (sendto(fd, out, len, 0, (struct sockaddr *)&to, sizeof to) < 0) return -errno;
	wipe(out, sizeof out);		/* the private key was in it */
	for (;;) {
		struct nlmsghdr *rh;
		int left;

		r = recv(fd, in, sizeof in, 0);
		if (r < 0) { if (errno == EINTR) continue; return -errno; }
		left = (int)r;
		for (rh = (struct nlmsghdr *)in; NLMSG_OK(rh, left); rh = NLMSG_NEXT(rh, left)) {
			if (rh->nlmsg_seq != seq) continue;
			if (rh->nlmsg_type == NLMSG_ERROR) {
				const struct nlmsgerr *e = NLMSG_DATA(rh);

				return e->error;	/* 0 = the ACK */
			}
			if (rh->nlmsg_type == NLMSG_DONE) return 0;
			if (cb && cb(rh, arg)) return -EPROTO;
		}
	}
}

/* attribute walk of a payload */
#define FOR_ATTR(a, start, n) \
	for (a = (const struct nlattr *)(start); (size_t)((const uint8_t *)a - (const uint8_t *)(start)) + NLA_HDRLEN <= (n) && \
	     a->nla_len >= NLA_HDRLEN && (size_t)((const uint8_t *)a - (const uint8_t *)(start)) + a->nla_len <= (n); \
	     a = (const struct nlattr *)((const uint8_t *)a + NLA_ALIGN(a->nla_len)))
#define ATTR_DATA(a) ((const uint8_t *)(a) + NLA_HDRLEN)
#define ATTR_LEN(a) ((size_t)(a)->nla_len - NLA_HDRLEN)
#define ATTR_TYPE(a) ((a)->nla_type & NLA_TYPE_MASK)

static int family_cb(const struct nlmsghdr *h, void *arg)
{
	const struct nlattr *a;
	size_t n = h->nlmsg_len - NLMSG_HDRLEN - GENL_HDRLEN;

	FOR_ATTR(a, (const uint8_t *)NLMSG_DATA(h) + GENL_HDRLEN, n)
		if (ATTR_TYPE(a) == CTRL_ATTR_FAMILY_ID && ATTR_LEN(a) >= 2) memcpy(arg, ATTR_DATA(a), 2);
	return 0;
}

static int genl_family(int fd)
{
	struct genlmsghdr g = { CTRL_CMD_GETFAMILY, 1, 0 };
	struct msg m;
	uint16_t id = 0;
	int r;

	memset(&m, 0, sizeof m);
	put_str(&m, CTRL_ATTR_FAMILY_NAME, WG_GENL_NAME);
	r = nl_talk(fd, GENL_ID_CTRL, 0, &g, sizeof g, &m, family_cb, &id);
	return r < 0 ? r : (id ? id : -ENOENT);
}

static int link_create(const char *ifname)
{
	struct ifinfomsg ifi;
	struct msg m;
	size_t li;
	int fd = nl_open(NETLINK_ROUTE), r;

	if (fd < 0) return -errno;
	memset(&ifi, 0, sizeof ifi);
	ifi.ifi_family = AF_UNSPEC;
	memset(&m, 0, sizeof m);
	put_str(&m, IFLA_IFNAME, ifname);
	li = nest_start(&m, IFLA_LINKINFO);
	put_str(&m, IFLA_INFO_KIND, "wireguard");
	nest_end(&m, li);
	r = nl_talk(fd, RTM_NEWLINK, NLM_F_CREATE | NLM_F_EXCL, &ifi, sizeof ifi, &m, NULL, NULL);
	close(fd);
	return r == -EEXIST ? 0 : r;
}

static int link_delete(const char *ifname)
{
	struct ifinfomsg ifi;
	struct msg m;
	int fd = nl_open(NETLINK_ROUTE), r;

	if (fd < 0) return -errno;
	memset(&ifi, 0, sizeof ifi);
	ifi.ifi_family = AF_UNSPEC;
	memset(&m, 0, sizeof m);
	put_str(&m, IFLA_IFNAME, ifname);
	r = nl_talk(fd, RTM_DELLINK, 0, &ifi, sizeof ifi, &m, NULL, NULL);
	close(fd);
	return r == -ENODEV ? 0 : r;
}

/* --------------------------------------------------------------------------------------------------------- show */
static void show_peer(const uint8_t *p, size_t n)
{
	const struct nlattr *a;
	char b64[45], ep[64] = "";
	long long hs = 0;
	unsigned long long rx = 0, tx = 0;
	int have_key = 0;
	uint8_t key[KEYLEN];

	FOR_ATTR(a, p, n) {
		switch (ATTR_TYPE(a)) {
		case WGPEER_A_PUBLIC_KEY: if (ATTR_LEN(a) == KEYLEN) { memcpy(key, ATTR_DATA(a), KEYLEN); have_key = 1; } break;
		case WGPEER_A_ENDPOINT:
			if (ATTR_LEN(a) >= sizeof(struct sockaddr_in)) {
				struct sockaddr_in sa;
				char ip[INET_ADDRSTRLEN];

				memcpy(&sa, ATTR_DATA(a), sizeof sa);
				if (sa.sin_family == AF_INET && inet_ntop(AF_INET, &sa.sin_addr, ip, sizeof ip))
					snprintf(ep, sizeof ep, "%s:%u", ip, ntohs(sa.sin_port));
			}
			break;
		case WGPEER_A_LAST_HANDSHAKE_TIME: if (ATTR_LEN(a) >= 8) { int64_t s; memcpy(&s, ATTR_DATA(a), 8); hs = s; } break;
		case WGPEER_A_RX_BYTES: if (ATTR_LEN(a) == 8) memcpy(&rx, ATTR_DATA(a), 8); break;
		case WGPEER_A_TX_BYTES: if (ATTR_LEN(a) == 8) memcpy(&tx, ATTR_DATA(a), 8); break;
		}
	}
	if (!have_key) return;
	b64_key(key, b64);
	printf("peer=%s\n", b64);
	printf("peer_endpoint=%s\n", ep);
	printf("peer_handshake_ago=%lld\n", hs > 0 ? (long long)time(NULL) - hs : -1LL);
	printf("peer_rx=%llu\npeer_tx=%llu\n", rx, tx);
}

static int show_cb(const struct nlmsghdr *h, void *arg)
{
	const struct nlattr *a, *p;
	size_t n = h->nlmsg_len - NLMSG_HDRLEN - GENL_HDRLEN;
	char b64[45];

	(void)arg;
	FOR_ATTR(a, (const uint8_t *)NLMSG_DATA(h) + GENL_HDRLEN, n) {
		switch (ATTR_TYPE(a)) {
		case WGDEVICE_A_PUBLIC_KEY:
			if (ATTR_LEN(a) == KEYLEN) { b64_key(ATTR_DATA(a), b64); printf("public_key=%s\n", b64); }
			break;
		case WGDEVICE_A_LISTEN_PORT:
			if (ATTR_LEN(a) == 2) { uint16_t v; memcpy(&v, ATTR_DATA(a), 2); printf("listen_port=%u\n", v); }
			break;
		case WGDEVICE_A_PEERS:
			FOR_ATTR(p, ATTR_DATA(a), ATTR_LEN(a)) show_peer(ATTR_DATA(p), ATTR_LEN(p));
			break;
		}	/* WGDEVICE_A_PRIVATE_KEY is never printed */
	}
	return 0;
}

static int cmd_show(const char *ifname)
{
	struct genlmsghdr g = { WG_CMD_GET_DEVICE, WG_GENL_VERSION, 0 };
	struct msg m;
	int fd = nl_open(NETLINK_GENERIC), fam, r;

	if (fd < 0) { fprintf(stderr, "wgctl: netlink: %s\n", strerror(errno)); return 4; }
	fam = genl_family(fd);
	if (fam < 0) { printf("state=absent\n"); close(fd); return 4; }	/* no WireGuard in this kernel */
	memset(&m, 0, sizeof m);
	put_str(&m, WGDEVICE_A_IFNAME, ifname);
	printf("interface=%s\n", ifname);
	r = nl_talk(fd, (uint16_t)fam, NLM_F_DUMP, &g, sizeof g, &m, show_cb, NULL);
	close(fd);
	if (r < 0) { printf("state=down\n"); return r == -ENODEV ? 0 : 4; }
	printf("state=up\n");
	return 0;
}

/* ---------------------------------------------------------------------------------------------------- commands */
static int cmd_up(const char *path)
{
	struct conf c;
	struct genlmsghdr g = { WG_CMD_SET_DEVICE, WG_GENL_VERSION, 0 };
	struct msg m;
	const char *why = "";
	int fd, fam, r;

	if (load_conf(path, &c, &why)) { fprintf(stderr, "wgctl: %s\n", why); return 3; }
	if (!c.has_priv) { fprintf(stderr, "wgctl: no WG_PRIVATE_KEY\n"); wipe(&c, sizeof c); return 3; }
	memset(&m, 0, sizeof m);
	if (build_set(&m, &c, 1, &why)) { fprintf(stderr, "wgctl: %s\n", why); wipe(&c, sizeof c); wipe(&m, sizeof m); return 3; }
	r = link_create(c.ifname);
	if (r < 0) {
		fprintf(stderr, "wgctl: cannot create %s: %s\n", c.ifname, strerror(-r));
		wipe(&c, sizeof c); wipe(&m, sizeof m);
		return 4;
	}
	fd = nl_open(NETLINK_GENERIC);
	fam = fd < 0 ? -errno : genl_family(fd);
	r = fam < 0 ? fam : nl_talk(fd, (uint16_t)fam, 0, &g, sizeof g, &m, NULL, NULL);
	if (fd >= 0) close(fd);
	wipe(&c, sizeof c);
	wipe(&m, sizeof m);
	if (r < 0) { fprintf(stderr, "wgctl: cannot configure the link: %s\n", strerror(-r)); return 4; }
	return 0;
}

static int read_key_stdin(uint8_t k[KEYLEN])
{
	char line[128];
	char *s;
	int r;

	if (!fgets(line, sizeof line, stdin)) return -1;
	s = trim(line);
	r = key_b64(s, k);
	wipe(line, sizeof line);
	return r;
}

int main(int argc, char **argv)
{
	uint8_t priv[KEYLEN], pub[KEYLEN];
	char b64[45];

	if (argc < 2) goto usage;
	if (!strcmp(argv[1], "genkey") && argc == 2) {
		if (getrandom(priv, KEYLEN, 0) != KEYLEN) { fprintf(stderr, "wgctl: no random bytes\n"); return 4; }
		priv[0] &= 248; priv[31] = (priv[31] & 127) | 64;	/* X25519 clamping, as wg genkey */
		b64_key(priv, b64);
		puts(b64);
		wipe(priv, sizeof priv); wipe(b64, sizeof b64);
		return 0;
	}
	if (!strcmp(argv[1], "pubkey") && argc == 2) {
		if (read_key_stdin(priv)) { fprintf(stderr, "wgctl: standard input is not a WireGuard key\n"); return 3; }
		crypto_x25519_public_key(pub, priv);
		wipe(priv, sizeof priv);
		b64_key(pub, b64);
		puts(b64);
		return 0;
	}
	if (!strcmp(argv[1], "up") && argc == 3) return cmd_up(argv[2]);
	if (!strcmp(argv[1], "down") && argc <= 3) {
		int r = link_delete(argc == 3 ? argv[2] : "wg0");

		if (r < 0) { fprintf(stderr, "wgctl: cannot remove the link: %s\n", strerror(-r)); return 4; }
		return 0;
	}
	if (!strcmp(argv[1], "show") && argc <= 3) return cmd_show(argc == 3 ? argv[2] : "wg0");
	if ((!strcmp(argv[1], "--check") || !strcmp(argv[1], "--dump-set")) && argc == 3) {
		struct conf c;
		struct msg m;
		const char *why = "";
		size_t i;

		if (load_conf(argv[2], &c, &why)) { printf("error %s\n", why); return 3; }
		if (!strcmp(argv[1], "--check")) { printf("ok peers=%d key=%d\n", c.n_peers, c.has_priv); wipe(&c, sizeof c); return 0; }
		memset(&m, 0, sizeof m);
		if (build_set(&m, &c, 0, &why)) { printf("error %s\n", why); wipe(&c, sizeof c); return 3; }
		for (i = 0; i < m.len; i++) printf("%02x", m.buf[i]);
		putchar('\n');
		wipe(&c, sizeof c); wipe(&m, sizeof m);
		return 0;
	}
usage:
	fprintf(stderr, "usage: wgctl genkey | pubkey | up CONF | down [IFACE] | show [IFACE] | --check CONF | --dump-set CONF\n");
	return 2;
}
