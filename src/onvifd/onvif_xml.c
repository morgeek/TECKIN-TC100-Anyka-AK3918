#include "onvifd.h"

/* ---- output buffer ---- */

char ob[OUT_MAX];
int ol, oerr;

/* [p36-04] WS-Addressing of the Events service answers: ONVIF Core 9.1 uses WS-Addressing for the event messages, and
 * strict clients (some NVRs) match an answer by its wsa:Action and wsa:RelatesTo. Set by handle_soap / pull_finish for
 * the Events service only (the other services answer as before); NULL = no header. */
const char *g_wsa_action;
char g_wsa_rel[72];

void PS(const char *s)
{
	size_t l = strlen(s);

	if (oerr || ol + (int)l >= OUT_MAX) { oerr = 1; return; }
	memcpy(ob + ol, s, l);
	ol += (int)l;
}

void P(const char *fmt, ...)
{
	va_list ap;
	int n;

	if (oerr) return;
	va_start(ap, fmt);
	n = vsnprintf(ob + ol, OUT_MAX - ol, fmt, ap);
	va_end(ap);
	if (n < 0 || n >= OUT_MAX - ol) { oerr = 1; return; }
	ol += n;
}

void PX(const char *s)	/* escaped text */
{
	for (; *s; s++) {
		switch (*s) {
		case '&': PS("&amp;"); break;
		case '<': PS("&lt;"); break;
		case '>': PS("&gt;"); break;
		case '"': PS("&quot;"); break;
		case '\'': PS("&apos;"); break;
		default:
			if ((unsigned char)*s >= 32 && ol + 1 < OUT_MAX) ob[ol++] = *s;
		}
	}
}

void PXe(const char *tag, const char *s)	/* <tag>escaped s</tag> */
{
	P("<%s>", tag);
	PX(s);
	P("</%s>", tag);
}

/* onvif:// scope items, text percent-encoded */
void scope_enc(const char *s)
{
	for (; *s; s++) {
		if ((*s >= 'a' && *s <= 'z') || (*s >= 'A' && *s <= 'Z') || (*s >= '0' && *s <= '9') || *s == '.' || *s == '-' || *s == '_')
			P("%c", *s);
		else
			P("%%%02X", (unsigned char)*s);
	}
}

void env_begin(void)
{
	ol = 0;
	oerr = 0;
	PS("<?xml version=\"1.0\" encoding=\"UTF-8\"?><s:Envelope " NSALL ">");
	if (g_wsa_action) {
		P("<s:Header><wsa:Action s:mustUnderstand=\"1\">%s</wsa:Action>", g_wsa_action);
		if (g_wsa_rel[0]) PXe("wsa:RelatesTo", g_wsa_rel);
		PS("</s:Header>");
	}
	PS("<s:Body>");
}

void env_end(void) { PS("</s:Body></s:Envelope>"); }

/* a fault replaces whatever was written. sub2 may be NULL. */
int fault(int sender, const char *sub1, const char *sub2, const char *reason)
{
	if (g_wsa_action) g_wsa_action = "http://www.w3.org/2005/08/addressing/soap/fault";
	env_begin();
	P("<s:Fault><s:Code><s:Value>s:%s</s:Value><s:Subcode><s:Value>%s</s:Value>", sender ? "Sender" : "Receiver", sub1);
	if (sub2) P("<s:Subcode><s:Value>%s</s:Value></s:Subcode>", sub2);
	P("</s:Subcode></s:Code><s:Reason><s:Text xml:lang=\"en\">");
	PX(reason);
	PS("</s:Text></s:Reason></s:Fault>");
	env_end();
	return sender ? 400 : 500;
}

/* ---- XML reading: bounded, text content only ---- */

/* first element with local name `name` (prefix ignored) in [b, end): returns its text start, sets the length of the
 * text (up to the next '<') and the attribute text */
const char *find_elem(const char *b, const char *end, const char *name, const char **attrs, int *alen, int *clen)
{
	size_t nl = strlen(name);

	for (const char *p = b; p < end; p++) {
		const char *q, *s, *a, *c;

		if (*p != '<') continue;
		q = p + 1;
		if (q >= end || *q == '/' || *q == '!' || *q == '?') continue;
		s = q;
		while (q < end && *q != ' ' && *q != '>' && *q != '/' && *q != '\t' && *q != '\r' && *q != '\n') {
			if (*q == ':') s = q + 1;
			q++;
		}
		if ((size_t)(q - s) != nl || memcmp(s, name, nl)) continue;
		a = q;
		while (a < end && *a != '>') a++;
		if (a >= end) return NULL;
		if (attrs) { *attrs = q; *alen = (int)(a - q); }
		if (a > q && a[-1] == '/') { *clen = 0; return a + 1; }
		a++;
		c = a;
		while (c < end && *c != '<') c++;
		*clen = (int)(c - a);
		return a;
	}
	return NULL;
}

/* the text of an element, trimmed, into out (empty when absent); returns 1 when the element exists */
int get_text(const char *b, const char *end, const char *name, char *out, int on)
{
	int cl;
	const char *t = find_elem(b, end, name, NULL, NULL, &cl);

	out[0] = 0;
	if (!t) return 0;
	while (cl && (*t == ' ' || *t == '\r' || *t == '\n' || *t == '\t')) { t++; cl--; }
	while (cl && (t[cl - 1] == ' ' || t[cl - 1] == '\r' || t[cl - 1] == '\n' || t[cl - 1] == '\t')) cl--;
	if (cl >= on) cl = on - 1;
	memcpy(out, t, cl);
	out[cl] = 0;
	return 1;
}

/* local name of the first element inside <Body>; *rest = just after its tag name */
int body_action(const char *b, int n, char *act, int an, const char **rest)
{
	const char *end = b + n, *p = b;

	for (;;) {
		const char *q, *s;

		while (p < end && *p != '<') p++;
		if (p >= end) return 0;
		q = p + 1;
		if (q < end && (*q == '/' || *q == '!' || *q == '?')) { p++; continue; }
		s = q;
		while (q < end && *q != ' ' && *q != '>' && *q != '/' && *q != '\t' && *q != '\r' && *q != '\n') {
			if (*q == ':') s = q + 1;
			q++;
		}
		if (q - s == 4 && !memcmp(s, "Body", 4)) { p = q; break; }
		p = q;
	}
	while (p < end && *p != '>') p++;
	if (p >= end || p[-1] == '/') return 0;
	for (;;) {
		const char *q, *s;

		while (p < end && *p != '<') p++;
		if (p >= end) return 0;
		q = p + 1;
		if (q < end && (*q == '/' || *q == '!' || *q == '?')) { if (*q == '/') return 0; p++; continue; }
		s = q;
		while (q < end && *q != ' ' && *q != '>' && *q != '/' && *q != '\t' && *q != '\r' && *q != '\n') {
			if (*q == ':') s = q + 1;
			q++;
		}
		if (q - s <= 0 || q - s >= an) return 0;
		memcpy(act, s, q - s);
		act[q - s] = 0;
		*rest = q;
		return 1;
	}
}
