/* Host test of rec.c: synthetic H.264 / H.265 access units (real SPS, dummy slices) through the recorder into
 * fragmented MP4 files. tests/test_tc100rtsp.py checks the files.
 * usage: REC_TEST_ANY_FS=1 [REC_TEST_AUDIO=1] ./test_rec DIR h264|h265 SECONDS FPS GOP SEGMENT_S [DROP_FRAME]
 * REC_TEST_AUDIO=1: also feeds 20 ms A-law chunks (a 440 Hz tone, then 0.4 s of silence every 10 s) like tc100_rtsp does;
 * REC_TEST_AAC=1: the audio track is AAC-LC (c.aac) instead of A-law; the input is still the A-law tone.
 * REC_TEST_AUDIO_HOLE=<second>: leave out one second of audio there (arecord restarted: the chunk after it has the gap flag).
 * REC_TEST_INPUT=file.h264: an Annex B stream (ffmpeg -bsf h264_mp4toannexb, with AUDs) instead of the synthetic frames.
 * REC_TEST_IDLE=1 (AU-26 a): then the mode off until the ring's pages are released (0.3 s instead of 60), and recording
 * again: two more GOPs go into a new file. Prints "ring resident before/after release/after restart". */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#include "rec.h"

void rec_test_drop(void);
void rec_test_ring_idle(unsigned ms);
int rec_test_ring_resident(void);
int rec_test_delete(const char *dir, int keep_events);

static unsigned char alaw_enc(int s)
{
	int mask = 0xD5, e, m;

	if (s < 0) { mask = 0x55; s = -s - 1; }
	if (s > 32767) s = 32767;
	if (s < 256) return ((s >> 4) ^ mask) & 0xff;
	for (e = 1; e < 7 && s >= (512 << (e - 1)); e++) ;
	m = (s >> (e + 3)) & 0x0f;
	return (((e << 4) | m) ^ mask) & 0xff;
}

/* 20 ms chunk number i of the test tone */
static void tone_chunk(int i, unsigned char *o)
{
	int k;

	for (k = 0; k < 160; k++) {
		long n = (long)i * 160 + k;
		int quiet = (n / 8000) % 10 == 9 && (n % 8000) < 3200;

		o[k] = alaw_enc(quiet ? 0 : (int)(8000.0 * sin(2 * 3.14159265358979 * 440.0 * n / 8000.0)));
	}
}

struct bw { unsigned char b[256]; int pos; };
static void put(struct bw *w, unsigned long long v, int n) { while (n--) { if (v >> n & 1) w->b[w->pos >> 3] |= 0x80 >> (w->pos & 7); w->pos++; } }
static void ue(struct bw *w, unsigned v) { unsigned x = v + 1; int n = 0; while ((x >> n) > 1) n++; put(w, 0, n); put(w, x, n + 1); }
static int finish(struct bw *w) { put(w, 1, 1); while (w->pos & 7) put(w, 0, 1); return w->pos >> 3; }

/* NAL header + RBSP with emulation prevention, after a start code */
static int nal(unsigned char *o, const unsigned char *hdr, int hl, const unsigned char *r, int n)
{
	int i, k = 0, z = 0;

	o[k++] = 0; o[k++] = 0; o[k++] = 0; o[k++] = 1;
	memcpy(o + k, hdr, hl); k += hl;
	for (i = 0; i < n; i++) {
		if (z >= 2 && r[i] <= 3) { o[k++] = 3; z = 0; }
		o[k++] = r[i];
		z = r[i] ? 0 : z + 1;
	}
	return k;
}

static int payload(unsigned char *o, int n, unsigned seed)	/* slice bytes without start code patterns */
{
	int i;

	for (i = 0; i < n; i++) { seed = seed * 1103515245u + 12345u; o[i] = 0x11 + (seed >> 16) % 0xe0; }
	return n;
}

int main(int argc, char **argv)
{
	struct rec_cfg c;
	unsigned char sps[64], pps[16], vps[32], au[20000], tmp[16000], jpg[64];
	int spsn, ppsn, vpsn = 0, hevc, secs, fps, gop, f, n, drop = -1, audio = getenv("REC_TEST_AUDIO") != NULL, ac = 0;
	unsigned char *in = NULL;
	long inlen = 0, aoff[20002];
	int nau = 0;
	int hole = getenv("REC_TEST_AUDIO_HOLE") ? atoi(getenv("REC_TEST_AUDIO_HOLE")) : -1;
	struct bw w;

	if (argc == 4 && !strcmp(argv[1], "delete"))	/* test_rec delete DIR KEEP_EVENTS: one deletion, exit 3 when none */
		return rec_test_delete(argv[2], atoi(argv[3])) ? 0 : 3;
	if (argc < 7) { fprintf(stderr, "usage: test_rec DIR h264|h265 SECONDS FPS GOP SEGMENT_S [DROP]\n"); return 2; }
	hevc = !strcmp(argv[2], "h265");
	secs = atoi(argv[3]); fps = atoi(argv[4]); gop = atoi(argv[5]);
	if (argc > 7) drop = atoi(argv[7]);

	memset(&w, 0, sizeof w);
	if (!hevc) {				/* baseline, 640x360 (368 coded, 8 rows cropped) */
		static const unsigned char h[1] = { 0x67 }, hp[1] = { 0x68 };

		put(&w, 66, 8); put(&w, 0xc0, 8); put(&w, 30, 8);
		ue(&w, 0); ue(&w, 0); ue(&w, 2); ue(&w, 1); put(&w, 0, 1);
		ue(&w, 39); ue(&w, 22); put(&w, 1, 1); put(&w, 1, 1);
		put(&w, 1, 1); ue(&w, 0); ue(&w, 0); ue(&w, 0); ue(&w, 4);
		put(&w, 0, 1);
		spsn = nal(sps, h, 1, w.b, finish(&w));
		memset(&w, 0, sizeof w); ue(&w, 0); ue(&w, 0); put(&w, 0, 1); put(&w, 0, 1); ue(&w, 0);
		ppsn = nal(pps, hp, 1, w.b, finish(&w));
	} else {				/* Main, 640x360, PTL full of zero bytes (emulation prevention) */
		static const unsigned char hv[2] = { 0x40, 0x01 }, hs[2] = { 0x42, 0x01 }, hp[2] = { 0x44, 0x01 };
		static const unsigned char vb[] = { 0x0c, 0x01, 0xff, 0xff, 0x01, 0x60, 0, 0, 3, 0, 0x90 };

		vpsn = nal(vps, hv, 2, vb, sizeof vb);
		put(&w, 0, 4); put(&w, 0, 3); put(&w, 1, 1);
		put(&w, 0, 2); put(&w, 0, 1); put(&w, 1, 5); put(&w, 0x60000000ULL, 32); put(&w, 9, 4);
		put(&w, 0, 32); put(&w, 0, 12); put(&w, 93, 8);
		ue(&w, 0); ue(&w, 1); ue(&w, 640); ue(&w, 360); put(&w, 0, 1); ue(&w, 0); ue(&w, 0); ue(&w, 4);
		spsn = nal(sps, hs, 2, w.b, finish(&w));
		memset(&w, 0, sizeof w); ue(&w, 0); ue(&w, 0); put(&w, 0, 7);
		ppsn = nal(pps, hp, 2, w.b, finish(&w));
	}
	memcpy(jpg, "\xff\xd8\xff\xe0 test picture \xff\xd9", 20);

	memset(&c, 0, sizeof c);
	c.mode = REC_ALWAYS;
	snprintf(c.dir, sizeof c.dir, "%s", argv[1]);
	snprintf(c.status, sizeof c.status, "%s/status", argv[1]);
	c.audio = audio;
	c.aac = getenv("REC_TEST_AAC") != NULL; c.aac_bps = 24000;
	c.segment_s = atoi(argv[6]); c.reserve_mb = 16; c.offline_s = 5; c.postroll_s = 30; c.ring_kb = 8192;
	if (getenv("REC_TEST_FAILOVER")) {	/* REC_OFFLINE: the recorder is away from the start; REC_TEST_FAILOVER = the hook program */
		c.mode = REC_OFFLINE; c.offline_s = 1; c.postroll_s = 1;
		snprintf(c.fo_hook, sizeof c.fo_hook, "%s", getenv("REC_TEST_FAILOVER"));
	}
	if (rec_config(&c)) return 1;
	if (getenv("REC_TEST_FAILOVER")) { rec_inputs(0, 0); usleep(1500000); }	/* 1 s without a recorder: recording is wanted */
	if (getenv("REC_TEST_MOTION")) rec_inputs(0, 1);	/* motion all along: every file gets its .evt marker */
	for (n = 0; n < 200 && !rec_active(); n++) usleep(10000);
	if (!rec_active()) { fprintf(stderr, "recorder not active\n"); return 1; }

	if (getenv("REC_TEST_INPUT")) {		/* a real Annex B H.264 stream: access units start at an AUD (type 9) */
		FILE *fp = fopen(getenv("REC_TEST_INPUT"), "rb");
		long i;

		if (!fp) { perror("REC_TEST_INPUT"); return 1; }
		in = malloc(64u << 20); inlen = (long)fread(in, 1, 64u << 20, fp); fclose(fp);
		for (i = 0; i + 4 < inlen; i++)
			if (in[i] == 0 && in[i + 1] == 0 && in[i + 2] == 1 && (in[i + 3] & 31) == 9 && nau < 20000) {
				if (i > 0 && in[i - 1] == 0) aoff[nau++] = i - 1; else aoff[nau++] = i;
			}
		aoff[nau] = inlen;
		secs = nau / fps;
	}
	for (f = 0; f < secs * fps; f++) {
		unsigned long long ts = 5000000ULL + (unsigned long long)f * 1000000ULL / fps;
		int key = f % gop == 0, k = 0;

		while (audio) {		/* the chunks captured up to this picture, as the microphone reader hands them over */
			unsigned long long ats = 5000000ULL + (unsigned long long)(ac + 1) * 20000ULL;
			unsigned char ch[160];

			if (ats > ts) break;
			tone_chunk(ac, ch);
			if (hole >= 0 && ac / 50 == hole) { ac++; continue; }	/* captured, never delivered */
			if (rec_audio(ch, 160, ats, hole >= 0 && ac / 50 == hole + 1 && ac % 50 == 0)) { fprintf(stderr, "audio %d not queued\n", ac); return 1; }
			ac++;
		}
		if (f == drop) { rec_test_drop(); continue; }
		if (in) {
			long i;

			k = (int)(aoff[f + 1] - aoff[f]);
			for (i = aoff[f], key = 0; i + 4 < aoff[f + 1]; i++)
				if (in[i] == 0 && in[i + 1] == 0 && in[i + 2] == 1 && (in[i + 3] & 31) == 5) key = 1;
			if (rec_frame(in + aoff[f], (uint32_t)k, ts, key, 0)) { fprintf(stderr, "frame %d not queued\n", f); return 1; }
			if (key) rec_thumb(jpg, 20, ts);
			if (!(f % 50)) usleep(2000);
			continue;
		}
		if (hevc) { static const unsigned char aud[3] = { 0, 0, 1 }; memcpy(au + k, aud, 3); k += 3; au[k++] = 0x46; au[k++] = 0x01; au[k++] = 0x50; }
		else { au[k++] = 0; au[k++] = 0; au[k++] = 1; au[k++] = 0x09; au[k++] = 0xf0; }
		if (key) {
			if (hevc) { memcpy(au + k, vps, vpsn); k += vpsn; }
			memcpy(au + k, sps, spsn); k += spsn;
			memcpy(au + k, pps, ppsn); k += ppsn;
		}
		{
			unsigned char h[2];
			int pl = payload(tmp, key ? 6000 : 700 + f % 300, f);

			if (hevc) { h[0] = (key ? 19 : 1) << 1; h[1] = 1; }
			else h[0] = key ? 0x65 : 0x41;
			au[k++] = 0; au[k++] = 0; au[k++] = 1;
			memcpy(au + k, h, hevc ? 2 : 1); k += hevc ? 2 : 1;
			memcpy(au + k, tmp, pl); k += pl;
		}
		if (rec_frame(au, k, ts, key, hevc)) { fprintf(stderr, "frame %d not queued\n", f); return 1; }
		if (key) rec_thumb(jpg, 20, ts);
		if (!(f % 50)) usleep(2000);
	}
	for (n = 0; n < 1000 && !rec_idle(); n++) usleep(10000);
	usleep(200000);
	if (getenv("REC_TEST_IDLE")) {		/* AU-26 a: off, released once idle, then recording again */
		int before = rec_test_ring_resident(), after, k, f0 = f;

		rec_test_ring_idle(300);
		c.mode = REC_OFF;
		rec_config(&c);
		for (n = 0; n < 100; n++) { rec_inputs(0, 0); usleep(50000); }	/* 5 s: once a second in tc100_rtsp */
		after = rec_test_ring_resident();
		sleep(1);			/* the new file gets another name (local time, seconds) */
		c.mode = REC_ALWAYS;
		rec_config(&c);
		rec_inputs(0, 0);
		for (n = 0; n < 200 && !rec_active(); n++) usleep(10000);
		if (!rec_active()) { fprintf(stderr, "recorder not active again\n"); return 1; }
		for (k = 0; k < 2 * gop; k++, f++) {
			unsigned long long ts = 5000000ULL + (unsigned long long)(f + 10 * fps) * 1000000ULL / fps;
			int key = k % gop == 0, m = 0, pl;
			unsigned char h[2];

			if (key) {
				if (hevc) { memcpy(au + m, vps, vpsn); m += vpsn; }
				memcpy(au + m, sps, spsn); m += spsn;
				memcpy(au + m, pps, ppsn); m += ppsn;
			}
			pl = payload(tmp, key ? 6000 : 700, f);
			if (hevc) { h[0] = (key ? 19 : 1) << 1; h[1] = 1; }
			else h[0] = key ? 0x65 : 0x41;
			au[m++] = 0; au[m++] = 0; au[m++] = 1;
			memcpy(au + m, h, hevc ? 2 : 1); m += hevc ? 2 : 1;
			memcpy(au + m, tmp, pl); m += pl;
			if (rec_frame(au, m, ts, key, hevc)) { fprintf(stderr, "frame %d not queued after the restart\n", f); return 1; }
			if (key) rec_thumb(jpg, 20, ts);
		}
		for (n = 0; n < 1000 && !rec_idle(); n++) usleep(10000);
		usleep(200000);
		printf("ring resident before %d after release %d after restart %d (%d frames after it)\n", before, after,
		       rec_test_ring_resident(), f - f0);
	}
	if (getenv("REC_TEST_FAILOVER")) {	/* the recorder is back: standby after the post-roll, hook run with "off" */
		sleep(1);
		rec_inputs(1, 0);
		sleep(3);
	}
	rec_shutdown();
	printf("pushed %d frames\n", f);
	return 0;
}
