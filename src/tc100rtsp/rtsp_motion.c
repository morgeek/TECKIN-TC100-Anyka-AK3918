#include "rtsp_internal.h"

/* ---- motion detection: luma grid, ignored zones, sensitivity ---------------------------------------------------
 * On while /tmp/tc100_md exists (setconf -k p 1: controlscripts/motion-detection, the web UI, MQTT) and
 * rtspserver.conf says mdenabled=1 (no line = off). 4 times a second the luma of a 64x36 grid is compared with the previous
 * sample, leaving out the cells whose centre lies in a zone of config/motion_zones.conf (as md.c did on 2.x).
 * Sensitivity 1-100: /tmp/tc100_md_sens (setconf -k m), else rtspserver.conf mdsens. /tmp/rec_control gets "1" on
 * motion and "0" 8 s after it stopped: the detection monitor (MQTT event, snapshot, LED) and the recorder read it.
 * /var/run/md_zones: what the detector uses, the 2.x line (action.cgi md_zones_info). */
int md_on, md_motion;
static int md_conf_on = 1, md_conf_sens = 60, md_sens = 60, md_nz, md_watch = MD_GW * MD_GH;
static int md_z[MDZ_MAX][4];
static unsigned char md_mask[MD_GW * MD_GH];
static unsigned md_starts;
static unsigned char md_prev[MD_GW * MD_GH];
static int md_have, md_hits;
static struct mdf md_f;	/* P36-03: motion.conf MOTION_FILTER*, off by default */
static struct md_named_zone md_named[MDNZ_MAX];
static int md_named_n;
static struct md_tripwire md_trip;
static char md_zones_last[96];	/* [rc10-predeploy] what /tmp/md_active_zones holds ("" = no file) */
static double md_t;
double md_tlast, md_since;
int idle_fps, idle_after = 10;	/* boot.conf IDLE_FPS (0 = off), IDLE_AFTER: lower rate while nothing moves */
int idle_when, idle_night;

void md_reload(int conf_changed, int zones_changed)
{
	static int old_z[MDZ_MAX][4], old_nz = -1;
	char v[16];
	int on, sens;
	FILE *f;

	if (conf_changed) {
		/* as the web page, service-switch.sh and the .dist file: no mdenabled line = off (catalog review 2026-11-11) */
		md_conf_on = cfg_get(CONF "rtspserver.conf", "", "mdenabled", v, sizeof v) && v[0] && v[0] != '0';
		md_conf_sens = cfg_get(CONF "rtspserver.conf", "", "mdsens", v, sizeof v) && v[0] >= '0' && v[0] <= '9' ? atoi_(v) : 60;
	}
	if (zones_changed) {
		char ln[128];

		md_nz = 0;
		if ((f = fopen(CONF "motion_zones.conf", "r"))) {
			while (md_nz < MDZ_MAX && fgets(ln, sizeof ln, f))
				if (mdz_parse_line(ln, md_z[md_nz])) md_nz++;
			fclose(f);
		}
	}
	sens = md_conf_sens;
	if ((f = fopen("/tmp/tc100_md_sens", "r"))) {
		if (fgets(v, sizeof v, f) && v[0] >= '0' && v[0] <= '9') sens = atoi_(v);
		fclose(f);
	}
	if (sens < 1) sens = 1;
	if (sens > 100) sens = 100;
	on = md_conf_on && !access("/tmp/tc100_md", F_OK);
	if (on && !md_on) md_since = now_s();
	if (on == md_on && sens == md_sens && md_nz == old_nz && !memcmp(md_z, old_z, sizeof md_z)) return;
	md_sens = sens; old_nz = md_nz; memcpy(old_z, md_z, sizeof md_z);
	if (on) {
		char st[128];
		int n;

		md_watch = mdz_mask(md_mask, MD_GW, MD_GH, md_z, md_nz);
		md_starts++;
		n = snprintf(st, sizeof st, "starts=%u grid=%dx%d sensitivity=%d ignored=%d result=%s\n", md_starts, MD_GW, MD_GH,
			     md_sens, MD_GW * MD_GH - md_watch, md_nz ? "area" : "global");
		wfile("/var/run/md_zones", st, n);
		if (!md_on || old_nz != md_nz) LOG("motion detection on: sensitivity %d, %d zone(s), %d of %d cells watched\n",
						    md_sens, md_nz, md_watch, MD_GW * MD_GH);
	} else if (md_on) {
		LOG("motion detection off\n");
		if (md_motion) wfile("/tmp/rec_control", "0\n", 2);
		md_motion = 0; md_have = 0; md_hits = 0; mdf_reset(&md_f);
	}
	md_on = on;
}

void md_filter_reload(void)
{
	char zv[64], ax[8];

	mdf_cfg(&md_f, cfg_flag(CONF "motion.conf", "MOTION_FILTER"), cfg_num(CONF "motion.conf", "MOTION_FILTER_GLOBAL_PCT", 65),
		cfg_num(CONF "motion.conf", "MOTION_FILTER_MIN_MS", 500), cfg_num(CONF "motion.conf", "MOTION_FILTER_IR_HOLD_S", 5));
	md_named_n = 0;
	if (md_zones_last[0]) { unlink("/tmp/md_active_zones"); md_zones_last[0] = 0; }
	for (int zi = 1; zi <= MDNZ_MAX; zi++) {
		char zk[20];
		snprintf(zk, sizeof zk, "MOTION_ZONE_%d", zi);
		if (cfg_get(CONF "motion.conf", "", zk, zv, sizeof zv) && mdnz_parse(&md_named[md_named_n], zv)) md_named_n++;
	}
	mdtrip_cfg(&md_trip, cfg_flag(CONF "motion.conf", "MOTION_TRIPWIRE"),
		   cfg_get(CONF "motion.conf", "", "MOTION_TRIPWIRE_AXIS", ax, sizeof ax) && (ax[0] == 'y' || ax[0] == 'Y'),
		   cfg_num(CONF "motion.conf", "MOTION_TRIPWIRE_POS", 50));
	LOG("motion filter: %s (global %d %%, min %d ms, IR hold %d s), %d named zone(s), tripwire %s\n",
	    md_f.on ? "on" : "off", md_f.pct, md_f.min_ms, md_f.hold_ms / 1000, md_named_n, md_trip.on ? "on" : "off");
}

void md_frame(const unsigned char *sy, double tn)
{
	unsigned char cur[MD_GW * MD_GH];
	int x, y, n = 0, chg = 0;

	if (tn - md_t < 0.25) return;
	md_t = tn;
	if (!md_on || priv_on) {	/* privacy mode: nothing is watched */
		md_have = 0; mdf_reset(&md_f);
		if (priv_on && md_motion) { md_motion = 0; wfile("/tmp/rec_control", "0\n", 2); }
		return;
	}
	{
		int dx = W / MD_GW, dy = H / MD_GH, ox = dx / 2, oy = dy / 2, row_step = dy * W;
		const unsigned char *row = sy + oy * W + ox;

		for (y = 0; y < MD_GH; y++, row += row_step) {
			const unsigned char *p = row;

			for (x = 0; x < MD_GW; x++, p += dx) cur[n++] = *p;
		}
	}
	if (md_have) {
		unsigned char chg_grid[MD_GW * MD_GH];
		int need_grid = md_named_n > 0 || md_trip.on;

		if (need_grid) memset(chg_grid, 0, sizeof chg_grid);
		for (n = 0; n < MD_GW * MD_GH; n++)
			if (md_mask[n]) { int d = cur[n] - md_prev[n]; if (d < 0) d = -d; if (d > 20) { chg++; if (need_grid) chg_grid[n] = 1; } }
		{
			unsigned fo = md_f.filtered;

			if (mdf_sample(&md_f, chg, md_watch, md_triggered(chg, md_watch, md_sens), bw_want, tn)) md_hits += md_f.on ? 2 : 1; else md_hits = 0;
			if (md_f.filtered != fo) { char st[32]; int sn = snprintf(st, sizeof st, "filtered=%u\n", md_f.filtered); wfile("/tmp/md_filter_stats", st, sn); }
		}
		if (md_trip.on) {
			int tr = mdtrip_sample(&md_trip, chg_grid, MD_GW, MD_GH, tn);
			if (tr) {
				char tb[32];
				int tn_ = snprintf(tb, sizeof tb, "%s %ld\n", tr > 0 ? "in" : "out", (long)time(NULL));
				wfile("/tmp/md_tripwire", tb, tn_);
			}
		}
		if (md_hits >= 2) {
			md_tlast = tn;
			if (md_named_n > 0) {
				/* [rc10-predeploy] written when the zones hit change, removed when none is hit: a later alert outside the zones
				 * no longer carries the names of an earlier one (notify.sh reads the file), and no write per frame */
				char zn[96];
				size_t zl = 0;

				if (mdnz_eval(md_named, md_named_n, chg_grid, MD_GW, MD_GH, zn, sizeof zn) > 0) zl = strlen(zn);
				if (zl && zl + 1 < sizeof zn) {
					zn[zl] = '\n'; zn[zl + 1] = 0;
					if (strcmp(zn, md_zones_last)) { wfile("/tmp/md_active_zones", zn, zl + 1); snprintf(md_zones_last, sizeof md_zones_last, "%s", zn); }
				} else if (md_zones_last[0]) {
					unlink("/tmp/md_active_zones");
					md_zones_last[0] = 0;
				}
			}
			if (!md_motion) { md_motion = 1; wfile("/tmp/rec_control", "1\n", 2); }
		}
	}
	memcpy(md_prev, cur, sizeof cur); md_have = 1;
	if (md_motion && tn - md_tlast > 8.0) { md_motion = 0; wfile("/tmp/rec_control", "0\n", 2); }
}

/* ---- motion from the encoder (RTSP_MD_ENC, on unless 0, item 19 of the implementer list) ---- */
#define MD_ENC_WARM_N 6
#define MD_ENC_WARM_S 1.5
#define MD_ENC_HOLD_S 0.5
int md_enc_on;
static int md_enc_hits;
static uint32_t md_enc_base;	/* running mean of the P frame sizes, x16 */
static int md_enc_warm, md_enc_learn;	/* P frames left of a warm-up (learn 1) or a hold (learn 0) */
static double md_enc_wend, md_enc_wlen;	/* it also lasts md_enc_wlen s from its first P frame, until md_enc_wend */
static uint32_t md_enc_bud;	/* the main free encoder's budget per picture last seen, bytes (0: none yet) */

static void md_enc_window(int learn, double len) { md_enc_warm = MD_ENC_WARM_N; md_enc_learn = learn; md_enc_wend = 0; md_enc_wlen = len; }

void md_enc_restart(void) { md_enc_base = 0; md_enc_hits = 0; md_enc_window(1, MD_ENC_WARM_S); }

/* the budget per picture goes from old_b to new_b (bytes); cbr: the encoder fills its budget */
static void md_enc_budget(uint32_t old_b, uint32_t new_b, int cbr)
{
	if (!old_b || !new_b || new_b == old_b) return;
	if (new_b > old_b) { md_enc_restart(); return; }
	md_enc_hits = 0;
	if (!cbr || !md_enc_base) return;
	md_enc_base = (uint32_t)((uint64_t)md_enc_base * new_b / old_b);
	if (!md_enc_base) md_enc_base = 1;
	md_enc_window(0, MD_ENC_HOLD_S);
}

void md_enc_track(uint32_t budget, int cbr)
{
	if (budget == md_enc_bud) return;
	md_enc_budget(md_enc_bud, budget, cbr);
	md_enc_bud = budget;
}

void md_enc_frame(uint32_t len, int idr, double tn)
{
	uint32_t thr;

	if (!md_enc_on || !md_on || priv_on || idr || len < 16) return;
	if (!md_enc_base) { md_enc_base = len << 4; return; }
	if (md_enc_warm > 0 || tn < md_enc_wend) {	/* warm-up (learn) or hold: never triggers */
		if (md_enc_wend == 0) md_enc_wend = tn + md_enc_wlen;
		if (md_enc_warm > 0) md_enc_warm--;
		if (md_enc_learn) md_enc_base += (uint32_t)(((int32_t)(len << 4) - (int32_t)md_enc_base) / 4);
		return;
	}
	md_enc_wend = 0;
	thr = 20 + (uint32_t)(100 - md_sens) * 40 / 99;			/* x10: 20 (x2) .. 60 (x6) */
	if ((uint64_t)len * 160 > (uint64_t)md_enc_base * thr) md_enc_hits++;
	else {
		md_enc_hits = 0;
		md_enc_base += (uint32_t)(((int32_t)(len << 4) - (int32_t)md_enc_base) / 32);	/* the mean learns calm frames only */
	}
	if (md_enc_hits >= 3) { md_tlast = tn; if (!md_motion) { md_motion = 1; wfile("/tmp/rec_control", "1\n", 2); } }
}
