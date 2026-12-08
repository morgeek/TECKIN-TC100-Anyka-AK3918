/* Host test of clip.c: a request file, the GOP cache and the live frames of a 15 fps sub stream (IDR every 30 frames) go in
 * on a simulated clock, the clip comes out in DIR/clips (tests/test_clip.py parses it, ffprobe when present).
 *   test_clip run DIR [INPUT.h264]   request at frame 40: cache = frames 30..40, then live frames until the clip is done
 *   test_clip nosub DIR              the sub stream is off or H.265: refused (fail no-h264-sub)
 *   test_clip nokey DIR              P frames only: fail no-keyframe after 6 s
 *   test_clip stall DIR              the frames stop 1 s into the clip: it ends 3 s later with what it has
 *   test_clip busy DIR               a second request during a clip is dropped; the clip is removed 120 s after it was made
 *   test_clip big DIR                large frames (with TC100_CLIP_MAX_KB): the clip ends at the cap
 * Environment from the caller: TC100_CLIP_MEMINFO (RAM guard), TC100_CLIP_MAX_KB. Prints "OK ..." lines, exits 1 on a
 * failed check; the last line is the content of last.done. */
#define _GNU_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

#include "clip.h"

static const unsigned char SPS[] = { 0x67, 0x42, 0xc0, 0x1e, 0xda, 0x02, 0x80, 0xbf, 0xe5, 0x40 };	/* baseline 3.0, 640x360 (as test_rec.c) */
static const unsigned char PPS[] = { 0x68, 0xcc };

#define CHECK(c, ...) do { if (!(c)) { fprintf(stderr, "FAIL line %d: ", __LINE__); fprintf(stderr, __VA_ARGS__); fputc('\n', stderr); exit(1); } } while (0)

static char dir[200], req[300];
static unsigned char *in; static long inlen, au[20001]; static int nau;

static int make_au(unsigned char *o, int f, int key, int size)
{
	int k = 0, i;
	unsigned seed = (unsigned)f * 2654435761u + 1;

	if (nau) {	/* the real stream: access unit f modulo its length */
		int a = f % nau;

		memcpy(o, in + au[a], (size_t)(au[a + 1] - au[a]));
		return (int)(au[a + 1] - au[a]);
	}
	o[k++] = 0; o[k++] = 0; o[k++] = 1; o[k++] = 0x09; o[k++] = 0xf0;
	if (key) {
		o[k++] = 0; o[k++] = 0; o[k++] = 0; o[k++] = 1; memcpy(o + k, SPS, sizeof SPS); k += (int)sizeof SPS;
		o[k++] = 0; o[k++] = 0; o[k++] = 0; o[k++] = 1; memcpy(o + k, PPS, sizeof PPS); k += (int)sizeof PPS;
	}
	o[k++] = 0; o[k++] = 0; o[k++] = 1; o[k++] = key ? 0x65 : 0x41;
	o[k++] = (unsigned char)(0x11 + f / 100); o[k++] = (unsigned char)(0x11 + f % 100);	/* the frame number, for the test */
	for (i = 0; i < size; i++) { seed = seed * 1103515245u + 12345u; o[k++] = (unsigned char)(0x11 + (seed >> 16) % 0xe0); }
	return k;
}

static void request(const char *what)
{
	FILE *f = fopen(req, "w");

	CHECK(f, "request");
	fputs(what, f);
	fclose(f);
}

static void done_line(char *o, size_t n)
{
	char p[400];
	FILE *f;

	snprintf(p, sizeof p, "%s/clips/last.done", dir);
	o[0] = 0;
	if (!(f = fopen(p, "r"))) return;
	if (!fgets(o, (int)n, f)) o[0] = 0;
	fclose(f);
	o[strcspn(o, "\n")] = 0;
}

static int exists(const char *name)
{
	char p[400];

	snprintf(p, sizeof p, "%s/clips/%s", dir, name);
	return access(p, F_OK) == 0;
}

/* frames 0.. at 15 fps (6000 ticks, 66 ms): the request comes after frame 40; usable as given; stop_at: no frame from
 * there on (the stream stalls); p_only: no IDR at all; sizes of the IDR and the P frames */
static void drive(int usable, int stop_at, int p_only, int idr_b, int p_b, int busy)
{
	static unsigned char o[300000];
	uint64_t now = 1000000;
	uint32_t pre;
	int f, n, idle = 0;

	request("4\n");
	pre = clip_scan(now, usable);
	if (!usable || !pre) { printf("OK refused pre=%u\n", pre); return; }
	CHECK(pre == 3 * 90000, "pre-roll limit %u", pre);
	CHECK(clip_wants(), "collecting");
	/* the GOP cache: from the last IDR (frame 30) to frame 40, 0.67 s: younger than the limit, handed over */
	for (f = 30; f <= 40; f++) { n = make_au(o, f, !p_only && f % 30 == 0, f % 30 ? p_b : idr_b); clip_frame(o, (uint32_t)n, (uint32_t)f * 6000); }
	for (f = 41; f < 400; f++) {
		now += 66;
		if (busy && f == 50) request("5\n");
		clip_scan(now, usable);
		if (busy && f == 60) CHECK(access(req, F_OK) != 0, "a request during a clip is dropped");
		if (!clip_wants()) { idle++; if (idle > 2) break; continue; }
		if (stop_at && f >= stop_at) continue;
		n = make_au(o, f, !p_only && f % 30 == 0, f % 30 ? p_b : idr_b);
		clip_frame(o, (uint32_t)n, (uint32_t)f * 6000);
	}
	CHECK(!clip_wants(), "the clip ended");
	if (busy) {
		CHECK(exists("last.mp4") && exists("last.done"), "clip made");
		clip_scan(now + 119000, 1);
		CHECK(exists("last.mp4"), "kept for 120 s");
		clip_scan(now + 121000, 1);
		CHECK(!exists("last.mp4") && !exists("last.done"), "removed after 120 s");
		printf("OK busy and timeout\n");
		return;
	}
	printf("OK frames done at %d\n", f);
}

int main(int argc, char **argv)
{
	char line[200], clips[400];

	CHECK(argc >= 3, "usage");
	snprintf(dir, sizeof dir, "%.199s", argv[2]);
	snprintf(req, sizeof req, "%s/clip_request", dir);
	snprintf(clips, sizeof clips, "%s/clips", dir);
	mkdir(dir, 0755);
	setenv("TC100_CLIP_DIR", clips, 1);
	setenv("TC100_CLIP_REQ", req, 1);
	if (argc >= 4) {
		FILE *fp = fopen(argv[3], "rb");
		long i;

		CHECK(fp, "input");
		in = malloc(8u << 20); inlen = (long)fread(in, 1, 8u << 20, fp); fclose(fp);
		for (i = 0; i + 4 < inlen; i++)
			if (in[i] == 0 && in[i + 1] == 0 && in[i + 2] == 1 && (in[i + 3] & 31) == 9 && nau < 20000) au[nau++] = i > 0 && in[i - 1] == 0 ? i - 1 : i;
		au[nau] = inlen;
		CHECK(nau > 60, "access units");
	}
	if (!strcmp(argv[1], "run")) drive(1, 0, 0, 8000, 1500, 0);
	else if (!strcmp(argv[1], "nosub")) drive(0, 0, 0, 8000, 1500, 0);
	else if (!strcmp(argv[1], "nokey")) drive(1, 0, 1, 8000, 1500, 0);
	else if (!strcmp(argv[1], "stall")) drive(1, 56, 0, 8000, 1500, 0);
	else if (!strcmp(argv[1], "busy")) drive(1, 0, 0, 8000, 1500, 1);
	else if (!strcmp(argv[1], "big")) drive(1, 0, 0, 30000, 9000, 0);
	else CHECK(0, "mode %s", argv[1]);
	CHECK(access(req, F_OK) != 0, "the request was taken");
	done_line(line, sizeof line);
	printf("%s\n", line);
	return 0;
}
