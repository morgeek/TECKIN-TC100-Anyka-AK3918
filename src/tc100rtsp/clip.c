/* clip.c: a 3-5 s MP4 of the H.264 sub stream (640x360) for the motion notifications (roadmap 3.5.0 R3, study
 * docs/linux-port/upgrade-3.5/r3-clips-failover-ota.md section 1). No decoding, no re-encoding: the access units the
 * encoder already made are cut, from the last IDR of the GOP cache (pre-roll, 0-2 s at the default GOP) and then live.
 *
 * Request: scripts/notify.sh writes /tmp/clip_request (its content: the length in seconds, 3-5, default 4) when
 * notify.conf NOTIFY_CLIP=1 and a motion alert went out. tc100_rtsp finds it (clip_scan, twice a second), removes it and
 * answers in /tmp/clips/: last.mp4 (written as .last.mp4.tmp, renamed when complete) and last.done, one line
 * "ok <bytes> <ms> <width> <height> <frames>" or "fail <reason>" (no-h264-sub, low-memory, no-keyframe, no-frames,
 * write). notify.sh claims the clip (renames it send-<pid>.mp4) before it sends it and removes it after; an unclaimed
 * last.mp4 / last.done goes here CLIP_KEEP_MS after it was made, a claimed one left by a killed sender after
 * CLIP_SEND_MAX_S (at start and at each request), with a stale .last.mp4.tmp. The directory must be a private directory
 * of this user (not a symlink, lstat), the clip file is opened O_NOFOLLOW. Off (no request) the module holds no memory
 * and does one access() per scan.
 *
 * Limits: one clip at a time (a request during a clip is dropped); refused when MemAvailable is below CLIP_MEM_MIN_KB
 * (8 MB); the file never grows past CLIP_MAX_BYTES (2 MB: the frame that would pass it ends the clip, which stays a
 * valid MP4). The frames go to the file as they come (tmpfs = RAM): no heap copy of the clip, only the fragment of one
 * frame being written (reused buffer, freed at the end).
 *
 * The file: ftyp + moov of mp4box.c (avc1 + avcC from the SPS / PPS the IDR carries, as livemp4.c), then one moof + mdat
 * per frame. Decode times come from the RTP timestamps (90 kHz) relative to the first frame; the duration of a frame is
 * written when the next one comes (into its trun), the last one keeps the one before it.
 * Environment (tests): TC100_CLIP_DIR, TC100_CLIP_REQ, TC100_CLIP_MEMINFO, TC100_CLIP_MAX_KB. */
#define _GNU_SOURCE
#include <errno.h>
#include <dirent.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <time.h>
#include <unistd.h>

#include "clip.h"
#include "mp4box.h"

#define CLIP_MAX_BYTES	(2048L * 1024)
#define CLIP_MEM_MIN_KB	8192
#define CLIP_KEEP_MS	120000		/* a clip nobody took is removed after this */
#define CLIP_KEY_MS	6000		/* the first IDR must come within this (the sub encoder may have to start) */
#define CLIP_STALL_MS	3000		/* no frame for this long: the clip ends with what it has */
#define CLIP_SCAN_MS	500
#define CLIP_SEC_DEF	4
#define CLIP_SEND_MAX_S	600		/* notify.sh sends a claimed clip within 15 + 120 + 30 s: older = left over */
#define FIRST_DUR	6000		/* 90 kHz ticks: one frame at 15 fps */
/* the log line goes to fd 2 with write(): no stderr (a libc variable: the stand-in libc of the Makefile cannot import it) */
#define LOGC(...) do { char _b[160]; int _n = snprintf(_b, sizeof _b, "clip: " __VA_ARGS__); \
	_n = _n > (int)sizeof _b - 1 ? (int)sizeof _b - 1 : _n; if (_n > 0) (void)!write(2, _b, (size_t)_n); } while (0)

static const char *dir = "/tmp/clips", *req = "/tmp/clip_request", *meminfo = "/proc/meminfo";
static long cap = CLIP_MAX_BYTES;
static int inited, state, fd = -1, have_file;	/* state: 0 idle, 1 waiting for the IDR, 2 writing */
static uint64_t last_scan, t_start, t_done, t_progress;
static unsigned long nframes, frames_seen;
static uint32_t want_ticks, ts0, prev_ts, prev_dur, seq;
static off_t pos, prev_dur_at;
static int vw, vh;
static struct buf fb;

static void path(char *o, size_t n, const char *name) { snprintf(o, n, "%.100s/%s", dir, name); }

/* decimal number after optional blanks (no atol / strtol: glibc 2.38 redirects them to __isoc23_*, absent from uClibc) */
static long pnum(const char *s)
{
	long v = 0;

	while (*s == ' ' || *s == '\t') s++;
	while (*s >= '0' && *s <= '9') { if (v < 100000000L) v = v * 10 + (*s - '0'); s++; }
	return v;
}

static void init(void)
{
	const char *e;

	inited = 1;
	if ((e = getenv("TC100_CLIP_DIR")) && *e) dir = e;
	if ((e = getenv("TC100_CLIP_REQ")) && *e) req = e;
	if ((e = getenv("TC100_CLIP_MEMINFO")) && *e) meminfo = e;
	if ((e = getenv("TC100_CLIP_MAX_KB")) && *e) { long k = pnum(e); if (k >= 16 && k <= 2048) cap = k * 1024; }
}

/* the clip directory must be ours: a real directory (not a symlink), owned by this user, writable by it only */
static int dir_safe(void)
{
	struct stat sb;

	return lstat(dir, &sb) == 0 && S_ISDIR(sb.st_mode) && sb.st_uid == geteuid() && !(sb.st_mode & 022);
}

/* clips claimed by notify.sh (send-<pid>.mp4) that are older than CLIP_SEND_MAX_S were left by a killed sender; a
 * younger one may still be on its way out and stays. The mtime is the one of the clip (rename keeps it). */
static void sweep(void)
{
	DIR *dp = opendir(dir);
	int dfd = dp ? dirfd(dp) : -1;
	struct dirent *de;
	time_t now = time(NULL);

	while (dp && dfd >= 0 && (de = readdir(dp))) {
		size_t n = strlen(de->d_name);
		struct stat sb;

		if (n < 10 || n > 40 || strncmp(de->d_name, "send-", 5) || strcmp(de->d_name + n - 4, ".mp4")) continue;
		if (fstatat(dfd, de->d_name, &sb, AT_SYMLINK_NOFOLLOW) == 0 && S_ISREG(sb.st_mode) && now - sb.st_mtime > CLIP_SEND_MAX_S)
			unlinkat(dfd, de->d_name, 0);
	}
	if (dp) closedir(dp);
}

static long mem_avail_kb(void)
{
	char line[128];
	long kb = -1;
	FILE *f = fopen(meminfo, "r");

	if (!f) return -1;
	while (fgets(line, sizeof line, f))
		if (!strncmp(line, "MemAvailable:", 13)) { kb = pnum(line + 13); break; }
	fclose(f);
	return kb;
}

static void mark(const char *line)
{
	char tmp[128], fin[128];
	FILE *f;

	path(tmp, sizeof tmp, ".last.done.tmp");
	path(fin, sizeof fin, "last.done");
	if (!(f = fopen(tmp, "w"))) return;
	fprintf(f, "%s\n", line);
	if (fclose(f) == 0) rename(tmp, fin);
	else unlink(tmp);
}

static void reset(void)
{
	if (fd >= 0) close(fd);
	fd = -1;
	free(fb.p);
	memset(&fb, 0, sizeof fb);
	state = 0;
}

static void fail(const char *why, uint64_t now_ms)
{
	char tmp[128], line[64];

	if (fd >= 0) { path(tmp, sizeof tmp, ".last.mp4.tmp"); unlink(tmp); }
	reset();
	snprintf(line, sizeof line, "fail %s", why);
	mark(line);
	have_file = 1; t_done = now_ms;
	LOGC("%s\n", why);
}

static void finish(uint64_t now_ms)
{
	char tmp[128], fin[128], line[96];
	unsigned ms;

	if (!nframes) { fail("no-frames", now_ms); return; }
	path(tmp, sizeof tmp, ".last.mp4.tmp");
	path(fin, sizeof fin, "last.mp4");
	if (fsync(fd) != 0 && errno != EINVAL) { fail("write", now_ms); return; }
	reset();
	if (rename(tmp, fin) != 0) { unlink(tmp); fail("write", now_ms); return; }
	ms = (unsigned)(((uint64_t)(uint32_t)(prev_ts - ts0) + prev_dur) / 90);
	snprintf(line, sizeof line, "ok %ld %u %d %d %lu", (long)pos, ms, vw, vh, nframes);
	mark(line);
	have_file = 1; t_done = now_ms;
	LOGC("%ld bytes, %u ms, %lu frames\n", (long)pos, ms, nframes);
}

static int put(const void *p, size_t n)
{
	const unsigned char *c = p;

	while (n) {
		ssize_t w = write(fd, c, n);

		if (w < 0 && errno == EINTR) continue;
		if (w <= 0) return -1;
		c += w; n -= (size_t)w; pos += w;
	}
	return 0;
}

static void be32(unsigned char *p, uint32_t v) { p[0] = (unsigned char)(v >> 24); p[1] = (unsigned char)(v >> 16); p[2] = (unsigned char)(v >> 8); p[3] = (unsigned char)v; }

int clip_wants(void) { return state != 0; }

uint32_t clip_scan(uint64_t now_ms, int usable)
{
	char p1[128], p2[128], buf[16];
	int sec = CLIP_SEC_DEF, rfd;

	if (!inited) {	/* tc100_rtsp starts: what a killed run left behind goes */
		init();
		if (dir_safe()) { path(p1, sizeof p1, ".last.mp4.tmp"); unlink(p1); sweep(); }
	}
	if (now_ms - last_scan < CLIP_SCAN_MS && last_scan) return 0;
	last_scan = now_ms;
	if (state) {
		if (frames_seen != nframes) { frames_seen = nframes; t_progress = now_ms; }
		if (state == 1 && now_ms - t_start >= CLIP_KEY_MS) fail("no-keyframe", now_ms);
		else if (state == 2 && now_ms - t_progress >= CLIP_STALL_MS) finish(now_ms);
		if (state && !access(req, F_OK)) unlink(req);		/* one clip at a time */
		return 0;
	}
	if (have_file && now_ms - t_done >= CLIP_KEEP_MS) {
		path(p1, sizeof p1, "last.mp4"); unlink(p1);
		path(p2, sizeof p2, "last.done"); unlink(p2);
		have_file = 0;
	}
	if (access(req, F_OK)) return 0;
	if ((rfd = open(req, O_RDONLY | O_NOFOLLOW | O_NONBLOCK)) >= 0) {
		ssize_t n = read(rfd, buf, sizeof buf - 1);

		close(rfd);
		if (n > 0) { long v; buf[n] = 0; v = pnum(buf); if (v >= 3 && v <= 5) sec = (int)v; }
	}
	unlink(req);
	if (mkdir(dir, 0700) != 0 && errno != EEXIST) return 0;
	if (!dir_safe()) { LOGC("%s is not a private directory of this user: no clip\n", dir); return 0; }
	sweep();
	path(p1, sizeof p1, "last.mp4"); unlink(p1);			/* a new clip replaces the last one */
	path(p2, sizeof p2, "last.done"); unlink(p2);
	if (!usable) { fail("no-h264-sub", now_ms); return 0; }
	{
		long kb = mem_avail_kb();

		if (kb >= 0 && kb < CLIP_MEM_MIN_KB) { fail("low-memory", now_ms); return 0; }
	}
	state = 1; t_start = t_progress = now_ms;
	nframes = frames_seen = 0; pos = 0; seq = 0; prev_dur = 0;
	want_ticks = (uint32_t)sec * 90000u;
	return want_ticks - 90000u;	/* a pre-roll of at most sec - 1 s: at least one second after the event */
}

void clip_frame(const unsigned char *d, uint32_t len, uint32_t ts)
{
	struct nal u[32], sel[32];
	const struct nal *sps = NULL, *pps = NULL;
	size_t plen = 0, moof, traf, a, doff, durat;
	int n, i, ns = 0, key = 0;
	uint32_t dt;

	if (!state || !d || !len) return;
	n = mp4_split_nals(d, len, u, 32);
	for (i = 0; i < n; i++) {
		int t = u[i].p[0] & 31;

		if (t == 7) { sps = &u[i]; continue; }
		if (t == 8) { pps = &u[i]; continue; }
		if (t == 9) continue;
		if (t == 5) key = 1;
		sel[ns++] = u[i]; plen += 4 + (size_t)u[i].n;
	}
	if (!plen) return;
	if (state == 1) {	/* the clip starts at an IDR that carries its parameter sets */
		struct vinfo vi;
		char tmp[128];

		if (!key || !sps || !pps || sps->n < 4 || sps->n > MP4_PS_MAX || pps->n > MP4_PS_MAX) return;
		memset(&vi, 0, sizeof vi);
		if (mp4_parse_sps264(sps, &vi) != 0) return;
		path(tmp, sizeof tmp, ".last.mp4.tmp");
		fd = open(tmp, O_WRONLY | O_CREAT | O_TRUNC | O_NOFOLLOW, 0600);
		if (fd < 0) { fail("write", t_progress); return; }
		mp4_init_segment(&fb, C_H264, &vi, NULL, sps, pps, 0);
		if (fb.err || put(fb.p, fb.n) != 0) { fail("write", t_progress); return; }
		vw = vi.w; vh = vi.h; ts0 = prev_ts = ts;
		state = 2;
	}
	dt = ts - ts0;	/* RTP time: wraps as uint32 */
	if (nframes && dt >= want_ticks) { finish(t_progress); return; }
	if (nframes) {	/* the frame before lasted until this one */
		unsigned char be[4];
		uint32_t dd = ts - prev_ts;

		prev_dur = dd < 900 ? 900 : dd > 90000 ? 90000 : dd;
		be32(be, prev_dur);
		/* lseek + write rather than pwrite: only calls the rest of tc100_rtsp already imports from uClibc */
		if (lseek(fd, prev_dur_at, SEEK_SET) != prev_dur_at || write(fd, be, 4) != 4 || lseek(fd, 0, SEEK_END) != pos) {
			fail("write", t_progress);
			return;
		}
	}
	fb.n = 0;
	mp4_b_need(&fb, plen + 128);
	moof = mp4_box(&fb, "moof");
	a = mp4_fbox(&fb, "mfhd", 0, 0); mp4_b32(&fb, ++seq); mp4_end(&fb, a);
	traf = mp4_box(&fb, "traf");
	a = mp4_fbox(&fb, "tfhd", 0, 0x020000); mp4_b32(&fb, 1); mp4_end(&fb, a);
	a = mp4_fbox(&fb, "tfdt", 1, 0); mp4_b64(&fb, dt); mp4_end(&fb, a);
	a = mp4_fbox(&fb, "trun", 0, 0x000701); mp4_b32(&fb, 1);
	doff = fb.n; mp4_b32(&fb, 0);
	durat = fb.n; mp4_b32(&fb, prev_dur ? prev_dur : FIRST_DUR); mp4_b32(&fb, (uint32_t)plen);
	mp4_b32(&fb, key ? 0x02000000u : 0x01010000u);
	mp4_end(&fb, a); mp4_end(&fb, traf); mp4_end(&fb, moof);
	if (fb.err) { fail("write", t_progress); return; }
	be32(fb.p + doff, (uint32_t)(fb.n - moof + 8));
	mp4_b32(&fb, (uint32_t)(8 + plen)); mp4_b_put(&fb, "mdat", 4);
	for (i = 0; i < ns; i++) { mp4_b32(&fb, sel[i].n); mp4_b_put(&fb, sel[i].p, sel[i].n); }
	if (fb.err) { fail("write", t_progress); return; }
	if (pos + (off_t)fb.n > (off_t)cap) { finish(t_progress); return; }	/* the 2 MB cap: the clip ends here */
	prev_dur_at = pos + (off_t)durat;
	if (put(fb.p, fb.n) != 0) { fail("write", t_progress); return; }
	prev_ts = ts;
	nframes++;
}
