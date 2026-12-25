#include "onvifd.h"

/* ---- Events service: PullPoint subscriptions on the motion state tc100_rtsp writes ---- */

struct sub subs[MAXSUB];
static int g_subseq;
int g_motion;
static long g_motion_t;
int g_req_sub, g_defer_wait, g_defer_sub;	/* id in the request path; PullMessages left pending */

static int motion_read(void)	/* "1" in the file = motion */
{
	char b[8];
	int n = slurp(p_motion, b, sizeof b);

	return n > 0 && b[0] == '1';
}

void motion_poll(void)
{
	int m = motion_read();

	if (m != g_motion) { g_motion = m; g_motion_t = (long)time(NULL); }
}

void subs_sweep(long long t)
{
	for (int i = 0; i < MAXSUB; i++) if (subs[i].id && t >= subs[i].expire) subs[i].id = 0;
}

/* W7 (audit 2026-11-24): the motion file is read only while someone can be told (it was read twice a second for
 * nobody); a new subscription reads it at once (CreatePullPointSubscription), so its Initialized state is current */
int subs_any(void)
{
	for (int i = 0; i < MAXSUB; i++) if (subs[i].id) return 1;
	return 0;
}

struct sub *find_sub(int id)
{
	for (int i = 0; id && i < MAXSUB; i++) if (subs[i].id == id) return &subs[i];
	return NULL;
}

/* "PT10S", "PT1M30S", "PT1.5S" -> seconds; d when it is not such a duration */
static int dur_s(const char *s, int d)
{
	int tot = 0, n = 0, dg = 0;

	if (s[0] != 'P' || s[1] != 'T') return d;
	for (s += 2; *s; s++) {
		if (*s >= '0' && *s <= '9') { if (n < 100000) n = n * 10 + *s - '0'; dg = 1; }
		else if (*s == '.' && dg) { while (s[1] >= '0' && s[1] <= '9') s++; }
		else if (!dg) return d;
		else {
			/* n goes up to 999999: n * 3600 does not fit an int (found by tests/fuzz, "PT999999H" wrapped to a negative duration) */
			long long add = *s == 'H' ? (long long)n * 3600 : *s == 'M' ? (long long)n * 60 : *s == 'S' ? n : -1;

			if (add < 0) return d;
			tot = tot + add > 1000000 ? 1000000 : tot + (int)add;	/* no int overflow on "PT99999H99999H..."; callers clamp further */
			n = 0; dg = 0;
		}
	}
	return dg ? d : tot;
}

static void iso(long t, char *o, size_t n)
{
	time_t tt = (time_t)t;
	struct tm u;
	unsigned int y, mo, d, h, mi, se;

	gmtime_r(&tt, &u);
	y = (u.tm_year >= -1900 && u.tm_year <= 8099) ? (unsigned)(u.tm_year + 1900) : 1970u;
	mo = (unsigned)(u.tm_mon + 1) % 100u;
	d = (unsigned)u.tm_mday % 100u;
	h = (unsigned)u.tm_hour % 100u;
	mi = (unsigned)u.tm_min % 100u;
	se = (unsigned)u.tm_sec % 100u;
	snprintf(o, n, "%04u-%02u-%02uT%02u:%02u:%02uZ", y, mo, d, h, mi, se);
}

static long sub_term(const struct sub *s) { return (long)time(NULL) + (long)((s->expire - now_ms()) / 1000); }

/* the two notifications of the motion state: the video source alarm and the cell motion detector rule */
static void emit_motion_msgs(const char *op)
{
	char ut[32];

	iso(strcmp(op, "Initialized") ? g_motion_t : (long)time(NULL), ut, sizeof ut);
	for (int k = 0; k < 2; k++) {
		P("<wsnt:NotificationMessage><wsnt:Topic Dialect=\"http://www.onvif.org/ver10/tev/topicExpression/ConcreteSet\">%s</wsnt:Topic><wsnt:Message>"
		  "<tt:Message UtcTime=\"%s\" PropertyOperation=\"%s\"><tt:Source>", k ? "tns1:RuleEngine/CellMotionDetector/Motion" : "tns1:VideoSource/MotionAlarm", ut, op);
		if (k) PS("<tt:SimpleItem Name=\"VideoSourceConfigurationToken\" Value=\"VideoSourceConfig_1\"/><tt:SimpleItem Name=\"VideoAnalyticsConfigurationToken\" Value=\"VideoAnalyticsConfig_1\"/><tt:SimpleItem Name=\"Rule\" Value=\"MotionRule\"/>");
		else PS("<tt:SimpleItem Name=\"VideoSourceToken\" Value=\"VideoSource_1\"/>");
		P("</tt:Source><tt:Data><tt:SimpleItem Name=\"%s\" Value=\"%s\"/></tt:Data></tt:Message></wsnt:Message></wsnt:NotificationMessage>",
		  k ? "IsMotion" : "State", g_motion ? "true" : "false");
	}
}

/* PullMessagesResponse of a subscription (s may have vanished: nothing to report) */
void emit_pull(struct sub *s)
{
	char a[32], b[32];

	iso((long)time(NULL), a, sizeof a);
	iso(s ? sub_term(s) : (long)time(NULL), b, sizeof b);
	P("<tev:PullMessagesResponse><tev:CurrentTime>%s</tev:CurrentTime><tev:TerminationTime>%s</tev:TerminationTime>", a, b);
	if (s && s->reported != g_motion) {
		emit_motion_msgs(s->reported < 0 ? "Initialized" : "Changed");
		s->reported = g_motion;
	}
	PS("</tev:PullMessagesResponse>");
}

/* WS-BaseNotification Push: only http://<private-or-loopback-IPv4>[:PORT][/PATH], no DNS, no control chars */
static int is_private_ipv4(struct in_addr ip)
{
	const unsigned char *b = (const unsigned char *)&ip.s_addr;

	if (b[0] == 10) return 1;				/* 10.0.0.0/8 */
	if (b[0] == 172 && (b[1] & 0xf0) == 16) return 1;	/* 172.16.0.0/12 */
	if (b[0] == 192 && b[1] == 168) return 1;		/* 192.168.0.0/16 */
	if (b[0] == 169 && b[1] == 254) return 1;		/* 169.254.0.0/16 */
	/* [rc10] 127.0.0.0/8 only for the host tests (TC100_ONVIF_PUSH_LOOPBACK=1): on the camera a Subscribe must not make
	 * onvifd POST to its own local services (the web server, the RTSP server) */
	if (b[0] == 127) { const char *t = getenv("TC100_ONVIF_PUSH_LOOPBACK"); return t && t[0] == '1' && !t[1]; }
	return 0;
}

/* [rc10-predeploy] one of the camera's own addresses (LAN, WireGuard 10.99.x, ...): refused like 127.x, a Subscribe must not make
 * onvifd POST to the camera's own services through its LAN or tunnel address. Unknown (getifaddrs failed) = refused. */
static int is_own_ipv4(struct in_addr ip)
{
	struct ifaddrs *ifa, *i;
	int own = 0;

	if (((const unsigned char *)&ip.s_addr)[0] == 127) return 0;	/* 127/8: is_private_ipv4 decides */
	if (getifaddrs(&ifa) < 0) return 1;
	for (i = ifa; i && !own; i = i->ifa_next)
		if (i->ifa_addr && i->ifa_addr->sa_family == AF_INET &&
		    ((struct sockaddr_in *)(void *)i->ifa_addr)->sin_addr.s_addr == ip.s_addr) own = 1;
	freeifaddrs(ifa);
	return own;
}

static int parse_push_url(const char *url, struct sub *s)
{
	const char *p, *h_end, *path;
	char ip_s[32];
	int port = 80;
	size_t hl, pl;

	if (!url || strncmp(url, "http://", 7)) return 0;
	p = url + 7;
	for (const char *c = p; *c; c++) {
		unsigned char u = (unsigned char)*c;
		if (u <= 0x20 || u >= 0x7f) return 0;
	}
	h_end = p;
	while (*h_end && *h_end != ':' && *h_end != '/') h_end++;
	hl = (size_t)(h_end - p);
	if (!hl || hl >= sizeof ip_s) return 0;
	memcpy(ip_s, p, hl);
	ip_s[hl] = 0;
	if (!inet_aton(ip_s, &s->dst_ip) || !is_private_ipv4(s->dst_ip) || is_own_ipv4(s->dst_ip)) return 0;
	if (*h_end == ':') {
		const char *q = h_end + 1;
		long pv = 0;
		int dg = 0;

		while (*q >= '0' && *q <= '9' && dg < 6) { pv = pv * 10 + (*q++ - '0'); dg++; }
		if (!dg || pv < 1 || pv > 65535 || (*q && *q != '/')) return 0;
		port = (int)pv;
		path = *q ? q : "/";
	} else {
		path = *h_end ? h_end : "/";
	}
	pl = strlen(path);
	if (path[0] != '/' || pl >= sizeof s->dst_path) return 0;
	s->dst_port = port;
	if (port == 80) snprintf(s->dst_host, sizeof s->dst_host, "%s", ip_s);
	else snprintf(s->dst_host, sizeof s->dst_host, "%s:%d", ip_s, port);
	memcpy(s->dst_path, path, pl + 1);
	return 1;
}

/* Best-effort non-blocking HTTP POST of a SOAP Notify to one push consumer (capped at 300 ms) */
static void push_send(const struct sub *s, const char *body, int blen)
{
	int fd, fl, err = 0;
	socklen_t el = sizeof err;
	struct sockaddr_in dst;
	char hdr[512];
	int hlen, sent = 0;
	long long end = now_ms() + 300;

	fd = socket(AF_INET, SOCK_STREAM, 0);
	if (fd < 0) return;
	fl = fcntl(fd, F_GETFL, 0);
	if (fl >= 0) fcntl(fd, F_SETFL, fl | O_NONBLOCK);
	memset(&dst, 0, sizeof dst);
	dst.sin_family = AF_INET;
	dst.sin_port = htons((uint16_t)s->dst_port);
	dst.sin_addr = s->dst_ip;
	if (connect(fd, (struct sockaddr *)&dst, sizeof dst) < 0 && errno != EINPROGRESS) { close(fd); return; }
	for (;;) {
		fd_set wf;
		long long left = end - now_ms();
		struct timeval tv;

		if (left <= 0) { close(fd); return; }
		FD_ZERO(&wf);
		FD_SET(fd, &wf);
		tv.tv_sec = (long)(left / 1000);
		tv.tv_usec = (long)((left % 1000) * 1000);
		if (select(fd + 1, NULL, &wf, NULL, &tv) <= 0) { close(fd); return; }
		if (getsockopt(fd, SOL_SOCKET, SO_ERROR, &err, &el) < 0 || err) { close(fd); return; }
		break;
	}
	hlen = snprintf(hdr, sizeof hdr,
		"POST %s HTTP/1.1\r\nHost: %s\r\nContent-Type: application/soap+xml; charset=utf-8\r\n"
		"Content-Length: %d\r\nConnection: close\r\n\r\n",
		s->dst_path, s->dst_host, blen);
	if (hlen <= 0 || hlen >= (int)sizeof hdr) { close(fd); return; }
	while (sent < hlen + blen) {
		fd_set wf;
		long long left = end - now_ms();
		struct timeval tv;
		ssize_t w;

		if (left <= 0) break;
		FD_ZERO(&wf);
		FD_SET(fd, &wf);
		tv.tv_sec = (long)(left / 1000);
		tv.tv_usec = (long)((left % 1000) * 1000);
		if (select(fd + 1, NULL, &wf, NULL, &tv) <= 0) break;
		if (sent < hlen) w = send(fd, hdr + sent, (size_t)(hlen - sent), 0);
		else w = send(fd, body + (sent - hlen), (size_t)(blen - (sent - hlen)), 0);
		if (w <= 0) break;
		sent += (int)w;
	}
	close(fd);
}

void push_poll(void)
{
	for (int i = 0; i < MAXSUB; i++) {
		if (!subs[i].id || !subs[i].is_push || subs[i].reported == g_motion) continue;
		ol = 0;
		oerr = 0;
		PS("<?xml version=\"1.0\" encoding=\"UTF-8\"?>"
		   "<s:Envelope xmlns:s=\"http://www.w3.org/2003/05/soap-envelope\""
		   " xmlns:wsa=\"http://www.w3.org/2005/08/addressing\""
		   " xmlns:wsnt=\"http://docs.oasis-open.org/wsn/b-2\""
		   " xmlns:tt=\"http://www.onvif.org/ver10/schema\""
		   " xmlns:tns1=\"http://www.onvif.org/ver10/topics\">"
		   "<s:Header><wsa:Action s:mustUnderstand=\"1\">http://docs.oasis-open.org/wsn/bw-2/NotificationConsumer/Notify</wsa:Action></s:Header>"
		   "<s:Body><wsnt:Notify>");
		emit_motion_msgs(subs[i].reported < 0 ? "Initialized" : "Changed");
		PS("</wsnt:Notify></s:Body></s:Envelope>");
		if (!oerr) push_send(&subs[i], ob, ol);
		subs[i].reported = g_motion;
	}
}

#define TOPIC_DESC "<tt:MessageDescription IsProperty=\"true\"><tt:Source><tt:SimpleItemDescription Name=\"%s\" Type=\"tt:ReferenceToken\"/>%s</tt:Source>" \
	"<tt:Data><tt:SimpleItemDescription Name=\"%s\" Type=\"xs:boolean\"/></tt:Data></tt:MessageDescription>"

void cap_events(void)
{
	PS("<tev:Capabilities WSSubscriptionPolicySupport=\"true\" WSPullPointSupport=\"true\" WSPausableSubscriptionManagerInterfaceSupport=\"false\" "
	   "MaxNotificationProducers=\"4\" MaxPullPoints=\"4\" PersistentNotificationStorage=\"false\"/>");
}

static int op_events(int svc, const char *act, const char *b, const char *end)
{
	char v[48];
	struct sub *s;

	if (!strcmp(act, "GetServiceCapabilities")) { PS("<tev:GetServiceCapabilitiesResponse>"); cap_events(); PS("</tev:GetServiceCapabilitiesResponse>"); return 200; }
	if (svc == SV_EVENT) {
		if (!strcmp(act, "GetEventProperties")) {
			PS("<tev:GetEventPropertiesResponse><tev:TopicNamespaceLocation>http://www.onvif.org/onvif/ver10/topics/topicns.xml</tev:TopicNamespaceLocation>"
			   "<wsnt:FixedTopicSet>true</wsnt:FixedTopicSet><wstop:TopicSet><tns1:RuleEngine><tns1:CellMotionDetector><tns1:Motion wstop:topic=\"true\">");
			P(TOPIC_DESC, "VideoSourceConfigurationToken", "<tt:SimpleItemDescription Name=\"VideoAnalyticsConfigurationToken\" Type=\"tt:ReferenceToken\"/><tt:SimpleItemDescription Name=\"Rule\" Type=\"xs:string\"/>", "IsMotion");
			PS("</tns1:Motion></tns1:CellMotionDetector></tns1:RuleEngine><tns1:VideoSource><tns1:MotionAlarm wstop:topic=\"true\">");
			P(TOPIC_DESC, "VideoSourceToken", "", "State");
			PS("</tns1:MotionAlarm></tns1:VideoSource></wstop:TopicSet>"
			   "<wsnt:TopicExpressionDialect>http://www.onvif.org/ver10/tev/topicExpression/ConcreteSet</wsnt:TopicExpressionDialect>"
			   "<wsnt:TopicExpressionDialect>http://docs.oasis-open.org/wsn/t-1/TopicExpression/Concrete</wsnt:TopicExpressionDialect>"
			   "<tev:MessageContentFilterDialect>http://www.onvif.org/ver10/tev/messageContentFilter/ItemFilter</tev:MessageContentFilterDialect>"
			   "<tev:MessageContentSchemaLocation>http://www.onvif.org/onvif/ver10/schema/onvif.xsd</tev:MessageContentSchemaLocation></tev:GetEventPropertiesResponse>");
			return 200;
		}
		if (!strcmp(act, "CreatePullPointSubscription")) {
			int secs = 60, i;
			char a[32], tm[32];

			if (get_text(b, end, "InitialTerminationTime", v, sizeof v)) secs = dur_s(v, 60);
			if (secs < 5) secs = 5;
			if (secs > 3600) secs = 3600;
			subs_sweep(now_ms());
			for (i = 0; i < MAXSUB && subs[i].id; i++) ;
			if (i == MAXSUB) return fault(0, "ter:Action", "ter:TooManySubscriptions", "Too many pull point subscriptions");
			if (++g_subseq <= 0) g_subseq = 1;
			memset(&subs[i], 0, sizeof subs[i]);
			subs[i].id = g_subseq;
			subs[i].expire = now_ms() + secs * 1000LL;
			subs[i].reported = -1;
			motion_poll();		/* W7: not read while there was no subscription */
			iso((long)time(NULL), a, sizeof a);
			iso(sub_term(&subs[i]), tm, sizeof tm);
			P("<tev:CreatePullPointSubscriptionResponse><tev:SubscriptionReference><wsa:Address>http://%s:%d/onvif/subscription?id=%d</wsa:Address></tev:SubscriptionReference>"
			  "<wsnt:CurrentTime>%s</wsnt:CurrentTime><wsnt:TerminationTime>%s</wsnt:TerminationTime></tev:CreatePullPointSubscriptionResponse>", g_ip, G.port, subs[i].id, a, tm);
			return 200;
		}
		if (!strcmp(act, "Subscribe")) {
			int secs = 60, i, crl = 0;
			char a[32], tm[32], addr[256];
			const char *cr = find_elem(b, end, "ConsumerReference", NULL, NULL, &crl);
			struct sub cand;

			memset(&cand, 0, sizeof cand);
			if (!cr || !get_text(cr, end, "Address", addr, sizeof addr) || !parse_push_url(addr, &cand))
				return fault(1, "ter:InvalidArgs", "ter:InvalidFilter", "ConsumerReference must be an http:// LAN IPv4 address");
			if (get_text(b, end, "InitialTerminationTime", v, sizeof v)) secs = dur_s(v, 60);
			if (secs < 5) secs = 5;
			if (secs > 3600) secs = 3600;
			subs_sweep(now_ms());
			for (i = 0; i < MAXSUB && subs[i].id; i++) ;
			if (i == MAXSUB) return fault(0, "ter:Action", "ter:TooManySubscriptions", "Too many event subscriptions");
			if (++g_subseq <= 0) g_subseq = 1;
			cand.id = g_subseq;
			cand.expire = now_ms() + secs * 1000LL;
			cand.reported = -1;
			cand.is_push = 1;
			subs[i] = cand;
			motion_poll();
			iso((long)time(NULL), a, sizeof a);
			iso(sub_term(&subs[i]), tm, sizeof tm);
			P("<wsnt:SubscribeResponse><wsnt:SubscriptionReference><wsa:Address>http://%s:%d/onvif/subscription?id=%d</wsa:Address></wsnt:SubscriptionReference>"
			  "<wsnt:CurrentTime>%s</wsnt:CurrentTime><wsnt:TerminationTime>%s</wsnt:TerminationTime></wsnt:SubscribeResponse>", g_ip, G.port, subs[i].id, a, tm);
			return 200;
		}
		return 0;
	}
	if (strcmp(act, "PullMessages") && strcmp(act, "Renew") && strcmp(act, "Unsubscribe") && strcmp(act, "SetSynchronizationPoint")) return 0;
	s = find_sub(g_req_sub);
	if (!s) return fault(1, "ter:InvalidArgs", "ter:ResourceUnknown", "The subscription does not exist or has expired");
	if (!strcmp(act, "Unsubscribe")) { s->id = 0; PS("<wsnt:UnsubscribeResponse/>"); return 200; }
	if (!strcmp(act, "SetSynchronizationPoint")) { s->reported = -1; PS("<tev:SetSynchronizationPointResponse/>"); return 200; }
	if (!strcmp(act, "Renew")) {
		char a[32], tm[32];
		int secs = get_text(b, end, "TerminationTime", v, sizeof v) ? dur_s(v, 60) : 60;

		if (secs < 5) secs = 5;
		if (secs > 3600) secs = 3600;
		s->expire = now_ms() + secs * 1000LL;
		iso((long)time(NULL), a, sizeof a);
		iso(sub_term(s), tm, sizeof tm);
		P("<wsnt:RenewResponse><wsnt:TerminationTime>%s</wsnt:TerminationTime><wsnt:CurrentTime>%s</wsnt:CurrentTime></wsnt:RenewResponse>", tm, a);
		return 200;
	}
	{	/* PullMessages: answer now when there is something, else keep the connection until a change or the timeout */
		int wait = get_text(b, end, "Timeout", v, sizeof v) ? dur_s(v, 0) : 0;

		if (wait > PULL_MAX_S) wait = PULL_MAX_S;
		if (s->reported != g_motion || wait <= 0) { emit_pull(s); return 200; }
		g_defer_wait = wait;
		g_defer_sub = s->id;
		return -1;
	}
}

static int pre_auth(const char *act)
{
	return !strcmp(act, "GetSystemDateAndTime") || !strcmp(act, "GetServices") || !strcmp(act, "GetCapabilities") ||
		!strcmp(act, "GetServiceCapabilities") || !strcmp(act, "GetWsdlUrl");
}

/* one SOAP request; the answer (without HTTP header) is left in ob; returns the HTTP status */
/* the wsa:Action of the answer to an Events service request (WSDL output actions), or NULL */
static const char *events_action(const char *act)
{
	static const struct { const char *in, *out; } t[] = {
		{ "GetServiceCapabilities", "http://www.onvif.org/ver10/events/wsdl/EventPortType/GetServiceCapabilitiesResponse" },
		{ "GetEventProperties", "http://www.onvif.org/ver10/events/wsdl/EventPortType/GetEventPropertiesResponse" },
		{ "CreatePullPointSubscription", "http://www.onvif.org/ver10/events/wsdl/EventPortType/CreatePullPointSubscriptionResponse" },
		{ "Subscribe", "http://docs.oasis-open.org/wsn/bw-2/NotificationProducer/SubscribeResponse" },
		{ "PullMessages", "http://www.onvif.org/ver10/events/wsdl/PullPointSubscription/PullMessagesResponse" },
		{ "SetSynchronizationPoint", "http://www.onvif.org/ver10/events/wsdl/PullPointSubscription/SetSynchronizationPointResponse" },
		{ "Renew", "http://docs.oasis-open.org/wsn/bw-2/SubscriptionManager/RenewResponse" },
		{ "Unsubscribe", "http://docs.oasis-open.org/wsn/bw-2/SubscriptionManager/UnsubscribeResponse" },
	};

	for (unsigned i = 0; i < sizeof t / sizeof t[0]; i++) if (!strcmp(act, t[i].in)) return t[i].out;
	return NULL;
}

int handle_soap(int svc, const char *b, int n)
{
	char act[64];
	const char *rest = NULL, *end = b + n;
	int r = 0;

	g_wsa_action = NULL;
	g_wsa_rel[0] = 0;
	if (!body_action(b, n, act, sizeof act, &rest)) return fault(1, "ter:InvalidArgs", NULL, "Not a SOAP request");
	if (svc == SV_EVENT || svc == SV_SUB) {
		g_wsa_action = events_action(act);
		if (!g_wsa_action) g_wsa_action = "http://www.w3.org/2005/08/addressing/soap/fault";	/* only a fault can follow */
		if (!get_text(b, end, "MessageID", g_wsa_rel, sizeof g_wsa_rel)) g_wsa_rel[0] = 0;
	}
	if (!pre_auth(act) && !check_auth(b, n)) {
		dprintf(2, "tc100-onvifd: %s refused (not authorized)\n", act);
		return fault(1, "ter:NotAuthorized", NULL, "Sender not authorized");
	}
	env_begin();
	g_ver2 = svc == SV_MEDIA2;
	if (svc == SV_DEVICE) r = op_device(act, rest, end);
	else if (svc == SV_MEDIA) r = op_media(act, rest, end);
	else if (svc == SV_EVENT || svc == SV_SUB) r = op_events(svc, act, rest, end);
	else r = op_media2(act, rest, end);
	if (!r) return fault(0, "ter:ActionNotSupported", NULL, "Optional action not implemented");
	if (r == -1) return -1;	/* PullMessages left pending */
	if (r != 200) return r;	/* a fault replaced the output */
	env_end();
	if (oerr) return fault(0, "ter:Action", NULL, "Answer too large");
	return 200;
}
