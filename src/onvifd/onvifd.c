/* tc100-onvifd: free ONVIF daemon of the camera (replaces the closed binary bin/monvifd).
 *
 * One process, one select() loop, no thread, static buffers only (nothing grows while it runs):
 *   - WS-Discovery on UDP 3702 (multicast 239.255.255.250 joined on the Wi-Fi interface): Probe -> ProbeMatches,
 *     Resolve -> ResolveMatches, Hello at start, Bye on SIGTERM;
 *   - HTTP/1.1 SOAP 1.2 on ONVIF_PORT, one request per connection (Connection: close), at most 6 connections at
 *     once, 5 s to send the request, request limit 16 KB (larger: 413);
 *   - Device service (tds), Media (trt, ver10) and Media2 (tr2, ver20). Media2's profile carries the audio output and
 *     audio decoder configurations: that is the ONVIF backchannel that tc100_rtsp serves as track3 (Profile T, go2rtc,
 *     Home Assistant two-way audio);
 *   - WS-Security UsernameToken (PasswordDigest and PasswordText), same user and password as the RTSP server. The
 *     calls the ONVIF specification leaves open (GetSystemDateAndTime, GetServices, GetCapabilities,
 *     GetServiceCapabilities, GetWsdlUrl) need no credentials; the rest answers ter:NotAuthorized (HTTP 400).
 *     No password in user.pwd: no authentication, as the RTSP server.
 *   - TC100_NET_ALLOW (as src/httpfront): networks that may connect, 127/8 always, empty = no filter.
 * Events service: PullPoint subscriptions (max 4) for tns1:VideoSource/MotionAlarm and tns1:RuleEngine/CellMotionDetector/Motion, from the
 * motion file of tc100_rtsp (/tmp/rec_control, polled every 500 ms while a subscription exists, and once when one is created). A PullMessages with a Timeout stays pending (max 10 s) without
 * blocking the loop. Not implemented: PTZ, imaging, HTTP Digest, setters (answered with a fault).
 *
 * usage (the options of monvifd that controlscripts/onvif passes):
 *   tc100-onvifd -p PORT -w WEBPORT -wp http -r RTSPPORT -hwn NAME -vnn VENDOR -loc LOCATION -dn NAME -mod MODEL
 *                [-sp main-primary|sub-primary|main-only|sub-only]
 *                [-rp1 PATH -vw1 W -vh1 H -vc1 H264|H265 -vcb1 KBPS -fps1 N] [-en2 1 -rp2 ... -vw2 ... as 1]
 * Without -rp1 the streams come from rtspserver.conf / boot.conf (read at start, on SIGHUP, and when a settings file
 * changes: user.pwd is looked at before every authentication, all of them every 2 s; audit 2026-11-24 B1).
 * Paths can be moved for tests: ONVIFD_CONF_DIR, ONVIFD_SCALE_PARAM, ONVIFD_VERSION_FILE, ONVIFD_SERIAL_FILE,
 * ONVIFD_IFACE, ONVIFD_MAC_FILE, ONVIFD_IP, ONVIFD_DISCOVERY_PORT.
 *
 * Built like src/mqttd: musl cross compiler (Makefile). No sscanf, strtol, atoi or libm on purpose (historical uClibc
 * compatibility / no glibc 2.38 C2x redirects). Host build for the tests: make host
 */
#include "onvifd.h"

struct onvif_globals G;

const char *p_conf = "/mnt/config", *p_scale = "/sys/module/ak39_vi/parameters/main_scale",
	*p_version = "/mnt/VERSION", *p_serial = "/mnt/SerialNumber", *p_iface = "wlan0",
	*p_mac = NULL, *p_ip = NULL, *p_motion = "/tmp/rec_control";
int g_dport = 3702, rtsp_cli;

volatile sig_atomic_t g_term, g_hup;
int g_ufd = -1, g_lfd = -1;
unsigned g_seq, g_instance;
char g_ip[48];		/* address the request came to */
int g_ver2;		/* the Media2 service is being answered */
u_int32_t g_peer;	/* host order, set by process() for the request being answered */

static void on_term(int s) { (void)s; g_term = 1; }
static void on_hup(int s) { (void)s; g_hup = 1; }

static void set_str(const char *o, const char *v, char *d, size_t n, const char *flag)
{
	if (!strcmp(o, flag)) scpy(d, n, v);
}

/* [up-privdrop] -D UID:GID (PRIVDROP=1 in boot.conf, the start script passes it): after the sockets are bound and the
 * files that only root may read are open, give up root for good: setgroups(0), setgid, setuid, every call checked, and
 * root must not come back. Any failure aborts the daemon (a half-dropped process would be worse than none). The same
 * function, word for word, is in src/onvifd, src/whep and src/logfwd (tests/test_privdrop.py compares them). */
#include "../common/priv_drop.h"

int main(int argc, char **argv)
{
	int on = 1, i;
	const char *drop = NULL;
	struct sockaddr_in a;
	long long next_disc = 0, next_motion = 0, next_cfg = 0;
	char buf[96];
	struct stream *ex = G.ex;

	G.port = 8081; G.web_port = 80;
	scpy(G.web_proto, sizeof G.web_proto, "http");
	scpy(G.policy, sizeof G.policy, "main-primary");
	scpy(G.vendor, sizeof G.vendor, "Anyka"); scpy(G.hw, sizeof G.hw, "AK3918"); scpy(G.loc, sizeof G.loc, "Earth");
	scpy(G.dname, sizeof G.dname, "Teckin"); scpy(G.model, sizeof G.model, "TC100");
	p_conf = env_or("ONVIFD_CONF_DIR", p_conf);
	p_scale = env_or("ONVIFD_SCALE_PARAM", p_scale);
	p_version = env_or("ONVIFD_VERSION_FILE", p_version);
	p_serial = env_or("ONVIFD_SERIAL_FILE", p_serial);
	p_iface = env_or("ONVIFD_IFACE", p_iface);
	p_ip = env_or("ONVIFD_IP", NULL);
	p_motion = env_or("ONVIFD_MOTION_FILE", p_motion);
	g_dport = num_at(env_or("ONVIFD_DISCOVERY_PORT", "3702"), 3702);
	memset(G.ex, 0, sizeof G.ex);
	for (i = 1; i + 1 < argc; i += 2) {
		const char *o = argv[i], *v = argv[i + 1];
		struct stream *s = NULL;
		int slot = 0;

		if (!strcmp(o, "-D")) drop = v;
		else if (!strcmp(o, "-p")) G.port = num_at(v, 8081);
		else if (!strcmp(o, "-w")) G.web_port = num_at(v, 80);
		else if (!strcmp(o, "-r")) rtsp_cli = G.rtsp_port = num_at(v, 554);
		else if (!strcmp(o, "-wp")) scpy(G.web_proto, sizeof G.web_proto, !strcmp(v, "https") ? "https" : "http");
		else if (!strcmp(o, "-sp")) scpy(G.policy, sizeof G.policy, v);
		else if (!strcmp(o, "-hwn") || !strcmp(o, "-vnn") || !strcmp(o, "-loc") || !strcmp(o, "-dn") || !strcmp(o, "-mod")) {
			set_str(o, v, G.hw, sizeof G.hw, "-hwn"); set_str(o, v, G.vendor, sizeof G.vendor, "-vnn");
			set_str(o, v, G.loc, sizeof G.loc, "-loc"); set_str(o, v, G.dname, sizeof G.dname, "-dn");
			set_str(o, v, G.model, sizeof G.model, "-mod");
		} else if (!strncmp(o, "-rp", 3) || !strncmp(o, "-vw", 3) || !strncmp(o, "-vh", 3) || !strncmp(o, "-fps", 4) || !strncmp(o, "-en", 3) || !strncmp(o, "-vc", 3)) {
			size_t ol_ = strlen(o);

			slot = o[ol_ - 1] == '2' ? 1 : 0;
			s = &ex[slot];
			if (!strncmp(o, "-rp", 3)) { scpy(s->rp, sizeof s->rp, v); if (!s->name[0]) scpy(s->name, sizeof s->name, slot ? "SubStream" : "MainStream"); if (slot + 1 > G.nex) G.nex = slot + 1; }
			else if (!strncmp(o, "-vw", 3)) s->w = num_at(v, 0);
			else if (!strncmp(o, "-vh", 3)) s->h = num_at(v, 0);
			else if (!strncmp(o, "-vcb", 4)) s->kbps = num_at(v, 1000);
			else if (!strncmp(o, "-vc", 3)) s->codec = !strcmp(v, "H265") ? 2 : 0;
			else if (!strncmp(o, "-fps", 4)) s->fps = num_at(v, 15);
			else if (!strncmp(o, "-en", 3) && num_at(v, 0) == 0) { s->rp[0] = 0; }
		}
		/* anything else (monvifd options this program does not need): ignored */
	}
	if (G.nex && ex[0].rp[0] && ex[0].w && ex[0].h) {
		G.explicit_streams = 1;
		if (G.nex > 1 && !(ex[1].rp[0] && ex[1].w && ex[1].h)) G.nex = 1;
		for (i = 0; i < G.nex; i++) {
			if (ex[i].fps < 1) ex[i].fps = 15;
			if (ex[i].kbps < 1) ex[i].kbps = 1000;
			ex[i].gop = 30;
		}
	}
	/* hardware address: identity of the device */
	scpy(G.mac, sizeof G.mac, "00:00:00:00:00:00");
	if (!p_mac) {
		snprintf(buf, sizeof buf, "/sys/class/net/%s/address", p_iface);
		p_mac = strdup(env_or("ONVIFD_MAC_FILE", buf));
	}
	if (slurp(p_mac, buf, 40) >= 17) { buf[17] = 0; scpy(G.mac, sizeof G.mac, buf); }
	device_uuid();
	g_instance = (unsigned)time(NULL);
	cfg_poll(NCFG, 0);	/* the state of the settings files first, then what they say (a change in between is seen next time) */
	load_config();
	cfg_loaded = 1;
	parse_allow(getenv("TC100_NET_ALLOW"));

	signal(SIGTERM, on_term);
	signal(SIGINT, on_term);
	signal(SIGHUP, on_hup);
	signal(SIGPIPE, SIG_IGN);
	for (i = 0; i < MAXCONN; i++) cn[i].fd = -1;

	g_lfd = socket(AF_INET, SOCK_STREAM, 0);
	if (g_lfd < 0) return 1;
	setsockopt(g_lfd, SOL_SOCKET, SO_REUSEADDR, &on, sizeof on);
	memset(&a, 0, sizeof a);
	a.sin_family = AF_INET;
	a.sin_port = htons((uint16_t)G.port);
	if (bind(g_lfd, (struct sockaddr *)&a, sizeof a) || listen(g_lfd, 8)) {
		dprintf(2, "tc100-onvifd: cannot listen on port %d\n", G.port);
		return 1;
	}
	fcntl(g_lfd, F_SETFL, fcntl(g_lfd, F_GETFL) | O_NONBLOCK);

	g_ufd = socket(AF_INET, SOCK_DGRAM, 0);
	if (g_ufd >= 0) {
		setsockopt(g_ufd, SOL_SOCKET, SO_REUSEADDR, &on, sizeof on);
		memset(&a, 0, sizeof a);
		a.sin_family = AF_INET;
		a.sin_port = htons((uint16_t)g_dport);
		if (bind(g_ufd, (struct sockaddr *)&a, sizeof a)) {
			dprintf(2, "tc100-onvifd: no WS-Discovery (cannot bind UDP %d)\n", g_dport);
			close(g_ufd);
			g_ufd = -1;
		}
	}
	/* [up-privdrop] both sockets are bound and the settings are read once: from here on the daemon needs no root (the
	 * 2 s reload of the settings files and the motion file are group / world readable, see scripts/secret-modes.sh) */
	if (priv_drop(drop)) {
		dprintf(2, "tc100-onvifd: cannot drop root (-D %s): stopping\n", drop);
		return 1;
	}
	dprintf(2, "tc100-onvifd: ONVIF on port %d, %d stream(s), %s\n", G.port, G.nst, G.pass[0] ? "authentication on" : "no password set: open");

	while (!g_term) {
		fd_set rf;
		int mx = g_lfd, r;
		struct timeval tv = { 0, 500000 };
		long long t;

		if (g_hup) { g_hup = 0; cfg_poll(NCFG, 0); load_config(); }
		FD_ZERO(&rf);
		FD_SET(g_lfd, &rf);
		if (g_ufd >= 0) { FD_SET(g_ufd, &rf); if (g_ufd > mx) mx = g_ufd; }
		for (i = 0; i < MAXCONN; i++) if (cn[i].fd >= 0) { FD_SET(cn[i].fd, &rf); if (cn[i].fd > mx) mx = cn[i].fd; }
		r = select(mx + 1, &rf, NULL, NULL, &tv);
		t = now_ms();
		if (t >= next_cfg) { if (cfg_poll(NCFG, 1)) load_config(); next_cfg = t + 2000; }	/* B1: the settings files, every 2 s */
		if (r > 0) {
			if (FD_ISSET(g_lfd, &rf)) conn_accept();
			if (g_ufd >= 0 && FD_ISSET(g_ufd, &rf)) udp_in();
			for (i = 0; i < MAXCONN; i++) if (cn[i].fd >= 0 && FD_ISSET(cn[i].fd, &rf)) conn_read(&cn[i]);
		}
		subs_sweep(t);
		if (t >= next_motion && subs_any()) { motion_poll(); next_motion = t + 500; }	/* W7: no reader, no read */
		push_poll();
		for (i = 0; i < MAXCONN; i++) {
			struct sub *sb;

			if (cn[i].fd < 0 || !cn[i].pending) continue;
			sb = find_sub(cn[i].subid);
			if (!sb || t >= cn[i].pend_end || sb->reported != g_motion) pull_finish(&cn[i]);
		}
		for (i = 0; i < MAXCONN; i++) if (cn[i].fd >= 0 && t > cn[i].deadline) conn_close(&cn[i]);
		if (g_ufd >= 0 && t >= next_disc) {
			if (!g_joined || !g_hello) discovery_up();
			next_disc = t + 10000;
		}
	}
	if (g_hello) wsd_multicast("Bye");
	return 0;
}
