/* tc100_rtsp: RTSP/H.264 or H.265 server for the TECKIN TC100 on Linux 6.6.
 *
 * Capture (V4L2, 1080p NV12) -> vendor H.264 encoder control library on the free libakuio + ak39_venc driver
 * -> RTP (RFC 6184, packetization-mode 1, FU-A) over RTSP: TCP interleaved or UDP unicast.
 * The select() loop of the main thread serves the V4L2 device, the listening socket, the clients and the microphone;
 * the other threads are the recorder's card writer (rec.c: an SD card can stall a write for seconds) and, with
 * RTSP_SENDER_THREAD=1, the sender (see "sender thread" below).
 * The GOP being encoded is cached so that a new client starts immediately on the last IDR frame.
 *
 * Two streams: main 1920x1080 (or 1280x720, RTSP_WIDTH) and a 640x360 sub-stream (second encoder channel, fed from the scaled picture that
 * also makes the web UI's stream.jpg). Paths with "video1" in them, or starting with /ch1 or /sub, serve the
 * sub-stream; every other path the main stream (also the sub paths when the sub-stream is off or did not open).
 * Sound: the microphone (read by this process, acap.c, or an arecord child with RTSP_ALSA_DIRECT=0: the only ALSA capture
 * reader) feeds the RTSP audio track, the recordings (rec.c, REC_AUDIO), the sound level and the web UI's Listen button
 * (alisten.c: FIFOs); a client that asks for the ONVIF backchannel
 * (go2rtc, Frigate, Home Assistant) can play its sound on the speaker (talk.c, RTSP_LITE_TALK, password required).
 * Also here: the web UI pictures (hardware JPEG), motion detection with ignored zones (/tmp/rec_control), the
 * microphone level for the sound detection (/var/run/sound_level) and the local recording (rec.c, fragmented MP4 files
 * on the SD card). Settings are read from /mnt/config while running (boot.conf, rtspserver.conf, isp_tune.conf,
 * sound_detection.conf, motion_zones.conf, frigate_live.conf).
 * AU-09 (audit 2026-12-03): the validated switches are on unless their variable starts with '0' (RTSP_ALSA_DIRECT,
 * RTSP_AUDIO_HPF, RTSP_AUDIO_AGC, RTSP_AUDIO_DUCK, RTSP_ABR, RTSP_MD_ENC, RTSP_REC_AAC, RTSP_NIGHTSTYLE,
 * RTSP_LOWLIGHT_FPS): the defaults are here, not in rtsp-launch.sh, so a start by hand or by v3/dev/try-rtsp.sh runs
 * the same chain as the camera. rtsp-launch.sh passes =0 for what daynight.conf turns off; rtsp.env may set =0.
 *
 * usage: tc100_rtsp [-c h264|h265] [-p PORT] [-b KBPS] [-f FPS] [-q QMIN] [-Q QMAX] [-d VIDEODEV] [-L LIBDIR] [-A libakuio.so]
 *            [-u USER] [-w PASSWORD_FILE]   (Digest or Basic when the file holds a password)
 *            [-a 0|1 audio track] [-s 0|1 sub-stream] [-C h264|h265 sub codec] [-B KBPS sub bit rate]
 *            [-R RECORD_DIR (/mnt/DCIM)] [-S SOUND_LEVEL_FILE (/var/run/sound_level)]
 */
#define _GNU_SOURCE
#include <arpa/inet.h>
#include <dlfcn.h>
#include <errno.h>
#include <stdarg.h>
#include <fcntl.h>
#ifndef TC100_HOST_TEST
#include <linux/videodev2.h>
#endif
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <sys/select.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/uio.h>
#include <sys/wait.h>
#include <sys/resource.h>
#include <time.h>
#include <unistd.h>

#include "../libakuio/ak39_venc.h"
#include "alisten.h"
#include "livemp4.h"
#include "clip.h"
#include "jpeg_hw.h"
#include "freeenc.h"
#include "rec.h"
#include "talk.h"
#include "acap.h"
#include "adsp.h"
#include "aec.h"
#include "util.h"
#include "sndq.h"

/* main picture: 1920x1080, or 1280x720 with RTSP_WIDTH=1280 RTSP_HEIGHT=720 (rtspserver.conf [0] width / height, read
 * by rtsp-launch.sh) on a kernel whose ISP scales the main channel (ak39_vi.main_scale, patch 0016). Both are whole
 * multiples of the 640x360 sub picture and of the 64x36 motion grid. */
static int W = 1920, H = 1080;
#define SW 640		/* sub-stream, stored in the V4L2 buffer after the main picture */
#define SH 360
#define MAXCLI 4
#define CLI_AUTH_S 30		/* a connection that never completes an authenticated request (OPTIONS alone does not count) */
#define CLI_IDLE_S 60		/* an authenticated client that does not play and sends nothing */
#define CLI_UDP_S 90		/* a UDP client (it plays or not) that sends no accepted request for this long: RTCP over UDP is not read */
#define SESS_TO_S 60		/* announced in the SETUP reply, "Session: <id>;timeout=60" (RFC 2326: the client must send a request within it) */
#define STR_(x) #x
#define STR(x) STR_(x)
static int idle_s = CLI_IDLE_S, idle_udp_s = CLI_UDP_S;	/* TC100_TEST_IDLE_S / TC100_TEST_UDP_S change them in the host test build only */
#define RTP_PAYLOAD 1400
#define CACHE_MAX (1536 * 1024)
#define CACHE_MAX_SUB (384 * 1024)
#define CACHE_FRAMES 128
#define QMAX_DEF (384 * 1024)	/* per-client output queue limit: about 2 s at 1.6 Mbit/s (was 768 KB; RTSP_QMAX=768 restores it) */
#define QMIN (64 * 1024)	/* what a drained queue is cut back to (at least) */
#ifndef CONF
#define CONF "/mnt/config/"
#endif

/* struct encode_param of the vendor SDK (48 bytes). size_class is the "use channel" (0 main, 1 sub: 512 / 256 KiB
 * stream cache) and group the encoder group (one handle per group: "group %d's handle has already opened"). The vendor
 * v4l2rtspserver (AnykaCameraManager::getVideoEncodeParams, disassembled) opens its main stream with 0 / 1 and its
 * sub-stream with 1 / 2; tc100_rtsp keeps group 0 for the main stream (what ran on 6.6 since the start) and uses the
 * vendor's 1 / 2 for the sub-stream. RTSP_SUB_CHN / RTSP_SUB_GROUP (environment, e.g. config/rtsp.env) override. */
struct venc_param {
	unsigned int width, height, qpmin, qpmax, fps, gop, kbps, profile, size_class, group, rc_vbr, codec;
};
struct video_stream {
	unsigned char *data;
	unsigned int len;
	unsigned int w2[3];
	unsigned int frame_type;
	unsigned int rest[10];
};

#define LOG(...) do { char _b[512]; int _n = snprintf(_b, sizeof _b, __VA_ARGS__); \
	_n = _n > (int)sizeof _b - 1 ? (int)sizeof _b - 1 : _n; if (_n > 0) (void)!write(2, _b, _n); } while (0)

static void *(*p_open)(const struct venc_param *);
static int (*p_send)(void *, unsigned char *, unsigned int, struct video_stream *);
static int (*p_release)(void *, struct video_stream *);
static int (*p_close)(void *);
static int (*p_set_br)(void *, int);		/* ak_venc_set_br(handle, kbit/s), optional (RTSP_ABR, item 18) */
static unsigned long (*p_alloc)(int);
static int (*p_pinit)(void);
static volatile int run = 1;
static int dbg_on;	/* RTSP_DEBUG, read once at start (no getenv per frame) */

static void on_sig(int s) { (void)s; run = 0; }
static int exit_code;	/* not 0: the server leaves by itself (the free encoder gives no pictures), the service watchdog starts it again */

/* ---- web UI pictures from the hardware JPEG engine (same files as tc100_streamer) ---- */
#define JSTREAM 0x7e900
static int (*p_v2p)(unsigned long);
static void (*p_wait)(unsigned long);
static uint8_t *jbuf;
static uint32_t jpaddr;
static int jpeg_ok, jpeg_inited;

static int jpeg_init(void)
{
	const char *dv = getenv("AKUIO_DEV") ? getenv("AKUIO_DEV") : "/dev/uio0";
	struct ak39_venc_pool_info info;
	int fd = open(dv, O_RDWR | O_SYNC);

	if (fd < 0 || ioctl(fd, AK39_VENC_POOL_INFO, &info) < 0) { if (fd >= 0) close(fd); return -1; }	/* failure paths close it: a retry must not leak one fd each time (success keeps it, as before) */
	regs = mmap(NULL, info.regs_size, PROT_READ | PROT_WRITE, MAP_SHARED, fd, AK39_VENC_MMAP_REGS);
	if (regs == MAP_FAILED) { regs = NULL; close(fd); return -1; }
	p_v2p = dlsym(RTLD_DEFAULT, "akuio_vaddr2paddr");
	p_wait = dlsym(RTLD_DEFAULT, "akuio_wait_irq");
	jbuf = (uint8_t *)p_alloc(JSTREAM + AUX_SIZE);
	if (!p_v2p || !p_wait || !jbuf) { close(fd); return -1; }
	jpaddr = (uint32_t)p_v2p((unsigned long)jbuf);
	return jpaddr ? 0 : -1;
}

/* ---- the free encoder (RTSP_FREE_ENC=1, 2026-11-07): src/h265enc/freeenc.h behind the vendor library's calls ----
 * H.265 1920x1080 for the main stream and H.264 640x360 for the sub stream on the encoder core, with our lists,
 * headers and rate control: no libakv_encode / libmpi_venc_ex / libplat_* (not even loaded). libakuio stays (the
 * pool, the interrupt wait). Any other main size or codec: the vendor library as before (logged). */
static int free_enc;
static int enc_rate;	/* ENC-02: the capture rate in use, given to the free encoders */
static struct fe_env fe_env;

static void *fe_p_open(const struct venc_param *pa)
{
	struct fe_enc *e = calloc(1, sizeof *e);
	int hevc = pa->codec == 2;
	int w = pa->profile == 99 ? 640 : (int)pa->width;
	int h = pa->profile == 99 ? 360 : (int)pa->height;
	int ok = (w == 1920 && h == 1080) || (w == 1280 && h == 720) || (!hevc && w == 640 && h == 360);

	if (!e || !ok) { LOG("free encoder: %ux%u %s not supported\n", pa->width, pa->height, hevc ? "H.265" : "H.264"); free(e); return NULL; }
	/* an H.264 warm-up encoder (profile 99) before H.265 codes the top-left 640x360 of the bigger picture */
	if (!fe_open_wh(&fe_env, e, hevc, w, h, (int)pa->width, (int)pa->fps, (int)pa->gop, (int)pa->kbps, (int)pa->qpmin, (int)pa->qpmax)) {
		LOG("free encoder: no pool memory for the %s %dx%d encoder\n", hevc ? "H.265" : "H.264", w, h);
		free(e);
		return NULL;
	}
	fe_set_vbr(e, (int)pa->rc_vbr);		/* rtspserver.conf [0] vbr: the kbit/s is then a ceiling (rc.h) */
	if (pa->rc_vbr) {
		const char *vq = getenv("RTSP_VBR_QP");
		int vqp = 33;	/* 0 = legacy qmin+2 (27); 33 lets still scenes drop below ceiling */

		if (vq && *vq) {
			int acc = 0, ok = 0;

			for (const char *p = vq; *p >= '0' && *p <= '9'; p++) { acc = acc * 10 + (*p - '0'); ok = 1; }
			if (ok) vqp = acc;
		}
		fe_set_vbr_qp(e, vqp);
	}
	LOG("free encoder: %s %dx%d (source stride %d), %u kbit/s %s, %u fps, GOP %d, QP %u-%u (vbr_qp %d)\n", hevc ? "H.265" : "H.264",
	    e->w, e->h, e->stride, pa->kbps, pa->rc_vbr ? "ceiling (VBR)" : "(CBR)", pa->fps, e->gop, pa->qpmin, pa->qpmax,
	    e->rc.vbr_qp > 0 ? e->rc.vbr_qp : e->rc.qmin + RC_VBR_QOFF);
	return e;
}

static int fe_p_send(void *h, unsigned char *frame, unsigned int len, struct video_stream *st)
{
	struct fe_enc *e = h;
	uint32_t pa = (uint32_t)p_v2p((unsigned long)frame), n = 0;
	uint8_t *d = NULL;
	int idr = 0;

	(void)len;
	if (!pa || fe_encode(e, pa, &d, &n, &idr)) {
		if (e->fails < 5 || e->fails % 100 == 0) {
			LOG("free encoder: %s picture failed (%u so far, %u larger than the %u-byte stream buffer, P QP now %d; source %08x, length %u, status %08x, 0x8300 %08x)\n", e->hevc ? "H.265" : "H.264",
			    e->fails, e->overs, e->stream_alloc - 2 * FE_STREAM_HEAD, e->rc.qp, pa, e->last_len, e->last_status, fe_env.regs[0x8300 / 4]);
			LOG("free encoder: before: 8300 %08x 8014 %08x; wait %d; after: 8018 %08x 801c %08x 8300 %08x\n",
			    e->dbg[0], e->dbg[1], (int)e->dbg[2], e->dbg[3], e->dbg[4], e->dbg[5]);
		}
		return -1;
	}
	st->data = d; st->len = n; st->frame_type = idr ? 0 : 1;
	if (dbg_on && e->pictures < 4)
		LOG("free encoder: %s picture %u ok: before: 8300 %08x 8014 %08x; wait %d; after: 8018 %08x 801c %08x 8300 %08x\n",
		    e->hevc ? "H.265" : "H.264", e->pictures, e->dbg[0], e->dbg[1], (int)e->dbg[2], e->dbg[3], e->dbg[4], e->dbg[5]);
	return 0;
}

static int fe_p_release(void *h, struct video_stream *st) { (void)h; (void)st; return 0; }

static int fe_p_close(void *h)
{
	struct fe_enc *e = h;

	if (e) {
		LOG("free encoder: %s closed after %u pictures (%u bytes, %u failed, %u of them too large)\n", e->hevc ? "H.265" : "H.264", e->pictures, e->bytes, e->fails, e->overs);
		fe_close(e);
		free(e);
	}
	return 0;
}

static int fe_p_set_br(void *h, int kbps) { fe_set_kbps(h, kbps); return 0; }

/* the register window and libakuio's calls for freeenc.h; 0 or -1 */
static int fe_setup(void)
{
	const char *dv = getenv("AKUIO_DEV") ? getenv("AKUIO_DEV") : "/dev/uio0";
	struct ak39_venc_pool_info info;
	int fd = open(dv, O_RDWR | O_SYNC);
	void *r;

	if (fd < 0 || ioctl(fd, AK39_VENC_POOL_INFO, &info) < 0) { if (fd >= 0) close(fd); return -1; }
	{	/* through libakuio, so that its interrupt wait clears the end status as it does for the vendor library */
		unsigned long (*mr)(unsigned long, size_t) = (unsigned long (*)(unsigned long, size_t))dlsym(RTLD_DEFAULT, "akuio_map_regs");

		r = mr ? (void *)mr(info.regs_paddr, info.regs_size) : NULL;
		if (!r) r = mmap(NULL, info.regs_size, PROT_READ | PROT_WRITE, MAP_SHARED, fd, AK39_VENC_MMAP_REGS);
		if (!r || r == MAP_FAILED) { close(fd); return -1; }
	}
	p_v2p = dlsym(RTLD_DEFAULT, "akuio_vaddr2paddr");
	p_wait = dlsym(RTLD_DEFAULT, "akuio_wait_irq");
	fe_env.regs = r;
	/* W3: fe_open_wh zeroes its block itself; libakuio's own zeroing (akuio_alloc_pmem) was a second 7.4 MB memset at
	 * every main encoder open. A libakuio without the call (vendor): the zeroing one, as before */
	fe_env.alloc = (unsigned long (*)(int))dlsym(RTLD_DEFAULT, "akuio_alloc_pmem_nozero");
	if (!fe_env.alloc) fe_env.alloc = p_alloc;
	fe_env.release = (void (*)(unsigned long))dlsym(RTLD_DEFAULT, "akuio_free_pmem");
	fe_env.v2p = p_v2p;
	fe_env.wait = p_wait;
	fe_env.reset = (void (*)(void))dlsym(RTLD_DEFAULT, "akuio_reset_video");
	if (!p_v2p || !p_wait || !fe_env.alloc || !fe_env.release) { close(fd); return -1; }
	p_open = fe_p_open; p_send = fe_p_send; p_release = fe_p_release; p_close = fe_p_close; p_set_br = fe_p_set_br;
	{	/* ENC-02: the 640x360 stream buffer stays the vendor's 57 KB until 128 KB (a list value the core has never
		 * been given) is bench-tested; RTSP_FE_SUBBUF=1 = 128 KB */
		const char *sb = getenv("RTSP_FE_SUBBUF");

		if (!(sb && sb[0] == '1')) fe_sub_stream(FE_SUB_STREAM_VENDOR);
	}
	close(fd);	/* AU-40: mmap keeps its own kernel reference; avoid leaking /dev/uio0 fd */
	return 0;
}

/* IRQ-SAMPLE (2026-12-08): JPEG pictures go through the same encoder core and interrupt as the video but are not in
 * enc / sub_enc; the STAT line counts them ("jpeg", per window) so that a bench can match interrupts with pictures
 * (stream.jpg alone is 4 a second while somebody reads it: the 250 interrupts a minute the bench could not place) */
static unsigned long n_jpeg;

/* encode one NV12 picture (physical addresses) -> jbuf + TABLES_SIZE, returns the length or 0 */
static uint32_t jpeg_run(uint32_t y, uint32_t uv, int w, int h, int q)
{
	uint32_t c[11], st[3];

	n_jpeg++;

	build_tables_cached(jbuf + JSTREAM, q);
	ctrl_words(c, w, h, y, uv, jpaddr + JSTREAM, jpaddr, JSTREAM);
	if (!jpeg_inited) { hw_init(); jpeg_inited = 1; }
	hw_encode(c);
	p_wait(0);
	st[0] = RD(R_JPEG_STATUS); st[1] = RD(R_JPEG_STATUS + 4); st[2] = RD(R_JPEG_STATUS + 8);
	(void)RD(R_STAT); (void)RD(R_ACK); WR(R_ACK, 0x10001);
	WR(R_IRQ_EN, 0x1000007); WR(0x822c, 0);
	WR(R_CLK, (RD(R_CLK) & 0xffff7fff) | 0xe00);
	if (dbg_on) LOG("JPEG %dx%d status %08x %08x %08x\n", w, h, st[0], st[1], st[2]);
	if (st[1] < 4 || st[1] > JSTREAM - TABLES_SIZE || jbuf[TABLES_SIZE] != 0xff || jbuf[TABLES_SIZE + 1] != 0xd8) return 0;
	return st[1];
}

/* the JPEG in jbuf is uncached memory read two or three times (two files, the recorder's thumbnail): one copy to the
 * heap, the readers use that; *own is what to free (NULL: no memory for the copy, jbuf itself). memcpy: the pool is
 * mapped write-combined (patch 0008), the libc copy reads it in words and bursts (W9, audit 2026-11-24) */
static const uint8_t *jpeg_stable(uint32_t n, uint8_t **own)
{
	*own = malloc(n);
	if (!*own) return jbuf + TABLES_SIZE;
	memcpy(*own, jbuf + TABLES_SIZE, n);
	return *own;
}

static void wfile(const char *name, const void *d, size_t n)
{
	char tmp[96];
	int f;

	snprintf(tmp, sizeof tmp, "%s.tmp", name);
	f = open(tmp, O_WRONLY | O_CREAT | O_TRUNC | O_NOFOLLOW, 0644);
	if (f < 0) return;
	if (write(f, d, n) == (ssize_t)n) { close(f); rename(tmp, name); }
	else { close(f); unlink(tmp); }
}

/* [qrwifi-3.5] Wi-Fi by QR code (docs/linux-port/upgrade-3.5/qr-wifi.md): the luma of the sub picture for tc100-qrscan,
 * once a second and only while /tmp/qr_scan exists (scripts/qr-wifi.sh). Mode 0600 (the picture of a code is the password
 * in pixels), written then renamed so that the reader never sees half a frame. */
static void qr_dump(const unsigned char *y, size_t n)
{
	int f = open("/tmp/qr-luma.y.new", O_WRONLY | O_CREAT | O_TRUNC | O_NOFOLLOW | O_CLOEXEC, 0600);

	if (f < 0) return;
	if (!fchmod(f, 0600) && write(f, y, n) == (ssize_t)n) { close(f); rename("/tmp/qr-luma.y.new", "/tmp/qr-luma.y"); }
	else { close(f); unlink("/tmp/qr-luma.y.new"); }
}

/* FAILCOUNT: failure counters that outlive a restart of this process (not a reboot). The video log is capped (2-4 h), so
 * "0 pictures failed over 24 h" cannot be read from it. The totals of this boot are one line in /tmp (RAM: no flash write),
 * read at start and written again (temp + rename) when a STAT tick finds a change, and at exit. A restart adds 1 to
 * "starts". RTSP_COUNTERS=<file> moves it (tests). */
enum { CT_STARTS, CT_PIC_FAIL, CT_ENC_REOPEN, CT_CAP_STALL, CT_DQ_ERR, CT_SUB_OFF, CT_EXIT3, CT_QBUF_ERR, CT_N };
static const char *const ct_name[CT_N] = { "starts", "pic_fail", "enc_reopen", "cap_stall", "dq_err", "sub_off", "exit3", "qbuf_err" };
static unsigned long ct_base[CT_N];	/* totals of the earlier processes of this boot */
static unsigned long ct_cur[CT_N];	/* this process */
static const char *ct_path = "/tmp/tc100_rtsp.counters";
static char ct_last[256];

static unsigned long ct_tot(int i) { return ct_base[i] + ct_cur[i]; }

static int ct_fmt(char *b, size_t n)
{
	int o = 0;

	for (int i = 0; i < CT_N && o >= 0 && (size_t)o < n; i++)
		o += snprintf(b + o, n - (size_t)o, "%s%s=%lu", i ? " " : "", ct_name[i], ct_tot(i));
	if (o < 0 || (size_t)o + 1 >= n) return -1;
	b[o++] = '\n';
	b[o] = 0;
	return o;
}

/* write the line when it changed since the last write (every STAT tick calls this: no write while nothing happens) */
static void ct_save(void)
{
	char b[256];
	int n = ct_fmt(b, sizeof b);

	if (n <= 0 || !strcmp(b, ct_last)) return;
	wfile(ct_path, b, (size_t)n);
	memcpy(ct_last, b, (size_t)n + 1);
}

static void ct_load(void)
{
	const char *e = getenv("RTSP_COUNTERS");
	char b[256], *p;
	FILE *f;
	size_t n;

	if (e && *e) ct_path = e;
	if (!(f = fopen(ct_path, "r"))) return;
	n = fread(b, 1, sizeof b - 1, f);
	fclose(f);
	b[n] = 0;
	for (p = b; *p; ) {	/* "name=value" words in any order: unknown names and garbage are skipped */
		char *w = p;

		while (*p && *p != ' ' && *p != '\n') p++;
		if (*p) *p++ = 0;
		for (int i = 0; i < CT_N; i++) {
			size_t l = strlen(ct_name[i]);

			if (!strncmp(w, ct_name[i], l) && w[l] == '=' && w[l + 1] >= '0' && w[l + 1] <= '9') { unsigned long v = 0; for (const char *d = w + l + 1; *d >= '0' && *d <= '9' && v < 400000000UL; d++) v = v * 10 + (unsigned long)(*d - '0'); ct_base[i] = v; }
		}
	}
}

/* The 6.6 ISP driver does not fill the sub-channel of the V4L2 buffer: make the 640x360 picture from the main one
 * (point-sample 1 pixel every 3, instead of 3-sample average with expensive software division). */
static void sub_scale(const unsigned char *src, unsigned char *dst)
{
	const unsigned char *uv = src + W * H;
	unsigned char *duv = dst + SW * SH;
	const int k = W / SW, c = k / 2;	/* 1 pixel every k (3 at 1080p, 2 at 720p), the middle one */

	for (int y = 0; y < SH; y++) {
		const unsigned char *r = src + (k * y + c) * W;
		unsigned char *o = dst + y * SW;

		for (int x = 0; x < SW; x++)
			o[x] = r[k * x + c];
	}
	for (int y = 0; y < SH / 2; y++) {
		const unsigned char *r = uv + (k * y + c) * W;
		unsigned char *o = duv + y * SW;

		for (int x = 0; x < SW / 2; x++) {
			o[2 * x] = r[(k * x + c) * 2];
			o[2 * x + 1] = r[(k * x + c) * 2 + 1];
		}
	}
}

static double now_s(void)
{
	struct timespec t;

	clock_gettime(CLOCK_MONOTONIC, &t);
	return t.tv_sec + t.tv_nsec * 1e-9;	/* soft-float: a multiply, not a divide */
}

#ifndef TC100_HOST_TEST
/* RTSP-QBUF: every VIDIOC_QBUF goes through qbuf_ret (qbuf.h): counted, logged, and when no buffer is left in the driver
 * the capture loop leaves with status 3 (see the check before the capture stall one) */
#define QB_LOG LOG
#define QB_NOW() now_s()
#include "qbuf.h"
static struct qb_state qb_s;
#else
static struct { unsigned long err; } qb_s;	/* the host test build has no capture: STAT shows 0 */
#endif

/* Whole seconds of the monotonic clock, for every interval and timeout (client idle/auth/queue expiries, microphone
 * retry, Digest nonce age, failed-login window). The server starts at boot step 4a, long before ntpd steps the clock from
 * 1970: with time(NULL) a forward jump dropped every UDP client at once and a backward one kept stalled TCP clients
 * forever. time() stays only where a wall-clock value is wanted (nonce material, saved AWB state, OSD, file times). */
static int cap_stall_s = 30;	/* RTSP_CAPTURE_STALL_S: seconds without a captured frame before the server exits (0 = off) */

static time_t mono_t(void)
{
	struct timespec t;

	clock_gettime(CLOCK_MONOTONIC, &t);
	return t.tv_sec;
}

/* CMA-FRAG (2026-12-08, IPCAM1, 3.5.0-rc3 from the SD card): the capture buffers (2 x 1.7 MB at 1080p) are contiguous
 * CMA allocations; in 4 stop / start cycles of 20 the kernel could not place them (cma_alloc ret -12 or -16, "dma
 * alloc of size 3461120 failed") although 11.8 MB of CMA were free, REQBUFS gave ENOMEM and the server left: no video
 * until the next start, about 90 s later. Before giving up: compact memory and try again, the second time after
 * dropping the clean page cache too (in SD mode the card's files sit in page cache, some of it in the CMA area).
 * RTSP_REQBUFS_RETRY=<n> extra tries (0 to 10, default 3: waits of 1, 2, 3 s), 0 = the 3.5.0-rc3 behaviour. */
#ifndef TC100_HOST_TEST	/* the host test build has no V4L2 header (capture code is camera-only) */
static void vm_poke(const char *path, const char *v)
{
	int f = open(path, O_WRONLY | O_CLOEXEC);

	if (f < 0) return;
	if (write(f, v, strlen(v)) < 0) { /* best effort */ }
	close(f);
}

static int reqbufs_tries(void)
{
	const char *e = getenv("RTSP_REQBUFS_RETRY");
	int n = 3;

	if (e && *e >= '0' && *e <= '9') { n = 0; for (; *e >= '0' && *e <= '9' && n <= 10; e++) n = n * 10 + (*e - '0'); }
	return n > 10 ? 10 : n;
}

/* VIDIOC_REQBUFS with the retries above; only ENOMEM is retried (EBUSY is another instance owning the device) */
static int reqbufs_retry(int fd, struct v4l2_requestbuffers *rq)
{
	struct v4l2_requestbuffers want = *rq;
	int tries = reqbufs_tries(), err = 0;

	for (int i = 0; ; i++) {
		*rq = want;
		if (ioctl(fd, VIDIOC_REQBUFS, rq) == 0) {
			if (i) LOG("REQBUFS: capture buffers allocated at try %d (after memory compaction)\n", i + 1);
			return 0;
		}
		err = errno;
		if (err != ENOMEM || i >= tries) break;
		LOG("REQBUFS: %s, compacting memory and trying again (try %d of %d)\n", strerror(err), i + 2, tries + 1);
		if (i) { sync(); vm_poke("/proc/sys/vm/drop_caches", "1"); }
		vm_poke("/proc/sys/vm/compact_memory", "1");
		sleep((unsigned)(i + 1));
	}
	errno = err;
	return -1;
}
#endif

static int atoi_(const char *s)	/* no atoi/strtol: they pull C2x symbols the camera's uClibc does not have */
{
	int n = 0, neg = 0;

	if (*s == '-') { neg = 1; s++; }
	while (*s >= '0' && *s <= '9') n = n * 10 + (*s++ - '0');
	return neg ? -n : n;
}

static void sscanf_4(const char *s, int *o)	/* "x1,y1,x2,y2" */
{
	int i;

	for (i = 0; i < 4; i++) { o[i] = atoi_(s); while (*s && *s != ',') s++; if (*s == ',') s++; }
}

/* ---- picture post-processing, done while the frame is copied to the encoder buffer ----------------------------
 * - live image tuning (Image page: brightness, contrast, saturation, hue) from config/isp_tune.conf when ISP_TUNE=1
 *   in boot.conf (sharpness needs a filter and is not done)
 * - grey-world white balance of the colour cast the ISP leaves (off when config/awb.off exists)
 * - privacy masks (isp_tune.conf MASK1..4 = x1,y1,x2,y2 in percent, MASK_COLOR) and the clock overlay
 *   (rtspserver.conf osdenabled / osdtext / [0] osdx osdy osdfontsize): burned in before the encoder, like the vendor ISP */
static unsigned char ylut[256], ulut[256], vlut[256];
static int p_ytune, p_hue, p_tune, p_bri, p_con, p_sat, p_mask[4][4], p_mcol = 16, p_osd, p_osdx = 20, p_osdy = 24, p_osdsz = 32;
static int p_awb = 1, p_du, p_dv;
static char p_fmt[64] = "%H:%M:%S %d.%m.%Y";

static int clampi(int v) { return v < 0 ? 0 : v > 255 ? 255 : v; }

static int cfg_get(const char *file, const char *sec, const char *key, char *out, int n)
{
	FILE *f = fopen(file, "r");
	char ln[512], cur[16] = "";
	int kl = (int)strlen(key), found = 0;

	if (!f) return 0;
	while (fgets(ln, sizeof ln, f)) {
		char *e = ln + strlen(ln);

		while (e > ln && (e[-1] == '\n' || e[-1] == '\r')) *--e = 0;
		if (ln[0] == '[') { snprintf(cur, sizeof cur, "%.15s", ln + 1); { char *r = strchr(cur, ']'); if (r) *r = 0; } continue; }
		if (strcmp(cur, sec)) continue;
		if (!strncmp(ln, key, kl) && ln[kl] == '=') {
			char *v = ln + kl + 1;

			if (*v == '"') { v++; { char *q = strrchr(v, '"'); if (q) *q = 0; } }
			snprintf(out, n, "%s", v); found = 1; break;
		}
	}
	fclose(f);
	return found;
}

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
static int tune_hw = -1, tune_dirty = 1, bw_want, bw_isp;	/* bw: black and white asked (night), done by the ISP */	/* tune_hw: brightness, contrast, saturation done by the ISP (-1 not tried) */
/* B4 (audit 2026-11-24): the HUE setting and the CPU hue table are two things. hue_cfg is the setting (post_apply, 0 when
 * ISP_TUNE is off); hue_hw says whether the ISP takes it (-1 not tried yet, 0 no, 1 yes: AK_ISP_SET_HUE in tune_hw_apply);
 * hue_want is what the ISP was given; p_hue is the hue of the CPU table (post_copy, post_sub_copy, dm_clean), 0 = no
 * table. p_hue used to be the setting and the flag at once: set to 0 once the ISP took the hue, so the next
 * tune_hw_apply (every black-and-white switch) gave the ISP hue 0. */
static int hue_cfg, hue_hw = -1, hue_want;
static void hue_cpu_sync(void) { p_hue = hue_hw == 1 ? 0 : hue_cfg; }	/* the table only when the ISP does not take the hue */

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

static int truthy(const char *v) { return v[0] == '1' || !strcmp(v, "true") || !strcmp(v, "yes") || !strcmp(v, "on") || !strcmp(v, "enabled"); }

/* the picture settings (called by cfg_reload when boot.conf, isp_tune.conf or rtspserver.conf changed) */
static void post_apply(void)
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
	static const int cs[] = { 256, 255, 253, 249, 244, 237, 230, 221 };	/* cos/sin of 0..~21 degrees (x256), index = |hue|*7/50 */
	static const int sn[] = { 0, 24, 48, 71, 94, 115, 135, 154 };
	int k = (p_hue < 0 ? -p_hue : p_hue) * 7 / 50, c = cs[k], s = p_hue < 0 ? -sn[k] : sn[k];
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
static int sensor_fps_want, stream_fps;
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

/* ---- more of the picture work in the ISP (docs/linux-port/hardware-acceleration.md) ----------------------------------
 * - privacy masks (default since rc8, HW-04 passed; RTSP_ISPMASK=0: by the CPU): AK_ISP_SET_MAIN_CHAN_MASK_AREA, _SUB_CHAN_MASK_AREA
 *   and _MASK_COLOR, the areas the 2.x firmware set on this camera through the vendor library (opaque colour: type 0,
 *   alpha 0); the CPU then paints nothing. Any refusal: painted by the CPU as before.
 * - sharpness (SHARPNESS): AK_ISP_SET_SHARP, the tuning file's medium and high frequency gains of the manual set and
 *   of the 9 gain-linked sets, 2 % per step (-50 = off, +50 = double).
 * - noise reduction (DENOISE, item 37): AK_ISP_SET_NR1 / _NR2, the weight curves of the manual set and of the 9
 *   gain-linked sets stretched along the pixel difference, 2 % per step (-50 = almost none, +50 = twice as wide). The
 *   driver keeps choosing the set of the gain level (mode 1); 0 leaves the tuning file's values.
 * - exposure cap (EXPOSURE_MAX_PCT): AK_ISP_SET_AE, exp_time_max at a percentage of the tuning file's value (less
 *   motion blur at night, darker picture), never below exp_time_min.
 * - anti-flicker (POWER_HZ 50 / 60, test queue R9-03): the same AK_ISP_SET_AE, exp_step = the sensor lines of one lamp
 *   pulse (1 / 100 s or 1 / 120 s); the ISP's auto exposure then keeps exposures longer than a pulse at whole
 *   pulses, which removes the bands (the 2.x firmware did it through the vendor library). Exposure is counted in
 *   sensor lines: the JX-F23 on MIPI runs 1125 lines a frame at 25 fps (0x465 in the sensor driver, exp_time_max
 *   1125 measured), 28125 lines a second at every frame rate (only the blanking changes); RTSP_LINE_RATE overrides it.
 *   POWER_HZ empty = the tuning file's step, which is already 50 Hz on IPCAM2 (logged at start, POWER_HZ_BASE).
 * - the clock (default since rc8, HW-07 passed; RTSP_ISPOSD=0: by the CPU; kernel patch 0014): drawn once a second into an OSD window
 *   the ISP blends into the main picture, instead of being written into every frame. Refusal (older kernel): CPU.
 * - the exposure state (AK_ISP_GET_AE_RUN_INFO) every 2 s in /tmp/cam_ae, for day / night: "lumi exp_time a_gain
 *   d_gain isp_d_gain dark_flag exp_time_max".
 * The ISP loads its tuning at each video start: the tuning file's values are read once the video runs and kept as
 * the base. The layouts are those of the kernel (include/plat-anyka/ak_isp_drv.h); the sizes are checked below. */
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
/* Noise reduction (item 37): AK_ISP_NR1_ATTR / AK_ISP_NR2_ATTR, a mode (0 manual, 1 linked to the gain), the manual set
 * and 9 gain-linked sets (outdoor, indoor, iso2 ... iso128: the driver's _get_iso() picks one from the total gain and
 * the AE envi_gain_range, then applies it). Read only, logged at each video start. */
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
static int priv_on;
static const char *priv_path = "/tmp/tc100_privacy";	/* TC100_PRIV_FILE: tests */
/* W1-PRIVFILL (bench of 2026-11-30: the CPU fill of every 1080p picture took ~40 ms, the capture rate fell from 118 to
 * 58 pictures per 5 s): the privacy black is one full-frame mask per channel in the ISP (the mask hardware of the privacy
 * masks, black colour), so no picture is painted by the CPU any more. priv_isp: 1 = the ISP masks are on; the CPU still
 * paints PRIV_CPU_FRAMES pictures after the switch (the ISP takes the masks at its next frame). RTSP_PRIVISP=0, an ISP
 * that refuses the masks, or ISP masks off (RTSP_ISPMASK=0): the CPU fill as before. While the ISP blacks the picture,
 * the luma mean of the day / night service and the white balance samples are not taken from it (they would read
 * black): the last values stay. */
/* DEV audit 01/12: up to slots (3) pictures already captured when the switch is read, plus the frame the ISP takes the
 * new mask registers at: 6 CPU-painted pictures cover them (6 fills of ~40 ms, once per switch) */
#define PRIV_CPU_FRAMES 6
static int priv_isp, priv_cpu;

/* the full-frame masks of the main (w x h) and sub (sw x sh) channels: area 0 over the whole picture, the others off.
 * DEV audit 01/12: at least the whole sensor window (1920x1080), so that the mask covers the picture whether the ISP takes
 * the coordinates of the output picture (720p and the sub picture are scaled from the whole window, patch 0016) or of
 * the window itself; the coordinates are 11 bits (at most 2047). */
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
static int priv_cpu_paint(void)
{
	if (!priv_on) return 0;
	if (!priv_isp) return 1;
	if (priv_cpu > 0) { priv_cpu--; return 1; }
	return 0;
}

/* the stats the CPU reads from the picture (luma mean, white balance samples) stay as they were while the ISP blacks it */
static int priv_stats_frozen(void) { return priv_on && priv_isp; }

static int ispx_fd = -1, mask_hw = -1, mask_n, mask_rc, sharp_base = -1, sharp_now, ae_base = -1, exp_now_pct, hz_now;
static int osd_hw = -1;
static unsigned int ae0[AE_WORDS], exp_now, exp_step_now;
#define LOWLIGHT_EXP 2812	/* the night set's exposure limit, lines (R12-02) */
static int lowlight_on;	/* R12-02: sensor at the low-light rate (10 fps by default) by day in low light */
static int lowlight_fps = 10;	/* RTSP_LOWLIGHT_FPS_VALUE: 10, 15 or 20 (read by lowlight_check) */
static unsigned int lowlight_exp = LOWLIGHT_EXP;	/* exposure limit at that rate: 2812 lines at 10 fps, scaled with 1 / rate */
static struct isp_sharp sharp0, sharp1;
static int nr_base = -1, nr_now, nr_asked;	/* DENOISE: applied, last tried */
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

static void ispx_apply(void);
/* privacy on: the full-frame black masks in the ISP (returns 1 when the ISP took them); off: the user's masks (or none)
 * and their colour back */
static int priv_isp_set(int on)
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

static void ispx_apply(void)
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

/* R12-01: the tuning file holds two complete parameter sets, day (0) and night (1: no colour, 2.5 x the exposure,
 * its own noise filters, 10 fps). The stock app reloads the whole set at every switch (ak_vi_switch_mode); 3.0 used
 * the day set at night with the colour turned off. RTSP_NIGHTSTYLE (on unless 0; daynight.conf NIGHT_STYLE=0 gives 0):
 * AK_ISP_SET_TUNING_STYLE 1 when black and white starts (night), 0 when it ends. The set replaces the modules the bases were read from: they are read again and the
 * settings applied on top; by day the sensor goes back to the stream rate. Refused (one set only): stays off. */
#define ISP_SET_TUNING_STYLE _IOW('I', 129, unsigned int)
static int night_style = -1;	/* -1 not read, 0 off, 1 on */
static void isp_bases_reset(void)
{
	/* hue_hw -1: p_hue stays as it is (0 when the ISP had the hue) until tune_hw_apply asks the ISP again, at most 0.5 s
	 * later: no CPU table on top of an ISP hue the parameter set may have kept */
	tune_hw = -1; hue_hw = -1; sharp_base = -1; sharp_now = 0; nr_base = -1; nr_now = 0; nr_asked = 0; ae_base = -1; exp_now_pct = 0; hz_now = 0;
	if (awb_fd >= 0) close(awb_fd);
	awb_fd = -1; awb_hw = -1; tune_dirty = 1;
}

/* the sensor frame rate in use: the stream rate, the 10 fps of the accepted night parameter set, or the low-light rate */
static int cap_fps_now(void)
{
	int base = stream_fps > 0 && stream_fps < 25 ? stream_fps : 25, f = base;

	if (bw_want && night_style == 1) f = 10;
	else if (lowlight_on) f = lowlight_fps;
	return f < base ? f : base;
}

/* 3D-NR overflows the DRAM bus at 25 fps (NR3D-01: ~25 overflows/s, 0 at 15 fps): in auto mode it is on only at night
 * or in low light AND when the capture rate in use is <= 15 fps (the night set refused, NIGHT_STYLE=0 or a 20 fps
 * low-light rate keep it off) */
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

static void style_switch(int night)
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

/* R12-02: by day in low light the stock app drops the sensor to 10 fps and lets the exposure run 2.5 x longer
 * (change_fps_pthread: total gain above 14 x -> 10 fps, exposure up to 2812 lines; under 5 x -> back to 25 fps and
 * 1125 lines; 5 s between changes). A brighter, cleaner picture in a dim room, and the light metric of the stock
 * day / night switch assumes it. RTSP_LOWLIGHT_FPS (on unless 0; daynight.conf LOWLIGHT_FPS=0 gives 0); not at night (the night set has its own rate), not with an
 * exposure cap (EXPOSURE_MAX_PCT). The exposure step keeps one lamp pulse (exp_step is in lines, the line rate
 * does not change with the frame rate).
 * RTSP_LOWLIGHT_FPS_VALUE (10, 15 or 20; anything else = 10) is the low-light rate. The exposure limit follows the
 * frame time: 2812 lines at 10 fps (the stock value, 2.5 x the 1125 lines of 25 fps), 1874 at 15, 1406 at 20, i.e.
 * 2812 * 10 / rate, so a sensor line is never asked for more than the frame period allows. A rate above the stream's
 * own (a 15 fps stream with 20) is ignored: it would not lengthen anything. */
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

static void nc_ae_note(int gain, int lumi, int exp);	/* NIGHT-CEIL measurement (below, beside smart_setup) */

/* the exposure state for day / night, every 2 s (cheap: one ioctl) */
static void ispx_ae_report(double tn)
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
	{	/* R11-02: the white balance counts per colour temperature, which the stock firmware's day / night switch
		 * checks (docs/linux-port/vendor-re-findings.md): "cnt0 .. cnt9 colour_temperature_index" in /tmp/cam_awb,
		 * followed by the live closed-loop extra gains and chroma residual (rex=N bex=N u=N v=N) */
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

/* The clock in an ISP OSD window (default; RTSP_ISPOSD=0: by the CPU): colours 0 and 1 the black box, 2 the white text; 4 bits per pixel,
 * the first pixel in the low nibble, alpha RTSP_OSD_ALPHA (0..15, default 0). */
static const unsigned char font57[14][5];
static void osd_tick(void)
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
static void post_awb_sample(const unsigned char *uv, int bw)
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
	if (awb_hw == 1 && hold > 0) {	/* AU-25: during the hold after a gain change the sample is not used: no 8100 reads of */
		/* uncached memory for it. The two counters below run as before; the brightness reference starts again after
		 * the hold (the luma of the hold is not measured, so no jump can be seen across it) */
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
			/* mid-luma non-saturated candidates (ignore clipped highlights >220, dark shadows <40, and vivid patches) */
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
		/* freeze AWB for one sample when scene brightness jumps abruptly (lamp switched on/off, door opened) */
		if (prev_y >= 0 && (my - prev_y > 25 || prev_y - my > 25)) { settled = 0; return; }
		/* use the mid-luma grey-world subset when enough neutral-ish pixels exist (>= 5% of grid) */
		if (ng >= n / 20 && ng > 0) { su = gu; sv = gv; n = ng; }
	}
	if (awb_hw == 1) {	/* the ISP's picture itself is measured: move its gains until the mean is grey */
		int tu = (int)((su + n / 2) / n) - 128, tv = (int)((sv + n / 2) / n) - 128, r = ex_r, b = ex_b;

		awb_last_tu = tu; awb_last_tv = tv;
		/* AWB-03 (2026-11-14): the ISP shows a gain change only two or three samples later. Acting on every sample
		 * overshot and kept the tint pumping on the .11 (error changing sign at nearly every sample, gains moved 20
		 * times in 40 s): after a change, wait AWB_HOLD samples, and move half as far (the step below is /512). */
		if (++chk >= 20) { chk = 0; awb_attr_apply(); }	/* every 10 s (AWB-04) */
		if (awb_manual && !mwb_r) { if (++awb_warm >= AWB_MANUAL_AFTER) awb_manual_start(); }	/* AWB-05 */
		/* (the hold, AWB_HOLD samples after a gain change, returns above the sampling loop) */
		/* and decide on the mean of AWB_AVG samples: the error of a still scene wanders by +-4 from one sample to the
		 * next, more than the +-3 lock below */
		acc_u += tu; acc_v += tv;
		if (++acc_n < AWB_AVG) return;
		tu = (acc_u + (acc_u >= 0 ? acc_n / 2 : -acc_n / 2)) / acc_n;
		tv = (acc_v + (acc_v >= 0 ? acc_n / 2 : -acc_n / 2)) / acc_n;
		acc_u = acc_v = acc_n = 0;
		tu = tu > 40 ? 40 : tu < -40 ? -40 : tu;
		tv = tv > 40 ? 40 : tv < -40 ? -40 : tv;
		/* once converged (settled >= 6), keep ISP gains locked across +-3 noise to avoid ramping against the kernel step (>5) */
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
			/* AWB-07 (2026-12-16, from antibill51): in the ISP's manual mode the base gains (mwb_*) change from one start
			 * to the next (g 256..321), so clamping the extra gain alone could leave R/G at 1.10 (green tint). Bound the
			 * final R/G and B/G ratios (x256: 256..448); only with RTSP_AWB_RATIO=1. */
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
				/* AWB-06: mirrored floor (192..340 at RTSP_AWB_MAX=340; 128..1536 by default) */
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

static void post_copy(unsigned char *dst, const unsigned char *src)
{
	int i, n = W * H / 2;

	if (p_ytune && !lut_y_id) lut4((uint32_t *)dst, (const uint32_t *)src, W * H / 4, ylut, ylut);
	else if (dst != src) memcpy(dst, src, W * H);
	src += W * H; dst += W * H;
	if (p_hue) { for (i = 0; i < n; i += 2) { dst[i] = ulut[src[i]]; dst[i + 1] = vlut[src[i + 1]]; hue_pair(&dst[i], &dst[i + 1]); } }
	else if ((p_awb || p_tune) && !lut_uv_id) lut4((uint32_t *)dst, (const uint32_t *)src, n / 4, ulut, vlut);
	else if (dst != src) memcpy(dst, src, n);
}

/* direct capture: the same corrections as post_copy, in the capture buffer itself (nothing to do when none is on) */
static void post_inplace(unsigned char *p)
{
	post_copy(p, p);	/* same tables, in place (the copies are skipped when dst == src) */
}

/* sub picture SW x SH: from src into dst (dst == src: in place), 4 bytes per 32-bit access like post_copy. With the
 * ISP sub channel the corrections are applied while copying out of the capture buffer: the encoder buffer is
 * uncached, a second pass over it costs about as much as the copy. */
static void post_sub_copy(unsigned char *dst, const unsigned char *src)
{
	int i, n = SW * SH / 2;

	if (p_ytune && !lut_y_id) lut4((uint32_t *)dst, (const uint32_t *)src, SW * SH / 4, ylut, ylut);
	else if (dst != src) memcpy(dst, src, SW * SH);
	src += SW * SH; dst += SW * SH;
	if (p_hue) { for (i = 0; i < n; i += 2) { dst[i] = ulut[src[i]]; dst[i + 1] = vlut[src[i + 1]]; hue_pair(&dst[i], &dst[i + 1]); } }
	else if ((p_awb || p_tune) && !lut_uv_id) lut4((uint32_t *)dst, (const uint32_t *)src, n / 4, ulut, vlut);
	else if (dst != src) memcpy(dst, src, n);
}

static void post_sub(unsigned char *p) { post_sub_copy(p, p); }	/* in place */

static int dirty_y0, dirty_y1;	/* luma rows written by fill() (masks, clock) since dirty_reset(): direct capture */
static void dirty_reset(void) { dirty_y0 = 1 << 30; dirty_y1 = 0; }

/* direct capture: write back to memory (data cache clean) what the corrections changed in a w x h picture: the
 * chroma when a colour table or B/W is on, the luma when a luma table is on, else only the rows fill() wrote */
static void dclean(void *a, unsigned long n);
static void dm_clean(unsigned char *p, int w, int h, int bw)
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

/* ---- privacy mode (item 25 of the implementer list): while /tmp/tc100_privacy exists (scripts/privacy.sh: web page,
 * MQTT, boot.conf PRIVACY_SCREEN), both pictures are made black before the encoder, the snapshots and the recorder see
 * them (fill(): the rows are marked for the cache clean of the direct capture), the motion detection pauses and the
 * microphone sends silence (and no sound level). Read once a second. ---- */

static void fill(unsigned char *y, int w, int h, int x1, int y1, int x2, int y2, int col);

static void priv_black(unsigned char *p, int w, int h)
{
	fill(p, w, h, 0, 0, w, h, 16);
}

static const unsigned char font57[14][5] = {
	{0x3E,0x51,0x49,0x45,0x3E},{0x00,0x42,0x7F,0x40,0x00},{0x42,0x61,0x51,0x49,0x46},{0x21,0x41,0x45,0x4B,0x31},
	{0x18,0x14,0x12,0x7F,0x10},{0x27,0x45,0x45,0x45,0x39},{0x3C,0x4A,0x49,0x49,0x30},{0x01,0x71,0x09,0x05,0x03},
	{0x36,0x49,0x49,0x49,0x36},{0x06,0x49,0x49,0x29,0x1E},{0x00,0x36,0x36,0x00,0x00},{0x00,0x60,0x60,0x00,0x00},
	{0x08,0x08,0x08,0x08,0x08},{0x20,0x10,0x08,0x04,0x02} };

static void post_overlay(unsigned char *p, int w, int h, int main_pic)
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

static void *ld(const char *dir, const char *name, int must)
{
	char p[300];
	void *h;

	snprintf(p, sizeof p, "%s/%s", dir, name);
	h = dlopen(p, RTLD_LAZY | RTLD_GLOBAL);
	if (!h) {
		LOG("dlopen %s: %s\n", p, dlerror());
		if (must) exit(2);
	}
	return h;
}

/* The vendor encoder library: libmpi_venc_ex.so (the copy stored in the project) first, else libmpi_venc.so (the camera's
 * own copy). Logs the one opened and its version string when it exports ak_venc_get_version (const char *(void)). */
static void *ld_venc(const char *dir)
{
	static const char *const names[] = { "libmpi_venc_ex.so", "libmpi_venc.so" };

	for (int i = 0; i < 2; i++) {
		char p[300];
		const char *(*gv)(void);
		const char *v = NULL;
		void *h;

		snprintf(p, sizeof p, "%s/%s", dir, names[i]);
		if (access(p, R_OK)) { LOG("encoder library %s: not present\n", p); continue; }
		if (!(h = ld(dir, names[i], 0))) continue;
		if (!dlsym(h, "ak_venc_open")) { LOG("encoder library %s: no ak_venc_open, trying the next one\n", p); continue; }
		gv = (const char *(*)(void))dlsym(h, "ak_venc_get_version");
		if (gv) {
			v = gv();
			if ((uintptr_t)v < 0x10000) v = NULL;
		}
		if (v) {
			char vb[64];
			int k = 0;

			for (; k < 63 && v[k] >= 32 && v[k] < 127; k++) vb[k] = v[k];
			vb[k] = 0;
			LOG("encoder library: %s, version \"%s\"\n", p, vb);
		} else {
			LOG("encoder library: %s%s\n", p, gv ? " (version string empty)" : " (no ak_venc_get_version)");
		}
		return h;
	}
	LOG("no encoder library (libmpi_venc_ex.so, libmpi_venc.so) in %s\n", dir);
	exit(2);
}

static int num(const char *s)
{
	int v = 0;

	while (*s >= '0' && *s <= '9') { if (v < 100000000) v = v * 10 + (*s - '0'); s++; }	/* at most 999999999: no signed overflow */
	return v;
}

/* ---- the two streams: encoder, parameter sets, GOP cache ---- */
struct cframe { unsigned char *d; int len; uint32_t ts; };
struct strm {
	const char *name;
	int hevc;			/* RFC 7798 packetization, VPS/SPS/PPS */
	int w, h;
	int on;				/* encoder open and usable */
	int active;			/* frames are being encoded */
	int fails;			/* encoder calls that failed in a row */
	void *enc;
	struct venc_param pa;
	unsigned long nsent;		/* frames sent to the encoder since it was opened */
	unsigned char sps[128], pps[64], vps[64];
	int sps_len, pps_len, vps_len;
	char sprop[448], plid[8];
	int smart;			/* free encoder smart mode on for this stream (smart_setup) */
	volatile int idr_want;		/* a client waits for a keyframe (want_idr): handed to the encoder before its next picture */
	struct cframe cache[CACHE_FRAMES];	/* the last IDR and the frames after it */
	int ncache, cache_ok, cache_bytes, cache_max;
	unsigned long nfr, nbytes;
	uint32_t ssrc;
};
static struct strm S[2];
#define NT(s, b) ((s)->hevc ? ((b) >> 1) & 63 : (b) & 31)
#define HAVE_PS(s) ((s)->sps_len && (s)->pps_len && (!(s)->hevc || (s)->vps_len))

/* a client waits for a keyframe (wait_idr = 1): with the free encoder's smart mode the next one may be a long GOP away,
 * so the encoder is asked for it (fe_want_idr, at the base GOP at the latest); a no-op otherwise */
static inline void want_idr(int si) { if (si == 0 || si == 1) S[si].idr_want = 1; }

static const char b64t[] = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";

static int b64(char *o, const unsigned char *d, int n)
{
	int i, k = 0;

	for (i = 0; i + 2 < n; i += 3) {
		o[k++] = b64t[d[i] >> 2];
		o[k++] = b64t[((d[i] & 3) << 4) | (d[i + 1] >> 4)];
		o[k++] = b64t[((d[i + 1] & 15) << 2) | (d[i + 2] >> 6)];
		o[k++] = b64t[d[i + 2] & 63];
	}
	if (n - i == 1) {
		o[k++] = b64t[d[i] >> 2];
		o[k++] = b64t[(d[i] & 3) << 4];
		o[k++] = '='; o[k++] = '=';
	} else if (n - i == 2) {
		o[k++] = b64t[d[i] >> 2];
		o[k++] = b64t[((d[i] & 3) << 4) | (d[i + 1] >> 4)];
		o[k++] = b64t[(d[i + 1] & 15) << 2];
		o[k++] = '=';
	}
	o[k] = 0;
	return k;
}

/* next NAL unit in an Annex B buffer: returns its start (after the start code), sets *len; -1 at the end */
static int next_nal(const unsigned char *d, int n, int from, int *len)
{
	int i = from, s = -1;

	for (; i + 3 <= n; i++)
		if (d[i] == 0 && d[i + 1] == 0 && d[i + 2] == 1) {
			if (s >= 0) {
				int e = i;

				while (e > s && d[e - 1] == 0) e--;
				*len = e - s;
				return s;
			}
			s = i + 3;
			i += 2;
		}
	if (s < 0) return -1;
	*len = n - s;
	return s;
}

static void learn_params(struct strm *st, const unsigned char *d, int n)
{
	int pos = 0, l, s;

	while ((s = next_nal(d, n, pos, &l)) >= 0) {
		int t = NT(st, d[s]);

		if (st->hevc) {
			if (t == 32 && l < (int)sizeof st->vps) { memcpy(st->vps, d + s, l); st->vps_len = l; }
			if (t == 33 && l < (int)sizeof st->sps) { memcpy(st->sps, d + s, l); st->sps_len = l; }
			if (t == 34 && l < (int)sizeof st->pps) { memcpy(st->pps, d + s, l); st->pps_len = l; }
		} else {
			if (t == 7 && l < (int)sizeof st->sps) { memcpy(st->sps, d + s, l); st->sps_len = l; }
			if (t == 8 && l < (int)sizeof st->pps) { memcpy(st->pps, d + s, l); st->pps_len = l; }
		}
		pos = s + l;
	}
	if (!HAVE_PS(st)) return;
	{
		char a[200], c[100], v[100];

		b64(a, st->sps, st->sps_len);
		b64(c, st->pps, st->pps_len);
		if (st->hevc) {
			b64(v, st->vps, st->vps_len);
			snprintf(st->sprop, sizeof st->sprop, "sprop-vps=%.99s;sprop-sps=%.199s;sprop-pps=%.99s", v, a, c);
		} else if (st->sps_len > 3) {
			snprintf(st->sprop, sizeof st->sprop, "%s,%s", a, c);
			snprintf(st->plid, sizeof st->plid, "%02x%02x%02x", st->sps[1], st->sps[2], st->sps[3]);
		}
	}
}

/* ---- GOP cache: the last IDR and the frames after it ---- */
static void cache_reset(struct strm *s)
{
	for (int i = 0; i < s->ncache; i++) free(s->cache[i].d);
	s->ncache = 0; s->cache_bytes = 0; s->cache_ok = 1;
}

/* own: a heap copy of the frame (d == own) that the cache may keep instead of making another one; returns 1 when it did
 * (the caller must not free it; it stays valid until the next IDR or cache_reset), 0 otherwise */
static int cache_add(struct strm *s, const unsigned char *d, int len, uint32_t ts, int idr, unsigned char *own)
{
	if (idr) cache_reset(s);
	if (!s->cache_ok) return 0;
	if (s->ncache >= CACHE_FRAMES || s->cache_bytes + len > s->cache_max) { s->cache_ok = 0; return 0; }
	s->cache[s->ncache].d = own ? own : malloc(len);
	if (!s->cache[s->ncache].d) { s->cache_ok = 0; return 0; }
	if (!own) memcpy(s->cache[s->ncache].d, d, len);
	s->cache[s->ncache].len = len; s->cache[s->ncache].ts = ts;
	s->ncache++; s->cache_bytes += len;
	return own != NULL;
}


/* ---- MD5 (for RTSP Digest) and Base64 decoding (for Basic) ---- */
struct md5 { uint32_t a, b, c, d; uint64_t n; unsigned char buf[64]; };

static const uint32_t K5[64] = {
	0xd76aa478, 0xe8c7b756, 0x242070db, 0xc1bdceee, 0xf57c0faf, 0x4787c62a, 0xa8304613, 0xfd469501,
	0x698098d8, 0x8b44f7af, 0xffff5bb1, 0x895cd7be, 0x6b901122, 0xfd987193, 0xa679438e, 0x49b40821,
	0xf61e2562, 0xc040b340, 0x265e5a51, 0xe9b6c7aa, 0xd62f105d, 0x02441453, 0xd8a1e681, 0xe7d3fbc8,
	0x21e1cde6, 0xc33707d6, 0xf4d50d87, 0x455a14ed, 0xa9e3e905, 0xfcefa3f8, 0x676f02d9, 0x8d2a4c8a,
	0xfffa3942, 0x8771f681, 0x6d9d6122, 0xfde5380c, 0xa4beea44, 0x4bdecfa9, 0xf6bb4b60, 0xbebfbc70,
	0x289b7ec6, 0xeaa127fa, 0xd4ef3085, 0x04881d05, 0xd9d4d039, 0xe6db99e5, 0x1fa27cf8, 0xc4ac5665,
	0xf4292244, 0x432aff97, 0xab9423a7, 0xfc93a039, 0x655b59c3, 0x8f0ccc92, 0xffeff47d, 0x85845dd1,
	0x6fa87e4f, 0xfe2ce6e0, 0xa3014314, 0x4e0811a1, 0xf7537e82, 0xbd3af235, 0x2ad7d2bb, 0xeb86d391 };
static const unsigned char R5[64] = {
	7, 12, 17, 22, 7, 12, 17, 22, 7, 12, 17, 22, 7, 12, 17, 22, 5, 9, 14, 20, 5, 9, 14, 20, 5, 9, 14, 20, 5, 9, 14, 20,
	4, 11, 16, 23, 4, 11, 16, 23, 4, 11, 16, 23, 4, 11, 16, 23, 6, 10, 15, 21, 6, 10, 15, 21, 6, 10, 15, 21, 6, 10, 15, 21 };

static void md5_block(struct md5 *m, const unsigned char *p)
{
	uint32_t w[16], a = m->a, b = m->b, c = m->c, d = m->d;
	int i;

	for (i = 0; i < 16; i++) w[i] = p[i * 4] | p[i * 4 + 1] << 8 | p[i * 4 + 2] << 16 | (uint32_t)p[i * 4 + 3] << 24;
	for (i = 0; i < 64; i++) {
		uint32_t f, t;
		int g;

		if (i < 16) { f = (b & c) | (~b & d); g = i; }
		else if (i < 32) { f = (d & b) | (~d & c); g = (5 * i + 1) & 15; }
		else if (i < 48) { f = b ^ c ^ d; g = (3 * i + 5) & 15; }
		else { f = c ^ (b | ~d); g = (7 * i) & 15; }
		t = d; d = c; c = b;
		f = a + f + K5[i] + w[g];
		b = b + ((f << R5[i]) | (f >> (32 - R5[i])));
		a = t;
	}
	m->a += a; m->b += b; m->c += c; m->d += d;
}

static void md5_init(struct md5 *m) { m->a = 0x67452301; m->b = 0xefcdab89; m->c = 0x98badcfe; m->d = 0x10325476; m->n = 0; }

static void md5_add(struct md5 *m, const void *d, size_t n)
{
	const unsigned char *p = d;

	while (n--) {
		m->buf[m->n++ & 63] = *p++;
		if (!(m->n & 63)) md5_block(m, m->buf);
	}
}

static void md5_hex(struct md5 *m, char *out)
{
	uint64_t bits = m->n * 8;
	unsigned char z = 0x80, pad = 0, r[16];
	uint32_t v[4];
	int i;

	md5_add(m, &z, 1);
	while ((m->n & 63) != 56) md5_add(m, &pad, 1);
	for (i = 0; i < 8; i++) { unsigned char c = bits >> (8 * i); md5_add(m, &c, 1); }
	v[0] = m->a; v[1] = m->b; v[2] = m->c; v[3] = m->d;
	for (i = 0; i < 16; i++) r[i] = v[i / 4] >> (8 * (i % 4));
	for (i = 0; i < 16; i++) { out[i * 2] = "0123456789abcdef"[r[i] >> 4]; out[i * 2 + 1] = "0123456789abcdef"[r[i] & 15]; }
	out[32] = 0;
}

static void md5s(char *out, int n, const char *a, const char *b, const char *c)
{
	struct md5 m;
	const char *p[3] = { a, b, c };

	md5_init(&m);
	for (int i = 0; i < n; i++) {
		if (i) md5_add(&m, ":", 1);
		md5_add(&m, p[i], strlen(p[i]));
	}
	md5_hex(&m, out);
}

static int b64dec(char *o, int osz, const char *s)
{
	int k = 0, bits = 0;
	unsigned acc = 0;

	for (; *s && *s != '='; s++) {
		const char *q = strchr(b64t, *s);

		if (!q) continue;
		acc = (acc << 6 | (unsigned)(q - b64t)) & 0xffffu; bits += 6;	/* masked: only the last 16 bits are ever read */
		if (bits >= 8) { bits -= 8; if (k < osz - 1) o[k++] = (acc >> bits) & 255; }
	}
	o[k] = 0;
	return k;
}

/* ---- authentication: user and password from a file (one password for the camera); none = open ---- */
static char au_user[64] = "root", au_pass[128];
static int au_on;

static const char *hdr(const char *req, const char *name, char *o, int osz);

static int field(const char *h, const char *key, char *o, int osz)
{
	const char *p = strstr(h, key);
	int n = 0;

	/* the name must start a token: "nonce=" is also inside "cnonce=", and "uri=" can sit inside another value */
	while (p && p > h && p[-1] != ',' && p[-1] != ' ' && p[-1] != '\t' && p[-1] != '\r' && p[-1] != '\n') p = strstr(p + 1, key);
	if (!p) return 0;
	p += strlen(key);
	if (*p == '"') { p++; while (*p && *p != '"' && n < osz - 1) o[n++] = *p++; }
	else while (*p && *p != ',' && *p != ' ' && *p != '\r' && n < osz - 1) o[n++] = *p++;
	o[n] = 0;
	return 1;
}

/* the same comparison time whatever the first differing byte (a LAN host timing the password check) */
static int ct_eq(const char *a, const char *b)
{
	size_t la = strlen(a), lb = strlen(b), n = la > lb ? la : lb;
	unsigned d = (unsigned)(la ^ lb);

	for (size_t i = 0; i < n; i++) d |= (unsigned)((unsigned char)(i < la ? a[i] : 0) ^ (unsigned char)(i < lb ? b[i] : 0));
	return d == 0;
}

/* the path of an RTSP URL: "rtsp://host:port/video0/track1" and "/video0/track1" give the same; one trailing '/' is ignored */
static void url_path(const char *u, char *o, int osz)
{
	int n;

	if (!strncasecmp(u, "rtsp://", 7)) { u += 7; while (*u && *u != '/') u++; }
	snprintf(o, osz, "%s", *u ? u : "/");
	n = (int)strlen(o);
	if (n > 1 && o[n - 1] == '/') o[n - 1] = 0;
}

/* live555 (VLC) computes uri= from its base URL for every method: the request path may be the uri path or below it,
 * at a '/' boundary ("/video0/" covers "/video0/track1", never "/video01" or "/video1") */
static int uri_covers(const char *u, const char *r)
{
	size_t n = strlen(u);

	if (!strcmp(u, r)) return 1;
	return !strncmp(u, r, n) && (n == 1 || r[n] == '/');
}

/* Digest nonces: random per connection (a key read from /dev/urandom at start, a counter, the clock), never repeated */
static unsigned char au_key[16];
static unsigned long long au_ctr;

static void au_rand_init(void)
{
	FILE *f = fopen("/dev/urandom", "r");
	size_t n = f ? fread(au_key, 1, sizeof au_key, f) : 0;
	struct timespec ts;

	if (f) fclose(f);
	clock_gettime(CLOCK_MONOTONIC, &ts);	/* never the only source: also mixed in when the device is there */
	au_key[0] ^= (unsigned char)ts.tv_nsec; au_key[1] ^= (unsigned char)(ts.tv_nsec >> 8);
	au_key[2] ^= (unsigned char)getpid(); au_key[3] ^= (unsigned char)(time(NULL) >> 3);
	if (n < sizeof au_key) LOG("tc100_rtsp: no /dev/urandom: Digest nonces are weaker\n");
}

static void au_nonce(char *out)	/* out: 33 bytes */
{
	struct md5 m;
	unsigned long long ctr = ++au_ctr;
	time_t t = time(NULL);
	struct timespec ts;

	clock_gettime(CLOCK_MONOTONIC, &ts);
	md5_init(&m);
	md5_add(&m, au_key, sizeof au_key); md5_add(&m, &ctr, sizeof ctr); md5_add(&m, &t, sizeof t); md5_add(&m, &ts, sizeof ts);
	md5_hex(&m, out);
}

/* url: the request-line URL; a Digest uri= for another one is refused (a captured response was good for any URL) */
static int auth_ok(const char *req, const char *method, const char *url, const char *nonce)
{
	char a[512];

	if (!au_on) return 1;
	if (!hdr(req, "Authorization", a, sizeof a)) return 0;
	if (!strncasecmp(a, "Basic ", 6)) {
		char d[200], want[200];
		int ok;

		b64dec(d, sizeof d, a + 6);
		snprintf(want, sizeof want, "%s:%s", au_user, au_pass);
		ok = ct_eq(d, want);
		memset(d, 0, sizeof d);
		return ok;
	}
	if (!strncasecmp(a, "Digest ", 7)) {
		char u[64], n[64], uri[256], resp[40], ha1[33], ha2[33], exp[33], p1[256], p2[256];

		if (!field(a, "username=", u, sizeof u) || !field(a, "nonce=", n, sizeof n) ||
		    !field(a, "uri=", uri, sizeof uri) || !field(a, "response=", resp, sizeof resp))
			return 0;
		url_path(uri, p1, sizeof p1); url_path(url, p2, sizeof p2);
		if (!nonce[0] || !ct_eq(u, au_user) || !ct_eq(n, nonce) || !uri_covers(p1, p2)) return 0;
		md5s(ha1, 3, au_user, "TC100", au_pass);
		md5s(ha2, 2, method, uri, "");
		{
			struct md5 m;

			md5_init(&m);
			md5_add(&m, ha1, 32); md5_add(&m, ":", 1); md5_add(&m, n, strlen(n)); md5_add(&m, ":", 1); md5_add(&m, ha2, 32);
			md5_hex(&m, exp);
		}
		return ct_eq(exp, resp);
	}
	return 0;
}

/* wrong logins counted per source address (as src/onvifd): FAIL_MAX within a minute refuse that address for the rest of
 * its minute; 127/8 (the WHEP gateway, live.cgi, the recorder) is neither counted nor limited, and other addresses are
 * never affected. TC100_TEST_NO_EXEMPT=1 (host test build only) treats 127/8 like any address, to test with it. */
#define FAIL_MAX 20
#define FAIL_SLOTS 32
static int perip_max = 3;	/* RTSP_PERIP (rtsp.env), 1..MAXCLI: concurrent connections from one source address */
static struct { uint32_t ip; int n; time_t t0; } g_fail[FAIL_SLOTS];
static int no_exempt;

static int ip_exempt(uint32_t ip_net)
{
	return !no_exempt && (ntohl(ip_net) >> 24) == 127;
}

static int fail_find(uint32_t ip, time_t t)
{
	for (int i = 0; i < FAIL_SLOTS; i++)
		if (g_fail[i].n && g_fail[i].ip == ip) {
			if (t - g_fail[i].t0 > 60) { g_fail[i].n = 0; return -1; }
			return i;
		}
	return -1;
}

static int fail_locked(uint32_t ip, time_t t)
{
	int i = fail_find(ip, t);

	return !ip_exempt(ip) && i >= 0 && g_fail[i].n >= FAIL_MAX;
}

static void fail_note(uint32_t ip, time_t t)
{
	int i = fail_find(ip, t), o = -1;

	if (ip_exempt(ip)) return;
	if (i < 0) {	/* a free or expired slot, else the oldest one not locked (a locked address is never evicted:
			 * cycling through more addresses than slots must not unlock one) */
		for (i = 0; i < FAIL_SLOTS && g_fail[i].n && t - g_fail[i].t0 <= 60; i++)
			if (g_fail[i].n < FAIL_MAX && (o < 0 || g_fail[i].t0 < g_fail[o].t0)) o = i;
		if (i == FAIL_SLOTS) {
			if (o < 0) return;	/* every slot holds a locked address */
			i = o;
		}
		g_fail[i].ip = ip; g_fail[i].n = 0; g_fail[i].t0 = t;
	}
	g_fail[i].n++;
}

/* ---- allowed networks: TC100_NET_ALLOW="a.b.c.d/n ..." (boot.conf NET_LAN_ONLY, rtsp-launch.sh); empty or missing:
 * no filter, never a camera its owner cannot reach; 127/8 always (the recorder, live.cgi) ---- */
#define MAXNET 16
static uint32_t net_a[MAXNET], net_m[MAXNET];
static int nnet;

/* "a.b.c.d/n a.b.c.d ..." read by hand: no sscanf (glibc 2.38 headers redirect it to __isoc23_sscanf, which the
 * camera's uClibc lacks); an unreadable entry is skipped, as libnetacl */
static void net_init(void)
{
	const char *s = getenv("TC100_NET_ALLOW");

	while (s && *s && nnet < MAXNET) {
		uint32_t a = 0;
		int ok = 1, bits = 32, i;

		while (*s == ' ') s++;
		if (!*s) break;
		for (i = 0; i < 4 && ok; i++) {
			int v = 0, d = 0;

			while (*s >= '0' && *s <= '9' && d < 4) { v = v * 10 + *s++ - '0'; d++; }
			if (!d || v > 255) ok = 0;
			a = a << 8 | (uint32_t)v;
			if (ok && i < 3) { if (*s == '.') s++; else ok = 0; }
		}
		if (ok && *s == '/') {
			int d = 0;

			s++;
			bits = 0;
			while (*s >= '0' && *s <= '9' && d < 3) { bits = bits * 10 + *s++ - '0'; d++; }
			if (!d || bits > 32) ok = 0;
		}
		if (ok && *s && *s != ' ') ok = 0;
		if (ok) {
			uint32_t m = bits ? 0xffffffffu << (32 - bits) : 0;

			net_a[nnet] = a & m;
			net_m[nnet++] = m;
		}
		while (*s && *s != ' ') s++;
	}
	if (nnet) LOG("rtsp: local networks only (%d allowed)\n", nnet);
}

static int net_allowed(uint32_t ip)
{
	if (!nnet || ip >> 24 == 127) return 1;
	for (int i = 0; i < nnet; i++)
		if ((ip & net_m[i]) == net_a[i]) return 1;
	return 0;
}

/* ---- RTSP clients ---- */
struct cli {
	int fd;
	int playing, wait_idr;
	int si, described;		/* stream (0 main, 1 sub), chosen by DESCRIBE (or SETUP without it) */
	uint32_t peer;			/* client IPv4 address, network order */
	int tcp;			/* interleaved over the RTSP connection */
	int ch;				/* RTP channel when interleaved */
	struct sockaddr_in udp;		/* client RTP address */
	uint16_t seq;
	int a_ok, a_ch;			/* audio track set up, its interleaved channel */
	int a_pend;			/* TCP: audio packets queued by aud_send, flushed once at the end of aud_pump */
	struct sockaddr_in a_udp;	/* client audio RTP address */
	uint16_t a_seq;
	int v_set;			/* video track set up (a client that set up only the backchannel gets no video) */
	int b_ok, b_tcp, b_ch;		/* backchannel (the client's sound for the speaker) set up, over TCP on channel b_ch */
	struct sockaddr_in b_udp;	/* its RTP source address (UDP) */
	char sess[16];
	char nonce[33];
	time_t nonce_t;			/* when it was made */
	char buf[4096];
	int blen;
	int skip;			/* bytes still to discard of an interleaved frame larger than buf (AU-26 f) */
	unsigned long nbig;		/* such frames discarded (the first one is logged) */
	time_t last;			/* last accepted request (an unauthenticated one does not count) */
	time_t t_acc;			/* accepted at */
	int authed;			/* a request passed the password check (or none is set) */
	unsigned char *q;		/* output queue (non-blocking socket) */
	int qlen, qpos, qcap;
	int qhi;			/* most the queue held since qtrim_t */
	time_t qprog, qtrim_t;
	unsigned long dropped;
	int kill;			/* the sender thread found the connection dead: the main loop closes it (never the sender) */
	int kerr;			/* errno at that moment (0: queue limit) */
	unsigned long nfr;		/* frames of video sent (the log line of a close) */
	unsigned long long nby;		/* bytes: 64 bits, a 32-bit count wraps after ~5 h at 2 Mbit/s (review) */
	unsigned long skip_seq;		/* sender thread: queued frames up to this number came with the GOP burst of PLAY already */
};
static struct cli cl[MAXCLI];

/* ---- sender thread (RTSP_SENDER_THREAD=1; defaults stay 0; changing them needs a separate post-R16 decision) ----
 * R16: every client in bcast() cost ~2.4 ms per frame inside the capture loop, so each extra client took capture frames.
 * Design (the simplest correct one): ONE mutex, cl_mu, protects the client table cl[] (and with it the scatter-gather
 * batch `sg`, the UDP socket use and every per-client queue). The sender thread takes it per client, for the time of
 * that client's send only; the main thread takes it around the whole client section of its loop (build of the select
 * sets, STAT, accept, reads, flushes, microphone sending), around sub_off and around the "wait for an IDR" flag of an
 * encoder restart. The capture / encode part never takes it, and never waits for the network: it only copies the
 * encoded frame into the bounded queue of sndq.h (sndq_put never blocks; when full, the oldest non-IDR frame is dropped
 * and the sender then makes every client of that stream wait for the next IDR and counts a drop in `dropped`).
 * Rules: only the main thread opens or closes a connection (a send error in the sender sets `kill`, the main loop closes);
 * a client that starts to play gets the GOP cache by play_burst in the main thread, and skip_seq makes the sender ignore
 * the frames that were already in the cache (queued before the burst) so that nothing is sent twice or out of order.
 * The sender reads S[].sps/pps (written by learn_params in the main thread) without a lock: they only change when the
 * encoder parameters change, and an IDR re-sends them. Counters in STAT: snd_q (deepest queue in the interval), snd_qdrop
 * (frames dropped from the queue), snd_thr_ms (busy time of the sender) and snd_wait (ms the main thread waited for cl_mu). */
static int sndr_on;
static pthread_mutex_t cl_mu;
static pthread_t snd_th;
static struct sndq snd_q;
static unsigned long snd_seq;		/* number of the last frame queued (main thread only) */
static volatile long snd_thr_us;	/* busy time of the sender (written by it, read by the STAT line: a statistic) */
static long snd_wait_us;		/* main thread only */
#define SNDQ_FRAMES 48
#define SNDQ_BYTES (768 * 1024)

static void cl_lock(void)
{
	struct timespec a, b;

	if (!sndr_on || !pthread_mutex_trylock(&cl_mu)) return;
	clock_gettime(CLOCK_MONOTONIC, &a);
	pthread_mutex_lock(&cl_mu);
	clock_gettime(CLOCK_MONOTONIC, &b);
	snd_wait_us += (b.tv_sec - a.tv_sec) * 1000000L + (b.tv_nsec - a.tv_nsec) / 1000;
}
static void cl_unlock(void) { if (sndr_on) pthread_mutex_unlock(&cl_mu); }
static int udpfd = -1;
static int talk_nat;			/* RTSP_TALK_NAT=1 (rtsp.env): UDP backchannel RTP accepted from any port of the client host (default: the SETUP port only) */
static int talk_cfg = 1;		/* RTSP_LITE_TALK of boot.conf (anything but 0, no, off, false) */
static uint16_t srv_rtp = 5004;
static const uint32_t SSRC = 0x54433130;	/* "TC10" */

static void cli_close(struct cli *c)
{
	if (c->b_ok) talk_release((int)(c - cl));
	if (c->fd >= 0) close(c->fd);
	free(c->q);
	memset(c, 0, sizeof *c);
	c->fd = -1;
}

/* every close of a client goes through here: ONE line with the slot, address, path, transport, time connected, what was
 * sent and the reason (SUBSTREAM-LOOP). Greppable: "rtsp: client N (ip path transport) closed after S s, F frames, K KB: reason".
 * Closes are rare, but a flood of refused connections must not flood the log: at most CLOSE_LOG_MAX lines a minute, then one
 * "N more" line at the start of the next minute. Never called per packet. */
#define CLOSE_LOG_MAX 20
static void cli_end(struct cli *c, const char *fmt, ...) __attribute__((format(printf, 2, 3)));
static void cli_end(struct cli *c, const char *fmt, ...)
{
	static time_t win; static int nlog, nskip;
	time_t t = mono_t();
	char why[160], ip[16] = "?", path[24];
	va_list ap;

	if (t - win >= 60) {
		if (nskip) LOG("rtsp: %d more client closes in the last minute not logged\n", nskip);
		win = t; nlog = nskip = 0;
	}
	if (nlog >= CLOSE_LOG_MAX) { nskip++; cli_close(c); return; }
	nlog++;
	va_start(ap, fmt);
	vsnprintf(why, sizeof why, fmt, ap);
	va_end(ap);
	inet_ntop(AF_INET, &c->peer, ip, sizeof ip);
	snprintf(path, sizeof path, "%s%s%s", c->si ? "sub" : "main", c->a_ok ? "+audio" : "", c->b_ok ? "+talk" : "");
	LOG("rtsp: client %d (%s %s %s) closed after %ld s, %lu frames, %llu KB: %s\n", (int)(c - cl), ip, path,
	    c->tcp ? "tcp" : (c->v_set || c->a_ok ? "udp" : "no-transport"), (long)(t - c->t_acc), c->nfr, c->nby / 1024, why);
	cli_close(c);
}

/* output queue: the socket is non-blocking; a slow client never stalls the encoder, it just skips to the next IDR */
/* RTSP_QMAX (KB, 64..2048) sets the limit; unset: 384 KB, raised to 1.5 s of the main bit rate (at most 768 KB) so that an IDR
 * frame always fits. Read once in main(). */
static int q_cap = QMAX_DEF;
static int qburst_on = 1;	/* RTSP_QBURST=0: a late joiner whose queue cannot take the whole GOP cache waits for the next IDR */
static int qfree(struct cli *c) { return q_cap - (c->qlen - c->qpos); }

static int qsend(struct cli *c, const void *p, int n)
{
	if (c->qpos && c->qpos == c->qlen) c->qpos = c->qlen = 0;
	if (c->qlen + n > c->qcap) {
		int nc = c->qcap ? c->qcap : 16384;
		unsigned char *nq;

		if (c->qpos) {			/* compact first */
			memmove(c->q, c->q + c->qpos, c->qlen - c->qpos);
			c->qlen -= c->qpos; c->qpos = 0;
		}
		while (nc < c->qlen + n) nc *= 2;
		if (nc > q_cap + 4096) nc = q_cap + 4096;
		if (c->qlen + n > nc) return -1;
		if (nc > c->qcap) {
			nq = realloc(c->q, nc);
			if (!nq) return -1;
			c->q = nq; c->qcap = nc;
		}
	}
	memcpy(c->q + c->qlen, p, n);
	c->qlen += n;
	if (c->qlen > c->qhi) c->qhi = c->qlen;
	return 0;
}

/* The queue grows for a congested client (up to q_cap) and is not needed that big afterwards: once a second, when it is
 * empty, it is cut to what the last second needed (never below QMIN, util.h q_target). RTSP_QTRIM=0: never shrunk. */
static int qtrim_on = 1;
static void qtrim(struct cli *c, time_t now)
{
	int t;

	if (now == c->qtrim_t) return;
	c->qtrim_t = now;
	if (qtrim_on && c->q && c->qpos == c->qlen && (t = q_target(c->qhi, c->qcap, QMIN, q_cap + 4096)) < c->qcap) {
		unsigned char *nq = realloc(c->q, t);

		if (nq) { c->q = nq; c->qcap = t; c->qpos = c->qlen = 0; }
	}
	c->qhi = c->qlen - c->qpos;
}

/* push the queue out; returns -1 when the connection is gone */
static int qflush(struct cli *c)
{
	while (c->qpos < c->qlen) {
		int r = send(c->fd, c->q + c->qpos, c->qlen - c->qpos, MSG_NOSIGNAL);

		if (r < 0) {
			if (errno == EINTR) continue;
			if (errno == EAGAIN || errno == EWOULDBLOCK) return 0;
			return -1;
		}
		c->qpos += r;
		c->qprog = mono_t();
	}
	c->qpos = c->qlen = 0;
	c->qprog = mono_t();
	return 0;
}

#define UDP_IDR_MIN_S 2.0	/* at most one IDR request per stream every 2 s caused by UDP backpressure */

/* The client waits for the next IDR, natural or requested. The request itself is rate-limited per stream: if an IDR is
 * bigger than the socket buffer every IDR would hit the backpressure again and every frame would become an IDR for
 * all the clients of the stream (the UDP client never plays). 1 = ask the encoder now */
static int udp_idr_ok(int si)
{
	static double idr_req_t[2];
	double tn = now_s();

	if (si != 0 && si != 1) return 0;
	if (idr_req_t[si] != 0.0 && tn - idr_req_t[si] < UDP_IDR_MIN_S) return 0;
	idr_req_t[si] = tn;
	return 1;
}

/* Transient UDP backpressure (full qdisc/SNDBUF during Wi-Fi stalls): drop without blocking capture or killing the client */
static int udp_err_ok(struct cli *c)
{
	if (errno != EAGAIN && errno != EWOULDBLOCK && errno != ENOBUFS)
		return 0;
	if (c && !c->wait_idr) {
		c->wait_idr = 1; if (udp_idr_ok(c->si)) want_idr(c->si);
		c->dropped++;
	}
	return 1;
}

static int rtp_out(struct cli *c, const unsigned char *hdr12, const unsigned char *pl, int n)
{
	unsigned char pk[16 + RTP_PAYLOAD + 64];

	memcpy(pk + 4, hdr12, 12);
	memcpy(pk + 16, pl, n);
	if (c->tcp) {
		pk[0] = '$'; pk[1] = c->ch; pk[2] = (12 + n) >> 8; pk[3] = (12 + n) & 255;
		return qsend(c, pk, 16 + n);
	}
	if (c->wait_idr) return 0;
	return sendto(udpfd, pk + 4, 12 + n, MSG_DONTWAIT | MSG_NOSIGNAL, (struct sockaddr *)&c->udp, sizeof c->udp) < 0 ? (udp_err_ok(c) ? 0 : -1) : 0;
}

/* ---- audio: microphone (ALSA, via arecord) -> G.711 A-law -> RTP PT 8, 8 kHz mono, 20 ms per packet ----
 * arecord runs only while it is needed: an audio client plays, or the sound detection is on (level meter below). */
static int audio_on;
static pid_t aud_pid = -1, aud_dead = -1, aud_dead2 = -1;	/* arecord, and the ones stopped but not yet reaped (two close calls within a second) */
static time_t aud_dead_t, aud_dead2_t, aud_unneeded;
static int aud_fd = -1, aud_odd = -1, aud_tx, aud_gap;
static time_t aud_retry;
static uint32_t aud_ts = 0x1234;
static uint64_t aud_last_us;	/* monotonic time of the last audio packet sent */
static int aud_resume;		/* the microphone was reopened after a gap: the next packet's timestamp skips it */
static uint64_t now_us64(void);
static unsigned char aud_buf[160 * 2];
static int aud_n;
/* item 11: RTSP_ALSA_DIRECT reads the microphone with the kernel's PCM ioctls (acap.c) instead of an arecord child;
 * RTSP_AUDIO_HPF / RTSP_AUDIO_AGC / RTSP_AUDIO_DUCK process the sound that leaves the camera (adsp.c). All on unless
 * set to 0 (validated on the camera, test-queue [audio-native]; the C default since AU-09). */
static int aud_direct_cfg, aud_direct;
static const char *aud_dev = "/dev/snd/pcmC0D0c";
static struct adsp aud_dsp;
/* RTSP_AUDIO_AEC=1 (default 0): echo cancellation of the two-way audio (aec.c, apb.c, talk.c): the speaker is played by this
 * process, its samples are the reference, the microphone goes through the filter between the high-pass and the level control.
 * NULL: nothing of it runs. Needs the direct microphone (RTSP_ALSA_DIRECT, on unless 0). */
static struct aec *aud_aec;

/* ---- sound level for the sound detection (the meter of the 2.x branch, libtc100fix, same file format) ----
 * When config/sound_detection.conf has ENABLE=1, the level file (-S, default /var/run/sound_level) is rewritten every
 * 0.25 s: "<epoch> <rms_dbfs> <peak_dbfs> <events> <last_event_epoch> <last_event_dbfs>", RMS and peak of the last
 * 0.25 s around the mean (no DC offset). An event is a second whose RMS reaches the threshold (dBFS, read every 10 s
 * from <file>.threshold, written by controlscripts/sound-detection; default -30): the daemon may poll slowly and still
 * count every loud second (MIN_LOUD_SECONDS). */
static const char *snd_file = "/var/run/sound_level";
static int snd_on, snd_thr = -30, snd_last_db = -96;
static struct lvl snd_w, snd_s;
static unsigned long snd_events;
static long snd_last_ev;
static time_t snd_thr_read;

static void snd_window(void)
{
	char line[96], tf[128];
	time_t now = time(NULL), mono = mono_t();	/* now: the logged event time; mono: the threshold re-read interval */
	int n;

	lvl_merge(&snd_s, &snd_w);
	if (snd_s.n >= 8000) {			/* one second */
		int db = lvl_rms_db(&snd_s);

		if (mono - snd_thr_read >= 10) {
			FILE *f;

			snprintf(tf, sizeof tf, "%s.threshold", snd_file);
			if ((f = fopen(tf, "r"))) {
				char b[16];

				if (fgets(b, sizeof b, f)) { int t = atoi_(b); if (t <= 0 && t >= -90) snd_thr = t; }
				fclose(f);
			}
			snd_thr_read = mono;
		}
		if (db >= snd_thr) { snd_events++; snd_last_ev = (long)now; snd_last_db = db; }
		lvl_reset(&snd_s);
	}
	n = snprintf(line, sizeof line, "%ld %d %d %lu %ld %d\n", (long)now, lvl_rms_db(&snd_w), lvl_peak_db(&snd_w),
		     snd_events, snd_last_ev, snd_last_db);
	wfile(snd_file, line, n);
	lvl_reset(&snd_w);
}

static void snd_reload(void)
{
	char v[16];
	int on = cfg_get(CONF "sound_detection.conf", "", "ENABLE", v, sizeof v) && truthy(v);

	if (on != snd_on) {
		LOG("sound level: %s (%s)\n", on ? "on" : "off", snd_file);
		lvl_reset(&snd_w); lvl_reset(&snd_s);
		snd_thr_read = 0;
	}
	snd_on = on;
}

static unsigned char alaw(int s)
{
	int mask = 0xD5, e, m;

	if (s < 0) { mask = 0x55; s = -s - 1; }
	if (s > 32767) s = 32767;
	if (s < 256) return ((s >> 4) ^ mask) & 0xff;
	for (e = 1; e < 7 && s >= (512 << (e - 1)); e++) ;
	m = (s >> (e + 3)) & 0x0f;
	return (((e << 4) | m) ^ mask) & 0xff;
}

/* start the capture: the ALSA device itself (RTSP_ALSA_DIRECT, on unless 0), else arecord on a pipe (vfork + exec, no shell; the
 * child closes our sockets and devices) */
static void aud_open(void)
{
	int p[2];
	pid_t pid;

	aud_retry = mono_t() + 5;
	aud_direct = 0;
	if (aud_direct_cfg) {
		int fd = acap_open(aud_dev);
		static int said;

		if (fd >= 0) {
			aud_fd = fd; aud_direct = 1;
			if (!said) { LOG("audio: microphone read directly (%s, no arecord)\n", aud_dev); said = 1; }
			aud_n = 0; aud_odd = -1; aud_gap = 1; aud_resume = 1;
			lvl_reset(&snd_w); lvl_reset(&snd_s);
			return;
		}
		LOG("audio: %s: %s, arecord instead\n", aud_dev, strerror(errno));
	}
	if (pipe(p)) { LOG("audio: pipe: %s\n", strerror(errno)); return; }
	pid = vfork();
	if (pid == 0) {
		int i = open("/dev/null", O_WRONLY);

		dup2(p[1], 1);
		if (i >= 0) dup2(i, 2);
		for (i = 3; i < 256; i++) close(i);
		execlp("arecord", "arecord", "-q", "-D", "hw:0,0", "-f", "S16_LE", "-r", "8000", "-c", "1", "-t", "raw", (char *)NULL);
		_exit(127);
	}
	close(p[1]);
	if (pid < 0) { close(p[0]); LOG("audio: arecord failed: %s\n", strerror(errno)); return; }
	aud_pid = pid; aud_fd = p[0];
	fcntl(aud_fd, F_SETFL, fcntl(aud_fd, F_GETFL) | O_NONBLOCK);
	aud_n = 0; aud_odd = -1; aud_gap = 1; aud_resume = 1;
	lvl_reset(&snd_w); lvl_reset(&snd_s);
}

/* stop arecord without waiting for it (reaped later by aud_reap) */
static void aud_close(void)
{
	if (aud_fd >= 0) close(aud_fd);
	aud_fd = -1;
	if (aud_pid > 0) {
		kill(aud_pid, SIGTERM);
		if (aud_dead2 > 0 && waitpid(aud_dead2, NULL, WNOHANG) != 0) aud_dead2 = -1;
		if (aud_dead > 0) {	/* still not reaped: keep it in the second slot, not overwritten (a zombie, then a leaked pid) */
			if (waitpid(aud_dead, NULL, WNOHANG) != 0) aud_dead = -1;
			else if (aud_dead2 < 0) { aud_dead2 = aud_dead; aud_dead2_t = aud_dead_t; }
			else { kill(aud_dead, SIGKILL); waitpid(aud_dead, NULL, WNOHANG); aud_dead = -1; }	/* a third: SIGKILL, never a blocking wait (an arecord stuck in ALSA would hang the main loop); at worst a short-lived zombie */
		}
		aud_dead = aud_pid; aud_dead_t = mono_t();
	}
	aud_pid = -1;
}

static void aud_reap(void)
{
	if (aud_dead > 0) {
		if (waitpid(aud_dead, NULL, WNOHANG) != 0) aud_dead = -1;
		else if (mono_t() - aud_dead_t > 3) kill(aud_dead, SIGKILL);
	}
	if (aud_dead2 > 0) {
		if (waitpid(aud_dead2, NULL, WNOHANG) != 0) aud_dead2 = -1;
		else if (mono_t() - aud_dead2_t > 3) kill(aud_dead2, SIGKILL);
	}
	if (aud_pid > 0 && waitpid(aud_pid, NULL, WNOHANG) == aud_pid) {	/* arecord died by itself */
		aud_pid = -1;
		if (aud_fd >= 0) { close(aud_fd); aud_fd = -1; }
	}
}

static void aud_send(const unsigned char *pl, int n)
{
	uint64_t nu = now_us64();

	/* the RTP clock is the samples sent: after a gap (arecord died, aud_retry) it would lag the video by the whole gap for
	 * clients that stayed connected. Skip the real time that passed (8 samples per ms) beyond the previous 20 ms packet. */
	if (aud_resume) {
		if (aud_last_us && nu > aud_last_us) {
			uint64_t smp = (nu - aud_last_us) * 8 / 1000;

			if (smp > 160) aud_ts += (uint32_t)(smp - 160);
		}
		aud_resume = 0;
	}
	aud_last_us = nu;
	for (int i = 0; i < MAXCLI; i++) {
		struct cli *c = &cl[i];
		unsigned char pk[4 + 12 + 160];

		if (c->fd < 0 || !c->playing || !c->a_ok) continue;
		pk[4] = 0x80; pk[5] = 8;
		pk[6] = c->a_seq >> 8; pk[7] = c->a_seq & 255; c->a_seq++;
		pk[8] = aud_ts >> 24; pk[9] = aud_ts >> 16; pk[10] = aud_ts >> 8; pk[11] = aud_ts;
		pk[12] = (SSRC + 1) >> 24; pk[13] = ((SSRC + 1) >> 16) & 255; pk[14] = ((SSRC + 1) >> 8) & 255; pk[15] = (SSRC + 1) & 255;
		memcpy(pk + 16, pl, n);
		if (c->tcp) {
			if (qfree(c) < 4096) continue;	/* congested: audio is dropped before video is */
			pk[0] = '$'; pk[1] = c->a_ch; pk[2] = (12 + n) >> 8; pk[3] = (12 + n) & 255;
			/* queued only (AU-26 c): aud_flush sends what one aud_pump made, one send() instead of one per 20 ms packet */
			if (qsend(c, pk, 16 + n)) cli_end(c, "audio send failed (queue limit or socket error, errno=%d)", errno);
			else c->a_pend = 1;
		} else {
			(void)sendto(udpfd, pk + 4, 12 + n, MSG_DONTWAIT | MSG_NOSIGNAL, (struct sockaddr *)&c->a_udp, sizeof c->a_udp);
		}
	}
	aud_ts += n;
}

/* the TCP clients that got audio from aud_send: their queue goes out once per aud_pump (several 20 ms packets in one
 * send, in the order they were queued; a video frame is queued and flushed whole by bcast in between, so the A/V order of
 * the stream is the order of the queue as before). UDP is sent at once in aud_send, as before. */
static void aud_flush(void)
{
	for (int i = 0; i < MAXCLI; i++) {
		struct cli *c = &cl[i];

		if (!c->a_pend) continue;
		c->a_pend = 0;
		if (c->fd >= 0 && qflush(c)) cli_end(c, "audio send failed (queue limit or socket error, errno=%d)", errno);
	}
}

static uint64_t now_us64(void)
{
	struct timespec t;

	clock_gettime(CLOCK_MONOTONIC, &t);
	return (uint64_t)t.tv_sec * 1000000ULL + (uint64_t)t.tv_nsec / 1000;
}

/* what the capture has: bytes, 0 the end (arecord gone, the device failed), -1 with EAGAIN nothing yet */
static int aud_get(unsigned char *buf, int len)
{
	int r;

	if (!aud_direct) return (int)read(aud_fd, buf, len);
	r = acap_read(aud_fd, buf, len);
	if (r > 0) return r;
	if (r == 0) { errno = EAGAIN; return -1; }
	return 0;
}

/* the microphone sample through the echo canceller: high-pass, echo canceller (with the suppressor), level control */
static int aud_aec_sample(int s, int spk)
{
	s = adsp_hpf(&aud_dsp, s);
	s = aec_process(aud_aec, s);
	return adsp_rest(&aud_dsp, s, spk);
}

static void aud_pump(void)
{
	unsigned char raw[1024];
	int r, dsp = adsp_on(&aud_dsp), spk = 0, aecon = aud_aec && aud_direct, lis = lis_count() > 0;
	int rec_w = rec_audio_wanted(), out = aud_tx || rec_w || lis;
	static int dsp_active;

	if (!out) dsp_active = 0;
	else if (!dsp_active) {
		if (dsp) adsp_init(&aud_dsp, aud_dsp.hpf, aud_dsp.agc, aud_dsp.duck);
		if (aecon) aec_reset(aud_aec);
		dsp_active = 1;
	}
	/* the speaker plays (two-way audio, push-to-talk, a sound): the microphone is muted (RTSP_AUDIO_DUCK); not while a
	 * two-way audio session plays through the echo canceller, which takes care of it */
	if (out && dsp && aud_dsp.duck) spk = (talk_state() == 1 || !access("/tmp/speaker-play.lock", F_OK)) && !(aecon && talk_hold_active());
	aud_dsp.hold = out && aecon ? aec_far_active(aud_aec) : 0;	/* the level gain rises only when no echo can be in the sound */
	while ((r = aud_get(raw, sizeof raw)) > 0) {
		int rec_a = rec_w, left = 0, pn = 0;
		uint64_t tus = rec_a ? now_us64() : 0;

		/* the pipe is read at each video frame (not at each 512-byte period of arecord): the bytes still waiting
		 * in it are younger than these, so each 20 ms block is dated by what follows it (16 bytes per ms) */
		if (rec_a && aud_direct) left = acap_delay_bytes(aud_fd);
		else if (rec_a && ioctl(aud_fd, FIONREAD, &left) < 0) left = 0;
		if (out && aecon) aec_align(aud_aec, talk_queued(), r / 2 + (aud_direct ? acap_delay_bytes(aud_fd) / 2 : 0));
		unsigned char pcm[sizeof raw + 2];

		for (int i = 0; i < r; i++) {
			int s;

			if (aud_odd < 0) { aud_odd = raw[i]; continue; }
			s = (int16_t)(aud_odd | (raw[i] << 8));
			aud_odd = -1;
			if (priv_on) s = 0;	/* privacy mode: silence, and no sound level */
			else if (snd_on) { lvl_add(&snd_w, s); if (snd_w.n >= 2000) snd_window(); }	/* the meter: before the processing */
			if (!out) continue;
			if (aecon) s = aud_aec_sample(s, spk);
			else if (dsp) s = adsp_sample(&aud_dsp, s, spk);
			if (lis) { pcm[pn++] = (unsigned char)s; pcm[pn++] = (unsigned char)((unsigned)s >> 8); }
			if (aud_tx || rec_a) {
				aud_buf[aud_n++] = alaw(s);
				if (aud_n == 160) {
					if (aud_tx) aud_send(aud_buf, 160);
					if (rec_a) {
						uint64_t after = (uint64_t)(left + (r - 1 - i)) * 1000 / 16;	/* us of sound after this block */

						rec_audio(aud_buf, 160, tus > after ? tus - after : tus, aud_gap); aud_gap = 0;
					}
					aud_n = 0;
				}
			}
		}
		if (pn) lis_write(pcm, pn);
	}
	aud_flush();
	if (r == 0 || (r < 0 && errno != EAGAIN && errno != EINTR)) aud_close();
}

static int send_pkt(struct cli *c, uint32_t ts, int marker, const unsigned char *pl, int n)
{
	unsigned char h[12];
	uint32_t ssrc = S[c->si].ssrc;

	h[0] = 0x80; h[1] = (marker ? 0x80 : 0) | 96;
	h[2] = c->seq >> 8; h[3] = c->seq & 255; c->seq++;
	h[4] = ts >> 24; h[5] = ts >> 16; h[6] = ts >> 8; h[7] = ts;
	h[8] = ssrc >> 24; h[9] = ssrc >> 16; h[10] = ssrc >> 8; h[11] = ssrc;
	return rtp_out(c, h, pl, n);
}

/* one NAL unit as one packet or FU fragments (FU-A for H.264, RFC 7798 FU for H.265) */
/* ---- RTP without the two copies (RTSP_UDPSG=1, default off until H.265 is checked on the camera: the old send_pkt /
 * rtp_out path below) ----
 * A packet is a header (12 RTP bytes + the FU bytes, built in a small buffer) and the payload, which stays where it is (the
 * frame copy): UDP hands both to sendmsg as two iovecs, TCP queues the 4 byte interleave header + header, then the payload
 * (one copy, into the queue). The old path copied the payload into an FU buffer, then into a packet buffer, then sent.
 * (The batch of a frame's packets in one sendmmsg, RTSP_UDPMMSG, was removed on 2026-11-24: picture artefacts, P-09.) */
static int sg_on;

/* header: 12 RTP bytes then fl FU bytes (fu), payload pl / n left in place; 0 when fine, -1 when the client has to go
 * (as a failed sendto did) */
static int sg_pkt(struct cli *c, uint32_t ts, int marker, const unsigned char *fu, int fl, const unsigned char *pl, int n)
{
	uint32_t ssrc = S[c->si].ssrc;
	unsigned char th[4 + 16], *h = th + 4;
	struct iovec iov[2];
	struct msghdr m;

	/* a UDP client in wait_idr (backpressure) gets no more packets of this frame: they would only feed the congestion,
	 * the picture is lost until the next IDR */
	if (!c->tcp && c->wait_idr) return 0;

	if (c->tcp) { th[0] = '$'; th[1] = c->ch; th[2] = (12 + fl + n) >> 8; th[3] = (12 + fl + n) & 255; }
	h[0] = 0x80; h[1] = (marker ? 0x80 : 0) | 96;
	h[2] = c->seq >> 8; h[3] = c->seq & 255; c->seq++;
	h[4] = ts >> 24; h[5] = ts >> 16; h[6] = ts >> 8; h[7] = ts;
	h[8] = ssrc >> 24; h[9] = ssrc >> 16; h[10] = ssrc >> 8; h[11] = ssrc;
	for (int j = 0; j < fl; j++) h[12 + j] = fu[j];
	if (c->tcp) return qsend(c, th, 16 + fl) || qsend(c, pl, n) ? -1 : 0;
	iov[0].iov_base = h; iov[0].iov_len = 12 + fl;
	iov[1].iov_base = (void *)pl; iov[1].iov_len = n;
	memset(&m, 0, sizeof m);
	m.msg_name = &c->udp; m.msg_namelen = sizeof c->udp;
	m.msg_iov = iov; m.msg_iovlen = 2;
	while (sendmsg(udpfd, &m, MSG_DONTWAIT | MSG_NOSIGNAL) < 0) {
		if (errno == EINTR) continue;
		return udp_err_ok(c) ? 0 : -1;
	}
	return 0;
}

static int send_nal_sg(struct cli *c, uint32_t ts, const unsigned char *nal, int len, int last)
{
	int hevc = S[c->si].hevc;

	if (len <= RTP_PAYLOAD)
		return sg_pkt(c, ts, last, NULL, 0, nal, len);
	{
		unsigned char fu[3];
		int hl = hevc ? 2 : 1, ph = hevc ? 3 : 2, off = hl, first = 1;

		while (off < len) {
			int n = len - off > RTP_PAYLOAD - ph ? RTP_PAYLOAD - ph : len - off;
			int end = off + n >= len;

			if (hevc) {
				fu[0] = (nal[0] & 0x81) | (49 << 1);
				fu[1] = nal[1];
				fu[2] = (first ? 0x80 : 0) | (end ? 0x40 : 0) | ((nal[0] >> 1) & 63);
			} else {
				fu[0] = (nal[0] & 0xe0) | 28;
				fu[1] = (first ? 0x80 : 0) | (end ? 0x40 : 0) | (nal[0] & 31);
			}
			if (sg_pkt(c, ts, last && end, fu, ph, nal + off, n)) return -1;
			off += n; first = 0;
		}
	}
	return 0;
}

static int send_nal(struct cli *c, uint32_t ts, const unsigned char *nal, int len, int last)
{
	if (sg_on) return send_nal_sg(c, ts, nal, len, last);
	int hevc = S[c->si].hevc;

	if (len <= RTP_PAYLOAD)
		return send_pkt(c, ts, last, nal, len);
	{
		unsigned char fu[RTP_PAYLOAD + 3];
		int hl = hevc ? 2 : 1, ph = hevc ? 3 : 2, off = hl, first = 1;

		while (off < len) {
			int n = len - off > RTP_PAYLOAD - ph ? RTP_PAYLOAD - ph : len - off;
			int end = off + n >= len;

			if (hevc) {
				fu[0] = (nal[0] & 0x81) | (49 << 1);
				fu[1] = nal[1];
				fu[2] = (first ? 0x80 : 0) | (end ? 0x40 : 0) | ((nal[0] >> 1) & 63);
			} else {
				fu[0] = (nal[0] & 0xe0) | 28;
				fu[1] = (first ? 0x80 : 0) | (end ? 0x40 : 0) | (nal[0] & 31);
			}
			memcpy(fu + ph, nal + off, n);
			if (send_pkt(c, ts, last && end, fu, n + ph)) return -1;
			off += n; first = 0;
		}
	}
	return 0;
}

/* VPS (H.265), SPS and PPS in band */
static int send_ps(struct cli *c, uint32_t ts)
{
	struct strm *s = &S[c->si];

	if (s->hevc && send_nal(c, ts, s->vps, s->vps_len, 0)) return -1;
	return send_nal(c, ts, s->sps, s->sps_len, 0) || send_nal(c, ts, s->pps, s->pps_len, 0) ? -1 : 0;
}

/* tab: the NALs of the frame already found once (nal_scan of the cached copy), NULL: scan d here.
 * ps: the frame is an IDR: the parameter sets go before it unless its own NALs carry them (AU-26 d: the free encoder puts
 * VPS/SPS/PPS in front of every IDR, freeenc.h fe_encode; the stored copy was a second one, before each IDR) */
static int send_frame(struct cli *c, const unsigned char *d, int n, uint32_t ts, const struct nal_tab *tab, int ps)
{
	const struct strm *st = &S[c->si];
	int pos = 0, l, s;
	struct { int s, l; } nl[16];
	int k = 0, i;

	if (tab) {
		for (i = 0; i < tab->n && k < 16; i++) {
			if (NT(st, tab->hdr[i]) == (st->hevc ? 35 : 9)) continue;	/* access unit delimiter */
			nl[k].s = (int)tab->off[i]; nl[k].l = (int)tab->len[i]; k++;
		}
	} else
	while (k < 16 && (s = next_nal(d, n, pos, &l)) >= 0) {
		int t = NT(st, d[s]);

		pos = s + l;
		if (t == (st->hevc ? 35 : 9)) continue;		/* access unit delimiter */
		nl[k].s = s; nl[k].l = l; k++;
	}
	if (ps && HAVE_PS(st)) {
		unsigned char h[16];

		for (i = 0; i < k; i++) h[i] = d[nl[i].s];
		if (!nal_hdrs_have_ps(h, k, st->hevc) && send_ps(c, ts)) return -1;
	}
	for (i = 0; i < k; i++)
		if (send_nal(c, ts, d + nl[i].s, nl[i].l, i == k - 1)) return -1;
	c->nfr++; c->nby += n;
	return 0;
}

/* queue space a frame needs: payload, RTP/interleave headers per packet, parameter sets */
static int frame_need(int n) { return n + (n / (RTP_PAYLOAD - 2) + 12) * 18 + 400; }

/* in_snd: called by the sender thread (cl_mu taken per client here, a dead connection is only flagged); seq / gap / gapseq
 * come from the queued job (0 when called inline) */
static void bcast_x(int si, const unsigned char *d, int n, uint32_t ts, int idr, const struct nal_tab *tab,
		    int in_snd, unsigned long seq, unsigned gap, unsigned long gapseq)
{
	for (int i = 0; i < MAXCLI; i++) {
		struct cli *c = &cl[i];

		if (in_snd) pthread_mutex_lock(&cl_mu);
		do {
			if (c->fd < 0 || c->kill) break;
			if (gap && c->playing && (gap & (1u << c->si)) && gapseq > c->skip_seq) {	/* a frame before this one was dropped */
				c->wait_idr = 1; want_idr(c->si);
				c->dropped++;
			}
			if (!c->playing || c->si != si || (c->b_ok && !c->v_set)) break;
			if (seq && seq <= c->skip_seq) break;	/* already sent with the burst of PLAY */
			if (c->wait_idr && !idr) break;
			if (c->tcp && qfree(c) < frame_need(n)) {	/* congested: skip this frame, resume at the next IDR */
				c->wait_idr = 1; want_idr(c->si);
				c->dropped++;
				break;
			}
			c->wait_idr = 0;
			errno = 0;
			/* idr: parameter sets in band before every IDR that lacks them (send_frame) */
			if (send_frame(c, d, n, ts, tab, idr) || (c->tcp && qflush(c))) {
				if (in_snd) { c->kerr = errno; c->kill = 1; } else cli_end(c, "send failed (queue limit if errno=0, errno=%d)", errno);
			}
		} while (0);
		if (in_snd) pthread_mutex_unlock(&cl_mu);
	}
}

static void bcast(int si, const unsigned char *d, int n, uint32_t ts, int idr, const struct nal_tab *tab)
{
	bcast_x(si, d, n, ts, idr, tab, 0, 0, 0, 0);
}

static void *snd_main(void *arg)
{
	struct sjob *j;

	(void)arg;
	while ((j = sndq_get(&snd_q))) {
		struct timespec ta, tb;

		clock_gettime(CLOCK_MONOTONIC, &ta);
		bcast_x(j->si, j->d, (int)j->len, j->ts, j->idr, (const struct nal_tab *)j->aux, 1, j->seq, j->gap, j->gapseq);
		clock_gettime(CLOCK_MONOTONIC, &tb);
		snd_thr_us += (tb.tv_sec - ta.tv_sec) * 1000000L + (tb.tv_nsec - ta.tv_nsec) / 1000;
		free(j);
	}
	return NULL;
}

/* the capture loop's way out for an encoded frame: send inline when the binary's RTSP_SENDER_THREAD value is unset/0,
 * or hand a copy to the sender thread when the firmware launcher sets it to 1 */
static void emit_frame(int si, const unsigned char *d, int n, uint32_t ts, int idr, const struct nal_tab *tab)
{
	static unsigned lost_gap;		/* main thread only: frames lost since the last queued job (stream bits) */
	static unsigned long lost_seq;		/* and the number of the last of them */
	struct sjob *j;

	if (!sndr_on) { bcast(si, d, n, ts, idr, tab); return; }
	j = sjob_new(d, (unsigned)n, tab, tab ? (unsigned)sizeof *tab : 0);
	if (!j) {	/* no memory for the copy: the frame is lost for the clients of this stream, they resume at the next IDR.
			 * The loss rides on the next queued job, as a queue drop does (sndq.h), so the sender applies it in
			 * order: marking the clients here would let an older IDR still queued clear wait_idr and the P frames
			 * after the lost one go out */
		lost_gap |= 1u << si; lost_seq = ++snd_seq;
		return;
	}
	j->si = si; j->ts = ts; j->idr = idr; j->seq = ++snd_seq;
	if (lost_gap) { j->gap = lost_gap; j->gapseq = lost_seq; lost_gap = 0; }
	sndq_put(&snd_q, j);
}

static void reply(struct cli *c, int code, const char *txt, int cseq, const char *extra, const char *body)
{
	char b[2048];
	int n = snprintf(b, sizeof b, "RTSP/1.0 %d %s\r\nCSeq: %d\r\nServer: tc100-rtsp\r\n%s", code, txt, cseq, extra ? extra : "");

	if (body)
		n += snprintf(b + n, sizeof b - n, "Content-Type: application/sdp\r\nContent-Length: %d\r\n\r\n%s", (int)strlen(body), body);
	else
		n += snprintf(b + n, sizeof b - n, "\r\n");
	if (qsend(c, b, n) || qflush(c)) cli_end(c, "reply send failed (queue limit or socket error, errno=%d)", errno);
}

static const char *hdr(const char *req, const char *name, char *o, int osz)
{
	const char *p = req;
	int nl = strlen(name);

	while ((p = strstr(p, "\r\n")) != NULL) {
		p += 2;
		if (!strncasecmp(p, name, nl) && p[nl] == ':') {
			const char *v = p + nl + 1, *e;

			while (*v == ' ') v++;
			e = strstr(v, "\r\n");
			if (!e) e = v + strlen(v);
			snprintf(o, osz, "%.*s", (int)(e - v), v);
			return o;
		}
	}
	return NULL;
}

static void play_burst(struct cli *c)
{
	struct strm *s = &S[c->si];
	int need = 400;

	c->skip_seq = snd_seq;	/* sender thread: what is queued now is in the cache (and in this burst) already */
	if (c->b_ok && !c->v_set) return;

	for (int i = 0; i < s->ncache; i++) need += frame_need(s->cache[i].len);
	/* smart mode: a cached GOP longer than the base GOP is old video (up to 5 s, 25 s at the idle frame rate, unpaced on UDP):
	 * no burst, the client waits for the next keyframe, which it asks the encoder for (want_idr below) */
	int cok = s->cache_ok && !(s->smart && s->ncache > (int)s->pa.gop);

	if (cok && s->ncache && (!c->tcp || qfree(c) > need)) {
		c->wait_idr = 0;	/* before the burst: an unpaced UDP GOP that hits backpressure sets it again (udp_err_ok) and must stay set */
		for (int i = 0; i < s->ncache; i++)
			if (send_frame(c, s->cache[i].d, s->cache[i].len, s->cache[i].ts, NULL, i == 0)) { cli_end(c, "send failed in the GOP burst of PLAY (errno=%d)", errno); return; }
		if (c->tcp && qflush(c)) { cli_end(c, "send failed in the GOP burst of PLAY (errno=%d)", errno); return; }
	} else if (qburst_on && c->tcp && cok && s->ncache && qfree(c) > 400 + frame_need(s->cache[0].len)) {
		/* the whole GOP does not fit the (smaller) queue: send the IDR and the P frames that fit, then wait for the next
		 * IDR: the client has a picture at once instead of after up to a GOP */
		int k = 0, sum = 400;

		while (k < s->ncache && sum + frame_need(s->cache[k].len) < qfree(c)) sum += frame_need(s->cache[k++].len);
		for (int i = 0; i < k; i++)
			if (send_frame(c, s->cache[i].d, s->cache[i].len, s->cache[i].ts, NULL, i == 0)) { cli_end(c, "send failed in the GOP burst of PLAY (errno=%d)", errno); return; }
		if (qflush(c)) { cli_end(c, "send failed in the GOP burst of PLAY (errno=%d)", errno); return; }
		c->wait_idr = 1; want_idr(c->si);
	} else {
		c->wait_idr = 1; want_idr(c->si);	/* e.g. the GOP is longer than the cache (smart mode): the next keyframe soon */
	}
}

/* two-way audio: on in boot.conf (RTSP_LITE_TALK, default on) and only with the RTSP password: without one, anybody on the
 * network could talk through the camera's speaker */
static int talk_enabled(void) { return talk_cfg && au_on; }

static void handle(struct cli *c, char *req, int cseq_default)
{
	char m[16] = "", url[256] = "", v[300], ex[512];
	int cseq = cseq_default;
	struct sockaddr_in me;
	socklen_t ml = sizeof me;
	char host[32] = "0.0.0.0";

	{	/* "METHOD URL RTSP/1.0" */
		int i = 0, j = 0;

		while (req[i] && req[i] != ' ' && i < 15) { m[i] = req[i]; i++; }
		m[i] = 0;
		while (req[i] == ' ') i++;
		while (req[i] && req[i] != ' ' && req[i] != '\r' && j < 255) url[j++] = req[i++];
		url[j] = 0;
	}
	if (hdr(req, "CSeq", v, sizeof v)) cseq = num(v);
	if (!getsockname(c->fd, (struct sockaddr *)&me, &ml)) inet_ntop(AF_INET, &me.sin_addr, host, sizeof host);

	if (au_on && strcmp(m, "OPTIONS")) {
		time_t tn = mono_t();
		int locked = !c->authed && fail_locked(c->peer, tn);	/* a connection that already passed is not cut off by another one's failures */

		if (locked || !auth_ok(req, m, url, c->nonce)) {
			char ch[400];

			if (locked) {	/* guessing from this address: refused unchecked for the rest of its minute */
				reply(c, 401, "Unauthorized", cseq, NULL, NULL);
				return;
			}
			if (hdr(req, "Authorization", v, sizeof v)) fail_note(c->peer, tn);	/* a wrong answer, not the first request */
			if (!c->nonce[0] || tn - c->nonce_t > 300) { au_nonce(c->nonce); c->nonce_t = tn; }
			snprintf(ch, sizeof ch, "WWW-Authenticate: Digest realm=\"TC100\", nonce=\"%s\"\r\nWWW-Authenticate: Basic realm=\"TC100\"\r\n", c->nonce);
			reply(c, 401, "Unauthorized", cseq, ch, NULL);
			return;
		}
	}
	if (!au_on || strcmp(m, "OPTIONS")) c->authed = 1;
	if (c->authed) c->last = mono_t();
	if (!strcmp(m, "OPTIONS")) {
		reply(c, 200, "OK", cseq, "Public: OPTIONS, DESCRIBE, SETUP, PLAY, PAUSE, TEARDOWN, GET_PARAMETER\r\n", NULL);
	} else if (!strcmp(m, "DESCRIBE")) {
		char sdp[1536], base[300], fm[600];
		struct strm *s;

		if (!c->playing) { c->si = S[1].on && url_is_sub(url); c->described = 1; }
		s = &S[c->si];
		if (!HAVE_PS(s)) { reply(c, 503, "Service Unavailable", cseq, NULL, NULL); return; }
		if (s->hevc) snprintf(fm, sizeof fm, "%s", s->sprop);
		else snprintf(fm, sizeof fm, "packetization-mode=1;profile-level-id=%s;sprop-parameter-sets=%s", s->plid, s->sprop);
		snprintf(base, sizeof base, "Content-Base: %s%s\r\n", url, url[0] && url[strlen(url) - 1] == '/' ? "" : "/");
		snprintf(sdp, sizeof sdp,
			 "v=0\r\no=- 1 1 IN IP4 %s\r\ns=TC100\r\nc=IN IP4 0.0.0.0\r\nt=0 0\r\na=control:*\r\n"
			 "m=video 0 RTP/AVP 96\r\na=rtpmap:96 %s/90000\r\n"
			 "a=fmtp:96 %s\r\na=control:track1\r\n",
			 host, s->hevc ? "H265" : "H264", fm);
		if (audio_on) strncat(sdp, "m=audio 0 RTP/AVP 8\r\na=rtpmap:8 PCMA/8000\r\na=control:track2\r\n", sizeof sdp - strlen(sdp) - 1);
		if (talk_enabled() && hdr(req, "Require", v, sizeof v) && strstr(v, "backchannel"))	/* ONVIF backchannel: the client sends here */
			strncat(sdp, "m=audio 0 RTP/AVP 8\r\na=rtpmap:8 PCMA/8000\r\na=control:track3\r\na=sendonly\r\n", sizeof sdp - strlen(sdp) - 1);
		reply(c, 200, "OK", cseq, base, sdp);
	} else if (!strcmp(m, "SETUP")) {
		char tr[300];

		if (!hdr(req, "Transport", tr, sizeof tr)) { reply(c, 461, "Unsupported Transport", cseq, NULL, NULL); return; }
		/* a track that is not offered (talk off, audio off) must not fall through to the video branch and overwrite its transport */
		if ((strstr(url, "track3") && !talk_enabled()) || (strstr(url, "track2") && !audio_on)) {
			reply(c, 404, "Not Found", cseq, NULL, NULL);
			return;
		}
		/* video and audio share c->tcp: a second track over the other transport would send the first one wrong (R3) */
		if ((c->v_set || c->a_ok) && !strstr(url, "track3") && !!strstr(tr, "TCP") != !!c->tcp) {
			reply(c, 461, "Unsupported Transport", cseq, NULL, NULL);
			return;
		}
		if (!c->described && !c->playing) c->si = S[1].on && url_is_sub(url);	/* SETUP without DESCRIBE */
		if (!c->sess[0]) snprintf(c->sess, sizeof c->sess, "%08x", (unsigned)(time(NULL) ^ (c - cl) * 7919));
		if (talk_enabled() && strstr(url, "track3")) {	/* backchannel: sound from the client to the speaker */
			if (strstr(tr, "TCP")) {
				char *q = strstr(tr, "interleaved=");

				c->b_tcp = 1; c->b_ch = q ? num(q + 12) : 4;
				snprintf(ex, sizeof ex, "Transport: RTP/AVP/TCP;unicast;interleaved=%d-%d\r\nSession: %s;timeout=" STR(SESS_TO_S) "\r\n", c->b_ch, c->b_ch + 1, c->sess);
			} else {
				char *q = strstr(tr, "client_port=");
				struct sockaddr_in pe;
				socklen_t pl = sizeof pe;

				if (!q || getpeername(c->fd, (struct sockaddr *)&pe, &pl)) { reply(c, 461, "Unsupported Transport", cseq, NULL, NULL); return; }
				c->b_tcp = 0; c->b_udp = pe; c->b_udp.sin_port = htons(num(q + 12));
				snprintf(ex, sizeof ex, "Transport: RTP/AVP;unicast;client_port=%d-%d;server_port=%d-%d\r\nSession: %s;timeout=" STR(SESS_TO_S) "\r\n",
					 num(q + 12), num(q + 12) + 1, srv_rtp, srv_rtp + 1, c->sess);
			}
			c->b_ok = 1;
			reply(c, 200, "OK", cseq, ex, NULL);
			return;
		}
		if (audio_on && strstr(url, "track2")) {	/* audio track */
			if (strstr(tr, "TCP")) {
				char *q = strstr(tr, "interleaved=");

				c->tcp = 1; c->a_ch = q ? num(q + 12) : 2;
				snprintf(ex, sizeof ex, "Transport: RTP/AVP/TCP;unicast;interleaved=%d-%d\r\nSession: %s;timeout=" STR(SESS_TO_S) "\r\n", c->a_ch, c->a_ch + 1, c->sess);
			} else {
				char *q = strstr(tr, "client_port=");
				struct sockaddr_in pe;
				socklen_t pl = sizeof pe;

				if (!q || getpeername(c->fd, (struct sockaddr *)&pe, &pl)) { reply(c, 461, "Unsupported Transport", cseq, NULL, NULL); return; }
				c->tcp = 0; c->a_udp = pe; c->a_udp.sin_port = htons(num(q + 12));
				snprintf(ex, sizeof ex, "Transport: RTP/AVP;unicast;client_port=%d-%d;server_port=%d-%d\r\nSession: %s;timeout=" STR(SESS_TO_S) "\r\n",
					 num(q + 12), num(q + 12) + 1, srv_rtp, srv_rtp + 1, c->sess);
			}
			c->a_seq = (uint16_t)(time(NULL) * 17);
			c->a_ok = 1;
			reply(c, 200, "OK", cseq, ex, NULL);
			return;
		}
		if (strstr(tr, "TCP")) {
			char *q = strstr(tr, "interleaved=");

			c->tcp = 1; c->ch = q ? num(q + 12) : 0;
			snprintf(ex, sizeof ex, "Transport: RTP/AVP/TCP;unicast;interleaved=%d-%d\r\nSession: %s;timeout=" STR(SESS_TO_S) "\r\n", c->ch, c->ch + 1, c->sess);
		} else {
			char *q = strstr(tr, "client_port=");
			struct sockaddr_in pe;
			socklen_t pl = sizeof pe;

			if (!q || getpeername(c->fd, (struct sockaddr *)&pe, &pl)) { reply(c, 461, "Unsupported Transport", cseq, NULL, NULL); return; }
			c->tcp = 0; c->udp = pe; c->udp.sin_port = htons(num(q + 12));
			snprintf(ex, sizeof ex, "Transport: RTP/AVP;unicast;client_port=%d-%d;server_port=%d-%d\r\nSession: %s;timeout=" STR(SESS_TO_S) "\r\n",
				 num(q + 12), num(q + 12) + 1, srv_rtp, srv_rtp + 1, c->sess);
		}
		c->seq = (uint16_t)(time(NULL) * 31);
		c->v_set = 1;
		reply(c, 200, "OK", cseq, ex, NULL);
	} else if (!strcmp(m, "PLAY")) {
		snprintf(ex, sizeof ex, "Range: npt=0.000-\r\nSession: %s\r\n", c->sess);
		reply(c, 200, "OK", cseq, ex, NULL);
		if (c->fd >= 0) { c->playing = 1; play_burst(c); }
	} else if (!strcmp(m, "PAUSE")) {
		c->playing = 0;
		snprintf(ex, sizeof ex, "Session: %s\r\n", c->sess);
		reply(c, 200, "OK", cseq, ex, NULL);
	} else if (!strcmp(m, "GET_PARAMETER") || !strcmp(m, "SET_PARAMETER")) {
		snprintf(ex, sizeof ex, "Session: %s\r\n", c->sess);
		reply(c, 200, "OK", cseq, ex, NULL);
	} else if (!strcmp(m, "TEARDOWN")) {
		reply(c, 200, "OK", cseq, NULL, NULL);
		if (c->fd >= 0) cli_end(c, "TEARDOWN received");
	} else {
		reply(c, 501, "Not Implemented", cseq, NULL, NULL);
	}
}

/* Where a new connection goes (-1: refused). At most perip_max per source address (127/8 exempt); when the table is full,
 * a connection that is not authenticated goes first, whatever its age, from the address with the most connections (oldest
 * of them); then the old rule: the client idle the longest that does not play. A playing client is never evicted (R1). */
static int cli_count_ip(uint32_t ip)
{
	int n = 0;

	for (int k = 0; k < MAXCLI; k++) if (cl[k].fd >= 0 && cl[k].peer == ip) n++;
	return n;
}

static int cli_victim(uint32_t only_ip, int use_ip, time_t nowt)
{
	int k, v = -1, vs = -1;

	for (k = 0; k < MAXCLI; k++) {	/* not authenticated: any age */
		int sc;

		if (cl[k].fd < 0 || cl[k].authed || cl[k].playing || (use_ip && cl[k].peer != only_ip)) continue;
		sc = ip_exempt(cl[k].peer) ? 0 : cli_count_ip(cl[k].peer);
		if (v < 0 || sc > vs || (sc == vs && cl[k].t_acc < cl[v].t_acc)) { v = k; vs = sc; }
	}
	if (v >= 0) return v;
	for (k = 0; k < MAXCLI; k++)
		if (cl[k].fd >= 0 && (!use_ip || cl[k].peer == only_ip) && !cl[k].playing && nowt - cl[k].last >= 2 && (v < 0 || cl[k].last < cl[v].last)) v = k;
	return v;
}

static int accept_slot(uint32_t ip, time_t nowt)
{
	int i, v;

	if (!ip_exempt(ip) && cli_count_ip(ip) >= perip_max) {	/* one address may not take the slots of the others */
		v = cli_victim(ip, 1, nowt);
		if (v < 0) return -1;
		cli_end(&cl[v], "replaced by a new connection from the same address (RTSP_PERIP=%d, idle %ld s)", perip_max, (long)(nowt - cl[v].last));
		return v;
	}
	for (i = 0; i < MAXCLI && cl[i].fd >= 0; i++) ;
	if (i < MAXCLI) return i;
	v = cli_victim(0, 0, nowt);
	if (v < 0) return -1;
	cli_end(&cl[v], "replaced by a new connection, table full (%d slots, idle %ld s)", MAXCLI, (long)(nowt - cl[v].last));
	return v;
}

/* read what the client sent: RTSP requests, interleaved RTCP frames are skipped */
static void cli_read(struct cli *c)
{
	int r = recv(c->fd, c->buf + c->blen, sizeof c->buf - 1 - c->blen, 0);

	if (r <= 0) {
		if (r < 0 && (errno == EAGAIN || errno == EINTR)) return;
		if (r == 0) cli_end(c, "peer closed (recv 0, last request %ld s ago)", (long)(mono_t() - c->last));
		else cli_end(c, "socket error on recv, errno=%d (%s)", errno, strerror(errno));
		return;
	}
	c->blen += r;
	c->buf[c->blen] = 0;
	for (;;) {
		char *e;
		int used;

		if (c->skip) {	/* the rest of an oversize interleaved frame: dropped as it arrives */
			int k = c->blen < c->skip ? c->blen : c->skip;

			memmove(c->buf, c->buf + k, c->blen - k);
			c->blen -= k; c->skip -= k;
			c->buf[c->blen] = 0;
			if (!c->blen) return;
			continue;
		}
		if (c->blen >= 4 && (unsigned char)c->buf[0] == '$') {
			int len = 4 + ((unsigned char)c->buf[2] << 8 | (unsigned char)c->buf[3]);

			if (len > (int)sizeof c->buf - 1) {	/* AU-26 f: it can never fit (the buffer filled up and the next */
				/* recv of 0 bytes ended the client as "peer closed"): skip its len bytes, header included */
				if (!c->nbig++) LOG("rtsp: client %d: interleaved frame of %d bytes on channel %u is larger than the %d-byte buffer: discarded\n",
						    (int)(c - cl), len, (unsigned char)c->buf[1], (int)sizeof c->buf - 1);
				c->skip = len;
				continue;
			}
			if (c->blen < len) return;
			if (c->b_ok && c->b_tcp && c->playing && (unsigned char)c->buf[1] == c->b_ch)
				talk_rtp((int)(c - cl), (const unsigned char *)c->buf + 4, len - 4, now_us64());
			memmove(c->buf, c->buf + len, c->blen - len);
			c->blen -= len;
			c->buf[c->blen] = 0;	/* or strstr below finds the end of an old request in the bytes just consumed */
			continue;
		}
		if (c->buf[0] == '\r' || c->buf[0] == '\n') {	/* blank lines between requests are ignored (RFC 2326 4.1) */
			int k = 0;

			while (k < c->blen && (c->buf[k] == '\r' || c->buf[k] == '\n')) k++;
			memmove(c->buf, c->buf + k, c->blen - k);
			c->blen -= k;
			c->buf[c->blen] = 0;
			if (!c->blen) return;
			continue;
		}
		e = strstr(c->buf, "\r\n\r\n");
		if (!e) {
			if (c->blen >= (int)sizeof c->buf - 1) cli_end(c, "request larger than the buffer (no header end in %d bytes)", c->blen);
			return;
		}
		used = e + 4 - c->buf;
		if (used > c->blen) { cli_end(c, "malformed request"); return; }	/* never past what was received */
		{	/* Content-Length: SET_PARAMETER, GET_PARAMETER and ANNOUNCE may carry a body; it is consumed with the request
			 * (else it would be read as the next request), waited for if it has not all arrived, never past the buffer */
			char sv = e[2], cv[24];
			int bl = 0;

			e[2] = 0;
			if (hdr(c->buf, "Content-Length", cv, sizeof cv)) bl = num(cv);
			e[2] = sv;
			if (bl > 0) {
				if (bl > (int)sizeof c->buf - 1 - used) { cli_end(c, "request body of %d bytes does not fit the buffer", bl); return; }
				if (c->blen < used + bl) return;
				used += bl;
			}
		}
		*e = 0;
		strcat(c->buf, "\r\n");	/* keeps the header scanner happy on the last line */
		handle(c, c->buf, 1);
		if (c->fd < 0) return;
		memmove(c->buf, c->buf + used, c->blen - used);
		c->blen -= used;
		c->buf[c->blen] = 0;
	}
}

/* ---- motion detection: luma grid, ignored zones, sensitivity ---------------------------------------------------
 * On while /tmp/tc100_md exists (setconf -k p 1: controlscripts/motion-detection, the web UI, MQTT) and
 * rtspserver.conf says mdenabled=1 (no line = off). 4 times a second the luma of a 64x36 grid is compared with the previous
 * sample, leaving out the cells whose centre lies in a zone of config/motion_zones.conf (as md.c did on 2.x).
 * Sensitivity 1-100: /tmp/tc100_md_sens (setconf -k m), else rtspserver.conf mdsens. /tmp/rec_control gets "1" on
 * motion and "0" 8 s after it stopped: the detection monitor (MQTT event, snapshot, LED) and the recorder read it.
 * /var/run/md_zones: what the detector uses, the 2.x line (action.cgi md_zones_info). */
#define MD_GW 64
#define MD_GH 36
static int md_on, md_conf_on = 1, md_conf_sens = 60, md_sens = 60, md_nz, md_watch = MD_GW * MD_GH, md_motion;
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
static double md_t, md_tlast, md_since;
static int idle_fps, idle_after = 10;	/* boot.conf IDLE_FPS (0 = off), IDLE_AFTER: lower rate while nothing moves */
/* boot.conf IDLE_WHEN (item 31): still = while nothing moves (needs motion detection, the default); unwatched = while no
 * RTSP client plays and no browser watches the live view (a client back: the full rate at once); night = in night mode
 * (black and white). Any of them: a motion or sound event gives the full rate for IDLE_AFTER seconds. */
#define IDLE_STILL 0
#define IDLE_UNWATCHED 1
#define IDLE_NIGHT 2
static int idle_when, idle_night;
static double snd_t;			/* time of the last sound event (now_s clock) */

static void md_reload(int conf_changed, int zones_changed)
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

static void md_frame(const unsigned char *sy, double tn)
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
	for (y = 0; y < MD_GH; y++)
		for (x = 0; x < MD_GW; x++) cur[n++] = sy[(y * (H / MD_GH) + H / MD_GH / 2) * W + x * (W / MD_GW) + W / MD_GW / 2];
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

/* ---- motion from the encoder (RTSP_MD_ENC, on unless 0, item 19 of the implementer list) ----
 * A second detector on top of the luma grid, from what the encoder already computes: in VBR a still scene gives
 * small P frames, motion makes them several times bigger. Each main-stream P frame is compared with a slow running
 * mean of the P frame sizes; 3 frames in a row above x2 (sensitivity 100) .. x6 (sensitivity 1), x3.6 at the default
 * 60, count as motion (as the grid: /tmp/rec_control, MQTT, recording, idle frame rate). The motion zones do not apply
 * to it (the whole picture). In CBR the encoder evens the frame sizes out: it stays nearly silent there. No pixel is
 * read: no CPU cost. On unless RTSP_MD_ENC=0 (validated on the camera, test-queue [md-enc]; the C default since AU-09).
 * R1 (audit 2026-11-24): the mean learns calm frames only, so a new budget per picture that makes every P frame
 * bigger without motion (the capture rate in use going down: night set, low light, idle rate; an ABR step up; a main
 * encoder reopened at the configured rate after ABR lowered it) left it below them for good: motion all night.
 * md_enc_track() follows the main free encoder's budget per picture (bytes, rc.budget) at every picture:
 * - bigger: md_enc_restart(), the mean starts again; its warm-up (at least MD_ENC_WARM_N P frames and MD_ENC_WARM_S
 *   seconds: the rate control takes several pictures to reach a new budget) teaches it every frame at 1/4 weight and
 *   never triggers. At an idle rate of 1-2 fps that is 3-6 s without this detector.
 * - smaller (rate up: idle -> full on motion, night -> day; an ABR step down): no restart, which would teach the
 *   mean the frames of the person who just walked in. In CBR the P frames follow the budget: the mean is scaled by
 *   new / old, and a hold (MD_ENC_WARM_N P frames and MD_ENC_HOLD_S) neither triggers nor learns while the rate
 *   control comes down to the new budget (the first pictures keep the old size). In VBR a calm picture sits under
 *   the ceiling and its size does not follow the budget: the mean is kept as it is.
 * The smart floor released without motion also restarts it (below). The vendor encoder has no budget to follow. */
#define MD_ENC_WARM_N 6
#define MD_ENC_WARM_S 1.5
#define MD_ENC_HOLD_S 0.5
static int md_enc_on, md_enc_hits;
static uint32_t md_enc_base;	/* running mean of the P frame sizes, x16 */
static int md_enc_warm, md_enc_learn;	/* P frames left of a warm-up (learn 1) or a hold (learn 0) */
static double md_enc_wend, md_enc_wlen;	/* it also lasts md_enc_wlen s from its first P frame, until md_enc_wend */
static uint32_t md_enc_bud;	/* the main free encoder's budget per picture last seen, bytes (0: none yet) */

static void md_enc_window(int learn, double len) { md_enc_warm = MD_ENC_WARM_N; md_enc_learn = learn; md_enc_wend = 0; md_enc_wlen = len; }

static void md_enc_restart(void) { md_enc_base = 0; md_enc_hits = 0; md_enc_window(1, MD_ENC_WARM_S); }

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

static void md_enc_track(uint32_t budget, int cbr)
{
	if (budget == md_enc_bud) return;
	md_enc_budget(md_enc_bud, budget, cbr);
	md_enc_bud = budget;
}

static void md_enc_frame(uint32_t len, int idr, double tn)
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

/* ---- local recording (rec.c): settings of boot.conf, as on 2.x (Settings -> Recording) -------------------------
 * REC_LOCAL=1 turns it on (controlscripts/recording start|stop writes it); REC_WHEN=offline|always|motion;
 * REC_STREAM=main|sub; REC_SEGMENT_SEC, REC_RESERVE_MB, REC_OFFLINE_SEC, REC_POSTROLL_SEC, REC_RING_KB;
 * REC_CLIENT = the recorder's IPv4 address, else the host of FRIGATE_URL (config/frigate_live.conf), else any client.
 * Read again whenever boot.conf changes: no restart needed. */
static const char *rec_dir = "/mnt/DCIM";
static int rec_sub, rec_mode;
static uint32_t rec_client;		/* network order, 0 = any client */
static time_t snd_pulse;		/* sound event for the motion recording (controlscripts/sound-detection) */

/* the words of config-transaction.sh's bool type: 1 true on yes enabled (a hand edit must read the same here and in the page) */
static int cfg_flag(const char *file, const char *key)
{
	char v[16];

	return cfg_get(file, "", key, v, sizeof v) && (!strcmp(v, "1") || !strcmp(v, "true") || !strcmp(v, "on") || !strcmp(v, "yes") || !strcmp(v, "enabled"));
}

static int cfg_num(const char *file, const char *key, int def)
{
	char v[32];

	return cfg_get(file, "", key, v, sizeof v) && v[0] >= '0' && v[0] <= '9' ? atoi_(v) : def;
}

static uint32_t ip_of(const char *v)	/* dotted quad, alone or as the host of a URL; 0 when none */
{
	const char *p = strstr(v, "://");
	char h[32];
	int i = 0;
	struct in_addr a;

	p = p ? p + 3 : v;
	while (*p && *p != ':' && *p != '/' && i < 31) h[i++] = *p++;
	h[i] = 0;
	for (i = 0; h[i]; i++) if (h[i] != '.' && (h[i] < '0' || h[i] > '9')) return 0;
	return h[0] && inet_aton(h, &a) ? a.s_addr : 0;
}

static void rec_reload(void)
{
	static struct rec_cfg last;
	static const char *mn[] = { "off", "always", "offline (while the recorder does not receive the stream)", "motion" };
	struct rec_cfg rc;
	char v[200];
	const char *bc = CONF "boot.conf";

	memset(&rc, 0, sizeof rc);
	snprintf(rc.dir, sizeof rc.dir, "%s", rec_dir);
	snprintf(rc.status, sizeof rc.status, "/var/run/tc100rec");
	snprintf(rc.fo_hook, sizeof rc.fo_hook, "/mnt/scripts/rec-failover-event.sh");	/* MQTT entity "Recording failover" */
	if (cfg_get(bc, "", "REC_LOCAL", v, sizeof v) && truthy(v)) {
		rc.mode = REC_OFFLINE;
		if (cfg_get(bc, "", "REC_WHEN", v, sizeof v))
			rc.mode = !strcmp(v, "always") ? REC_ALWAYS : !strcmp(v, "motion") ? REC_MOTION : REC_OFFLINE;
	}
	rc.segment_s = cfg_num(bc, "REC_SEGMENT_SEC", 300);
	rc.reserve_mb = cfg_num(bc, "REC_RESERVE_MB", 256);
	rc.offline_s = cfg_num(bc, "REC_OFFLINE_SEC", 5);
	rc.postroll_s = cfg_num(bc, "REC_POSTROLL_SEC", 30);
	rc.ring_kb = cfg_num(bc, "REC_RING_KB", 1024);
	rc.audio = cfg_num(bc, "REC_AUDIO", 1) != 0;
	rc.keep_events = cfg_num(bc, "REC_KEEP_EVENTS", 1) != 0;	/* boot.conf.dist and migrate-rc28-defaults.sh: 1 */
	{	/* rtsp.env: the recorded sound is AAC-LC (browsers play it) unless RTSP_REC_AAC=0 (A-law); RTSP_REC_AAC_KBPS its mean bit rate */
		const char *ea = getenv("RTSP_REC_AAC"), *ek = getenv("RTSP_REC_AAC_KBPS");
		int kb = ek && *ek ? num(ek) : 0;

		rc.aac = !(ea && ea[0] == '0');
		rc.aac_bps = (kb >= 8 && kb <= 48 ? kb : 24) * 1000;
	}
	rec_sub = cfg_get(bc, "", "REC_STREAM", v, sizeof v) && !strcmp(v, "sub");
	rec_client = 0;
	if (cfg_get(bc, "", "REC_CLIENT", v, sizeof v) && v[0]) rec_client = ip_of(v);
	else if (cfg_get(CONF "frigate_live.conf", "", "FRIGATE_URL", v, sizeof v)) rec_client = ip_of(v);
	rec_mode = rc.mode;
	if (!memcmp(&rc, &last, sizeof rc)) return;
	last = rc;
	if (rc.mode != REC_OFF || rec_active())
		LOG("recording: %s, %s stream, %s, %d s files, keep %d MB free, into %s\n", mn[rc.mode & 3], rec_sub ? "sub" : "main",
		    rc.audio ? (rc.aac ? "with sound (AAC-LC)" : "with sound (G.711 A-law)") : "no sound", rc.segment_s, rc.reserve_mb, rc.dir);
	rec_config(&rc);
}

/* someone receives the stream (for REC_WHEN=offline): a playing client, not local, from REC_CLIENT when set, whose
 * data flows (a recorder that lost the network keeps its TCP connection open for a while; its queue gives it away) */
static int rec_watched(void)
{
	time_t now = mono_t();

	for (int i = 0; i < MAXCLI; i++) {
		const struct cli *c = &cl[i];
		const unsigned char *ip = (const unsigned char *)&c->peer;

		if (c->fd < 0 || !c->playing || ip[0] == 127) continue;
		if (rec_client && c->peer != rec_client) continue;
		if (c->tcp && c->qpos < c->qlen && now - c->qprog >= 3) continue;
		return 1;
	}
	return 0;
}

/* ---- encoders ---- */
/* ---- direct capture (default; RTSP_DIRECT=0: copy): the encoder and the JPEG engine read the V4L2 capture buffer itself ----------
 * No 3 MB copy per frame: the corrections (white balance, OSD, masks, B/W) are made in place, the data cache is
 * cleaned over the buffer, and libakuio (akuio_map_extra) translates its addresses for the encoder.
 * The capture driver gives the physical address of each buffer (AK39_VI_G_PHYS, kernel patch 0006 since 2026-10-22:
 * every 6.6 kernel this runs on). Without it the server uses the copy mode. (The search of the buffers in RAM through
 * /dev/mem, for a kernel without the ioctl, was removed on 2026-11-24, audit.) Done before STREAMON. */
#ifndef TC100_HOST_TEST
static void dclean(void *a, unsigned long n)	/* ARM cacheflush: cleans the data cache over [a, a + n) */
{
	register long r0 __asm__("r0") = (long)a, r1 __asm__("r1") = (long)a + (long)n, r2 __asm__("r2") = 0,
		r7 __asm__("r7") = 0xf0002;

	__asm__ volatile ("svc 0" : "+r"(r0) : "r"(r1), "r"(r2), "r"(r7) : "memory");
}

struct ak39_vi_phys { uint32_t index, phys_y, phys_uv, size; };
#define AK39_VI_G_PHYS _IOWR('V', BASE_VIDIOC_PRIVATE + 0, struct ak39_vi_phys)

static int direct_setup(int vfd, void **vb, unsigned n, unsigned len)
{
	int (*mx)(unsigned long, unsigned long, unsigned long) =
		(int (*)(unsigned long, unsigned long, unsigned long))dlsym(RTLD_DEFAULT, "akuio_map_extra");
	uint32_t found[4] = { 0 };
	unsigned i;

	if (!mx) { LOG("direct capture: libakuio has no akuio_map_extra (copy mode)\n"); return 0; }
	if (n > 4 || !n) { LOG("direct capture: %u capture buffers (copy mode)\n", n); return 0; }
	for (i = 0; i < n; i++) {
		struct ak39_vi_phys ph = { i, 0, 0, 0 };
		int r = ioctl(vfd, AK39_VI_G_PHYS, &ph);

		if (r < 0 || !ph.phys_y || ph.size < len) {
			LOG("direct capture: buffer %u: %s (copy mode)\n", i, r < 0 ? strerror(errno) : "no usable physical address from the driver");
			return 0;
		}
		found[i] = ph.phys_y;
	}
	for (i = 0; i < n; i++)
		if (mx((unsigned long)vb[i], found[i], len)) {
			for (i = 0; i < n; i++) mx((unsigned long)vb[i], 0, 0);
			LOG("direct capture: libakuio refused the capture buffers (copy mode)\n");
			return 0;
		}
	for (i = 0; i < n; i++) LOG("direct capture: buffer %u at %#lx (%u bytes, from the driver)\n", i, (unsigned long)found[i], len);
	return 1;
}
#else
static void dclean(void *a, unsigned long n) { (void)a; (void)n; }
#endif

/* ---- automatic bit rate (RTSP_ABR, on unless 0, item 18 of the implementer list) ----
 * Every STAT tick (5 s): when TCP clients of the stream had to skip 3 frames or more (their queue full: the Wi-Fi or
 * the network cannot carry the bit rate), the main stream's bit rate goes down by 30 %, not below RTSP_ABR_MIN
 * (default a quarter of the setting, 200 kbit/s at least); after 30 s without a skipped frame it goes back up by a
 * tenth of the setting, up to the setting. Through the encoder library's ak_venc_set_br(handle, kbit/s) (the Anyka
 * SDK's call; its result is logged, a refusal turns the regulation off). UDP clients give no such signal. On unless
 * RTSP_ABR=0 (validated on the camera, test-queue [abr]; the C default since AU-09). */
static int abr_on, abr_cur, abr_base, abr_min, abr_calm;
static unsigned long abr_last_dr;
static void *abr_enc;
static unsigned enc_gen, abr_gen;	/* bumped at every main-encoder (re)open: after strm_reopen calloc may return the same address */
static int night_kbps_now;	/* NIGHT-CEIL: the night ceiling in force (RTSP_NIGHT_KBPS at night, night_enc_sync), 0 = none */

static void abr_tick(unsigned long dropped)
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

/* RTSP_PROFILE=1: kernel (system) CPU time of the main thread per step, added to the STAT line every 5 s as
 * "PROF sys ms: select dqbuf enc_main enc_sub send qbuf other" (getrusage(RUSAGE_THREAD) around each step) */
static int prof_on = -1;
static long prof_ms[10];
static long prof_now(void)
{
	struct rusage r;

	if (getrusage(1 /* RUSAGE_THREAD */, &r)) return 0;
	return r.ru_stime.tv_sec * 1000000L + r.ru_stime.tv_usec;
}
#define PROF(i, stmt) do { if (prof_on) { long _p0 = prof_now(); stmt; prof_ms[i] += prof_now() - _p0; } else { stmt; } } while (0)

static void pool_log(const struct strm *s)
{
	unsigned long (*gf)(void) = (unsigned long (*)(void))dlsym(RTLD_DEFAULT, "akuio_get_free_pmem");
	unsigned long (*gu)(void) = (unsigned long (*)(void))dlsym(RTLD_DEFAULT, "akuio_get_used_pmem");

	LOG("encoder %s %dx%d %s %u kbit/s (channel %u group %u): %s; pool used %lu, free %lu\n", s->name, s->w, s->h,
	    s->pa.codec == 2 ? "H.265" : "H.264", s->pa.kbps, s->pa.size_class, s->pa.group, s->enc ? "open" : "OPEN FAILED",
	    gu ? gu() : 0UL, gf ? gf() : 0UL);
}

/* ---- NIGHT-CEIL (2026-11-25): what the night bit rate follows, measured without anybody reading the camera ----------
 * The .24 sat at the ceiling (~1600 kbit/s: 10 fps night set, VBR quality QP 33, 20000 bytes a picture) for a whole
 * deep night. Checks A (total gain and luma against the bit rate) and B (the same before and after a video restart at
 * the same light) come from nightceil.csv, next to stability.csv / memory.csv: /mnt/sd/logs when a card is mounted
 * read-write (the rule of scripts/memwatch.sh), else /mnt/log (RAM); RTSP_NIGHTCEIL_DIR forces the directory. Rows:
 * - kind=switch NC_SWITCH_S after the start and after each black-and-white change, once the parameter set has been
 *   applied (post_awb_sample re-reads the bases 0.5 s after the change); entered=start: the first mode of this process
 *   (a change in its first NC_SWITCH_S too), entered=switch: a day <-> night change of a running server. The window is
 *   the last STAT interval (5 s), all of it after the change;
 * - kind=sample every NC_SAMPLE_S of one mode (the window starts again at each change): the mean bit rate and the min /
 *   max total gain over the window; entered says how the mode in use was entered;
 * - kind=stop at the end of the process with the window so far (at least NC_STOP_MIN_S): with the switch row of the
 *   next start, the before / after of a video restart (check B).
 * gain = (isp_d_gain x ((a_gain x d_gain) >> 8)) >> 16 (ae_gain, as low light), exp_lines and lumi: the AE read every 2 s
 * (ispx_ae_report, no extra ioctl); nr / sharp / contrast: the DENOISE / SHARPNESS / CONTRAST offsets applied (as in
 * isp_tune.status); nr3d / nr3d_overflow: /sys/module/ak39_vi/parameters; cap_fps: the sensor rate in use; fps_now,
 * budget (bytes a picture), vbr, vbr_qp (the quality QP in use) and kbps_set (the rate in force): the main free
 * encoder's rate control (empty with the vendor encoder); night_qp_add / night_kbps: the night setting in force
 * (night_enc_sync below, 0 = none); main_frames / main_bytes / main_kbps: the main stream encoded
 * in the window (0 while nobody watches or records: the encoder is idle). Rows wait in RAM and are appended at most once
 * an hour, at once after a switch row, and at the stop; the file keeps its last 504 rows in RAM, 2016 on the card
 * (RTSP_NIGHTCEIL_ROWS). Every call is on the 5 s STAT tick, a black-and-white change or the 2 s AE read: nothing per
 * picture. RTSP_NIGHTCEIL_LOG=0 (rtsp.env) turns it off; measurement only, nothing is changed. */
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
static void nc_ae_note(int gain, int lumi, int exp)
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

	if (stat(path, &st) || st.st_size < (off_t)(cap + 26) * 40 || st.st_size > (4 << 20)) return;	/* a row is > 40 bytes */
	if (!(b = malloc((size_t)st.st_size))) return;
	fd = open(path, O_RDONLY);
	if (fd < 0 || read(fd, b, (size_t)st.st_size) != (ssize_t)st.st_size) { if (fd >= 0) close(fd); free(b); return; }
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

/* the rows waiting in RAM go to the file (a directory that cannot be written loses them: RAM stays bounded). The file
 * is trimmed here in RAM (/mnt/log, tmpfs: fast); on the card only at the stop (at_stop), never in the capture loop: a
 * trim reads and rewrites the whole file, a few hundred KB on vfat (review of NIGHT-CEIL); the card file grows by
 * ~20 KB a day between two starts of the server. */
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
static void nc_mark(int change)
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
static void nc_tick(long secs, unsigned long frames, unsigned long bytes)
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
static void nc_stop(void)
{
	if (!nc_enabled() || !nc_started) return;
	if (!nc_due && nc_secs >= NC_STOP_MIN_S) nc_row("stop", nc_secs, nc_frames, nc_bytes);
	nc_flush(1);
}

/* ---- NIGHT-CEIL, the night setting of the main stream (the ceiling is on by default since 3.0.2-rc8: 900 kbit/s) -------
 * rtsp.env, the environment of the process (read at the start and at each black-and-white change; after an edit of the
 * file: controlscripts/rtsp-h26x restart):
 * - RTSP_NIGHT_VBR_QP_ADD=N (0..6, default 0): at night the VBR quality QP is the encoder's day one (RTSP_VBR_QP, 33;
 *   qmin + 2 when that is 0) + N, clamped to qmax (fe_set_vbr_qp); by day the day value again. Free encoder in VBR only
 *   (CBR does not use the quality QP: logged, nothing done).
 * - RTSP_NIGHT_KBPS=N (default 900 when the key is absent or empty, NIGHT_KBPS_DEFAULT; 0 = off; at least 100): at
 *   night the main bit rate is at most N kbit/s (p_set_br); by day the rate without it again. The default follows the
 *   NIGHT-CEIL-AUTO night of 2026-11-26 on IPCAM1 (noise at high gain filled 1600 kbit/s; at 900: mean ~910, no false
 *   motion, the owner accepted the picture; the quiet control camera ran at ~945 by itself).
 *   Precedence: the rate in force is min(base, N); base = ABR's current rate (abr_cur) once ABR follows this encoder,
 *   else the configured rate (-b: ABR off, or an encoder just opened at the setting). ABR keeps regulating abr_cur
 *   between RTSP_ABR_MIN and the setting as before, and abr_tick hands the encoder min(abr_cur, ceiling)
 *   (night_kbps_now): an ABR step down under the ceiling still acts, a step up never passes it. R1: fe_set_fps divides
 *   the rate in force by the capture rate in use, so the budget a picture at the 10 fps night set follows the ceiling
 *   (900 kbit/s: 11250 bytes instead of 20000 at 1600).
 * Applied at the first picture after the change (night_enc_sync: two compares a picture otherwise), and again to a main
 * encoder opened anew (after an idle period, a reopen after failures: it opens at the configured values). A change
 * restarts the encoder motion mean (md_enc_restart: a QP step changes the frame sizes without motion; md_enc_track also
 * follows the new budget). One log line per change. Both keys at 0 (RTSP_NIGHT_KBPS=0 written in rtsp.env): nothing is
 * called, as before 3.0.2-rc8. */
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
static void night_enc_sync(void)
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

/* Smart mode of the free encoder (rtspserver.conf [0] smart, exported as RTSP_SMART; RTSP_SMART_SUB for the sub-stream),
 * [fe-smart]: on a still scene the GOP grows to RTSP_FE_SMART_GOP frames (default 250, at most 300) and the lowest QP
 * is raised by RTSP_FE_SMART_QP (default 4); see fe_set_smart in src/h265enc/freeenc.h. It needs VBR (vbr=1), as on
 * the vendor firmware, and motion detection running (the "still" signal is md_on && !md_motion and no sound event for 8 s).
 * smart=2 (the vendor's variable GOP) has no free equivalent: it is treated as 1. The vendor's ak_venc_set_smart_config
 * path (R11-01) is gone: its mode 1 needed 3.4 MB more pool, mode 2 stopped the encoder, and the library is not loaded. */
static int env_int(const char *k, int def, int lo, int hi)
{
	const char *e = getenv(k);
	int v = e && *e ? atoi_(e) : def;

	return v < lo || v > hi ? def : v;
}

static void smart_setup(struct strm *s)
{
	const char *sub = s == &S[1] ? getenv("RTSP_SMART_SUB") : NULL;
	const char *ks = sub && *sub ? "RTSP_SMART_SUB" : "RTSP_SMART";
	int m = env_int(ks, 0, 0, 2), gl = env_int("RTSP_FE_SMART_GOP", 250, 1, FE_SMART_GOP_MAX);
	/* at most FE_SMART_QP_MAX: with RTSP_MD_ENC=1 a bigger floor makes its release look like motion (false events from +6) */
	int qx = env_int("RTSP_FE_SMART_QP", FE_SMART_QP_EXTRA, 1, 100), ms = env_int("RTSP_FE_SMART_MAXS", FE_SMART_MAXS_DEFAULT, 0, 1000);

	if (qx > FE_SMART_QP_MAX) qx = FE_SMART_QP_MAX;
	ms = ms < 2 ? 2 : ms > 12 ? 12 : ms;	/* a keyframe at least every MAXS seconds (2 to 12, default 10), whatever the frame rate */

	s->smart = 0;
	if (!s->enc || !m) return;
	if (m == 2) LOG("encoder %s: smart=2 (variable GOP of the vendor library) has no free equivalent: treated as smart=1\n", s->name);
	if (!free_enc) { LOG("encoder %s: smart mode needs the free encoder: not set\n", s->name); return; }
	if (!s->pa.rc_vbr) { LOG("encoder %s: smart mode needs VBR (vbr=1): not set\n", s->name); return; }
	s->smart = fe_set_smart(s->enc, 1, gl, qx, ms);
	LOG("encoder %s: smart mode on: GOP %d to %d frames and keyframes %d QP below the P pictures on a still scene\n", s->name, s->pa.gop,
	    ((struct fe_enc *)s->enc)->gop_long, ((struct fe_enc *)s->enc)->idr_extra);
}

/* ---- T1-QP-SKIP: per-CTB static skip / +QP map (RTSP_QP_SKIP=1 default = night only; 0 = off, 2 = day+night) ---- */
#define QPSKIP_MAX_CTB 2040
#define QPSKIP_HOLD_FR 15
static int qp_skip_mode = 1, qp_skip_thr = 12;
static uint8_t qp_skip_val = FE_QPMAP_SKIP;

static void qp_skip_cfg_init(void)
{
	const char *m = getenv("RTSP_QP_SKIP"), *d = getenv("RTSP_QP_SKIP_DELTA"), *t = getenv("RTSP_QP_SKIP_THR");
	int mv = m && *m ? atoi_(m) : 1, dv = d && *d ? atoi_(d) : 0, tv = t && *t ? atoi_(t) : 12;

	qp_skip_mode = mv < 0 ? 0 : mv > 2 ? 2 : mv;
	qp_skip_val = (dv >= 1 && dv <= 15) ? (uint8_t)dv : FE_QPMAP_SKIP;
	qp_skip_thr = tv < 4 ? 4 : tv > 60 ? 60 : tv;
	if (qp_skip_mode > 0)
		LOG("qp_skip: enabled (mode %d, val 0x%02x, thr %d)\n", qp_skip_mode, qp_skip_val, qp_skip_thr);
}

static void qp_skip_update(struct fe_enc *fe, const unsigned char *y, int w, int h, int want_on)
{
	static uint8_t qp_prev[QPSKIP_MAX_CTB], qp_hold[QPSKIP_MAX_CTB], qp_act[QPSKIP_MAX_CTB];
	static int qp_have;
	static void *qp_enc;
	int cols, rows, n, cy, cx, idx = 0, chg = 0;

	if (!want_on || !fe || !fe->hevc || !y || w <= 0 || h <= 0) {
		if (fe) fe_set_qpmap(fe, 0);
		qp_have = 0;
		return;
	}
	cols = (w + 31) / 32; rows = (h + 31) / 32; n = cols * rows;
	if (n <= 0 || n > QPSKIP_MAX_CTB) {
		fe_set_qpmap(fe, 0);
		qp_have = 0;
		return;
	}
	if (!qp_have || qp_enc != fe || fe_next_idr(fe)) {
		for (cy = 0; cy < rows; cy++) {
			int y0 = cy * 32 + 8, y1 = cy * 32 + 24;
			if (y0 >= h) y0 = h - 1;
			if (y1 >= h) y1 = h - 1;
			for (cx = 0; cx < cols; cx++, idx++) {
				int x0 = cx * 32 + 8;
				if (x0 + 3 < w && ((uintptr_t)(y + y0 * w + x0) & 3) == 0 && ((uintptr_t)(y + y1 * w + x0) & 3) == 0) {
					/* AU-25: two 32-bit aligned reads instead of four byte reads on uncached capture memory */
					uint32_t w0 = *(const uint32_t *)(y + y0 * w + x0);
					uint32_t w1 = *(const uint32_t *)(y + y1 * w + x0);
					qp_prev[idx] = (uint8_t)(((w0 & 0xff) + ((w0 >> 16) & 0xff) + (w1 & 0xff) + ((w1 >> 16) & 0xff)) >> 2);
				} else {
					int x1 = cx * 32 + 24;
					if (x0 >= w) x0 = w - 1;
					if (x1 >= w) x1 = w - 1;
					qp_prev[idx] = (uint8_t)(((unsigned)y[y0 * w + x0] + y[y0 * w + x1] + y[y1 * w + x0] + y[y1 * w + x1]) >> 2);
				}
				qp_hold[idx] = 0;
			}
		}
		fe_set_qpmap(fe, 0);
		qp_have = 1; qp_enc = fe;
		return;
	}
	for (cy = 0; cy < rows; cy++) {
		int y0 = cy * 32 + 8, y1 = cy * 32 + 24;
		if (y0 >= h) y0 = h - 1;
		if (y1 >= h) y1 = h - 1;
		for (cx = 0; cx < cols; cx++, idx++) {
			int x0 = cx * 32 + 8;
			uint8_t avg;
			int d;
			if (x0 + 3 < w && ((uintptr_t)(y + y0 * w + x0) & 3) == 0 && ((uintptr_t)(y + y1 * w + x0) & 3) == 0) {
				uint32_t w0 = *(const uint32_t *)(y + y0 * w + x0);
				uint32_t w1 = *(const uint32_t *)(y + y1 * w + x0);
				avg = (uint8_t)(((w0 & 0xff) + ((w0 >> 16) & 0xff) + (w1 & 0xff) + ((w1 >> 16) & 0xff)) >> 2);
			} else {
				int x1 = cx * 32 + 24;
				if (x0 >= w) x0 = w - 1;
				if (x1 >= w) x1 = w - 1;
				avg = (uint8_t)(((unsigned)y[y0 * w + x0] + y[y0 * w + x1] + y[y1 * w + x0] + y[y1 * w + x1]) >> 2);
			}
			d = (int)avg - (int)qp_prev[idx]; if (d < 0) d = -d;
			qp_prev[idx] = avg;
			if (d > qp_skip_thr) {
				int dy, dx;
				chg++;
				for (dy = -1; dy <= 1; dy++) {
					int ny = cy + dy;
					if (ny < 0 || ny >= rows) continue;
					for (dx = -1; dx <= 1; dx++) {
						int nx = cx + dx;
						if (nx >= 0 && nx < cols) qp_hold[ny * cols + nx] = QPSKIP_HOLD_FR;
					}
				}
			}
		}
	}
	if (chg * 100 > n * 35) memset(qp_hold, QPSKIP_HOLD_FR, (size_t)n);
	for (idx = 0; idx < n; idx++) {
		qp_act[idx] = qp_hold[idx] > 0 ? 1 : 0;
		if (qp_hold[idx] > 0) qp_hold[idx]--;
	}
	fe_set_qpmap(fe, 1);
	fe_qpmap_fill(fe, qp_act, cols, rows, qp_skip_val, 0);
}

static int strm_reopen(struct strm *s)
{
	if (s->enc) p_close(s->enc);
	s->enc = p_open(&s->pa);
	if (s == &S[0]) enc_gen++;	/* R1: md_enc_track compares the new encoder's budget with the last one */
	smart_setup(s);
	s->nsent = 0; s->fails = 0;
	if (!s->enc) pool_log(s);
	return s->enc != NULL;
}

/* the sub-stream stops for good (open failed, no frames): its clients are closed, they reconnect to the main one */
static void sub_off(const char *why)
{
	struct strm *s = &S[1];

	if (!s->on) return;
	ct_cur[CT_SUB_OFF]++;
	LOG("sub-stream off (%s): the sub-stream paths serve the main stream from now on\n", why);
	if (s->enc) p_close(s->enc);
	s->enc = NULL; s->on = 0; s->active = 0;
	cache_reset(s);
	cl_lock();
	for (int i = 0; i < MAXCLI; i++) if (cl[i].fd >= 0 && cl[i].si == 1) cli_end(&cl[i], "stream stopped (sub-stream off: %s)", why);
	cl_unlock();
}

static void sub_start(int want)
{
	struct strm *s = &S[1];

	if (!want) { LOG("sub-stream off (-s 0): every path serves the main stream\n"); return; }
	s->enc = p_open(&s->pa);
	pool_log(s);
	if (!s->enc) { LOG("sub-stream: the encoder did not open; the sub-stream paths serve the main stream\n"); return; }
	smart_setup(s);
	s->on = 1; s->active = 1; s->nsent = 0; s->fails = 0;
}

/* ---- settings read while running (every 2 s: a stat() per file) ---- */
static void cfg_reload(double tn)
{
	static const char *fn[7] = { CONF "boot.conf", CONF "isp_tune.conf", CONF "rtspserver.conf",
				     CONF "sound_detection.conf", CONF "motion_zones.conf", CONF "frigate_live.conf", CONF "motion.conf" };
	static time_t mt[7];
	static off_t sz[7];
	static double chk = -10;
	struct stat sb;
	int i, ch[7], pic = 0;

	if (tn - chk < 2.0) return;
	chk = tn;
	for (i = 0; i < 7; i++) {
		time_t m = 0;
		off_t z = 0;

		if (!stat(fn[i], &sb)) { m = sb.st_mtime; z = sb.st_size; }
		ch[i] = m != mt[i] || z != sz[i];
		mt[i] = m; sz[i] = z;
	}
	{ int a = access(CONF "awb.off", F_OK) ? 1 : 0; if (a != p_awb) { p_awb = a; if (!a) { p_du = p_dv = 0; if (awb_hw == 1) { ex_r = ex_b = 256; awb_hw_set(); } } pic = 1; } }
	if (pic || ch[0] || ch[1] || ch[2]) post_apply();
	if (ch[0]) {
		char v[16];

		talk_cfg = !(cfg_get(CONF "boot.conf", "", "RTSP_LITE_TALK", v, sizeof v) &&
			     (v[0] == '0' || !strcmp(v, "no") || !strcmp(v, "off") || !strcmp(v, "false")));
	}
	if (ch[0]) {
		int f = cfg_num(CONF "boot.conf", "IDLE_FPS", 0), a = cfg_num(CONF "boot.conf", "IDLE_AFTER", 10), w = IDLE_STILL;
		static const char *const wn[] = { "while nothing moves, needs motion detection", "while nobody watches", "in night mode" };
		char v[16];

		if (f < 0 || f > 24) f = 0;
		if (a < 1 || a > 3600) a = 10;
		if (cfg_get(CONF "boot.conf", "", "IDLE_WHEN", v, sizeof v))
			w = !strcmp(v, "unwatched") ? IDLE_UNWATCHED : !strcmp(v, "night") ? IDLE_NIGHT : IDLE_STILL;
		if (f != idle_fps || a != idle_after || w != idle_when)
			LOG("idle frame rate: %s%s (IDLE_FPS=%d IDLE_AFTER=%d)\n", f ? "on, " : "off", f ? wn[w] : "", f, a);
		idle_fps = f; idle_after = a; idle_when = w;
	}
	if (ch[0] || ch[5]) rec_reload();
	if (ch[3]) snd_reload();
	md_reload(ch[2], ch[4]);
	if (ch[6]) {	/* P36-03: the false-positive filter + named zones + directional tripwire (motion.conf, all off by default) */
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
}

#ifdef TC100_HOST_TEST
/* make test_rtsp: video for the RTSP clients without an encoder. TC100_RTP_TEST=<frames>[,idr_bytes,p_bytes,fps,gop] sends that
 * many access units of stream 0 (AUD + SEI + slice, filler bytes derived from the frame number, timestamp frame * 6000, an
 * IDR every gop frames) through cache_add / bcast like the capture loop does, starting at the first IDR after a client plays.
 * With TC100_RTP_TEST_REPEAT=1 the sequence goes on after the last frame (a late joiner test). The slice starts with the
 * frame number (two bytes, 0x11 + n / 100 and 0x11 + n % 100) so that a client can tell which frame it got.
 * TC100_RTP_TEST_PS=1: each IDR carries the stream's SPS and PPS after the AUD, as the free encoder makes it (AU-26 d). */
static void rtp_test_feed(void)
{
	static int nfr = -1, idr_b = 20000, p_b = 3000, fps = 15, gop = 15, next, playing_seen, repeat, inps;
	static struct timespec t0;
	struct timespec tn;
	int playing = 0;

	if (nfr < 0) {
		const char *e = getenv("TC100_RTP_TEST");

		nfr = 0;
		if (e && *e) {
			int *v[5] = { &nfr, &idr_b, &p_b, &fps, &gop };

			for (int k = 0; k < 5 && e; k++) {
				*v[k] = num(e);
				e = strchr(e, ',');
				if (e) e++;
			}
			if (fps < 1) fps = 15;
			if (gop < 1) gop = 15;
		}
		repeat = getenv("TC100_RTP_TEST_REPEAT") != NULL;
		inps = getenv("TC100_RTP_TEST_PS") != NULL;
	}
	if (!nfr) return;
	for (int i = 0; i < MAXCLI; i++) if (cl[i].fd >= 0 && cl[i].playing && !cl[i].si) playing = 1;
	clock_gettime(CLOCK_MONOTONIC, &tn);
	if (!playing) { if (!repeat) { playing_seen = 0; next = 0; } return; }
	if (!playing_seen) { playing_seen = 1; t0 = tn; }
	while (next < nfr || repeat) {
		long due = (tn.tv_sec - t0.tv_sec) * 1000000L + (tn.tv_nsec - t0.tv_nsec) / 1000;
		struct strm *s = &S[0];
		int idr = next % gop == 0, size = idr ? idr_b : p_b, n = 0, i;
		unsigned char *f;
		unsigned seed = (unsigned)next * 2654435761u + 1;
		uint32_t ts = (uint32_t)next * 6000;

		if ((long)next * 1000000L / fps > due) break;
		f = malloc(size + 64 + 2 * sizeof s->sps);
		if (!f) break;
		f[n++] = 0; f[n++] = 0; f[n++] = 1; f[n++] = 0x09; f[n++] = 0xf0;
		if (idr && inps) {
			f[n++] = 0; f[n++] = 0; f[n++] = 0; f[n++] = 1; memcpy(f + n, s->sps, s->sps_len); n += s->sps_len;
			f[n++] = 0; f[n++] = 0; f[n++] = 0; f[n++] = 1; memcpy(f + n, s->pps, s->pps_len); n += s->pps_len;
		}
		f[n++] = 0; f[n++] = 0; f[n++] = 1; f[n++] = 0x06; f[n++] = 0x05; f[n++] = 0x20;
		f[n++] = 0; f[n++] = 0; f[n++] = 0; f[n++] = 1; f[n++] = idr ? 0x65 : 0x41;
		f[n++] = (unsigned char)(0x11 + (next / 100) % 100); f[n++] = (unsigned char)(0x11 + next % 100);
		for (i = 0; i < size; i++) { seed = seed * 1103515245u + 12345u; f[n++] = (unsigned char)(0x11 + (seed >> 16) % 0xe0); }
		{
			int kept = cache_add(s, f, n, ts, idr, f);

			emit_frame(0, f, n, ts, idr, NULL);
			if (!kept) free(f);
		}
		next++;
	}
}
#endif

int main(int argc, char **argv)
{
	const char *akuio = "/mnt/sd/tc100test/libakuio.so", *dev = "/dev/video0", *dir = "/mnt/lib";	/* vendor libraries: /mnt/lib in SD and in flash mode (was /mnt/sd/lib: no video without a card) */
	const char *pwfile = NULL;
	int o, kbps = 2000, fps = 15, qmin = 25, qmax = 48, port = 554, hevc = 0, sub_on = 1, sub_hevc = 0, sub_kbps = 400, gop_main = 0, gop_sub = 0;
	const char *logfile = getenv("RTSP_LOGFILE"), *lm = getenv("RTSP_LOGMAX");	/* log rotation: the STAT tick trims the file fd 2 appends to */
	long logmax = lm && *lm ? num(lm) : 262144;

	dbg_on = getenv("RTSP_DEBUG") != NULL;
	{ const char *ab = getenv("RTSP_ABR"); abr_on = !(ab && ab[0] == '0'); }
	if (getenv("TC100_PRIV_FILE")) priv_path = getenv("TC100_PRIV_FILE");
	{	/* motion from the encoder's frame sizes (item 19) */
		const char *me = getenv("RTSP_MD_ENC"), *vb = getenv("RTSP_VBR");

		md_enc_on = !(me && me[0] == '0');
		if (md_enc_on) LOG("motion from the encoder frame sizes: on%s\n", vb && vb[0] == '1' ? "" : " (the bit rate is constant: it will see little, VBR is needed)");
	}
	{	/* microphone: direct ALSA capture and processing (item 11) */
		const char *ad = getenv("RTSP_ALSA_DIRECT"), *dv = getenv("TC100_ALSA_DEV");
		const char *h = getenv("RTSP_AUDIO_HPF"), *a = getenv("RTSP_AUDIO_AGC"), *d = getenv("RTSP_AUDIO_DUCK");

		aud_direct_cfg = !(ad && ad[0] == '0');
		{	/* echo cancellation of the two-way audio (RTSP_AUDIO_AEC=1; _TAPS 32..512, _RATIO speaker/microphone clock as
			 * "625/624" or ppm, _DELAY ms from the speaker queue to the microphone) */
			const char *ae = getenv("RTSP_AUDIO_AEC"), *at = getenv("RTSP_AUDIO_AEC_TAPS"), *ar = getenv("RTSP_AUDIO_AEC_RATIO");
			const char *ad0 = getenv("RTSP_AUDIO_AEC_DELAY");

			if (ae && ae[0] == '1') {
				if (!aud_direct_cfg) LOG("audio: RTSP_AUDIO_AEC needs RTSP_ALSA_DIRECT=1: echo cancellation off\n");
				else if (!(aud_aec = aec_new(at && *at ? (int)num(at) : AEC_TAPS_DEFAULT))) LOG("audio: echo cancellation: out of memory\n");
				else {
					aec_set_d0(aud_aec, ad0 && *ad0 ? (int)num(ad0) * 8 : 160);
					if (ar && *ar && aec_set_ratio(aud_aec, ar)) LOG("audio: RTSP_AUDIO_AEC_RATIO %s: not understood, 1.0\n", ar);
					LOG("audio: echo cancellation on (clock ratio %s, delay %s ms)\n", ar && *ar ? ar : "1", ad0 && *ad0 ? ad0 : "20");
				}
			}
		}
		if (dv && *dv) aud_dev = dv;
		adsp_init(&aud_dsp, !(h && h[0] == '0'), !(a && a[0] == '0'), !(d && d[0] == '0'));
		if (adsp_on(&aud_dsp))
			LOG("audio: processing: high-pass %s, gate and level %s, muted while the speaker plays %s\n",
			    aud_dsp.hpf ? "on" : "off", aud_dsp.agc ? "on" : "off", aud_dsp.duck ? "on" : "off");
	}
	{	/* main picture size (item 8 of the implementer list): 720p only where the kernel scales the main channel */
		const char *ew = getenv("RTSP_WIDTH"), *eh = getenv("RTSP_HEIGHT");
		const char *kp = getenv("TC100_VI_SCALE_PARAM") ? getenv("TC100_VI_SCALE_PARAM") : "/sys/module/ak39_vi/parameters/main_scale";

		if (ew && eh && num(ew) == 1280 && num(eh) == 720) {
			if (!access(kp, F_OK)) { W = 1280; H = 720; }
			else LOG("RTSP_WIDTH 1280: this kernel crops instead of scaling (no ak39_vi.main_scale), 1920x1080 kept\n");
		} else if (ew && *ew && num(ew) != 1920)
			LOG("RTSP_WIDTH %s: only 1920x1080 or 1280x720, 1920x1080 kept\n", ew);
	}
	/* removed 2026-11-24 (audit, section 5), ignored when still set in rtsp.env: RTSP_FRAMECOPY, RTSP_UDPMMSG,
	 * RTSP_PACING_US, RTSP_SNDBUF, RTSP_LIVE_DIRECT, RTSP_ZEROCOPY, RTSP_POOLPAD */
	{ const char *qt = getenv("RTSP_QTRIM"), *qb = getenv("RTSP_QBURST"), *sgv = getenv("RTSP_UDPSG");
	  qtrim_on = !(qt && qt[0] == '0'); qburst_on = !(qb && qb[0] == '0'); sg_on = sgv && sgv[0] == '1'; }

	for (o = 1; o + 1 < argc; o += 2) {
		const char *a = argv[o], *v = argv[o + 1];

		if (!strcmp(a, "-p")) port = num(v);
		else if (!strcmp(a, "-c")) hevc = !strcmp(v, "h265");
		else if (!strcmp(a, "-b")) kbps = num(v);
		else if (!strcmp(a, "-f")) fps = num(v);
		else if (!strcmp(a, "-q")) qmin = num(v);
		else if (!strcmp(a, "-Q")) qmax = num(v);
		else if (!strcmp(a, "-g")) gop_main = num(v);	/* keyframe interval in frames, main stream (default 2 s) */
		else if (!strcmp(a, "-G")) gop_sub = num(v);	/* same, sub stream (default: as -g) */
		else if (!strcmp(a, "-d")) dev = v;
		else if (!strcmp(a, "-u")) snprintf(au_user, sizeof au_user, "%s", v);
		else if (!strcmp(a, "-w")) pwfile = v;
		else if (!strcmp(a, "-L")) dir = v;
		else if (!strcmp(a, "-A")) akuio = v;
		else if (!strcmp(a, "-a")) audio_on = num(v) != 0;
		else if (!strcmp(a, "-s")) sub_on = num(v) != 0;
		else if (!strcmp(a, "-C")) sub_hevc = !strcmp(v, "h265");
		else if (!strcmp(a, "-B")) sub_kbps = num(v);
		else if (!strcmp(a, "-R")) rec_dir = v;
		else if (!strcmp(a, "-S")) snd_file = v;
		else {
			LOG("usage: tc100_rtsp [-p PORT] [-b KBPS] [-f FPS] [-c h264|h265] [-q QMIN] [-Q QMAX] [-g GOP] [-G SUBGOP] [-d DEV] [-L LIBDIR]\n");
			LOG("                  [-A libakuio.so] [-u USER] [-w PASSWORD_FILE] [-a 0|1 audio]\n");
			LOG("                  [-s 0|1 sub-stream] [-C h264|h265 sub codec] [-B KBPS sub bit rate]\n");
			LOG("                  [-R RECORD_DIR (/mnt/DCIM)] [-S SOUND_LEVEL_FILE (/var/run/sound_level)]\n");
			return 2;
		}
	}
	if (fps < 1) fps = 1;
	if (sub_kbps < 32) sub_kbps = 32;
	{	/* automatic bit rate bounds (RTSP_ABR, item 18) */
		const char *mn = getenv("RTSP_ABR_MIN");

		abr_base = kbps;
		abr_min = mn && *mn ? num(mn) : kbps / 4;
		if (abr_min < 200) abr_min = 200;
		if (abr_min > kbps) abr_min = kbps;
		if (abr_on) LOG("ABR: on, main bit rate between %d and %d kbit/s\n", abr_min, kbps);
	}
	{	/* client queue limit */
		const char *qm = getenv("RTSP_QMAX");
		long kb = qm && *qm ? num(qm) : 0;

		if (kb >= 64 && kb <= 2048) q_cap = (int)kb * 1024;
		else {
			long floor = (long)kbps * 187;	/* 1.5 s of the main bit rate */

			q_cap = floor > QMAX_DEF ? (floor > 768 * 1024 ? 768 * 1024 : (int)floor) : QMAX_DEF;
		}
	}
	if (pwfile) {	/* first line of the file is the password; an empty or missing file leaves the stream open */
		FILE *pf = fopen(pwfile, "r");

		if (pf) {
			if (fgets(au_pass, sizeof au_pass, pf)) {
				au_pass[strcspn(au_pass, "\r\n")] = 0;
				au_on = au_pass[0] != 0;
			}
			fclose(pf);
		}
	}
	signal(SIGINT, on_sig); signal(SIGTERM, on_sig); signal(SIGPIPE, SIG_IGN);
	lis_init();
	live_init();
	talk_init();

#ifndef TC100_HOST_TEST
	if (access("/etc/jffs2/venc.cfg", F_OK)) {
		FILE *f;

		(void)!mkdir("/etc/jffs2", 0755);
		f = fopen("/etc/jffs2/venc.cfg", "w");
		if (f) fclose(f);
	}
	{
		int builtin_akuio = dlsym(RTLD_DEFAULT, "akuio_pmem_init") != NULL;
		const char *e = getenv("RTSP_FREE_ENC");

		if (!builtin_akuio && !dlopen(akuio, RTLD_LAZY | RTLD_GLOBAL)) { LOG("dlopen %s: %s\n", akuio, dlerror()); return 2; }
		/* RTSP_FREE_ENC=1 (or default in the musl build where libakuio is linked in): our encoders, no vendor libraries */
		if ((e && e[0] == '1') || (builtin_akuio && (!e || e[0] != '0'))) {
			int res_ok = (W == 1920 && H == 1080) || (W == 1280 && H == 720);

			/* the musl build has no vendor library to fall back on: an H.265 sub-stream (not coded by freeenc.h)
			 * becomes H.264 rather than no video */
			if (builtin_akuio && sub_on && sub_hevc) { LOG("free encoder: the sub-stream is H.264 (H.265 is not coded at 640x360)\n"); sub_hevc = 0; }
			if (!res_ok || (sub_on && sub_hevc))
				LOG("free encoder: not used (it codes 1920x1080 or 1280x720 H.265/H.264 and an H.264 sub-stream; asked: %dx%d %s, sub %s): the vendor library\n",
				    W, H, hevc ? "h265" : "h264", !sub_on ? "off" : sub_hevc ? "h265" : "h264");
			else {
				p_alloc = dlsym(RTLD_DEFAULT, "akuio_alloc_pmem");
				p_pinit = dlsym(RTLD_DEFAULT, "akuio_pmem_init");
				if (!p_alloc || !p_pinit || p_pinit()) { LOG("free encoder: libakuio has no pool\n"); return 2; }
				if (fe_setup()) { LOG("free encoder: no encoder registers / libakuio calls\n"); return 2; }
				free_enc = 1;
				LOG("encoder: the free encoder (src/h265enc/freeenc.h), no vendor library\n");
			}
		}
	}
	if (!free_enc) {
	ld(dir, "libplat_common.so", 0);
	ld(dir, "libplat_thread.so", 1);
	ld(dir, "libplat_drv.so", 0);
	ld(dir, "libplat_ipcsrv.so", 0);
	ld(dir, "libplat_venc_cb.so", 1);
	ld(dir, "libakv_encode.so", 1);
	{
		void *m = ld_venc(dir);

		p_open = dlsym(m, "ak_venc_open");
		p_send = dlsym(m, "ak_venc_send_frame");
		p_release = dlsym(m, "ak_venc_release_stream");
		p_close = dlsym(m, "ak_venc_close");
		p_set_br = dlsym(m, "ak_venc_set_br");
		p_alloc = dlsym(RTLD_DEFAULT, "akuio_alloc_pmem");
		p_pinit = dlsym(RTLD_DEFAULT, "akuio_pmem_init");
		if (!p_open || !p_send || !p_release || !p_close || !p_alloc) { LOG("missing encoder symbols\n"); return 2; }
		{	/* P-08 / R9-04: which optional calls this camera's encoder library has (looked up, never called): the smart
			 * mode (long GOP on a still scene) is not used until its call and structure are known */
			static const char *const opt[] = { "ak_venc_set_smart_config", "ak_venc_get_smart_config", "ak_venc_set_rc",
				"ak_venc_set_br", "ak_venc_set_fps", "ak_venc_set_gop_len", "ak_venc_set_iframe", "ak_venc_request_idr",
				"ak_venc_set_profile", "ak_venc_set_roi" };
			char b[320];
			int n = 0;

			b[0] = 0;
			for (unsigned i = 0; i < sizeof opt / sizeof *opt; i++)
				if (dlsym(m, opt[i]) && n + 40 < (int)sizeof b) n += snprintf(b + n, sizeof b - n, " %s", opt[i]);
			LOG("encoder library: optional calls:%s\n", n ? b : " none of the known names");
		}
	}
	if (p_pinit && p_pinit()) { LOG("akuio_pmem_init failed\n"); return 2; }
	}	/* !free_enc */
#endif

	/* the ISP makes the 640x360 sub picture itself when the kernel has ak39_vi.sub_channel=1 (the capture buffers
	 * are then big enough for it, right after the main frame): it is copied instead of being sampled from the main
	 * picture by the CPU (about 60 % less CPU for the sub picture). RTSP_HWSUB=0 keeps the CPU sampling. */
	int hwsub = 0; unsigned vblen = ~0u;
	int dm = 0;	/* dm: RTSP_DIRECT, the encoder reads the capture buffers */
#ifdef TC100_HOST_TEST	/* make test_rtsp: no camera, no encoder: the network, audio and settings code on the build host */
	int fd;
	{ int pp[2]; if (pipe(pp)) return 1; fd = pp[0]; }	/* never readable */
	void *vb[4] = { NULL };
	unsigned int flen = W * H * 3 / 2, slen = SW * SH * 3 / 2;
	unsigned char *pf = NULL, *psub = NULL;
	double t_luma = 0, t_str = 0, t_snap = 0;
#else
	/* capture */
	int fd = open(dev, O_RDWR | O_NONBLOCK);
	if (fd < 0) { LOG("%s: %s\n", dev, strerror(errno)); return 1; }
	struct v4l2_format fmt;
	memset(&fmt, 0, sizeof fmt);
	fmt.type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
	fmt.fmt.pix.width = W; fmt.fmt.pix.height = H;
	fmt.fmt.pix.pixelformat = V4L2_PIX_FMT_NV12; fmt.fmt.pix.field = V4L2_FIELD_NONE;
	ioctl(fd, VIDIOC_S_FMT, &fmt);
	struct v4l2_requestbuffers rq;
	void *vb[4];
	/* encoder pool: a copy of the pictures (main, then the 640x360 sub picture right after it) only when the encoder
	 * cannot read the capture buffers themselves (allocated below, once the capture mode is known), the JPEG buffer,
	 * then the encoders' own buffers. Direct capture with the ISP sub channel needs no copy: 3.4 MB of the pool
	 * stay free (pool_log shows it). */
	unsigned int flen = W * H * 3 / 2, slen = SW * SH * 3 / 2, ftot = flen + slen;
	unsigned char *pf = NULL, *psub = NULL;	/* psub: the sub picture the encoder reads when it is not in a capture buffer */
	{
		memset(&rq, 0, sizeof rq);
		rq.count = 2; rq.type = V4L2_BUF_TYPE_VIDEO_CAPTURE; rq.memory = V4L2_MEMORY_MMAP;
		/* RTSP_CACHED=1: cached capture buffers (kernel patch 0012), invalidated by the kernel at each frame: the CPU
		 * reads them in cache lines instead of one bus access per read (copy, sub picture, statistics) */
		/* Cached buffers help when the CPU reads the whole picture (copy mode). With direct capture the CPU reads
		 * almost nothing of it and the kernel's cache invalidation of 3.4 MB per frame (line by line) costs far more:
		 * measured on a TC100, system time 50 % -> 19 %. Default: cached only when direct capture is off. */
		/* Live image tuning (ISP_TUNE=1 with brightness, contrast, saturation or hue set) is a table over every byte
		 * of the picture, in place with direct capture: on uncached memory that pass costs more than the cache
		 * invalidation (a TC100 with tuning on went to 95 % CPU), so those cameras keep cached buffers. */
		const char *ce = getenv("RTSP_CACHED"), *de = getenv("RTSP_DIRECT");
		post_apply();
		int tables = p_tune && (p_bri || p_con || p_sat || hue_cfg) && getenv("RTSP_ISPTUNE") && getenv("RTSP_ISPTUNE")[0] == '0';
		int cached = ce && ce[0] ? ce[0] == '1' : ((de && de[0] == '0') || tables);

		if (tables && !(ce && ce[0])) LOG("capture buffers: cached (live image tuning on: tables over the picture)\n");

		if (cached) rq.flags = V4L2_MEMORY_FLAG_NON_COHERENT;
		if (reqbufs_retry(fd, &rq) < 0) { LOG("REQBUFS: %s\n", strerror(errno)); return 1; }
		/* Reset the encoder core only after owning the capture device, so a second instance failing REQBUFS does not disrupt the running one. */
		if (free_enc) fe_hw_init(&fe_env);
		if (cached)
			LOG("capture buffers: %s\n", (rq.capabilities & V4L2_BUF_CAP_SUPPORTS_MMAP_CACHE_HINTS) && (rq.flags & V4L2_MEMORY_FLAG_NON_COHERENT)
				? "cached" : "uncached (the kernel has no cache hints for this queue)");
		qb_s.nbuf = rq.count < 4 ? rq.count : 4;
		for (unsigned i = 0; i < rq.count && i < 4; i++) {
			struct v4l2_buffer b;

			memset(&b, 0, sizeof b);
			b.type = V4L2_BUF_TYPE_VIDEO_CAPTURE; b.memory = V4L2_MEMORY_MMAP; b.index = i;
			if (ioctl(fd, VIDIOC_QUERYBUF, &b) < 0) { LOG("QUERYBUF: %s\n", strerror(errno)); return 1; }
			vb[i] = mmap(NULL, b.length, PROT_READ | PROT_WRITE, MAP_SHARED, fd, b.m.offset);
			if (b.length < vblen) vblen = b.length;
			if (vb[i] == MAP_FAILED) { LOG("mmap: %s\n", strerror(errno)); return 1; }
			qbuf_ret(&qb_s, fd, &b, "init");
		}
	}
	{
		const char *e = getenv("RTSP_HWSUB");

		hwsub = !(e && e[0] == '0') && vblen != ~0u && vblen >= flen + slen;
		LOG("sub picture: %s\n", hwsub ? "from the ISP sub channel" : e && e[0] == '0' ? "made by the CPU (RTSP_HWSUB=0)" :
		    "made by the CPU (no ISP sub channel: kernel without ak39_vi.sub_channel=1)");
	}
	if (!(getenv("RTSP_DIRECT") && getenv("RTSP_DIRECT")[0] == '0')) dm = direct_setup(fd, vb, rq.count < 4 ? rq.count : 4, vblen);
	/* (HW-01's guard at the start of the encoder pool, RTSP_POOLPAD, was removed on 2026-11-24, audit: off with any
	 * pool under 12 MiB, the 9600K default included, and HW-01b never reproduced the failure without it.) */
	if (dm && hwsub) LOG("encoder pool: no picture copy (direct capture and the ISP sub channel)\n");
	else if (dm) { if (!(psub = (unsigned char *)p_alloc(slen))) { LOG("no DMA memory for the sub picture\n"); return 1; } }
	else {
		if (!(pf = (unsigned char *)p_alloc(ftot))) { LOG("no DMA memory for the frame\n"); return 1; }
		psub = pf + flen;
	}
	enum v4l2_buf_type bt = V4L2_BUF_TYPE_VIDEO_CAPTURE;
	if (ioctl(fd, VIDIOC_STREAMON, &bt) < 0) { LOG("STREAMON: %s\n", strerror(errno)); return 1; }
	sensor_fps_want = stream_fps = fps;	/* applied at the first white balance sample, once frames come */

	double t_luma = 0, t_str = 0, t_snap = 0;
	if (!getenv("NO_JPEG")) jpeg_ok = jpeg_init() == 0;
	LOG("web pictures: hardware JPEG %s\n", jpeg_ok ? "on" : "off");
#endif

	for (int k = 0; k < 2; k++) {
		struct strm *s = &S[k];
		struct venc_param *pa = &s->pa;

		s->name = k ? "sub" : "main";
		s->hevc = k ? sub_hevc : hevc;
		s->w = k ? SW : W; s->h = k ? SH : H;
		s->cache_max = k ? CACHE_MAX_SUB : CACHE_MAX;
		s->ssrc = SSRC + 2 * k;
		cache_reset(s);
		memset(pa, 0, sizeof *pa);
		pa->width = s->w; pa->height = s->h; pa->qpmin = qmin; pa->qpmax = qmax;
		pa->fps = fps; pa->gop = (k && gop_sub > 0 ? gop_sub : gop_main > 0 ? gop_main : fps * 2); pa->kbps = k ? sub_kbps : kbps;
		{	/* RTSP_VBR=1: variable bit rate for the main stream, the bit rate is then the ceiling; RTSP_VBR_SUB for the sub-stream (default: RTSP_VBR) */
			const char *vb = getenv("RTSP_VBR"), *vs = getenv("RTSP_VBR_SUB");
			int vm = vb && vb[0] == '1';

			pa->rc_vbr = k ? (vs && *vs ? vs[0] == '1' : vm) : vm;
		}
		if (s->hevc) { pa->codec = 2; pa->profile = 3; }
		if (k) {
			const char *e;

			pa->size_class = (e = getenv("RTSP_SUB_CHN")) && *e ? (unsigned)num(e) : 1;
			pa->group = (e = getenv("RTSP_SUB_GROUP")) && *e ? (unsigned)num(e) : 2;
		}
	}
#ifdef TC100_HOST_TEST
	int prime = 0;
	{	/* parameter sets of a 640x360 baseline stream, so that DESCRIBE answers */
		static const unsigned char ps[] = { 0, 0, 0, 1, 0x67, 0x42, 0xc0, 0x1e, 0xda, 0x05, 0xa1, 0xe8, 0x80,
						    0, 0, 0, 1, 0x68, 0xce, 0x3c, 0x80 };

		S[0].on = S[0].active = 1;
		learn_params(&S[0], ps, sizeof ps);
	}
#else
	/* H.265 as the very first use of the encoder after power-up corrupts kernel memory (seen on 6.6: oops within
	 * seconds, repeatable); after one H.264 session it is stable. So an H.265 server first runs one H.264 frame. */
	int prime = (S[0].hevc || (sub_on && S[1].hevc)) && !getenv("NO_PRIME");
	struct venc_param p0 = S[0].pa;

	if (prime) { p0.codec = 0; p0.profile = free_enc ? 99 : 0; }
	S[0].enc = p_open(prime ? &p0 : &S[0].pa);
	if (!prime) pool_log(&S[0]);
	if (!S[0].enc) { LOG("ak_venc_open failed\n"); return 1; }
	if (!prime) smart_setup(&S[0]);
	S[0].on = S[0].active = 1;
	if (!prime) sub_start(sub_on);
#endif

	/* network */
	int ls = socket(AF_INET, SOCK_STREAM, 0), one = 1;
	struct sockaddr_in sa;

	setsockopt(ls, SOL_SOCKET, SO_REUSEADDR, &one, sizeof one);
	memset(&sa, 0, sizeof sa);
	sa.sin_family = AF_INET; sa.sin_addr.s_addr = htonl(INADDR_ANY); sa.sin_port = htons(port);
	if (bind(ls, (struct sockaddr *)&sa, sizeof sa) || listen(ls, 4)) { LOG("port %d: %s\n", port, strerror(errno)); return 1; }
	udpfd = socket(AF_INET, SOCK_DGRAM, 0);
	sa.sin_port = htons(srv_rtp);
	if (bind(udpfd, (struct sockaddr *)&sa, sizeof sa)) LOG("udp %d: %s\n", srv_rtp, strerror(errno));
	for (int i = 0; i < MAXCLI; i++) cl[i].fd = -1;
	net_init();
	au_rand_init();
	{	/* a value that is not a plain number 1..9 (typo, "-1", " 3") keeps the default 3 instead of becoming 1 */
		const char *e = getenv("RTSP_PERIP");

		if (e && e[0] >= '1' && e[0] <= '9') {
			perip_max = num(e);
			if (perip_max > MAXCLI) perip_max = MAXCLI;
		} else if (e && *e) LOG("rtsp: RTSP_PERIP=\"%s\" ignored, %d per address\n", e, perip_max);
	}
	{ const char *e = getenv("RTSP_TALK_NAT"); talk_nat = e && e[0] == '1'; }
	{ const char *e = getenv("RTSP_CAPTURE_STALL_S"); if (e && *e) { cap_stall_s = num(e); if (cap_stall_s < 0) cap_stall_s = 0; } }
	ct_load();
	ct_base[CT_STARTS]++;
	ct_save();
#ifdef TC100_HOST_TEST
	{ const char *e = getenv("TC100_TEST_NO_EXEMPT"); no_exempt = e && e[0] == '1'; }
	{ const char *e = getenv("TC100_TEST_IDLE_S"); if (e && num(e) > 0) idle_s = num(e); }
	{ const char *e = getenv("TC100_TEST_UDP_S"); if (e && num(e) > 0) idle_udp_s = num(e); }
#endif
	LOG("rtsp: SETUP announces Session timeout=%d s; a request (any accepted RTSP method, e.g. OPTIONS / GET_PARAMETER) resets the idle clock, "
	    "RTCP does not; limits: %d s not playing, %d s UDP, none for a playing TCP client; close lines: grep 'rtsp: client .* closed'\n",
	    SESS_TO_S, idle_s, idle_udp_s);
	LOG("tc100_rtsp: rtsp://<ip>:%d/  %dx%d %d fps %d kbit/s %s; sub-stream (/video1, /ch1, /sub) %s %dx%d %d kbit/s %s\n",
	    port, W, H, fps, kbps, hevc ? "H.265" : "H.264", sub_on ? "on" : "off", SW, SH, sub_kbps, sub_hevc ? "H.265" : "H.264");
	LOG("tc100_rtsp: vbr main %u sub %u; client queue %d KB; rtp scatter-gather %d\n",
	    S[0].pa.rc_vbr, S[1].pa.rc_vbr, q_cap / 1024, sg_on);
	cfg_reload(now_s());
	qp_skip_cfg_init();

	{	/* RTSP_SENDER_THREAD=1: a thread of its own sends the frames to the clients (see "sender thread" above) */
		const char *e = getenv("RTSP_SENDER_THREAD");

		if (e && e[0] == '1') {
			if (pthread_mutex_init(&cl_mu, NULL) || sndq_init(&snd_q, SNDQ_FRAMES, SNDQ_BYTES)) LOG("sender thread: init failed, frames are sent inline\n");
			else if (pthread_create(&snd_th, NULL, snd_main, NULL)) LOG("sender thread: pthread_create failed, frames are sent inline\n");
			else { sndr_on = 1; LOG("tc100_rtsp: sender thread on (queue %d frames, %d KB)\n", SNDQ_FRAMES, SNDQ_BYTES / 1024); }
		}
	}

	struct timespec t0;
	clock_gettime(CLOCK_MONOTONIC, &t0);
	unsigned long ncap = 0, ntot = 0;
	struct timespec tl = t0;
	double t_frame = 0;	/* last frame dequeued */
#ifndef TC100_HOST_TEST
	double t_cap = now_s();	/* same, but starts at the loop start: the capture stall check below */
	double t_iter = t_cap;	/* start of the previous loop iteration */
	int dq_fail = 0;	/* VIDIOC_DQBUF failures in a row */
#endif
	long enc_us = 0, snd_us = 0, pp_us = 0, sub_us = 0;	/* per 5 s: picture post-processing (main copy + tuning + clock), sub picture */
	int np[2] = { 0, 0 }, na = 0, lossy[2] = { 0, 0 };
	time_t sec_last = 0;

	while (run) {
		fd_set fs, ws;
#ifndef TC100_HOST_TEST
		/* the capture stopped (sensor or ISP wedged, driver stuck): nothing else notices, the RTSP health check only
		 * answers DESCRIBE. Leave with status 3 like a dead free encoder: the service watchdog starts the server again with
		 * the same arguments. The capture never pauses on purpose (day/night, ISP restarts and the eco frame rate keep the
		 * sensor streaming: the idle rate drops frames after DQBUF), so 30 s without one is a real fault. */
		{	/* an iteration blocked for seconds (encoder IRQ wait, a flash write) is not a capture stall: the time the loop
			 * itself was not waiting for frames does not count */
			double tn_ = now_s();

			if (tn_ - t_iter > 3.0) t_cap += tn_ - t_iter - 1.0;
			t_iter = tn_;
		}
		if (qb_s.dead) {	/* RTSP-QBUF: every capture buffer failed to go back to the driver: it can never deliver a frame again */
			LOG("capture: no capture buffer left in the driver (%lu VIDIOC_QBUF failures): the video server stops (status 3), the watchdog starts it again\n", qb_s.err);
			exit_code = 3; run = 0;
			break;
		}
		if (cap_stall_s > 0 && now_s() - t_cap > cap_stall_s) {
			LOG("capture: no frame for %d s: the video server stops (status 3), the watchdog starts it again\n", cap_stall_s);
			ct_cur[CT_CAP_STALL]++;
			exit_code = 3; run = 0;
			break;
		}
#endif
#ifdef TC100_HOST_TEST
		struct timeval tv = { 0, 100000 };
#else
		struct timeval tv = { 1, 0 };
#endif
		int mx = fd > ls ? fd : ls, i;
		time_t nowt = mono_t();

		/* microphone: while an audio client plays or the sound detection needs it; stopped 10 s after that */
		{	/* one clock read for the three (W9) */
			uint64_t nus = now_us64();

			lis_scan(nus / 1000);
			live_scan(nus / 1000);
			{	/* R3 clip (clip.c): pre-roll = the sub stream's GOP cache when it starts at an IDR young enough */
				uint32_t pre = clip_scan(nus / 1000, S[1].on && !S[1].hevc);
				struct strm *cs = &S[1];

				if (pre && cs->cache_ok && cs->ncache && cs->cache[cs->ncache - 1].ts - cs->cache[0].ts < pre)
					for (int ci = 0; ci < cs->ncache; ci++) clip_frame(cs->cache[ci].d, (uint32_t)cs->cache[ci].len, cs->cache[ci].ts);
				else if (pre) want_idr(1);
			}
#ifdef TC100_HOST_TEST
			rtp_test_feed();
#endif
			talk_set_aec(aud_aec && (aud_direct || aud_fd < 0) ? aud_aec : NULL);
			talk_tick(nus);
		}
		aud_tx = audio_on && na > 0;
		if (aud_tx || snd_on || rec_audio_wanted() || lis_count()) {
			aud_unneeded = 0;
			if (aud_fd < 0 && aud_pid < 0 && nowt >= aud_retry) aud_open();
		} else if (aud_fd >= 0) {
			if (!aud_unneeded) aud_unneeded = nowt;
			else if (nowt - aud_unneeded >= 10) { aud_close(); aud_unneeded = 0; }
		}
		FD_ZERO(&fs); FD_ZERO(&ws); FD_SET(fd, &fs); FD_SET(ls, &fs);
		if (udpfd >= 0) { FD_SET(udpfd, &fs); if (udpfd > mx) mx = udpfd; }
		/* the microphone pipe wakes the loop only when no video comes (it is read after each frame instead): about
		 * 28 wake-ups a second less, each a select over all the descriptors (about 1 ms of kernel time here) */
		if (aud_fd >= 0 && now_s() - t_frame > 0.25) { FD_SET(aud_fd, &fs); if (aud_fd > mx) mx = aud_fd; }
		cl_lock();
		for (i = 0; i < MAXCLI; i++)
			if (cl[i].fd >= 0) {
				FD_SET(cl[i].fd, &fs);
				if (cl[i].qpos < cl[i].qlen) FD_SET(cl[i].fd, &ws);
				if (cl[i].fd > mx) mx = cl[i].fd;
			}
		cl_unlock();
		if (prof_on < 0) prof_on = getenv("RTSP_PROFILE") && getenv("RTSP_PROFILE")[0] == '1';
		{ int _sr; PROF(0, _sr = select(mx + 1, &fs, &ws, NULL, &tv)); if (_sr < 0) continue;
		  if (prof_on > 0) { prof_ms[6]++; if (FD_ISSET(fd, &fs)) prof_ms[7]++; else if (aud_fd >= 0 && FD_ISSET(aud_fd, &fs)) prof_ms[8]++; } }
		cl_lock();	/* the client section: until the end of the loop over the clients below */
		{
			struct timespec tn;

			clock_gettime(CLOCK_MONOTONIC, &tn);
			if (tn.tv_sec - tl.tv_sec >= 5) {
				log_rotate(logfile, logmax);
				{ unsigned long dr = 0, drm = 0;	/* drm: main-stream clients only (the sub stream's drops must not lower the main bit rate) */
				  for (int k = 0; k < MAXCLI; k++) { dr += cl[k].dropped; if (cl[k].fd >= 0 && cl[k].si == 0) drm += cl[k].dropped; }
				  int sq_max = 0, sq_now = 0;
				  unsigned long sq_drop = 0;
				  static long thr_last;
				  long thr_us = snd_thr_us - thr_last;

				  if (sndr_on) sndq_stats(&snd_q, &sq_max, &sq_drop, &sq_now);
				  ct_cur[CT_QBUF_ERR] = qb_s.err;
				  LOG("STAT cap %lu enc %lu bytes %lu enc_ms %ld snd_ms %ld clients %d dropped %lu sub_enc %lu sub_bytes %lu rec %d pp_ms %ld sub_ms %ld snd_q %d snd_qdrop %lu snd_thr_ms %ld snd_wait %ld starts %lu pic_fail %lu enc_reopen %lu cap_stall %lu dq_err %lu sub_off %lu exit3 %lu jpeg %lu qbuf_err %lu\n",
				      ncap, S[0].nfr, S[0].nbytes, enc_us / 1000, snd_us / 1000, np[0] + np[1], dr, S[1].nfr, S[1].nbytes,
				      rec_active(), pp_us / 1000, sub_us / 1000, sq_max, sq_drop, thr_us / 1000, snd_wait_us / 1000,
				      ct_tot(CT_STARTS), ct_tot(CT_PIC_FAIL), ct_tot(CT_ENC_REOPEN), ct_tot(CT_CAP_STALL), ct_tot(CT_DQ_ERR),
				      ct_tot(CT_SUB_OFF), ct_tot(CT_EXIT3), n_jpeg, ct_tot(CT_QBUF_ERR));
				  n_jpeg = 0;
				  ct_save();
				  thr_last += thr_us; snd_wait_us = 0;
				  abr_tick(drm);
				  nc_tick((long)(tn.tv_sec - tl.tv_sec), S[0].nfr, S[0].nbytes);	/* NIGHT-CEIL: nightceil.csv */
				  {	/* the same numbers for www/cgi-bin/metrics.cgi (Prometheus): counts over the last interval */
					char sb[192];
					int sn = snprintf(sb, sizeof sb, "interval_s %ld\ncaptured %lu\nmain_bytes %lu\nsub_bytes %lu\nclients %d\ndropped %lu\n",
					                  (long)(tn.tv_sec - tl.tv_sec), ncap, S[0].nbytes, S[1].nbytes, np[0] + np[1], dr);

					if (sn > 0 && sn < (int)sizeof sb) wfile("/var/run/tc100_rtsp.stat", sb, (size_t)sn);
				  }
				  if (prof_on > 0) {
					static long last_tot;
					long tot = prof_now(), all = tot - last_tot, o = all;

					for (int q = 0; q < 6; q++) o -= prof_ms[q];
					if (last_tot) LOG("PROF sys ms: select %ld dqbuf %ld enc_main %ld enc_sub %ld send %ld qbuf %ld other %ld (total %ld); wakeups %ld (video %ld, audio only %ld)\n",
					    prof_ms[0] / 1000, prof_ms[1] / 1000, prof_ms[2] / 1000, prof_ms[3] / 1000, prof_ms[4] / 1000, prof_ms[5] / 1000, o / 1000, all / 1000,
					    prof_ms[6], prof_ms[7], prof_ms[8]);
					last_tot = tot; memset(prof_ms, 0, sizeof prof_ms);
				  } }
				ncap = 0; S[0].nfr = S[0].nbytes = S[1].nfr = S[1].nbytes = 0; enc_us = snd_us = pp_us = sub_us = 0; tl = tn;
			}
		}

		if (aud_fd >= 0 && (FD_ISSET(aud_fd, &fs) || FD_ISSET(fd, &fs))) aud_pump();
		if (udpfd >= 0 && FD_ISSET(udpfd, &fs)) {	/* RTP from a client's backchannel (UDP) */
			unsigned char pk[2048];
			struct sockaddr_in from;
			socklen_t fl = sizeof from;
			int n = (int)recvfrom(udpfd, pk, sizeof pk, MSG_DONTWAIT, (struct sockaddr *)&from, &fl), best = -1;

			for (i = 0; n > 12 && i < MAXCLI; i++) {
				if (cl[i].fd < 0 || !cl[i].b_ok || cl[i].b_tcp || !cl[i].playing || cl[i].b_udp.sin_addr.s_addr != from.sin_addr.s_addr) continue;
				if (cl[i].b_udp.sin_port == from.sin_port) { best = i; break; }
				if (talk_nat && best < 0) best = i;	/* RTSP_TALK_NAT=1: same host, another port (NAT) is still its sound */
			}
			if (best >= 0) talk_rtp(best, pk, n, now_us64());
		}
		if (FD_ISSET(ls, &fs)) {
			struct sockaddr_in pa;
			socklen_t pl = sizeof pa;
			int s = accept(ls, (struct sockaddr *)&pa, &pl);

			if (s >= 0 && !net_allowed(ntohl(pa.sin_addr.s_addr))) { close(s); s = -1; }	/* NET_LAN_ONLY (W2) */
			if (s >= 0) {
				i = accept_slot(pa.sin_addr.s_addr, nowt);
				if (i < 0) { close(s); }
				else {
					memset(&cl[i], 0, sizeof cl[i]);
					cl[i].fd = s; cl[i].last = cl[i].t_acc = mono_t(); cl[i].qprog = mono_t();
					cl[i].peer = pa.sin_addr.s_addr;
					fcntl(s, F_SETFL, fcntl(s, F_GETFL) | O_NONBLOCK);
					setsockopt(s, IPPROTO_TCP, TCP_NODELAY, &one, sizeof one);
				}
			}
		}
		np[0] = np[1] = 0; na = 0; lossy[0] = lossy[1] = 0;
		/* one clock read for the timeouts of all the clients (AU-26 e: up to 8 per client before; whole seconds, limits of 20 s and more) */
		time_t t_cli = mono_t();
		for (i = 0; i < MAXCLI; i++) {
			if (cl[i].fd >= 0 && cl[i].kill) cli_end(&cl[i], "send failed in the sender thread (queue limit if errno=0, errno=%d)", cl[i].kerr);
			if (cl[i].fd >= 0 && FD_ISSET(cl[i].fd, &ws) && qflush(&cl[i])) cli_end(&cl[i], "socket error on send, errno=%d (%s)", errno, strerror(errno));
			if (cl[i].fd >= 0 && cl[i].qpos < cl[i].qlen && t_cli - cl[i].qprog > 20)
				cli_end(&cl[i], "send stalled: %d KB queued, no progress for %ld s (send-queue limit %d KB)",
				        (cl[i].qlen - cl[i].qpos) / 1024, (long)(t_cli - cl[i].qprog), q_cap / 1024);
			if (cl[i].fd >= 0) qtrim(&cl[i], nowt);
			if (cl[i].fd >= 0 && FD_ISSET(cl[i].fd, &fs)) cli_read(&cl[i]);
			if (cl[i].fd >= 0 && !cl[i].tcp && t_cli - cl[i].last > idle_udp_s)
				cli_end(&cl[i], "keepalive timeout (UDP: no RTSP request for %ld s, limit %d s, announced timeout=%d; RTCP is not counted)",
				        (long)(t_cli - cl[i].last), idle_udp_s, SESS_TO_S);
			/* OPTIONS alone does not authenticate a client: that path expires at 30 s.
			 * Authenticated, non-playing clients use the separate 60 s idle deadline. */
			if (cl[i].fd >= 0 && !cl[i].authed && t_cli - cl[i].t_acc > CLI_AUTH_S) {
				cli_end(&cl[i], "auth timeout (no authenticated request in %ld s, limit %d s)", (long)(t_cli - cl[i].t_acc), CLI_AUTH_S);
			}
			if (cl[i].fd >= 0 && !cl[i].playing && t_cli - cl[i].last > idle_s)
				cli_end(&cl[i], "keepalive timeout (not playing: no RTSP request for %ld s, limit %d s, announced timeout=%d)",
				        (long)(t_cli - cl[i].last), idle_s, SESS_TO_S);
			if (cl[i].fd >= 0 && cl[i].playing && !(cl[i].b_ok && !cl[i].v_set)) {
				np[cl[i].si]++; if (cl[i].a_ok) na++;
				/* a UDP client, or the WHEP gateway (loopback), cannot ask for a keyframe after a lost packet: smart mode keeps the base GOP */
				if (!cl[i].tcp || ((const unsigned char *)&cl[i].peer)[0] == 127) lossy[cl[i].si] = 1;
			}
		}
		cl_unlock();
		if (nowt != sec_last) {		/* once a second: recorder inputs, arecord reaped */
			int snd = 0;

			sec_last = nowt;
			{ int p = !access(priv_path, F_OK);
			  static int priv_first = 1;
			  /* DEV audit 01/12: a previous tc100_rtsp stopped with privacy on leaves the full-frame masks in the ISP;
			   * starting with privacy off, the user's masks (or none) are put back once */
			  if (priv_first) { priv_first = 0; if (!p && mask_hw != 0) priv_isp_set(0); }
			  if (p != priv_on) {
				LOG("privacy mode %s\n", p ? "on: black picture, no sound, no motion detection" : "off");
				priv_on = p;
				if (p) { priv_isp = priv_isp_set(1); priv_cpu = PRIV_CPU_FRAMES; }	/* W1-PRIVFILL: the ISP blacks the picture */
				else if (priv_isp) { priv_isp = 0; priv_isp_set(0); }
			  } }
			{	/* the stream of the browser live view (live.cgi): the sub-stream when it is H.264, else the main one */
				int lsi = S[1].on && !S[1].hevc ? 1 : !S[0].hevc ? 0 : -1;

				live_stream(lsi, lsi ? "sub" : "main", lsi >= 0 ? S[lsi].sps : NULL, lsi >= 0 ? S[lsi].sps_len : 0);
			}
			if (rec_mode == REC_MOTION && !access("/tmp/motion_detected", F_OK)) {	/* sound event (sound-detection) */
				unlink("/tmp/motion_detected");
				snd_pulse = nowt;
				snd_t = now_s();
			} else if (idle_fps && rec_mode != REC_MOTION) {	/* idle frame rate: a touch of the file is a sound event; not removed */
				static time_t snd_mt;
				struct stat sbm;

				if (!stat("/tmp/motion_detected", &sbm) && sbm.st_mtime != snd_mt) { snd_mt = sbm.st_mtime; snd_t = now_s(); }
			}
			snd = snd_pulse && nowt - snd_pulse < 2;
			rec_inputs(rec_watched(), md_motion || snd);
			aud_reap();
		}

#ifndef TC100_HOST_TEST
		if (FD_ISSET(fd, &fs)) {
			struct v4l2_buffer b;
			struct timespec t1;
			uint32_t ts;
			uint64_t ts_us;
			int k, rec_on, rsi, rec_idr = 0, fail_main = 0;

			memset(&b, 0, sizeof b);
			b.type = V4L2_BUF_TYPE_VIDEO_CAPTURE; b.memory = V4L2_MEMORY_MMAP;
			{ int _dr; PROF(1, _dr = ioctl(fd, VIDIOC_DQBUF, &b));
			  if (_dr < 0) {
				if (errno == EAGAIN || errno == EINTR) continue;
				ct_cur[CT_DQ_ERR]++;
				if (++dq_fail >= 100) {	/* a real error every time: not a busy loop forever, the watchdog restarts us */
					LOG("capture: VIDIOC_DQBUF failed %d times in a row (%s): the video server stops (status 3)\n", dq_fail, strerror(errno));
					exit_code = 3; run = 0;
				} else usleep(10000);
				continue;
			  }
			  dq_fail = 0; }
			t_frame = t_cap = now_s();
			unsigned char *cur = dm ? (unsigned char *)vb[b.index] : pf;	/* the main picture the encoder reads */
			unsigned char *sp = dm && hwsub ? (unsigned char *)vb[b.index] + flen : psub;	/* and the sub picture */
			/* frame rate: the sensor gives 25 fps; keep the configured rate (frames come back to the driver at once) */
			if (!prime) {
				static double due;
				static int was_idle;
				double tq = t_frame, ev = md_tlast > snd_t ? md_tlast : snd_t, iv;
				int fr;

				if (md_since > ev) ev = md_since;
				{	/* when the lower rate may apply (IDLE_WHEN): motion detection running, nobody watching, night */
					int ok = idle_when == IDLE_UNWATCHED ? np[0] + np[1] == 0 && live_count() == 0 :
						 idle_when == IDLE_NIGHT ? idle_night : md_on;

					fr = idle_fps_now(fps, idle_fps, idle_after, ok, rec_active() && rec_mode != REC_MOTION, tq, ev);
				}
				if ((fr < fps) != was_idle) {
					was_idle = fr < fps; due = 0;
					LOG("idle frame rate: %s\n", was_idle ? "lowered" : "back to the full rate");
					if (was_idle) LOG("idle frame rate: %d fps instead of %d\n", idle_fps, fps);
				}
				enc_rate = fr < cap_fps_now() ? fr : cap_fps_now();	/* ENC-02: the rate the encoders really get (night set, low light, idle) */
				iv = 1.0 / fr;
				if (tq < due - iv * 0.3) {
					if (was_idle) md_frame(vb[b.index], tq);	/* the motion check keeps its 4 samples a second */
					qbuf_ret(&qb_s, fd, &b, "frame-skip");
					continue;
				}
				due = tq - due > 2 * iv ? tq + iv : due + iv;
			}
			ncap++; ntot++;
			if (prime) {
				struct video_stream ps;

				if (!dm) { memcpy(pf, vb[b.index], flen); qbuf_ret(&qb_s, fd, &b, "prime-copy"); }
				memset(&ps, 0, sizeof ps);
				if (!p_send(S[0].enc, cur, flen, &ps) && ps.data) p_release(S[0].enc, &ps);
				if (dm) qbuf_ret(&qb_s, fd, &b, "prime");	/* direct: back to the driver once encoded */
				p_close(S[0].enc);
				S[0].enc = p_open(&S[0].pa);
				enc_gen++;
				pool_log(&S[0]);
				if (!S[0].enc) { LOG("ak_venc_open failed\n"); break; }
				smart_setup(&S[0]);
				prime = 0;
				sub_start(sub_on);
				continue;
			}
			/* encode while someone watches, until the parameter sets are known, and for the recorder.
			 * Idle: the encoder state moves on without a viewer, so the next viewer gets a new encoder:
			 * its first frame is an IDR. */
			rec_on = rec_active();
			rsi = rec_sub && S[1].on ? 1 : 0;
			for (k = 0; k < 2; k++) {
				struct strm *s = &S[k];
				int want = s->on && (np[k] || !HAVE_PS(s) || (rec_on && k == rsi) || live_wants(k) || (k == 1 && clip_wants()));

				if (s->active && !want) {
					s->active = 0;
					cache_reset(s);
				} else if (!s->active && want) {
					if (!strm_reopen(s)) {
						if (k) { sub_off("the encoder did not open again"); continue; }
						fail_main = 1;
						break;
					}
					s->active = 1;
					cache_reset(s);
					cl_lock();
					for (i = 0; i < MAXCLI; i++) if (cl[i].fd >= 0 && cl[i].playing && cl[i].si == k) cl[i].wait_idr = 1;
					cl_unlock();
					want_idr(k);
				}
			}
			if (fail_main) { LOG("ak_venc_open failed\n"); break; }
			night_enc_sync();	/* NIGHT-CEIL: RTSP_NIGHT_VBR_QP_ADD / RTSP_NIGHT_KBPS (default 900; nothing when both are 0) */
			rsi = rec_sub && S[1].on ? 1 : 0;
			for (k = 0; k < 2; k++) {	/* smart mode: still scene and keyframe requests, handed to the encoder */
				struct strm *s = &S[k];

				if (!s->active || !s->enc || !free_enc) continue;
				struct fe_enc *fe = s->enc;

				if (s->idr_want) { s->idr_want = 0; fe_want_idr(s->enc); }
				/* ENC-02: every free encoder gets the clock and the capture rate in use (budget per picture, GOP in time) */
				fe_set_time(fe, (uint32_t)(uint64_t)(t_frame * 1000.0));	/* through uint64_t: wraps after 49.7 days (a double above 2^32 is undefined as uint32_t) */
				{
					int was_fps = fe->fps_now;

					fe_set_fps(fe, enc_rate);
					if (fe->fps_now != was_fps)
						LOG("free encoder %s: capture rate %d fps (configured %d): %ld bytes per picture\n", s->name, fe->fps_now, fe->fps, (long)fe->rc.budget);
				}
				/* R1: a new budget per picture (capture rate, ABR step, a new encoder) is not motion */
				if (!k) md_enc_track((uint32_t)fe->rc.budget, !fe->rc.vbr);
				if (s->smart) {
					/* the fixed GOP stays on the recorded stream while recording is configured (rec.c starts and rotates
					 * files on keyframes, 128 samples a fragment, one thumbnail per GOP) and while the browser live
					 * view reads the stream (livemp4.c drops after 10 s without a keyframe) */
					int fixed = (rec_mode != REC_OFF && k == rsi) || live_wants(k) || lossy[k];
					double last = md_tlast > snd_t ? md_tlast : snd_t;
					int was = fe->still;

					int moving = md_motion || t_frame - last <= 8.0;

					fe_set_still(fe, !fixed && md_on && !moving);
					/* RTSP_MD_ENC: a floor released WITHOUT motion (recording, live view, a lossy client, smart off) makes the
					 * pictures bigger without a cause: the mean starts again. Released by motion: kept, or the next motion P frame
					 * would seed the mean and the motion would stop looking like motion */
					if (was && !fe->still && !k && !moving) md_enc_restart();
				}
			}
			double tn = now_s();
			/* the web pictures are only made often while somebody reads them (a read after a write moves atime) */
			static double str_iv = 2.0, snap_iv = 10.0, t_fchk;
			static int bw = 0, snap_req = 0, qr = 0;
			static double t_qr;
			{ static int nc_first = 1; if (nc_first) { nc_first = 0; nc_mark(0); } }	/* NIGHT-CEIL: the start row */
			if (tn - t_fchk >= 0.25) {	/* the file checks (2 stat, 2 access) four times a second, not on every frame */
				struct stat sb; time_t nw = time(NULL);

				t_fchk = tn;
				str_iv = !stat("/tmp/stream.jpg", &sb) && nw - sb.st_atime < 4 ? 0.25 : 2.0;
				/* currentpic.cgi asks for a fresh picture itself (snapshot_request) when the cache is older than 2 s: the
				 * fast rate is for a reader that comes more often than that, not for the dashboard's 4 to 10 s polling */
				snap_iv = !stat("/tmp/currentpic.cache.jpg", &sb) && nw - sb.st_atime < 4 ? 2.0 : 10.0;
				snap_req = !access("/tmp/snapshot_request", F_OK);
				bw = !access("/tmp/tc100_bw", F_OK); if (bw != bw_want) { bw_want = bw; tune_dirty = 1; style_switch(bw); nc_mark(1); }	/* black and white switch */
				idle_night = bw;
				{ int qr_was = qr; qr = !access("/tmp/qr_scan", F_OK); if (qr_was && !qr) unlink("/tmp/qr-luma.y"); }	/* [qrwifi-3.5] */
			}
			int d_luma = tn - t_luma >= 0.5, d_str = jpeg_ok && tn - t_str >= str_iv;
			int d_snap = jpeg_ok && (tn - t_snap >= snap_iv || snap_req);
			/* recording: a JPEG of the picture of each keyframe of the recorded stream (the file's thumbnail), from
			 * the sub picture; made on the frames where the encoder will start a GOP */
			const struct strm *rs = &S[rsi];
			int thumb_due = jpeg_ok && rec_on && rs->active && rs->pa.gop &&
				(free_enc && rs->enc ? fe_next_idr(rs->enc) : rs->nsent % rs->pa.gop == 0);
			/* Only make sub picture on frames where it is actually needed: active sub-stream, thumbnail due, or due stream.jpg snapshot */
			int d_qr = qr && tn - t_qr >= 1.0;	/* [qrwifi-3.5] a QR window is open: one luma dump a second */
			int sub_made = S[1].active || d_str || thumb_due || d_qr;

			if (d_luma && !priv_stats_frozen()) {	/* mean of the sub-stream luma samples, like tc100_streamer */
				const unsigned char *sy = vb[b.index];	/* main luma at sub-stream coordinates x (W / SW) */
				unsigned sum = 0, ns = 0;
				char lb[16];
				int ln;

				for (int y = 10; y < SH - 10; y += 16)
					for (int x = 10; x < SW - 10; x += 16) { sum += sy[(y * (W / SW)) * W + x * (W / SW)]; ns++; }
				ln = snprintf(lb, sizeof lb, "%u\n", ns ? sum / ns : 50);
				wfile("/tmp/cam_luma", lb, ln);
				t_luma = tn;
			}
			md_frame(vb[b.index], tn);
			cfg_reload(tn);
			osd_tick(); ispx_ae_report(tn);
			{ static double t_awb; if (tn - t_awb >= 0.5 && !priv_stats_frozen()) { t_awb = tn; post_awb_sample((const unsigned char *)vb[b.index] + W * H, bw); } }
			double t_pp0 = now_s(), t_pp1;
			int priv_paint = priv_cpu_paint();	/* privacy: painted by the CPU only until the ISP masks are on */
			/* direct capture: the sub picture is made first, from the raw picture; the corrections of the main one then
			 * happen in place. With the copy, the raw picture is untouched and the order does not matter. */
			if (sub_made) {
				dirty_reset();
				if (dm && hwsub) post_sub(sp);
				else if (hwsub) post_sub_copy(sp, (unsigned char *)vb[b.index] + flen);
				else { sub_scale(vb[b.index], sp); post_sub(sp); }
				if (d_qr) { t_qr = tn; qr_dump(sp, (size_t)SW * SH); }	/* before the clock and the privacy mask */
				post_overlay(sp, SW, SH, 0); if (bw && !bw_isp) memset(sp + SW * SH, 128, SW * SH / 2);
				if (priv_paint) priv_black(sp, SW, SH);
				if (dm && hwsub) dm_clean(sp, SW, SH, bw && !bw_isp);	/* the encoder reads memory, not the cache */
			}
			t_pp1 = now_s();
			if (S[0].active || d_snap) {
				dirty_reset();
				if (dm) post_inplace(cur); else post_copy(pf, vb[b.index]);
				post_overlay(cur, W, H, 1);
				if (qp_skip_mode > 0 && free_enc && S[0].active && S[0].enc)
					qp_skip_update((struct fe_enc *)S[0].enc, cur, W, H, !priv_on && (qp_skip_mode == 2 || bw_want != 0));
				if (bw && !bw_isp) memset(cur + W * H, 128, W * H / 2);
				if (priv_paint) priv_black(cur, W, H);
				if (dm) dm_clean(cur, W, H, bw && !bw_isp);
			}
			sub_us += (long)((t_pp1 - t_pp0) * 1e6); pp_us += (long)((now_s() - t_pp1) * 1e6);
			if (!dm) qbuf_ret(&qb_s, fd, &b, "copy");	/* direct: the buffer goes back once it has been encoded */
			clock_gettime(CLOCK_MONOTONIC, &t1);
			ts = (uint32_t)(((t1.tv_sec - t0.tv_sec) * 1000000ULL + (t1.tv_nsec - t0.tv_nsec) / 1000) * 9 / 100);
			ts_us = (uint64_t)t1.tv_sec * 1000000ULL + (uint64_t)t1.tv_nsec / 1000;
			for (k = 0; k < 2; k++) {
				struct strm *s = &S[k];
				struct video_stream st;
				int r, idr = 0;

				if (!s->active) continue;
				memset(&st, 0, sizeof st);
				{ struct timespec ta, tb; clock_gettime(CLOCK_MONOTONIC, &ta);
				PROF(2 + k, r = p_send(s->enc, k ? sp : cur, k ? slen : flen, &st));
				clock_gettime(CLOCK_MONOTONIC, &tb); enc_us += (tb.tv_sec - ta.tv_sec) * 1000000L + (tb.tv_nsec - ta.tv_nsec) / 1000; }
				s->nsent++;
				if (r || !st.data || !st.len) {
					int act;

					s->fails++;
					ct_cur[CT_PIC_FAIL]++;
					if (k && s->fails >= 50) { sub_off("the encoder gives no frames"); continue; }
					/* ENC-02: the free encoder gives nothing, several pictures in a row (a picture without interrupt takes 2 s):
					 * every 5 the core is reset and the encoder opened again; after 30 on the main stream the server leaves
					 * with status 3 and the service watchdog starts it again (one restart per check, its usual error count) */
					act = free_enc ? fe_fail_action((int)s->fails, !k) : FE_FAIL_NONE;
					if (act == FE_FAIL_EXIT) {
						LOG("free encoder: %s: %d pictures failed in a row: the video server stops (status 3), the watchdog starts it again\n", s->name, (int)s->fails);
						exit_code = 3; run = 0;
					} else if (act == FE_FAIL_REOPEN) {
						int row = (int)s->fails;

						ct_cur[CT_ENC_REOPEN]++;
						LOG("free encoder: %s: %d pictures failed in a row: core reset, encoder closed and opened again\n", s->name, row);
						fe_hw_init(&fe_env);
						if (!strm_reopen(s)) {
							if (k) { sub_off("the encoder did not open again"); continue; }
							LOG("ak_venc_open failed\n");
							exit_code = 3; run = 0;
						}
						s->fails = row;	/* strm_reopen starts the count again: this one goes on until a picture comes */
					}
					continue;
				}
				s->fails = 0;
				{
					/* The encoder output is uncached memory: read it once into the heap (the GOP cache keeps that copy),
					 * find the NALs once, give the encoder its buffer back, and let everything below read the copy. No
					 * memory for the copy: the encoder buffer is read in place. W9 (audit 2026-11-24): memcpy, not a
					 * volatile word loop. The pool is write-combined (patch 0008: normal uncached memory, any access
					 * size is right) and the encoder is done with the buffer until p_release. The ARM memcpy of the libc
					 * reads the source in aligned words and ldm bursts whatever the alignment; the word loop only ran
					 * when source and copy were both word aligned, and called memcpy otherwise. */
					unsigned char *own = malloc(st.len), *d = own ? own : st.data;
					unsigned len = st.len;
					struct nal_tab nt, *tp = NULL;
					int kept = 0, i;

					if (own) {
						memcpy(own, st.data, len);
						p_release(s->enc, &st);
						nal_scan(&nt, own, len); tp = &nt;
						for (i = 0; i < nt.n; i++) { int t = NT(s, nt.hdr[i]); if (s->hevc ? (t >= 16 && t <= 21) : t == 5) idr = 1; }
					} else {
						int pos = 0, l, n;

						while ((n = next_nal(st.data, len, pos, &l)) >= 0) {
							{ int t = NT(s, st.data[n]); if (s->hevc ? (t >= 16 && t <= 21) : t == 5) idr = 1; }
							pos = n + l;
						}
					}
					if (idr) learn_params(s, d, len);
					if (dbg_on) LOG("FRAME %s %s len %u\n", s->name, idr ? "IDR" : "P", len);
					if (len > 10 || idr) {	/* skip frames still count in the timeline */
						kept = cache_add(s, d, len, ts, idr, own);
						{ struct timespec ta, tb; clock_gettime(CLOCK_MONOTONIC, &ta);
						PROF(4, emit_frame(k, d, len, ts, idr, tp));
						clock_gettime(CLOCK_MONOTONIC, &tb); snd_us += (tb.tv_sec - ta.tv_sec) * 1000000L + (tb.tv_nsec - ta.tv_nsec) / 1000; }
						s->nbytes += len;
						if (!k) md_enc_frame(len, idr, t_frame);
						if (rec_on && k == rsi) { rec_frame(d, len, ts_us, idr, s->hevc); if (idr) rec_idr = 1; }
						live_frame(k, d, len, ts_us, idr);
						if (k == 1) clip_frame(d, len, ts);
					}
					s->nfr++;
					if (own && !kept) free(own);
					if (!own) p_release(s->enc, &st);
				}
			}
			{
				int want_thumb = jpeg_ok && rec_idr && sub_made;

				if (d_str || d_snap || want_thumb) {
					uint32_t py = (uint32_t)p_v2p((unsigned long)cur), pys = (uint32_t)p_v2p((unsigned long)sp), n;

					if (d_str && !access("/tmp/dump_sub", F_OK)) { unlink("/tmp/dump_sub"); wfile("/tmp/sub.nv12", sp, slen); }
					if ((d_str || want_thumb) && (n = jpeg_run(pys, pys + SW * SH, SW, SH, 40))) {
						uint8_t *own;
						const uint8_t *jp = jpeg_stable(n, &own);

						if (d_str) {
							wfile("/tmp/stream.jpg", jp, n);
							t_str = tn;
						}
						if (want_thumb) rec_thumb(jp, n, ts_us);
						free(own);
					}
					if (d_snap) {
						unlink("/tmp/snapshot_request"); snap_req = 0;
						if ((n = jpeg_run(py, py + W * H, W, H, 35))) {
							char tsb[24];

							uint8_t *own;
							const uint8_t *jp = jpeg_stable(n, &own);

							wfile("/tmp/currentpic.cache.jpg", jp, n);
							free(own);
							wfile("/tmp/currentpic.cache.ts", tsb, snprintf(tsb, sizeof tsb, "%ld\n", (long)time(NULL)));
						}
						t_snap = tn;
					}
				}
			}
			if (dm) PROF(5, qbuf_ret(&qb_s, fd, &b, "direct"));
		}
#endif
	}
	if (sndr_on) { sndq_stop(&snd_q); pthread_join(snd_th, NULL); }
	for (int k = 0; k < MAXCLI; k++)
		if (cl[k].fd >= 0) cli_end(&cl[k], exit_code == 3 ? "stream stopped (encoder gave no pictures, server leaves with exit 3)" : "server shutdown (signal)");
	rec_shutdown();
	talk_shutdown();
	lis_close_all();
	live_close_all();
	aud_close();
	nc_stop();	/* before the encoders are closed: its stop row reads the main encoder's state (review of NIGHT-CEIL) */
	for (int k = 1; k >= 0; k--) if (S[k].enc) p_close(S[k].enc);
	LOG("tc100_rtsp: stopped after %lu frames\n", ntot);
	ct_cur[CT_QBUF_ERR] = qb_s.err;
	if (exit_code == 3) ct_cur[CT_EXIT3]++;
	ct_save();
	return exit_code;
}
