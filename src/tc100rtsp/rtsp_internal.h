#ifndef RTSP_INTERNAL_H
#define RTSP_INTERNAL_H

#define _GNU_SOURCE
#include <arpa/inet.h>
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#ifndef TC100_HOST_TEST
#include <linux/videodev2.h>
#endif
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <pthread.h>
#include <signal.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <sys/resource.h>
#include <sys/select.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/uio.h>
#include <sys/wait.h>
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

#define SW 640		/* sub-stream, stored in the V4L2 buffer after the main picture */
#define SH 360
#define MAXCLI 4
#define CLI_AUTH_S 30		/* a connection that never completes an authenticated request (OPTIONS alone does not count) */
#define CLI_IDLE_S 60		/* an authenticated client that does not play and sends nothing */
#define CLI_UDP_S 90		/* a UDP client (it plays or not) that sends no accepted request for this long: RTCP over UDP is not read */
#define SESS_TO_S 60		/* announced in the SETUP reply, "Session: <id>;timeout=60" (RFC 2326: the client must send a request within it) */
#define STR_(x) #x
#define STR(x) STR_(x)
#define RTP_PAYLOAD 1400
#define CACHE_MAX (1536 * 1024)
#define CACHE_MAX_SUB (384 * 1024)
#define CACHE_FRAMES 128
#define QMAX_DEF (384 * 1024)	/* per-client output queue limit: about 2 s at 1.6 Mbit/s (was 768 KB; RTSP_QMAX=768 restores it) */
#define QMIN (64 * 1024)	/* what a drained queue is cut back to (at least) */
#ifndef CONF
#define CONF "/mnt/config/"
#endif

#define LOG(...) do { char _b[512]; int _n = snprintf(_b, sizeof _b, __VA_ARGS__); \
	_n = _n > (int)sizeof _b - 1 ? (int)sizeof _b - 1 : _n; if (_n > 0) (void)!write(2, _b, _n); } while (0)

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

#define NT(s, b) ((s)->hevc ? ((b) >> 1) & 63 : (b) & 31)
#define HAVE_PS(s) ((s)->sps_len && (s)->pps_len && (!(s)->hevc || (s)->vps_len))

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

#define IDLE_STILL 0
#define IDLE_UNWATCHED 1
#define IDLE_NIGHT 2

#define PRIV_CPU_FRAMES 6
#define MD_GW 64
#define MD_GH 36
#define SNDQ_FRAMES 48
#define SNDQ_BYTES (768 * 1024)

/* tc100_rtsp.c */
extern int W, H;
extern int (*p_set_br)(void *, int);
extern int dbg_on, free_enc;
extern unsigned enc_gen;
extern struct strm S[2];
extern const uint32_t SSRC;

static inline void want_idr(int si) { if (si == 0 || si == 1) S[si].idr_want = 1; }

static inline void rtsp_sleep_us(int us)
{
	struct timespec req = { 0, (long)us * 1000L };

#ifdef __linux__
	clock_nanosleep(CLOCK_MONOTONIC, 0, &req, NULL);
#else
	nanosleep(&req, NULL);
#endif
}

double now_s(void);
time_t mono_t(void);
void wfile(const char *name, const void *d, size_t n);
int atoi_(const char *s);
void sscanf_4(const char *s, int *o);
int num(const char *s);
int cfg_get(const char *file, const char *sec, const char *key, char *out, int n);
int truthy(const char *v);
int cfg_flag(const char *file, const char *key);
int cfg_num(const char *file, const char *key, int def);
void dclean(void *a, unsigned long n);

/* rtsp_isp.c */
extern int p_tune, p_bri, p_con, p_sat, hue_cfg, bw_want, bw_isp, priv_on, priv_isp, priv_cpu;
extern int mask_hw, nr_now, sharp_now, sensor_fps_want, stream_fps, tune_dirty;
extern const char *priv_path;
void post_apply(void);
void ispx_apply(void);
int priv_isp_set(int on);
int priv_cpu_paint(void);
int priv_stats_frozen(void);
int cap_fps_now(void);
void style_switch(int night);
void ispx_ae_report(double tn);
void osd_tick(void);
void post_awb_sample(const unsigned char *uv, int bw);
void post_copy(unsigned char *dst, const unsigned char *src);
void post_inplace(unsigned char *p);
void post_sub_copy(unsigned char *dst, const unsigned char *src);
void post_sub(unsigned char *p);
void dirty_reset(void);
void dm_clean(unsigned char *p, int w, int h, int bw);
void priv_black(unsigned char *p, int w, int h);
void post_overlay(unsigned char *p, int w, int h, int main_pic);
int awb_poll_off(void);

/* rtsp_auth.c */
extern char au_user[64], au_pass[128];
extern int au_on, perip_max, no_exempt;
int b64(char *o, const unsigned char *d, int n);
void au_rand_init(void);
void au_nonce(char *out);
int auth_ok(const char *req, const char *method, const char *url, const char *nonce);
int ip_exempt(uint32_t ip_net);
int fail_locked(uint32_t ip, time_t t);
void fail_note(uint32_t ip, time_t t);
void net_init(void);
int net_allowed(uint32_t ip);

/* rtsp_proto.c */
extern struct cli cl[MAXCLI];
extern int sndr_on, udpfd, talk_nat, talk_cfg;
extern pthread_mutex_t cl_mu;
extern pthread_t snd_th;
extern struct sndq snd_q;
extern unsigned long snd_seq;
extern volatile long snd_thr_us;
extern long snd_wait_us;
extern uint16_t srv_rtp;
extern int q_cap, qburst_on, qtrim_on, sg_on, pace_us;
extern int idle_s, idle_udp_s;
int next_nal(const unsigned char *d, int n, int from, int *len);
void learn_params(struct strm *st, const unsigned char *d, int n);
void cache_reset(struct strm *s);
int cache_add(struct strm *s, const unsigned char *d, int len, uint32_t ts, int idr, unsigned char *own);
void cl_lock(void);
void cl_unlock(void);
void cli_end(struct cli *c, const char *fmt, ...) __attribute__((format(printf, 2, 3)));
int qfree(struct cli *c);
int qsend(struct cli *c, const void *p, int n);
void qtrim(struct cli *c, time_t now);
int qflush(struct cli *c);
void *snd_main(void *arg);
void emit_frame(int si, const unsigned char *d, int n, uint32_t ts, int idr, const struct nal_tab *tab);
const char *hdr(const char *req, const char *name, char *o, int osz);
int accept_slot(uint32_t ip, time_t nowt);
void cli_read(struct cli *c);
#ifdef TC100_HOST_TEST
void rtp_test_feed(void);
#endif

/* rtsp_audio.c */
extern int audio_on, aud_fd, aud_tx, aud_direct_cfg, aud_direct;
extern pid_t aud_pid;
extern time_t aud_retry, aud_unneeded;
extern const char *aud_dev, *snd_file;
extern struct adsp aud_dsp;
extern struct aec *aud_aec;
extern int snd_on;
extern double snd_t;
extern time_t snd_pulse;
void snd_reload(void);
void aud_open(void);
void aud_close(void);
void aud_reap(void);
uint64_t now_us64(void);
void aud_pump(void);

/* rtsp_motion.c */
extern int md_on, md_motion, md_enc_on, idle_fps, idle_after, idle_when, idle_night;
extern double md_tlast, md_since;
void md_reload(int conf_changed, int zones_changed);
void md_filter_reload(void);
void md_frame(const unsigned char *sy, double tn);
void md_enc_restart(void);
void md_enc_track(uint32_t budget, int cbr);
void md_enc_frame(uint32_t len, int idr, double tn);

/* rtsp_night.c */
extern int abr_on, abr_cur, abr_base, abr_min, night_kbps_now;
extern void *abr_enc;
extern unsigned abr_gen;
void abr_tick(unsigned long dropped);
void nc_ae_note(int gain, int lumi, int exp);
void nc_mark(int change);
void nc_tick(long secs, unsigned long frames, unsigned long bytes);
void nc_stop(void);
void night_enc_sync(void);

#endif
