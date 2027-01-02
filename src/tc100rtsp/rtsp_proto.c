#include "rtsp_internal.h"

struct cli cl[MAXCLI];
int sndr_on, udpfd = -1, talk_nat, talk_cfg = 1;
pthread_mutex_t cl_mu;
pthread_t snd_th;
struct sndq snd_q;
unsigned long snd_seq;		/* number of the last frame queued (main thread only) */
volatile long snd_thr_us;	/* busy time of the sender (written by it, read by the STAT line: a statistic) */
long snd_wait_us;		/* main thread only */
uint16_t srv_rtp = 5004;
const uint32_t SSRC = 0x54433130;	/* "TC10" */
int q_cap = QMAX_DEF, qburst_on = 1, qtrim_on = 1, sg_on, pace_us;

static void rtp_pace_wait(struct cli *c, int end, int *pace_acc)
{
	if (!pace_acc || c->tcp || pace_us <= 0 || end || *pace_acc >= 15000) return;
	rtsp_sleep_us(pace_us);
	*pace_acc += pace_us;
}
int idle_s = CLI_IDLE_S, idle_udp_s = CLI_UDP_S;

/* next NAL unit in an Annex B buffer: returns its start (after the start code), sets *len; -1 at the end */
int next_nal(const unsigned char *d, int n, int from, int *len)
{
	int i = from, s = -1;

	for (; i + 3 <= n; i++)
		if (d[i] == 0 && d[i + 1] == 0 && d[i + 2] == 1) {
			if (s >= 0) {
				int e = i;

				while (e > s && d[e - 1] == 0) e--;
				*len = e - s;
				return s;
			}
			s = i + 3;
			i += 2;
		}
	if (s < 0) return -1;
	*len = n - s;
	return s;
}

void learn_params(struct strm *st, const unsigned char *d, int n)
{
	int pos = 0, l, s;

	while ((s = next_nal(d, n, pos, &l)) >= 0) {
		int t = NT(st, d[s]);

		if (st->hevc) {
			if (t == 32 && l < (int)sizeof st->vps) { memcpy(st->vps, d + s, l); st->vps_len = l; }
			if (t == 33 && l < (int)sizeof st->sps) { memcpy(st->sps, d + s, l); st->sps_len = l; }
			if (t == 34 && l < (int)sizeof st->pps) { memcpy(st->pps, d + s, l); st->pps_len = l; }
		} else {
			if (t == 7 && l < (int)sizeof st->sps) { memcpy(st->sps, d + s, l); st->sps_len = l; }
			if (t == 8 && l < (int)sizeof st->pps) { memcpy(st->pps, d + s, l); st->pps_len = l; }
		}
		pos = s + l;
	}
	if (!HAVE_PS(st)) return;
	{
		char a[200], c[100], v[100];

		b64(a, st->sps, st->sps_len);
		b64(c, st->pps, st->pps_len);
		if (st->hevc) {
			b64(v, st->vps, st->vps_len);
			snprintf(st->sprop, sizeof st->sprop, "sprop-vps=%.99s;sprop-sps=%.199s;sprop-pps=%.99s", v, a, c);
		} else if (st->sps_len > 3) {
			snprintf(st->sprop, sizeof st->sprop, "%s,%s", a, c);
			snprintf(st->plid, sizeof st->plid, "%02x%02x%02x", st->sps[1], st->sps[2], st->sps[3]);
		}
	}
}

/* ---- GOP cache: the last IDR and the frames after it ---- */
void cache_reset(struct strm *s)
{
	for (int i = 0; i < s->ncache; i++) free(s->cache[i].d);
	s->ncache = 0; s->cache_bytes = 0; s->cache_ok = 1;
}

/* own: a heap copy of the frame (d == own) that the cache may keep instead of making another one; returns 1 when it did */
int cache_add(struct strm *s, const unsigned char *d, int len, uint32_t ts, int idr, unsigned char *own)
{
	if (idr) cache_reset(s);
	if (!s->cache_ok) return 0;
	if (s->ncache >= CACHE_FRAMES || s->cache_bytes + len > s->cache_max) { s->cache_ok = 0; return 0; }
	s->cache[s->ncache].d = own ? own : malloc(len);
	if (!s->cache[s->ncache].d) { s->cache_ok = 0; return 0; }
	if (!own) memcpy(s->cache[s->ncache].d, d, len);
	s->cache[s->ncache].len = len; s->cache[s->ncache].ts = ts;
	s->ncache++; s->cache_bytes += len;
	return own != NULL;
}

/* ---- sender thread locks & client table helpers ---- */
void cl_lock(void)
{
	struct timespec a, b;

	if (!sndr_on || !pthread_mutex_trylock(&cl_mu)) return;
	clock_gettime(CLOCK_MONOTONIC, &a);
	pthread_mutex_lock(&cl_mu);
	clock_gettime(CLOCK_MONOTONIC, &b);
	snd_wait_us += (b.tv_sec - a.tv_sec) * 1000000L + (b.tv_nsec - a.tv_nsec) / 1000;
}

void cl_unlock(void) { if (sndr_on) pthread_mutex_unlock(&cl_mu); }

static void cli_close(struct cli *c)
{
	if (c->b_ok) talk_release((int)(c - cl));
	if (c->fd >= 0) close(c->fd);
	free(c->q);
	memset(c, 0, sizeof *c);
	c->fd = -1;
}

/* every close of a client goes through here */
#define CLOSE_LOG_MAX 20
void cli_end(struct cli *c, const char *fmt, ...)
{
	static time_t win; static int nlog, nskip;
	time_t t = mono_t();
	char why[160], ip[16] = "?", path[24];
	va_list ap;

	if (t - win >= 60) {
		if (nskip) LOG("rtsp: %d more client closes in the last minute not logged\n", nskip);
		win = t; nlog = nskip = 0;
	}
	if (nlog >= CLOSE_LOG_MAX) { nskip++; cli_close(c); return; }
	nlog++;
	va_start(ap, fmt);
	vsnprintf(why, sizeof why, fmt, ap);
	va_end(ap);
	inet_ntop(AF_INET, &c->peer, ip, sizeof ip);
	snprintf(path, sizeof path, "%s%s%s", c->si ? "sub" : "main", c->a_ok ? "+audio" : "", c->b_ok ? "+talk" : "");
	LOG("rtsp: client %d (%s %s %s) closed after %ld s, %lu frames, %llu KB: %s\n", (int)(c - cl), ip, path,
	    c->tcp ? "tcp" : (c->v_set || c->a_ok ? "udp" : "no-transport"), (long)(t - c->t_acc), c->nfr, c->nby / 1024, why);
	cli_close(c);
}

int qfree(struct cli *c) { return q_cap - (c->qlen - c->qpos); }

int qsend(struct cli *c, const void *p, int n)
{
	if (c->qpos && c->qpos == c->qlen) c->qpos = c->qlen = 0;
	if (c->qlen + n > c->qcap) {
		int nc = c->qcap ? c->qcap : 16384;
		unsigned char *nq;

		if (c->qpos) {			/* compact first */
			memmove(c->q, c->q + c->qpos, c->qlen - c->qpos);
			c->qlen -= c->qpos; c->qpos = 0;
		}
		while (nc < c->qlen + n) nc *= 2;
		if (nc > q_cap + 4096) nc = q_cap + 4096;
		if (c->qlen + n > nc) return -1;
		if (nc > c->qcap) {
			nq = realloc(c->q, nc);
			if (!nq) return -1;
			c->q = nq; c->qcap = nc;
		}
	}
	memcpy(c->q + c->qlen, p, n);
	c->qlen += n;
	if (c->qlen > c->qhi) c->qhi = c->qlen;
	return 0;
}

void qtrim(struct cli *c, time_t now)
{
	int t;

	if (now == c->qtrim_t) return;
	c->qtrim_t = now;
	if (qtrim_on && c->q && c->qpos == c->qlen && (t = q_target(c->qhi, c->qcap, QMIN, q_cap + 4096)) < c->qcap) {
		unsigned char *nq = realloc(c->q, t);

		if (nq) { c->q = nq; c->qcap = t; c->qpos = c->qlen = 0; }
	}
	c->qhi = c->qlen - c->qpos;
}

int qflush(struct cli *c)
{
	while (c->qpos < c->qlen) {
		int r = send(c->fd, c->q + c->qpos, c->qlen - c->qpos, MSG_NOSIGNAL);

		if (r < 0) {
			if (errno == EINTR) continue;
			if (errno == EAGAIN || errno == EWOULDBLOCK) return 0;
			return -1;
		}
		c->qpos += r;
		c->qprog = mono_t();
	}
	c->qpos = c->qlen = 0;
	c->qprog = mono_t();
	return 0;
}

#define UDP_IDR_MIN_S 2.0	/* at most one IDR request per stream every 2 s caused by UDP backpressure */

static int udp_idr_ok(int si)
{
	static double idr_req_t[2];
	double tn = now_s();

	if (si != 0 && si != 1) return 0;
	if (idr_req_t[si] != 0.0 && tn - idr_req_t[si] < UDP_IDR_MIN_S) return 0;
	idr_req_t[si] = tn;
	return 1;
}

/* Transient UDP backpressure (full qdisc/SNDBUF during Wi-Fi stalls): drop without blocking capture or killing the client */
static int udp_err_ok(struct cli *c)
{
	if (errno != EAGAIN && errno != EWOULDBLOCK && errno != ENOBUFS)
		return 0;
	if (c && !c->wait_idr) {
		c->wait_idr = 1; if (udp_idr_ok(c->si)) want_idr(c->si);
		c->dropped++;
	}
	return 1;
}

static int rtp_out(struct cli *c, const unsigned char *hdr12, const unsigned char *pl, int n)
{
	unsigned char pk[16 + RTP_PAYLOAD + 64];

	memcpy(pk + 4, hdr12, 12);
	memcpy(pk + 16, pl, n);
	if (c->tcp) {
		pk[0] = '$'; pk[1] = c->ch; pk[2] = (12 + n) >> 8; pk[3] = (12 + n) & 255;
		return qsend(c, pk, 16 + n);
	}
	if (c->wait_idr) return 0;
	return sendto(udpfd, pk + 4, 12 + n, MSG_DONTWAIT | MSG_NOSIGNAL, (struct sockaddr *)&c->udp, sizeof c->udp) < 0 ? (udp_err_ok(c) ? 0 : -1) : 0;
}

static int send_pkt(struct cli *c, uint32_t ts, int marker, const unsigned char *pl, int n)
{
	unsigned char h[12];
	uint32_t ssrc = S[c->si].ssrc;

	h[0] = 0x80; h[1] = (marker ? 0x80 : 0) | 96;
	h[2] = c->seq >> 8; h[3] = c->seq & 255; c->seq++;
	h[4] = ts >> 24; h[5] = ts >> 16; h[6] = ts >> 8; h[7] = ts;
	h[8] = ssrc >> 24; h[9] = ssrc >> 16; h[10] = ssrc >> 8; h[11] = ssrc;
	return rtp_out(c, h, pl, n);
}

/* ---- RTP without the two copies (RTSP_UDPSG=1) ---- */
static int sg_pkt(struct cli *c, uint32_t ts, int marker, const unsigned char *fu, int fl, const unsigned char *pl, int n)
{
	uint32_t ssrc = S[c->si].ssrc;
	unsigned char th[4 + 16], *h = th + 4;
	struct iovec iov[2];
	struct msghdr m;

	if (!c->tcp && c->wait_idr) return 0;

	if (c->tcp) { th[0] = '$'; th[1] = c->ch; th[2] = (12 + fl + n) >> 8; th[3] = (12 + fl + n) & 255; }
	h[0] = 0x80; h[1] = (marker ? 0x80 : 0) | 96;
	h[2] = c->seq >> 8; h[3] = c->seq & 255; c->seq++;
	h[4] = ts >> 24; h[5] = ts >> 16; h[6] = ts >> 8; h[7] = ts;
	h[8] = ssrc >> 24; h[9] = ssrc >> 16; h[10] = ssrc >> 8; h[11] = ssrc;
	for (int j = 0; j < fl; j++) h[12 + j] = fu[j];
	if (c->tcp) return qsend(c, th, 16 + fl) || qsend(c, pl, n) ? -1 : 0;
	iov[0].iov_base = h; iov[0].iov_len = 12 + fl;
	iov[1].iov_base = (void *)pl; iov[1].iov_len = n;
	memset(&m, 0, sizeof m);
	m.msg_name = &c->udp; m.msg_namelen = sizeof c->udp;
	m.msg_iov = iov; m.msg_iovlen = 2;
	while (sendmsg(udpfd, &m, MSG_DONTWAIT | MSG_NOSIGNAL) < 0) {
		if (errno == EINTR) continue;
		return udp_err_ok(c) ? 0 : -1;
	}
	return 0;
}

static int send_nal_sg(struct cli *c, uint32_t ts, const unsigned char *nal, int len, int last, int *pace_acc)
{
	int hevc = S[c->si].hevc;

	if (len <= RTP_PAYLOAD)
		return sg_pkt(c, ts, last, NULL, 0, nal, len);
	{
		unsigned char fu[3];
		int hl = hevc ? 2 : 1, ph = hevc ? 3 : 2, off = hl, first = 1;

		while (off < len) {
			int n = len - off > RTP_PAYLOAD - ph ? RTP_PAYLOAD - ph : len - off;
			int end = off + n >= len;

			if (hevc) {
				fu[0] = (nal[0] & 0x81) | (49 << 1);
				fu[1] = nal[1];
				fu[2] = (first ? 0x80 : 0) | (end ? 0x40 : 0) | ((nal[0] >> 1) & 63);
			} else {
				fu[0] = (nal[0] & 0xe0) | 28;
				fu[1] = (first ? 0x80 : 0) | (end ? 0x40 : 0) | (nal[0] & 31);
			}
			if (sg_pkt(c, ts, last && end, fu, ph, nal + off, n)) return -1;
			rtp_pace_wait(c, end, pace_acc);
			off += n; first = 0;
		}
	}
	return 0;
}

static int send_nal(struct cli *c, uint32_t ts, const unsigned char *nal, int len, int last, int *pace_acc)
{
	if (sg_on) return send_nal_sg(c, ts, nal, len, last, pace_acc);
	int hevc = S[c->si].hevc;

	if (len <= RTP_PAYLOAD)
		return send_pkt(c, ts, last, nal, len);
	{
		unsigned char fu[RTP_PAYLOAD + 3];
		int hl = hevc ? 2 : 1, ph = hevc ? 3 : 2, off = hl, first = 1;

		while (off < len) {
			int n = len - off > RTP_PAYLOAD - ph ? RTP_PAYLOAD - ph : len - off;
			int end = off + n >= len;

			if (hevc) {
				fu[0] = (nal[0] & 0x81) | (49 << 1);
				fu[1] = nal[1];
				fu[2] = (first ? 0x80 : 0) | (end ? 0x40 : 0) | ((nal[0] >> 1) & 63);
			} else {
				fu[0] = (nal[0] & 0xe0) | 28;
				fu[1] = (first ? 0x80 : 0) | (end ? 0x40 : 0) | (nal[0] & 31);
			}
			memcpy(fu + ph, nal + off, n);
			if (send_pkt(c, ts, last && end, fu, n + ph)) return -1;
			rtp_pace_wait(c, end, pace_acc);
			off += n; first = 0;
		}
	}
	return 0;
}

/* VPS (H.265), SPS and PPS in band */
static int send_ps(struct cli *c, uint32_t ts, int *pace_acc)
{
	struct strm *s = &S[c->si];

	if (s->hevc && send_nal(c, ts, s->vps, s->vps_len, 0, pace_acc)) return -1;
	return send_nal(c, ts, s->sps, s->sps_len, 0, pace_acc) || send_nal(c, ts, s->pps, s->pps_len, 0, pace_acc) ? -1 : 0;
}

static int send_frame(struct cli *c, const unsigned char *d, int n, uint32_t ts, const struct nal_tab *tab, int ps, int *pace_acc)
{
	const struct strm *st = &S[c->si];
	int pos = 0, l, s;
	struct { int s, l; } nl[16];
	int k = 0, i;

	if (tab) {
		for (i = 0; i < tab->n && k < 16; i++) {
			if (NT(st, tab->hdr[i]) == (st->hevc ? 35 : 9)) continue;	/* access unit delimiter */
			nl[k].s = (int)tab->off[i]; nl[k].l = (int)tab->len[i]; k++;
		}
	} else
	while (k < 16 && (s = next_nal(d, n, pos, &l)) >= 0) {
		int t = NT(st, d[s]);

		pos = s + l;
		if (t == (st->hevc ? 35 : 9)) continue;		/* access unit delimiter */
		nl[k].s = s; nl[k].l = l; k++;
	}
	if (ps && HAVE_PS(st)) {
		unsigned char h[16];

		for (i = 0; i < k; i++) h[i] = d[nl[i].s];
		if (!nal_hdrs_have_ps(h, k, st->hevc) && send_ps(c, ts, pace_acc)) return -1;
	}
	for (i = 0; i < k; i++)
		if (send_nal(c, ts, d + nl[i].s, nl[i].l, i == k - 1, pace_acc)) return -1;
	c->nfr++; c->nby += n;
	return 0;
}

/* queue space a frame needs: payload, RTP/interleave headers per packet, parameter sets */
static int frame_need(int n) { return n + (n / (RTP_PAYLOAD - 2) + 12) * 18 + 400; }

static void bcast_x(int si, const unsigned char *d, int n, uint32_t ts, int idr, const struct nal_tab *tab,
		    int in_snd, unsigned long seq, unsigned gap, unsigned long gapseq)
{
	for (int i = 0; i < MAXCLI; i++) {
		struct cli *c = &cl[i];

		if (in_snd) pthread_mutex_lock(&cl_mu);
		do {
			if (c->fd < 0 || c->kill) break;
			if (gap && c->playing && (gap & (1u << c->si)) && gapseq > c->skip_seq) {	/* a frame before this one was dropped */
				c->wait_idr = 1; want_idr(c->si);
				c->dropped++;
			}
			if (!c->playing || c->si != si || (c->b_ok && !c->v_set)) break;
			if (seq && seq <= c->skip_seq) break;	/* already sent with the burst of PLAY */
			if (c->wait_idr && !idr) break;
			if (c->tcp && qfree(c) < frame_need(n)) {	/* congested: skip this frame, resume at the next IDR */
				c->wait_idr = 1; want_idr(c->si);
				c->dropped++;
				break;
			}
			c->wait_idr = 0;
			errno = 0;
			{
				int pace_acc = 0;

				if (send_frame(c, d, n, ts, tab, idr, in_snd ? &pace_acc : NULL) || (c->tcp && qflush(c))) {
					if (in_snd) { c->kerr = errno; c->kill = 1; } else cli_end(c, "send failed (queue limit if errno=0, errno=%d)", errno);
				}
			}
		} while (0);
		if (in_snd) pthread_mutex_unlock(&cl_mu);
	}
}

static void bcast(int si, const unsigned char *d, int n, uint32_t ts, int idr, const struct nal_tab *tab)
{
	bcast_x(si, d, n, ts, idr, tab, 0, 0, 0, 0);
}

void *snd_main(void *arg)
{
	struct sjob *j;

	(void)arg;
	while ((j = sndq_get(&snd_q))) {
		struct timespec ta, tb;

		clock_gettime(CLOCK_MONOTONIC, &ta);
		bcast_x(j->si, j->d, (int)j->len, j->ts, j->idr, (const struct nal_tab *)j->aux, 1, j->seq, j->gap, j->gapseq);
		clock_gettime(CLOCK_MONOTONIC, &tb);
		snd_thr_us += (tb.tv_sec - ta.tv_sec) * 1000000L + (tb.tv_nsec - ta.tv_nsec) / 1000;
		free(j);
	}
	return NULL;
}

void emit_frame(int si, const unsigned char *d, int n, uint32_t ts, int idr, const struct nal_tab *tab)
{
	static unsigned lost_gap;		/* main thread only: frames lost since the last queued job (stream bits) */
	static unsigned long lost_seq;		/* and the number of the last of them */
	struct sjob *j;

	if (!sndr_on) { bcast(si, d, n, ts, idr, tab); return; }
	j = sjob_new(d, (unsigned)n, tab, tab ? (unsigned)sizeof *tab : 0);
	if (!j) {
		lost_gap |= 1u << si; lost_seq = ++snd_seq;
		return;
	}
	j->si = si; j->ts = ts; j->idr = idr; j->seq = ++snd_seq;
	if (lost_gap) { j->gap = lost_gap; j->gapseq = lost_seq; lost_gap = 0; }
	sndq_put(&snd_q, j);
}

static void reply(struct cli *c, int code, const char *txt, int cseq, const char *extra, const char *body)
{
	char b[2048];
	int n = snprintf(b, sizeof b, "RTSP/1.0 %d %s\r\nCSeq: %d\r\nServer: tc100-rtsp\r\n%s", code, txt, cseq, extra ? extra : "");

	if (body)
		n += snprintf(b + n, sizeof b - n, "Content-Type: application/sdp\r\nContent-Length: %d\r\n\r\n%s", (int)strlen(body), body);
	else
		n += snprintf(b + n, sizeof b - n, "\r\n");
	if (qsend(c, b, n) || qflush(c)) cli_end(c, "reply send failed (queue limit or socket error, errno=%d)", errno);
}

const char *hdr(const char *req, const char *name, char *o, int osz)
{
	const char *p = req;
	int nl = strlen(name);

	while ((p = strstr(p, "\r\n")) != NULL) {
		p += 2;
		if (!strncasecmp(p, name, nl) && p[nl] == ':') {
			const char *v = p + nl + 1, *e;

			while (*v == ' ') v++;
			e = strstr(v, "\r\n");
			if (!e) e = v + strlen(v);
			snprintf(o, osz, "%.*s", (int)(e - v), v);
			return o;
		}
	}
	return NULL;
}

static void play_burst(struct cli *c)
{
	struct strm *s = &S[c->si];
	int need = 400;

	c->skip_seq = snd_seq;	/* sender thread: what is queued now is in the cache (and in this burst) already */
	if (c->b_ok && !c->v_set) return;

	for (int i = 0; i < s->ncache; i++) need += frame_need(s->cache[i].len);
	int cok = s->cache_ok && !(s->smart && s->ncache > (int)s->pa.gop);

	if (cok && s->ncache && (!c->tcp || qfree(c) > need)) {
		c->wait_idr = 0;
		for (int i = 0; i < s->ncache; i++)
			if (send_frame(c, s->cache[i].d, s->cache[i].len, s->cache[i].ts, NULL, i == 0, NULL)) { cli_end(c, "send failed in the GOP burst of PLAY (errno=%d)", errno); return; }
		if (c->tcp && qflush(c)) { cli_end(c, "send failed in the GOP burst of PLAY (errno=%d)", errno); return; }
	} else if (qburst_on && c->tcp && cok && s->ncache && qfree(c) > 400 + frame_need(s->cache[0].len)) {
		int k = 0, sum = 400;

		while (k < s->ncache && sum + frame_need(s->cache[k].len) < qfree(c)) sum += frame_need(s->cache[k++].len);
		for (int i = 0; i < k; i++)
			if (send_frame(c, s->cache[i].d, s->cache[i].len, s->cache[i].ts, NULL, i == 0, NULL)) { cli_end(c, "send failed in the GOP burst of PLAY (errno=%d)", errno); return; }
		if (qflush(c)) { cli_end(c, "send failed in the GOP burst of PLAY (errno=%d)", errno); return; }
		c->wait_idr = 1; want_idr(c->si);
	} else {
		c->wait_idr = 1; want_idr(c->si);
	}
}

/* two-way audio: on in boot.conf (RTSP_LITE_TALK, default on) and only with the RTSP password */
static int talk_enabled(void) { return talk_cfg && au_on; }

static void handle(struct cli *c, char *req, int cseq_default)
{
	char m[16] = "", url[256] = "", v[300], ex[512];
	int cseq = cseq_default;
	struct sockaddr_in me;
	socklen_t ml = sizeof me;
	char host[32] = "0.0.0.0";

	{	/* "METHOD URL RTSP/1.0" */
		int i = 0, j = 0;

		while (req[i] && req[i] != ' ' && i < 15) { m[i] = req[i]; i++; }
		m[i] = 0;
		while (req[i] == ' ') i++;
		while (req[i] && req[i] != ' ' && req[i] != '\r' && j < 255) url[j++] = req[i++];
		url[j] = 0;
	}
	if (hdr(req, "CSeq", v, sizeof v)) cseq = num(v);
	if (!getsockname(c->fd, (struct sockaddr *)&me, &ml)) inet_ntop(AF_INET, &me.sin_addr, host, sizeof host);

	if (au_on && strcmp(m, "OPTIONS")) {
		time_t tn = mono_t();
		int locked = !c->authed && fail_locked(c->peer, tn);

		if (locked || !auth_ok(req, m, url, c->nonce)) {
			char ch[400];

			if (locked) {
				reply(c, 401, "Unauthorized", cseq, NULL, NULL);
				return;
			}
			if (hdr(req, "Authorization", v, sizeof v)) fail_note(c->peer, tn);
			if (!c->nonce[0] || tn - c->nonce_t > 300) { au_nonce(c->nonce); c->nonce_t = tn; }
			snprintf(ch, sizeof ch, "WWW-Authenticate: Digest realm=\"TC100\", nonce=\"%s\"\r\nWWW-Authenticate: Basic realm=\"TC100\"\r\n", c->nonce);
			reply(c, 401, "Unauthorized", cseq, ch, NULL);
			return;
		}
	}
	if (!au_on || strcmp(m, "OPTIONS")) c->authed = 1;
	if (c->authed) c->last = mono_t();
	if (!strcmp(m, "OPTIONS")) {
		reply(c, 200, "OK", cseq, "Public: OPTIONS, DESCRIBE, SETUP, PLAY, PAUSE, TEARDOWN, GET_PARAMETER\r\n", NULL);
	} else if (!strcmp(m, "DESCRIBE")) {
		char sdp[1536], base[300], fm[600];
		struct strm *s;

		if (!c->playing) { c->si = S[1].on && url_is_sub(url); c->described = 1; }
		s = &S[c->si];
		if (!HAVE_PS(s)) { reply(c, 503, "Service Unavailable", cseq, NULL, NULL); return; }
		if (s->hevc) snprintf(fm, sizeof fm, "%s", s->sprop);
		else snprintf(fm, sizeof fm, "packetization-mode=1;profile-level-id=%s;sprop-parameter-sets=%s", s->plid, s->sprop);
		snprintf(base, sizeof base, "Content-Base: %s%s\r\n", url, url[0] && url[strlen(url) - 1] == '/' ? "" : "/");
		snprintf(sdp, sizeof sdp,
			 "v=0\r\no=- 1 1 IN IP4 %s\r\ns=TC100\r\nc=IN IP4 0.0.0.0\r\nt=0 0\r\na=control:*\r\n"
			 "m=video 0 RTP/AVP 96\r\na=rtpmap:96 %s/90000\r\n"
			 "a=fmtp:96 %s\r\na=control:track1\r\n",
			 host, s->hevc ? "H265" : "H264", fm);
		if (audio_on) strncat(sdp, "m=audio 0 RTP/AVP 8\r\na=rtpmap:8 PCMA/8000\r\na=control:track2\r\n", sizeof sdp - strlen(sdp) - 1);
		if (talk_enabled() && hdr(req, "Require", v, sizeof v) && strstr(v, "backchannel"))
			strncat(sdp, "m=audio 0 RTP/AVP 8\r\na=rtpmap:8 PCMA/8000\r\na=control:track3\r\na=sendonly\r\n", sizeof sdp - strlen(sdp) - 1);
		reply(c, 200, "OK", cseq, base, sdp);
	} else if (!strcmp(m, "SETUP")) {
		char tr[300];

		if (!hdr(req, "Transport", tr, sizeof tr)) { reply(c, 461, "Unsupported Transport", cseq, NULL, NULL); return; }
		if ((strstr(url, "track3") && !talk_enabled()) || (strstr(url, "track2") && !audio_on)) {
			reply(c, 404, "Not Found", cseq, NULL, NULL);
			return;
		}
		if ((c->v_set || c->a_ok) && !strstr(url, "track3") && !!strstr(tr, "TCP") != !!c->tcp) {
			reply(c, 461, "Unsupported Transport", cseq, NULL, NULL);
			return;
		}
		if (!c->described && !c->playing) c->si = S[1].on && url_is_sub(url);	/* SETUP without DESCRIBE */
		if (!c->sess[0]) snprintf(c->sess, sizeof c->sess, "%08x", (unsigned)(time(NULL) ^ (c - cl) * 7919));
		if (talk_enabled() && strstr(url, "track3")) {	/* backchannel: sound from the client to the speaker */
			if (strstr(tr, "TCP")) {
				char *q = strstr(tr, "interleaved=");

				c->b_tcp = 1; c->b_ch = q ? num(q + 12) : 4;
				snprintf(ex, sizeof ex, "Transport: RTP/AVP/TCP;unicast;interleaved=%d-%d\r\nSession: %s;timeout=" STR(SESS_TO_S) "\r\n", c->b_ch, c->b_ch + 1, c->sess);
			} else {
				char *q = strstr(tr, "client_port=");
				struct sockaddr_in pe;
				socklen_t pl = sizeof pe;

				if (!q || getpeername(c->fd, (struct sockaddr *)&pe, &pl)) { reply(c, 461, "Unsupported Transport", cseq, NULL, NULL); return; }
				c->b_tcp = 0; c->b_udp = pe; c->b_udp.sin_port = htons(num(q + 12));
				snprintf(ex, sizeof ex, "Transport: RTP/AVP;unicast;client_port=%d-%d;server_port=%d-%d\r\nSession: %s;timeout=" STR(SESS_TO_S) "\r\n",
					 num(q + 12), num(q + 12) + 1, srv_rtp, srv_rtp + 1, c->sess);
			}
			c->b_ok = 1;
			reply(c, 200, "OK", cseq, ex, NULL);
			return;
		}
		if (audio_on && strstr(url, "track2")) {	/* audio track */
			if (strstr(tr, "TCP")) {
				char *q = strstr(tr, "interleaved=");

				c->tcp = 1; c->a_ch = q ? num(q + 12) : 2;
				snprintf(ex, sizeof ex, "Transport: RTP/AVP/TCP;unicast;interleaved=%d-%d\r\nSession: %s;timeout=" STR(SESS_TO_S) "\r\n", c->a_ch, c->a_ch + 1, c->sess);
			} else {
				char *q = strstr(tr, "client_port=");
				struct sockaddr_in pe;
				socklen_t pl = sizeof pe;

				if (!q || getpeername(c->fd, (struct sockaddr *)&pe, &pl)) { reply(c, 461, "Unsupported Transport", cseq, NULL, NULL); return; }
				c->tcp = 0; c->a_udp = pe; c->a_udp.sin_port = htons(num(q + 12));
				snprintf(ex, sizeof ex, "Transport: RTP/AVP;unicast;client_port=%d-%d;server_port=%d-%d\r\nSession: %s;timeout=" STR(SESS_TO_S) "\r\n",
					 num(q + 12), num(q + 12) + 1, srv_rtp, srv_rtp + 1, c->sess);
			}
			c->a_seq = (uint16_t)(time(NULL) * 17);
			c->a_ok = 1;
			reply(c, 200, "OK", cseq, ex, NULL);
			return;
		}
		if (strstr(tr, "TCP")) {
			char *q = strstr(tr, "interleaved=");

			c->tcp = 1; c->ch = q ? num(q + 12) : 0;
			snprintf(ex, sizeof ex, "Transport: RTP/AVP/TCP;unicast;interleaved=%d-%d\r\nSession: %s;timeout=" STR(SESS_TO_S) "\r\n", c->ch, c->ch + 1, c->sess);
		} else {
			char *q = strstr(tr, "client_port=");
			struct sockaddr_in pe;
			socklen_t pl = sizeof pe;

			if (!q || getpeername(c->fd, (struct sockaddr *)&pe, &pl)) { reply(c, 461, "Unsupported Transport", cseq, NULL, NULL); return; }
			c->tcp = 0; c->udp = pe; c->udp.sin_port = htons(num(q + 12));
			snprintf(ex, sizeof ex, "Transport: RTP/AVP;unicast;client_port=%d-%d;server_port=%d-%d\r\nSession: %s;timeout=" STR(SESS_TO_S) "\r\n",
				 num(q + 12), num(q + 12) + 1, srv_rtp, srv_rtp + 1, c->sess);
		}
		c->seq = (uint16_t)(time(NULL) * 31);
		c->v_set = 1;
		reply(c, 200, "OK", cseq, ex, NULL);
	} else if (!strcmp(m, "PLAY")) {
		snprintf(ex, sizeof ex, "Range: npt=0.000-\r\nSession: %s\r\n", c->sess);
		reply(c, 200, "OK", cseq, ex, NULL);
		if (c->fd >= 0) { c->playing = 1; play_burst(c); }
	} else if (!strcmp(m, "PAUSE")) {
		c->playing = 0;
		snprintf(ex, sizeof ex, "Session: %s\r\n", c->sess);
		reply(c, 200, "OK", cseq, ex, NULL);
	} else if (!strcmp(m, "GET_PARAMETER") || !strcmp(m, "SET_PARAMETER")) {
		snprintf(ex, sizeof ex, "Session: %s\r\n", c->sess);
		reply(c, 200, "OK", cseq, ex, NULL);
	} else if (!strcmp(m, "TEARDOWN")) {
		reply(c, 200, "OK", cseq, NULL, NULL);
		if (c->fd >= 0) cli_end(c, "TEARDOWN received");
	} else {
		reply(c, 501, "Not Implemented", cseq, NULL, NULL);
	}
}

static int cli_count_ip(uint32_t ip)
{
	int n = 0;

	for (int k = 0; k < MAXCLI; k++) if (cl[k].fd >= 0 && cl[k].peer == ip) n++;
	return n;
}

static int cli_victim(uint32_t only_ip, int use_ip, time_t nowt)
{
	int k, v = -1, vs = -1;

	for (k = 0; k < MAXCLI; k++) {	/* not authenticated: any age */
		int sc;

		if (cl[k].fd < 0 || cl[k].authed || cl[k].playing || (use_ip && cl[k].peer != only_ip)) continue;
		sc = ip_exempt(cl[k].peer) ? 0 : cli_count_ip(cl[k].peer);
		if (v < 0 || sc > vs || (sc == vs && cl[k].t_acc < cl[v].t_acc)) { v = k; vs = sc; }
	}
	if (v >= 0) return v;
	for (k = 0; k < MAXCLI; k++)
		if (cl[k].fd >= 0 && (!use_ip || cl[k].peer == only_ip) && !cl[k].playing && nowt - cl[k].last >= 2 && (v < 0 || cl[k].last < cl[v].last)) v = k;
	return v;
}

int accept_slot(uint32_t ip, time_t nowt)
{
	int i, v;

	if (!ip_exempt(ip) && cli_count_ip(ip) >= perip_max) {	/* one address may not take the slots of the others */
		v = cli_victim(ip, 1, nowt);
		if (v < 0) return -1;
		cli_end(&cl[v], "replaced by a new connection from the same address (RTSP_PERIP=%d, idle %ld s)", perip_max, (long)(nowt - cl[v].last));
		return v;
	}
	for (i = 0; i < MAXCLI && cl[i].fd >= 0; i++) ;
	if (i < MAXCLI) return i;
	v = cli_victim(0, 0, nowt);
	if (v < 0) return -1;
	cli_end(&cl[v], "replaced by a new connection, table full (%d slots, idle %ld s)", MAXCLI, (long)(nowt - cl[v].last));
	return v;
}

/* read what the client sent: RTSP requests, interleaved RTCP frames are skipped */
void cli_read(struct cli *c)
{
	int r = recv(c->fd, c->buf + c->blen, sizeof c->buf - 1 - c->blen, 0);

	if (r <= 0) {
		if (r < 0 && (errno == EAGAIN || errno == EINTR)) return;
		if (r == 0) cli_end(c, "peer closed (recv 0, last request %ld s ago)", (long)(mono_t() - c->last));
		else cli_end(c, "socket error on recv, errno=%d (%s)", errno, strerror(errno));
		return;
	}
	c->blen += r;
	c->buf[c->blen] = 0;
	for (;;) {
		char *e;
		int used;

		if (c->skip) {	/* the rest of an oversize interleaved frame: dropped as it arrives */
			int k = c->blen < c->skip ? c->blen : c->skip;

			memmove(c->buf, c->buf + k, c->blen - k);
			c->blen -= k; c->skip -= k;
			c->buf[c->blen] = 0;
			if (!c->blen) return;
			continue;
		}
		if (c->blen >= 4 && (unsigned char)c->buf[0] == '$') {
			int len = 4 + ((unsigned char)c->buf[2] << 8 | (unsigned char)c->buf[3]);

			if (len > (int)sizeof c->buf - 1) {
				if (!c->nbig++) LOG("rtsp: client %d: interleaved frame of %d bytes on channel %u is larger than the %d-byte buffer: discarded\n",
						    (int)(c - cl), len, (unsigned char)c->buf[1], (int)sizeof c->buf - 1);
				c->skip = len;
				continue;
			}
			if (c->blen < len) return;
			if (c->b_ok && c->b_tcp && c->playing && (unsigned char)c->buf[1] == c->b_ch)
				talk_rtp((int)(c - cl), (const unsigned char *)c->buf + 4, len - 4, now_us64());
			memmove(c->buf, c->buf + len, c->blen - len);
			c->blen -= len;
			c->buf[c->blen] = 0;
			continue;
		}
		if (c->buf[0] == '\r' || c->buf[0] == '\n') {	/* blank lines between requests are ignored (RFC 2326 4.1) */
			int k = 0;

			while (k < c->blen && (c->buf[k] == '\r' || c->buf[k] == '\n')) k++;
			memmove(c->buf, c->buf + k, c->blen - k);
			c->blen -= k;
			c->buf[c->blen] = 0;
			if (!c->blen) return;
			continue;
		}
		e = strstr(c->buf, "\r\n\r\n");
		if (!e) {
			if (c->blen >= (int)sizeof c->buf - 1) cli_end(c, "request larger than the buffer (no header end in %d bytes)", c->blen);
			return;
		}
		used = e + 4 - c->buf;
		if (used > c->blen) { cli_end(c, "malformed request"); return; }
		{
			char sv = e[2], cv[24];
			int bl = 0;

			e[2] = 0;
			if (hdr(c->buf, "Content-Length", cv, sizeof cv)) bl = num(cv);
			e[2] = sv;
			if (bl > 0) {
				if (bl > (int)sizeof c->buf - 1 - used) { cli_end(c, "request body of %d bytes does not fit the buffer", bl); return; }
				if (c->blen < used + bl) return;
				used += bl;
			}
		}
		*e = 0;
		strcat(c->buf, "\r\n");	/* keeps the header scanner happy on the last line */
		handle(c, c->buf, 1);
		if (c->fd < 0) return;
		memmove(c->buf, c->buf + used, c->blen - used);
		c->blen -= used;
		c->buf[c->blen] = 0;
	}
}

#ifdef TC100_HOST_TEST
void rtp_test_feed(void)
{
	static int nfr = -1, idr_b = 20000, p_b = 3000, fps = 15, gop = 15, next, playing_seen, repeat, inps;
	static struct timespec t0;
	struct timespec tn;
	int playing = 0;

	if (nfr < 0) {
		const char *e = getenv("TC100_RTP_TEST");

		nfr = 0;
		if (e && *e) {
			int *v[5] = { &nfr, &idr_b, &p_b, &fps, &gop };

			for (int k = 0; k < 5 && e; k++) {
				*v[k] = num(e);
				e = strchr(e, ',');
				if (e) e++;
			}
			if (fps < 1) fps = 15;
			if (gop < 1) gop = 15;
		}
		repeat = getenv("TC100_RTP_TEST_REPEAT") != NULL;
		inps = getenv("TC100_RTP_TEST_PS") != NULL;
	}
	if (!nfr) return;
	for (int i = 0; i < MAXCLI; i++) if (cl[i].fd >= 0 && cl[i].playing && !cl[i].si) playing = 1;
	clock_gettime(CLOCK_MONOTONIC, &tn);
	if (!playing) { if (!repeat) { playing_seen = 0; next = 0; } return; }
	if (!playing_seen) { playing_seen = 1; t0 = tn; }
	while (next < nfr || repeat) {
		long due = (tn.tv_sec - t0.tv_sec) * 1000000L + (tn.tv_nsec - t0.tv_nsec) / 1000;
		struct strm *s = &S[0];
		int idr = next % gop == 0, size = idr ? idr_b : p_b, n = 0, i;
		unsigned char *f;
		unsigned seed = (unsigned)next * 2654435761u + 1;
		uint32_t ts = (uint32_t)next * 6000;

		if ((long)next * 1000000L / fps > due) break;
		f = malloc(size + 64 + 2 * sizeof s->sps);
		if (!f) break;
		f[n++] = 0; f[n++] = 0; f[n++] = 1; f[n++] = 0x09; f[n++] = 0xf0;
		if (idr && inps) {
			f[n++] = 0; f[n++] = 0; f[n++] = 0; f[n++] = 1; memcpy(f + n, s->sps, s->sps_len); n += s->sps_len;
			f[n++] = 0; f[n++] = 0; f[n++] = 0; f[n++] = 1; memcpy(f + n, s->pps, s->pps_len); n += s->pps_len;
		}
		f[n++] = 0; f[n++] = 0; f[n++] = 1; f[n++] = 0x06; f[n++] = 0x05; f[n++] = 0x20;
		f[n++] = 0; f[n++] = 0; f[n++] = 0; f[n++] = 1; f[n++] = idr ? 0x65 : 0x41;
		f[n++] = (unsigned char)(0x11 + (next / 100) % 100); f[n++] = (unsigned char)(0x11 + next % 100);
		for (i = 0; i < size; i++) { seed = seed * 1103515245u + 12345u; f[n++] = (unsigned char)(0x11 + (seed >> 16) % 0xe0); }
		{
			int kept = cache_add(s, f, n, ts, idr, f);

			emit_frame(0, f, n, ts, idr, NULL);
			if (!kept) free(f);
		}
		next++;
	}
}
#endif
