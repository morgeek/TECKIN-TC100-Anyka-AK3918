#include "onvifd.h"

/* ---- HTTP ---- */

struct conn cn[MAXCONN];

static void send_all(int fd, const char *p, int n)
{
	struct timeval tv;
	int fl = fcntl(fd, F_GETFL);
	long long t0 = now_ms(), left;

	/* the accepted sockets are non-blocking (select loop): blocking again here, so that SO_SNDTIMEO bounds the send
	 * instead of an EAGAIN cutting an answer larger than the socket buffer (GetProfiles, Media2: up to 24 KB) */
	if (fl >= 0 && (fl & O_NONBLOCK)) fcntl(fd, F_SETFL, fl & ~O_NONBLOCK);
	while (n > 0) {	/* 3 s for the whole answer, not per send(): a peer trickling its ACKs cannot hold the loop longer */
		left = 3000 - (now_ms() - t0);
		if (left <= 0) return;
		if (left < 100) left = 100;
		tv.tv_sec = (time_t)(left / 1000); tv.tv_usec = (suseconds_t)(left % 1000 * 1000);
		setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &tv, sizeof tv);
		long w = send(fd, p, n, MSG_NOSIGNAL);

		if (w <= 0) {
			if (w < 0 && errno == EINTR) continue;
			return;
		}
		p += w;
		n -= (int)w;
	}
}

static void reply(int fd, int status, const char *ctype, const char *body, int blen)
{
	char h[256];
	const char *st = status == 200 ? "200 OK" : status == 400 ? "400 Bad Request" : status == 405 ? "405 Method Not Allowed" :
		status == 413 ? "413 Payload Too Large" : status == 503 ? "503 Service Unavailable" : "500 Internal Server Error";
	int hl = snprintf(h, sizeof h, "HTTP/1.1 %s\r\nContent-Type: %s\r\nContent-Length: %d\r\nConnection: close\r\n\r\n", st, ctype, blen);

	send_all(fd, h, hl);
	send_all(fd, body, blen);
}

void conn_close(struct conn *c)
{
	if (c->fd >= 0) close(c->fd);
	c->fd = -1;
	c->len = 0;
	c->pending = 0;
}

/* returns 1 when the connection stays open (a pending PullMessages) */
static int process(struct conn *c, int hdr_end, int clen)
{
	char *b = c->buf, path[128], method[8];
	struct sockaddr_in la;
	socklen_t ll = sizeof la;
	int i = 0, k = 0, st, svc;

	while (b[i] && b[i] != ' ' && k < 7) method[k++] = b[i++];
	method[k] = 0;
	while (b[i] == ' ') i++;
	k = 0;
	while (b[i] && b[i] != ' ' && b[i] != '\r' && k < 127) path[k++] = b[i++];
	path[k] = 0;
	if (!getsockname(c->fd, (struct sockaddr *)&la, &ll)) scpy(g_ip, sizeof g_ip, inet_ntoa(la.sin_addr));
	else scpy(g_ip, sizeof g_ip, "127.0.0.1");
	if (!strcmp(method, "GET") || !strcmp(method, "HEAD")) {
		reply(c->fd, 200, "text/plain", "tc100-onvifd\n", 13);
		return 0;
	}
	if (strcmp(method, "POST")) { reply(c->fd, 405, "text/plain", "", 0); return 0; }
	svc = strstr(path, "subscription") ? SV_SUB : strstr(path, "event") ? SV_EVENT : strstr(path, "media2") ? SV_MEDIA2 : strstr(path, "media") ? SV_MEDIA : SV_DEVICE;
	g_req_sub = 0;
	g_peer = c->ip;
	{
		const char *q = strstr(path, "id=");

		if (q) g_req_sub = num_at(q + 3, 0);
	}
	st = handle_soap(svc, b + hdr_end, clen);
	if (st == -1) {
		c->pending = 1;
		c->subid = g_defer_sub;
		memcpy(c->rel, g_wsa_rel, sizeof c->rel);	/* [p36-04] the wsa:RelatesTo of the late answer */
		c->pend_end = now_ms() + g_defer_wait * 1000LL;
		c->deadline = c->pend_end + 3000;
		return 1;
	}
	reply(c->fd, st, "application/soap+xml; charset=utf-8", ob, ol);
	return 0;
}

/* answer a pending PullMessages (change, timeout or vanished subscription) and close */
void pull_finish(struct conn *c)
{
	g_wsa_action = "http://www.onvif.org/ver10/events/wsdl/PullPointSubscription/PullMessagesResponse";
	memcpy(g_wsa_rel, c->rel, sizeof g_wsa_rel);
	g_wsa_rel[sizeof g_wsa_rel - 1] = 0;
	env_begin();
	emit_pull(find_sub(c->subid));
	env_end();
	reply(c->fd, oerr ? 500 : 200, "application/soap+xml; charset=utf-8", ob, ol);
	conn_close(c);
}

/* the value of a header (case-insensitive name incl. colon) in [h, h+n), or NULL */
static const char *hdr_val(const char *h, int n, const char *name)
{
	size_t l = strlen(name);

	for (const char *p = h; p + l < h + n; p++) {
		if ((p == h || p[-1] == '\n') && !strncasecmp(p, name, l)) {
			p += l;
			while (*p == ' ') p++;
			return p;
		}
	}
	return NULL;
}

void conn_read(struct conn *c)
{
	long r;
	char *he;

	if (c->pending) {	/* a pull is waiting: only a closed connection matters */
		char t[64];

		r = recv(c->fd, t, sizeof t, 0);
		if (r == 0 || (r < 0 && errno != EAGAIN && errno != EINTR)) conn_close(c);
		return;
	}
	r = recv(c->fd, c->buf + c->len, REQ_MAX + 1 - c->len, 0);

	if (r < 0) { if (errno == EAGAIN || errno == EINTR) return; conn_close(c); return; }
	if (r == 0) { conn_close(c); return; }
	c->len += (int)r;
	c->buf[c->len] = 0;
	he = strstr(c->buf, "\r\n\r\n");
	if (he) {
		int hdr_end = (int)(he - c->buf) + 4, clen = 0, need;
		const char *v = hdr_val(c->buf, hdr_end, "content-length:");

		if (v) clen = num_at(v, 0);
		if (v && clen > REQ_MAX - hdr_end) { reply(c->fd, 413, "text/plain", "", 0); conn_close(c); return; }
		need = hdr_end + clen;
		if (c->len >= need) {
			c->buf[need] = 0;
			if (!process(c, hdr_end, clen)) conn_close(c);
			return;
		}
	}
	if (c->len > REQ_MAX) { reply(c->fd, 413, "text/plain", "", 0); conn_close(c); }
}

void conn_accept(void)
{
	struct sockaddr_in pa;
	socklen_t pl = sizeof pa;
	int f = accept(g_lfd, (struct sockaddr *)&pa, &pl), i;

	if (f < 0) return;
	if (!allowed(n2h(pa.sin_addr.s_addr))) { close(f); return; }
	{	/* at most PERIP of the MAXCONN slots for one address (review 2026-11-12: six idle connections from one host
		 * held every slot); 127/8 (the health check) is not limited */
		u_int32_t ip = n2h(pa.sin_addr.s_addr);
		int same = 0;

		for (i = 0; i < MAXCONN; i++) if (cn[i].fd >= 0 && cn[i].ip == ip) same++;
		if ((ip >> 24) != 127 && same >= PERIP) { reply(f, 503, "text/plain", "", 0); close(f); return; }
	}
	for (i = 0; i < MAXCONN; i++) if (cn[i].fd < 0) break;
	if (i == MAXCONN) {
		reply(f, 503, "text/plain", "", 0);
		close(f);
		return;
	}
	fcntl(f, F_SETFL, fcntl(f, F_GETFL) | O_NONBLOCK);
	cn[i].fd = f;
	cn[i].ip = n2h(pa.sin_addr.s_addr);
	cn[i].len = 0;
	cn[i].pending = 0;
	cn[i].deadline = now_ms() + READ_MS;
}

/* ---- WS-Discovery ---- */

static void wsd_header(const char *action, const char *relates, const char *to)
{
	char id[48];

	g_seq++;
	uuid_make(id, sizeof id, (uint32_t)time(NULL) * 2654435761u ^ g_seq, (uint32_t)getpid() + g_seq * 7919u);
	ol = 0;	/* own envelope: the discovery namespaces */
	oerr = 0;
	P("<?xml version=\"1.0\" encoding=\"UTF-8\"?><s:Envelope xmlns:s=\"%s\" xmlns:a=\"http://schemas.xmlsoap.org/ws/2004/08/addressing\" "
	  "xmlns:d=\"http://schemas.xmlsoap.org/ws/2005/04/discovery\" xmlns:dn=\"http://www.onvif.org/ver10/network/wsdl\" "
	  "xmlns:tds=\"http://www.onvif.org/ver10/device/wsdl\"><s:Header><a:MessageID>urn:uuid:%s</a:MessageID>", NS_S, id);
	if (relates && relates[0]) PXe("a:RelatesTo", relates);	/* the peer's MessageID: escaped, it is not ours */
	P("<a:To>%s</a:To><a:Action>%s</a:Action><d:AppSequence InstanceId=\"%u\" MessageNumber=\"%u\"/></s:Header><s:Body>", to, action, g_instance, g_seq);
}

static void wsd_match(const char *wrap, const char *item, const char *ip)
{
	P("<d:%s><d:%s><a:EndpointReference><a:Address>%s</a:Address></a:EndpointReference><d:Types>dn:NetworkVideoTransmitter tds:Device</d:Types><d:Scopes>",
	  wrap, item, G.uuid);
	scopes_text(1);
	P("</d:Scopes><d:XAddrs>http://%s:%d/onvif/device_service</d:XAddrs><d:MetadataVersion>1</d:MetadataVersion></d:%s></d:%s>", ip, G.port, item, wrap);
}

static void wsd_send(const struct sockaddr_in *to)
{
	if (oerr) return;
	sendto(g_ufd, ob, ol, 0, (const struct sockaddr *)to, sizeof *to);
}

void wsd_multicast(const char *what)	/* Hello, Bye */
{
	struct sockaddr_in to;
	char ip[48];
	const char *act = !strcmp(what, "Hello") ? "http://schemas.xmlsoap.org/ws/2005/04/discovery/Hello" : "http://schemas.xmlsoap.org/ws/2005/04/discovery/Bye";

	if (g_ufd < 0 || !iface_ip(ip, sizeof ip)) return;
	memset(&to, 0, sizeof to);
	to.sin_family = AF_INET;
	to.sin_port = htons(3702);
	to.sin_addr.s_addr = inet_addr(WSD_ADDR);
	if (g_dport != 3702) to.sin_port = htons((uint16_t)g_dport);
	wsd_header(act, NULL, "urn:schemas-xmlsoap-org:ws:2005:04:discovery");
	if (!strcmp(what, "Hello")) {
		P("<d:Hello><a:EndpointReference><a:Address>%s</a:Address></a:EndpointReference><d:Types>dn:NetworkVideoTransmitter tds:Device</d:Types><d:Scopes>", G.uuid);
		scopes_text(1);
		P("</d:Scopes><d:XAddrs>http://%s:%d/onvif/device_service</d:XAddrs><d:MetadataVersion>1</d:MetadataVersion></d:Hello>", ip, G.port);
	} else {
		P("<d:Bye><a:EndpointReference><a:Address>%s</a:Address></a:EndpointReference></d:Bye>", G.uuid);
	}
	PS("</s:Body></s:Envelope>");
	wsd_send(&to);
}

void udp_in(void)
{
	static char buf[4097];
	struct sockaddr_in from;
	socklen_t fl = sizeof from;
	long n = recvfrom(g_ufd, buf, sizeof buf - 1, 0, (struct sockaddr *)&from, &fl);
	const char *end;
	char mid[64], ip[48];
	int s;
	struct sockaddr_in me;
	socklen_t ml = sizeof me;
	int is_probe, is_resolve;

	if (n <= 0 || n >= (long)sizeof buf - 1) return;
	buf[n] = 0;
	if (!allowed(n2h(from.sin_addr.s_addr))) return;
	end = buf + n;
	is_probe = find_elem(buf, end, "Probe", NULL, NULL, &s) != NULL;
	is_resolve = !is_probe && find_elem(buf, end, "Resolve", NULL, NULL, &s) != NULL;
	if (!is_probe && !is_resolve) return;
	/* a SOAP envelope only, and at most WSD_RATE answers a second (review 2026-11-12: a 7-byte "<Probe>" from a
	 * spoofed source got a 1 KB answer, a reflector inside the allowed networks) */
	if (!find_elem(buf, end, "Envelope", NULL, NULL, &s)) return;
	if (is_probe) {	/* a Types filter that is not ours: no answer */
		char ty[200];

		if (get_text(buf, end, "Types", ty, sizeof ty) && ty[0] && !strstr(ty, "NetworkVideoTransmitter") && !strstr(ty, "Device")) return;
	} else {
		char ad[96];
		const char *rv = find_elem(buf, end, "Resolve", NULL, NULL, &s);

		/* the first Address after the Resolve tag (its EndpointReference), not a wsa:ReplyTo/Address of the header,
		 * which comes before the Body. find_elem's length stops at the first child tag, so search up to the end */
		if (!rv) return;
		get_text(rv, end, "Address", ad, sizeof ad);
		if (strcmp(ad, G.uuid)) return;
	}
	{	/* counted here, once the message is one we answer: probes for other types do not use the budget */
		static long long win;
		static int cnt;
		long long t = now_ms();

		if (t - win >= 1000) { win = t; cnt = 0; }
		if (++cnt > WSD_RATE) return;
	}
	get_text(buf, end, "MessageID", mid, sizeof mid);
	xml_unescape(mid);	/* raw text of the datagram: decoded here, escaped again when echoed (wsd_header), so that a
				 * hostile "<" or "&" cannot reach our reply as markup */
	/* the address we have towards the sender: where the controller can reach us */
	s = socket(AF_INET, SOCK_DGRAM, 0);
	scpy(ip, sizeof ip, "127.0.0.1");
	if (s >= 0) {
		if (!connect(s, (struct sockaddr *)&from, sizeof from) && !getsockname(s, (struct sockaddr *)&me, &ml)) scpy(ip, sizeof ip, inet_ntoa(me.sin_addr));
		close(s);
	}
	if (p_ip && strcmp(ip, "127.0.0.1")) scpy(ip, sizeof ip, p_ip);
	wsd_header(is_probe ? "http://schemas.xmlsoap.org/ws/2005/04/discovery/ProbeMatches" : "http://schemas.xmlsoap.org/ws/2005/04/discovery/ResolveMatches",
		mid, "http://schemas.xmlsoap.org/ws/2004/08/addressing/role/anonymous");
	if (is_probe) wsd_match("ProbeMatches", "ProbeMatch", ip);
	else wsd_match("ResolveMatches", "ResolveMatch", ip);
	PS("</s:Body></s:Envelope>");
	wsd_send(&from);
}

int g_joined, g_hello;

/* join the group on the interface (the address may appear late: Wi-Fi), then say Hello once */
void discovery_up(void)
{
	char ip[48];
	struct ip_mreq mr;

	if (g_ufd < 0 || !iface_ip(ip, sizeof ip)) return;
	memset(&mr, 0, sizeof mr);
	mr.imr_multiaddr.s_addr = inet_addr(WSD_ADDR);
	mr.imr_interface.s_addr = inet_addr(ip);
	if (!g_joined && setsockopt(g_ufd, IPPROTO_IP, IP_ADD_MEMBERSHIP, &mr, sizeof mr) == 0) {
		unsigned char ttl = 1;

		setsockopt(g_ufd, IPPROTO_IP, IP_MULTICAST_IF, &mr.imr_interface, sizeof mr.imr_interface);
		setsockopt(g_ufd, IPPROTO_IP, IP_MULTICAST_TTL, &ttl, sizeof ttl);
		g_joined = 1;
	}
	if (!g_hello) { wsd_multicast("Hello"); g_hello = 1; }
}
