/* tc100-pcm: aplay, arecord and amixer of the camera in one small program, through the kernel's ALSA ioctls (item F4 of
 * docs/linux-port/a-faire-implementeur.md). No libasound, no alsa.conf: about 230 KB less in the `stack` image once the
 * real tools are removed (they are still shipped in ext/bin/alsa/ in this release, and run when PCM_ALSA_UTILS=1).
 *
 * One binary, several names (argv[0] or the first argument): ext/bin/aplay, arecord and amixer are copies of it, so the
 * callers (scripts/speaker-play.sh, www/cgi-bin/audio_stream.cgi, scripts/action.d/audio.sh, v3/linux66-sd/rtsp-launch.sh,
 * v3/dev/aec-measure.sh) stay as they are.
 *
 * Subset (exactly what the callers use, see docs/linux-port/test-queue.md "FLASH-F4"):
 *   aplay   [-q] [-D hw:C,D|plughw:C,D|default] [-t raw|wav] [-f S16_LE|U8|S8|A_LAW|MU_LAW] [-r rate] [-c 1|2] [-d secs] [FILE|-]
 *   arecord [-q] [-D hw:C,D|plughw:C,D|default] [-t raw|wav] [-f S16_LE] [-r rate] [-c 1|2] [-d secs] [FILE|-]
 *   amixer  [-q] [-D hw:C | -c C] cset|cget ID [VALUES] ; controls ; contents
 * Anything else (another option, a format, a WAV header that is not plain, amixer simple controls...) runs the real tool of
 * ext/bin/alsa/ when it is there, and says so once in /tmp/tc100-pcm.log: never a silent failure.
 *
 * Switch: the file /tmp/pcm-alsa-utils (made once at boot by v3/autorun-linux66.sh when boot.conf has PCM_ALSA_UTILS=1)
 * sends every call to the real tools.
 *
 * Playback: interleaved S16_LE, blocking, the stream starts with the first write (the same calls as src/tc100rtsp/apb.c);
 * a mono clip on a plughw device is duplicated to stereo (the codec takes stereo only on playback, kernel patch 0007);
 * A-law, mu-law, U8 and S8 are expanded to S16. Capture: the same calls as src/tc100rtsp/acap.c (the driver's period is
 * a fixed 512 bytes, no period or buffer is forced: arecord -F/-B gave I/O errors). Underruns and overruns are recovered
 * with PREPARE. SIGTERM / SIGINT drop what is queued and close (the driver cancels its delayed capture start there),
 * SIGPIPE is ignored: a reader that went away ends the capture normally.
 *
 * Test hooks (host build with -DPCM_FAKE, make host): the PCM devices are plain files in $TC100_PCM_SNDDIR, the mixer is a
 * text file there; `tc100-pcm wavinfo FILE` prints the parsed WAV header. Never in the camera build.
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <unistd.h>
#include <sys/stat.h>
#ifndef PCM_FAKE
#include <sys/ioctl.h>
#include <sound/asound.h>
#endif

/* ------------------------------------------------------------------ small helpers */

static volatile sig_atomic_t stop_sig;		/* the signal that asked to stop, 0 = none */
static const char *snddir(void) { const char *d = getenv("TC100_PCM_SNDDIR"); return d && *d ? d : "/dev/snd"; }

static void on_sig(int s) { stop_sig = s; }

static void install_signals(void)
{
	struct sigaction sa;

	memset(&sa, 0, sizeof sa);
	sa.sa_handler = on_sig;			/* no SA_RESTART: a blocked ioctl or read returns EINTR */
	sigemptyset(&sa.sa_mask);
	sigaction(SIGTERM, &sa, NULL);
	sigaction(SIGINT, &sa, NULL);
	sigaction(SIGHUP, &sa, NULL);
	signal(SIGPIPE, SIG_IGN);
}

static int all_digits(const char *s) { if (!*s) return 0; for (; *s; s++) if (*s < '0' || *s > '9') return 0; return 1; }

/* ------------------------------------------------------------------ the real tools (fallback and switch) */

static const char *base(const char *p) { const char *s = strrchr(p, '/'); return s ? s + 1 : p; }

static void log_once(const char *name, const char *why)
{
	const char *lf = getenv("TC100_PCM_LOG");
	char line[200], buf[4096];
	int fd;
	ssize_t n;

	if (!lf || !*lf) lf = "/tmp/tc100-pcm.log";
	snprintf(line, sizeof line, "%s: %s\n", name, why);
	fd = open(lf, O_RDONLY | O_CLOEXEC);
	if (fd >= 0) {
		struct stat st;

		if (!fstat(fd, &st) && st.st_size >= 16384) { close(fd); return; }	/* bounded: no more lines */
		n = read(fd, buf, sizeof buf - 1);
		close(fd);
		if (n > 0) { buf[n] = 0; if (strstr(buf, line)) return; }
	}
	fd = open(lf, O_WRONLY | O_CREAT | O_APPEND | O_CLOEXEC, 0644);
	if (fd >= 0) { if (write(fd, line, strlen(line)) < 0) { /* the stderr line below still tells */ } close(fd); }
	fprintf(stderr, "tc100-pcm: %s", line);
}

/* run the real tool: NAME in the directories of TC100_PCM_REAL_DIR (default the ext/bin/alsa of the flash and of the card).
 * Returns only when there is none. */
static void exec_real(const char *name, char **argv)
{
	const char *dirs = getenv("TC100_PCM_REAL_DIR");
	char list[300], path[320], *d, *save = NULL;

	if (getenv("TC100_PCM_NOEXEC")) return;	/* already one exec deep: a copy of tc100-pcm in the real directory must not loop */
	setenv("TC100_PCM_NOEXEC", "1", 1);
	snprintf(list, sizeof list, "%s", dirs && *dirs ? dirs : "/mnt/ext/bin/alsa:/mnt/sd/ext/bin/alsa");
	for (d = strtok_r(list, ":", &save); d; d = strtok_r(NULL, ":", &save)) {
		snprintf(path, sizeof path, "%s/%s", d, name);
		if (access(path, X_OK) == 0) {
			argv[0] = (char *)name;
			execv(path, argv);
		}
	}
}

static int use_real_switch(void)
{
	const char *f = getenv("TC100_PCM_FLAG");
	return access(f && *f ? f : "/tmp/pcm-alsa-utils", F_OK) == 0;
}

/* an option or a case tc100-pcm does not do: the real tool, else a clear error */
static int fallback(const char *name, char **argv, const char *why)
{
	log_once(name, why);
	exec_real(name, argv);
	fprintf(stderr, "%s: %s, and no real %s is installed (ext/bin/alsa)\n", name, why, name);
	return 1;
}

/* ------------------------------------------------------------------ sample formats */

enum { K_S16, K_U8, K_S8, K_ALAW, K_ULAW };

static int kind_of(const char *s)
{
	if (!strcasecmp(s, "S16_LE") || !strcasecmp(s, "S16")) return K_S16;
	if (!strcasecmp(s, "U8")) return K_U8;
	if (!strcasecmp(s, "S8")) return K_S8;
	if (!strcasecmp(s, "A_LAW")) return K_ALAW;
	if (!strcasecmp(s, "MU_LAW")) return K_ULAW;
	return -1;
}

static unsigned kind_bytes(int k) { return k == K_S16 ? 2 : 1; }

static int16_t alaw_to_s16(uint8_t a)
{
	int t, seg;

	a ^= 0x55;
	t = a & 0x7f;
	if (t < 16) t = (t << 4) + 8;
	else { seg = (t >> 4) & 7; t = ((t & 0x0f) << 4) + 0x108; t <<= seg - 1; }
	return (int16_t)((a & 0x80) ? t : -t);
}

static int16_t ulaw_to_s16(uint8_t u)
{
	int t;

	u = (uint8_t)~u;
	t = ((u & 0x0f) << 3) + 0x84;
	t <<= (u & 0x70) >> 4;
	return (int16_t)((u & 0x80) ? (0x84 - t) : (t - 0x84));
}

/* `frames` frames of `sch` channels of kind k to S16 with dch channels (dch == sch, or 1 -> 2: the sample twice) */
static void convert(const uint8_t *in, size_t frames, int k, unsigned sch, unsigned dch, int16_t *out)
{
	size_t i, n = frames * sch;

	for (i = 0; i < n; i++) {
		int16_t v;

		switch (k) {
		case K_U8: v = (int16_t)(((int)in[i] - 128) << 8); break;
		case K_S8: v = (int16_t)((int8_t)in[i] << 8); break;
		case K_ALAW: v = alaw_to_s16(in[i]); break;
		case K_ULAW: v = ulaw_to_s16(in[i]); break;
		default: v = (int16_t)(in[2 * i] | (in[2 * i + 1] << 8)); break;
		}
		if (sch == 1 && dch == 2) { out[2 * i] = out[2 * i + 1] = v; }
		else out[i] = v;
	}
}

/* ------------------------------------------------------------------ WAV header (bounds-checked) */

enum { WAV_OK, WAV_NOT_WAV, WAV_TRUNC, WAV_UNSUP, WAV_BIG };

struct wavinfo { int kind; unsigned rate, ch; size_t off; uint64_t len; int streamed; };	/* streamed: until the end of the input; else len bytes (0 = empty) */

static unsigned le16(const uint8_t *p) { return p[0] | (unsigned)p[1] << 8; }
static uint32_t le32(const uint8_t *p) { return p[0] | (uint32_t)p[1] << 8 | (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24; }

/* b[0..n) are the first bytes of the input, cap the size of the buffer they were read into: when n < cap the input
 * itself ended there (truncated); when n == cap the header may simply be longer than the buffer (WAV_BIG: the real tool) */
static int wav_parse(const uint8_t *b, size_t n, size_t cap, struct wavinfo *w)
{
	size_t p = 12;
	int have_fmt = 0;

	memset(w, 0, sizeof *w);
	if (n < 4 || memcmp(b, "RIFF", 4)) return WAV_NOT_WAV;
	if (n < 12) return WAV_TRUNC;
	if (memcmp(b + 8, "WAVE", 4)) return WAV_NOT_WAV;
	for (;;) {
		uint64_t sz, next;

		if (p + 8 > n) return n < cap ? WAV_TRUNC : WAV_BIG;
		sz = le32(b + p + 4);
		if (!memcmp(b + p, "fmt ", 4)) {
			unsigned tag, bits;

			if (sz < 16) return WAV_UNSUP;
			if (p + 8 + 16 > n) return n < cap ? WAV_TRUNC : WAV_BIG;
			tag = le16(b + p + 8);
			w->ch = le16(b + p + 10);
			w->rate = le32(b + p + 12);
			bits = le16(b + p + 22);
			if (tag == 0xfffe) {				/* extensible: the sub-format GUID starts with the tag */
				if (sz < 40) return WAV_UNSUP;
				if (p + 8 + 26 > n) return n < cap ? WAV_TRUNC : WAV_BIG;
				tag = le16(b + p + 8 + 24);
			}
			if (tag == 1 && bits == 16) w->kind = K_S16;
			else if (tag == 1 && bits == 8) w->kind = K_U8;
			else if (tag == 6 && bits == 8) w->kind = K_ALAW;
			else if (tag == 7 && bits == 8) w->kind = K_ULAW;
			else return WAV_UNSUP;
			if (w->ch < 1 || w->ch > 2 || w->rate < 1000 || w->rate > 192000) return WAV_UNSUP;
			have_fmt = 1;
		} else if (!memcmp(b + p, "data", 4)) {
			if (!have_fmt) return WAV_UNSUP;
			w->off = p + 8;
			w->streamed = (sz == 0xffffffffu || sz == 0x7fffffffu);	/* streamed header: until the end; size 0 is an empty clip */
			w->len = w->streamed ? 0 : sz;
			return WAV_OK;
		}
		next = (uint64_t)p + 8 + sz + (sz & 1);
		if (next > n) return n < cap ? WAV_TRUNC : WAV_BIG;
		p = (size_t)next;
	}
}

static void wav_header(uint8_t *h, unsigned rate, unsigned ch, uint32_t dlen)
{
	uint32_t br = rate * ch * 2;

	memcpy(h, "RIFF", 4); h[4] = (uint8_t)(dlen + 36); h[5] = (uint8_t)((dlen + 36) >> 8); h[6] = (uint8_t)((dlen + 36) >> 16); h[7] = (uint8_t)((dlen + 36) >> 24);
	memcpy(h + 8, "WAVEfmt ", 8);
	h[16] = 16; h[17] = h[18] = h[19] = 0;
	h[20] = 1; h[21] = 0;					/* PCM */
	h[22] = (uint8_t)ch; h[23] = 0;
	h[24] = (uint8_t)rate; h[25] = (uint8_t)(rate >> 8); h[26] = (uint8_t)(rate >> 16); h[27] = (uint8_t)(rate >> 24);
	h[28] = (uint8_t)br; h[29] = (uint8_t)(br >> 8); h[30] = (uint8_t)(br >> 16); h[31] = (uint8_t)(br >> 24);
	h[32] = (uint8_t)(ch * 2); h[33] = 0;
	h[34] = 16; h[35] = 0;
	memcpy(h + 36, "data", 4);
	h[40] = (uint8_t)dlen; h[41] = (uint8_t)(dlen >> 8); h[42] = (uint8_t)(dlen >> 16); h[43] = (uint8_t)(dlen >> 24);
}

/* ------------------------------------------------------------------ the sound device (ioctl layer) */

#ifdef PCM_FAKE
/* host test double: a playback device is a file that receives the S16 frames (+ ".params"), a capture device a file read */
static int hw_open(unsigned card, unsigned dev, int play, unsigned rate, unsigned ch)
{
	char path[300], pp[320];
	int fd;
	FILE *f;

	snprintf(path, sizeof path, "%s/pcmC%uD%u%c", snddir(), card, dev, play ? 'p' : 'c');
	fd = play ? open(path, O_WRONLY | O_CREAT | O_TRUNC | O_CLOEXEC, 0644) : open(path, O_RDONLY | O_CLOEXEC);
	if (fd < 0) return -1;
	snprintf(pp, sizeof pp, "%s.params", path);
	f = fopen(pp, "w");
	if (f) { fprintf(f, "rate=%u channels=%u\n", rate, ch); fclose(f); }
	return fd;
}
static long hw_write(int fd, const int16_t *buf, long frames, unsigned ch)
{
	long done = 0;

	while (done < frames) {
		ssize_t w = write(fd, buf + done * ch, (size_t)(frames - done) * ch * 2);
		if (w < 0) { if (errno == EINTR) { if (stop_sig) return done; continue; } return -errno; }
		done += (long)(w / (ssize_t)(ch * 2));
	}
	return done;
}
static long hw_read(int fd, int16_t *buf, long frames, unsigned ch)
{
	ssize_t r;

	for (;;) {
		r = read(fd, buf, (size_t)frames * ch * 2);
		if (r >= 0) return (long)(r / (ssize_t)(ch * 2));
		if (errno == EINTR) { if (stop_sig) return 0; continue; }
		return -errno;
	}
}
static void mark(const char *n)
{
	char p[320];
	int f;

	snprintf(p, sizeof p, "%s/%s", snddir(), n);
	f = open(p, O_WRONLY | O_CREAT | O_CLOEXEC, 0644);
	if (f >= 0) close(f);
}
static void hw_drain(int fd) { (void)fd; mark("drained"); }
static void hw_drop(int fd) { (void)fd; mark("dropped"); }
#else
static struct snd_mask *mask(struct snd_pcm_hw_params *p, int k) { return &p->masks[k - SNDRV_PCM_HW_PARAM_FIRST_MASK]; }
static struct snd_interval *iv(struct snd_pcm_hw_params *p, int k) { return &p->intervals[k - SNDRV_PCM_HW_PARAM_FIRST_INTERVAL]; }
static void mask_one(struct snd_mask *m, unsigned v) { memset(m, 0, sizeof *m); m->bits[v >> 5] = 1u << (v & 31); }
static void iv_one(struct snd_interval *i, unsigned v) { memset(i, 0, sizeof *i); i->min = i->max = v; i->integer = 1; }

/* open card/device for playback (play = 1) or capture, S16_LE interleaved with ch channels at rate; period and buffer
 * are left to the driver. Playback is prepared, capture prepared and started. -1 with errno on failure. */
static int hw_open(unsigned card, unsigned dev, int play, unsigned rate, unsigned ch)
{
	struct snd_pcm_hw_params p;
	char path[300];
	int fd, k, e;

	snprintf(path, sizeof path, "%s/pcmC%uD%u%c", snddir(), card, dev, play ? 'p' : 'c');
	fd = open(path, (play ? O_WRONLY : O_RDONLY) | O_CLOEXEC);
	if (fd < 0) return -1;
	memset(&p, 0, sizeof p);
	for (k = SNDRV_PCM_HW_PARAM_FIRST_MASK; k <= SNDRV_PCM_HW_PARAM_LAST_MASK; k++)
		memset(mask(&p, k), 0xff, sizeof(struct snd_mask));
	for (k = SNDRV_PCM_HW_PARAM_FIRST_INTERVAL; k <= SNDRV_PCM_HW_PARAM_LAST_INTERVAL; k++) {
		iv(&p, k)->min = 0;
		iv(&p, k)->max = ~0u;
	}
	p.rmask = ~0u;
	p.info = ~0u;
	mask_one(mask(&p, SNDRV_PCM_HW_PARAM_ACCESS), SNDRV_PCM_ACCESS_RW_INTERLEAVED);
	mask_one(mask(&p, SNDRV_PCM_HW_PARAM_FORMAT), SNDRV_PCM_FORMAT_S16_LE);
	mask_one(mask(&p, SNDRV_PCM_HW_PARAM_SUBFORMAT), SNDRV_PCM_SUBFORMAT_STD);
	iv_one(iv(&p, SNDRV_PCM_HW_PARAM_CHANNELS), ch);
	iv_one(iv(&p, SNDRV_PCM_HW_PARAM_RATE), rate);
	iv_one(iv(&p, SNDRV_PCM_HW_PARAM_SAMPLE_BITS), 16);
	iv_one(iv(&p, SNDRV_PCM_HW_PARAM_FRAME_BITS), 16 * ch);
	if (ioctl(fd, SNDRV_PCM_IOCTL_HW_PARAMS, &p) < 0 || ioctl(fd, SNDRV_PCM_IOCTL_PREPARE) < 0 ||
	    (!play && ioctl(fd, SNDRV_PCM_IOCTL_START) < 0)) {
		e = errno;
		close(fd);
		errno = e;
		return -1;
	}
	return fd;
}

/* all `frames` frames, blocking; an underrun is prepared again (the next write starts the stream). Frames done, or -errno. */
static long hw_write(int fd, const int16_t *buf, long frames, unsigned ch)
{
	long done = 0;
	int xr = 0;

	while (done < frames) {
		struct snd_xferi x;

		memset(&x, 0, sizeof x);
		x.buf = (void *)(buf + done * ch);
		x.frames = (snd_pcm_uframes_t)(frames - done);
		if (ioctl(fd, SNDRV_PCM_IOCTL_WRITEI_FRAMES, &x) == 0) { done += (long)x.result; xr = 0; continue; }
		if ((long)x.result > 0 && (long)x.result <= frames - done) done += (long)x.result;
		switch (errno) {
		case EINTR: if (stop_sig) return done; continue;
		case EAGAIN: usleep(2000); continue;
		case EPIPE:
		case ESTRPIPE:
			if (++xr > 8 || ioctl(fd, SNDRV_PCM_IOCTL_PREPARE) < 0) return -EPIPE;
			continue;
		default: return done ? done : -errno;
		}
	}
	return done;
}

/* up to `frames` frames (blocking: returns when they are all there); an overrun is prepared and started again */
static long hw_read(int fd, int16_t *buf, long frames, unsigned ch)
{
	int xr = 0;

	for (;;) {
		struct snd_xferi x;

		memset(&x, 0, sizeof x);
		x.buf = buf;
		x.frames = (snd_pcm_uframes_t)frames;
		if (ioctl(fd, SNDRV_PCM_IOCTL_READI_FRAMES, &x) == 0) return (long)x.result;
		(void)ch;
		switch (errno) {
		case EINTR: if (stop_sig) return 0; continue;
		case EAGAIN: usleep(2000); continue;
		case EPIPE:
		case ESTRPIPE:
			if (++xr > 8 || ioctl(fd, SNDRV_PCM_IOCTL_PREPARE) < 0 || ioctl(fd, SNDRV_PCM_IOCTL_START) < 0) return -EPIPE;
			continue;		/* some sound lost, going on */
		default: return -errno;
		}
	}
}
static void hw_drain(int fd) { ioctl(fd, SNDRV_PCM_IOCTL_DRAIN); }
static void hw_drop(int fd) { ioctl(fd, SNDRV_PCM_IOCTL_DROP); }
#endif

/* ------------------------------------------------------------------ aplay / arecord */

struct opts {
	int quiet, type;		/* type: 0 auto, 1 raw, 2 wav */
	const char *dev, *file;
	int kind;
	unsigned rate, ch, dur;
	int have_fmt, have_rate, have_ch;
};

/* "hw:0,0" "plughw:0,0" "hw:0" "default": card, device, plug. 0 = ok */
static int parse_dev(const char *s, unsigned *card, unsigned *dev, int *plug)
{
	const char *p;
	char *e;
	unsigned long v;

	*card = 0; *dev = 0; *plug = 0;
	if (!strcmp(s, "default")) { *plug = 1; return 0; }
	if (!strncmp(s, "plughw:", 7)) { *plug = 1; p = s + 7; }
	else if (!strncmp(s, "hw:", 3)) p = s + 3;
	else return -1;
	if (*p < '0' || *p > '9') return -1;
	v = strtoul(p, &e, 10);
	if (v > 31) return -1;
	*card = (unsigned)v;
	if (*e == ',') {
		p = e + 1;
		if (*p < '0' || *p > '9') return -1;
		v = strtoul(p, &e, 10);
		if (v > 31) return -1;
		*dev = (unsigned)v;
	}
	return *e ? -1 : 0;
}

/* an unsigned number made of digits only (aplay accepts more: that is the real tool's) */
static int num(const char *s, unsigned *out, unsigned max)
{
	unsigned long v;

	if (!all_digits(s) || strlen(s) > 9) return -1;
	v = strtoul(s, NULL, 10);
	if (v > max) return -1;
	*out = (unsigned)v;
	return 0;
}

/* 0 ok, -1 not supported (why filled in) */
static int parse_pcm(int argc, char **argv, int rec, struct opts *o, char *why, size_t wn)
{
	int i;

	memset(o, 0, sizeof *o);
	o->dev = "default";
	o->kind = K_U8; o->rate = 8000; o->ch = 1;		/* the defaults of aplay and arecord */
	for (i = 1; i < argc; i++) {
		const char *a = argv[i];
		const char *val = NULL;
		char opt;

		if (a[0] != '-' || !a[1]) break;			/* FILE or - */
		if (!strcmp(a, "--")) { i++; break; }
		if (a[1] == '-') { snprintf(why, wn, "option %s not supported", a); return -1; }
		/* clusters of flags (-q) and attached values (-Dhw:0,0, -r8000) */
		for (a++; *a; a++) {
			opt = *a;
			if (opt == 'q') { o->quiet = 1; continue; }
			if (!strchr("Dtfrcd", opt)) { snprintf(why, wn, "option -%c not supported", opt); return -1; }
			if (a[1]) val = a + 1;
			else if (i + 1 < argc) val = argv[++i];
			else { snprintf(why, wn, "option -%c without a value", opt); return -1; }
			switch (opt) {
			case 'D': o->dev = val; break;
			case 't':
				if (!strcmp(val, "raw")) o->type = 1;
				else if (!strcmp(val, "wav")) o->type = 2;
				else { snprintf(why, wn, "file type %s not supported", val); return -1; }
				break;
			case 'f':
				o->kind = kind_of(val);
				if (o->kind < 0 || (rec && o->kind != K_S16)) { snprintf(why, wn, "format %s not supported", val); return -1; }
				o->have_fmt = 1;
				break;
			case 'r': {
				unsigned r;
				if (num(val, &r, 192000) || !r) { snprintf(why, wn, "rate %s not supported", val); return -1; }
				o->rate = r < 300 ? r * 1000 : r;		/* aplay: 8 means 8000 */
				o->have_rate = 1;
				break;
			}
			case 'c':
				if (num(val, &o->ch, 2) || o->ch < 1) { snprintf(why, wn, "channels %s not supported", val); return -1; }
				o->have_ch = 1;
				break;
			case 'd':
				if (num(val, &o->dur, 86400)) { snprintf(why, wn, "duration %s not supported", val); return -1; }
				break;
			}
			break;						/* the value took the rest of this argument */
		}
	}
	if (i < argc) o->file = argv[i++];
	if (i < argc) { snprintf(why, wn, "more than one file"); return -1; }
	if (o->file && !strcmp(o->file, "-")) o->file = NULL;
	{
		unsigned c, d;
		int p;
		if (parse_dev(o->dev, &c, &d, &p)) { snprintf(why, wn, "device %s not supported", o->dev); return -1; }
	}
	if (!rec && !o->file && o->type == 0) { snprintf(why, wn, "standard input without -t"); return -1; }
	return 0;
}

static int errtext(const char *prog, const char *what, int e)
{
	fprintf(stderr, "%s: %s: %s\n", prog, what, strerror(e));
	return 1;
}

static int sig_exit(void) { return stop_sig ? 128 + stop_sig : 0; }

static int do_aplay(int argc, char **argv)
{
	struct opts o;
	char why[100];
	unsigned card, dev, dch, fsz, rate, ch;
	int plug, in = 0, fd, kind, rc = 0, wavin = 0, bounded = 0, eof = 0;
	uint8_t hdr[4096], buf[4096 + 8];
	int16_t out[2048];
	size_t hn = 0, have = 0;
	uint64_t left = 0, maxframes = 0, played = 0;	/* bytes of the data chunk still to read; frames to play at most / played */
	struct wavinfo w;

	if (parse_pcm(argc, argv, 0, &o, why, sizeof why)) return fallback("aplay", argv, why);
	parse_dev(o.dev, &card, &dev, &plug);
	kind = o.kind; rate = o.rate; ch = o.ch;
	if (o.file) {
		in = open(o.file, O_RDONLY | O_CLOEXEC);
		if (in < 0) return errtext("aplay", o.file, errno);
	}
	install_signals();
	if (o.type != 1) {				/* auto or wav: look at the header first */
		int st;

		while (hn < sizeof hdr) {
			ssize_t r = read(in, hdr + hn, sizeof hdr - hn);
			if (r < 0 && errno == EINTR) { if (stop_sig) return sig_exit(); continue; }
			if (r <= 0) break;
			hn += (size_t)r;
		}
		st = wav_parse(hdr, hn, sizeof hdr, &w);
		if (st == WAV_OK) {
			wavin = 1; kind = w.kind; rate = w.rate; ch = w.ch;
			have = hn - w.off;
			memcpy(buf, hdr + w.off, have);
			if (!w.streamed) { bounded = 1; left = w.len; if (have > left) have = (size_t)left; left -= have; }
		} else if (st == WAV_NOT_WAV && o.type == 0) {
			have = hn;			/* raw data with the defaults of aplay: what was read is the start of it */
			memcpy(buf, hdr, have);
		} else if (st == WAV_UNSUP || st == WAV_BIG) {
			if (o.file) { close(in); return fallback("aplay", argv, st == WAV_BIG ? "WAV header too long" : "WAV format not supported"); }
			fprintf(stderr, "aplay: WAV format not supported\n");
			return 1;
		} else {
			fprintf(stderr, "aplay: %s: %s\n", o.file ? o.file : "stdin", st == WAV_TRUNC ? "truncated WAV header" : "not a RIFF/WAVE file");
			if (o.file) close(in);
			return 1;
		}
	}
	dch = (plug && ch == 1) ? 2 : ch;
	fsz = kind_bytes(kind) * ch;
	if (o.dur) maxframes = (uint64_t)o.dur * rate;
	fd = hw_open(card, dev, 1, rate, dch);
	if (fd < 0) {
		int e = errno;

		if (e == EINVAL && o.file) { close(in); return fallback("aplay", argv, "the device refused the parameters"); }
		return errtext("aplay", "audio open error", e);
	}
	for (;;) {
		size_t frames;
		long wr;

		while (have < 2048 && !eof && !stop_sig) {	/* top up to a chunk */
			size_t want = 2048 - have;
			ssize_t r;

			if (bounded && want > left) want = (size_t)left;
			if (!want) { eof = 1; break; }
			r = read(in, buf + have, want);
			if (r < 0 && errno == EINTR) continue;
			if (r <= 0) { eof = 1; break; }
			have += (size_t)r;
			if (bounded) left -= (uint64_t)r;
		}
		if (stop_sig) break;
		frames = have / fsz;
		if (frames > 1024) frames = 1024;
		if (!frames) break;
		if (maxframes && played + frames > maxframes) frames = (size_t)(maxframes - played);
		if (!frames) break;
		convert(buf, frames, kind, ch, dch, out);
		wr = hw_write(fd, out, (long)frames, dch);
		if (wr < 0) { rc = errtext("aplay", "write error", (int)-wr); break; }
		if ((size_t)wr < frames) break;			/* interrupted */
		played += frames;
		have -= frames * fsz;
		memmove(buf, buf + frames * fsz, have);
		if (maxframes && played >= maxframes) break;
	}
	if (stop_sig || rc) hw_drop(fd);
	else {
		hw_drain(fd);
		if (stop_sig) hw_drop(fd);		/* SIGTERM during the drain: drop what is left */
	}
	close(fd);
	if (o.file) close(in);
	(void)wavin;
	return rc ? rc : sig_exit();
}

static int do_arecord(int argc, char **argv)
{
	struct opts o;
	char why[100];
	unsigned card, dev;
	int plug, fd, out = 1, rc = 0, isfile = 0, wav;
	int16_t buf[1024];
	uint64_t total = 0, maxframes = 0;
	unsigned chunk;

	if (parse_pcm(argc, argv, 1, &o, why, sizeof why)) return fallback("arecord", argv, why);
	parse_dev(o.dev, &card, &dev, &plug);
	if (o.kind != K_S16) return fallback("arecord", argv, "format U8 (the default without -f) not supported");
	wav = o.type == 2;
	install_signals();
	fd = hw_open(card, dev, 0, o.rate, o.ch);
	if (fd < 0) {
		int e = errno;
		if (e == EINVAL) return fallback("arecord", argv, "the device refused the parameters");
		return errtext("arecord", "audio open error", e);
	}
	if (o.file) {
		out = open(o.file, O_WRONLY | O_CREAT | O_TRUNC | O_CLOEXEC, 0644);
		if (out < 0) { rc = errtext("arecord", o.file, errno); hw_drop(fd); close(fd); return rc; }
		isfile = 1;
	}
	if (o.dur) maxframes = (uint64_t)o.dur * o.rate;
	if (wav) {
		uint8_t h[44];
		wav_header(h, o.rate, o.ch, maxframes ? (uint32_t)(maxframes * o.ch * 2) : 0x7fffffffu - 36);
		if (write(out, h, sizeof h) != (ssize_t)sizeof h) { rc = errtext("arecord", "write error", errno); goto done; }
	}
	chunk = 256;					/* frames: the driver's 512-byte period, mono */
	while (!stop_sig && (!maxframes || total < maxframes)) {
		long n, want = chunk;
		size_t bytes, off = 0;

		if (maxframes && (uint64_t)want > maxframes - total) want = (long)(maxframes - total);
		n = hw_read(fd, buf, want, o.ch);
		if (n < 0) { rc = errtext("arecord", "read error", (int)-n); break; }
		if (n == 0) break;			/* interrupted, or the end of a test input */
		bytes = (size_t)n * o.ch * 2;
		while (off < bytes) {
			ssize_t w = write(out, (uint8_t *)buf + off, bytes - off);
			if (w < 0) {
				if (errno == EINTR) { if (stop_sig) break; continue; }
				if (errno == EPIPE) { stop_sig = SIGPIPE; goto finish; }	/* the reader went away: a normal end */
				rc = errtext("arecord", "write error", errno);
				goto finish;
			}
			off += (size_t)w;
		}
		total += (uint64_t)n;
	}
finish:
	if (wav && isfile && !maxframes) {		/* a file: the real sizes */
		uint8_t h[44];
		wav_header(h, o.rate, o.ch, (uint32_t)(total * o.ch * 2));
		if (pwrite(out, h, sizeof h, 0) < 0) { /* the header keeps its "endless" sizes */ }
	}
done:
	hw_drop(fd);
	close(fd);
	if (isfile) close(out);
	if (stop_sig == SIGPIPE) return rc;
	return rc ? rc : sig_exit();
}

/* ------------------------------------------------------------------ amixer */

#define MAXV 128
struct elem {
	unsigned numid, iface, index, type, access, count, items;
	char name[44];
	long min, max, step;
	long val[MAXV];
};

enum { T_BOOL = 1, T_INT = 2, T_ENUM = 3 };	/* the kernel's SNDRV_CTL_ELEM_TYPE_* */

#ifdef PCM_FAKE
/* the fake mixer: SNDDIR/controlC<card>, one control per line: numid|iface|name|type|count|min|max|step|v,v,... */
static struct elem fake[64];
static int nfake;
static char fakepath[300];

static int ctl_open(unsigned card)
{
	FILE *f;
	char line[600];

	snprintf(fakepath, sizeof fakepath, "%s/controlC%u", snddir(), card);
	f = fopen(fakepath, "r");
	if (!f) return -1;
	while (nfake < 64 && fgets(line, sizeof line, f)) {
		struct elem *e = &fake[nfake];
		char *p[9], *s = line, *vs, *nl = strchr(line, '\n');
		int k;

		if (nl) *nl = 0;
		for (k = 0; k < 9; k++) { p[k] = s; s = strchr(s, '|'); if (!s) break; *s++ = 0; }
		if (k < 8) continue;
		memset(e, 0, sizeof *e);
		e->numid = (unsigned)atoi(p[0]); e->iface = (unsigned)atoi(p[1]);
		snprintf(e->name, sizeof e->name, "%s", p[2]);
		e->type = (unsigned)atoi(p[3]); e->count = (unsigned)atoi(p[4]);
		e->min = atol(p[5]); e->max = atol(p[6]); e->step = atol(p[7]);
		e->access = 3;
		vs = p[8];
		for (k = 0; (unsigned)k < e->count && vs && *vs; k++) { e->val[k] = atol(vs); vs = strchr(vs, ','); if (vs) vs++; }
		nfake++;
	}
	fclose(f);
	return 3;
}
static struct elem *fake_find(struct elem *e)
{
	int i;

	for (i = 0; i < nfake; i++)
		if (e->numid ? fake[i].numid == e->numid : (fake[i].iface == e->iface && !strcmp(fake[i].name, e->name) && fake[i].index == e->index))
			return &fake[i];
	return NULL;
}
static int ctl_info(int fd, struct elem *e) { struct elem *f = fake_find(e); (void)fd; if (!f) { errno = ENOENT; return -1; } *e = *f; return 0; }
static int ctl_read(int fd, struct elem *e) { return ctl_info(fd, e); }
static int ctl_write(int fd, struct elem *e)
{
	struct elem *f = fake_find(e);
	FILE *o;
	int i;
	unsigned k;

	(void)fd;
	if (!f) { errno = ENOENT; return -1; }
	memcpy(f->val, e->val, sizeof f->val);
	o = fopen(fakepath, "w");
	if (!o) return -1;
	for (i = 0; i < nfake; i++) {
		fprintf(o, "%u|%u|%s|%u|%u|%ld|%ld|%ld|", fake[i].numid, fake[i].iface, fake[i].name, fake[i].type, fake[i].count, fake[i].min, fake[i].max, fake[i].step);
		for (k = 0; k < fake[i].count; k++) fprintf(o, "%s%ld", k ? "," : "", fake[i].val[k]);
		fprintf(o, "\n");
	}
	fclose(o);
	return 0;
}
static unsigned ctl_count(int fd) { (void)fd; return (unsigned)nfake; }
static int ctl_nth(int fd, unsigned n, struct elem *e) { (void)fd; if (n >= (unsigned)nfake) return -1; *e = fake[n]; return 0; }
static void ctl_item(int fd, struct elem *e, unsigned i, char *name, size_t nn) { (void)fd; (void)e; snprintf(name, nn, "item%u", i); }
#else
static int ctl_open(unsigned card)
{
	char path[300];

	snprintf(path, sizeof path, "%s/controlC%u", snddir(), card);
	return open(path, O_RDWR | O_CLOEXEC);
}
static void to_id(const struct elem *e, struct snd_ctl_elem_id *id)
{
	memset(id, 0, sizeof *id);
	id->numid = e->numid;
	if (!e->numid) {
		id->iface = (int)e->iface;
		snprintf((char *)id->name, sizeof id->name, "%s", e->name);
		id->index = e->index;
	}
}
static int ctl_info(int fd, struct elem *e)
{
	struct snd_ctl_elem_info i;

	memset(&i, 0, sizeof i);
	to_id(e, &i.id);
	if (ioctl(fd, SNDRV_CTL_IOCTL_ELEM_INFO, &i) < 0) return -1;
	e->numid = i.id.numid; e->iface = (unsigned)i.id.iface; e->index = i.id.index;
	snprintf(e->name, sizeof e->name, "%s", (const char *)i.id.name);
	e->type = (unsigned)i.type; e->access = i.access; e->count = i.count;
	e->min = e->max = e->step = 0; e->items = 0;
	if (i.type == SNDRV_CTL_ELEM_TYPE_INTEGER) { e->min = (long)i.value.integer.min; e->max = (long)i.value.integer.max; e->step = (long)i.value.integer.step; }
	if (i.type == SNDRV_CTL_ELEM_TYPE_ENUMERATED) e->items = i.value.enumerated.items;
	if (e->count > MAXV) e->count = MAXV;
	return 0;
}
static int ctl_read(int fd, struct elem *e)
{
	struct snd_ctl_elem_value v;
	unsigned k;

	memset(&v, 0, sizeof v);
	v.id.numid = e->numid;
	if (ioctl(fd, SNDRV_CTL_IOCTL_ELEM_READ, &v) < 0) return -1;
	for (k = 0; k < e->count; k++)
		e->val[k] = e->type == T_ENUM ? (long)v.value.enumerated.item[k] : (long)v.value.integer.value[k];
	return 0;
}
static int ctl_write(int fd, struct elem *e)
{
	struct snd_ctl_elem_value v;
	unsigned k;

	memset(&v, 0, sizeof v);
	v.id.numid = e->numid;
	for (k = 0; k < e->count; k++) {
		if (e->type == T_ENUM) v.value.enumerated.item[k] = (unsigned)e->val[k];
		else v.value.integer.value[k] = e->val[k];
	}
	return ioctl(fd, SNDRV_CTL_IOCTL_ELEM_WRITE, &v);
}
static unsigned ctl_count(int fd)
{
	struct snd_ctl_elem_list l;

	memset(&l, 0, sizeof l);
	if (ioctl(fd, SNDRV_CTL_IOCTL_ELEM_LIST, &l) < 0) return 0;
	return l.count;
}
/* the n-th control (numids are not always contiguous: the list gives them) */
static int ctl_nth(int fd, unsigned n, struct elem *e)
{
	struct snd_ctl_elem_list l;
	struct snd_ctl_elem_id *ids;
	unsigned total = ctl_count(fd);
	int r = -1;

	if (n >= total || total > 4096) return -1;
	ids = calloc(total, sizeof *ids);
	if (!ids) return -1;
	memset(&l, 0, sizeof l);
	l.space = total; l.pids = ids;
	if (ioctl(fd, SNDRV_CTL_IOCTL_ELEM_LIST, &l) == 0 && n < l.used) {
		memset(e, 0, sizeof *e);
		e->numid = ids[n].numid;
		r = ctl_info(fd, e);
	}
	free(ids);
	return r;
}
static void ctl_item(int fd, struct elem *e, unsigned i, char *name, size_t nn)
{
	struct snd_ctl_elem_info inf;

	memset(&inf, 0, sizeof inf);
	inf.id.numid = e->numid;
	inf.value.enumerated.item = i;
	if (ioctl(fd, SNDRV_CTL_IOCTL_ELEM_INFO, &inf) == 0) snprintf(name, nn, "%s", inf.value.enumerated.name);
	else snprintf(name, nn, "?");
}
#endif

static const char *tname(unsigned t)
{
	static const char *n[] = { "NONE", "BOOLEAN", "INTEGER", "ENUMERATED", "BYTES", "IEC958", "INTEGER64" };
	return t < 7 ? n[t] : "UNKNOWN";
}
static const char *iname(unsigned i)
{
	static const char *n[] = { "CARD", "HWDEP", "MIXER", "PCM", "RAWMIDI", "TIMER", "SEQUENCER" };
	return i < 7 ? n[i] : "UNKNOWN";
}

/* the access string of amixer: r w i v l R W C */
static void access_str(unsigned a, char *s)
{
	s[0] = a & 1 ? 'r' : '-';
	s[1] = a & 2 ? 'w' : '-';
	s[2] = a & (1u << 8) ? 'i' : '-';
	s[3] = a & 4 ? 'v' : '-';
	s[4] = a & (1u << 9) ? 'l' : '-';
	s[5] = a & 16 ? 'R' : '-';
	s[6] = a & 32 ? 'W' : '-';
	s[7] = a & 64 ? 'C' : '-';
	s[8] = 0;
}

static void show_id(const struct elem *e)
{
	printf("numid=%u,iface=%s,name='%s'", e->numid, iname(e->iface), e->name);
	if (e->index) printf(",index=%u", e->index);
	printf("\n");
}

/* amixer's layout: id, "; type=...", then ": values=..." (cset, cget, contents) */
static void show_full(int fd, struct elem *e, int values)
{
	char ac[9];
	unsigned k;

	show_id(e);
	access_str(e->access, ac);
	printf("  ; type=%s,access=%s,values=%u", tname(e->type), ac, e->count);
	if (e->type == T_INT) printf(",min=%ld,max=%ld,step=%ld", e->min, e->max, e->step);
	if (e->type == T_ENUM) printf(",items=%u", e->items);
	printf("\n");
	if (e->type == T_ENUM)
		for (k = 0; k < e->items && k < 64; k++) {
			char nm[64];
			ctl_item(fd, e, k, nm, sizeof nm);
			printf("  ; Item #%u '%s'\n", k, nm);
		}
	if (!values) return;
	printf("  : values=");
	for (k = 0; k < e->count; k++) {
		if (e->type == T_BOOL) printf("%s%s", k ? "," : "", e->val[k] ? "on" : "off");
		else printf("%s%ld", k ? "," : "", e->val[k]);
	}
	printf("\n");
}

/* "numid=3" | "name='X'" | "iface=MIXER,name='X',index=1" (quotes are often gone: the shell took them). 0 = ok */
static int parse_id(const char *s, struct elem *e)
{
	char buf[200], *p = buf;

	memset(e, 0, sizeof *e);
	e->iface = 2;					/* MIXER */
	snprintf(buf, sizeof buf, "%s", s);
	while (*p) {
		char *k = p, *v, q = 0;

		v = strchr(p, '=');
		if (!v) return -1;
		*v++ = 0;
		if (*v == '\'' || *v == '"') q = *v++;
		p = v;
		if (q) { while (*p && *p != q) p++; if (!*p) return -1; *p++ = 0; if (*p == ',') p++; else if (*p) return -1; }
		else if (!strcmp(k, "name")) {		/* unquoted name: runs to the end (it may hold commas), or to ,index= / ,iface= */
			char *c, *cut = NULL;
			for (c = v; *c; c++)
				if (*c == ',' && (!strncmp(c + 1, "index=", 6) || !strncmp(c + 1, "iface=", 6) || !strncmp(c + 1, "numid=", 6))) { cut = c; break; }
			if (cut) { *cut = 0; p = cut + 1; } else p = v + strlen(v);
		} else { while (*p && *p != ',') p++; if (*p) *p++ = 0; }
		if (!strcmp(k, "numid")) { if (num(v, &e->numid, 65535)) return -1; }
		else if (!strcmp(k, "name")) { if (strlen(v) >= sizeof e->name) return -1; memcpy(e->name, v, strlen(v) + 1); }
		else if (!strcmp(k, "index")) { if (num(v, &e->index, 65535)) return -1; }
		else if (!strcmp(k, "iface")) {
			unsigned i;
			for (i = 0; i < 7; i++) if (!strcasecmp(v, iname(i))) break;
			if (i == 7) return -1;
			e->iface = i;
		} else return -1;
	}
	return e->numid || e->name[0] ? 0 : -1;
}

/* values of cset into e->val (count known); 0 ok, -1 not supported. Fewer values than channels: the last one repeats. */
static int parse_values(const char *s, struct elem *e)
{
	unsigned k = 0;
	char buf[400], *p, *tok, *save = NULL;
	long last = 0;

	snprintf(buf, sizeof buf, "%s", s);
	for (tok = strtok_r(buf, ",", &save); tok && k < e->count; tok = strtok_r(NULL, ",", &save), k++) {
		char *end;
		long v;

		if (e->type == T_BOOL) {
			if (!strcasecmp(tok, "on") || !strcasecmp(tok, "true") || !strcasecmp(tok, "yes") || !strcmp(tok, "1")) v = 1;
			else if (!strcasecmp(tok, "off") || !strcasecmp(tok, "false") || !strcasecmp(tok, "no") || !strcmp(tok, "0")) v = 0;
			else return -1;
		} else if (e->type == T_INT || e->type == T_ENUM) {
			int neg = 0;
			p = tok;
			if (*p == '-') { neg = 1; p++; }
			if (*p < '0' || *p > '9') return -1;
			v = strtol(p, &end, 10);
			if (neg) v = -v;
			if (*end == '%') {
				if (e->type != T_INT || end[1]) return -1;
				if (v > 100) v = 100;		/* before the multiplication: no overflow */
				if (v < 0) v = 0;
				v = e->min + (v * (e->max - e->min) + 50) / 100;
			} else if (*end) return -1;
			if (e->type == T_INT) { if (v < e->min) v = e->min; if (v > e->max) v = e->max; }
		} else return -1;
		e->val[k] = last = v;
	}
	if (!k) return -1;
	for (; k < e->count; k++) e->val[k] = last;
	return 0;
}

static int do_amixer(int argc, char **argv)
{
	int i, quiet = 0, fd, rc = 0;
	unsigned card = 0, dev, a;
	int plug;
	const char *cmd, *devs = "default", *why = NULL;
	char whyb[100];
	struct elem e;

	for (i = 1; i < argc; i++) {
		const char *s = argv[i];

		if (s[0] != '-' || !s[1]) break;
		if (!strcmp(s, "-q")) quiet = 1;
		else if (!strcmp(s, "-D") && i + 1 < argc) devs = argv[++i];
		else if (!strcmp(s, "-c") && i + 1 < argc) {
			if (num(argv[++i], &card, 31)) return fallback("amixer", argv, "card number not supported");
			devs = NULL;
		} else { snprintf(whyb, sizeof whyb, "option %s not supported", s); return fallback("amixer", argv, whyb); }
	}
	if (devs) {
		if (parse_dev(devs, &card, &dev, &plug)) { snprintf(whyb, sizeof whyb, "device %s not supported", devs); return fallback("amixer", argv, whyb); }
		(void)dev; (void)plug;
	}
	if (i >= argc) return fallback("amixer", argv, "no command (simple controls)");
	cmd = argv[i++];
	if (strcmp(cmd, "cset") && strcmp(cmd, "cget") && strcmp(cmd, "controls") && strcmp(cmd, "contents")) {
		snprintf(whyb, sizeof whyb, "command %s not supported", cmd);
		return fallback("amixer", argv, whyb);
	}
	/* check what can be checked before the device is touched: a value we cannot parse goes to the real tool untouched */
	if (!strcmp(cmd, "cset") || !strcmp(cmd, "cget")) {
		if (i >= argc || parse_id(argv[i], &e)) return fallback("amixer", argv, "control identifier not supported");
	}
	fd = ctl_open(card);
	if (fd < 0) { fprintf(stderr, "amixer: Control hw:%u open error: %s\n", card, strerror(errno)); return 1; }
	if (!strcmp(cmd, "controls") || !strcmp(cmd, "contents")) {
		unsigned n = ctl_count(fd);

		for (a = 0; a < n; a++) {
			if (ctl_nth(fd, a, &e)) continue;
			if (!strcmp(cmd, "controls")) show_id(&e);
			else { ctl_read(fd, &e); show_full(fd, &e, 1); }
		}
		return 0;
	}
	if (ctl_info(fd, &e) < 0) {
		fprintf(stderr, "amixer: Cannot find the given element from control hw:%u\n", card);
		return 1;
	}
	if (e.count > MAXV) e.count = MAXV;
	if (!strcmp(cmd, "cset") && i + 1 < argc) {
		if (e.type != T_BOOL && e.type != T_INT && e.type != T_ENUM) why = "control type not supported";
		else if (parse_values(argv[i + 1], &e)) why = "value not supported";
		if (why) { close(fd); return fallback("amixer", argv, why); }
		if (ctl_write(fd, &e) < 0) { fprintf(stderr, "amixer: Control hw:%u element write error: %s\n", card, strerror(errno)); close(fd); return 1; }
	}
	if (ctl_read(fd, &e) < 0) { fprintf(stderr, "amixer: Control hw:%u element read error: %s\n", card, strerror(errno)); rc = 1; }
	else if (!quiet) show_full(fd, &e, 1);
	close(fd);
	return rc;
}

/* ------------------------------------------------------------------ entry */

#ifdef PCM_FAKE
static int do_wavinfo(const char *path)
{
	uint8_t b[4096];
	struct wavinfo w;
	int fd = open(path, O_RDONLY), st;
	ssize_t n;
	static const char *kn[] = { "S16_LE", "U8", "S8", "A_LAW", "MU_LAW" };

	if (fd < 0) return 2;
	n = read(fd, b, sizeof b);
	close(fd);
	st = wav_parse(b, n < 0 ? 0 : (size_t)n, sizeof b, &w);
	if (st == WAV_OK) { printf("ok format=%s rate=%u channels=%u offset=%zu length=%llu\n", kn[w.kind], w.rate, w.ch, w.off, (unsigned long long)w.len); return 0; }
	printf("%s\n", st == WAV_NOT_WAV ? "not-wav" : st == WAV_TRUNC ? "truncated" : st == WAV_BIG ? "too-big" : "unsupported");
	return 1;
}
#endif

int main(int argc, char **argv)
{
	const char *name = base(argv[0]);

	if (strcmp(name, "aplay") && strcmp(name, "arecord") && strcmp(name, "amixer")) {
		/* tc100-pcm aplay|arecord|amixer ARGS (tests, and a quick look on the camera) */
#ifdef PCM_FAKE
		if (argc == 3 && !strcmp(argv[1], "wavinfo")) return do_wavinfo(argv[2]);
#endif
		if (argc < 2 || (strcmp(argv[1], "aplay") && strcmp(argv[1], "arecord") && strcmp(argv[1], "amixer"))) {
			fprintf(stderr, "usage: aplay|arecord|amixer [options] (tc100-pcm, see src/pcm/pcm.c)\n");
			return 2;
		}
		argv++; argc--;
		name = argv[0];
	}
	if (use_real_switch()) {
		/* PCM_ALSA_UTILS=1: the real tools. Without them on this system, say so once and go on with this program. */
		char **copy = malloc(((size_t)argc + 1) * sizeof *copy);
		if (copy) {
			memcpy(copy, argv, ((size_t)argc + 1) * sizeof *copy);
			exec_real(name, copy);
			free(copy);
		}
		log_once(name, "PCM_ALSA_UTILS=1 but no real tool installed, using tc100-pcm");
	}
	if (!strcmp(name, "aplay")) return do_aplay(argc, argv);
	if (!strcmp(name, "arecord")) return do_arecord(argc, argv);
	return do_amixer(argc, argv);
}
