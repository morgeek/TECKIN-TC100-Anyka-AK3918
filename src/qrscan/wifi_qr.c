/* wifi_qr.c: strict parser of the "WIFI:" QR payload (see wifi_qr.h for the grammar and the refusals). */
#include <stdio.h>
#include <string.h>
#include "wifi_qr.h"

void wifi_qr_wipe(void *p, size_t n)
{
	volatile unsigned char *v = p;

	while (n--) *v++ = 0;
}

/* a[0..n) equals the upper-case word b, ignoring the case of a */
static int word_is(const unsigned char *a, size_t n, const char *b)
{
	size_t i;

	if (strlen(b) != n) return 0;
	for (i = 0; i < n; i++) {
		unsigned c = a[i];

		if (c >= 'a' && c <= 'z') c -= 'a' - 'A';
		if (c != (unsigned char)b[i]) return 0;
	}
	return 1;
}

/* no double quote, backslash or control byte (wpa_supplicant.conf, wifi.txt and the shell readers cannot hold them) */
static int bytes_ok(const unsigned char *s, size_t n)
{
	size_t i;

	for (i = 0; i < n; i++)
		if (s[i] < 0x20 || s[i] == 0x7f || s[i] == '"' || s[i] == '\\') return 0;
	return 1;
}

enum { T_NONE, T_OPEN, T_WPA, T_SAE, T_WEP, T_EAP, T_OTHER };

static int t_kind(const unsigned char *v, size_t n)
{
	size_t i;

	if (!n || word_is(v, n, "NOPASS")) return T_OPEN;
	if (word_is(v, n, "WPA") || word_is(v, n, "WPA2")) return T_WPA;
	if (word_is(v, n, "SAE") || word_is(v, n, "WPA3")) return T_SAE;
	if (n >= 3 && word_is(v, 3, "WEP")) return T_WEP;
	for (i = 0; i + 3 <= n; i++)
		if (word_is(v + i, 3, "EAP")) return T_EAP;
	return T_OTHER;
}

int wifi_qr_parse(const unsigned char *p, size_t len, struct wifi_qr *out)
{
	unsigned char val[WQ_MAX_PAYLOAD], key[8];
	size_t i, klen, vlen, slen = 0, plen = 0;
	int have_t = 0, have_s = 0, have_p = 0, have_h = 0, kind = T_NONE, rc = WQ_REFUSED;
	const char *why = 0;

	memset(out, 0, sizeof *out);
	if (!p || len < 5 || !word_is(p, 5, "WIFI:")) return WQ_NOT_WIFI;
	if (len > WQ_MAX_PAYLOAD) { why = "code longer than 200 bytes"; goto done; }
	i = 5;
	while (i < len) {
		int q_first = 0, q_last = 0;

		if (p[i] == ';') {	/* the empty field ";;" ends the code: only blanks may follow */
			for (i++; i < len; i++)
				if (p[i] != '\r' && p[i] != '\n' && p[i] != ' ') { why = "data after the end of the code"; goto done; }
			break;
		}
		klen = 0;
		while (i < len && p[i] != ':') {
			unsigned c = p[i];

			if (klen >= sizeof key - 1 || !((c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9'))) {
				why = "malformed field"; goto done;
			}
			key[klen++] = p[i++];
		}
		if (i >= len || !klen) { why = "malformed field"; goto done; }
		i++;	/* the ':' */
		vlen = 0;
		while (i < len && p[i] != ';') {
			unsigned char c = p[i];
			int esc = 0;

			if (c == '\\') {
				if (i + 1 >= len) { why = "lone backslash at the end"; goto done; }
				c = p[++i];
				esc = 1;
			}
			if (!vlen) q_first = c == '"' && !esc;
			q_last = c == '"' && !esc;
			val[vlen++] = c;	/* vlen < len <= WQ_MAX_PAYLOAD */
			i++;
		}
		if (i < len) i++;	/* the ';' that ends the field (a last field without it is accepted) */
		if (q_first && q_last && vlen >= 2) {	/* S:"1234": the quotes are not part of the value */
			memmove(val, val + 1, vlen - 2);
			vlen -= 2;
		}
		if (klen != 1) continue;	/* longer keys (EAP fields...): ignored */
		switch (key[0]) {
		case 'T': case 't':
			if (have_t++) { why = "duplicate field"; goto done; }
			kind = t_kind(val, vlen);
			break;
		case 'S': case 's':
			if (have_s++) { why = "duplicate field"; goto done; }
			if (!vlen) { why = "no network name"; goto done; }
			if (vlen > WQ_SSID_MAX) { why = "network name longer than 32 bytes"; goto done; }
			memcpy(out->ssid, val, vlen);
			slen = vlen;
			break;
		case 'P': case 'p':
			if (have_p++) { why = "duplicate field"; goto done; }
			if (vlen > WQ_PSK_MAX) { why = "password must be 8-63 characters"; goto done; }
			memcpy(out->psk, val, vlen);
			plen = vlen;
			break;
		case 'H': case 'h':	/* hidden network: wifi-txt.sh writes scan_ssid=1 for every network anyway */
			if (have_h++) { why = "duplicate field"; goto done; }
			break;
		default:
			break;
		}
	}
	if (!have_s) { why = "no network name"; goto done; }
	if (!have_t) kind = T_OPEN;	/* no T: an open network in the grammar */
	switch (kind) {
	case T_WPA: break;
	case T_OPEN: why = "open network (no password) refused"; goto done;
	case T_SAE: why = "WPA3-only network not supported"; goto done;
	case T_WEP: why = "WEP network not supported"; goto done;
	case T_EAP: why = "enterprise (EAP) network not supported"; goto done;
	default: why = "unknown security type"; goto done;
	}
	if (!have_p || !plen) { why = "open network (no password) refused"; goto done; }
	if (plen < WQ_PSK_MIN) { why = "password must be 8-63 characters"; goto done; }
	if (!bytes_ok((const unsigned char *)out->ssid, slen) || !bytes_ok((const unsigned char *)out->psk, plen)) {
		why = "no double quote, backslash or control character in the network name or password";
		goto done;
	}
	rc = WQ_OK;
done:
	wifi_qr_wipe(val, sizeof val);
	if (rc != WQ_OK) {
		wifi_qr_wipe(out, sizeof *out);
		out->reason = why;
	}
	return rc;
}

int wifi_qr_format(const struct wifi_qr *w, char *buf, size_t n)
{
	int r = snprintf(buf, n, "SSID=%s\nPASSWORD=%s\n", w->ssid, w->psk);

	if (r < 0 || (size_t)r >= n) {
		if (n) wifi_qr_wipe(buf, n);
		return -1;
	}
	return r;
}
