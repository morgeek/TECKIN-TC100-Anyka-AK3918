#!/usr/bin/env python3
"""Host tests of src/tc100rtsp: source invariants, ISP AWB hysteresis, hue, memset, encoder zeroing, ISP privacy."""
import base64
import hashlib
import math
import os
import re
import select
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _rtsp_helpers import *  # noqa: F401,F403,E402


class Sources(unittest.TestCase):
    def test_no_uclibc_missing_imports(self):
        """the camera's uClibc 0.9.33 has no __isoc23_* (glibc 2.38 C2x redirects), no libm in tc100_rtsp"""
        for name in ('tc100_rtsp.c', 'rtsp_isp.c', 'rtsp_auth.c', 'rtsp_proto.c', 'rtsp_audio.c', 'rtsp_motion.c', 'rtsp_night.c',
                     'rec.c', 'util.h', 'talk.c', 'alisten.c', 'mp4box.c', 'livemp4.c', 'aec.c', 'apb.c'):
            s = re.sub(r'/\*.*?\*/|//[^\n]*', '', (SRC / name).read_text(encoding="utf-8"), flags=re.S)  # code only
            self.assertIsNone(re.search(r'\b(sscanf|fscanf|strtol|strtoul|atoi|atol|log10|sqrt|lrint)\s*\(', s), name)

    def test_tc100_rtsp_split_modules(self):
        """REF-01: tc100_rtsp.c split into focused domain modules"""
        for name in ('rtsp_internal.h', 'rtsp_isp.c', 'rtsp_auth.c', 'rtsp_proto.c', 'rtsp_audio.c', 'rtsp_motion.c', 'rtsp_night.c'):
            self.assertTrue((SRC / name).is_file(), name)
        lines = (SRC / 'tc100_rtsp.c').read_text(encoding="utf-8").splitlines()
        self.assertLess(len(lines), 2000, f'tc100_rtsp.c too large: {len(lines)} lines')

    def test_udp_backpressure_idr_request_is_rate_limited(self):
        """UDP EAGAIN: the client waits for an IDR, but the encoder is asked for one at most every UDP_IDR_MIN_S per stream;
        sg_pkt stops queuing the rest of a frame for a UDP client in wait_idr (TCP unchanged)"""
        s = (SRC / 'rtsp_proto.c').read_text(encoding="utf-8")
        m = re.search(r'static int udp_err_ok\(struct cli \*c\)\n\{.*?\n\}\n', s, flags=re.S)
        self.assertIsNotNone(m)
        body = m.group(0)
        self.assertIn('c->wait_idr = 1; if (udp_idr_ok(c->si)) want_idr(c->si);', body)
        self.assertEqual(body.count('want_idr('), 1)
        m2 = re.search(r'static int udp_idr_ok\(int si\)\n\{.*?\n\}\n', s, flags=re.S)
        self.assertIsNotNone(m2)
        self.assertIn('UDP_IDR_MIN_S', m2.group(0))
        self.assertRegex(s, r'#define UDP_IDR_MIN_S\s+[0-9.]+')
        m = re.search(r'static int sg_pkt\(.*?\n\{.*?\n\tif \(c->tcp\) \{', s, flags=re.S)
        self.assertIsNotNone(m)
        self.assertIn('if (!c->tcp && c->wait_idr) return 0;', m.group(0))

    def test_nr3d_auto_needs_capture_fps_at_most_15(self):
        s = (SRC / 'rtsp_isp.c').read_text(encoding="utf-8")
        m = re.search(r'static void nr3d_auto_sync\(void\)\n\{.*?\n\}\n', s, flags=re.S)
        self.assertIsNotNone(m)
        self.assertRegex(m.group(0), r'want = dim && fps <= 15')
        self.assertIn('fps = cap_fps_now()', m.group(0))
        self.assertEqual(len(re.findall(r'nr3d_auto_sync\(', s)), 3)  # definition + the two callers, no argument
        self.assertNotIn('nr3d_auto_sync(night', s)

    @unittest.skipUnless(shutil.which('gcc'), 'needs gcc')
    def test_awb_hysteresis_and_symmetric_rounding(self):
        # AWB-02 (rounding, unit steps near zero, lock) + AWB-03 (2026-11-14: wait AWB_HOLD samples (0.5 s each) after a change,
        # decide on the mean of AWB_AVG samples, half step): the .11 kept pumping, the error changed sign at nearly
        # every sample because the ISP shows a change only 2-3 samples later
        src = (SRC / 'rtsp_isp.c').read_text(encoding="utf-8")
        start = src.index('#ifndef AWB_HOLD')
        end = src.index('\n/* The capture memory is uncached', start)
        # post_awb_sample steps its grid with awb_grid_next of util.h (W2, audit 2026-11-24)
        util = (SRC / 'util.h').read_text(encoding="utf-8")
        grid = util[util.index('static inline void awb_grid_next('):]
        grid = grid[:grid.index('\n}\n') + 3]
        fn = grid + src[start:end]
        harness = r"""
#include <stdint.h>
#include <stdio.h>
#define LOG(...) 0
static int W = 64, H = 64;
static int sensor_fps_want, tune_dirty, p_awb = 1, awb_hw = 1, awb_grey = 1;
static int ex_r = 256, ex_b = 556, awb_max = 1536, awb_last_tu, awb_last_tv;
static int p_du, p_dv, dbg_on = 1, hw_writes, state_saves;
static void sensor_fps_set(void) {}
static void tune_hw_apply(void) {}
static void ispx_apply(void) {}
static void awb_hw_init(void) {}
static int awb_hw_set(void) { hw_writes++; return 0; }
static void awb_state_save(void) { state_saves++; }
static void post_luts(void) {}
static void awb_attr_apply(void) {}
static int awb_manual, awb_ratio_on = 1, mwb_r, mwb_g, mwb_b, awb_warm;
#define AWB_RATIO_MIN 256
#define AWB_RATIO_MAX 448
static void awb_manual_start(void) {}
static int awb_night_on, awb_paused;
static void awb_night_pause(void) {}
static void awb_day_resume(void) {}
#define AWB_MANUAL_AFTER 20
""" + fn + r"""
static unsigned char frame[64 * 64 * 3 / 2];
static void fill(int y, int u_lo, int u_hi, int v)
{
	int ysz = W * H, i, idx = 0;
	for (i = 0; i < ysz; i++) frame[i] = (unsigned char)y;
	for (i = 0; i < W * H / 2 - 2; i += 4) {
		int u = (idx++ % 5 == 0) ? u_hi : u_lo;
		frame[ysz + i] = (unsigned char)u; frame[ysz + i + 1] = (unsigned char)v;
		frame[ysz + i + 2] = (unsigned char)u; frame[ysz + i + 3] = (unsigned char)v;
	}
}
static void feed(int n, int y, int u_lo, int u_hi, int v) { while (n--) { fill(y, u_lo, u_hi, v); post_awb_sample(frame + W * H, 0); } }
int main(void)
{
	int i, hb[8], hr[8], hn = 0, flips = 0, last = 0, ok = -1;

	/* 1. symmetric rounding: 80 % 128 + 20 % 126 -> 0; then 80 % 127 + 20 % 126 -> -1; mean of the two: no change */
	feed(1, 120, 128, 126, 128); printf("ROUND_A tu=%d hw=%d\n", awb_last_tu, hw_writes);
	feed(1, 120, 127, 126, 128); printf("ROUND_B tu=%d hw=%d b=%d\n", awb_last_tu, hw_writes, ex_b);
	feed(AWB_AVG - 2, 120, 128, 128, 128);	/* completes that first decision: mean 0, no change */
	/* 2. -2 twice: one unit step */
	feed(AWB_AVG, 120, 126, 126, 128); printf("DAMP hw=%d b=%d\n", hw_writes, ex_b);
	/* 3. the AWB_HOLD samples after a change are not acted on, whatever they read */
	/* AU-25 (2026-12-04): the hold returns before the sampling loop: the frame is not read (u/v stay those of step 2) */
	feed(AWB_HOLD, 120, 148, 148, 108); printf("HOLD hw=%d b=%d r=%d tu=%d tv=%d\n", hw_writes, ex_b, ex_r, awb_last_tu, awb_last_tv);
	/* 4. three good decisions (6 samples) -> settled, saved, no write */
	hw_writes = 0; feed(AWB_SETTLE * AWB_AVG, 120, 129, 129, 127); printf("SETTLED saves=%d hw=%d\n", state_saves, hw_writes);
	/* 5. +-3 noise keeps the lock */
	for (i = 0; i < 2 * AWB_AVG; i++) { int u = (i % 2) ? 131 : 125, v = (i % 2) ? 125 : 131; feed(1, 120, u, u, v); }
	printf("LOCKED hw=%d b=%d\n", hw_writes, ex_b);
	/* 6. a mean error of 4 wakes the loop: half step */
	feed(AWB_AVG, 120, 132, 132, 128); printf("WAKE hw=%d b=%d\n", hw_writes, ex_b);
	/* 7. luma jump > 25: that sample is skipped */
	feed(AWB_HOLD, 120, 128, 128, 128); feed(AWB_SETTLE * AWB_AVG, 120, 128, 128, 128); hw_writes = 0;
	feed(1, 155, 140, 140, 128); printf("LUMA_FREEZE hw=%d\n", hw_writes);
	/* 8. an ISP that shows a gain change 3 samples later (the .11): converges without one overshoot */
	ex_r = 390; ex_b = 650;
	for (i = 0; i < 8; i++) { hb[i] = ex_b; hr[i] = ex_r; }
	for (i = 0; i < 200; i++) {
		int bs = hb[(hn + 8 - 3) % 8], rs = hr[(hn + 8 - 3) % 8];
		int tu = (int)(0.33 * (bs - 600)), tv = (int)(0.33 * (rs - 350));
		fill(120, 128 + tu, 128 + tu, 128 + tv); post_awb_sample(frame + W * H, 0);
		hb[hn % 8] = ex_b; hr[hn % 8] = ex_r; hn++;
		if (tu && last && (tu > 0) != (last > 0)) flips++;
		if (tu) last = tu;
		if (ok < 0 && tu >= -2 && tu <= 2 && tv >= -2 && tv <= 2) ok = i;
	}
	printf("PLANT flips=%d converged=%d\n", flips, ok >= 0 && ok < 160);
	return 0;
}
"""
        with tempfile.TemporaryDirectory() as t:
            Path(t, 'awb.c').write_text(harness)
            subprocess.run(['gcc', '-Wall', '-Wextra', '-Wno-unused-variable', '-Wno-unused-parameter', '-o', str(Path(t, 'awb')), str(Path(t, 'awb.c'))], check=True)
            out = subprocess.run([str(Path(t, 'awb'))], capture_output=True, text=True, check=True).stdout
        self.assertIn('ROUND_A tu=0 hw=0', out)
        self.assertIn('ROUND_B tu=-1 hw=0 b=556', out)
        self.assertIn('DAMP hw=1 b=557', out)
        self.assertIn('HOLD hw=1 b=557 r=256 tu=-2 tv=0', out)
        self.assertIn('SETTLED saves=1 hw=0', out)
        self.assertIn('LOCKED hw=0 b=557', out)
        self.assertIn('WAKE hw=1 b=551', out)
        self.assertIn('LUMA_FREEZE hw=0', out)
        self.assertIn('PLANT flips=0 converged=1', out)


class IspAwbHysteresis(unittest.TestCase):
    """AWB-04 (2026-11-14): the ISP's colour-temperature hysteresis raised to RTSP_ISP_AWB_STABLE (default 60)."""

    def test_raised_at_start_and_rechecked(self):
        src = (SRC / 'rtsp_isp.c').read_text(encoding="utf-8")
        self.assertIn('#define ISP_GET_AWB _IOR(\'I\', 86, int)', src)
        self.assertIn('#define ISP_SET_AWB _IOW(\'I\', 85, int)', src)
        self.assertIn('static int awb_stable_want = 60;', src)
        self.assertIn('getenv("RTSP_ISP_AWB_STABLE")', src)
        fn = src[src.index('static void awb_attr_apply(void)'):src.index('static void awb_state_load(void)')]
        self.assertIn('a.stable >= awb_stable_want) return;', fn)	# never lowers what the tuning file asks
        init = src[src.index('awb_hw = 1;\n'):][:1500]
        self.assertIn('awb_attr_apply();', init)
        # AWB-05: manual white balance steered by our loop, RTSP_AWB_MANUAL=0 keeps the automatic mode
        self.assertIn('getenv("RTSP_AWB_MANUAL")', init)
        self.assertIn('if (awb_manual && !mwb_r) { if (++awb_warm >= AWB_MANUAL_AFTER) awb_manual_start(); }', src)
        st = src[src.index('static void awb_manual_start(void)'):][:600]
        self.assertIn('awb_manual_on() == 0', st)
        self.assertIn('#define AWB_MANUAL_AFTER 20', src)
        self.assertIn('#define ISP_SET_MWB _IOW(\'I\', 99, int)', src)
        self.assertIn('#define ISP_SET_WB_TYPE _IOW(\'I\', 83, int)', src)
        self.assertIn('#define ISP_GET_AWB_STAT _IOR(\'I\', 89, int)', src)
        hw = src[src.index('static int awb_hw_set(void)'):src.index('/* AWB-04 (2026-11-14)')]
        self.assertIn('mwb_r * ex_r / 256', hw)
        self.assertIn('ISP_SET_MWB', hw)
        self.assertIn('ISP_SET_AWB_EX', hw)	# the automatic mode keeps the extra gains
        self.assertLess(src.index('static int awb_hw_set(void)'), src.index('static void awb_attr_apply(void)'))
        ap = src[src.index('static void awb_attr_apply(void)'):src.index('static void awb_state_load(void)')]
        self.assertIn('ISP_GET_WB_TYPE', ap)	# re-asserted after a tuning reload
        self.assertIn('if (++chk >= 20) { chk = 0; awb_attr_apply(); }', src)
        # the structure is the driver's: 16 + 3 + 6 * 10 + 3 + 10 shorts
        self.assertEqual(16 + 3 + 6 * 10 + 3 + 10, 92)

    def test_fe_hw_init_after_reqbufs(self):
        src = (ROOT / 'src/tc100rtsp/tc100_rtsp.c').read_text(encoding="utf-8")
        fe_setup_body = src[src.index('static int fe_setup(void)'):src.index('static uint32_t jpeg_run(')]
        self.assertNotIn('fe_hw_init', fe_setup_body)
        req_pos = src.index('if (reqbufs_retry(fd, &rq) < 0)')	# CMA-FRAG: REQBUFS with retries
        hw_pos = src.index('if (free_enc) fe_hw_init(&fe_env);')
        self.assertLess(req_pos, hw_pos)
        self.assertLess(hw_pos, src.index('S[0].enc = p_open('))

    def test_awb06_07_08_bounds_and_g_norm(self):
        src = (SRC / 'rtsp_isp.c').read_text(encoding="utf-8")
        # AWB-06: ceiling as in 3.5.0 by default (our cameras need it), mirrored floor; RTSP_AWB_MAX=340 for green scenes
        self.assertIn('static int awb_max = 1536,', src)
        self.assertIn('int lo = awb_max > 256 ? 65536 / awb_max : 256;', src)
        # AWB-07: manual-mode ratio bounds 1.0..1.75 (256..448), opt-in RTSP_AWB_RATIO=1
        self.assertIn('awb_ratio_on = 0,', src)
        self.assertIn("awb_ratio_on = ar && ar[0] == '1';", src)
        self.assertIn('#define AWB_RATIO_MIN 256', src)
        self.assertIn('#define AWB_RATIO_MAX 448', src)
        self.assertIn('getenv("RTSP_AWB_RATIO")', src)
        self.assertIn('AWB_RATIO_MIN * mwb_g / mwb_r', src)
        # AWB-08: normalise manual base G > 280 down to 262
        self.assertIn('if (awb_ratio_on && mwb_g > 280) { mwb_r = mwb_r * 262 / mwb_g; mwb_b = mwb_b * 262 / mwb_g; mwb_g = 262; }', src)

    def test_awb05_saved_manual_gains(self):
        src = (SRC / 'rtsp_isp.c').read_text(encoding="utf-8")
        tc = (SRC / 'tc100_rtsp.c').read_text(encoding="utf-8")
        self.assertIn('#define AWB_STATE_MAX_AGE (6 * 3600)', src)
        self.assertIn('if (awb_manual && !mwb_r && awb_loaded_mr)', src)
        fn_load = src[src.index('static const char *awb_next_tok'):src.index('static void awb_hw_init(void)')]
        atoi_fn = tc[tc.index('int atoi_(const char *s)'):tc.index('void sscanf_4')]
        harness = """
#include <stdio.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
static int awb_state_on = 1, awb_max = 1536, ex_r = 256, ex_b = 256;
static int awb_saved_r = 256, awb_saved_b = 256, bw_want = 0, awb_paused = 0;
static int awb_night_on = 1;
#define AWB_DAY_EX_MAX 900
static int awb_manual = 1, mwb_r, mwb_g, mwb_b;
static int awb_loaded_mr, awb_loaded_mg, awb_loaded_mb, awb_saved_mwb, awb_saved_bw = -1;
#define AWB_STATE_MAX_AGE (6 * 3600)
#define LOG(...) do {} while (0)
static char fake_path[256];
static int wfile(const char *p, const void *d, size_t n) { (void)p; FILE *f = fopen(fake_path, "w"); if (!f) return -1; fwrite(d, 1, n, f); fclose(f); return 0; }
static FILE *fopen_wrap(const char *p, const char *m) { (void)p; return fopen(fake_path, m); }
#define fopen fopen_wrap
""" + atoi_fn + fn_load + """
#undef fopen
static void rst(void) { ex_r = ex_b = awb_saved_r = awb_saved_b = 256; awb_loaded_mr = awb_loaded_mg = awb_loaded_mb = 0; }
int main(int argc, char **argv) {
    snprintf(fake_path, sizeof fake_path, "%s", argv[1]);
    time_t now = time(NULL);
    FILE *f = fopen(fake_path, "w");
    fprintf(f, "280 310 350 264 420 0 %lld\\n", (long long)(now - 60));
    fclose(f);
    awb_state_load();
    printf("RECENT mr=%d mg=%d mb=%d ex=%d/%d\\n", awb_loaded_mr, awb_loaded_mg, awb_loaded_mb, ex_r, ex_b);

    f = fopen(fake_path, "w");
    fprintf(f, "280 310 350 264 420 1 %lld\\n", (long long)(now - 60));
    fclose(f);
    rst();
    awb_state_load();
    printf("NIGHT_MISMATCH mr=%d ex=%d/%d\\n", awb_loaded_mr, ex_r, ex_b);

    f = fopen(fake_path, "w");
    fprintf(f, "280 310 350 264 420 0 %lld\\n", (long long)(now - 7 * 3600));
    fclose(f);
    awb_state_load();
    printf("STALE mr=%d ex=%d/%d\\n", awb_loaded_mr, ex_r, ex_b);

    f = fopen(fake_path, "w");
    fprintf(f, "275 305\\n");
    fclose(f);
    awb_state_load();
    printf("LEGACY mr=%d ex=%d/%d\\n", awb_loaded_mr, ex_r, ex_b);

    /* AWB-NIGHT: the polluted state of the .24 (bex 1228, saved in day mode by 3.0.1) is not loaded; 900 is */
    f = fopen(fake_path, "w");
    fprintf(f, "375 1228 350 264 420 0 %lld\\n", (long long)(now - 60));
    fclose(f);
    rst(); awb_state_load();
    printf("POLLUTED mr=%d ex=%d/%d\\n", awb_loaded_mr, ex_r, ex_b);
    f = fopen(fake_path, "w");
    fprintf(f, "375 900 350 264 420 0 %lld\\n", (long long)(now - 60));
    fclose(f);
    rst(); awb_state_load();
    printf("EDGE_OK mr=%d mg=%d mb=%d ex=%d/%d\\n", awb_loaded_mr, awb_loaded_mg, awb_loaded_mb, ex_r, ex_b);
    unlink(fake_path);
    /* the save is refused at night and while paused, and written by day */
    rst(); ex_r = 300; ex_b = 400; mwb_r = 350; mwb_g = 264; mwb_b = 420; bw_want = 1;
    awb_state_save();
    printf("SAVE_NIGHT exists=%d\\n", access(fake_path, F_OK) == 0);
    bw_want = 0; awb_paused = 1;
    awb_state_save();
    printf("SAVE_PAUSED exists=%d\\n", access(fake_path, F_OK) == 0);
    awb_paused = 0;
    awb_state_save();
    printf("SAVE_DAY exists=%d\\n", access(fake_path, F_OK) == 0);
    return 0;
}
"""
        with tempfile.TemporaryDirectory() as t:
            cfile = Path(t, 'awb_state.c')
            binf = Path(t, 'awb_state')
            statef = Path(t, 'awb.state')
            cfile.write_text(harness)
            subprocess.run(['gcc', '-Wall', '-Wextra', '-o', str(binf), str(cfile)], check=True)
            out = subprocess.run([str(binf), str(statef)], capture_output=True, text=True, check=True).stdout
        self.assertIn('RECENT mr=350 mg=264 mb=420 ex=280/310', out)
        self.assertIn('NIGHT_MISMATCH mr=0 ex=256/256', out)	# a state saved at night is never loaded
        self.assertIn('POLLUTED mr=0 ex=256/256', out)
        self.assertIn('EDGE_OK mr=350 mg=264 mb=420 ex=375/900', out)
        self.assertIn('SAVE_NIGHT exists=0', out)
        self.assertIn('SAVE_PAUSED exists=0', out)
        self.assertIn('SAVE_DAY exists=1', out)
        self.assertIn('STALE mr=0 ex=280/310', out)
        self.assertIn('LEGACY mr=0 ex=275/305', out)

    def test_awb_night_pause_and_day_resume(self):
        # AWB-NIGHT: the loop hands white balance back to the ISP at night and takes the day gains again at dawn
        src = (SRC / 'rtsp_isp.c').read_text(encoding="utf-8")
        seg = src[src.index('struct isp_awb_ctrl'):src.index('static void awb_manual_start(void)')]
        self.assertIn('if (awb_night_on && !awb_paused) awb_night_pause();', src)
        self.assertIn('if (awb_hw == 1 && awb_paused) awb_day_resume();', src)
        self.assertIn('getenv("RTSP_AWB_NIGHT")', src)
        harness = r"""
#include <stdio.h>
#include <string.h>
#include <errno.h>
#include <unistd.h>
#include <sys/ioctl.h>
#define LOG(...) do { printf("LOG "); printf(__VA_ARGS__); } while (0)
#define CONF "/nonexistent/"
#include <time.h>
static int fake_type = 0, last_mwb_b, ioctls_type, ioctls_ex, ioctls_mwb;
static int bw_want, p_awb, p_du, p_dv;
static time_t fake_now = 5000;
static time_t mono_t(void) { return fake_now; }
static int fake_ioctl(int, unsigned long, void *);
#define ioctl fake_ioctl
""" + seg + r"""
static int fake_ioctl(int fd, unsigned long c, void *a)
{
	(void)fd;
	if (c == ISP_SET_WB_TYPE) { fake_type = *(unsigned short *)a; ioctls_type++; }
	else if (c == ISP_SET_MWB) { last_mwb_b = ((struct isp_mwb *)a)->b; ioctls_mwb++; }
	else if (c == ISP_SET_AWB_EX) ioctls_ex++;
	return 0;
}
int main(void)
{
	awb_fd = 3; awb_manual = 1; mwb_r = 300; mwb_g = 264; mwb_b = 400; ex_r = 300; ex_b = 500;
	awb_night_pause();
	printf("PAUSE paused=%d type=%d ex=%d/%d day=%d/%d ex_writes=%d\n", awb_paused, fake_type, ex_r, ex_b, awb_day_r, awb_day_b, ioctls_ex);
	ex_r = 999; ex_b = 1500;	/* a second call (the re-init of a parameter set switch reloads the saved gains): the day gains stay */
	awb_night_pause();
	printf("PAUSE2 type_calls=%d day=%d/%d ex=%d/%d\n", ioctls_type, awb_day_r, awb_day_b, ex_r, ex_b);
	awb_day_resume();
	printf("RESUME paused=%d type=%d ex=%d/%d mwb_b=%d\n", awb_paused, fake_type, ex_r, ex_b, last_mwb_b);
	/* a start at night (no manual mode yet, base unknown): the day gains from the saved state wait for the morning */
	awb_paused = 1; awb_day_r = 280; awb_day_b = 310; ex_r = ex_b = 256; mwb_r = 0; awb_manual = 1;
	awb_day_resume();
	printf("RESUME_NOMWB ex=%d/%d warm=%d manual=%d\n", ex_r, ex_b, awb_warm, awb_manual);
	/* AWB-SHORTDAY: a 4-minute day at night (a lamp) does not replace the day gains; a real day (16 min) does */
	fake_now += 240; ex_r = 330; ex_b = 640;
	awb_night_pause();
	printf("SHORT day=%d/%d paused=%d\n", awb_day_r, awb_day_b, awb_paused);
	awb_day_resume(); fake_now += 960; ex_r = 330; ex_b = 640;
	awb_night_pause();
	printf("LONG day=%d/%d\n", awb_day_r, awb_day_b);
	awb_short_day_s = 0; awb_day_resume(); fake_now += 10; ex_r = 270; ex_b = 300;
	awb_night_pause();
	printf("OFF day=%d/%d\n", awb_day_r, awb_day_b);
	return 0;
}
"""
        with tempfile.TemporaryDirectory() as t:
            Path(t, 'n.c').write_text(harness)
            subprocess.run(['gcc', '-Wall', '-Wextra', '-Wno-unused-variable', '-Wno-unused-parameter', '-Wno-unused-function', '-o', str(Path(t, 'n')), str(Path(t, 'n.c'))], check=True)
            out = subprocess.run([str(Path(t, 'n'))], capture_output=True, text=True, check=True).stdout
        self.assertIn('PAUSE paused=1 type=1 ex=256/256 day=300/500 ex_writes=1', out)
        self.assertIn('LOG AWB-05 paused (night), ISP auto', out)
        self.assertIn('PAUSE2 type_calls=2 day=300/500 ex=256/256', out)
        self.assertIn('RESUME paused=0 type=0 ex=300/500 mwb_b=781', out)	# 400 * 500 / 256
        self.assertIn('LOG AWB-05 resumed from saved day gains r 300 g 264 b 400', out)
        self.assertIn('RESUME_NOMWB ex=280/310 warm=0 manual=1', out)
        self.assertIn('SHORT day=280/310 paused=1', out)
        self.assertIn('LOG AWB-05: day of 240s after a night, its gains (rex 330 bex 640) are not kept', out)
        self.assertIn('LONG day=330/640', out)
        self.assertIn('OFF day=270/300', out)	# RTSP_AWB_SHORT_DAY=0: the 3.2.2 behaviour
        self.assertIn('getenv("RTSP_AWB_SHORT_DAY")', src)

    def _nightstyle_harness(self):
        src = (SRC / 'rtsp_isp.c').read_text(encoding="utf-8")
        tc = (SRC / 'tc100_rtsp.c').read_text(encoding="utf-8")
        seg = src[src.index('struct isp_awb_ctrl'):src.index('/* The sensor runs at 25 fps')]
        atoi_fn = tc[tc.index('int atoi_(const char *s)'):tc.index('void sscanf_4')]
        self.assertIn('static int first = 1;', seg)
        self.assertIn('if (awb_hw == 1 && awb_paused) awb_day_resume();', src)
        self.assertIn('isp_bases_reset', src)
        return r"""
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
#include <time.h>
#include <unistd.h>
#include <sys/ioctl.h>
#define LOG(...) do { printf("LOG "); printf(__VA_ARGS__); } while (0)
#define CONF "/nonexistent/"
#define O_RDWR 2
static int bw_want, p_awb, p_du, p_dv, fake_type = 1, type0_at_night, last_type_set = -1;
static char sfile[256];
static time_t fake_mono = 100000;
static time_t mono_t(void) { return fake_mono; }
static void post_luts(void) {}
static int wfile(const char *p, const void *d, size_t n) { (void)p; FILE *f = fopen(sfile, "w"); fwrite(d, 1, n, f); fclose(f); return 0; }
static FILE *fopen_w(const char *p, const char *m) { (void)p; return fopen(sfile, m); }
static int fake_open(const char *p, int f) { (void)p; (void)f; return 3; }
static int fake_close(int fd) { (void)fd; return 0; }
static int fake_ioctl(int, unsigned long, void *);
#define fopen fopen_w
#define open fake_open
#define close fake_close
#define ioctl fake_ioctl
""" + atoi_fn + seg + r"""
#undef fopen
static int fake_ioctl(int fd, unsigned long c, void *a)
{
	(void)fd;
	if (c == ISP_GET_AWB_EX) { memset(a, 0, sizeof(struct isp_awb_ex)); return 0; }
	if (c == ISP_GET_WB_TYPE) { *(unsigned short *)a = (unsigned short)fake_type; return 0; }
	if (c == ISP_SET_WB_TYPE) { fake_type = *(unsigned short *)a; last_type_set = fake_type; if (!fake_type && bw_want) type0_at_night++; return 0; }
	if (c == ISP_GET_AWB_STAT) { struct isp_wb_stat *st = a; st->r = 300; st->g = 264; st->b = 400; return 0; }
	if (c == ISP_GET_AWB) return -1;
	return 0;
}
/* one post_awb_sample step as the loop does it (the checks are asserted on the source text) */
static void sample(int bw)
{
	if (awb_hw < 0) awb_hw_init();
	if (awb_hw == 1 && bw) { if (awb_night_on && !awb_paused) awb_night_pause(); return; }
	if (awb_hw == 1 && awb_paused) awb_day_resume();
	if (awb_hw == 1 && awb_manual && !mwb_r) { if (++awb_warm >= AWB_MANUAL_AFTER) awb_manual_start(); }
	{ static int chk; if (++chk >= 1) { chk = 0; awb_attr_apply(); } }
}
/* isp_bases_reset: the parameter set switch closes the ISP and the next sample runs awb_hw_init again */
static void bases_reset(void) { awb_fd = -1; awb_hw = -1; }
static void write_state(const char *txt) { FILE *f = fopen(sfile, "w"); fputs(txt, f); fclose(f); }
"""

    def test_awb_night_with_nightstyle_reinit(self):
        # NIGHTSTYLE=1 (the default): style_switch -> isp_bases_reset -> awb_hw_init at every day / night switch
        harness = self._nightstyle_harness() + r"""
int main(int argc, char **argv)
{
	time_t now = time(NULL);
	char buf[96];
	snprintf(sfile, sizeof sfile, "%s", argv[1]);
	/* a day running in manual mode at rex 300 bex 500 */
	snprintf(buf, sizeof buf, "300 500 350 264 420 0 %lld\n", (long long)(now - 60)); write_state(buf);
	sample(0);					/* first init at day: manual mode from the saved gains */
	printf("DAY manual=%d type=%d mwb=%d ex=%d/%d\n", awb_manual, fake_type, mwb_r, ex_r, ex_b);
	/* evening: style_switch(1) -> reset -> init at night -> attr_apply must not go manual */
	bw_want = 1; bases_reset(); sample(1); sample(1); sample(1);
	printf("NIGHT paused=%d type=%d type0_at_night=%d ex=%d/%d day=%d/%d\n", awb_paused, fake_type, type0_at_night, ex_r, ex_b, awb_day_r, awb_day_b);
	unlink(sfile);
	awb_state_save();
	printf("NIGHT_SAVE exists=%d\n", access(sfile, F_OK) == 0);
	/* morning: style_switch(0) -> reset -> init -> resume with the kept day gains */
	bw_want = 0; bases_reset(); sample(0);
	printf("MORNING paused=%d type=%d ex=%d/%d\n", awb_paused, fake_type, ex_r, ex_b);
	return 0;
}
"""
        out = self._run_harness(harness)
        self.assertIn('DAY manual=1 type=0 mwb=350 ex=300/500', out)
        self.assertIn('NIGHT paused=1 type=1 type0_at_night=0 ex=256/256 day=300/500', out)
        self.assertIn('NIGHT_SAVE exists=0', out)
        self.assertIn('MORNING paused=0 type=0 ex=300/500', out)
        self.assertIn('LOG AWB-05 paused (night), ISP auto', out)
        self.assertIn('LOG AWB-05 resumed from saved day gains r 350 g 264 b 420 (rex 300 bex 500)', out)

    def test_awb_start_at_night_with_recent_day_mwb(self):
        harness = self._nightstyle_harness() + r"""
int main(int argc, char **argv)
{
	time_t now = time(NULL);
	char buf[96];
	snprintf(sfile, sizeof sfile, "%s", argv[1]);
	snprintf(buf, sizeof buf, "300 500 350 264 420 0 %lld\n", (long long)(now - 60)); write_state(buf);
	if (argc > 2) awb_night_on = 0;
	bw_want = 1; fake_type = 1;
	if (argc > 2) setenv("RTSP_AWB_NIGHT", "0", 1);
	sample(1); sample(1); sample(1);
	printf("START_NIGHT paused=%d type=%d type0_at_night=%d mwb=%d ex=%d/%d\n", awb_paused, fake_type, type0_at_night, mwb_r, ex_r, ex_b);
	bw_want = 0; bases_reset(); sample(0);
	printf("START_MORNING paused=%d type=%d ex=%d/%d\n", awb_paused, fake_type, ex_r, ex_b);
	/* a dusk gain above the day limit does not come back at dawn */
	fake_mono += 3600;	/* a whole day (AWB-SHORTDAY keeps the gains of a day shorter than 15 min out) */
	awb_paused = 0; ex_r = 1536; ex_b = 1500; awb_night_pause();
	printf("CLAMP day=%d/%d\n", awb_day_r, awb_day_b);
	return 0;
}
"""
        out = self._run_harness(harness)
        self.assertIn('START_NIGHT paused=1 type=1 type0_at_night=0 mwb=350 ex=256/256', out)
        self.assertIn('START_MORNING paused=0 type=0 ex=300/500', out)
        self.assertIn('CLAMP day=900/900', out)
        # RTSP_AWB_NIGHT=0: the 3.0.1 load (an MWB of the other mode is not used) and no pause
        out = self._run_harness(harness, 'off')
        self.assertIn('START_NIGHT paused=0 type=1 type0_at_night=0 mwb=0 ex=300/500', out)

    def _run_harness(self, harness, extra=None):
        with tempfile.TemporaryDirectory() as t:
            Path(t, 'n.c').write_text(harness)
            subprocess.run(['gcc', '-Wall', '-Wextra', '-Wno-unused-variable', '-Wno-unused-parameter', '-Wno-unused-function', '-o', str(Path(t, 'n')), str(Path(t, 'n.c'))], check=True)
            args = [str(Path(t, 'n')), str(Path(t, 'awb.state'))] + ([extra] if extra else [])
            return subprocess.run(args, capture_output=True, text=True, check=True).stdout


class HueKept(unittest.TestCase):
    """B4 (audit 2026-11-24): the user's HUE survives the black-and-white switches and the ISP re-init, and the CPU hue
    table never runs on top of an ISP hue (the up to 0.5 s between a config reload and tune_hw_apply)."""

    HARNESS = r"""
#include <errno.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#define LOG(...) do { printf("LOG "); printf(__VA_ARGS__); } while (0)
#define O_RDWR 2
#define CONF "@CONF@"
static int sharp_base, sharp_now, nr_base, nr_now, nr_asked, ae_base, exp_now_pct, hz_now, awb_fd = -1, awb_hw;
static int mask_n, mask_rc, mask_hw, osd_hw;
static unsigned int exp_now, ae0[51];
static char status[512];
static int step_hz(unsigned int s) { (void)s; return 0; }
static void wfile(const char *n, const void *d, size_t l) { (void)n; memcpy(status, d, l); status[l] = 0; }
static int isp_refuse_hue, isp_b0 = 999, isp_sets;
static int fake_open(const char *p, int f) { (void)p; (void)f; return 3; }
static int fake_close(int fd) { (void)fd; return 0; }
static int fake_ioctl(int, unsigned long, void *);
#define open fake_open
#define close fake_close
#define ioctl fake_ioctl
@A@
@B@
@C@
@D@
static int fake_ioctl(int fd, unsigned long c, void *a)
{
	(void)fd;
	if (c == ISP_GET_YUV_EFFECT) { struct isp_effect *e = a; memset(e, 0, sizeof *e); e->y_a = 128; e->uv_a = 128; return 0; }
	if (c == ISP_SET_YUV_EFFECT) return 0;
	if (c == ISP_GET_HUE) { struct isp_hue *h = a; memset(h, 0, sizeof *h); for (int i = 0; i < 65; i++) h->man.a[i] = 127; return 0; }
	if (c == ISP_SET_HUE) { if (isp_refuse_hue) return -1; isp_b0 = ((struct isp_hue *)a)->man.b[0]; isp_sets++; return 0; }
	return -1;
}
static void put(const char *f, const char *t) { char p[512]; snprintf(p, sizeof p, CONF "%s", f); FILE *o = fopen(p, "w"); fputs(t, o); fclose(o); }
static void show(const char *what) { printf("%s cpu=%d isp=%d hw=%d\n", what, p_hue, isp_b0, hue_hw); }
int main(void)
{
	int day_b0;

	put("boot.conf", "ISP_TUNE=1\n"); put("isp_tune.conf", "HUE=20\n");
	post_apply(); show("START");			/* before the ISP was asked: the table */
	tune_hw_apply(); show("APPLY"); day_b0 = isp_b0;	/* the ISP takes it: no table */
	bw_want = 1; tune_dirty = 1; tune_hw_apply(); show("NIGHT");	/* dusk: black and white */
	bw_want = 0; tune_dirty = 1; tune_hw_apply(); show("DAY");	/* dawn */
	isp_bases_reset(); show("RESET"); tune_hw_apply(); show("REINIT");	/* night parameter set switch: bases read again */
	ispx_status(); printf("STATUS_ISP %s", strstr(status, "HUE="));
	printf("SAME %d\n", isp_b0 == day_b0 && day_b0 != 0);
	put("isp_tune.conf", "HUE=-10\n"); post_apply(); show("RELOAD");	/* the window before tune_hw_apply */
	tune_hw_apply(); show("RELOAD_APPLIED"); printf("OPPOSITE %d\n", (isp_b0 > 0) != (day_b0 > 0) && isp_b0 != 0);
	isp_refuse_hue = 1; isp_bases_reset(); tune_hw_apply(); show("REFUSED");	/* an ISP without the hue: the table */
	bw_want = 1; tune_hw_apply(); bw_want = 0; tune_hw_apply(); show("REFUSED_DAY");
	ispx_status(); printf("STATUS_CPU %s", strstr(status, "HUE="));
	put("boot.conf", "ISP_TUNE=0\n"); post_apply(); show("TUNE_OFF");
	return 0;
}
"""

    def test_hue_kept_across_switches_and_reinit(self):
        src = (SRC / 'rtsp_isp.c').read_text(encoding="utf-8")
        tc = (SRC / 'tc100_rtsp.c').read_text(encoding="utf-8")
        a = (tc[tc.index('int atoi_(const char *s)'):tc.index('static void *ld(')]
             + src[src.index('static unsigned char ylut[256]'):src.index('/* hue: rotate (U,V)')])
        b = src[src.index('struct isp_effect {'):src.index('/* ---- more of the picture work in the ISP')]
        c = c_function(src, 'static void isp_bases_reset(void)')
        d = c_function(src, 'static void ispx_status(void)')
        with tempfile.TemporaryDirectory() as t:
            h = self.HARNESS.replace('@CONF@', t.replace('\\', '/') + '/')
            h = h.replace('@A@', a).replace('@B@', b).replace('@C@', c).replace('@D@', d)
            Path(t, 'h.c').write_text(h)
            subprocess.run(['gcc', '-Wall', '-Wextra', '-Wno-unused-variable', '-Wno-unused-parameter', '-Wno-unused-function',
                            '-o', str(Path(t, 'h')), str(Path(t, 'h.c'))], check=True)
            out = subprocess.run([str(Path(t, 'h'))], capture_output=True, text=True, check=True).stdout
        cpu = dict(re.findall(r'^(\w+) cpu=(-?\d+)', out, re.M))
        hw = dict(re.findall(r'^(\w+) cpu=-?\d+ isp=-?\d+ hw=(-?\d+)', out, re.M))
        self.assertEqual(cpu['START'], '20', out)            # first frames: the table, the ISP was not asked yet
        self.assertEqual(cpu['APPLY'], '0', out)
        self.assertEqual((hw['APPLY'], hw['REINIT'], hw['REFUSED']), ('1', '1', '0'), out)
        for k in ('NIGHT', 'DAY', 'RESET', 'REINIT', 'RELOAD', 'RELOAD_APPLIED'):
            self.assertEqual(cpu[k], '0', k + ': no CPU table while the ISP has the hue\n' + out)
        self.assertIn('SAME 1', out)                           # the ISP still gets HUE=20 after night, day and re-init
        self.assertIn('STATUS_ISP HUE=20\n', out)
        self.assertIn('OPPOSITE 1', out)                       # HUE=-10 reaches the ISP at the next apply
        self.assertEqual(cpu['REFUSED'], '-10', out)           # ISP without the hue: the table, kept across switches
        self.assertEqual(cpu['REFUSED_DAY'], '-10', out)
        self.assertIn('STATUS_CPU HUE=-10\n', out)
        self.assertEqual(cpu['TUNE_OFF'], '0', out)
        self.assertIn('LOG image tuning: the ISP refused the hue: table', out)


class FillMemset(unittest.TestCase):
    """W1 (audit 2026-11-24): fill() (privacy mode, CPU masks, the CPU clock box) paints the chroma rows with one memset
    each; the bytes and the dirty rows are those of the old two-bytes-per-turn loop, on random rectangles with odd,
    negative and out-of-picture coordinates and any luma value (the chroma is 128 whatever col is)."""

    OLD = r"""
static void fill_old(unsigned char *y, int w, int h, int x1, int y1, int x2, int y2, int col)
{
	int x, yy;

	x1 &= ~1; y1 &= ~1; x2 &= ~1; y2 &= ~1;
	x1 = x1 < 0 ? 0 : x1; y1 = y1 < 0 ? 0 : y1; x2 = x2 > w ? w : x2; y2 = y2 > h ? h : y2;
	if (y2 > y1 && x2 > x1) { if (y1 < dirty_y0) dirty_y0 = y1; if (y2 > dirty_y1) dirty_y1 = y2; }
	for (yy = y1; yy < y2; yy++) memset(y + yy * w + x1, col, x2 > x1 ? x2 - x1 : 0);
	for (yy = y1 / 2; yy < y2 / 2; yy++) { unsigned char *r = y + w * h + yy * w; for (x = x1; x < x2; x += 2) { r[x] = 128; r[x + 1] = 128; } }
}
"""
    MAIN = r"""
static unsigned rnd_s = 12345;
static int rnd(int n) { rnd_s = rnd_s * 1103515245u + 12345u; return (int)((rnd_s >> 8) % (unsigned)n); }
int main(void)
{
	static const int ws[] = { 1920, 1280, 640, 64, 2, 18 }, hs[] = { 1080, 720, 360, 37, 3, 1 };
	static unsigned char a[1920 * 1080 * 3 / 2 + 64], b[sizeof a];
	int bad = 0, n = 0, painted = 0;

	for (int k = 0; k < 6; k++) {
		int w = ws[k], h = hs[k], len = w * h * 3 / 2 + 64;

		for (int i = 0; i < len; i++) a[i] = b[i] = (unsigned char)rnd(256);
		for (int t = 0; t < (k < 3 ? 60 : 4000); t++) {
			int x1 = rnd(w + 40) - 20, y1 = rnd(h + 40) - 20, x2 = rnd(w + 40) - 20, y2 = rnd(h + 40) - 20;
			int col = t % 4 == 0 ? 16 : t % 4 == 1 ? 235 : t % 4 == 2 ? 128 : rnd(256), d0, d1;

			if (t % 5 == 0) { x1 = -rnd(30); x2 = w + rnd(30); }	/* the whole width, clamped */
			if (t % 7 == 0) { x1 = 0; y1 = 0; x2 = w; y2 = h; }	/* priv_black */
			dirty_y0 = 1 << 30; dirty_y1 = 0; fill_old(a, w, h, x1, y1, x2, y2, col); d0 = dirty_y0; d1 = dirty_y1;
			dirty_y0 = 1 << 30; dirty_y1 = 0; fill(b, w, h, x1, y1, x2, y2, col);
			if (memcmp(a, b, (size_t)len) || d0 != dirty_y0 || d1 != dirty_y1) {
				if (bad++ < 5) printf("DIFF w %d h %d (%d,%d)-(%d,%d) col %d\n", w, h, x1, y1, x2, y2, col);
			}
			painted += d1 > d0;
			n++;
		}
	}
	printf("RECTS %d PAINTED %d BAD %d\n", n, painted, bad);
	return 0;
}
"""

    def test_byte_identical_to_the_old_loop(self):
        src = (SRC / 'rtsp_isp.c').read_text(encoding="utf-8")
        fn = c_function(src, 'static void fill(unsigned char *y, int w, int h, int x1, int y1, int x2, int y2, int col)\n{')
        self.assertNotIn('r[x + 1] = 128', fn)
        self.assertIn('memset(y + w * h + yy * w + x1, 128, (size_t)(x2 - x1));', fn)
        harness = ('#include <stdio.h>\n#include <string.h>\nstatic int dirty_y0, dirty_y1;\n' + self.OLD + fn + self.MAIN)
        with tempfile.TemporaryDirectory() as t:
            Path(t, 'f.c').write_text(harness)
            subprocess.run(['gcc', '-O1', '-Wall', '-Wextra', '-o', str(Path(t, 'f')), str(Path(t, 'f.c'))], check=True)
            out = subprocess.run([str(Path(t, 'f'))], capture_output=True, text=True, check=True).stdout
        m = re.search(r'RECTS (\d+) PAINTED (\d+) BAD (\d+)', out)
        self.assertIsNotNone(m, out)
        self.assertEqual(m.group(3), '0', out)
        self.assertGreater(int(m.group(2)), int(m.group(1)) // 8, out)   # a good share really paints something

    def test_every_caller_wants_neutral_chroma(self):
        # the chroma is 128 whatever col is: privacy black (16), masks (16 / 235 / 128), the clock box (16)
        src = (SRC / 'rtsp_isp.c').read_text(encoding="utf-8")
        calls = re.findall(r'\n\t+(fill\([^;]*;)', src)
        self.assertEqual(len(calls), 3, calls)                         # priv_black, the masks, the clock box
        self.assertTrue(all(c.startswith('fill(p, w, h, ') for c in calls), calls)
        self.assertIn('fill(p, w, h, 0, 0, w, h, 16);', calls)


class EncoderZeroOnce(unittest.TestCase):
    """W3 (audit 2026-11-24): one zeroing of the free encoder's pool block per open. libakuio's akuio_alloc_pmem still
    zeroes (vendor libraries, the other pool users); akuio_alloc_pmem_nozero does not; fe_open_wh zeroes its block
    itself, so a block handed out dirty comes out clean."""

    HARNESS = r"""
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define FE_HOST_TEST
#include "freeenc.h"
int akuio_test_attach(void *, unsigned, unsigned);
unsigned long akuio_alloc_pmem(int);
unsigned long akuio_alloc_pmem_nozero(int);
void akuio_free_pmem(unsigned long);
int akuio_vaddr2paddr(unsigned long);
static int fe_run(struct fe_enc *e, uint32_t list_pa) { (void)e; (void)list_pa; return -1; }
static void t_wait(unsigned long r) { (void)r; }
int main(void)
{
	static const struct fe_env env = { NULL, akuio_alloc_pmem_nozero, akuio_free_pmem, akuio_vaddr2paddr, t_wait, NULL };
	static struct fe_enc e;
	size_t sz = 12u << 20, i, bad = 0;
	unsigned char *pool = malloc(sz);
	unsigned long a;

	memset(pool, 0xa5, sz);	/* what the previous process left in the pool */
	akuio_test_attach(pool, 0x81800000u, (unsigned)sz);
	a = akuio_alloc_pmem_nozero(4096);
	printf("NOZERO %d\n", ((unsigned char *)a)[100] == 0xa5);
	akuio_free_pmem(a);
	a = akuio_alloc_pmem(4096);
	printf("ZERO %d\n", ((unsigned char *)a)[100] == 0);
	memset((void *)a, 0xa5, 4096);
	akuio_free_pmem(a);
	if (!fe_open(&env, &e, 1, 1920, 25, 50, 1600, 20, 45)) { puts("OPEN failed"); return 1; }
	for (i = 0; i < (size_t)e.work_off + FE_WORK_SIZE; i++) {
		int head = i >= e.tables_off && i < e.tables_off + sizeof FE_TABLES_HEAD, work = i >= e.work_off;

		if (!head && !work && e.mem[i]) bad++;
	}
	for (i = e.small_off; i < e.list_off + 0x200; i++) if (e.mem[i]) bad++;
	printf("BLOCK %lu bytes, %lu not zero, tables head %d\n", (unsigned long)(e.list_off + 0x200), (unsigned long)bad,
	       !memcmp(e.mem + e.tables_off, FE_TABLES_HEAD, sizeof FE_TABLES_HEAD));
	printf("MAIN_BLOCK_MB %.1f\n", (e.list_off + 0x200) / 1e6);
	fe_close(&e);
	return 0;
}
"""

    def test_one_zeroing_per_open(self):
        with tempfile.TemporaryDirectory() as t:
            Path(t, 'z.c').write_text(self.HARNESS)
            subprocess.run(['gcc', '-O1', '-Wall', '-Wextra', '-Wno-unused-function', '-DAKUIO_SELFTEST',
                            '-I', str(ROOT / 'src/h265enc'), '-I', str(ROOT / 'src/libakuio'), '-o', str(Path(t, 'z')),
                            str(Path(t, 'z.c')), str(ROOT / 'src/libakuio/libakuio.c'), '-lpthread'], check=True)
            out = subprocess.run([str(Path(t, 'z'))], capture_output=True, text=True, check=True).stdout
        self.assertIn('NOZERO 1', out)          # the free encoder's allocation is not zeroed by libakuio...
        self.assertIn('ZERO 1', out)            # ...every other one still is
        self.assertRegex(out, r'BLOCK \d+ bytes, 0 not zero, tables head 1')   # ...and fe_open_wh zeroes it whole
        self.assertIn('MAIN_BLOCK_MB 7.4', out)

    def test_wiring(self):
        src = (SRC / 'tc100_rtsp.c').read_text(encoding="utf-8")
        fe = (ROOT / 'src/h265enc/freeenc.h').read_text(encoding="utf-8")
        ak = (ROOT / 'src/libakuio/libakuio.c').read_text(encoding="utf-8")
        setup = c_function(src, 'static int fe_setup(void)\n{')
        self.assertIn('fe_env.alloc = (unsigned long (*)(int))dlsym(RTLD_DEFAULT, "akuio_alloc_pmem_nozero");', setup)
        self.assertIn('if (!fe_env.alloc) fe_env.alloc = p_alloc;', setup)      # a vendor libakuio: as before
        self.assertEqual(src.count('dlsym(RTLD_DEFAULT, "akuio_alloc_pmem")'), 2)  # p_alloc (pictures, JPEG): zeroed
        self.assertEqual(fe.count('memset(e->mem, 0, total);'), 1)
        self.assertIn('if (zero && !nozero)', ak)
        self.assertIn('return alloc_pmem(size, 1);', c_function(ak, 'unsigned long akuio_alloc_pmem(int size)\n{'))
        self.assertIn('return alloc_pmem(size, 0);', c_function(ak, 'unsigned long akuio_alloc_pmem_nozero(int size)\n{'))


class PrivacyInTheIsp(unittest.TestCase):
    """W1-PRIVFILL (bench of 2026-11-30: privacy halved the capture rate, ~40 ms of CPU fill per 1080p picture): the
    black is one full-frame ISP mask per channel; the CPU paints only the first PRIV_CPU_FRAMES pictures after the switch,
    or every picture when the ISP is not used (RTSP_PRIVISP=0, masks refused); the picture statistics are frozen."""

    @classmethod
    def setUpClass(cls):
        cls.src = '\n'.join((SRC / f).read_text(encoding="utf-8") for f in ('rtsp_isp.c', 'rtsp_motion.c', 'rtsp_audio.c', 'tc100_rtsp.c', 'rtsp_internal.h'))

    def harness(self, main):
        s = self.src
        c = ('#include <stdio.h>\n#include <string.h>\n'
             'struct isp_mask1 { unsigned short x1, x2, y1, y2; unsigned char en, pad; };\n'
             'struct isp_masks { struct isp_mask1 m[4]; };\n'
             'static int priv_on;\n#define PRIV_CPU_FRAMES 6\nstatic int priv_isp, priv_cpu;\n#define PRIV_WIN_W 1920\n#define PRIV_WIN_H 1080\n'
             + c_function(s, 'static void priv_masks(') + c_function(s, 'int priv_cpu_paint(void)\n{')
             + 'static int priv_stats_frozen(void) { return priv_on && priv_isp; }\n' + main)
        with tempfile.TemporaryDirectory() as t:
            Path(t, 'p.c').write_text(c)
            subprocess.run(['gcc', '-Wall', '-Wextra', '-Werror', '-Wno-unused-function', '-o', str(Path(t, 'p')), str(Path(t, 'p.c'))], check=True)
            return subprocess.run([str(Path(t, 'p'))], capture_output=True, text=True, check=True).stdout

    def test_full_frame_masks(self):
        out = self.harness(r'''int main(void) { struct isp_masks mm, ms; int i;
	memset(&mm, 0xaa, sizeof mm); memset(&ms, 0xaa, sizeof ms);
	priv_masks(&mm, &ms, 1920, 1080, 640, 360);
	for (i = 0; i < 4; i++) printf("%u %u %u %u %u|%u %u %u %u %u\n", mm.m[i].x1, mm.m[i].x2, mm.m[i].y1, mm.m[i].y2, mm.m[i].en,
		ms.m[i].x1, ms.m[i].x2, ms.m[i].y1, ms.m[i].y2, ms.m[i].en);
	return 0; }''').splitlines()
        # at least the whole sensor window on both channels (output or window coordinates, DEV audit 01/12)
        self.assertEqual(out[0], '0 1920 0 1080 1|0 1920 0 1080 1')
        self.assertEqual(out[1:], ['0 0 0 0 0|0 0 0 0 0'] * 3)
        self.assertLess(1920, 2048, 'the mask coordinates are 11 bits in the ISP (patch 0006)')

    def test_full_frame_masks_at_720p(self):
        out = self.harness(r'''int main(void) { struct isp_masks mm, ms;
	priv_masks(&mm, &ms, 1280, 720, 640, 360);
	printf("%u %u|%u %u\n", mm.m[0].x2, mm.m[0].y2, ms.m[0].x2, ms.m[0].y2); return 0; }''')
        self.assertEqual(out.strip(), '1920 1080|1920 1080')

    def test_cpu_paints_only_until_the_isp_does(self):
        out = self.harness(r'''int main(void) { int i;
	priv_on = 0; priv_isp = 0; printf("off %d %d\n", priv_cpu_paint(), priv_stats_frozen());
	priv_on = 1; priv_isp = 0; for (i = 0; i < 5; i++) printf("%d", priv_cpu_paint()); printf(" cpu %d\n", priv_stats_frozen());
	priv_on = 1; priv_isp = 1; priv_cpu = PRIV_CPU_FRAMES; for (i = 0; i < 6; i++) printf("%d", priv_cpu_paint());
	printf(" isp %d\n", priv_stats_frozen());
	priv_on = 0; printf("after %d %d\n", priv_cpu_paint(), priv_stats_frozen()); return 0; }''').splitlines()
        self.assertEqual(out, ['off 0 0', '11111 cpu 0', '111111 isp 1', 'after 0 0'])
        self.assertIn('#define PRIV_CPU_FRAMES 6', self.src)

    def test_wiring(self):
        s = self.src
        # the switch (once a second) sets the ISP masks and the frames still painted, and puts the user masks back
        self.assertIn('if (p) { priv_isp = priv_isp_set(1); priv_cpu = PRIV_CPU_FRAMES; }', s)
        self.assertIn('else if (priv_isp) { priv_isp = 0; priv_isp_set(0); }', s)
        # the user masks are not sent over the privacy masks by a config reload
        apply = c_function(s, 'void ispx_apply(void)\n{')
        self.assertIn('if (priv_isp) { mask_n = n; goto masks_done; }', apply)
        # the frame loop: one decision per frame, used for both pictures; luma and white balance samples frozen
        self.assertEqual(s.count('int priv_paint = priv_cpu_paint();'), 1)
        self.assertIn('if (priv_paint) priv_black(sp, SW, SH);', s)
        self.assertIn('if (priv_paint) priv_black(cur, W, H);', s)
        self.assertNotIn('if (priv_on) priv_black(', s)
        self.assertIn('if (d_luma && !priv_stats_frozen())', s)
        self.assertIn('tn - t_awb >= 0.5 && !priv_stats_frozen()', s)
        # the switch back to the CPU fill, and the black colour
        setf = c_function(s, 'int priv_isp_set(int on)')
        self.assertIn('getenv("RTSP_PRIVISP")', setf)
        self.assertIn('mask_hw == 0', setf)
        self.assertIn('mc.y = 16; mc.u = mc.v = 128;', setf)
        # DEV audit 01/12: RTSP_ISPMASK=0 keeps the CPU fill; a half-taken set of masks is undone; a start with privacy
        # off clears the masks a previous instance may have left
        self.assertIn('getenv("RTSP_ISPMASK")', setf)
        on = setf[setf.index('if (on) {'):setf.index('if (fd >= 0) {')]
        self.assertIn('priv_isp_set(0);', on[on.index('ISP refused the full-frame masks'):])
        self.assertIn('if (priv_first) { priv_first = 0; if (!p && mask_hw != 0) priv_isp_set(0); }', s)
        # the motion detection and the sound already ignore the picture / microphone in privacy mode
        self.assertIn('if (!md_on || priv_on)', s)


if __name__ == '__main__':
    unittest.main()
