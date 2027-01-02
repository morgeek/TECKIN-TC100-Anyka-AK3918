/* tc100_rtsp: RTSP/H.264 or H.265 server for the TECKIN TC100 on Linux 6.18.
 *
 * Capture (V4L2, 1080p NV12) -> free encoder (src/h265enc/freeenc.h) on the free libakuio + ak39_venc driver
 * -> RTP (RFC 6184, packetization-mode 1, FU-A / RFC 7798) over RTSP: TCP interleaved or UDP unicast.
 * Modules: rtsp_isp.c (ISP/AWB/OSD/masks/LUT), rtsp_auth.c (MD5/Digest/Basic/ACL), rtsp_proto.c (RTSP/RTP/sender),
 * rtsp_audio.c (ALSA/PCM/sound level), rtsp_motion.c (motion grid & encoder MD), rtsp_night.c (ABR & NIGHT-CEIL).
 *
 * usage: tc100_rtsp [-c h264|h265] [-p PORT] [-b KBPS] [-f FPS] [-q QMIN] [-Q QMAX] [-d VIDEODEV] [-L LIBDIR] [-A libakuio.so]
 *            [-u USER] [-w PASSWORD_FILE]   (Digest or Basic when the file holds a password)
 *            [-a 0|1 audio track] [-s 0|1 sub-stream] [-C h264|h265 sub codec] [-B KBPS sub bit rate]
 *            [-R RECORD_DIR (/mnt/DCIM)] [-S SOUND_LEVEL_FILE (/var/run/sound_level)]
 */
#include "rtsp_internal.h"

/* main picture: 1920x1080, or 1280x720 with RTSP_WIDTH=1280 RTSP_HEIGHT=720 (ak39_vi.main_scale). */
int W = 1920, H = 1080;

static void *(*p_open)(const struct venc_param *);
static int (*p_send)(void *, unsigned char *, unsigned int, struct video_stream *);
static int (*p_release)(void *, struct video_stream *);
static int (*p_close)(void *);
int (*p_set_br)(void *, int);		/* ak_venc_set_br(handle, kbit/s), optional (RTSP_ABR, item 18) */
static unsigned long (*p_alloc)(int);
static int (*p_pinit)(void);
static volatile int run = 1;
int dbg_on;	/* RTSP_DEBUG, read once at start (no getenv per frame) */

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

	if (fd < 0 || ioctl(fd, AK39_VENC_POOL_INFO, &info) < 0) { if (fd >= 0) close(fd); return -1; }
	regs = mmap(NULL, info.regs_size, PROT_READ | PROT_WRITE, MAP_SHARED, fd, AK39_VENC_MMAP_REGS);
	if (regs == MAP_FAILED) { regs = NULL; close(fd); return -1; }
	p_v2p = dlsym(RTLD_DEFAULT, "akuio_vaddr2paddr");
	p_wait = dlsym(RTLD_DEFAULT, "akuio_wait_irq");
	jbuf = (uint8_t *)p_alloc(JSTREAM + AUX_SIZE);
	if (!p_v2p || !p_wait || !jbuf) { close(fd); return -1; }
	jpaddr = (uint32_t)p_v2p((unsigned long)jbuf);
	return jpaddr ? 0 : -1;
}

/* ---- the free encoder (RTSP_FREE_ENC=1, 2026-11-07): src/h265enc/freeenc.h behind the vendor library's calls ---- */
int free_enc;
static int enc_rate;	/* ENC-02: the capture rate in use, given to the free encoders */
unsigned enc_gen;
static struct fe_env fe_env;
struct strm S[2];

static void *fe_p_open(const struct venc_param *pa)
{
	struct fe_enc *e = calloc(1, sizeof *e);
	int hevc = pa->codec == 2;
	int w = pa->profile == 99 ? 640 : (int)pa->width;
	int h = pa->profile == 99 ? 360 : (int)pa->height;
	int ok = (w == 1920 && h == 1080) || (w == 1280 && h == 720) || (!hevc && w == 640 && h == 360);

	if (!e || !ok) { LOG("free encoder: %ux%u %s not supported\n", pa->width, pa->height, hevc ? "H.265" : "H.264"); free(e); return NULL; }
	if (!fe_open_wh(&fe_env, e, hevc, w, h, (int)pa->width, (int)pa->fps, (int)pa->gop, (int)pa->kbps, (int)pa->qpmin, (int)pa->qpmax)) {
		LOG("free encoder: no pool memory for the %s %dx%d encoder\n", hevc ? "H.265" : "H.264", w, h);
		free(e);
		return NULL;
	}
	fe_set_vbr(e, (int)pa->rc_vbr);
	if (pa->rc_vbr) {
		const char *vq = getenv("RTSP_VBR_QP");
		int vqp = 33;	/* 0 = legacy qmin+2 (27); 33 lets still scenes drop below ceiling */

		if (vq && *vq) {
			int acc = 0, v_ok = 0;

			for (const char *p = vq; *p >= '0' && *p <= '9'; p++) { acc = acc * 10 + (*p - '0'); v_ok = 1; }
			if (v_ok) vqp = acc;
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
	{
		unsigned long (*mr)(unsigned long, size_t) = (unsigned long (*)(unsigned long, size_t))dlsym(RTLD_DEFAULT, "akuio_map_regs");

		r = mr ? (void *)mr(info.regs_paddr, info.regs_size) : NULL;
		if (!r) r = mmap(NULL, info.regs_size, PROT_READ | PROT_WRITE, MAP_SHARED, fd, AK39_VENC_MMAP_REGS);
		if (!r || r == MAP_FAILED) { close(fd); return -1; }
	}
	p_v2p = dlsym(RTLD_DEFAULT, "akuio_vaddr2paddr");
	p_wait = dlsym(RTLD_DEFAULT, "akuio_wait_irq");
	fe_env.regs = r;
	fe_env.alloc = (unsigned long (*)(int))dlsym(RTLD_DEFAULT, "akuio_alloc_pmem_nozero");
	if (!fe_env.alloc) fe_env.alloc = p_alloc;
	fe_env.release = (void (*)(unsigned long))dlsym(RTLD_DEFAULT, "akuio_free_pmem");
	fe_env.v2p = p_v2p;
	fe_env.wait = p_wait;
	fe_env.reset = (void (*)(void))dlsym(RTLD_DEFAULT, "akuio_reset_video");
	if (!p_v2p || !p_wait || !fe_env.alloc || !fe_env.release) { close(fd); return -1; }
	p_open = fe_p_open; p_send = fe_p_send; p_release = fe_p_release; p_close = fe_p_close; p_set_br = fe_p_set_br;
	{
		const char *sb = getenv("RTSP_FE_SUBBUF");

		if (!(sb && sb[0] == '1')) fe_sub_stream(FE_SUB_STREAM_VENDOR);
	}
	close(fd);	/* AU-40: mmap keeps its own kernel reference; avoid leaking /dev/uio0 fd */
	return 0;
}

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

static const uint8_t *jpeg_stable(uint32_t n, uint8_t **own)
{
	*own = malloc(n);
	if (!*own) return jbuf + TABLES_SIZE;
	memcpy(*own, jbuf + TABLES_SIZE, n);
	return *own;
}

void wfile(const char *name, const void *d, size_t n)
{
	char tmp[96];
	int f;

	snprintf(tmp, sizeof tmp, "%s.tmp", name);
	f = open(tmp, O_WRONLY | O_CREAT | O_TRUNC | O_NOFOLLOW, 0644);
	if (f < 0) return;
	if (write(f, d, n) == (ssize_t)n) { close(f); rename(tmp, name); }
	else { close(f); unlink(tmp); }
}

static void qr_dump(const unsigned char *y, size_t n)
{
	int f = open("/tmp/qr-luma.y.new", O_WRONLY | O_CREAT | O_TRUNC | O_NOFOLLOW | O_CLOEXEC, 0600);

	if (f < 0) return;
	if (!fchmod(f, 0600) && write(f, y, n) == (ssize_t)n) { close(f); rename("/tmp/qr-luma.y.new", "/tmp/qr-luma.y"); }
	else { close(f); unlink("/tmp/qr-luma.y.new"); }
}

/* FAILCOUNT: failure counters that outlive a restart of this process */
enum { CT_STARTS, CT_PIC_FAIL, CT_ENC_REOPEN, CT_CAP_STALL, CT_DQ_ERR, CT_SUB_OFF, CT_EXIT3, CT_QBUF_ERR, CT_N };
static const char *const ct_name[CT_N] = { "starts", "pic_fail", "enc_reopen", "cap_stall", "dq_err", "sub_off", "exit3", "qbuf_err" };
static unsigned long ct_base[CT_N];
static unsigned long ct_cur[CT_N];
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
	for (p = b; *p; ) {
		char *w = p;

		while (*p && *p != ' ' && *p != '\n') p++;
		if (*p) *p++ = 0;
		for (int i = 0; i < CT_N; i++) {
			size_t l = strlen(ct_name[i]);

			if (!strncmp(w, ct_name[i], l) && w[l] == '=' && w[l + 1] >= '0' && w[l + 1] <= '9') { unsigned long v = 0; for (const char *d = w + l + 1; *d >= '0' && *d <= '9' && v < 400000000UL; d++) v = v * 10 + (unsigned long)(*d - '0'); ct_base[i] = v; }
		}
	}
}

static void sub_scale(const unsigned char *src, unsigned char *dst)
{
	const unsigned char *uv = src + W * H;
	unsigned char *duv = dst + SW * SH;
	const int k = W / SW, c = k / 2, k2 = k * 2;

	for (int y = 0; y < SH; y++) {
		const unsigned char *r = src + (k * y + c) * W + c;
		unsigned char *o = dst + y * SW;

		for (int x = 0; x < SW; x++, r += k)
			o[x] = *r;
	}
	for (int y = 0; y < SH / 2; y++) {
		const unsigned char *r = uv + (k * y + c) * W + c * 2;
		unsigned char *o = duv + y * SW;

		for (int x = 0; x < SW / 2; x++, r += k2) {
			o[2 * x] = r[0];
			o[2 * x + 1] = r[1];
		}
	}
}

double now_s(void)
{
	struct timespec t;

	clock_gettime(CLOCK_MONOTONIC, &t);
	return t.tv_sec + t.tv_nsec * 1e-9;
}

#ifndef TC100_HOST_TEST
#define QB_LOG LOG
#define QB_NOW() now_s()
#include "qbuf.h"
static struct qb_state qb_s;
#else
static struct { unsigned long err; } qb_s;
#endif

static int cap_stall_s = 30;	/* RTSP_CAPTURE_STALL_S */

time_t mono_t(void)
{
	struct timespec t;

	clock_gettime(CLOCK_MONOTONIC, &t);
	return t.tv_sec;
}

#ifndef TC100_HOST_TEST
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

int atoi_(const char *s)	/* no atoi/strtol: they pull C2x symbols the camera's uClibc does not have */
{
	int n = 0, neg = 0;

	if (*s == '-') { neg = 1; s++; }
	while (*s >= '0' && *s <= '9') n = n * 10 + (*s++ - '0');
	return neg ? -n : n;
}

void sscanf_4(const char *s, int *o)	/* "x1,y1,x2,y2" */
{
	int i;

	for (i = 0; i < 4; i++) { o[i] = atoi_(s); while (*s && *s != ',') s++; if (*s == ',') s++; }
}

int cfg_get(const char *file, const char *sec, const char *key, char *out, int n)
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

int truthy(const char *v) { return v[0] == '1' || !strcmp(v, "true") || !strcmp(v, "yes") || !strcmp(v, "on") || !strcmp(v, "enabled"); }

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

int num(const char *s)
{
	int v = 0;

	while (*s >= '0' && *s <= '9') { if (v < 100000000) v = v * 10 + (*s - '0'); s++; }
	return v;
}

/* ---- local recording (rec.c): settings of boot.conf, as on 2.x (Settings -> Recording) ------------------------- */
static const char *rec_dir = "/mnt/DCIM";
static int rec_sub, rec_mode;
static uint32_t rec_client;

int cfg_flag(const char *file, const char *key)
{
	char v[16];

	return cfg_get(file, "", key, v, sizeof v) && (!strcmp(v, "1") || !strcmp(v, "true") || !strcmp(v, "on") || !strcmp(v, "yes") || !strcmp(v, "enabled"));
}

int cfg_num(const char *file, const char *key, int def)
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
	snprintf(rc.fo_hook, sizeof rc.fo_hook, "/mnt/scripts/rec-failover-event.sh");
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
	rc.keep_events = cfg_num(bc, "REC_KEEP_EVENTS", 1) != 0;
	{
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

/* ---- direct capture (default; RTSP_DIRECT=0: copy) ---- */
#ifndef TC100_HOST_TEST
void dclean(void *a, unsigned long n)	/* ARM cacheflush: cleans the data cache over [a, a + n) */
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
void dclean(void *a, unsigned long n) { (void)a; (void)n; }
#endif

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
	int qx = env_int("RTSP_FE_SMART_QP", FE_SMART_QP_EXTRA, 1, 100), ms = env_int("RTSP_FE_SMART_MAXS", FE_SMART_MAXS_DEFAULT, 0, 1000);

	if (qx > FE_SMART_QP_MAX) qx = FE_SMART_QP_MAX;
	ms = ms < 2 ? 2 : ms > 12 ? 12 : ms;

	s->smart = 0;
	if (!s->enc || !m) return;
	if (m == 2) LOG("encoder %s: smart=2 (variable GOP of the vendor library) has no free equivalent: treated as smart=1\n", s->name);
	if (!free_enc) { LOG("encoder %s: smart mode needs the free encoder: not set\n", s->name); return; }
	if (!s->pa.rc_vbr) { LOG("encoder %s: smart mode needs VBR (vbr=1): not set\n", s->name); return; }
	s->smart = fe_set_smart(s->enc, 1, gl, qx, ms);
	LOG("encoder %s: smart mode on: GOP %d to %d frames and keyframes %d QP below the P pictures on a still scene\n", s->name, s->pa.gop,
	    ((struct fe_enc *)s->enc)->gop_long, ((struct fe_enc *)s->enc)->idr_extra);
}

/* ---- T1-QP-SKIP: per-CTB static skip / +QP map ---- */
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
	if (s == &S[0]) enc_gen++;
	smart_setup(s);
	s->nsent = 0; s->fails = 0;
	if (!s->enc) pool_log(s);
	return s->enc != NULL;
}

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
	if (awb_poll_off()) pic = 1;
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
	if (ch[6]) md_filter_reload();
}

int main(int argc, char **argv)
{
	const char *akuio = "/mnt/sd/tc100test/libakuio.so", *dev = "/dev/video0", *dir = "/mnt/lib";
	const char *pwfile = NULL;
	int o, kbps = 2000, fps = 15, qmin = 25, qmax = 48, port = 554, hevc = 0, sub_on = 1, sub_hevc = 0, sub_kbps = 400, gop_main = 0, gop_sub = 0;
	const char *logfile = getenv("RTSP_LOGFILE"), *lm = getenv("RTSP_LOGMAX");
	long logmax = lm && *lm ? num(lm) : 262144;

	dbg_on = getenv("RTSP_DEBUG") != NULL;
	{ const char *ab = getenv("RTSP_ABR"); abr_on = !(ab && ab[0] == '0'); }
	if (getenv("TC100_PRIV_FILE")) priv_path = getenv("TC100_PRIV_FILE");
	{
		const char *me = getenv("RTSP_MD_ENC"), *vb = getenv("RTSP_VBR");

		md_enc_on = !(me && me[0] == '0');
		if (md_enc_on) LOG("motion from the encoder frame sizes: on%s\n", vb && vb[0] == '1' ? "" : " (the bit rate is constant: it will see little, VBR is needed)");
	}
	{
		const char *ad = getenv("RTSP_ALSA_DIRECT"), *dv = getenv("TC100_ALSA_DEV");
		const char *h = getenv("RTSP_AUDIO_HPF"), *a = getenv("RTSP_AUDIO_AGC"), *d = getenv("RTSP_AUDIO_DUCK");

		aud_direct_cfg = !(ad && ad[0] == '0');
		{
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
	{
		const char *ew = getenv("RTSP_WIDTH"), *eh = getenv("RTSP_HEIGHT");
		const char *kp = getenv("TC100_VI_SCALE_PARAM") ? getenv("TC100_VI_SCALE_PARAM") : "/sys/module/ak39_vi/parameters/main_scale";

		if (ew && eh && num(ew) == 1280 && num(eh) == 720) {
			if (!access(kp, F_OK)) { W = 1280; H = 720; }
			else LOG("RTSP_WIDTH 1280: this kernel crops instead of scaling (no ak39_vi.main_scale), 1920x1080 kept\n");
		} else if (ew && *ew && num(ew) != 1920)
			LOG("RTSP_WIDTH %s: only 1920x1080 or 1280x720, 1920x1080 kept\n", ew);
	}
	{ const char *qt = getenv("RTSP_QTRIM"), *qb = getenv("RTSP_QBURST"), *sgv = getenv("RTSP_UDPSG");
	  qtrim_on = !(qt && qt[0] == '0'); qburst_on = !(qb && qb[0] == '0'); sg_on = sgv && sgv[0] == '1'; }
	int hw_ts_on = 1, dscp_tos = 0x88, pace_want = 0;
	{
		const char *ht = getenv("RTSP_HW_TS"), *ds = getenv("RTSP_DSCP"), *pu = getenv("RTSP_PACE_US");

		if (ht && ht[0] == '0') hw_ts_on = 0;
		if (ds && *ds) {
			unsigned v = 0;
			int base = 10, ok = 1;
			const char *p = ds;

			if (p[0] == '0' && (p[1] == 'x' || p[1] == 'X')) { base = 16; p += 2; }
			if (!*p) ok = 0;
			for (; *p && ok; p++) {
				unsigned d;

				if (*p >= '0' && *p <= '9') d = (unsigned)(*p - '0');
				else if (base == 16 && *p >= 'a' && *p <= 'f') d = (unsigned)(*p - 'a' + 10);
				else if (base == 16 && *p >= 'A' && *p <= 'F') d = (unsigned)(*p - 'A' + 10);
				else { ok = 0; break; }
				if (v > 0xffu) { v = 0xfcu; break; }
				v = v * (unsigned)base + d;
			}
			if (ok) dscp_tos = (int)((v > 0xfcu ? 0xfcu : v) & 0xfcu);
		}
		if (pu && *pu) pace_want = num(pu);
	}

	for (o = 1; o + 1 < argc; o += 2) {
		const char *a = argv[o], *v = argv[o + 1];

		if (!strcmp(a, "-p")) port = num(v);
		else if (!strcmp(a, "-c")) hevc = !strcmp(v, "h265");
		else if (!strcmp(a, "-b")) kbps = num(v);
		else if (!strcmp(a, "-f")) fps = num(v);
		else if (!strcmp(a, "-q")) qmin = num(v);
		else if (!strcmp(a, "-Q")) qmax = num(v);
		else if (!strcmp(a, "-g")) gop_main = num(v);
		else if (!strcmp(a, "-G")) gop_sub = num(v);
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
	{
		const char *mn = getenv("RTSP_ABR_MIN");

		abr_base = kbps;
		abr_min = mn && *mn ? num(mn) : kbps / 4;
		if (abr_min < 200) abr_min = 200;
		if (abr_min > kbps) abr_min = kbps;
		if (abr_on) LOG("ABR: on, main bit rate between %d and %d kbit/s\n", abr_min, kbps);
	}
	{
		const char *qm = getenv("RTSP_QMAX");
		long kb = qm && *qm ? num(qm) : 0;

		if (kb >= 64 && kb <= 2048) q_cap = (int)kb * 1024;
		else {
			long floor = (long)kbps * 187;

			q_cap = floor > QMAX_DEF ? (floor > 768 * 1024 ? 768 * 1024 : (int)floor) : QMAX_DEF;
		}
	}
	if (pwfile) {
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
		if ((e && e[0] == '1') || (builtin_akuio && (!e || e[0] != '0'))) {
			int res_ok = (W == 1920 && H == 1080) || (W == 1280 && H == 720);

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
		{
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
	}
#endif

	int hwsub = 0; unsigned vblen = ~0u;
	int dm = 0;
#ifdef TC100_HOST_TEST
	int fd;
	{ int pp[2]; if (pipe(pp)) return 1; fd = pp[0]; }
	void *vb[4] = { NULL };
	unsigned int flen = W * H * 3 / 2, slen = SW * SH * 3 / 2;
	unsigned char *pf = NULL, *psub = NULL;
	double t_luma = 0, t_str = 0, t_snap = 0;
#else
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
	unsigned int flen = W * H * 3 / 2, slen = SW * SH * 3 / 2, ftot = flen + slen;
	unsigned char *pf = NULL, *psub = NULL;
	{
		memset(&rq, 0, sizeof rq);
		rq.count = 2; rq.type = V4L2_BUF_TYPE_VIDEO_CAPTURE; rq.memory = V4L2_MEMORY_MMAP;
		const char *ce = getenv("RTSP_CACHED"), *de = getenv("RTSP_DIRECT");
		post_apply();
		int tables = p_tune && (p_bri || p_con || p_sat || hue_cfg) && getenv("RTSP_ISPTUNE") && getenv("RTSP_ISPTUNE")[0] == '0';
		int cached = ce && ce[0] ? ce[0] == '1' : ((de && de[0] == '0') || tables);

		if (tables && !(ce && ce[0])) LOG("capture buffers: cached (live image tuning on: tables over the picture)\n");

		if (cached) rq.flags = V4L2_MEMORY_FLAG_NON_COHERENT;
		if (reqbufs_retry(fd, &rq) < 0) { LOG("REQBUFS: %s\n", strerror(errno)); return 1; }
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
	if (dm && hwsub) LOG("encoder pool: no picture copy (direct capture and the ISP sub channel)\n");
	else if (dm) { if (!(psub = (unsigned char *)p_alloc(slen))) { LOG("no DMA memory for the sub picture\n"); return 1; } }
	else {
		if (!(pf = (unsigned char *)p_alloc(ftot))) { LOG("no DMA memory for the frame\n"); return 1; }
		psub = pf + flen;
	}
	enum v4l2_buf_type bt = V4L2_BUF_TYPE_VIDEO_CAPTURE;
	if (ioctl(fd, VIDIOC_STREAMON, &bt) < 0) { LOG("STREAMON: %s\n", strerror(errno)); return 1; }
	sensor_fps_want = stream_fps = fps;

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
		{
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
	{
		static const unsigned char ps[] = { 0, 0, 0, 1, 0x67, 0x42, 0xc0, 0x1e, 0xda, 0x05, 0xa1, 0xe8, 0x80,
						    0, 0, 0, 1, 0x68, 0xce, 0x3c, 0x80 };

		S[0].on = S[0].active = 1;
		learn_params(&S[0], ps, sizeof ps);
	}
#else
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
	{
		int sndb = 262144;

		(void)setsockopt(udpfd, SOL_SOCKET, SO_SNDBUF, &sndb, sizeof sndb);
		if (dscp_tos > 0) (void)setsockopt(udpfd, IPPROTO_IP, IP_TOS, &dscp_tos, sizeof dscp_tos);
	}
	sa.sin_port = htons(srv_rtp);
	if (bind(udpfd, (struct sockaddr *)&sa, sizeof sa)) LOG("udp %d: %s\n", srv_rtp, strerror(errno));
	for (int i = 0; i < MAXCLI; i++) cl[i].fd = -1;
	net_init();
	au_rand_init();
	{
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
	LOG("tc100_rtsp: vbr main %u sub %u; client queue %d KB; rtp scatter-gather %d; hw_ts %d; dscp 0x%02x\n",
	    S[0].pa.rc_vbr, S[1].pa.rc_vbr, q_cap / 1024, sg_on, hw_ts_on, dscp_tos);
	cfg_reload(now_s());
	qp_skip_cfg_init();

	{
		const char *e = getenv("RTSP_SENDER_THREAD");

		if (e && e[0] == '1') {
			if (pthread_mutex_init(&cl_mu, NULL) || sndq_init(&snd_q, SNDQ_FRAMES, SNDQ_BYTES)) LOG("sender thread: init failed, frames are sent inline\n");
			else if (pthread_create(&snd_th, NULL, snd_main, NULL)) LOG("sender thread: pthread_create failed, frames are sent inline\n");
			else { sndr_on = 1; LOG("tc100_rtsp: sender thread on (queue %d frames, %d KB)\n", SNDQ_FRAMES, SNDQ_BYTES / 1024); }
		}
	}
	if (pace_want > 0) {
		if (!sndr_on) {
			LOG("rtsp: RTSP_PACE_US requires RTSP_SENDER_THREAD=1; ignored\n");
		} else {
			struct timespec pa, pb;
			long dt_us;

			clock_gettime(CLOCK_MONOTONIC, &pa);
			rtsp_sleep_us(100);
			clock_gettime(CLOCK_MONOTONIC, &pb);
			dt_us = (long)((pb.tv_sec - pa.tv_sec) * 1000000L + (pb.tv_nsec - pa.tv_nsec) / 1000L);
			if (dt_us > 2000)
				LOG("rtsp: RTSP_PACE_US ignored (kernel lacks high-resolution timers, probe=%ld us)\n", dt_us);
			else {
				pace_us = pace_want > 2000 ? 2000 : pace_want;
				LOG("rtsp: UDP packet pacing %d us (hrtimer probe=%ld us)\n", pace_us, dt_us);
			}
		}
	}

	struct timespec t0;
	clock_gettime(CLOCK_MONOTONIC, &t0);
	unsigned long ncap = 0, ntot = 0;
	struct timespec tl = t0;
	double t_frame = 0;
	struct rtp_jit rtp_jit;
	memset(&rtp_jit, 0, sizeof rtp_jit);
#ifndef TC100_HOST_TEST
	double t_cap = now_s();
	double t_iter = t_cap;
	int dq_fail = 0;
	uint64_t ts_base_us = 0, ts_last_us = 0;
#endif
	long enc_us = 0, snd_us = 0, pp_us = 0, sub_us = 0;
	int np[2] = { 0, 0 }, na = 0, lossy[2] = { 0, 0 };
	time_t sec_last = 0;

	while (run) {
		fd_set fs, ws;
#ifndef TC100_HOST_TEST
		{
			double tn_ = now_s();

			if (tn_ - t_iter > 3.0) t_cap += tn_ - t_iter - 1.0;
			t_iter = tn_;
		}
		if (qb_s.dead) {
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

		{
			uint64_t nus = now_us64();

			lis_scan(nus / 1000);
			live_scan(nus / 1000);
			{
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
		cl_lock();
		{
			struct timespec tn;

			clock_gettime(CLOCK_MONOTONIC, &tn);
			if (tn.tv_sec - tl.tv_sec >= 5) {
				log_rotate(logfile, logmax);
				{ unsigned long dr = 0, drm = 0;
				  for (int k = 0; k < MAXCLI; k++) { dr += cl[k].dropped; if (cl[k].fd >= 0 && cl[k].si == 0) drm += cl[k].dropped; }
				  int sq_max = 0, sq_now = 0;
				  unsigned long sq_drop = 0;
				  static long thr_last;
				  long thr_us = snd_thr_us - thr_last;

				  if (sndr_on) sndq_stats(&snd_q, &sq_max, &sq_drop, &sq_now);
				  ct_cur[CT_QBUF_ERR] = qb_s.err;
				  LOG("STAT cap %lu enc %lu bytes %lu enc_ms %ld snd_ms %ld clients %d dropped %lu sub_enc %lu sub_bytes %lu rec %d pp_ms %ld sub_ms %ld snd_q %d snd_qdrop %lu snd_thr_ms %ld snd_wait %ld starts %lu pic_fail %lu enc_reopen %lu cap_stall %lu dq_err %lu sub_off %lu exit3 %lu jpeg %lu qbuf_err %lu jit_us %u jit_max %u\n",
				      ncap, S[0].nfr, S[0].nbytes, enc_us / 1000, snd_us / 1000, np[0] + np[1], dr, S[1].nfr, S[1].nbytes,
				      rec_active(), pp_us / 1000, sub_us / 1000, sq_max, sq_drop, thr_us / 1000, snd_wait_us / 1000,
				      ct_tot(CT_STARTS), ct_tot(CT_PIC_FAIL), ct_tot(CT_ENC_REOPEN), ct_tot(CT_CAP_STALL), ct_tot(CT_DQ_ERR),
				      ct_tot(CT_SUB_OFF), ct_tot(CT_EXIT3), n_jpeg, ct_tot(CT_QBUF_ERR), rtp_jit.ewma_us, rtp_jit.max_us);
				  n_jpeg = 0;
				  ct_save();
				  thr_last += thr_us; snd_wait_us = 0;
				  abr_tick(drm);
				  nc_tick((long)(tn.tv_sec - tl.tv_sec), S[0].nfr, S[0].nbytes);
				  {
					char sb[256];
					int sn = snprintf(sb, sizeof sb, "interval_s %ld\ncaptured %lu\nmain_bytes %lu\nsub_bytes %lu\nclients %d\ndropped %lu\nrtp_jit_us %u\nrtp_jit_max_us %u\n",
					                  (long)(tn.tv_sec - tl.tv_sec), ncap, S[0].nbytes, S[1].nbytes, np[0] + np[1], dr, rtp_jit.ewma_us, rtp_jit.max_us);

					if (sn > 0 && sn < (int)sizeof sb) wfile("/var/run/tc100_rtsp.stat", sb, (size_t)sn);
				  }
				  rtp_jit_reset_window(&rtp_jit);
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
		if (udpfd >= 0 && FD_ISSET(udpfd, &fs)) {
			unsigned char pk[2048];
			struct sockaddr_in from;
			socklen_t fl = sizeof from;
			int n = (int)recvfrom(udpfd, pk, sizeof pk, MSG_DONTWAIT, (struct sockaddr *)&from, &fl), best = -1;

			for (i = 0; n > 12 && i < MAXCLI; i++) {
				if (cl[i].fd < 0 || !cl[i].b_ok || cl[i].b_tcp || !cl[i].playing || cl[i].b_udp.sin_addr.s_addr != from.sin_addr.s_addr) continue;
				if (cl[i].b_udp.sin_port == from.sin_port) { best = i; break; }
				if (talk_nat && best < 0) best = i;
			}
			if (best >= 0) talk_rtp(best, pk, n, now_us64());
		}
		if (FD_ISSET(ls, &fs)) {
			struct sockaddr_in pa;
			socklen_t pl = sizeof pa;
			int s = accept(ls, (struct sockaddr *)&pa, &pl);

			if (s >= 0 && !net_allowed(ntohl(pa.sin_addr.s_addr))) { close(s); s = -1; }
			if (s >= 0) {
				i = accept_slot(pa.sin_addr.s_addr, nowt);
				if (i < 0) { close(s); }
				else {
					memset(&cl[i], 0, sizeof cl[i]);
					cl[i].fd = s; cl[i].last = cl[i].t_acc = mono_t(); cl[i].qprog = mono_t();
					cl[i].peer = pa.sin_addr.s_addr;
					fcntl(s, F_SETFL, fcntl(s, F_GETFL) | O_NONBLOCK);
					setsockopt(s, IPPROTO_TCP, TCP_NODELAY, &one, sizeof one);
					if (dscp_tos > 0) (void)setsockopt(s, IPPROTO_IP, IP_TOS, &dscp_tos, sizeof dscp_tos);
				}
			}
		}
		np[0] = np[1] = 0; na = 0; lossy[0] = lossy[1] = 0;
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
			if (cl[i].fd >= 0 && !cl[i].authed && t_cli - cl[i].t_acc > CLI_AUTH_S) {
				cli_end(&cl[i], "auth timeout (no authenticated request in %ld s, limit %d s)", (long)(t_cli - cl[i].t_acc), CLI_AUTH_S);
			}
			if (cl[i].fd >= 0 && !cl[i].playing && t_cli - cl[i].last > idle_s)
				cli_end(&cl[i], "keepalive timeout (not playing: no RTSP request for %ld s, limit %d s, announced timeout=%d)",
				        (long)(t_cli - cl[i].last), idle_s, SESS_TO_S);
			if (cl[i].fd >= 0 && cl[i].playing && !(cl[i].b_ok && !cl[i].v_set)) {
				np[cl[i].si]++; if (cl[i].a_ok) na++;
				if (!cl[i].tcp || ((const unsigned char *)&cl[i].peer)[0] == 127) lossy[cl[i].si] = 1;
			}
		}
		cl_unlock();
		if (nowt != sec_last) {
			int snd = 0;

			sec_last = nowt;
			{ int p = !access(priv_path, F_OK);
			  static int priv_first = 1;
			  if (priv_first) { priv_first = 0; if (!p && mask_hw != 0) priv_isp_set(0); }
			  if (p != priv_on) {
				LOG("privacy mode %s\n", p ? "on: black picture, no sound, no motion detection" : "off");
				priv_on = p;
				if (p) { priv_isp = priv_isp_set(1); priv_cpu = PRIV_CPU_FRAMES; }
				else if (priv_isp) { priv_isp = 0; priv_isp_set(0); }
			  } }
			{
				int lsi = S[1].on && !S[1].hevc ? 1 : !S[0].hevc ? 0 : -1;

				live_stream(lsi, lsi ? "sub" : "main", lsi >= 0 ? S[lsi].sps : NULL, lsi >= 0 ? S[lsi].sps_len : 0);
			}
			if (rec_mode == REC_MOTION && !access("/tmp/motion_detected", F_OK)) {
				unlink("/tmp/motion_detected");
				snd_pulse = nowt;
				snd_t = now_s();
			} else if (idle_fps && rec_mode != REC_MOTION) {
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
				if (++dq_fail >= 100) {
					LOG("capture: VIDIOC_DQBUF failed %d times in a row (%s): the video server stops (status 3)\n", dq_fail, strerror(errno));
					exit_code = 3; run = 0;
				} else usleep(10000);
				continue;
			  }
			  dq_fail = 0; }
			t_frame = t_cap = now_s();
			uint64_t cap_us = 0;
			if (hw_ts_on) {
				if ((b.flags & V4L2_BUF_FLAG_TIMESTAMP_MASK) == V4L2_BUF_FLAG_TIMESTAMP_MONOTONIC &&
				    (b.timestamp.tv_sec > 0 || b.timestamp.tv_usec > 0)) {
					cap_us = (uint64_t)b.timestamp.tv_sec * 1000000ULL + (uint64_t)b.timestamp.tv_usec;
				} else {
					clock_gettime(CLOCK_MONOTONIC, &t1);
					cap_us = (uint64_t)t1.tv_sec * 1000000ULL + (uint64_t)t1.tv_nsec / 1000ULL;
				}
			}
			unsigned char *cur = dm ? (unsigned char *)vb[b.index] : pf;
			unsigned char *sp = dm && hwsub ? (unsigned char *)vb[b.index] + flen : psub;
			if (!prime) {
				static double due;
				static int was_idle;
				double tq = t_frame, ev = md_tlast > snd_t ? md_tlast : snd_t, iv;
				int fr;

				if (md_since > ev) ev = md_since;
				{
					int ok = idle_when == IDLE_UNWATCHED ? np[0] + np[1] == 0 && live_count() == 0 :
						 idle_when == IDLE_NIGHT ? idle_night : md_on;

					fr = idle_fps_now(fps, idle_fps, idle_after, ok, rec_active() && rec_mode != REC_MOTION, tq, ev);
				}
				if ((fr < fps) != was_idle) {
					was_idle = fr < fps; due = 0;
					LOG("idle frame rate: %s\n", was_idle ? "lowered" : "back to the full rate");
					if (was_idle) LOG("idle frame rate: %d fps instead of %d\n", idle_fps, fps);
				}
				enc_rate = fr < cap_fps_now() ? fr : cap_fps_now();
				iv = 1.0 / fr;
				if (tq < due - iv * 0.3) {
					if (was_idle) md_frame(vb[b.index], tq);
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
				if (dm) qbuf_ret(&qb_s, fd, &b, "prime");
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
			night_enc_sync();
			rsi = rec_sub && S[1].on ? 1 : 0;
			for (k = 0; k < 2; k++) {
				struct strm *s = &S[k];

				if (!s->active || !s->enc || !free_enc) continue;
				struct fe_enc *fe = s->enc;

				if (s->idr_want) { s->idr_want = 0; fe_want_idr(s->enc); }
				fe_set_time(fe, (uint32_t)(uint64_t)(t_frame * 1000.0));
				{
					int was_fps = fe->fps_now;

					fe_set_fps(fe, enc_rate);
					if (fe->fps_now != was_fps)
						LOG("free encoder %s: capture rate %d fps (configured %d): %ld bytes per picture\n", s->name, fe->fps_now, fe->fps, (long)fe->rc.budget);
				}
				if (!k) md_enc_track((uint32_t)fe->rc.budget, !fe->rc.vbr);
				if (s->smart) {
					int fixed = (rec_mode != REC_OFF && k == rsi) || live_wants(k) || lossy[k];
					double last = md_tlast > snd_t ? md_tlast : snd_t;
					int was = fe->still;

					int moving = md_motion || t_frame - last <= 8.0;

					fe_set_still(fe, !fixed && md_on && !moving);
					if (was && !fe->still && !k && !moving) md_enc_restart();
				}
			}
			double tn = now_s();
			static double str_iv = 2.0, snap_iv = 10.0, t_fchk;
			static int bw = 0, snap_req = 0, qr = 0;
			static double t_qr;
			{ static int nc_first = 1; if (nc_first) { nc_first = 0; nc_mark(0); } }
			if (tn - t_fchk >= 0.25) {
				struct stat sb; time_t nw = time(NULL);

				t_fchk = tn;
				str_iv = !stat("/tmp/stream.jpg", &sb) && nw - sb.st_atime < 4 ? 0.25 : 2.0;
				snap_iv = !stat("/tmp/currentpic.cache.jpg", &sb) && nw - sb.st_atime < 4 ? 2.0 : 10.0;
				snap_req = !access("/tmp/snapshot_request", F_OK);
				bw = !access("/tmp/tc100_bw", F_OK); if (bw != bw_want) { bw_want = bw; tune_dirty = 1; style_switch(bw); nc_mark(1); }
				idle_night = bw;
				{ int qr_was = qr; qr = !access("/tmp/qr_scan", F_OK); if (qr_was && !qr) unlink("/tmp/qr-luma.y"); }
			}
			int d_luma = tn - t_luma >= 0.5, d_str = jpeg_ok && tn - t_str >= str_iv;
			int d_snap = jpeg_ok && (tn - t_snap >= snap_iv || snap_req);
			const struct strm *rs = &S[rsi];
			int thumb_due = jpeg_ok && rec_on && rs->active && rs->pa.gop &&
				(free_enc && rs->enc ? fe_next_idr(rs->enc) : rs->nsent % rs->pa.gop == 0);
			int d_qr = qr && tn - t_qr >= 1.0;
			int sub_made = S[1].active || d_str || thumb_due || d_qr;

			if (d_luma && !priv_stats_frozen()) {
				const unsigned char *sy = vb[b.index];
				unsigned sum = 0, ns = 0;
				char lb[16];
				int ln;

				{
					int sc = W / SW, xstep = 16 * sc;

					for (int y = 10; y < SH - 10; y += 16) {
						const unsigned char *row = sy + (y * sc) * W + 10 * sc;

						for (int x = 10; x < SW - 10; x += 16, row += xstep) { sum += *row; ns++; }
					}
				}
				ln = snprintf(lb, sizeof lb, "%u\n", ns ? sum / ns : 50);
				wfile("/tmp/cam_luma", lb, ln);
				t_luma = tn;
			}
			md_frame(vb[b.index], tn);
			cfg_reload(tn);
			osd_tick(); ispx_ae_report(tn);
			{ static double t_awb; if (tn - t_awb >= 0.5 && !priv_stats_frozen()) { t_awb = tn; post_awb_sample((const unsigned char *)vb[b.index] + W * H, bw); } }
			double t_pp0 = now_s(), t_pp1;
			int priv_paint = priv_cpu_paint();
			if (sub_made) {
				dirty_reset();
				if (dm && hwsub) post_sub(sp);
				else if (hwsub) post_sub_copy(sp, (unsigned char *)vb[b.index] + flen);
				else { sub_scale(vb[b.index], sp); post_sub(sp); }
				if (d_qr) { t_qr = tn; qr_dump(sp, (size_t)SW * SH); }
				post_overlay(sp, SW, SH, 0); if (bw && !bw_isp) memset(sp + SW * SH, 128, SW * SH / 2);
				if (priv_paint) priv_black(sp, SW, SH);
				if (dm && hwsub) dm_clean(sp, SW, SH, bw && !bw_isp);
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
			if (!dm) qbuf_ret(&qb_s, fd, &b, "copy");
			if (!hw_ts_on) {
				clock_gettime(CLOCK_MONOTONIC, &t1);
				cap_us = (uint64_t)t1.tv_sec * 1000000ULL + (uint64_t)t1.tv_nsec / 1000ULL;
			}
			ts = rtp_ts_from_us(cap_us, &ts_base_us, &ts_last_us);
			ts_us = ts_last_us;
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
						s->fails = row;
					}
					continue;
				}
				s->fails = 0;
				{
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
					if (len > 10 || idr) {
						kept = cache_add(s, d, len, ts, idr, own);
						{ struct timespec ta, tb; clock_gettime(CLOCK_MONOTONIC, &ta);
						PROF(4, emit_frame(k, d, len, ts, idr, tp));
						if (!k) rtp_jit_sample(&rtp_jit, ts_us, now_us64());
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
	nc_stop();
	for (int k = 1; k >= 0; k--) if (S[k].enc) p_close(S[k].enc);
	LOG("tc100_rtsp: stopped after %lu frames\n", ntot);
	ct_cur[CT_QBUF_ERR] = qb_s.err;
	if (exit_code == 3) ct_cur[CT_EXIT3]++;
	ct_save();
	return exit_code;
}
