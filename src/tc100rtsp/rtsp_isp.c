#include "rtsp_internal.h"

/* ---- picture post-processing, done while the frame is copied to the encoder buffer ----------------------------
 * - live image tuning (Image page: brightness, contrast, saturation, hue) from config/isp_tune.conf when ISP_TUNE=1
 *   in boot.conf (sharpness needs a filter and is not done)
 * - grey-world white balance of the colour cast the ISP leaves (off when config/awb.off exists)
 * - privacy masks (isp_tune.conf MASK1..4 = x1,y1,x2,y2 in percent, MASK_COLOR) and the clock overlay
 *   (rtspserver.conf osdenabled / osdtext / [0] osdx osdy osdfontsize): burned in before the encoder, like the vendor ISP */
static unsigned char ylut[256], ulut[256], vlut[256];
static int p_ytune, p_hue, p_mask[4][4], p_mcol = 16, p_osd, p_osdx = 20, p_osdy = 24, p_osdsz = 32;
int p_tune, p_bri, p_con, p_sat;
static int p_awb = 1, p_du, p_dv;
static char p_fmt[64] = "%H:%M:%S %d.%m.%Y";

static int clampi(int v) { return v < 0 ? 0 : v > 255 ? 255 : v; }

/* the mains frequency of a country (ISO 3166 alpha-2): 60 Hz in most of the Americas, South Korea, Taiwan, the
 * Philippines, Saudi Arabia and a few islands; 50 Hz elsewhere; 0 for Japan (both: east 50, west 60) and unknown codes */
static int mains_hz(const char *cc)
{
	static const char hz60[] = "US CA MX BR CO VE EC PE CR GT HN NI PA SV DO PR CU BS BZ JM HT LR KN LC VC TT AG BB DM GD "
				   "GU AS MP VI PH KR TW SA AW BM KY MS TC VG";
	char c[3];
	const char *p;

	if (!cc || !cc[0] || !cc[1] || cc[2]) return 0;
	c[0] = (char)(cc[0] & ~0x20); c[1] = (char)(cc[1] & ~0x20); c[2] = 0;
	if (c[0] < 'A' || c[0] > 'Z' || c[1] < 'A' || c[1] > 'Z') return 0;
	if (!strcmp(c, "JP")) return 0;
	for (p = hz60; *p; p += p[2] ? 3 : 2)
		if (p[0] == c[0] && p[1] == c[1]) return 60;
	return 50;
}

static int p_sharp, p_dnr, p_expct, p_hz;	/* isp_tune.conf SHARPNESS (-50..50), DENOISE (-50..50), EXPOSURE_MAX_PCT (10..100, 0 = no cap), POWER_HZ (50, 60, 0 = off): done by the ISP */
static int tune_hw = -1;	/* tune_hw: brightness, contrast, saturation done by the ISP (-1 not tried) */
int tune_dirty = 1, bw_want, bw_isp;	/* bw: black and white asked (night), done by the ISP */
/* B4 (audit 2026-11-24): the HUE setting and the CPU hue table are two things. hue_cfg is the setting (post_apply, 0 when
 * ISP_TUNE is off); hue_hw says whether the ISP takes it (-1 not tried yet, 0 no, 1 yes: AK_ISP_SET_HUE in tune_hw_apply);
 * hue_want is what the ISP was given; p_hue is the hue of the CPU table (post_copy, post_sub_copy, dm_clean), 0 = no
 * table. p_hue used to be the setting and the flag at once: set to 0 once the ISP took the hue, so the next
 * tune_hw_apply (every black-and-white switch) gave the ISP hue 0. */
int hue_cfg;
static int hue_hw = -1, hue_want;
static int hue_c = 256, hue_s;	/* cos/sin of |p_hue|*0.6 deg (x256), precomputed on change to avoid per-pixel divide */
static void hue_cpu_sync(void)
{
	static const int cs[] = { 256, 255, 253, 249, 244, 237, 230, 221 };	/* cos/sin of 0..~21 degrees (x256), index = |hue|*7/50 */
	static const int sn[] = { 0, 24, 48, 71, 94, 115, 135, 154 };
	int k;

	p_hue = hue_hw == 1 ? 0 : hue_cfg;	/* the table only when the ISP does not take the hue */
	k = (p_hue < 0 ? -p_hue : p_hue) * 7 / 50;
	if (k > 7) k = 7;
	hue_c = cs[k];
	hue_s = p_hue < 0 ? -sn[k] : sn[k];
}

static int lut_id(const unsigned char *t) { for (int i = 0; i < 256; i++) if (t[i] != i) return 0; return 1; }
static int lut_y_id, lut_uv_id;	/* the tables are identity (nothing to apply): worked out when they change, not per picture */

static void post_luts(void)
{
	int i;
	int cf = 100 + p_con * 2, sf = 100 + p_sat * 2, sw = p_tune && tune_hw != 1;

	p_ytune = sw && (p_bri || p_con);
	for (i = 0; i < 256; i++) {
		ylut[i] = (unsigned char)(p_ytune ? clampi((i - 128) * cf / 100 + 128 + p_bri * 2) : i);
		ulut[i] = (unsigned char)clampi(128 + (i - 128) * (sw ? sf : 100) / 100 - p_du);
		vlut[i] = (unsigned char)clampi(128 + (i - 128) * (sw ? sf : 100) / 100 - p_dv);
	}
	lut_y_id = lut_id(ylut); lut_uv_id = lut_id(ulut) && lut_id(vlut);
}

/* the picture settings (called by cfg_reload when boot.conf, isp_tune.conf or rtspserver.conf changed) */
void post_apply(void)
{
	static const char *fn[3] = { CONF "boot.conf", CONF "isp_tune.conf", CONF "rtspserver.conf" };
	int i;
	char v[80];

	p_tune = cfg_get(fn[0], "", "ISP_TUNE", v, sizeof v) && truthy(v);
	p_bri = p_con = p_sat = hue_cfg = p_sharp = p_dnr = p_expct = 0; memset(p_mask, 0, sizeof p_mask); p_mcol = 16;
	/* anti-flicker applies whatever ISP_TUNE is, like the masks: it is about the lamps, not a matter of taste.
	 * POWER_HZ=auto (item 16): the mains frequency of the Wi-Fi country (boot.conf WIFI_COUNTRY) */
	p_hz = 0;
	if (cfg_get(fn[1], "", "POWER_HZ", v, sizeof v)) {
		if (!strcmp(v, "auto")) {
			char cc[8];

			p_hz = cfg_get(CONF "boot.conf", "", "WIFI_COUNTRY", cc, sizeof cc) ? mains_hz(cc) : 0;
		} else p_hz = atoi_(v);
	}
	if (p_hz != 50 && p_hz != 60) p_hz = 0;
	if (p_tune) {
		if (cfg_get(fn[1], "", "BRIGHTNESS", v, sizeof v)) p_bri = atoi_(v);
		if (cfg_get(fn[1], "", "SHARPNESS", v, sizeof v)) p_sharp = atoi_(v);
		if (cfg_get(fn[1], "", "DENOISE", v, sizeof v)) p_dnr = atoi_(v);
		if (cfg_get(fn[1], "", "EXPOSURE_MAX_PCT", v, sizeof v)) p_expct = atoi_(v);
		if (cfg_get(fn[1], "", "CONTRAST", v, sizeof v)) p_con = atoi_(v);
		if (cfg_get(fn[1], "", "SATURATION", v, sizeof v)) p_sat = atoi_(v);
		if (cfg_get(fn[1], "", "HUE", v, sizeof v)) hue_cfg = atoi_(v);
	}
	/* privacy masks apply whatever ISP_TUNE is */
	for (i = 0; i < 4; i++) {
		char k[8];

		snprintf(k, sizeof k, "MASK%d", i + 1);
		if (cfg_get(fn[1], "", k, v, sizeof v)) sscanf_4(v, p_mask[i]);
	}
	if (cfg_get(fn[1], "", "MASK_COLOR", v, sizeof v)) p_mcol = !strcmp(v, "white") ? 235 : !strcmp(v, "gray") ? 128 : 16;
	p_osd = cfg_get(fn[2], "", "osdenabled", v, sizeof v) && v[0] == '1';
	if (cfg_get(fn[2], "", "osdtext", v, sizeof v) && v[0]) snprintf(p_fmt, sizeof p_fmt, "%.63s", v);
	if (cfg_get(fn[2], "0", "osdx", v, sizeof v)) p_osdx = atoi_(v);
	if (cfg_get(fn[2], "0", "osdy", v, sizeof v)) p_osdy = atoi_(v);
	if (cfg_get(fn[2], "0", "osdfontsize", v, sizeof v)) p_osdsz = atoi_(v);
	if (p_osdsz < 8) p_osdsz = 8;
	if (p_osdsz > 128) p_osdsz = 128;	/* values from the file are bounded: drawn before the picture otherwise (R3) */
	p_osdx = p_osdx < 0 ? 0 : p_osdx > 4096 ? 4096 : p_osdx;
	p_osdy = p_osdy < 0 ? 0 : p_osdy > 4096 ? 4096 : p_osdy;
	/* the six effects: -50..50 as every writer (config/parameter-catalog.json, family image); a hand-edited file too */
	p_bri = p_bri < -50 ? -50 : p_bri > 50 ? 50 : p_bri;
	p_con = p_con < -50 ? -50 : p_con > 50 ? 50 : p_con;
	p_sat = p_sat < -50 ? -50 : p_sat > 50 ? 50 : p_sat;
	hue_cfg = hue_cfg < -50 ? -50 : hue_cfg > 50 ? 50 : hue_cfg;
	hue_cfg = p_tune ? hue_cfg : 0;
	hue_cpu_sync();	/* ISP hue: no table, also in the up to 0.5 s before tune_hw_apply gives the ISP the new value */
	p_sharp = p_sharp < -50 ? -50 : p_sharp > 50 ? 50 : p_sharp;
	p_dnr = p_dnr < -50 ? -50 : p_dnr > 50 ? 50 : p_dnr;
	p_expct = p_expct < 10 || p_expct >= 100 ? 0 : p_expct;
	tune_dirty = 1;
	post_luts();
}

/* hue: rotate (U,V) by p_hue * 0.6 degrees, fixed point */
static void hue_pair(unsigned char *u, unsigned char *v)
{
	int c = hue_c, s = hue_s;
	int a = *u - 128, b = *v - 128;

	*u = (unsigned char)clampi(128 + (a * c - b * s) / 256);
	*v = (unsigned char)clampi(128 + (a * s + b * c) / 256);
}

/* White balance in the ISP (default; RTSP_ISPAWB=0: software tables): the same grey-world measure steers the ISP's own white balance through
 * its extra red and blue gains (AK_ISP_SET_AWB_EX: r_gain * rgain_ex / 256, b_gain * bgain_ex / 256, for each of its
 * 10 colour temperature ranges), so the picture comes out neutral and no table is applied to the 1.5 MB of chroma.
 * The tuning file's values are read once the video runs (the ISP loads them at each start) and kept as the base. */
struct isp_awb_ctrl { int rmax, rmin, gmax, gmin, bmax, bmin, rex, bex; };
struct isp_awb_ex { int en; struct isp_awb_ctrl c[10]; };
#define ISP_SET_AWB_EX _IOW('I', 115, int)	/* as the driver defines them (size field int, the struct is copied) */
#define ISP_GET_AWB_EX _IOR('I', 116, int)
static int awb_hw = -1, awb_fd = -1, ex_r = 256, ex_b = 256;	/* awb_hw: -1 not tried, 0 software, 1 ISP */
/* AWB-06 (2026-12-16, from antibill51): the grey-world loop assumed a grey scene; on a green garden it pushed the extra
 * red / blue gains to x1.7 / x1.9 (awb_max 1536 = x6) and the picture came out grey and dull. RTSP_AWB_MAX=340
 * keeps the extra gain within x1.33 (automatic mode, or manual without RTSP_AWB_RATIO=1) with a mirrored floor. Not the
 * default (3.5.1): our cameras need more, see AWB_RATIO_MAX. */
static int awb_max = 1536, awb_grey = 1, awb_state_on = 1, awb_saved_r = 256, awb_saved_b = 256, awb_last_tu, awb_last_tv;
static struct isp_awb_ex awb0;

/* AWB-05 (2026-11-14): the ISP's own automatic white balance recomputes its gains every few frames and swung the colour
 * of a still, steadily lit scene by +-20 (Cb / Cr of the whole picture, one sample a second) even on one colour-temperature
 * region and with our loop off; frozen (manual mode, the same gains) the same scene stayed within +-1.4 (the .11, evening
 * lamp light). So by default the ISP runs in manual white balance (AK_ISP_SET_WB_TYPE 0) at the gains its automatic mode
 * had reached, and our grey-world loop (AWB-03: slow, averaged, locked) moves those manual gains: mwb = base * ex / 256.
 * In manual mode the ISP applies AK_ISP_SET_MWB and nothing else (the extra gains of AWB_EX are not used). RTSP_AWB_MANUAL=0
 * keeps the ISP's automatic mode with our extra gains on top (rc44). The mode is checked every 10 s with the hysteresis
 * (awb_attr_apply): the ISP loads its tuning again with the day / night parameter set. */
struct isp_mwb { unsigned short r, g, b; short ro, go, bo; };
struct isp_wb_stat { unsigned int R[10], G[10], B[10], cnt[10]; unsigned short r, g, b; short ro, go, bo; unsigned short idx, st[10]; };
#define ISP_SET_WB_TYPE _IOW('I', 83, int)
#define ISP_GET_WB_TYPE _IOR('I', 84, int)
#define ISP_GET_AWB_STAT _IOR('I', 89, int)
#define ISP_SET_MWB _IOW('I', 99, int)
static int awb_manual = 1, awb_ratio_on = 0, mwb_r, mwb_g, mwb_b;	/* awb_manual: wanted; mwb_*: the base (the ISP's automatic gains at start) */
/* AWB-07: R/G and B/G bounds of the manual-mode gains, x256 (1.0 .. 1.75). Off by default (RTSP_AWB_RATIO=1 turns them on,
 * with AWB-08): made for one green outdoor scene, they cut the blue our two cameras settle on (B/G 1.87 and 1.98 by day,
 * 2.52 and 2.74 under lamps, awb.state of 2026-12-21..23) and would leave the picture yellow. */
#define AWB_RATIO_MIN 256
#define AWB_RATIO_MAX 448
static int awb_loaded_mr, awb_loaded_mg, awb_loaded_mb, awb_saved_mwb, awb_saved_bw = -1;
#define AWB_STATE_MAX_AGE (6 * 3600)
/* AWB-NIGHT (2026-11-23): at night (/tmp/tc100_bw, written by night-mode before the IR light and the IR cut) the loop is
 * paused and the ISP gets its automatic white balance back (AK_ISP_SET_WB_TYPE 1, neutral extra gains), because the ISP
 * stayed in manual mode across the day -> night parameter set with the gains of the last dusk (the .24: bex 1228 = x4.8,
 * 1618 kbit/s all night against 650 after a start at night). The day gains are kept and used again at dawn. Nothing is
 * saved to awb.state at night. RTSP_AWB_NIGHT=0 keeps the 3.0.1 behaviour (the loop only stops measuring). */
#define AWB_DAY_EX_MAX 900	/* a day state above this extra gain (x3.5) is not loaded: see awb_state_load */
static int awb_night_on = 1, awb_paused, awb_day_r = 256, awb_day_b = 256, awb_warm;
/* AWB-SHORTDAY (2026-12-02): a day shorter than this after a night (a lamp switched on in the room at night, the
 * IPCAM2 on 12-01: 4 min of "day", the loop tuned to the lamp) does not replace the day gains kept for the morning.
 * RTSP_AWB_SHORT_DAY=<seconds>, 0 = the 3.2.2 behaviour (the gains of any day are kept). */
static int awb_short_day_s = 900;
static time_t awb_resume_t;	/* monotonic second of the last awb_day_resume, 0 = this day did not start from a night */
static int awb_manual_on(void)
{
	struct isp_wb_stat st;
	unsigned short t = 0;

	if (awb_night_on && bw_want) return -1;	/* AWB-NIGHT: nothing puts the ISP in manual mode at night */
	if (!mwb_r) {
		memset(&st, 0, sizeof st);
		if (ioctl(awb_fd, ISP_GET_AWB_STAT, &st) < 0 || !st.r || !st.g || !st.b) return -1;
		mwb_r = st.r; mwb_g = st.g; mwb_b = st.b;
		/* AWB-08 (2026-12-16, from antibill51): the ISP's G gain at start varies (256..385) with the light of the moment;
		 * 385 gave a washed, over-bright picture. Normalise the base to G = 262 while keeping the R/G and B/G ratios. */
		if (awb_ratio_on && mwb_g > 280) { mwb_r = mwb_r * 262 / mwb_g; mwb_b = mwb_b * 262 / mwb_g; mwb_g = 262; }
	}
	if (ioctl(awb_fd, ISP_SET_WB_TYPE, &t) < 0) return -1;
	return 0;
}
static int awb_hw_set(void)
{
	if (awb_manual && mwb_r && !awb_paused) {
		struct isp_mwb m = { 0 };
		int r = mwb_r * ex_r / 256, b = mwb_b * ex_b / 256;

		m.r = (unsigned short)(r < 1 ? 1 : r > 4095 ? 4095 : r);
		m.g = (unsigned short)mwb_g;
		m.b = (unsigned short)(b < 1 ? 1 : b > 4095 ? 4095 : b);
		return ioctl(awb_fd, ISP_SET_MWB, &m);
	}
	struct isp_awb_ex a = awb0;

	for (int i = 0; i < 10; i++) { a.c[i].rex = awb0.c[i].rex * ex_r / 256; a.c[i].bex = awb0.c[i].bex * ex_b / 256; }
	return ioctl(awb_fd, ISP_SET_AWB_EX, &a);
}

int awb_poll_off(void)
{
	int a = access(CONF "awb.off", F_OK) ? 1 : 0;

	if (a == p_awb) return 0;
	p_awb = a;
	if (!a) {
		p_du = p_dv = 0;
		if (awb_hw == 1) { ex_r = ex_b = 256; awb_hw_set(); }
	}
	return 1;
}

#ifndef AWB_MANUAL_AFTER
#define AWB_MANUAL_AFTER 20	/* samples (0.5 s each: 10 s) of the ISP's automatic mode before the manual mode takes over */
#endif
/* From the loop (first sample of the night) and from awb_hw_init (a start at night, or the re-init the parameter set switch causes:
 * isp_bases_reset closes the ISP and awb_hw_init runs again). Idempotent: the day gains kept at the first call survive the
 * later ones, and the ISP is put in automatic mode every time (the tuning reload and the kernel may have left it manual). */
static void awb_night_pause(void)
{
	unsigned short t = 1;	/* WB_OPS_TYPE_AUTO */
	int rc;

	if (!awb_paused) {
		time_t d = awb_resume_t ? mono_t() - awb_resume_t : -1;

		if (d >= 0 && d < awb_short_day_s)
			LOG("AWB-05: day of %lds after a night, its gains (rex %d bex %d) are not kept\n", (long)d, ex_r, ex_b);
		else {
			awb_day_r = ex_r > AWB_DAY_EX_MAX ? AWB_DAY_EX_MAX : ex_r;	/* a dusk gain above the day limit does not come back at dawn */
			awb_day_b = ex_b > AWB_DAY_EX_MAX ? AWB_DAY_EX_MAX : ex_b;
		}
		awb_paused = 1;
	}
	ex_r = ex_b = 256;
	rc = ioctl(awb_fd, ISP_SET_WB_TYPE, &t);
	awb_hw_set();	/* automatic path (awb_paused): the tuning file's own extra gains */
	if (rc < 0) LOG("AWB-05 paused (night), but the ISP refused its automatic mode (%s) (day gains kept: rex %d bex %d)\n", strerror(errno), awb_day_r, awb_day_b);
	else LOG("AWB-05 paused (night), ISP auto (day gains kept: rex %d bex %d)\n", awb_day_r, awb_day_b);
}
static void awb_day_resume(void)
{
	if (!awb_paused) return;
	awb_paused = 0;
	awb_resume_t = mono_t();
	if (!awb_resume_t) awb_resume_t = 1;
	ex_r = awb_day_r; ex_b = awb_day_b;
	awb_warm = 0;
	if (awb_manual && mwb_r) {
		if (awb_manual_on() == 0) {
			awb_hw_set();
			LOG("AWB-05 resumed from saved day gains r %d g %d b %d (rex %d bex %d)\n", mwb_r, mwb_g, mwb_b, ex_r, ex_b);
			return;
		}
		mwb_r = mwb_g = mwb_b = 0;
		awb_manual = 0;
	}
	awb_hw_set();
	LOG("AWB-05 resumed from saved day gains rex %d bex %d (ISP automatic mode%s)\n", ex_r, ex_b, awb_manual ? ", manual mode after the warm-up" : "");
}
static void awb_manual_start(void)
{
	if (awb_manual_on() == 0) {
		/* the base is the ISP's automatic result; our saved extra gains (awb.state) belong to the automatic mode: 1x */
		ex_r = ex_b = 256;
		awb_hw_set();
		LOG("white balance: ISP in manual mode at its gains r %d g %d b %d, steered by the grey-world loop\n", mwb_r, mwb_g, mwb_b);
	} else {
		awb_manual = 0;
		LOG("white balance: the ISP refused the manual mode: its automatic mode stays, with extra gains\n");
	}
}

/* AWB-04 (2026-11-14): the ISP's own white balance changed its colour-temperature region (and with it the colour matrix)
 * after only 2 frames of a 12 % majority (tuning file: colortemp_stable_cnt_thresh 2): under lamp or mixed light it jumped
 * between regions 25 times a minute, the tint cycle the owner saw on both cameras. That one field is both the frame count
 * and the majority margin ((128 + n + 13) / 128); n = 60 kept both cameras on one region for minutes (live test). It is
 * raised to RTSP_ISP_AWB_STABLE (default 60, 0 = keep the tuning file's) at start and checked every 10 s, because the ISP
 * loads its tuning again when the day / night parameter set changes. */
struct isp_awb_attr {
	unsigned short g_weight[16], y_low, y_high, err_est, gr_low[10], gb_low[10], gr_high[10], gb_high[10], rb_low[10],
		rb_high[10], auto_wb_step, total_cnt_thresh, stable, envi[10];
};
#define ISP_SET_AWB _IOW('I', 85, int)
#define ISP_GET_AWB _IOR('I', 86, int)
static int awb_stable_want = 60;
static void awb_attr_apply(void)
{
	struct isp_awb_attr a;
	static int logged;

	if (awb_fd < 0) return;
	if (awb_manual && mwb_r && !awb_paused && !(awb_night_on && bw_want)) {	/* AWB-05: the tuning reloaded with a parameter set puts the ISP back in automatic */
		unsigned short t = 1;
		if (ioctl(awb_fd, ISP_GET_WB_TYPE, &t) == 0 && t != 0 && awb_manual_on() == 0) awb_hw_set();
	}
	if (awb_stable_want <= 0) return;
	memset(&a, 0, sizeof a);
	if (ioctl(awb_fd, ISP_GET_AWB, &a) < 0 || a.stable >= awb_stable_want) return;
	if (!logged++) LOG("white balance: ISP colour-temperature hysteresis %u -> %d frames\n", a.stable, awb_stable_want);
	a.stable = (unsigned short)awb_stable_want;
	ioctl(awb_fd, ISP_SET_AWB, &a);
}

static const char *awb_next_tok(const char *s)
{
	while (*s && *s != ' ') s++;
	while (*s == ' ') s++;
	return s;
}

static void awb_state_load(void)
{
	FILE *f;
	char buf[96];
	const char *q;
	int r = 0, b = 0, mr = 0, mg = 0, mb = 0, sbw = -1;
	long long sts = 0;

	awb_loaded_mr = awb_loaded_mg = awb_loaded_mb = 0;
	if (!awb_state_on || !(f = fopen("/mnt/config/awb.state", "r"))) return;
	/* no fscanf: glibc headers turn it into __isoc23_fscanf, which uClibc does not have */
	if (fgets(buf, sizeof buf, f)) {
		r = atoi_(buf);
		q = strchr(buf, ' ');
		if (q) {
			b = atoi_(q + 1);
			q = awb_next_tok(q + 1);
			if (*q) { mr = atoi_(q); q = awb_next_tok(q); }
			if (*q) { mg = atoi_(q); q = awb_next_tok(q); }
			if (*q) { mb = atoi_(q); q = awb_next_tok(q); }
			if (*q) { sbw = atoi_(q); q = awb_next_tok(q); }
			while (*q >= '0' && *q <= '9') sts = sts * 10 + (*q++ - '0');
		}
		/* A state saved at night (sbw 1), or whose extra gain is above AWB_DAY_EX_MAX, is never loaded. The bound comes from the
		 * readings of 2026-11-18: the .11 sits at bex 141 by day and 941 at night, the .24 had 1228 (x4.8, near the 1536 cap)
		 * after a night under IR; the day gains of a steady scene stay near 256-600, so 900 keeps every real dusk lamp-light
		 * state and drops the polluted ones that 3.0.1 / 3.0.2-rc1 left in awb.state. */
		if ((awb_night_on && sbw == 1) || r > AWB_DAY_EX_MAX || b > AWB_DAY_EX_MAX) {
			if (r >= 128 && b >= 128) LOG("white balance: saved state ignored (%s: rex %d bex %d)\n", sbw == 1 ? "saved at night" : "implausible for day", r, b);
		} else if (r >= 128 && r <= AWB_DAY_EX_MAX && b >= 128 && b <= AWB_DAY_EX_MAX) {
			time_t now = time(NULL);
			int recent = sts > 0 && ((now >= 1700000000L && sts >= 1700000000L && now >= sts && now - sts <= AWB_STATE_MAX_AGE) ||
			                         (now < 1700000000L && sts >= 1700000000L) ||
			                         (now < 1700000000L && sts < 1700000000L && now >= sts && now - sts <= AWB_STATE_MAX_AGE));
			ex_r = awb_saved_r = r;
			ex_b = awb_saved_b = b;
			if (mr >= 1 && mr <= 4095 && mg >= 1 && mg <= 4095 && mb >= 1 && mb <= 4095 && sbw == (awb_night_on ? 0 : bw_want) && recent) {
				awb_loaded_mr = mr; awb_loaded_mg = mg; awb_loaded_mb = mb;
				awb_saved_mwb = 1; awb_saved_bw = sbw;
			}
			LOG("white balance: starting from saved gains rex %d bex %d\n", ex_r, ex_b);
		}
	}
	fclose(f);
}

static void awb_state_save(void)
{
	static time_t last_save;
	time_t now;
	char buf[96];
	int n, dr = ex_r - awb_saved_r, db = ex_b - awb_saved_b;
	int need_mwb = awb_manual && mwb_r && (!awb_saved_mwb || awb_saved_bw != bw_want);

	if (!awb_state_on || (awb_night_on && (bw_want || awb_paused))) return;	/* AWB-NIGHT: never at night */
	if (dr < 0) dr = -dr;
	if (db < 0) db = -db;
	if (dr < 8 && db < 8 && !need_mwb) return;
	now = time(NULL);
	if (last_save && now - last_save < 120) return;
	last_save = now;
	n = snprintf(buf, sizeof buf, "%d %d %d %d %d %d %lld\n",
	             ex_r, ex_b, mwb_r, mwb_g, mwb_b, bw_want, (long long)now);
	if (n > 0 && n < (int)sizeof buf) {
		wfile("/mnt/config/awb.state", buf, (size_t)n);
		awb_saved_r = ex_r;
		awb_saved_b = ex_b;
		awb_saved_mwb = awb_manual && mwb_r > 0;
		awb_saved_bw = bw_want;
	}
}

static void awb_hw_init(void)
{
	const char *e = getenv("RTSP_ISPAWB"), *em = getenv("RTSP_AWB_MAX"), *eg = getenv("RTSP_AWB_GREY"), *es = getenv("RTSP_AWB_STATE");

	if (em && *em) { int m = atoi_(em); if (m >= 256 && m <= 4096) awb_max = m; }
	if (eg && eg[0] == '0') awb_grey = 0;
	if (es && es[0] == '0') awb_state_on = 0;
	{ const char *en = getenv("RTSP_AWB_NIGHT"); awb_night_on = !(en && en[0] == '0'); }
	{ const char *sd = getenv("RTSP_AWB_SHORT_DAY"); if (sd && *sd) { int n = atoi_(sd); if (n >= 0 && n <= 86400) awb_short_day_s = n; } }
	{ const char *ar = getenv("RTSP_AWB_RATIO"); awb_ratio_on = ar && ar[0] == '1'; }
	{ static int first = 1; if (first) { first = 0; awb_paused = 0; awb_day_r = awb_day_b = 256; } }	/* kept across the re-init of a parameter set switch */
	{ const char *ea = getenv("RTSP_ISP_AWB_STABLE"); if (ea && *ea) { int n = atoi_(ea); if (n >= 0 && n <= 1000) awb_stable_want = n; } }
	awb_hw = 0;
	if (e && e[0] == '0') return;	/* RTSP_ISPAWB=0: software white balance */
	if ((awb_fd = open("/dev/isp_char", O_RDWR)) < 0 || ioctl(awb_fd, ISP_GET_AWB_EX, &awb0) < 0) {
		LOG("white balance: the ISP has no extra gains (%s): software\n", strerror(errno));
		if (awb_fd >= 0) close(awb_fd);
		awb_fd = -1;
		return;
	}
	if (!awb0.en) {	/* not used by the tuning file: no clamping, gains x 1 */
		awb0.en = 1;
		for (int i = 0; i < 10; i++) awb0.c[i] = (struct isp_awb_ctrl){ 0xffff, 0, 0xffff, 0, 0xffff, 0, 256, 256 };
	}
	for (int i = 0; i < 10; i++) if (awb0.c[i].rex <= 0 || awb0.c[i].bex <= 0) { awb0.c[i].rex = 256; awb0.c[i].bex = 256; }
	awb_state_load();
	if (bw_want && awb_night_on) awb_night_pause();	/* a start or a re-init at night: ISP automatic, the gains of the day wait for the morning */
	if (awb_hw_set() < 0) { LOG("white balance: the ISP refused its extra gains: software\n"); close(awb_fd); awb_fd = -1; return; }
	awb_hw = 1;
	{ const char *ma = getenv("RTSP_AWB_MANUAL"); if (ma && ma[0] == '0') awb_manual = 0; }
	if (awb_manual && !mwb_r && awb_loaded_mr && awb_paused) {
		mwb_r = awb_loaded_mr; mwb_g = awb_loaded_mg; mwb_b = awb_loaded_mb;	/* kept for the morning */
	} else if (awb_manual && !mwb_r && awb_loaded_mr) {
		mwb_r = awb_loaded_mr; mwb_g = awb_loaded_mg; mwb_b = awb_loaded_mb;
		if (awb_manual_on() == 0) {
			awb_hw_set();
			LOG("white balance: ISP in manual mode from saved gains r %d g %d b %d (rex %d bex %d)\n",
			    mwb_r, mwb_g, mwb_b, ex_r, ex_b);
		} else {
			mwb_r = mwb_g = mwb_b = 0;
			awb_manual = 0;
			LOG("white balance: the ISP refused the manual mode: its automatic mode stays, with extra gains\n");
		}
	}
	/* AWB-05: the manual mode starts after AWB_MANUAL_AFTER samples (awb_manual_start, from post_awb_sample): at the first
	 * sample the ISP still shows its seed gains (r 429 g 418 b 256 on the .11, 2026-11-14; its converged result was about
	 * r 291-360 g 264 b 301-461), and the loop then needed 2 minutes to bring the picture back to neutral */
	awb_attr_apply();
	p_du = p_dv = 0; post_luts();
	LOG("white balance: in the ISP (extra gains max %d, grey filter %d, tuning file %s)\n",
	    awb_max, awb_grey, awb0.c[0].rmax == 0xffff ? "without them" : "with them");
}

/* The sensor runs at 25 fps; frames above the stream rate cost ISP work, memory bandwidth and a dequeue each. Once
 * the video runs, the sensor is set to the stream rate (AK_ISP_SET_SENSOR_FPS; RTSP_SENSOR_FPS=0 keeps 25). The ISP
 * loads its tuning again at each start, so this is done for every start of the video. */
#define ISP_SET_SENSOR_FPS _IOW('I', 122, int)
int sensor_fps_want, stream_fps;
static void sensor_fps_set(void)
{
	const char *e = getenv("RTSP_SENSOR_FPS");
	int f = sensor_fps_want, fd;

	sensor_fps_want = 0;
	if ((e && e[0] == '0') || f < 1 || f >= 25 || (fd = open("/dev/isp_char", O_RDWR)) < 0) return;
	if (ioctl(fd, ISP_SET_SENSOR_FPS, &f) == 0) LOG("sensor: %d fps (the stream rate)\n", f);
	else LOG("sensor: the ISP refused %d fps (%s), stays at 25\n", f, strerror(errno));
	close(fd);
}

/* Live image tuning in the ISP (AK_ISP_SET_YUV_EFFECT: Y' = Y * y_a / 64 + y_b, UV' = UV * uv_a / 64 + uv_b,
 * measured on a TC100) on top of the tuning file's own values, instead of a table over every byte of the picture.
 * Same result as the tables: contrast around mid grey, brightness 2 levels per step, saturation 2 % per step.
 * Hue: see AK_ISP_SET_HUE below. RTSP_ISPTUNE=0 keeps the tables. */
struct isp_effect { unsigned short y_a; short y_b, uv_a, uv_b; unsigned short dark_margin; };
#define ISP_SET_YUV_EFFECT _IOW('I', 65, int)
#define ISP_GET_YUV_EFFECT _IOR('I', 66, int)
static struct isp_effect eff0;
/* hue: AK_ISP_SET_HUE, 65 colour sectors each with a rotation (a, b) = 127 (cos, sin) and a saturation s (64 = 1),
 * read on a TC100; the tuning file sets a small correction per sector. The Image page hue (0.6 degree per step)
 * turns every sector's (a, b) by the same angle. */
struct isp_hue1 { unsigned short en; signed char a[65], b[65]; unsigned char s[65]; };
struct isp_hue { unsigned short mode; struct isp_hue1 man, h[4]; };
#define ISP_SET_HUE _IOW('I', 119, int)
#define ISP_GET_HUE _IOR('I', 120, int)
static struct isp_hue hue0;	/* hue_cfg, hue_hw, hue_want: beside tune_hw (B4) */
static void hue_turn(struct isp_hue1 *d, const struct isp_hue1 *o, int c, int sn)	/* c, sn: cos, sin x 1024 */
{
	for (int i = 0; i < 65; i++) {
		int x = (o->a[i] * c - o->b[i] * sn) / 1024, y = (o->a[i] * sn + o->b[i] * c) / 1024;

		d->a[i] = (signed char)(x > 127 ? 127 : x < -128 ? -128 : x);
		d->b[i] = (signed char)(y > 127 ? 127 : y < -128 ? -128 : y);
	}
}
static int hue_hw_set(int fd, int hue)
{
	static const short cs[] = { 1024, 1024, 1023, 1022, 1021, 1019, 1017, 1014, 1011, 1008, 1004, 999, 995, 990, 984,
		978, 972, 965, 958, 951, 943, 935, 926, 917, 908, 898, 887, 876, 865, 853, 841 };	/* cos(0..30 deg) x 1024 */
	struct isp_hue x = hue0;
	int d = hue < 0 ? -hue : hue, k = d * 6 / 10, c, sn;

	if (k > 30) k = 30;
	c = cs[k]; sn = (int)(1024 * 1.0 * k / 57.2958 - (1024.0 * k * k * k) / (6 * 57.2958 * 57.2958 * 57.2958));	/* sin, small angles */
	if (hue > 0) sn = -sn;	/* the ISP turns the other way round from the table (measured): same direction as before */
	if (hue) {	/* each colour temperature has its own table, some switched off (en 0) by the tuning file: all on */
		hue_turn(&x.man, &hue0.man, c, sn); x.man.en = 1;
		for (int j = 0; j < 4; j++) { hue_turn(&x.h[j], &hue0.h[j], c, sn); x.h[j].en = 1; }
	}
	return ioctl(fd, ISP_SET_HUE, &x);
}

static void tune_hw_apply(void)
{
	const char *e = getenv("RTSP_ISPTUNE");
	struct isp_effect x;
	int fd, cf, sf, ya, yb, uva;

	tune_dirty = 0;
	if (e && e[0] == '0') { hue_cpu_sync(); if (tune_hw) { tune_hw = 0; post_luts(); } return; }
	if ((fd = open("/dev/isp_char", O_RDWR)) < 0) { tune_hw = 0; hue_cpu_sync(); post_luts(); return; }
	if (tune_hw < 0) {	/* the tuning file's values: the base, read once the video runs */
		if (ioctl(fd, ISP_GET_YUV_EFFECT, &eff0) < 0 || !eff0.y_a) { LOG("image tuning: no ISP effect control: tables\n"); tune_hw = 0; close(fd); hue_cpu_sync(); post_luts(); return; }
	}
	x = eff0;
	if (p_tune) {
		cf = 100 + p_con * 2; sf = 100 + p_sat * 2;
		ya = eff0.y_a * cf / 100;
		yb = eff0.y_b * cf / 100 + 128 * (100 - cf) / 100 + p_bri * 2;
		uva = eff0.uv_a * sf / 100;
		x.y_a = (unsigned short)(ya < 0 ? 0 : ya > 255 ? 255 : ya);
		x.y_b = (short)(yb < -128 ? -128 : yb > 127 ? 127 : yb);
		x.uv_a = (short)(uva < -256 ? -256 : uva > 255 ? 255 : uva);
	}
	if (bw_want) { x.uv_a = 0; x.uv_b = 0; }	/* black and white: no colour out of the ISP, nothing to clear per frame */
	if (ioctl(fd, ISP_SET_YUV_EFFECT, &x) < 0) { LOG("image tuning: the ISP refused it (%s): tables\n", strerror(errno)); tune_hw = 0; }
	else {
		if (tune_hw != 1 || p_tune) LOG("image tuning: in the ISP (y_a %u y_b %d uv_a %d)\n", x.y_a, x.y_b, x.uv_a);
		if (bw_want != bw_isp) LOG("black and white: %s by the ISP\n", bw_want ? "on" : "off");
		tune_hw = 1; bw_isp = bw_want;
	}
	if (tune_hw == 1) {	/* hue too, when the ISP takes it: then no table at all */
		if (hue_hw < 0) hue_hw = ioctl(fd, ISP_GET_HUE, &hue0) == 0;
		if (hue_hw == 1) {	/* always the setting (B4), never the CPU table's 0 */
			hue_want = hue_cfg;
			if (hue_hw_set(fd, p_tune ? hue_want : 0) == 0) { if (hue_want) LOG("image tuning: hue %d in the ISP\n", hue_want); }
			else { LOG("image tuning: the ISP refused the hue: table\n"); hue_hw = 0; }
		}
	}
	close(fd);
	hue_cpu_sync();
	post_luts();
}

/* ---- more of the picture work in the ISP (docs/linux-port/hardware-acceleration.md) ---------------------------------- */
struct isp_mask1 { unsigned short x1, x2, y1, y2; unsigned char en, pad; };	/* AK_ISP_MASK_AREA */
struct isp_masks { struct isp_mask1 m[4]; };
struct isp_mask_color { unsigned char type, alpha, y, u, v; };
#define ISP_SET_MAIN_MASK _IOW('I', 90, int)
#define ISP_SET_MASK_COLOR _IOW('I', 92, int)
#define ISP_SET_SUB_MASK _IOW('I', 101, int)
struct isp_sharp1 { unsigned short mf_k, mf_shift, hf_k, hf_shift, method, skin_weaken, skin_th, skin_en, en;
	short mf_lut[256], hf_lut[256]; unsigned short mf_key[16], hf_key[16]; };	/* AK_ISP_SHARP */
struct isp_sharp { unsigned short mode; struct isp_sharp1 s[10]; };	/* manual + 9 gain-linked sets */
#define ISP_SET_SHARP _IOW('I', 37, int)
#define ISP_GET_SHARP _IOR('I', 38, int)
struct isp_nr1_1 { unsigned short en, w_r[17], w_g[17], w_b[17], k, lc_lut[17], lc_key[16], calc_g_k, calc_r_k, calc_b_k; };
struct isp_nr1 { unsigned short mode; struct isp_nr1_1 s[10]; };
struct isp_nr2_1 { unsigned short en, w[17], k, calc_y_k, ydpc_en, ydpc_th, ydpc_black, ydpc_white; };
struct isp_nr2 { unsigned short mode; struct isp_nr2_1 s[10]; };
#define ISP_GET_NR1 _IOR('I', 11, int)
#define ISP_GET_NR2 _IOR('I', 44, int)
#define ISP_SET_NR1 _IOW('I', 12, int)
#define ISP_SET_NR2 _IOW('I', 43, int)
#define AE_WORDS 51	/* AK_ISP_AE_ATTR: exp_time_max, exp_time_min, ... */
#define ISP_SET_AE _IOW('I', 80, int)
#define ISP_GET_AE _IOR('I', 81, int)
struct isp_ae_run { unsigned char lumi, lumi_comp, dark; int a_gain, d_gain, isp_d_gain, exp_time; unsigned int st[4]; };
#define ISP_GET_AE_RUN_INFO _IOR('I', 82, int)
struct isp_awb_stat { unsigned int r[10], g[10], b[10], cnt[10]; unsigned short rg, gg, bg; short ro, go, bo;
	unsigned short ct, ct_stable[10]; };	/* AK_ISP_AWB_STAT_INFO */
#define ISP_GET_AWB_STAT_INFO _IOR('I', 89, int)
struct isp_osd { unsigned int channel, width, height; unsigned short x, y, alpha, enable; unsigned long data; };
#define ISP_SET_OSD_COLORS _IOW('I', 131, int)
#define ISP_SET_OSD _IOW('I', 132, int)
typedef char isp_layout_check[(sizeof(struct isp_masks) == 40 && sizeof(struct isp_mask_color) == 5 &&
	sizeof(struct isp_sharp) == 11062 && sizeof(struct isp_nr1) == 1782 && sizeof(struct isp_nr2) == 482 && sizeof(struct isp_ae_run) == 36 && sizeof(struct isp_awb_stat) == 196) ? 1 : -1];

/* ---- privacy mode: state and the pure helpers of the ISP black (the switch and priv_black are further down) ---- */
int priv_on;
const char *priv_path = "/tmp/tc100_privacy";	/* TC100_PRIV_FILE: tests */
int priv_isp, priv_cpu;

#define PRIV_WIN_W 1920
#define PRIV_WIN_H 1080
static void priv_masks(struct isp_masks *mm, struct isp_masks *ms, int w, int h, int sw, int sh)
{
	if (w < PRIV_WIN_W) w = PRIV_WIN_W;
	if (h < PRIV_WIN_H) h = PRIV_WIN_H;
	if (sw < PRIV_WIN_W) sw = PRIV_WIN_W;
	if (sh < PRIV_WIN_H) sh = PRIV_WIN_H;
	memset(mm, 0, sizeof *mm); memset(ms, 0, sizeof *ms);
	mm->m[0].x1 = 0; mm->m[0].x2 = (unsigned short)w; mm->m[0].y1 = 0; mm->m[0].y2 = (unsigned short)h; mm->m[0].en = 1;
	ms->m[0].x1 = 0; ms->m[0].x2 = (unsigned short)sw; ms->m[0].y1 = 0; ms->m[0].y2 = (unsigned short)sh; ms->m[0].en = 1;
}

/* this picture painted black by the CPU? (privacy on and the ISP not doing it yet); counts the frames after a switch */
int priv_cpu_paint(void)
{
	if (!priv_on) return 0;
	if (!priv_isp) return 1;
	if (priv_cpu > 0) { priv_cpu--; return 1; }
	return 0;
}

/* the stats the CPU reads from the picture (luma mean, white balance samples) stay as they were while the ISP blacks it */
int priv_stats_frozen(void) { return priv_on && priv_isp; }

static int ispx_fd = -1, mask_n, mask_rc, sharp_base = -1, ae_base = -1, exp_now_pct, hz_now;
int mask_hw = -1, sharp_now, nr_now;
static int osd_hw = -1;
static unsigned int ae0[AE_WORDS], exp_now, exp_step_now;
#define LOWLIGHT_EXP 2812	/* the night set's exposure limit, lines (R12-02) */
static int lowlight_on;	/* R12-02: sensor at the low-light rate (10 fps by default) by day in low light */
static int lowlight_fps = 10;	/* RTSP_LOWLIGHT_FPS_VALUE: 10, 15 or 20 (read by lowlight_check) */
static unsigned int lowlight_exp = LOWLIGHT_EXP;	/* exposure limit at that rate: 2812 lines at 10 fps, scaled with 1 / rate */
static struct isp_sharp sharp0, sharp1;
static int nr_base = -1, nr_asked;	/* DENOISE: applied, last tried */
static struct isp_nr1 nr1_0, nr1_1;
static struct isp_nr2 nr2_0, nr2_1;

static int line_rate(void)	/* sensor lines a second (anti-flicker): JX-F23 on MIPI, RTSP_LINE_RATE for another sensor */
{
	const char *lr = getenv("RTSP_LINE_RATE");

	return lr && atoi_(lr) > 1000 ? atoi_(lr) : 28125;
}

static int step_hz(unsigned int step)	/* the mains frequency an exposure step stands for: 50, 60, 0 = none */
{
	int r = line_rate();

	if (step * 100 + 300 >= (unsigned)r && step * 100 <= (unsigned)r + 300) return 50;
	if (step * 120 + 360 >= (unsigned)r && step * 120 <= (unsigned)r + 360) return 60;
	return 0;
}

static int ispx_open(void)
{
	if (ispx_fd < 0) ispx_fd = open("/dev/isp_char", O_RDWR);
	return ispx_fd;
}

static void mask_px(struct isp_mask1 *a, const int *pc, int w, int h)
{
	a->x1 = (unsigned short)((w * pc[0] / 100) & ~1); a->x2 = (unsigned short)((w * pc[2] / 100) & ~1);
	a->y1 = (unsigned short)((h * pc[1] / 100) & ~1); a->y2 = (unsigned short)((h * pc[3] / 100) & ~1);
	a->en = 1;
}

static void ispx_status(void)	/* /var/run/isp_tune.status: what the web page shows as applied */
{
	char b[400];
	int n = snprintf(b, sizeof b, "BRIGHTNESS=%d\nCONTRAST=%d\nSATURATION=%d\nSHARPNESS=%d\nDENOISE=%d\nHUE=%d\nPOWER_HZ=%.0d\n"
			 "EXPOSURE_MAX_PCT=%d\nMASKS=%d\nMASK_RC=%d\nMASK_HW=%d\nOSD_HW=%d\n",
			 p_tune ? p_bri : 0, p_tune ? p_con : 0, p_tune ? p_sat : 0, sharp_now, nr_now, p_tune ? (hue_hw == 1 ? hue_want : p_hue) : 0, hz_now,
			 exp_now_pct, mask_n, mask_rc, mask_hw == 1, osd_hw == 1);

	if (ae_base == 1 && n > 0 && n < (int)sizeof b)
		n += snprintf(b + n, sizeof b - n, "EXPOSURE_NOW=%u\nEXPOSURE_ORIG=%u\nPOWER_HZ_BASE=%d\n", exp_now ? exp_now : ae0[0],
			      ae0[0], step_hz(ae0[8]));
	if (n > 0 && n < (int)sizeof b) wfile("/var/run/isp_tune.status", b, (size_t)n);
}

/* DENOISE: w'(i) = w(i * 100 / f), linear between the 17 points; f = 100 + 2 * step (0 at -50: only w[0] stays) */
static void nr_stretch(unsigned short *d, const unsigned short *w, int f)
{
	int i;

	for (i = 0; i < 17; i++) {
		int x100 = f > 0 ? i * 10000 / f : (i ? 1700 : 0), j = x100 / 100, r = x100 % 100;

		d[i] = j >= 16 ? w[16] : (unsigned short)((w[j] * (100 - r) + w[j + 1] * r) / 100);
	}
	d[16] = w[16];	/* the tail stays the tuning file's: wider curves do not smooth across strong edges (review 2026-11-11) */
}

static void nr_apply(int fd)
{
	int i, f = 100 + 2 * p_dnr;

	if (nr_base < 0) nr_base = ioctl(fd, ISP_GET_NR1, &nr1_0) == 0 && ioctl(fd, ISP_GET_NR2, &nr2_0) == 0;
	nr_asked = p_dnr;
	if (nr_base != 1) { if (p_dnr) LOG("noise reduction: no ISP noise reduction control\n"); return; }
	nr1_1 = nr1_0; nr2_1 = nr2_0;
	for (i = 0; i < 10; i++) {
		nr_stretch(nr1_1.s[i].w_r, nr1_0.s[i].w_r, f);
		nr_stretch(nr1_1.s[i].w_g, nr1_0.s[i].w_g, f);
		nr_stretch(nr1_1.s[i].w_b, nr1_0.s[i].w_b, f);
		nr_stretch(nr2_1.s[i].w, nr2_0.s[i].w, f);
	}
	if (ioctl(fd, ISP_SET_NR1, &nr1_1) == 0 && ioctl(fd, ISP_SET_NR2, &nr2_1) == 0) {
		LOG("noise reduction: %d in the ISP (iso16 NR2 w[4] %u -> %u)\n", p_dnr, nr2_0.s[6].w[4], nr2_1.s[6].w[4]);
		nr_now = p_dnr;
	} else {
		LOG("noise reduction: the ISP refused it (%s)\n", strerror(errno));
		ioctl(fd, ISP_SET_NR1, &nr1_0);	/* NR2 refused after NR1: back to the tuning file's NR1 */
		nr_base = 0; nr_now = 0;
	}
}

static void nr_log(int fd)	/* item 37: what the driver does with noise reduction, per gain level (read only) */
{
	static struct isp_nr1 n1;
	static struct isp_nr2 n2;
	char b[240];
	int i, o = 0;

	for (i = 0; i < 10 && o < (int)sizeof b - 24; i++)	/* AE envi_gain_range[10][2], words 11..30 of AK_ISP_AE_ATTR */
		o += snprintf(b + o, sizeof b - o, " %u-%u", ae0[11 + 2 * i], ae0[12 + 2 * i]);
	LOG("noise reduction: gain levels%s\n", b);
	if (ioctl(fd, ISP_GET_NR1, &n1) == 0) {
		for (i = 1, o = 0; i < 10 && o < (int)sizeof b - 24; i++)
			o += snprintf(b + o, sizeof b - o, " %u/%u/%u", n1.s[i].en, n1.s[i].k, n1.s[i].calc_g_k);
		LOG("noise reduction: NR1 mode %s, manual %u/%u/%u, levels (en/k/calc)%s\n", n1.mode ? "linked" : "manual",
		    n1.s[0].en, n1.s[0].k, n1.s[0].calc_g_k, b);
	} else LOG("noise reduction: NR1 not readable (%s)\n", strerror(errno));
	if (ioctl(fd, ISP_GET_NR2, &n2) == 0) {
		for (i = 1, o = 0; i < 10 && o < (int)sizeof b - 24; i++)
			o += snprintf(b + o, sizeof b - o, " %u/%u/%u", n2.s[i].en, n2.s[i].k, n2.s[i].calc_y_k);
		LOG("noise reduction: NR2 mode %s, manual %u/%u/%u, levels (en/k/calc)%s\n", n2.mode ? "linked" : "manual",
		    n2.s[0].en, n2.s[0].k, n2.s[0].calc_y_k, b);
	} else LOG("noise reduction: NR2 not readable (%s)\n", strerror(errno));
}

/* privacy on: the full-frame black masks in the ISP (returns 1 when the ISP took them); off: the user's masks (or none)
 * and their colour back */
int priv_isp_set(int on)
{
	const char *e = getenv("RTSP_PRIVISP");
	int fd = ispx_open();

	if (on) {
		struct isp_masks mm, ms;
		struct isp_mask_color mc;

		const char *im = getenv("RTSP_ISPMASK");

		if ((e && e[0] == '0') || (im && im[0] == '0') || mask_hw == 0 || fd < 0) return 0;
		priv_masks(&mm, &ms, W, H, SW, SH);
		memset(&mc, 0, sizeof mc); mc.y = 16; mc.u = mc.v = 128;	/* opaque black */
		if (ioctl(fd, ISP_SET_MASK_COLOR, &mc) < 0 || ioctl(fd, ISP_SET_MAIN_MASK, &mm) < 0 || ioctl(fd, ISP_SET_SUB_MASK, &ms) < 0) {
			LOG("privacy mode: the ISP refused the full-frame masks (%s): the CPU paints the pictures\n", strerror(errno));
			priv_isp_set(0);	/* a colour or a main mask already taken: the user's masks and colour back */
			return 0;
		}
		LOG("privacy mode: black made by the ISP (full-frame masks)\n");
		return 1;
	}
	if (fd >= 0) {	/* the user's masks back (all four, the unused ones off) and their colour, then the usual apply */
		struct isp_masks mm, ms;
		struct isp_mask_color mc;
		int i;

		memset(&mm, 0, sizeof mm); memset(&ms, 0, sizeof ms); memset(&mc, 0, sizeof mc);
		for (i = 0; i < 4; i++)
			if (p_mask[i][2] > p_mask[i][0] && p_mask[i][3] > p_mask[i][1]) { mask_px(&mm.m[i], p_mask[i], W, H); mask_px(&ms.m[i], p_mask[i], SW, SH); }
		mc.y = (unsigned char)p_mcol; mc.u = mc.v = 128;
		if (ioctl(fd, ISP_SET_MASK_COLOR, &mc) < 0 || ioctl(fd, ISP_SET_MAIN_MASK, &mm) < 0 || ioctl(fd, ISP_SET_SUB_MASK, &ms) < 0)
			LOG("privacy mode off: the ISP refused the masks back (%s)\n", strerror(errno));
	}
	return 0;
}

void ispx_apply(void)
{
	const char *e = getenv("RTSP_ISPMASK");
	int fd = ispx_open(), i, n = 0;

	if (fd < 0) return;
	if (mask_hw < 0) mask_hw = !(e && e[0] == '0');
	for (i = 0; i < 4; i++) n += p_mask[i][2] > p_mask[i][0] && p_mask[i][3] > p_mask[i][1];
	if (priv_isp) { mask_n = n; goto masks_done; }	/* privacy: the full-frame masks stay; priv_isp_set(0) puts these back */
	if (mask_hw == 1 && (n || mask_n)) {
		struct isp_masks mm, ms;
		struct isp_mask_color mc;

		memset(&mm, 0, sizeof mm); memset(&ms, 0, sizeof ms); memset(&mc, 0, sizeof mc);
		for (i = 0; i < 4; i++)
			if (p_mask[i][2] > p_mask[i][0] && p_mask[i][3] > p_mask[i][1]) {
				mask_px(&mm.m[i], p_mask[i], W, H);
				mask_px(&ms.m[i], p_mask[i], SW, SH);
			}
		mc.y = (unsigned char)p_mcol; mc.u = mc.v = 128;	/* opaque colour */
		if (ioctl(fd, ISP_SET_MASK_COLOR, &mc) < 0 || ioctl(fd, ISP_SET_MAIN_MASK, &mm) < 0 || ioctl(fd, ISP_SET_SUB_MASK, &ms) < 0) {
			LOG("privacy masks: the ISP refused them (%s): painted by the CPU\n", strerror(errno));
			mask_hw = 0; mask_rc = -1;
		} else LOG("privacy masks: %d in the ISP\n", n);
	}
	mask_n = n;
masks_done:
	if (p_sharp != sharp_now) {
		if (sharp_base < 0) sharp_base = ioctl(fd, ISP_GET_SHARP, &sharp0) == 0;
		if (sharp_base == 1) {
			int f = 100 + 2 * p_sharp;

			sharp1 = sharp0;
			for (i = 0; i < 10; i++) {
				int m = sharp0.s[i].mf_k * f / 100, h = sharp0.s[i].hf_k * f / 100;

				sharp1.s[i].mf_k = (unsigned short)(m > 127 ? 127 : m);
				sharp1.s[i].hf_k = (unsigned short)(h > 127 ? 127 : h);
			}
			if (ioctl(fd, ISP_SET_SHARP, &sharp1) == 0) {
				LOG("sharpness: %d in the ISP (medium %u -> %u, high %u -> %u)\n", p_sharp, sharp0.s[0].mf_k,
				    sharp1.s[0].mf_k, sharp0.s[0].hf_k, sharp1.s[0].hf_k);
				sharp_now = p_sharp;
			} else { LOG("sharpness: the ISP refused it (%s)\n", strerror(errno)); sharp_base = 0; }
		} else if (sharp_base == 0 && p_sharp) LOG("sharpness: no ISP sharpness control\n");
	}
	if (ae_base < 0) {	/* the tuning file's exposure settings, the base of the cap and of anti-flicker (R9-03: the IPCAM2
				 * tuning already uses 281 lines = 50 Hz, so "camera default" is not "no anti-flicker") */
		ae_base = ioctl(fd, ISP_GET_AE, ae0) == 0 && ae0[0];
		if (ae_base == 1) {
			int h = step_hz(ae0[8]);

			LOG("anti-flicker: camera default %s (exposure step %u lines)\n", h == 50 ? "50 Hz" : h == 60 ? "60 Hz" : "none", ae0[8]);
			nr_log(fd);	/* before DENOISE: the tuning file's values */
		}
	}
	if (p_dnr != nr_asked) nr_apply(fd);
	if (p_expct != exp_now_pct || p_hz != hz_now) {
		if (ae_base == 1) {
			unsigned int a[AE_WORDS];
			unsigned long t = p_expct ? (unsigned long)ae0[0] * (unsigned)p_expct / 100 : ae0[0];
			int rate = line_rate();

			memcpy(a, ae0, sizeof a);
			if (t < ae0[1]) t = ae0[1];
			if (t < 1) t = 1;
			a[0] = (unsigned int)t;
			if (lowlight_on && !p_expct) a[0] = lowlight_exp;
			if (p_hz) a[8] = (unsigned int)((rate + p_hz) / (2 * p_hz));	/* AK_ISP_AE_ATTR word 8: exp_step */
			if (ioctl(fd, ISP_SET_AE, a) == 0) {
				if (p_expct != exp_now_pct)
					LOG("exposure cap: %d %% (exp_time_max %u -> %u)\n", p_expct ? p_expct : 100, ae0[0], a[0]);
				if (p_hz != hz_now)
					LOG("anti-flicker: %s (exposure step %u -> %u lines, exp_time_max %u)\n",
					    p_hz ? (p_hz == 50 ? "50 Hz" : "60 Hz") : "camera default", hz_now ? exp_step_now : ae0[8], a[8], a[0]);
				exp_now_pct = p_expct; exp_now = a[0]; hz_now = p_hz; exp_step_now = a[8];
			} else { LOG("exposure: the ISP refused the AE settings (%s)\n", strerror(errno)); ae_base = 0; }
		}
	}
	ispx_status();
}

#define ISP_SET_TUNING_STYLE _IOW('I', 129, unsigned int)
static int night_style = -1;	/* -1 not read, 0 off, 1 on */
static void isp_bases_reset(void)
{
	tune_hw = -1; hue_hw = -1; sharp_base = -1; sharp_now = 0; nr_base = -1; nr_now = 0; nr_asked = 0; ae_base = -1; exp_now_pct = 0; hz_now = 0;
	if (awb_fd >= 0) close(awb_fd);
	awb_fd = -1; awb_hw = -1; tune_dirty = 1;
}

/* the sensor frame rate in use: the stream rate, the 10 fps of the accepted night parameter set, or the low-light rate */
int cap_fps_now(void)
{
	int base = stream_fps > 0 && stream_fps < 25 ? stream_fps : 25, f = base;

	if (bw_want && night_style == 1) f = 10;
	else if (lowlight_on) f = lowlight_fps;
	return f < base ? f : base;
}

static void nr3d_auto_sync(void)
{
	static int en = -1, cur = -1;
	int fd, n, fps = cap_fps_now(), dim = bw_want || lowlight_on;
	int want = dim && fps <= 15 ? 1 : 0;

	if (en < 0) {
		const char *e = getenv("RTSP_NR3D_AUTO");
		en = e && e[0] == '1';
	}
	if (!en || want == cur) return;
	fd = open("/sys/module/ak39_vi/parameters/nr3d", O_WRONLY);
	if (fd < 0) { en = 0; return; }
	n = write(fd, want ? "1\n" : "0\n", 2);
	close(fd);
	if (n != 2) {
		LOG("3D-NR auto: disabled (%s)\n", strerror(errno));
		en = 0;
		return;
	}
	cur = want;
	LOG("3D-NR auto: %s (%s, %d fps%s)\n", want ? "on" : "off", dim ? (bw_want ? "night" : "low light") : "day", fps,
	    want || !dim ? "" : ": above 15 fps the DRAM bus overflows");
}

void style_switch(int night)
{
	unsigned int s = night ? 1 : 0;

	if (night_style < 0) { const char *e = getenv("RTSP_NIGHTSTYLE"); night_style = !(e && e[0] == '0'); }
	if (night_style != 1 || ispx_open() < 0) return;
	if (ioctl(ispx_fd, ISP_SET_TUNING_STYLE, &s) < 0) {
		LOG("ISP: the %s parameter set was refused (%s): the day set stays, colour off at night\n", night ? "night" : "day", strerror(errno));
		night_style = 0;
		return;
	}
	LOG("ISP: %s parameter set of the tuning file\n", night ? "night" : "day");
	isp_bases_reset();
	lowlight_on = 0;
	if (!night) sensor_fps_want = stream_fps;
	nr3d_auto_sync();
}

/* the total gain, x 1 (low light, NIGHT-CEIL measurement) */
static int ae_gain(const struct isp_ae_run *r)
{
	return (int)(((long long)r->isp_d_gain * (((long long)r->a_gain * r->d_gain) >> 8)) >> 16);
}

static void lowlight_check(double tn, const struct isp_ae_run *r)
{
	static int on = -1;
	static double t;
	unsigned int a[AE_WORDS];
	int g, f, enter = 0;

	if (on < 0) {
		const char *e = getenv("RTSP_LOWLIGHT_FPS"), *v = getenv("RTSP_LOWLIGHT_FPS_VALUE");
		int n = v && v[0] == '1' && v[1] == '5' && !v[2] ? 15 : v && v[0] == '2' && v[1] == '0' && !v[2] ? 20 : 10;	/* no atoi on uClibc */

		on = !(e && e[0] == '0');
		lowlight_fps = n;
		lowlight_exp = (unsigned int)(LOWLIGHT_EXP * 10 / lowlight_fps);
		if (on) LOG("low light: %d fps, exposure up to %u lines when the gain is high\n", lowlight_fps, lowlight_exp);
	}
	if (!on || bw_want || p_expct || ae_base != 1 || tn - t < 5.0 || ispx_fd < 0) return;
	g = ae_gain(r);
	if (!lowlight_on && g > 14) {
		if (lowlight_fps > (stream_fps > 0 && stream_fps < 25 ? stream_fps : 25)) return;
		f = lowlight_fps; enter = 1;
	}
	else if (lowlight_on && g < 5) f = stream_fps > 0 && stream_fps < 25 ? stream_fps : 25;
	else return;
	memcpy(a, ae0, sizeof a);
	if (exp_now_pct == 0 && hz_now) a[8] = exp_step_now;
	a[0] = enter ? lowlight_exp : ae0[0];
	if (ioctl(ispx_fd, ISP_SET_SENSOR_FPS, &f) < 0 || ioctl(ispx_fd, ISP_SET_AE, a) < 0) {
		LOG("low light: the ISP refused %d fps (%s)\n", f, strerror(errno));
		on = 0;
		return;
	}
	t = tn;
	lowlight_on = enter;
	LOG("low light: total gain %dx, sensor %d fps, exposure up to %u lines\n", g, f, a[0]);
}

/* the exposure state for day / night, every 2 s (cheap: one ioctl) */
void ispx_ae_report(double tn)
{
	static double t;
	struct isp_ae_run r;
	char b[96];
	int n;

	if (tn - t < 2.0 || ispx_open() < 0) return;
	t = tn;
	memset(&r, 0, sizeof r);
	if (ioctl(ispx_fd, ISP_GET_AE_RUN_INFO, &r) < 0) return;
	lowlight_check(tn, &r);
	nr3d_auto_sync();
	nc_ae_note(ae_gain(&r), r.lumi, r.exp_time);
	{
		unsigned int a[AE_WORDS];
		unsigned int mx = ioctl(ispx_fd, ISP_GET_AE, a) == 0 ? a[0] : 0;	/* 7th field: the exposure limit now (R12-03) */

		n = snprintf(b, sizeof b, "%u %d %d %d %d %u %u\n", r.lumi, r.exp_time, r.a_gain, r.d_gain, r.isp_d_gain, r.dark, mx);
	}
	if (n > 0 && n < (int)sizeof b) wfile("/tmp/cam_ae", b, (size_t)n);
	{	/* R11-02: the white balance counts per colour temperature */
		struct isp_awb_stat a;
		char w[200];
		int k;

		memset(&a, 0, sizeof a);
		if (ioctl(ispx_fd, ISP_GET_AWB_STAT_INFO, &a) == 0) {
			for (k = 0, n = 0; k < 10 && n < (int)sizeof w - 48; k++) n += snprintf(w + n, sizeof w - n, "%u ", a.cnt[k]);
			n += snprintf(w + n, sizeof w - n, "%u rex=%d bex=%d u=%d v=%d\n", a.ct, ex_r, ex_b, awb_last_tu, awb_last_tv);
			if (n > 0 && n < (int)sizeof w) wfile("/tmp/cam_awb", w, (size_t)n);
		}
	}
}

static const unsigned char font57[14][5] = {
	{0x3E,0x51,0x49,0x45,0x3E},{0x00,0x42,0x7F,0x40,0x00},{0x42,0x61,0x51,0x49,0x46},{0x21,0x41,0x45,0x4B,0x31},
	{0x18,0x14,0x12,0x7F,0x10},{0x27,0x45,0x45,0x45,0x39},{0x3C,0x4A,0x49,0x49,0x30},{0x01,0x71,0x09,0x05,0x03},
	{0x36,0x49,0x49,0x49,0x36},{0x06,0x49,0x49,0x29,0x1E},{0x00,0x36,0x36,0x00,0x00},{0x00,0x60,0x60,0x00,0x00},
	{0x08,0x08,0x08,0x08,0x08},{0x20,0x10,0x08,0x04,0x02} };

/* The clock in an ISP OSD window (default; RTSP_ISPOSD=0: by the CPU) */
void osd_tick(void)
{
	static char last[64];
	static unsigned char bits[64 * 1024];
	static int shown, colours;
	static int alpha;	/* RTSP_OSD_ALPHA, read once with RTSP_ISPOSD */
	static time_t t_last;
	char t[64];
	struct isp_osd o;
	time_t now;
	struct tm *tm;
	int sc, n, w, h, i, c, r;

	if (osd_hw < 0) {
		const char *e = getenv("RTSP_ISPOSD"), *al = getenv("RTSP_OSD_ALPHA");

		osd_hw = e && e[0] == '0' ? 0 : 2;	/* 2: to be tried */
		alpha = al && *al ? atoi_(al) & 15 : 0;
	}
	if (!osd_hw || ispx_open() < 0) return;
	memset(&o, 0, sizeof o);
	if (!p_osd) {
		if (shown && ioctl(ispx_fd, ISP_SET_OSD, &o) == 0) { shown = 0; last[0] = 0; }
		return;
	}
	now = time(NULL);
	if (now == t_last) return;	/* the text changes once a second at most: no localtime/strftime per frame */
	t_last = now; tm = localtime(&now);
	if (!tm || !strftime(t, sizeof t, p_fmt, tm) || !strcmp(t, last)) return;
	if (!colours) {
		unsigned int tab[16] = { 0x108080, 0x108080, 0xeb8080 };

		for (i = 3; i < 16; i++) tab[i] = 0x108080;
		if (ioctl(ispx_fd, ISP_SET_OSD_COLORS, tab) < 0) {
			LOG("clock: no ISP OSD (%s, kernel without patch 0014): drawn by the CPU\n", strerror(errno));
			osd_hw = 0; return;
		}
		colours = 1;
	}
	n = (int)strlen(t);
	sc = p_osdsz / 8 ? p_osdsz / 8 : 1;
	for (;;) {
		w = ((n * 6 + 4) * sc + 7) & ~7; h = 11 * sc;
		if (w * h / 2 <= (int)sizeof bits || sc == 1) break;
		sc--;
	}
	if (w * h / 2 > (int)sizeof bits) return;
	memset(bits, 0x11, (size_t)(w * h / 2));	/* colour 1 everywhere: the box */
	for (i = 0; i < n; i++) {
		const char *g = "0123456789:.-/", *q = strchr(g, t[i]);

		if (!q || !t[i]) continue;
		for (c = 0; c < 5; c++) for (r = 0; r < 7; r++) if (font57[q - g][c] & (1 << r)) {
			int x0 = (2 + i * 6 + c) * sc, y0 = (2 + r) * sc, a, b;

			for (b = 0; b < sc; b++) for (a = 0; a < sc; a++) {
				int x = x0 + a, k = (y0 + b) * w + x;
				unsigned char *p = &bits[k / 2];

				if (x & 1) *p = (unsigned char)((*p & 0x0f) | 0x20);
				else *p = (unsigned char)((*p & 0xf0) | 0x02);
			}
		}
	}
	o.channel = 0; o.width = (unsigned)w; o.height = (unsigned)h;
	o.x = (unsigned short)((p_osdx - 2 * sc < 0 ? 0 : p_osdx - 2 * sc) & ~1);
	o.y = (unsigned short)((p_osdy - 2 * sc < 0 ? 0 : p_osdy - 2 * sc) & ~1);
	if (o.x + w > W) o.x = (unsigned short)((W - w) & ~1);
	if (o.y + h > H) o.y = (unsigned short)((H - h) & ~1);
	o.alpha = (unsigned short)alpha;
	o.enable = 1; o.data = (unsigned long)bits;
	if (ioctl(ispx_fd, ISP_SET_OSD, &o) < 0) {
		LOG("clock: the ISP refused the OSD (%s): drawn by the CPU\n", strerror(errno));
		osd_hw = 0; return;
	}
	if (osd_hw == 2) { LOG("clock: in the ISP OSD (%dx%d at %u,%u)\n", w, h, o.x, o.y); osd_hw = 1; }
	shown = 1;
	snprintf(last, sizeof last, "%s", t);
}

#ifndef AWB_HOLD
#define AWB_HOLD 4	/* samples (0.5 s each: 2 s) to wait after a gain change before measuring again (AWB-03) */
#endif
#define AWB_SETTLE 3	/* good decisions in a row (AWB_AVG samples each) before the gains are locked */
#ifndef AWB_AVG
#define AWB_AVG 4	/* samples averaged for one decision (2 s: longer than the ~2 s jumps of the ISP's own AWB on the .11) */
#endif
void post_awb_sample(const unsigned char *uv, int bw)
{
	static int last_my = -1, settled, hold, acc_u, acc_v, acc_n, chk;
	const unsigned char *y_plane = uv - W * H;
	long su = 0, sv = 0, sy = 0, gu = 0, gv = 0;
	int n = 0, ng = 0, i, uv_col = 0, y_off = 0;	/* y_off: the luma byte above chroma byte i (awb_grid_next, W2) */

	if (sensor_fps_want) sensor_fps_set();
	if (tune_dirty) { tune_hw_apply(); ispx_apply(); }
	if (!p_awb) return;
	if (awb_hw < 0) awb_hw_init();
	if (awb_hw == 1 && bw) {	/* black and white (night): no colour to measure */
		settled = 0;
		if (awb_night_on && !awb_paused) awb_night_pause();
		return;
	}
	if (awb_hw == 1 && awb_paused) awb_day_resume();
	if (awb_hw == 1 && hold > 0) {
		if (++chk >= 20) { chk = 0; awb_attr_apply(); }	/* every 10 s (AWB-04) */
		if (awb_manual && !mwb_r) { if (++awb_warm >= AWB_MANUAL_AFTER) awb_manual_start(); }	/* AWB-05 */
		hold--; last_my = -1;
		return;
	}
	for (i = 0; i < W * H / 2 - 2; i += 128) {	/* AU-25: 128-byte step (8100 samples at 1080p), 32-bit read on uncached memory */
		uint32_t w = *(const volatile uint32_t *)(uv + i);
		int u0 = (int)(w & 255), v0 = (int)((w >> 8) & 255);

		su += u0; sv += v0; n++;
		if (awb_grey) {
			int y0 = y_plane[y_off];

			sy += y0;
			if (y0 >= 40 && y0 <= 220 && u0 > 88 && u0 < 168 && v0 > 88 && v0 < 168) {
				gu += u0; gv += v0; ng++;
			}
		}
		awb_grid_next(&uv_col, &y_off, 128, W);
	}
	if (!n) return;
	if (awb_grey) {
		int my = (int)(sy / n), prev_y = last_my;

		last_my = my;
		if (prev_y >= 0 && (my - prev_y > 25 || prev_y - my > 25)) { settled = 0; return; }
		if (ng >= n / 20 && ng > 0) { su = gu; sv = gv; n = ng; }
	}
	if (awb_hw == 1) {	/* the ISP's picture itself is measured: move its gains until the mean is grey */
		int tu = (int)((su + n / 2) / n) - 128, tv = (int)((sv + n / 2) / n) - 128, r = ex_r, b = ex_b;

		awb_last_tu = tu; awb_last_tv = tv;
		if (++chk >= 20) { chk = 0; awb_attr_apply(); }	/* every 10 s (AWB-04) */
		if (awb_manual && !mwb_r) { if (++awb_warm >= AWB_MANUAL_AFTER) awb_manual_start(); }	/* AWB-05 */
		acc_u += tu; acc_v += tv;
		if (++acc_n < AWB_AVG) return;
		tu = (acc_u + (acc_u >= 0 ? acc_n / 2 : -acc_n / 2)) / acc_n;
		tv = (acc_v + (acc_v >= 0 ? acc_n / 2 : -acc_n / 2)) / acc_n;
		acc_u = acc_v = acc_n = 0;
		tu = tu > 40 ? 40 : tu < -40 ? -40 : tu;
		tv = tv > 40 ? 40 : tv < -40 ? -40 : tv;
		if (settled >= AWB_SETTLE && (tu >= 4 || tu <= -4 || tv >= 4 || tv <= -4))
			settled = 0;
		if (settled < AWB_SETTLE) {
			if (tv > 1 || tv < -1) {
				int dr = (tv >= -3 && tv <= 3) ? (tv > 0 ? -1 : 1) : r * (512 - tv) / 512 - r;
				r += dr;
			}
			if (tu > 1 || tu < -1) {
				int db = (tu >= -3 && tu <= 3) ? (tu > 0 ? -1 : 1) : b * (512 - tu * 5 / 4) / 512 - b;
				b += db;
			}
			if (awb_manual && awb_ratio_on && mwb_r && mwb_g && mwb_b) {
				int rlo = AWB_RATIO_MIN * mwb_g / mwb_r, rhi = AWB_RATIO_MAX * mwb_g / mwb_r;
				int blo = AWB_RATIO_MIN * mwb_g / mwb_b, bhi = AWB_RATIO_MAX * mwb_g / mwb_b;
				if (rlo < 1) rlo = 1;
				if (rhi < rlo) rhi = rlo;
				if (blo < 1) blo = 1;
				if (bhi < blo) bhi = blo;
				r = r < rlo ? rlo : r > rhi ? rhi : r;
				b = b < blo ? blo : b > bhi ? bhi : b;
			} else {
				int lo = awb_max > 256 ? 65536 / awb_max : 256;
				if (lo < 128) lo = 128;
				r = r < lo ? lo : r > awb_max ? awb_max : r;
				b = b < lo ? lo : b > awb_max ? awb_max : b;
			}
			if (r != ex_r || b != ex_b) { ex_r = r; ex_b = b; awb_hw_set(); hold = AWB_HOLD; }
			if (tu >= -2 && tu <= 2 && tv >= -2 && tv <= 2) {
				if (++settled >= AWB_SETTLE) awb_state_save();
			} else {
				settled = 0;
			}
		}
		if (dbg_on) LOG("AWB u %d v %d (ng %d) -> rgain_ex %d bgain_ex %d\n", tu, tv, ng, ex_r, ex_b);
		return;
	}
	{
		int tu = (int)((su + n / 2) / n) - 128, tv = (int)((sv + n / 2) / n) - 128, ou = p_du, ov = p_dv;

		awb_last_tu = tu; awb_last_tv = tv;
		tu = tu > 85 ? 85 : tu < -85 ? -85 : tu;
		tv = tv > 85 ? 85 : tv < -85 ? -85 : tv;
		p_du += (tu - p_du + (tu > p_du ? 2 : -2)) / 4; p_dv += (tv - p_dv + (tv > p_dv ? 2 : -2)) / 4;
		if (p_du != ou || p_dv != ov) post_luts();
	}
}

/* The capture memory is uncached unless RTSP_CACHED=1 (or copy mode) and the kernel allows it: every CPU read of it is one bus
 * access, so the tables are applied 4 bytes per 32-bit read, and an identity table is a plain memcpy. */

static void lut4(uint32_t *d, const uint32_t *s, int n4, const unsigned char *a, const unsigned char *b)
{	/* bytes 0 and 2 through a, 1 and 3 through b (NV12 chroma: U V U V; luma: a = b) */
	for (int i = 0; i < n4; i++) {
		uint32_t w = s[i];

		d[i] = (uint32_t)a[w & 255] | (uint32_t)b[(w >> 8) & 255] << 8 | (uint32_t)a[(w >> 16) & 255] << 16 | (uint32_t)b[w >> 24] << 24;
	}
}

void post_copy(unsigned char *dst, const unsigned char *src)
{
	int i, n = W * H / 2;

	size_t ysz = (size_t)W * (size_t)H;

	if (p_ytune && !lut_y_id) lut4((uint32_t *)dst, (const uint32_t *)src, W * H / 4, ylut, ylut);
	else if (dst != src) memcpy(dst, src, ysz);
	src += ysz; dst += ysz;
	if (p_hue) { for (i = 0; i < n; i += 2) { dst[i] = ulut[src[i]]; dst[i + 1] = vlut[src[i + 1]]; hue_pair(&dst[i], &dst[i + 1]); } }
	else if ((p_awb || p_tune) && !lut_uv_id) lut4((uint32_t *)dst, (const uint32_t *)src, n / 4, ulut, vlut);
	else if (dst != src) memcpy(dst, src, n);
}

/* direct capture: the same corrections as post_copy, in the capture buffer itself (nothing to do when none is on) */
void post_inplace(unsigned char *p)
{
	post_copy(p, p);	/* same tables, in place (the copies are skipped when dst == src) */
}

void post_sub_copy(unsigned char *dst, const unsigned char *src)
{
	int i, n = SW * SH / 2;

	if (p_ytune && !lut_y_id) lut4((uint32_t *)dst, (const uint32_t *)src, SW * SH / 4, ylut, ylut);
	else if (dst != src) memcpy(dst, src, SW * SH);
	src += SW * SH; dst += SW * SH;
	if (p_hue) { for (i = 0; i < n; i += 2) { dst[i] = ulut[src[i]]; dst[i + 1] = vlut[src[i + 1]]; hue_pair(&dst[i], &dst[i + 1]); } }
	else if ((p_awb || p_tune) && !lut_uv_id) lut4((uint32_t *)dst, (const uint32_t *)src, n / 4, ulut, vlut);
	else if (dst != src) memcpy(dst, src, n);
}

void post_sub(unsigned char *p) { post_sub_copy(p, p); }	/* in place */

static int dirty_y0, dirty_y1;	/* luma rows written by fill() (masks, clock) since dirty_reset(): direct capture */
void dirty_reset(void) { dirty_y0 = 1 << 30; dirty_y1 = 0; }

/* direct capture: write back to memory (data cache clean) what the corrections changed in a w x h picture: the
 * chroma when a colour table or B/W is on, the luma when a luma table is on, else only the rows fill() wrote */
void dm_clean(unsigned char *p, int w, int h, int bw)
{
	int luma = p_ytune && !lut_y_id, chroma = bw || p_hue || ((p_awb || p_tune) && !lut_uv_id);
	int y0 = dirty_y0, y1 = dirty_y1 > h ? h : dirty_y1;

	if (luma) dclean(p, (unsigned long)w * h);
	else if (y1 > y0) dclean(p + y0 * w, (unsigned long)(y1 - y0) * w);
	if (chroma) dclean(p + w * h, (unsigned long)w * h / 2);
	else if (y1 > y0) dclean(p + w * h + y0 / 2 * w, (unsigned long)((y1 - y0) / 2 + 1) * w);
}

static void fill(unsigned char *y, int w, int h, int x1, int y1, int x2, int y2, int col)
{	/* the rectangle in luma col and neutral chroma (U = V = 128, whatever col): x1, x2 even, so the chroma rows are
	 * whole U V pairs and one memset each (W1, audit 2026-11-24: two byte stores per pair into uncached memory before) */
	int yy;

	x1 &= ~1; y1 &= ~1; x2 &= ~1; y2 &= ~1;
	x1 = x1 < 0 ? 0 : x1; y1 = y1 < 0 ? 0 : y1; x2 = x2 > w ? w : x2; y2 = y2 > h ? h : y2;
	if (y2 <= y1 || x2 <= x1) return;
	if (y1 < dirty_y0) dirty_y0 = y1;
	if (y2 > dirty_y1) dirty_y1 = y2;
	for (yy = y1; yy < y2; yy++) memset(y + yy * w + x1, col, (size_t)(x2 - x1));
	for (yy = y1 / 2; yy < y2 / 2; yy++) memset(y + w * h + yy * w + x1, 128, (size_t)(x2 - x1));
}

void priv_black(unsigned char *p, int w, int h)
{
	fill(p, w, h, 0, 0, w, h, 16);
}

void post_overlay(unsigned char *p, int w, int h, int main_pic)
{
	int i;

	for (i = 0; i < 4 && mask_hw != 1; i++)	/* ISP masks: nothing to paint */
		if (p_mask[i][2] > p_mask[i][0] && p_mask[i][3] > p_mask[i][1])
			fill(p, w, h, p_mask[i][0] * w / 100, p_mask[i][1] * h / 100, p_mask[i][2] * w / 100, p_mask[i][3] * h / 100, p_mcol);
	if (main_pic && p_osd && osd_hw != 1) {	/* the ISP OSD draws the clock */
		static char t[64]; static time_t tt; static char tf[64];	/* the text is made once a second (or when the format changes) */
		time_t now = time(NULL);
		int sc = p_osdsz / 8 ? p_osdsz / 8 : 1, x = p_osdx, y = p_osdy, n, c, r, k;

		if (now != tt || strcmp(tf, p_fmt)) {
			struct tm *tm = localtime(&now);

			if (!tm || !strftime(t, sizeof t, p_fmt, tm)) { t[0] = 0; return; }
			tt = now; snprintf(tf, sizeof tf, "%s", p_fmt);
		}
		if (!t[0]) return;
		n = (int)strlen(t);
		fill(p, w, h, x - 2 * sc, y - 2 * sc, x + n * 6 * sc + 2 * sc, y + 9 * sc, 16);
		for (i = 0; i < n; i++) {
			const char *g = "0123456789:.-/"; const char *q = strchr(g, t[i]);

			if (!q || !t[i]) continue;
			k = (int)(q - g);
			for (c = 0; c < 5; c++) for (r = 0; r < 7; r++) if (font57[k][c] & (1 << r)) {
				int xx = x + (i * 6 + c) * sc, yy = y + r * sc, a, b;

				if (xx + sc > w || yy + sc > h) continue;
				for (b = 0; b < sc; b++) for (a = 0; a < sc; a++) p[(yy + b) * w + xx + a] = 235;
			}
		}
	}
}
