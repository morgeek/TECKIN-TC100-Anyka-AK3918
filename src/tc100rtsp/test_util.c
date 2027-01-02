/* Host test of util.h (RTSP path -> stream, dBFS level meter, motion zones). make test_util && ./test_util */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>

#include "util.h"

static int fails;
#define CHECK(c) do { if (!(c)) { printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #c); fails++; } } while (0)

static int ref_rms_db(const short *s, int n)	/* the 2.x formula, with libm */
{
	double sum = 0, sq = 0, mean, var, rms;
	int i;

	for (i = 0; i < n; i++) { sum += s[i]; sq += (double)s[i] * s[i]; }
	mean = sum / n; var = sq / n - mean * mean; rms = var > 0 ? sqrt(var) : 0;
	return rms > 0.5 ? (int)lrint(20.0 * log10(rms / 32768.0)) : -96;
}

int main(void)
{
	static short pcm[8000];
	struct lvl l;
	int i, k;

	/* paths */
	CHECK(url_is_sub("rtsp://192.168.1.5:554/video1_unicast"));
	CHECK(url_is_sub("rtsp://192.168.1.5/video1"));
	CHECK(url_is_sub("rtsp://192.168.1.5/video1/track1"));
	CHECK(url_is_sub("rtsp://cam/ch1"));
	CHECK(url_is_sub("rtsp://cam/ch1/track1"));
	CHECK(url_is_sub("rtsp://user:pw@cam:8554/sub"));
	CHECK(url_is_sub("rtsp://cam/SUB?x=1"));
	CHECK(url_is_sub("rtsp://cam/live/video1_stream"));
	CHECK(!url_is_sub("rtsp://cam/video0_unicast"));
	CHECK(!url_is_sub("rtsp://cam/"));
	CHECK(!url_is_sub("rtsp://cam"));
	CHECK(!url_is_sub("rtsp://cam/ch0"));
	CHECK(!url_is_sub("rtsp://cam/ch10"));
	CHECK(!url_is_sub("rtsp://cam/subway"));
	CHECK(!url_is_sub("rtsp://cam/unicast"));
	CHECK(!url_is_sub("rtsp://cam/video0?x=video1"));	/* the query is not the path */
	CHECK(url_is_sub("/video1"));

	/* log10 without libm */
	{ double x; for (x = 1; x < 4e18; x = x * 3 + 1) CHECK(fabs(log10_d(x) - log10(x)) < 1e-9); }
	CHECK(fabs(log10_d(0.001) + 3) < 1e-9);

	/* level: sine, square, DC only, silence, noise; against the 2.x formula */
	for (k = 0; k < 6; k++) {
		srand(k);
		for (i = 0; i < 8000; i++) {
			double v;

			switch (k) {
			case 0: v = 16384 * sin(i * 2 * M_PI * 440 / 8000); break;
			case 1: v = (i / 10) & 1 ? 32767 : -32767; break;
			case 2: v = -1450; break;
			case 3: v = 0; break;
			case 4: v = -1450 + (rand() % 201) - 100; break;
			default: v = -1450 + 3000 * sin(i * 0.05); break;
			}
			pcm[i] = (short)lrint(v);
		}
		lvl_reset(&l);
		for (i = 0; i < 8000; i++) lvl_add(&l, pcm[i]);
		printf("level %d: rms %d dBFS (2.x %d), peak %d dBFS\n", k, lvl_rms_db(&l), ref_rms_db(pcm, 8000), lvl_peak_db(&l));
		CHECK(abs(lvl_rms_db(&l) - ref_rms_db(pcm, 8000)) <= 0);
	}
	{	/* four 0.25 s windows merged = the whole second */
		struct lvl w, s;

		lvl_reset(&s);
		for (k = 0; k < 4; k++) {
			lvl_reset(&w);
			for (i = k * 2000; i < (k + 1) * 2000; i++) lvl_add(&w, pcm[i]);
			lvl_merge(&s, &w);
		}
		CHECK(s.n == 8000 && lvl_rms_db(&s) == ref_rms_db(pcm, 8000));
	}
	lvl_reset(&l);
	CHECK(lvl_rms_db(&l) == -96 && lvl_peak_db(&l) == -96);
	lvl_reset(&l); for (i = 0; i < 100; i++) lvl_add(&l, i & 1 ? 16384 : -16384);
	CHECK(lvl_rms_db(&l) == -6 && lvl_peak_db(&l) == -6);

	/* zones */
	{
		int z[4][4], n = 0, w;
		unsigned char m[64 * 36];
		static const char *lines[] = { "MDZ1=\"0,0,50,100\"\n", "MDZ2=10,10,20,20\r\n", "MDZ3=\"50,0,40,10\"\n",
					       "MDZ5=\"0,0,10,10\"\n", "MDZ1=\"0,0,101,10\"\n", "# comment\n", "MDZ4=\"1,2,3\"\n",
					       "MDZ4=\"0,90,100,100\"" };

		for (i = 0; i < 8; i++) if (n < 4 && mdz_parse_line(lines[i], z[n])) n++;
		CHECK(n == 3);
		CHECK(z[0][0] == 0 && z[0][2] == 50 && z[1][1] == 10 && z[2][1] == 90);
		w = mdz_mask(m, 64, 36, z, 0);
		CHECK(w == 64 * 36);
		w = mdz_mask(m, 64, 36, z, 1);		/* left half */
		CHECK(w == 32 * 36 && m[0] == 0 && m[63] == 1 && m[31] == 0 && m[32] == 1);
		w = mdz_mask(m, 64, 36, z, 3);
		printf("zones: %d of %d cells watched\n", w, 64 * 36);
		CHECK(w < 32 * 36 && w > 0);
		/* the 2.x md.c rule for the cell centre: (2x+1)*50/w percent */
		{
			int zz[1][4] = { { 0, 0, 100, 100 } };

			CHECK(mdz_mask(m, 64, 36, zz, 1) == 0);
		}
	}
	/* sensitivity: same decision as before the zones (2304 cells) */
	CHECK(md_triggered(12, 2304, 100) == 1 && md_triggered(11, 2304, 100) == 0);	/* 0.5 % */
	CHECK(md_triggered(104, 2304, 60) == 1 && md_triggered(103, 2304, 60) == 0);	/* 4.5 % */
	CHECK(md_triggered(10, 0, 100) == 0);
	CHECK(md_triggered(3, 100, 100) == 1);		/* fewer watched cells: a smaller count is enough */

	/* P36-03 motion false-positive filter: 4 samples a second, 2304 cells watched, sensitivity 60 (trigger above 4.5 %, 104 cells) */
	{
		struct mdf f, off;
		int seq_chg[40], i, n = 0, hits_on, ev;

		memset(&f, 0, sizeof f); memset(&off, 0, sizeof off);
		/* off (zeroed or configured off): the trigger passes through, byte for byte, and no state moves */
		for (i = 0; i < 400; i++) {
			int chg = (i * 37) % 2304, bw = (i / 50) & 1, t = md_triggered(chg, 2304, 60);

			CHECK(mdf_sample(&off, chg, 2304, t, bw, i * 0.25) == t);
		}
		CHECK(off.filtered == 0 && !off.inrun && !off.have_bw);
		mdf_cfg(&f, 0, 65, 500, 5);
		CHECK(mdf_sample(&f, 2304, 2304, 1, 0, 1.0) == 1 && f.filtered == 0);
		mdf_cfg(&f, 1, 65, 500, 5);
		/* a global flash: 90 % of the cells for one sample, then quiet: no hit */
		hits_on = 0;
		for (i = 0; i < 12; i++) { int chg = i == 4 ? 2100 : 0; hits_on += mdf_sample(&f, chg, 2304, md_triggered(chg, 2304, 60), 0, i * 0.25); }
		CHECK(hits_on == 0 && f.filtered == 1);
		/* a one-cell pulse: rise and fall are two triggered samples (150 changed cells here) = 250 ms: no hit */
		hits_on = 0;
		for (i = 0; i < 12; i++) { int chg = (i == 4 || i == 5) ? 150 : 0; hits_on += mdf_sample(&f, chg, 2304, md_triggered(chg, 2304, 60), 0, 10 + i * 0.25); }
		CHECK(hits_on == 0 && f.filtered == 2);
		/* a single sample (200 ms burst) too */
		CHECK(mdf_sample(&f, 150, 2304, 1, 0, 20.0) == 0 && mdf_sample(&f, 0, 2304, 0, 0, 20.25) == 0 && f.filtered == 3);
		/* real motion, a few cells for 2 s: a hit from the third sample on, like the one without the filter two samples later */
		for (i = 0; i < 8; i++) seq_chg[i] = 150;
		hits_on = 0; ev = -1;
		for (i = 0; i < 8; i++) {
			int on_ = mdf_sample(&f, seq_chg[i], 2304, md_triggered(seq_chg[i], 2304, 60), 0, 30 + i * 0.25);

			hits_on += on_;
			if (on_ && ev < 0) ev = i;
		}
		CHECK(hits_on == 6 && ev == 2);
		/* motion that begins with a flash: the flash sample goes, the rest counts */
		mdf_cfg(&f, 1, 65, 500, 5);
		n = 0;
		for (i = 0; i < 10; i++) { int chg = i == 0 ? 2200 : 150; n += mdf_sample(&f, chg, 2304, md_triggered(chg, 2304, 60), 0, 40 + i * 0.25); }
		CHECK(n == 7);
		/* the percentage is a setting: 65 % of 2304 = 1497.6 cells: 1497 passes as motion, 1498 is a flash */
		(void)mdf_sample(&f, 0, 2304, 0, 0, 49.75);
		CHECK(mdf_sample(&f, 1497, 2304, 1, 0, 50.0) == 0 && f.inrun && !f.rej);
		CHECK(mdf_sample(&f, 1498, 2304, 1, 0, 50.25) == 0 && f.rej);
		/* the IR switch: samples for 5 s after the bw change are ignored, even a long run of changes */
		mdf_cfg(&f, 0, 65, 500, 5); mdf_cfg(&f, 1, 65, 500, 5);
		CHECK(mdf_sample(&f, 0, 2304, 0, 0, 100.0) == 0);
		n = 0;
		for (i = 0; i < 20; i++) n += mdf_sample(&f, 150, 2304, 1, 1, 100.25 + i * 0.25);	/* bw 0 -> 1 at 100.25; ends 105.0 */
		CHECK(n == 0);
		n = 0;
		for (i = 0; i < 8; i++) n += mdf_sample(&f, 150, 2304, 1, 1, 105.25 + i * 0.25);	/* hold over: the run restarts, 6 hits of 8 */
		CHECK(n == 6);
		mdf_cfg(&f, 1, 65, 500, 0);		/* hold 0: no pause after a switch */
		(void)mdf_sample(&f, 0, 2304, 0, 0, 200.0);
		CHECK(mdf_sample(&f, 150, 2304, 1, 1, 200.25) == 0 && mdf_sample(&f, 150, 2304, 1, 1, 200.5) == 0 && mdf_sample(&f, 150, 2304, 1, 1, 200.75) == 1);
		/* min_ms 0: every triggered sample counts; clamps */
		mdf_cfg(&f, 1, 65, 0, 0);
		(void)mdf_sample(&f, 0, 2304, 0, 1, 299.75);
		CHECK(mdf_sample(&f, 150, 2304, 1, 1, 300.0) == 0 && mdf_sample(&f, 150, 2304, 1, 1, 300.25) == 1);	/* two samples, as unfiltered */
		/* detection paused (privacy, off) during a run: the run, the last bw and the hold start again */
		mdf_cfg(&f, 1, 65, 500, 5);
		(void)mdf_sample(&f, 0, 2304, 0, 1, 400.0);
		CHECK(mdf_sample(&f, 150, 2304, 1, 1, 400.25) == 0);
		mdf_reset(&f);	/* the camera was in night mode (bw 1), it is day when detection resumes: no hold from the old bw */
		CHECK(mdf_sample(&f, 150, 2304, 1, 0, 400.5) == 0 && mdf_sample(&f, 150, 2304, 1, 0, 400.75) == 0 && mdf_sample(&f, 150, 2304, 1, 0, 401.0) == 1);	/* min_ms counted again */
		mdf_cfg(&f, 1, 500, -5, 999);
		CHECK(f.pct == 100 && f.min_ms == 0 && f.hold_ms == 60000);
	}

	/* idle frame rate: off, needs motion detection, waits idle_after, never while recording continuously */
	CHECK(idle_fps_now(15, 0, 10, 1, 0, 100, 0) == 15);		/* IDLE_FPS=0: off */
	CHECK(idle_fps_now(15, 5, 10, 0, 0, 100, 0) == 15);		/* no motion detection: nothing changes */
	CHECK(idle_fps_now(15, 5, 10, 1, 1, 100, 0) == 15);		/* continuous recording keeps the full rate */
	CHECK(idle_fps_now(15, 5, 10, 1, 0, 109.9, 100) == 15);	/* quiet for less than idle_after */
	CHECK(idle_fps_now(15, 5, 10, 1, 0, 110, 100) == 5);
	CHECK(idle_fps_now(15, 5, 10, 1, 0, 111, 110.5) == 15);	/* motion: back at once */
	CHECK(idle_fps_now(15, 15, 10, 1, 0, 500, 0) == 15);		/* not below the stream rate: off */
	CHECK(idle_fps_now(15, 20, 10, 1, 0, 500, 0) == 15);
	CHECK(idle_fps_now(15, 5, 0, 1, 0, 100.5, 100) == 15 && idle_fps_now(15, 5, 0, 1, 0, 101, 100) == 5);	/* after < 1 -> 1 s */

	/* log rotation: nothing without a path or below the limit, then path -> path.1 and a new file on fd 2 */
	{
		char dir[] = "/tmp/lrXXXXXX", lp[64], l1[72], buf[256];
		int fdsave = dup(2), fosave = dup(1), f;
		FILE *fp;
		size_t n;

		CHECK(mkdtemp(dir) != NULL);
		snprintf(lp, sizeof lp, "%s/t.log", dir); snprintf(l1, sizeof l1, "%s.1", lp);
		CHECK(log_rotate(NULL, 100) == 0 && log_rotate("", 100) == 0 && log_rotate(lp, 100) == 0);	/* unset / missing file */
		f = open(lp, O_WRONLY | O_CREAT | O_APPEND, 0644);
		CHECK(f >= 0);
		dup2(f, 2); close(f);
		CHECK(write(2, "0123456789", 10) == 10);
		CHECK(log_rotate(lp, 10) == 0);			/* not larger than the limit */
		CHECK(write(2, "x", 1) == 1);
		CHECK(log_rotate(lp, 10) == 1);
		CHECK(write(2, "after\n", 6) == 6);
		CHECK(log_rotate(lp, 100) == 0);
		fp = fopen(l1, "r"); n = fp ? fread(buf, 1, sizeof buf - 1, fp) : 0; buf[n] = 0; if (fp) fclose(fp);
		CHECK(n == 11 && !strcmp(buf, "0123456789x"));		/* the old file kept whole */
		fp = fopen(lp, "r"); n = fp ? fread(buf, 1, sizeof buf - 1, fp) : 0; buf[n] = 0; if (fp) fclose(fp);
		CHECK(!strcmp(buf, "log rotated\nafter\n"));
		CHECK(write(2, "0123456789abcdef", 16) == 16);	/* second rotation replaces the old .1 */
		CHECK(log_rotate(lp, 20) == 1);
		fp = fopen(l1, "r"); n = fp ? fread(buf, 1, sizeof buf - 1, fp) : 0; buf[n] = 0; if (fp) fclose(fp);
		CHECK(!strncmp(buf, "log rotated\nafter\n0123", 22));
		fflush(stdout); dup2(fdsave, 2); dup2(fosave, 1); close(fdsave); close(fosave);
		unlink(lp); unlink(l1); rmdir(dir);
	}

	/* queue shrink: back to the floor when the last second needed little, otherwise to twice the peak, never above cap */
	CHECK(q_target(0, 786432, 65536, 790528) == 65536);
	CHECK(q_target(20000, 786432, 65536, 790528) == 65536);
	CHECK(q_target(40000, 786432, 65536, 790528) == 131072);	/* 2 * 40000 > 64 KB */
	CHECK(q_target(100000, 786432, 65536, 790528) == 262144);
	CHECK(q_target(700000, 786432, 65536, 790528) == 786432);	/* the peak needs all of it: unchanged */
	CHECK(q_target(900000, 786432, 65536, 790528) == 786432);
	CHECK(q_target(0, 16384, 65536, 790528) == 16384);		/* a small queue is never grown by the trim */

	/* AWB grid (W2): the luma byte of every sample of post_awb_sample, stepped without a division, is the one of the
	 * old i / W formula, for the camera's sizes and for widths that are no multiple of the step */
	{
		static const int wh[][2] = { { 1920, 1080 }, { 1280, 720 }, { 640, 360 }, { 2304, 1296 }, { 64, 36 }, { 100, 50 },
					     { 1000, 562 }, { 1918, 1080 }, { 65, 31 } };
		int k, bad = 0, total = 0;

		for (k = 0; k < (int)(sizeof wh / sizeof wh[0]); k++) {
			int w = wh[k][0], h = wh[k][1], i, col = 0, yoff = 0, n = 0;

			for (i = 0; i < w * h / 2 - 2; i += 64) {
				int uv_row = i / w, uv_col = i - uv_row * w;

				if (yoff != (uv_row * 2) * w + uv_col || col != uv_col) bad++;
				n++;
				awb_grid_next(&col, &yoff, 64, w);
			}
			total += n;
			if (w == 1920) CHECK(n == 16200);	/* the 16 200 samples of a 1080p picture */
		}
		CHECK(bad == 0 && total > 30000);
	}

	/* NAL table: same cut as next_nal(), 3 and 4 byte start codes, trailing zeros trimmed, H.264 and H.265 headers */
	{
		static const unsigned char fr[] = { 0, 0, 0, 1, 0x09, 0xf0,			/* AUD */
			0, 0, 0, 1, 0x67, 0x42, 0x00, 0x1e,				/* SPS */
			0, 0, 1, 0x68, 0xce, 0x3c, 0x80, 0,				/* PPS, 3-byte start code, trailing zero trimmed */
			0, 0, 0, 1, 0x65, 0x88, 0x00, 0x00, 0x02, 0xff };		/* IDR slice, 00 00 02 inside is no start code */
		unsigned char cp[sizeof fr + 8];
		struct nal_tab t;

		CHECK(nal_scan(&t, fr, sizeof fr) == 4);
		CHECK(t.off[0] == 4 && t.len[0] == 2 && t.hdr[0] == 0x09);
		CHECK(t.off[1] == 10 && t.len[1] == 4 && t.hdr[1] == 0x67);
		CHECK(t.off[2] == 17 && t.len[2] == 4 && t.hdr[2] == 0x68);
		CHECK(t.off[3] == 26 && t.len[3] == 6 && t.hdr[3] == 0x65);
		CHECK((t.hdr[3] & 31) == 5);				/* H.264 IDR */
		{ static const unsigned char h[] = { 0, 0, 0, 1, 0x40, 0x01, 0xaa, 0, 0, 1, 0x26, 0x01, 0xbb, 0xcc };
		  CHECK(nal_scan(&t, h, sizeof h) == 2 && t.len[0] == 3 && t.len[1] == 4 && ((t.hdr[1] >> 1) & 63) == 19 && ((t.hdr[0] >> 1) & 63) == 32); }
		CHECK(nal_scan(&t, fr, 2) == 0);				/* too short */
		{ static const unsigned char e[] = { 0, 0, 1 }; CHECK(nal_scan(&t, e, 3) == 0); }	/* start code, nothing after it */
		{ static const unsigned char n[] = { 1, 2, 3, 4, 5, 6 }; CHECK(nal_scan(&t, n, 6) == 0); }
		/* the copy of the encoder output is a plain memcpy (W9, audit 2026-11-24: the volatile word loop nal_copy is
		 * gone); a frame scanned at any alignment of the copy gives the same table */
		CHECK(nal_scan(&t, fr, sizeof fr) == 4);
		for (int at = 0; at < 4; at++) {
			struct nal_tab t2;

			memset(cp, 0xee, sizeof cp);
			memcpy(cp + at, fr, sizeof fr);
			CHECK(nal_scan(&t2, cp + at, sizeof fr) == 4 && !memcmp(t2.off, t.off, sizeof t.off[0] * 4) &&
			      !memcmp(t2.len, t.len, sizeof t.len[0] * 4) && !memcmp(t2.hdr, t.hdr, 4));
		}
		/* a table cap: more NALs than the table holds are ignored, not overrun */
		{ unsigned char big[NALT_MAX * 6 + 40]; unsigned k, z = 0;
		  for (k = 0; k < NALT_MAX + 5; k++) { big[z++] = 0; big[z++] = 0; big[z++] = 1; big[z++] = 0x41; big[z++] = 0x11; big[z++] = 0x22; }
		  CHECK(nal_scan(&t, big, z) == NALT_MAX && t.len[NALT_MAX - 1] == 3); }
	}

	/* AU-26 d: the parameter sets of a frame (send_frame skips its own copy when the IDR carries them) */
	{
		static const unsigned char h264_idr[] = { 0x67, 0x68, 0x65 }, h264_bare[] = { 0x65 }, h264_nopps[] = { 0x67, 0x65 },
			h264_p[] = { 0x41 }, h265_idr[] = { 0x40, 0x42, 0x44, 0x26 }, h265_novps[] = { 0x42, 0x44, 0x26 },
			h265_bare[] = { 0x26 }, h265_sei[] = { 0x4e, 0x40, 0x42, 0x44, 0x28 };

		CHECK(nal_hdrs_have_ps(h264_idr, 3, 0) && !nal_hdrs_have_ps(h264_bare, 1, 0) && !nal_hdrs_have_ps(h264_nopps, 2, 0));
		CHECK(!nal_hdrs_have_ps(h264_p, 1, 0) && !nal_hdrs_have_ps(h264_idr, 0, 0));
		CHECK(nal_hdrs_have_ps(h265_idr, 4, 1) && !nal_hdrs_have_ps(h265_novps, 3, 1) && !nal_hdrs_have_ps(h265_bare, 1, 1));
		CHECK(nal_hdrs_have_ps(h265_sei, 5, 1));
		CHECK(!nal_hdrs_have_ps(h264_idr, 3, 1));	/* H.264 bytes read as H.265 types: none of them */
	}

	/* Named motion zones & directional tripwire */
	{
		struct md_named_zone zs[MDNZ_MAX];
		unsigned char g[16 * 12];
		char out[64];

		CHECK(mdnz_parse(&zs[0], "Door:0,0,40,100") && !strcmp(zs[0].name, "Door") && zs[0].x1 == 40);
		CHECK(mdnz_parse(&zs[1], "Garden:60,0,100,100") && !strcmp(zs[1].name, "Garden"));
		CHECK(!mdnz_parse(&zs[2], "Bad Name:0,0,50,50"));
		CHECK(!mdnz_parse(&zs[2], "Inv:50,0,40,100"));
		memset(g, 0, sizeof g);
		g[1 * 16 + 1] = 1; g[1 * 16 + 2] = 1;	/* inside Door (x=1,2 of 16 -> < 40%) */
		CHECK(mdnz_eval(zs, 2, g, 16, 12, out, sizeof out) == 1 && !strcmp(out, "Door"));
		g[5 * 16 + 12] = 1; g[5 * 16 + 13] = 1;	/* also inside Garden */
		CHECK(mdnz_eval(zs, 2, g, 16, 12, out, sizeof out) == 2 && !strcmp(out, "Door,Garden"));

		struct md_tripwire tw;
		memset(&tw, 0, sizeof tw);
		mdtrip_cfg(&tw, 1, 0, 50);
		memset(g, 0, sizeof g);
		g[5 * 16 + 3] = 1; g[5 * 16 + 4] = 1;	/* left of 50% */
		CHECK(mdtrip_sample(&tw, g, 16, 12, 10.0) == 0);
		memset(g, 0, sizeof g);
		g[5 * 16 + 11] = 1; g[5 * 16 + 12] = 1;	/* crossed to right -> +1 ("in") */
		CHECK(mdtrip_sample(&tw, g, 16, 12, 10.25) == 1);
		memset(g, 0, sizeof g);
		g[5 * 16 + 3] = 1; g[5 * 16 + 4] = 1;	/* bounce within 1.5 s debounce -> 0 */
		CHECK(mdtrip_sample(&tw, g, 16, 12, 10.5) == 0);
		memset(g, 0, sizeof g);
		g[5 * 16 + 11] = 1; g[5 * 16 + 12] = 1;
		CHECK(mdtrip_sample(&tw, g, 16, 12, 12.0) == 1);
		memset(g, 0, sizeof g);
		g[5 * 16 + 2] = 1; g[5 * 16 + 3] = 1;	/* crossed right->left after debounce -> -1 ("out") */
		CHECK(mdtrip_sample(&tw, g, 16, 12, 14.0) == -1);
	}

	/* RTP 90 kHz timestamp anchoring/monotonicity & integer RFC 3550 jitter estimator */
	{
		uint64_t base = 0, last = 0;
		struct rtp_jit j;

		CHECK(rtp_ts_from_us(1000000ULL, &base, &last) == 0 && base == 1000000ULL && last == 1000000ULL);
		CHECK(rtp_ts_from_us(1040000ULL, &base, &last) == 3600u);		/* 40 ms at 90 kHz */
		CHECK(rtp_ts_from_us(900000ULL, &base, &last) == 3600u);		/* clamp < base */
		CHECK(rtp_ts_from_us(1020000ULL, &base, &last) == 3600u);		/* clamp < last */
		CHECK(rtp_ts_from_us(2000000ULL, &base, &last) == 90000u);		/* 1 s at 90 kHz */

		memset(&j, 0, sizeof j);
		rtp_jit_sample(&j, 1000000ULL, 1010000ULL);				/* first sample: transit = 10 ms */
		CHECK(j.ewma_us == 0 && j.max_us == 0);
		rtp_jit_sample(&j, 1040000ULL, 1050000ULL);				/* steady 10 ms: D = 0 */
		CHECK(j.ewma_us == 0 && j.max_us == 0);
		rtp_jit_sample(&j, 1080000ULL, 1095000ULL);				/* +5 ms spike: D = 5000 us */
		CHECK(j.max_us == 5000u && j.ewma_us == 5000u / 16u);
		rtp_jit_sample(&j, 1120000ULL, 1135000ULL);				/* steady 15 ms: D = 0, decays */
		CHECK(j.max_us == 5000u && j.ewma_us < 5000u / 16u);
		rtp_jit_reset_window(&j);
		CHECK(j.max_us == 0 && j.ewma_us > 0);
		rtp_jit_sample(&j, 5000000ULL, 5050000ULL);				/* > 2 s jump ignored */
		CHECK(j.max_us == 0);
	}

	printf(fails ? "%d FAILED\n" : "util: all OK\n", fails);
	return fails != 0;
}
