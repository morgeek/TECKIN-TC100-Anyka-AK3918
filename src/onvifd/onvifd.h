#ifndef ONVIFD_H
#define ONVIFD_H

#define _GNU_SOURCE
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <grp.h>
#include <ifaddrs.h>
#include <net/if.h>
#include <netinet/in.h>
#include <signal.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/select.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/time.h>
#include <sys/types.h>
#include <time.h>
#include <unistd.h>

#define REQ_MAX 16384		/* request (headers + body) */
#define OUT_MAX 24576		/* one answer */
#define MAXCONN 6
#define WSD_RATE 20	/* WS-Discovery answers per second (several controllers may scan at once) */
#define PERIP 4		/* connections at once from one address (an NVR may send a few requests in parallel) */
#define READ_MS 5000
#define MAXNET 16
#define SKEW_S 300
#define CLOCK_SET_MIN 1735689600L	/* 2025-01-01: before this the camera's clock is not set */
#define WSD_ADDR "239.255.255.250"
#define NCFG 5

#define NS_S "http://www.w3.org/2003/05/soap-envelope"
#define NSALL "xmlns:s=\"http://www.w3.org/2003/05/soap-envelope\" xmlns:tt=\"http://www.onvif.org/ver10/schema\" " \
	"xmlns:tds=\"http://www.onvif.org/ver10/device/wsdl\" xmlns:trt=\"http://www.onvif.org/ver10/media/wsdl\" " \
	"xmlns:tr2=\"http://www.onvif.org/ver20/media/wsdl\" xmlns:ter=\"http://www.onvif.org/ver10/error\" " \
	"xmlns:tev=\"http://www.onvif.org/ver10/events/wsdl\" xmlns:wsnt=\"http://docs.oasis-open.org/wsn/b-2\" xmlns:wstop=\"http://docs.oasis-open.org/wsn/t-1\" " \
	"xmlns:tns1=\"http://www.onvif.org/ver10/topics\" xmlns:wsa=\"http://www.w3.org/2005/08/addressing\" xmlns:xs=\"http://www.w3.org/2001/XMLSchema\""

#define MAXSUB 4
#define PULL_MAX_S 10		/* longest PullMessages wait (the connection stays pending, the loop never blocks) */

struct stream { char name[16]; char rp[16]; int w, h, codec, fps, kbps, gop; };

struct onvif_globals {
	int port, web_port, rtsp_port, explicit_streams;
	char web_proto[8], policy[16];
	char hw[48], vendor[48], loc[64], dname[64], model[48];
	char tz[64], user[64], pass[128], fw[64], serial[64], mac[20], uuid[48];
	int audio, talk, sub, mw, mh;
	struct stream st[2];
	int nst;
	struct stream ex[2];	/* from the command line */
	int nex;
};

enum { K_VSC, K_VEC, K_ASC, K_AEC, K_AOC, K_ADC };
enum { SV_DEVICE, SV_MEDIA, SV_MEDIA2, SV_EVENT, SV_SUB };

struct sub {
	int id;
	long long expire;
	int reported;		/* -1: next pull/push says Initialized */
	int is_push;		/* 0 = PullPoint, 1 = WS-BaseNotification Push */
	struct in_addr dst_ip;	/* push target IPv4 (private LAN or loopback only) */
	int dst_port;
	char dst_host[64];
	char dst_path[192];
};	/* id 0 = free */

struct conn {
	int fd, len, pending, subid;
	u_int32_t ip;
	long long deadline, pend_end;
	char rel[72];
	char buf[REQ_MAX + 2];
};

/* onvifd.c */
extern struct onvif_globals G;
extern const char *p_conf, *p_scale, *p_version, *p_serial, *p_iface, *p_mac, *p_ip, *p_motion;
extern int g_dport, rtsp_cli;
extern volatile sig_atomic_t g_term, g_hup;
extern int g_ufd, g_lfd;
extern unsigned g_seq, g_instance;
extern char g_ip[48];		/* address the request came to */
extern int g_ver2;		/* the Media2 service is being answered */
extern u_int32_t g_peer;	/* host order, set by process() for the request being answered */

/* onvif_config.c */
extern int cfg_loaded;
long long now_ms(void);
int num_at(const char *s, int dflt);
void scpy(char *d, size_t n, const char *s);
const char *env_or(const char *k, const char *d);
int slurp(const char *path, char *buf, int max);
void parse_allow(const char *s);
u_int32_t n2h(u_int32_t v);
int allowed(u_int32_t ip);
int cfg_poll(int nf, int retry);
void load_config(void);
int iface_ip(char *out, size_t n);
int iface_prefix(void);
void uuid_make(char *o, size_t n, uint32_t a, uint32_t b);
void device_uuid(void);
void xml_unescape(char *s);
int check_auth(const char *b, int n);

/* onvif_xml.c */
extern char ob[OUT_MAX];
extern int ol, oerr;
extern const char *g_wsa_action;
extern char g_wsa_rel[72];
void PS(const char *s);
void P(const char *fmt, ...);
void PX(const char *s);
void PXe(const char *tag, const char *s);
void scope_enc(const char *s);
void env_begin(void);
void env_end(void);
int fault(int sender, const char *sub1, const char *sub2, const char *reason);
const char *find_elem(const char *b, const char *end, const char *name, const char **attrs, int *alen, int *clen);
int get_text(const char *b, const char *end, const char *name, char *out, int on);
int body_action(const char *b, int n, char *act, int an, const char **rest);

/* onvif_services.c */
void scopes_text(char sep_is_space);
int op_device(const char *act, const char *b, const char *end);
int op_media(const char *act, const char *b, const char *end);
int op_media2(const char *act, const char *b, const char *end);

/* onvif_events.c */
extern struct sub subs[MAXSUB];
extern int g_motion, g_req_sub, g_defer_wait, g_defer_sub;
void motion_poll(void);
void subs_sweep(long long t);
int subs_any(void);
struct sub *find_sub(int id);
void emit_pull(struct sub *s);
void push_poll(void);
void cap_events(void);
int handle_soap(int svc, const char *b, int n);

/* onvif_net.c */
extern struct conn cn[MAXCONN];
extern int g_joined, g_hello;
void conn_close(struct conn *c);
void pull_finish(struct conn *c);
void conn_read(struct conn *c);
void conn_accept(void);
void wsd_multicast(const char *what);
void udp_in(void);
void discovery_up(void);

#endif
