#include "rtsp_internal.h"

/* ---- automatic bit rate (RTSP_ABR, on unless 0, item 18 of the implementer list) ---- */
int abr_on, abr_cur, abr_base, abr_min, night_kbps_now;
static int abr_calm;
static unsigned long abr_last_dr;
void *abr_enc;
unsigned abr_gen;

void abr_tick(unsigned long dropped)
{
	unsigned long d = dropped >= abr_last_dr ? dropped - abr_last_dr : 0;	/* a client gone takes its count away */
	int want, r;

	abr_last_dr = dropped;
	if (!abr_on || !S[0].enc || !p_set_br) return;
	if (S[0].enc != abr_enc || enc_gen != abr_gen) { abr_enc = S[0].enc; abr_gen = enc_gen; abr_cur = abr_base; abr_calm = 0; }	/* (re)opened at the setting */
	want = abr_cur;
	if (d >= 3) { want = abr_cur * 7 / 10; if (want < abr_min) want = abr_min; abr_calm = 0; }
	else if (abr_cur < abr_base && ++abr_calm >= 6) { want = abr_cur + abr_base / 10; if (want > abr_base) want = abr_base; abr_calm = 0; }
	if (want == abr_cur) return;
	/* NIGHT-CEIL: under a night ceiling the encoder gets the lower of the two; ABR keeps its own rate (abr_cur) */
	r = p_set_br(S[0].enc, night_kbps_now > 0 && want > night_kbps_now ? night_kbps_now : want);
	LOG("ABR: %lu frames skipped in 5 s: main bit rate %d -> %d kbit/s (ak_venc_set_br: %d)\n", d, abr_cur, want, r);
	if (night_kbps_now > 0 && want > night_kbps_now) LOG("ABR: the night ceiling (RTSP_NIGHT_KBPS) keeps the encoder at %d kbit/s\n", night_kbps_now);
	if (r == 0) abr_cur = want;	/* R1: md_enc_track sees the new budget per picture at the next picture */
	else { abr_on = 0; LOG("ABR: the encoder refused the bit rate, regulation off\n"); }
}

/* ---- NIGHT-CEIL (2026-11-25): what the night bit rate follows, measured without anybody reading the camera ---------- */
#define NC_HDR "timestamp,uptime_s,kind,bw,entered,gain,gain_min,gain_max,exp_lines,lumi,nr,sharp,contrast,nr3d,nr3d_overflow," \
	"cap_fps,fps_now,budget,vbr,vbr_qp,kbps_set,night_qp_add,night_kbps,window_s,main_frames,main_bytes,main_kbps"
#define NC_SWITCH_S 5		/* the switch row, after the change */
#define NC_SAMPLE_S 600		/* a sample row every 10 min of one mode */
#define NC_FLUSH_S 3600		/* rows wait in RAM at most an hour */
#define NC_STOP_MIN_S 60	/* a stop row needs a minute of window */
static int nc_on = -1;		/* RTSP_NIGHTCEIL_LOG (0 = off); -1 not read yet */
static int nc_started, nc_sw;	/* a mode was marked (frames came); the mode in use came from a switch (1) or the start (0) */
static time_t nc_t0, nc_due, nc_tflush;	/* the start mark; when the switch row is due (0: none); the last append */
static int nc_g = -1, nc_gmin, nc_gmax, nc_gn, nc_lumi, nc_exp;	/* AE: the last read (gain -1: none yet); the window's min, max, reads */
static unsigned long nc_frames, nc_bytes, nc_lframes, nc_lbytes;	/* the sample window; the last STAT interval */
static long nc_secs, nc_lsecs;
static char nc_pend[4096];	/* rows not appended yet (~150 bytes each) */
static int nc_plen;
static int night_qp_now;	/* the night QP step in force (night_enc_sync, below), 0 = none */

static int nc_enabled(void)
{
	if (nc_on < 0) { const char *e = getenv("RTSP_NIGHTCEIL_LOG"); nc_on = !(e && e[0] == '0'); }
	return nc_on;
}

/* every AE read (2 s): the total gain, the mean luma and the exposure lines */
void nc_ae_note(int gain, int lumi, int exp)
{
	if (!nc_enabled()) return;
	nc_g = gain; nc_lumi = lumi; nc_exp = exp;
	if (!nc_gn || gain < nc_gmin) nc_gmin = gain;
	if (!nc_gn || gain > nc_gmax) nc_gmax = gain;
	nc_gn++;
}

static void nc_window_reset(void) { nc_frames = nc_bytes = 0; nc_secs = 0; nc_gn = 0; }

/* the directory: RTSP_NIGHTCEIL_DIR, else /mnt/sd/logs when /mnt/sd is a vfat / exfat card mounted read-write, else
 * /mnt/log; *sd: on the card (the bigger cap) */
static const char *nc_dir(int *sd)
{
	static char d[96];
	const char *e = getenv("RTSP_NIGHTCEIL_DIR"), *m = getenv("RTSP_NIGHTCEIL_MOUNTS");	/* MOUNTS: tests */
	char ln[256], o[136];
	FILE *f;

	*sd = 0;
	if (e && *e) { snprintf(d, sizeof d, "%s", e); *sd = !strncmp(d, "/mnt/sd/", 8); return d; }
	snprintf(d, sizeof d, "/mnt/log");
	if (!(f = fopen(m && *m ? m : "/proc/mounts", "r"))) return d;
	while (fgets(ln, sizeof ln, f)) {	/* "dev mountpoint fs options ..." (no sscanf: libc symbol versions) */
		char *t[4], *p = ln;
		int k = 0;

		while (k < 4) {
			while (*p == ' ') p++;
			if (!*p || *p == '\n') break;
			t[k++] = p;
			while (*p && *p != ' ' && *p != '\n') p++;
			if (*p) *p++ = 0;
		}
		if (k < 4 || strcmp(t[1], "/mnt/sd") || (strcmp(t[2], "vfat") && strcmp(t[2], "exfat"))) continue;
		snprintf(o, sizeof o, ",%s,", t[3]);
		if (!strstr(o, ",ro,")) { snprintf(d, sizeof d, "/mnt/sd/logs"); *sd = 1; }
	}
	fclose(f);
	return d;
}

/* keep the header and the last cap rows, once the file is 25 rows over (as memwatch.sh) */
static void nc_trim(const char *path, int cap)
{
	struct stat st;
	char tmp[160], *b;
	long i, rows = 0, skip;
	int fd;

	fd = open(path, O_RDONLY | O_NOFOLLOW);
	if (fd < 0) return;
	if (fstat(fd, &st) || st.st_size < (off_t)(cap + 26) * 40 || st.st_size > (4 << 20)) { close(fd); return; }	/* a row is > 40 bytes */
	if (!(b = malloc((size_t)st.st_size))) { close(fd); return; }
	if (read(fd, b, (size_t)st.st_size) != (ssize_t)st.st_size) { close(fd); free(b); return; }
	close(fd);
	for (i = 0; i < (long)st.st_size; i++) rows += b[i] == '\n';
	rows--;	/* the header */
	if (rows > cap + 25) {
		for (i = 0, skip = rows - cap + 1; i < (long)st.st_size && skip; i++) skip -= b[i] == '\n';	/* past the header and the oldest rows */
		snprintf(tmp, sizeof tmp, "%s.tmp", path);
		fd = open(tmp, O_WRONLY | O_CREAT | O_TRUNC, 0644);
		if (fd >= 0) {
			int ok = write(fd, NC_HDR "\n", strlen(NC_HDR "\n")) == (ssize_t)strlen(NC_HDR "\n") &&
				 write(fd, b + i, (size_t)(st.st_size - i)) == (ssize_t)(st.st_size - i);

			close(fd);
			if (ok) rename(tmp, path); else unlink(tmp);
		}
	}
	free(b);
}

static void nc_flush(int at_stop)
{
	const char *d, *rc = getenv("RTSP_NIGHTCEIL_ROWS");
	char path[128];
	int sd, fd, cap;

	nc_tflush = mono_t();
	if (!nc_plen) return;
	d = nc_dir(&sd);
	(void)!mkdir(d, 0755);
	snprintf(path, sizeof path, "%s/nightceil.csv", d);
	fd = open(path, O_WRONLY | O_CREAT | O_APPEND, 0644);
	if (fd >= 0) {
		if (lseek(fd, 0, SEEK_END) == 0) (void)!write(fd, NC_HDR "\n", strlen(NC_HDR "\n"));
		(void)!write(fd, nc_pend, (size_t)nc_plen);
		close(fd);
		cap = rc && *rc ? atoi_(rc) : sd ? 2016 : 504;
		if (cap > 20000) cap = 20000;	/* RTSP_NIGHTCEIL_ROWS bounded: the trim gives up above 4 MiB */
		if (!sd || at_stop) nc_trim(path, cap < 24 ? 24 : cap);
	}
	nc_plen = 0;
}

/* a parameter of ak39_vi, one token ("" when absent) */
static void nc_sys(const char *name, char *o, int n)
{
	char p[96];
	int fd, r, i;

	o[0] = 0;
	snprintf(p, sizeof p, "/sys/module/ak39_vi/parameters/%s", name);
	if ((fd = open(p, O_RDONLY)) < 0) return;
	r = (int)read(fd, o, (size_t)n - 1);
	close(fd);
	if (r < 0) r = 0;
	o[r] = 0;
	for (i = 0; o[i]; i++) if (o[i] == '\n' || o[i] == ' ' || o[i] == ',') { o[i] = 0; break; }
}

/* one row of the given kind over a window of secs seconds */
static void nc_row(const char *kind, long secs, unsigned long frames, unsigned long bytes)
{
	char g[64], enc[80], n3[16], ov[24], r[400];
	int n;

	if (nc_g >= 0) snprintf(g, sizeof g, "%d,%d,%d,%d,%d", nc_g, nc_gn ? nc_gmin : nc_g, nc_gn ? nc_gmax : nc_g, nc_exp, nc_lumi);
	else snprintf(g, sizeof g, ",,,,");
	if (free_enc && S[0].enc) {
		const struct fe_enc *fe = S[0].enc;
		int q = fe->rc.vbr_qp > 0 ? fe->rc.vbr_qp : fe->rc.qmin + RC_VBR_QOFF;

		snprintf(enc, sizeof enc, "%d,%ld,%d,%d,%d", fe->fps_now, (long)fe->rc.budget, fe->rc.vbr, q > fe->rc.qmax ? fe->rc.qmax : q,
			 fe->rc.kbps);
	} else snprintf(enc, sizeof enc, ",,,,");
	nc_sys("nr3d", n3, sizeof n3);
	nc_sys("nr3d_overflow", ov, sizeof ov);
	n = snprintf(r, sizeof r, "%ld,%ld,%s,%d,%s,%s,%d,%d,%d,%s,%s,%d,%s,%d,%d,%ld,%lu,%lu,%llu\n",
		     (long)time(NULL), (long)mono_t(), kind, bw_want ? 1 : 0, nc_sw ? "switch" : "start", g, nr_now, sharp_now,
		     p_tune ? p_con : 0, n3, ov, cap_fps_now(), enc, night_qp_now, night_kbps_now, secs, frames, bytes,
		     secs > 0 ? (unsigned long long)bytes * 8 / (unsigned long long)secs / 1000 : 0ULL);
	if (n <= 0 || n >= (int)sizeof r) return;
	if (nc_plen + n > (int)sizeof nc_pend) nc_flush(0);
	memcpy(nc_pend + nc_plen, r, (size_t)n);
	nc_plen += n;
}

/* the start (change 0, the first picture) or a black-and-white change (change 1): a switch row is due NC_SWITCH_S later */
void nc_mark(int change)
{
	time_t now;

	if (!nc_enabled()) return;
	now = mono_t();
	if (!change) { nc_t0 = now; nc_sw = 0; }
	else nc_sw = nc_started && now - nc_t0 >= NC_SWITCH_S;
	nc_started = 1;
	nc_due = now + NC_SWITCH_S;
	nc_window_reset();
}

/* every STAT tick (5 s): the interval's main stream pictures and bytes */
void nc_tick(long secs, unsigned long frames, unsigned long bytes)
{
	time_t now;

	if (!nc_enabled() || !nc_started) return;
	now = mono_t();
	nc_lsecs = secs; nc_lframes = frames; nc_lbytes = bytes;
	nc_secs += secs; nc_frames += frames; nc_bytes += bytes;
	if (nc_due && now >= nc_due) { nc_due = 0; nc_row("switch", nc_lsecs, nc_lframes, nc_lbytes); nc_flush(0); }
	if (nc_secs >= NC_SAMPLE_S) { nc_row("sample", nc_secs, nc_frames, nc_bytes); nc_window_reset(); }
	if (nc_plen && now - nc_tflush >= NC_FLUSH_S) nc_flush(0);
}

/* the end of the process: the window so far, and every row waiting */
void nc_stop(void)
{
	if (!nc_enabled() || !nc_started) return;
	if (!nc_due && nc_secs >= NC_STOP_MIN_S) nc_row("stop", nc_secs, nc_frames, nc_bytes);
	nc_flush(1);
}

/* ---- NIGHT-CEIL, the night setting of the main stream (the ceiling is on by default since 3.0.2-rc8: 900 kbit/s) ------- */
#define NIGHT_KBPS_DEFAULT 900	/* RTSP_NIGHT_KBPS when the key is absent or empty */
static int night_qp_add, night_kbps;	/* RTSP_NIGHT_VBR_QP_ADD, RTSP_NIGHT_KBPS */
static int ns_bw = -1, ns_qp_on, ns_day_qp;	/* the mode applied (-1: none yet); the night QP is on; the day value it replaced */
static unsigned ns_gen;
static void *ns_enc;

static void night_cfg_read(void)
{
	const char *q = getenv("RTSP_NIGHT_VBR_QP_ADD"), *k = getenv("RTSP_NIGHT_KBPS");
	int a = q && *q ? atoi_(q) : 0, b = k && *k ? atoi_(k) : NIGHT_KBPS_DEFAULT;

	night_qp_add = a < 0 ? 0 : a > 6 ? 6 : a;
	night_kbps = b <= 0 ? 0 : b < 100 ? 100 : b;
}

/* the main bit rate without the night ceiling */
static int main_kbps_base(void)
{
	return abr_on && abr_cur > 0 && abr_enc == S[0].enc && abr_gen == enc_gen ? abr_cur : abr_base;
}

/* every picture, once the encoders are open: the night setting follows bw_want and a new main encoder */
void night_enc_sync(void)
{
	void *e = S[0].enc;
	struct fe_enc *fe = free_enc ? e : NULL;
	int fresh, night, base, old_r, new_r, cap, want, chg = 0, n = 0;
	char m[240];

	if (!e || (bw_want == ns_bw && enc_gen == ns_gen && e == ns_enc)) return;
	fresh = enc_gen != ns_gen || e != ns_enc;
	if (bw_want != ns_bw) night_cfg_read();
	ns_bw = bw_want; ns_gen = enc_gen; ns_enc = e;
	night = bw_want != 0;
	m[0] = 0;
	if (fresh) ns_qp_on = 0;	/* a new encoder is at the configured QP */
	want = night && night_qp_add > 0;
	if (want && !ns_qp_on && (!fe || !fe->rc.vbr)) {
		n += snprintf(m + n, sizeof m - n, ", VBR quality QP unchanged (%s)", fe ? "CBR" : "vendor encoder");
	} else if (want && !ns_qp_on) {
		int b;

		ns_day_qp = fe->rc.vbr_qp;
		b = ns_day_qp > 0 ? ns_day_qp : fe->rc.qmin + RC_VBR_QOFF;
		fe_set_vbr_qp(fe, b + night_qp_add);
		ns_qp_on = 1; chg = 1;
		n += snprintf(m + n, sizeof m - n, ", VBR quality QP %d -> %d (RTSP_NIGHT_VBR_QP_ADD=%d)", b, fe->rc.vbr_qp, night_qp_add);
	} else if (!want && ns_qp_on) {
		int was = fe->rc.vbr_qp;

		fe_set_vbr_qp(fe, ns_day_qp);
		ns_qp_on = 0; chg = 1;
		n += snprintf(m + n, sizeof m - n, ", VBR quality QP %d -> %d", was, ns_day_qp > 0 ? ns_day_qp : fe->rc.qmin + RC_VBR_QOFF);
	}
	night_qp_now = ns_qp_on ? night_qp_add : 0;
	cap = night && night_kbps > 0 ? night_kbps : 0;
	base = main_kbps_base();
	old_r = fresh ? abr_base : night_kbps_now > 0 && night_kbps_now < base ? night_kbps_now : base;
	new_r = cap > 0 && cap < base ? cap : base;
	if (new_r != old_r && n < (int)sizeof m - 80) {
		if (!p_set_br) n += snprintf(m + n, sizeof m - n, ", main bit rate unchanged (no rate call)");
		else {
			int r = p_set_br(e, new_r);

			if (!r) chg = 1;
			n += snprintf(m + n, sizeof m - n, ", main bit rate %d -> %d kbit/s%s", old_r, new_r, r ? " refused" : "");
		}
	}
	night_kbps_now = p_set_br ? cap : 0;
	if (chg) md_enc_restart();
	if (n > 2) LOG("night setting (%s%s): %s\n", night ? "night" : "day", fresh ? ", new main encoder" : "", m + 2);
}
