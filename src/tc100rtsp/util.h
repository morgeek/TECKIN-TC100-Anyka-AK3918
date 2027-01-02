/* util.h: pure helpers of tc100_rtsp (RTSP path -> stream, microphone level in dBFS, motion zones), kept apart so
 * that the host tests (test_util.c) build the very same code. No libc call the camera's uClibc lacks: no libm, no
 * strtol or sscanf: glibc 2.38+ headers redirect them to __isoc23_* names that uClibc does not have. */
#ifndef TC100_UTIL_H
#define TC100_UTIL_H
#include <stdint.h>
#include <string.h>
#include <strings.h>
#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>

/* ---- RTSP paths ----------------------------------------------------------------------------------------------
 * 1 when the URL names the sub-stream: any path containing "video1" (video1, video1_unicast, /x/video1/track1),
 * or whose first segment is "ch1" or "sub"; 0 (main stream) otherwise. */
static inline int url_is_sub(const char *url)
{
	const char *p = strstr(url, "://"), *q;
	size_t n;

	if (p) {			/* skip scheme and host[:port] */
		p = strchr(p + 3, '/');
		if (!p) return 0;
	} else {
		p = url;
	}
	while (*p == '/') p++;
	for (q = p; *q && *q != '?'; q++)
		if (!strncasecmp(q, "video1", 6)) return 1;
	n = strcspn(p, "/?");
	return n == 3 && (!strncasecmp(p, "ch1", 3) || !strncasecmp(p, "sub", 3));
}

/* ---- microphone level ----------------------------------------------------------------------------------------
 * RMS and peak are measured around the window's mean: without the vendor noise processing the ADC output carries a
 * DC offset (~ -1450 of 32768 on 2.x), which must not count as sound. Same numbers as libtc100fix (2.x branch). */
struct lvl {
	uint32_t n;
	int64_t sum;
	uint64_t sq;
	int mn, mx;
};

static inline void lvl_reset(struct lvl *l) { l->n = 0; l->sum = 0; l->sq = 0; l->mn = 32767; l->mx = -32768; }

static inline void lvl_add(struct lvl *l, int s)
{
	l->n++; l->sum += s; l->sq += (uint64_t)((int64_t)s * s);
	if (s < l->mn) l->mn = s;
	if (s > l->mx) l->mx = s;
}

static inline void lvl_merge(struct lvl *a, const struct lvl *b)
{
	a->n += b->n; a->sum += b->sum; a->sq += b->sq;
	if (b->mn < a->mn) a->mn = b->mn;
	if (b->mx > a->mx) a->mx = b->mx;
}

/* natural logarithm without libm: x = m * 2^e, m in [1,2), ln m = 2 atanh((m-1)/(m+1)) (|z| <= 1/3) */
static inline double ln_d(double x)
{
	double z, z2, t, s = 0;
	int e = 0, k;

	if (x <= 0) return -1e30;
	while (x >= 2.0) { x *= 0.5; e++; }
	while (x < 1.0) { x *= 2.0; e--; }
	z = (x - 1) / (x + 1); z2 = z * z; t = z;
	for (k = 1; k < 24; k += 2) { s += t / k; t *= z2; }
	return 2 * s + e * 0.69314718055994531;
}

static inline double log10_d(double x) { return ln_d(x) / 2.30258509299404568; }

static inline int round_i(double v) { return (int)(v < 0 ? v - 0.5 : v + 0.5); }

/* dBFS of the RMS around the mean; -96 for silence (rms <= 0.5) */
static inline int lvl_rms_db(const struct lvl *l)
{
	double mean, var;

	if (!l->n) return -96;
	mean = (double)l->sum / l->n;
	var = (double)l->sq / l->n - mean * mean;
	if (var <= 0.25) return -96;
	return round_i(10.0 * log10_d(var) - 90.308998699194354);	/* 20 log10(rms / 32768) */
}

/* dBFS of the largest excursion from the mean; -96 for silence */
static inline int lvl_peak_db(const struct lvl *l)
{
	double mean, pk;

	if (!l->n) return -96;
	mean = (double)l->sum / l->n;
	pk = l->mx - mean > mean - l->mn ? l->mx - mean : mean - l->mn;
	if (pk <= 0.5) return -96;
	return round_i(20.0 * log10_d(pk / 32768.0));
}

/* ---- motion zones ---------------------------------------------------------------------------------------------
 * config/motion_zones.conf (written by the web UI, action.d/detection.sh): up to 4 lines MDZ<k>="x1,y1,x2,y2" in
 * percent of the picture, areas the motion detection ignores. Same rules as tc100fix md.c on the 2.x branch: a grid cell is
 * ignored when its centre lies in a zone. */
#define MDZ_MAX 4

static inline const char *num_p(const char *s, int *v)	/* unsigned decimal; NULL when none */
{
	int n = 0, k = 0;

	while (*s >= '0' && *s <= '9' && k < 6) { n = n * 10 + (*s++ - '0'); k++; }
	if (!k) return NULL;
	*v = n;
	return s;
}

/* one line -> zone (x1, y1, x2, y2); 1 when valid */
static inline int mdz_parse_line(const char *ln, int z[4])
{
	int k, i;

	if (strncmp(ln, "MDZ", 3) || !(ln = num_p(ln + 3, &k)) || k < 1 || k > MDZ_MAX || *ln++ != '=') return 0;
	if (*ln == '"') ln++;
	for (i = 0; i < 4; i++) {
		if (!(ln = num_p(ln, &z[i]))) return 0;
		if (i < 3 && *ln++ != ',') return 0;
	}
	if (*ln == '"') ln++;
	while (*ln == '\r' || *ln == '\n' || *ln == ' ') ln++;
	if (*ln) return 0;
	return z[2] <= 100 && z[3] <= 100 && z[2] > z[0] && z[3] > z[1];
}

/* mask[gw*gh]: 1 = cell watched, 0 = ignored; returns the number of watched cells */
static inline int mdz_mask(unsigned char *mask, int gw, int gh, int z[][4], int nz)
{
	int x, y, i, n = 0;

	for (y = 0; y < gh; y++)
		for (x = 0; x < gw; x++) {
			int cx = (2 * x + 1) * 50 / gw, cy = (2 * y + 1) * 50 / gh, in = 0;	/* cell centre, percent */

			for (i = 0; i < nz; i++)
				if (cx >= z[i][0] && cx < z[i][2] && cy >= z[i][1] && cy < z[i][3]) in = 1;
			mask[y * gw + x] = !in;
			n += !in;
		}
	return n;
}

/* the vendor's 1..100 sensitivity: motion when more than (105 - sens) per mille of the watched cells changed */
static inline int md_triggered(int changed, int watched, int sens)
{
	if (sens < 1) sens = 1;
	if (sens > 100) sens = 100;
	return watched > 0 && changed * 1000 > watched * (5 + (100 - sens));
}

/* P36-03, motion.conf MOTION_FILTER=1 (default off): the false-positive filter between "this sample changed enough cells" (trig,
 * md_triggered) and "this sample counts as a hit". A sample is thrown away when more than pct % of the watched cells changed at once
 * (headlights, a cloud, a room light, the IR day/night switch), or within hold_s seconds of a day/night (bw) switch; a run of
 * triggered samples must last min_ms before it counts (a one-cell pulse is two samples: rise and fall). Off: returns trig and
 * touches nothing (the event stream is the one without the filter). Zeroed memory is a valid, off state. */
struct mdf { int on, pct, min_ms, hold_ms, inrun, nrun, passed, rej, have_bw, prev_bw; double run0, hold; unsigned filtered; };

/* detection paused (off, privacy mode): the run, the last bw and the hold start again when it resumes */
static inline void mdf_reset(struct mdf *f)
{
	f->inrun = f->nrun = f->passed = f->rej = f->have_bw = 0;
	f->hold = 0;
}

static inline void mdf_cfg(struct mdf *f, int on, int pct, int min_ms, int hold_s)
{
	if (pct < 1) pct = 1;
	if (pct > 100) pct = 100;
	if (min_ms < 0) min_ms = 0;
	if (min_ms > 5000) min_ms = 5000;
	if (hold_s < 0) hold_s = 0;
	if (hold_s > 60) hold_s = 60;
	if (!on != !f->on) mdf_reset(f);
	f->on = !!on; f->pct = pct; f->min_ms = min_ms; f->hold_ms = hold_s * 1000;
}

/* one sample (every 250 ms): chg changed cells of watch watched ones, trig = md_triggered(), bw = black and white (night) now, tn = seconds */
static inline int mdf_sample(struct mdf *f, int chg, int watch, int trig, int bw, double tn)
{
	if (!f->on) return trig;
	if (f->have_bw && bw != f->prev_bw) f->hold = tn + f->hold_ms / 1000.0;
	f->have_bw = 1; f->prev_bw = bw;
	if (!trig) {
		if (f->inrun && !f->passed) f->filtered++;	/* a pulse that ended before min_ms */
		f->inrun = f->nrun = f->passed = f->rej = 0;
		return 0;
	}
	if (tn < f->hold || (watch > 0 && chg * 100 > watch * f->pct)) {
		if (!f->rej) f->filtered++;
		f->rej = 1; f->inrun = f->nrun = f->passed = 0;
		return 0;
	}
	f->rej = 0;
	if (!f->inrun) { f->inrun = 1; f->nrun = 0; f->run0 = tn; }
	f->nrun++;
	/* at least two samples, as the unfiltered rule; the caller then fires at once (no second md_hits wait on top of min_ms) */
	if (!f->passed && f->nrun >= 2 && (tn - f->run0) * 1000.0 + 1.0 >= f->min_ms) f->passed = 1;
	return f->passed;
}

/* ---- Named motion zones (up to 3 named rectangles in 0..100 % coordinates) & directional tripwire ---- */
#define MDNZ_MAX 3
struct md_named_zone { char name[24]; int x0, y0, x1, y1; int on; };

static inline int mdnz_parse(struct md_named_zone *z, const char *spec)
{
	const char *colon;
	size_t nl;
	int v[4], idx = 0;

	memset(z, 0, sizeof *z);
	if (!spec || !*spec) return 0;
	colon = strchr(spec, ':');
	if (!colon || colon == spec) return 0;
	nl = (size_t)(colon - spec);
	if (nl >= sizeof z->name) nl = sizeof z->name - 1;
	for (size_t i = 0; i < nl; i++) {
		char c = spec[i];
		if (!((c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '_' || c == '-')) return 0;
		z->name[i] = c;
	}
	z->name[nl] = 0;
	const char *p = colon + 1;
	while (idx < 4) {
		int num = 0, dg = 0;
		while (*p == ' ') p++;
		while (*p >= '0' && *p <= '9' && dg < 4) { num = num * 10 + (*p++ - '0'); dg++; }
		if (!dg || num > 100) return 0;
		v[idx++] = num;
		while (*p == ' ') p++;
		if (idx < 4) { if (*p != ',') return 0; p++; }
	}
	if (v[0] >= v[2] || v[1] >= v[3]) return 0;
	z->x0 = v[0]; z->y0 = v[1]; z->x1 = v[2]; z->y1 = v[3]; z->on = 1;
	return 1;
}

/* Evaluate changed-cell grid (gw*gh, non-zero = changed) against named zones; writes comma-separated names into out */
static inline int mdnz_eval(const struct md_named_zone *zs, int nz, const unsigned char *chg_grid, int gw, int gh, char *out, size_t out_sz)
{
	int count = 0;
	size_t pos = 0;

	if (out_sz) out[0] = 0;
	for (int i = 0; i < nz; i++) {
		int gx0, gy0, gx1, gy1, hits = 0;
		if (!zs[i].on) continue;
		gx0 = zs[i].x0 * gw / 100; gy0 = zs[i].y0 * gh / 100;
		gx1 = (zs[i].x1 * gw + 99) / 100; gy1 = (zs[i].y1 * gh + 99) / 100;
		if (gx1 > gw) gx1 = gw;
		if (gy1 > gh) gy1 = gh;
		for (int y = gy0; y < gy1 && hits < 2; y++)
			for (int x = gx0; x < gx1 && hits < 2; x++)
				if (chg_grid[y * gw + x]) hits++;
		if (hits >= 2) {
			size_t nl = strlen(zs[i].name);
			if (count && pos + 1 < out_sz) out[pos++] = ',';
			if (pos + nl < out_sz) { memcpy(out + pos, zs[i].name, nl); pos += nl; out[pos] = 0; }
			count++;
		}
	}
	return count;
}

/* Directional tripwire: axis 0 = vertical line (x crossing left<->right), 1 = horizontal line (y crossing top<->bottom) */
struct md_tripwire { int on, axis, pos_pct, have_prev, prev_side; double last_fire; };

static inline void mdtrip_reset(struct md_tripwire *t) { t->have_prev = 0; t->prev_side = 0; }

static inline void mdtrip_cfg(struct md_tripwire *t, int on, int axis, int pos_pct)
{
	if (pos_pct < 5) pos_pct = 5;
	if (pos_pct > 95) pos_pct = 95;
	if (!on != !t->on || axis != t->axis || pos_pct != t->pos_pct) mdtrip_reset(t);
	t->on = !!on; t->axis = axis ? 1 : 0; t->pos_pct = pos_pct;
}

/* Returns +1 (crossed low->high: "in"), -1 (crossed high->low: "out"), or 0 (no crossing) */
static inline int mdtrip_sample(struct md_tripwire *t, const unsigned char *chg_grid, int gw, int gh, double tn)
{
	long sum = 0;
	int cnt = 0, coord_pct, side, res = 0;

	if (!t->on || gw <= 0 || gh <= 0) return 0;
	for (int y = 0; y < gh; y++)
		for (int x = 0; x < gw; x++)
			if (chg_grid[y * gw + x]) { sum += t->axis ? y : x; cnt++; }
	if (cnt < 2) { t->have_prev = 0; return 0; }
	coord_pct = (int)((sum * 100L) / ((long)cnt * (t->axis ? gh : gw)));
	side = coord_pct >= t->pos_pct ? 1 : -1;
	if (t->have_prev && side != t->prev_side && tn - t->last_fire >= 1.5) {
		res = side;
		t->last_fire = tn;
	}
	t->have_prev = 1;
	t->prev_side = side;
	return res;
}

/* Frame rate of the capture loop. idle_fps (boot.conf IDLE_FPS, 0 = off) applies when it is lower than the stream
 * rate, its condition holds (may: motion detection running for IDLE_WHEN=still, nobody watching for unwatched, night
 * mode for night), the recorder is not writing continuously (rec_full) and nothing happened (motion, sound event, motion
 * detection just switched on) for idle_after seconds (last_event, same clock as now). */
static inline int idle_fps_now(int fps, int idle_fps, int idle_after, int may, int rec_full, double now, double last_event)
{
	if (idle_fps < 1 || idle_fps >= fps || !may || rec_full) return fps;
	if (idle_after < 1) idle_after = 1;
	return now - last_event >= idle_after ? idle_fps : fps;
}

/* ---- log rotation ---------------------------------------------------------------------------------------------
 * The log lives on tmpfs (RAM) and nothing trims it: when the file `path` (the one fd 1 and 2 append to) is larger
 * than `max` bytes it becomes path.1 (an old .1 is replaced) and a fresh file takes its place on fd 1 and 2.
 * path NULL or empty, or a missing file: nothing. Returns 1 when rotated. The new file starts with "log rotated". */
static inline int log_rotate(const char *path, long max)
{
	struct stat sb;
	char old[300];
	size_t n;
	int f;

	if (!path || !*path || max < 1 || (n = strlen(path)) > sizeof old - 3 || fstat(2, &sb) || sb.st_size <= max) return 0;
	memcpy(old, path, n); memcpy(old + n, ".1", 3);
	if (rename(path, old)) return 0;
	f = open(path, O_WRONLY | O_CREAT | O_TRUNC | O_APPEND, 0644);
	if (f < 0) return 0;
	dup2(f, 1); dup2(f, 2);
	if (f > 2) close(f);
	(void)!write(2, "log rotated\n", 12);
	return 1;
}

/* ---- output queue size ------------------------------------------------------------------------------------------
 * New capacity of a drained queue that held at most `hi` bytes in the last second: the smallest power-of-two multiple
 * of `min` that is at least twice that (room for the next burst), at most `max`; `cap` when that is not smaller. */
static inline int q_target(int hi, int cap, int min, int max)
{
	int t = min;

	while (t < hi * 2 && t < max) t *= 2;
	if (t > max) t = max;
	return t < cap ? t : cap;
}

/* ---- AWB sample grid ---------------------------------------------------------------------------------------------
 * post_awb_sample reads every `step`-th byte i of the NV12 chroma plane (width w) and the luma byte above it, at row
 * 2 * (i / w), column i % w. awb_grid_next() moves (col, yoff) along with i += step without a division (W2, audit
 * 2026-11-24: i / W was a library division per sample on the ARM926): start at col = yoff = 0, call it after each
 * sample; yoff stays 2 * (i / w) * w + i % w for any w > 0. */
static inline void awb_grid_next(int *col, int *yoff, int step, int w)
{
	*col += step; *yoff += step;
	while (*col >= w) { *col -= w; *yoff += w; }	/* next chroma row = two luma rows down: -w + 2w */
}

/* ---- parameter sets already in a frame (AU-26 d, 2026-12-04) ----------------------------------------------------
 * 1 when the NAL header bytes hdr[0..n) hold what a decoder needs before an IDR: SPS and PPS, and the VPS for H.265.
 * The free encoder puts VPS/SPS/PPS in front of every IDR (freeenc.h, fe_encode): tc100_rtsp sends its own copy only
 * before an IDR without them (the vendor encoder, or a stream that leaves them out). */
static inline int nal_hdrs_have_ps(const unsigned char *hdr, int n, int hevc)
{
	int have = 0, i;

	for (i = 0; i < n; i++) {
		int t = hevc ? (hdr[i] >> 1) & 63 : hdr[i] & 31;

		if (hevc && t == 32) have |= 4;
		else if (t == (hevc ? 33 : 7)) have |= 1;
		else if (t == (hevc ? 34 : 8)) have |= 2;
	}
	return have == (hevc ? 7 : 3);
}

/* ---- one NAL scan per frame ------------------------------------------------------------------------------------
 * The encoder output is uncached memory: it is copied once (memcpy) and the Annex B start codes are found once in the
 * copy, into a small table (offset of the NAL header byte, length up to the next start code with its leading zeros
 * trimmed, header byte). Same cut as next_nal() of tc100_rtsp.c. */
#define NALT_MAX 20
struct nal_tab {
	int n;
	unsigned off[NALT_MAX], len[NALT_MAX];
	unsigned char hdr[NALT_MAX];	/* first NAL byte (H.264: type = hdr & 31, H.265: (hdr >> 1) & 63) */
};

/* fills t (at most NALT_MAX NALs, the rest of the frame is ignored); returns t->n */
static inline int nal_scan(struct nal_tab *t, const unsigned char *d, unsigned len)
{
	unsigned i = 0, start = 0;
	int have = 0;

	t->n = 0;
	while (i + 3 <= len) {
		if (d[i + 2] > 1) { i += 3; continue; }	/* no start code can begin at i, i+1 or i+2 */
		if (d[i] == 0 && d[i + 1] == 0 && d[i + 2] == 1) {
			if (have && t->n < NALT_MAX) {
				unsigned e = i;

				while (e > start && d[e - 1] == 0) e--;
				t->off[t->n] = start; t->len[t->n] = e - start; t->hdr[t->n] = d[start]; t->n++;
			}
			start = i + 3; have = start < len;
			i += 3;
		} else i++;
	}
	if (have && t->n < NALT_MAX) {
		t->off[t->n] = start; t->len[t->n] = len - start; t->hdr[t->n] = d[start]; t->n++;
	}
	return t->n;
}

/* ---- RTP 90 kHz timestamp from monotonic capture time (us) -----------------------------------------------------
 * Anchors *base_us on first call and guarantees monotonic non-decreasing timestamps even if the first V4L2 buffer
 * carried an earlier IRQ timestamp than t0. */
static inline uint32_t rtp_ts_from_us(uint64_t cap_us, uint64_t *base_us, uint64_t *last_us)
{
	if (!*base_us) {
		*base_us = cap_us;
		*last_us = cap_us;
		return 0;
	}
	if (cap_us < *base_us) cap_us = *base_us;
	if (cap_us < *last_us) cap_us = *last_us;
	*last_us = cap_us;
	return (uint32_t)(((cap_us - *base_us) * 9ULL) / 100ULL);
}

/* ---- Integer RFC 3550-style capture-to-send jitter estimator (us) ----------------------------------------------
 * Tracks EWMA (ewma_us += (D - ewma_us) / 16) and per-window max of transit-time variance D in microseconds.
 * Ignores first sample and pauses > 2 s so idle transitions or restarts do not poison the estimate. */
struct rtp_jit {
	uint64_t prev_cap_us, prev_tx_us;
	uint32_t ewma_us, max_us;
	int have_prev;
};

static inline void rtp_jit_sample(struct rtp_jit *j, uint64_t cap_us, uint64_t tx_us)
{
	if (j->have_prev && cap_us >= j->prev_cap_us && tx_us >= j->prev_tx_us &&
	    cap_us - j->prev_cap_us <= 2000000ULL && tx_us - j->prev_tx_us <= 2000000ULL) {
		int64_t cur = (int64_t)(tx_us - cap_us);
		int64_t prev = (int64_t)(j->prev_tx_us - j->prev_cap_us);
		int64_t d = cur - prev;
		uint32_t du;

		if (d < 0) d = -d;
		du = d > 2000000LL ? 2000000u : (uint32_t)d;
		if (du > j->max_us) j->max_us = du;
		j->ewma_us = (uint32_t)((int32_t)j->ewma_us + (((int32_t)du - (int32_t)j->ewma_us) / 16));
	}
	j->prev_cap_us = cap_us;
	j->prev_tx_us = tx_us;
	j->have_prev = 1;
}

static inline void rtp_jit_reset_window(struct rtp_jit *j) { j->max_us = 0; }

#endif
