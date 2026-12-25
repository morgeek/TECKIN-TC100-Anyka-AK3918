#include "onvifd.h"

static u_int32_t net_a[MAXNET], net_m[MAXNET];
static int nnet;

long long now_ms(void)
{
	struct timespec t;

	clock_gettime(CLOCK_MONOTONIC, &t);
	return (long long)t.tv_sec * 1000 + t.tv_nsec / 1000000;
}

/* ---- small helpers (no scanf family) ---- */

int num_at(const char *s, int dflt)
{
	long v = 0;
	int d = 0;

	if (!s) return dflt;
	while (*s == ' ') s++;
	while (*s >= '0' && *s <= '9' && d < 9) { v = v * 10 + *s++ - '0'; d++; }
	return d ? (int)v : dflt;
}

void scpy(char *d, size_t n, const char *s)
{
	size_t l = strlen(s);

	if (l >= n) l = n - 1;
	memcpy(d, s, l);
	d[l] = 0;
}

const char *env_or(const char *k, const char *d)
{
	const char *v = getenv(k);

	return v && *v ? v : d;
}

int slurp(const char *path, char *buf, int max)
{
	int f = open(path, O_RDONLY), k = 0;
	long n;

	if (f < 0) return -1;
	while (k < max - 1 && (n = read(f, buf + k, max - 1 - k)) > 0) k += (int)n;
	close(f);
	buf[k] = 0;
	return k;
}

/* "key=value" lines of KEY=VALUE files and of the [section] files of rwconf; sect "" = before the first section.
 * The last match wins (as sed ... | tail -n 1 in the scripts); quotes around a value are dropped. */
static int ini_get(const char *b, const char *sect, const char *key, char *out, int on)
{
	size_t kl = strlen(key), sl = strlen(sect);
	int found = 0, in = sl == 0;
	const char *p = b;

	while (*p) {
		const char *e = strchr(p, '\n'), *s = p;
		size_t ll;

		if (!e) e = p + strlen(p);
		ll = (size_t)(e - p);
		p = *e ? e + 1 : e;
		while (ll && (*s == ' ' || *s == '\t')) { s++; ll--; }
		while (ll && (s[ll - 1] == '\r' || s[ll - 1] == ' ' || s[ll - 1] == '\t')) ll--;
		if (!ll || *s == '#') continue;
		if (*s == '[') {
			in = ll > 2 && s[ll - 1] == ']' && ll - 2 == sl && !memcmp(s + 1, sect, sl);
			continue;
		}
		if (in && ll > kl && !memcmp(s, key, kl) && s[kl] == '=') {
			const char *v = s + kl + 1;
			size_t vl = ll - kl - 1;

			if (vl >= 2 && (v[0] == '"' || v[0] == '\'') && v[vl - 1] == v[0]) { v++; vl -= 2; }
			if (vl >= (size_t)on) vl = on - 1;
			memcpy(out, v, vl);
			out[vl] = 0;
			found = 1;
		}
	}
	return found;
}

/* ---- SHA-1 and Base64 ---- */

static uint32_t rol(uint32_t v, int n) { return v << n | v >> (32 - n); }

static void sha1_block(uint32_t h[5], const unsigned char *p)
{
	uint32_t w[80], a = h[0], b = h[1], c = h[2], d = h[3], e = h[4], f, k, t;
	int i;

	for (i = 0; i < 16; i++) w[i] = (uint32_t)p[4 * i] << 24 | (uint32_t)p[4 * i + 1] << 16 | (uint32_t)p[4 * i + 2] << 8 | p[4 * i + 3];
	for (; i < 80; i++) w[i] = rol(w[i - 3] ^ w[i - 8] ^ w[i - 14] ^ w[i - 16], 1);
	for (i = 0; i < 80; i++) {
		if (i < 20) { f = (b & c) | (~b & d); k = 0x5a827999; }
		else if (i < 40) { f = b ^ c ^ d; k = 0x6ed9eba1; }
		else if (i < 60) { f = (b & c) | (b & d) | (c & d); k = 0x8f1bbcdc; }
		else { f = b ^ c ^ d; k = 0xca62c1d6; }
		t = rol(a, 5) + f + e + k + w[i];
		e = d; d = c; c = rol(b, 30); b = a; a = t;
	}
	h[0] += a; h[1] += b; h[2] += c; h[3] += d; h[4] += e;
}

static void sha1(const unsigned char *d, size_t n, unsigned char out[20])
{
	uint32_t h[5] = { 0x67452301, 0xefcdab89, 0x98badcfe, 0x10325476, 0xc3d2e1f0 };
	unsigned char tail[128];
	size_t i, full = n / 64, rem = n % 64, tl;
	uint64_t bits = (uint64_t)n * 8;

	for (i = 0; i < full; i++) sha1_block(h, d + 64 * i);
	memset(tail, 0, sizeof tail);
	memcpy(tail, d + 64 * full, rem);
	tail[rem] = 0x80;
	tl = rem < 56 ? 64 : 128;
	for (i = 0; i < 8; i++) tail[tl - 1 - i] = (unsigned char)(bits >> (8 * i));
	sha1_block(h, tail);
	if (tl == 128) sha1_block(h, tail + 64);
	for (i = 0; i < 20; i++) out[i] = (unsigned char)(h[i / 4] >> (24 - 8 * (i % 4)));
}

static const char B64[] = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";

static int b64enc(const unsigned char *s, int n, char *o)
{
	int i, k = 0;

	for (i = 0; i < n; i += 3) {
		uint32_t v = (uint32_t)s[i] << 16 | (i + 1 < n ? (uint32_t)s[i + 1] << 8 : 0) | (i + 2 < n ? s[i + 2] : 0);

		o[k++] = B64[v >> 18 & 63];
		o[k++] = B64[v >> 12 & 63];
		o[k++] = i + 1 < n ? B64[v >> 6 & 63] : '=';
		o[k++] = i + 2 < n ? B64[v & 63] : '=';
	}
	o[k] = 0;
	return k;
}

/* returns the decoded length, -1 on a bad character; spaces and newlines are skipped */
static int b64dec(const char *s, int n, unsigned char *o, int max)
{
	uint32_t acc = 0;
	int bits = 0, k = 0;

	for (int i = 0; i < n; i++) {
		const char *q;

		if (s[i] == '=' || s[i] == ' ' || s[i] == '\r' || s[i] == '\n' || s[i] == '\t') continue;
		q = s[i] ? strchr(B64, s[i]) : NULL;
		if (!q) return -1;
		acc = acc << 6 | (uint32_t)(q - B64);
		bits += 6;
		if (bits >= 8) {
			bits -= 8;
			if (k >= max) return -1;
			o[k++] = (unsigned char)(acc >> bits & 255);
		}
	}
	return k;
}

static int ct_eq(const char *a, const char *b)
{
	size_t la = strlen(a), lb = strlen(b), i;
	unsigned char d = la != lb;

	for (i = 0; i < la && i < lb; i++) d |= (unsigned char)(a[i] ^ b[i]);
	return d == 0;
}

/* ---- allowed networks (as src/httpfront) ---- */

void parse_allow(const char *s)
{
	nnet = 0;
	while (s && *s && nnet < MAXNET) {
		u_int32_t a = 0;
		int ok = 1, bits = 32;

		while (*s == ' ') s++;
		if (!*s) break;
		for (int i = 0; i < 4 && ok; i++) {
			int v = 0, d = 0;

			while (*s >= '0' && *s <= '9' && d < 4) { v = v * 10 + *s++ - '0'; d++; }
			if (!d || v > 255) ok = 0;
			a = a << 8 | (u_int32_t)v;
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
			u_int32_t m = bits ? 0xffffffffu << (32 - bits) : 0;

			net_a[nnet] = a & m;
			net_m[nnet] = m;
			nnet++;
		}
		while (*s && *s != ' ') s++;
	}
}

/* network to host order by hand: ntohl() calls __bswapsi2 of libgcc, which the uClibc of the camera does not have */
u_int32_t n2h(u_int32_t v) { return v >> 24 | (v >> 8 & 0xff00) | (v << 8 & 0xff0000) | v << 24; }

int allowed(u_int32_t ip)	/* host order */
{
	if (!nnet || (ip >> 24) == 127) return 1;
	for (int i = 0; i < nnet; i++)
		if ((ip & net_m[i]) == net_a[i]) return 1;
	return 0;
}

/* ---- configuration (start, SIGHUP, and a change of a settings file) ---- */

/* audit 2026-11-24 B3: boot.conf.dist is 23.7 KB and RTSP_LITE_TALK sits at byte 19 177; read into 8 KB it was never seen
 * (ONVIF kept advertising the backchannel with two-way audio off). 64 KB, at least twice the largest .dist file
 * (checked by tests/test_onvifd.py); a file that still fills it is reported (cfg_cut). */
static char cbuf[65536];

static void cfg_cut(const char *path, int n)
{
	if (n >= (int)sizeof cbuf - 1) dprintf(2, "tc100-onvifd: %s is larger than %d bytes: its end is not read\n", path, (int)sizeof cbuf - 1);
}

/* audit 2026-11-24 B1: nothing sends SIGHUP (the password change of the web UI restarts ftp, telnet and rtsp, not this
 * daemon), so the old password stayed valid here until a restart. The settings files are watched instead: user.pwd
 * before every authentication (a new password counts at once), all of them every 2 s in the loop. A file is "changed"
 * when its existence, inode, size or modification time (with nanoseconds) differ from the last look. */
static const char *const cfg_files[NCFG] = { "user.pwd", "rtspserver.conf", "boot.conf", "rtsp.env", "timezone.conf" };
/* [up-privdrop] ct / ctn: the status-change time too (a chgrp or chmod that makes the file readable changes only that).
 * retry: the last load could not read the file (a mode the daemon does not have): looked at again at every poll of the
 * loop (cfg_poll(n, 1)), never at every request, and the unreadable state is not what the signature records. */
static struct { long long mt, mtn, sz, ino, ct, ctn; int ok, retry; } cfg_sig[NCFG];
int cfg_loaded;
/* the last rtspserver.conf that was read without error: a re-read that fails (errno other than ENOENT) uses it, so a
 * moment with the file unreadable never turns the streams, the port and the user into defaults */
static int auth_closed;	/* user.pwd could not be read (not: missing): every authenticated call is refused */
static char rtsp_good[16384];
static int rtsp_good_n = -1;

/* 1: one of the first nf files changed since the last look; the new state is kept */
int cfg_poll(int nf, int retry)
{
	int i, ch = 0;

	for (i = 0; i < nf; i++) {
		char path[200];
		struct stat st;
		long long mt = 0, mtn = 0, sz = -1, ino = 0, ct = 0, ctn = 0;
		int ok;

		snprintf(path, sizeof path, "%s/%s", p_conf, cfg_files[i]);
		ok = stat(path, &st) == 0;
#ifdef __APPLE__
		if (ok) { mt = st.st_mtime; mtn = st.st_mtimespec.tv_nsec; sz = st.st_size; ino = (long long)st.st_ino; ct = st.st_ctime; ctn = st.st_ctimespec.tv_nsec; }
#else
		if (ok) { mt = st.st_mtime; mtn = st.st_mtim.tv_nsec; sz = st.st_size; ino = (long long)st.st_ino; ct = st.st_ctime; ctn = st.st_ctim.tv_nsec; }
#endif
		if (ok != cfg_sig[i].ok || mt != cfg_sig[i].mt || mtn != cfg_sig[i].mtn || sz != cfg_sig[i].sz || ino != cfg_sig[i].ino ||
		    ct != cfg_sig[i].ct || ctn != cfg_sig[i].ctn || (retry && cfg_sig[i].retry))
			ch = 1;
		cfg_sig[i].ok = ok; cfg_sig[i].mt = mt; cfg_sig[i].mtn = mtn; cfg_sig[i].sz = sz; cfg_sig[i].ino = ino;
		cfg_sig[i].ct = ct; cfg_sig[i].ctn = ctn;
	}
	return ch;
}

void load_config(void)
{
	char path[160], v[160];
	int n, i;
	struct stream *m, *s;
	int mainres = 1080;

	/* rtspserver.conf: port, user, the two streams */
	snprintf(path, sizeof path, "%s/rtspserver.conf", p_conf);
	n = slurp(path, cbuf, sizeof cbuf);
	cfg_sig[1].retry = 0;
	if (n < 0 && errno != ENOENT && rtsp_good_n >= 0) {	/* unreadable (not missing): the last good settings stay, tried again */
		memcpy(cbuf, rtsp_good, (size_t)rtsp_good_n + 1);
		n = rtsp_good_n;
		cfg_sig[1].retry = 1;
	} else if (n < 0 && errno != ENOENT) {
		cfg_sig[1].retry = 1;
	} else if (n >= 0 && n < (int)sizeof rtsp_good) {
		memcpy(rtsp_good, cbuf, (size_t)n + 1);
		rtsp_good_n = n;
	}
	cfg_cut(path, n);
	if (n < 0) cbuf[0] = 0;
	G.rtsp_port = ini_get(cbuf, "", "PORT", v, sizeof v) ? num_at(v, 554) : 554;
	if (G.rtsp_port < 1 || G.rtsp_port > 65535) G.rtsp_port = 554;
	if (rtsp_cli) G.rtsp_port = rtsp_cli;
	scpy(G.user, sizeof G.user, ini_get(cbuf, "", "USERNAME", v, sizeof v) && v[0] ? v : "root");

	m = &G.st[0];
	memset(G.st, 0, sizeof G.st);
	scpy(m->name, sizeof m->name, "MainStream");
	scpy(m->rp, sizeof m->rp, "video0_unicast");
	if (ini_get(cbuf, "0", "mainres", v, sizeof v)) mainres = num_at(v, 1080);
	if (mainres == 720 && access(p_scale, F_OK) == 0) { m->w = 1280; m->h = 720; } else { m->w = 1920; m->h = 1080; }
	m->codec = ini_get(cbuf, "0", "codec", v, sizeof v) && (num_at(v, 2) == 0 || num_at(v, 2) == 1) ? 0 : 2;
	m->kbps = ini_get(cbuf, "0", "bps", v, sizeof v) ? num_at(v, 1500) : 1500;
	s = &G.st[1];
	scpy(s->name, sizeof s->name, "SubStream");
	scpy(s->rp, sizeof s->rp, "video1_unicast");
	s->w = 640; s->h = 360;
	s->codec = ini_get(cbuf, "1", "codec", v, sizeof v) && num_at(v, 0) == 2 ? 2 : 0;
	s->kbps = ini_get(cbuf, "1", "bps", v, sizeof v) ? num_at(v, 400) : 400;
	for (i = 0; i < 2; i++) {	/* one rate for both streams, as rtsp-launch.sh passes it */
		const char *sec = i ? "1" : "0";
		int f = ini_get(cbuf, sec, "fps", v, sizeof v) ? num_at(v, 15) : 15, g;

		G.st[i].fps = f == 10 || f == 12 || f == 15 || f == 20 || f == 25 ? f : 15;
		g = ini_get(cbuf, sec, "goplen", v, sizeof v) ? num_at(v, 30) : 30;
		G.st[i].gop = g >= 1 && g <= 300 ? g : 30;
		if (G.st[i].kbps < 32 || G.st[i].kbps > 20000) G.st[i].kbps = i ? 400 : 1500;
	}

	/* boot.conf: sub-stream, audio, backchannel */
	snprintf(path, sizeof path, "%s/boot.conf", p_conf);
	n = slurp(path, cbuf, sizeof cbuf);
	cfg_cut(path, n);
	if (n < 0) cbuf[0] = 0;
	G.sub = 1;
	if (ini_get(cbuf, "", "RTSP_SUBSTREAM", v, sizeof v) && (!strcmp(v, "0") || !strcmp(v, "no") || !strcmp(v, "off") || !strcmp(v, "false"))) G.sub = 0;
	G.audio = 1;
	if (ini_get(cbuf, "", "RTSP_AUDIO", v, sizeof v) && (!strcmp(v, "0") || !strcmp(v, "no") || !strcmp(v, "off") || !strcmp(v, "false"))) G.audio = 0;
	G.talk = 1;
	if (ini_get(cbuf, "", "RTSP_LITE_TALK", v, sizeof v) && (!strcmp(v, "0") || !strcmp(v, "no") || !strcmp(v, "off") || !strcmp(v, "false"))) G.talk = 0;

	/* the RTSP user can be set in rtsp.env (RTSP_USER, what rtsp-launch.sh passes as -u) */
	snprintf(path, sizeof path, "%s/rtsp.env", p_conf);
	n = slurp(path, cbuf, sizeof cbuf);
	cfg_cut(path, n);
	if (n >= 0 && ini_get(cbuf, "", "RTSP_USER", v, sizeof v) && v[0]) scpy(G.user, sizeof G.user, v);

	/* the password: first line of user.pwd, empty or missing = no authentication. On a reload a password is never
	 * dropped to "open" by a file that was emptied 2 s ago or less (a writer between truncating and writing it):
	 * the old one stays and the file is looked at again (cfg_sig[0] forced stale) */
	{
		char np[sizeof G.pass];
		struct stat st;
		int rd_err;

		np[0] = 0;
		snprintf(path, sizeof path, "%s/user.pwd", p_conf);
		n = slurp(path, cbuf, 256);
		rd_err = n < 0 ? errno : 0;
		cfg_sig[0].retry = 0;
		if (n > 0) {
			cbuf[strcspn(cbuf, "\r\n")] = 0;
			scpy(np, sizeof np, cbuf);
		}
		/* [up-privdrop] "no password" (open) comes only from a missing file (ENOENT) or an empty one read without error. A
		 * read error of any other kind (a mode or an owner the daemon does not have: a file that arrives as root 600 before
		 * its group is set) CLOSES the authenticated calls: auth_closed, checked first in check_auth, refuses every request
		 * whatever the credentials (no sentinel password: any password the daemon holds is one a client can compute). It is
		 * cleared by the next read that works (a password, an empty file) or by ENOENT, and the file is looked at again at
		 * the next poll (retry), the signature of the file being no proof of anything */
		auth_closed = 0;
		if (rd_err && rd_err != ENOENT) {
			cfg_sig[0].retry = 1;
			auth_closed = 1;
		} else if (!np[0] && G.pass[0] && cfg_loaded && stat(path, &st) == 0 &&
		    (long long)time(NULL) - (long long)st.st_mtime <= 2) {
			cfg_sig[0].ok = -1;		/* emptied 2 s ago or less (a writer between truncating and writing): looked at again, also by a request, for at most 2 s */
		} else {
			scpy(G.pass, sizeof G.pass, np);
		}
	}

	/* time zone (first line that is not a comment) */
	snprintf(path, sizeof path, "%s/timezone.conf", p_conf);
	G.tz[0] = 0;
	n = slurp(path, cbuf, 512);
	if (n > 0) {
		char *p = cbuf;

		while (*p) {
			char *e = p + strcspn(p, "\r\n");

			if (*p != '#' && e > p) { *e = 0; scpy(G.tz, sizeof G.tz, p); break; }
			p = *e ? e + 1 : e;
			while (*p == '\r' || *p == '\n') p++;
		}
	}
	if (!G.tz[0]) scpy(G.tz, sizeof G.tz, "UTC0");
	setenv("TZ", G.tz, 1);
	tzset();

	n = slurp(p_version, cbuf, 128);
	scpy(G.fw, sizeof G.fw, n > 0 ? (cbuf[strcspn(cbuf, "\r\n")] = 0, cbuf) : "unknown");
	n = slurp(p_serial, cbuf, 128);
	if (n > 0) { cbuf[strcspn(cbuf, "\r\n")] = 0; scpy(G.serial, sizeof G.serial, cbuf); }
	else G.serial[0] = 0;
	if (!G.serial[0]) {	/* the MAC address without colons */
		int k = 0;

		for (i = 0; G.mac[i] && k < 14; i++) if (G.mac[i] != ':') G.serial[k++] = G.mac[i];
		G.serial[k] = 0;
	}

	/* the streams: command line, else the two above in the order of the policy */
	if (G.explicit_streams) {
		G.nst = G.nex;
		memcpy(G.st, G.ex, sizeof G.st);
	} else {
		struct stream a = G.st[0], b = G.st[1];

		if (!G.sub || !strcmp(G.policy, "main-only")) { G.st[0] = a; G.nst = 1; }
		else if (!strcmp(G.policy, "sub-only")) { G.st[0] = b; G.nst = 1; }
		else if (!strcmp(G.policy, "sub-primary")) { G.st[0] = b; G.st[1] = a; G.nst = 2; }
		else { G.nst = 2; }
	}
	G.mw = G.st[0].w; G.mh = G.st[0].h;	/* the sensor picture: the biggest stream */
	for (i = 1; i < G.nst; i++) if (G.st[i].w > G.mw) { G.mw = G.st[i].w; G.mh = G.st[i].h; }
}

/* ---- network helpers ---- */

static int iface_ioctl(int req, struct sockaddr_in *out)
{
	struct ifreq r;
	int s = socket(AF_INET, SOCK_DGRAM, 0), ok;

	if (s < 0) return -1;
	memset(&r, 0, sizeof r);
	scpy(r.ifr_name, sizeof r.ifr_name, p_iface);
	ok = ioctl(s, req, &r);
	close(s);
	if (ok) return -1;
	memcpy(out, &r.ifr_addr, sizeof *out);
	return 0;
}

/* address of the interface, text; 0 on failure */
int iface_ip(char *out, size_t n)
{
	struct sockaddr_in a;

	if (p_ip) { scpy(out, n, p_ip); return 1; }
	if (iface_ioctl(SIOCGIFADDR, &a) || !a.sin_addr.s_addr) return 0;
	scpy(out, n, inet_ntoa(a.sin_addr));
	return 1;
}

int iface_prefix(void)
{
	struct sockaddr_in a;
	u_int32_t m;
	int n = 0;

	if (iface_ioctl(SIOCGIFNETMASK, &a)) return 24;
	m = n2h(a.sin_addr.s_addr);
	while (m & 0x80000000u) { n++; m <<= 1; }
	return n;
}

void uuid_make(char *o, size_t n, uint32_t a, uint32_t b)
{
	snprintf(o, n, "%08x-%04x-4%03x-8%03x-%08x%04x", (unsigned)a, (unsigned)(b >> 16 & 0xffff), (unsigned)(b & 0xfff),
		(unsigned)(a >> 20 & 0xfff), (unsigned)(a ^ b * 2654435761u), (unsigned)(b ^ a >> 7) & 0xffff);
}

void device_uuid(void)	/* stable: from the MAC address */
{
	char h[16] = "";
	int k = 0;

	for (int i = 0; G.mac[i] && k < 12; i++) if (G.mac[i] != ':') h[k++] = G.mac[i];
	h[k] = 0;
	snprintf(G.uuid, sizeof G.uuid, "urn:uuid:7e57c100-0000-4000-8000-%.12s", h);
}

/* ---- authentication ---- */

static long days_from_civil(long y, unsigned m, unsigned d)
{
	long era;
	unsigned yoe, doy, doe;

	y -= m <= 2;
	era = (y >= 0 ? y : y - 399) / 400;
	yoe = (unsigned)(y - era * 400);
	doy = (153 * (m + (m > 2 ? -3 : 9)) + 2) / 5 + d - 1;
	doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
	return era * 146097 + (long)doe - 719468;
}

static int dig(const char *s, int n, int *v)
{
	*v = 0;
	for (int i = 0; i < n; i++) {
		if (s[i] < '0' || s[i] > '9') return 0;
		*v = *v * 10 + s[i] - '0';
	}
	return 1;
}

/* "2024-05-01T12:00:00(.fff)Z" -> epoch seconds, 0 when it does not parse */
static long parse_iso(const char *s)
{
	int y, mo, d, h, mi, se;

	if (strlen(s) < 19 || s[4] != '-' || s[7] != '-' || (s[10] != 'T' && s[10] != ' ') || s[13] != ':' || s[16] != ':') return 0;
	if (!dig(s, 4, &y) || !dig(s + 5, 2, &mo) || !dig(s + 8, 2, &d) || !dig(s + 11, 2, &h) || !dig(s + 14, 2, &mi) || !dig(s + 17, 2, &se)) return 0;
	if (mo < 1 || mo > 12 || d < 1 || d > 31 || h > 23 || mi > 59 || se > 60) return 0;
	return days_from_civil(y, (unsigned)mo, (unsigned)d) * 86400L + h * 3600L + mi * 60L + se;
}

/* wrong logins counted per address (review 2026-11-12: one global counter let any LAN host lock the NVR out by sending
 * 20 bad tokens a minute): FAIL_MAX failures within a minute refuse that address only; 127/8 is never counted */
#define FAIL_MAX 20
#define FAIL_SLOTS 32
static struct { u_int32_t ip; int n; long long t0; } g_fail[FAIL_SLOTS];

static int fail_find(u_int32_t ip, long long t)
{
	for (int i = 0; i < FAIL_SLOTS; i++)
		if (g_fail[i].n && g_fail[i].ip == ip) {
			if (t - g_fail[i].t0 > 60000) { g_fail[i].n = 0; return -1; }
			return i;
		}
	return -1;
}

static int fail_locked(u_int32_t ip, long long t)
{
	int i = fail_find(ip, t);

	return (ip >> 24) != 127 && i >= 0 && g_fail[i].n >= FAIL_MAX;
}

static void fail_note(u_int32_t ip, long long t)
{
	int i = fail_find(ip, t), o = 0;

	if ((ip >> 24) == 127) return;
	if (i < 0) {	/* a free or expired slot, else the oldest one that is not locked (a locked address is never
			 * evicted: cycling through more addresses than slots must not unlock one) */
		o = -1;
		for (i = 0; i < FAIL_SLOTS && g_fail[i].n && t - g_fail[i].t0 <= 60000; i++)
			if (g_fail[i].n < FAIL_MAX && (o < 0 || g_fail[i].t0 < g_fail[o].t0)) o = i;
		if (i == FAIL_SLOTS) {
			if (o < 0) return;	/* every slot holds a locked address: more than FAIL_SLOTS guessers */
			i = o;
		}
		g_fail[i].ip = ip; g_fail[i].n = 0; g_fail[i].t0 = t;
	}
	g_fail[i].n++;
}

/* the five predefined XML entities and ASCII character references, in place (credentials only: a decoded '<' must never be echoed in an answer) */
void xml_unescape(char *s)
{
	static const struct { const char *e; char c; } E[] = { { "&amp;", '&' }, { "&lt;", '<' }, { "&gt;", '>' },
							       { "&quot;", '"' }, { "&apos;", '\'' } };
	char *d = s;

	while (*s) {
		int k, done = 0;

		if (*s == '&' && s[1] == '#') {	/* &#39; &#x27; ... (Go's encoding/xml escapes ' and " that way): ASCII only */
			char *q = s + 2;
			int v = 0, hex = (*q == 'x' || *q == 'X'), nd = 0;

			if (hex) q++;
			for (; nd < 6; q++, nd++) {
				int c = *q, dv = c >= '0' && c <= '9' ? c - '0' : hex && c >= 'a' && c <= 'f' ? c - 'a' + 10 :
					 hex && c >= 'A' && c <= 'F' ? c - 'A' + 10 : -1;

				if (dv < 0) break;
				v = v * (hex ? 16 : 10) + dv;
			}
			if (nd && *q == ';' && v > 0 && v < 128) { *d++ = (char)v; s = q + 1; done = 1; }
		}
		if (*s == '&' && !done)
			for (k = 0; k < 5 && !done; k++)
				if (!strncmp(s, E[k].e, strlen(E[k].e))) { *d++ = E[k].c; s += strlen(E[k].e); done = 1; }
		if (!done) *d++ = *s++;
	}
	*d = 0;
}

static int has_sub(const char *h, int n, const char *needle)
{
	int l = (int)strlen(needle);

	for (int i = 0; h && i + l <= n; i++) if (!memcmp(h + i, needle, l)) return 1;
	return 0;
}

/* 1: credentials accepted (or none needed) */
int check_auth(const char *b, int n)
{
	char user[96], pw[160], nonce[96], created[48];
	const char *end = b + n, *attrs = NULL;
	int al = 0, cl = 0;
	long long t = now_ms();

	if (cfg_poll(1, 0)) load_config();	/* B1: a changed password counts before this request is judged */
	if (auth_closed) return 0;	/* [up-privdrop] the password file cannot be read: nobody gets in, whatever they send */
	if (!G.pass[0]) return 1;
	if (fail_locked(g_peer, t)) return 0;	/* guessing from this address: refused for the rest of its minute */
	if (!find_elem(b, end, "UsernameToken", NULL, NULL, &cl)) return 0;
	get_text(b, end, "Username", user, sizeof user);
	if (!find_elem(b, end, "Password", &attrs, &al, &cl)) return 0;
	get_text(b, end, "Password", pw, sizeof pw);
	xml_unescape(user); xml_unescape(pw);	/* a password with & < > " ' arrives escaped */
	if (!ct_eq(user, G.user)) goto bad;
	if (has_sub(attrs, al, "PasswordDigest")) {
		unsigned char raw[64], dg[20], buf[256];
		char enc[40];
		int nl, kl, cn;

		get_text(b, end, "Nonce", nonce, sizeof nonce);
		get_text(b, end, "Created", created, sizeof created);
		nl = b64dec(nonce, (int)strlen(nonce), raw, sizeof raw);
		kl = (int)strlen(created);
		if (nl <= 0 || !kl) goto bad;
		if (time(NULL) > CLOCK_SET_MIN) {	/* clock set: the token must be recent */
			long c = parse_iso(created), d;

			if (!c) goto bad;
			d = (long)time(NULL) - c;
			if (d > SKEW_S || d < -SKEW_S) goto bad;
		}
		cn = nl + kl + (int)strlen(G.pass);
		if (cn > (int)sizeof buf) goto bad;
		memcpy(buf, raw, nl);
		memcpy(buf + nl, created, kl);
		memcpy(buf + nl + kl, G.pass, strlen(G.pass));
		sha1(buf, cn, dg);
		b64enc(dg, 20, enc);
		if (!ct_eq(enc, pw)) goto bad;
		{	/* replay: a sniffed digest stays valid for the whole +-SKEW_S window, and the digest covers (Nonce, Created,
			 * password), so remembering it rejects the exact pair a second time (kept even while the clock is unset) */
			static unsigned char seen[64][20];
			static unsigned seen_n;
			unsigned k;

			for (k = 0; k < 64 && k < seen_n; k++)
				if (!memcmp(seen[k], dg, 20)) return 0;	/* refused, not counted: an NVR resending the same
									 * envelope after a dropped connection must not lock itself
									 * out (the digest did verify, so it is no guess) */
			memcpy(seen[seen_n++ % 64], dg, 20);
		}
		return 1;
	}
	if (!ct_eq(pw, G.pass)) goto bad;
	return 1;
bad:
	fail_note(g_peer, t);
	return 0;
}
