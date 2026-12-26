#include "rtsp_internal.h"

/* ---- audio: microphone (ALSA, via arecord) -> G.711 A-law -> RTP PT 8, 8 kHz mono, 20 ms per packet ----
 * arecord runs only while it is needed: an audio client plays, or the sound detection is on (level meter below). */
int audio_on;
pid_t aud_pid = -1;
static pid_t aud_dead = -1, aud_dead2 = -1;	/* arecord, and the ones stopped but not yet reaped (two close calls within a second) */
static time_t aud_dead_t, aud_dead2_t;
time_t aud_retry, aud_unneeded;
int aud_fd = -1, aud_tx;
static int aud_odd = -1, aud_gap;
static uint32_t aud_ts = 0x1234;
static uint64_t aud_last_us;	/* monotonic time of the last audio packet sent */
static int aud_resume;		/* the microphone was reopened after a gap: the next packet's timestamp skips it */
static unsigned char aud_buf[160 * 2];
static int aud_n;
/* item 11: RTSP_ALSA_DIRECT reads the microphone with the kernel's PCM ioctls (acap.c) instead of an arecord child;
 * RTSP_AUDIO_HPF / RTSP_AUDIO_AGC / RTSP_AUDIO_DUCK process the sound that leaves the camera (adsp.c). All on unless
 * set to 0 (validated on the camera, test-queue [audio-native]; the C default since AU-09). */
int aud_direct_cfg, aud_direct;
const char *aud_dev = "/dev/snd/pcmC0D0c";
struct adsp aud_dsp;
/* RTSP_AUDIO_AEC=1 (default 0): echo cancellation of the two-way audio (aec.c, apb.c, talk.c): the speaker is played by this
 * process, its samples are the reference, the microphone goes through the filter between the high-pass and the level control.
 * NULL: nothing of it runs. Needs the direct microphone (RTSP_ALSA_DIRECT, on unless 0). */
struct aec *aud_aec;

/* ---- sound level for the sound detection (the meter of the 2.x branch, libtc100fix, same file format) ----
 * When config/sound_detection.conf has ENABLE=1, the level file (-S, default /var/run/sound_level) is rewritten every
 * 0.25 s: "<epoch> <rms_dbfs> <peak_dbfs> <events> <last_event_epoch> <last_event_dbfs>", RMS and peak of the last
 * 0.25 s around the mean (no DC offset). An event is a second whose RMS reaches the threshold (dBFS, read every 10 s
 * from <file>.threshold, written by controlscripts/sound-detection; default -30): the daemon may poll slowly and still
 * count every loud second (MIN_LOUD_SECONDS). */
const char *snd_file = "/var/run/sound_level";
int snd_on;
static int snd_thr = -30, snd_last_db = -96;
static struct lvl snd_w, snd_s;
static unsigned long snd_events;
static long snd_last_ev;
static time_t snd_thr_read;
double snd_t;			/* time of the last sound event (now_s clock) */
time_t snd_pulse;		/* sound event for the motion recording (controlscripts/sound-detection) */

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

void snd_reload(void)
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
void aud_open(void)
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
void aud_close(void)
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

void aud_reap(void)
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

uint64_t now_us64(void)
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

void aud_pump(void)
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
