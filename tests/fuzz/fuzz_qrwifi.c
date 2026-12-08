/* fuzz_qrwifi: the WIFI: payload parser of tc100-qrscan (src/qrscan/wifi_qr.c, roadmap 3.5.0 R3). The payload is what a
 * QR code shown to the lens says: untrusted. Entry point as in qrscan.c: the decoded payload, any bytes, any length
 * (quirc gives at most 8896). Checks the invariants the shell side relies on: an accepted code gives an SSID of 1-32
 * and a password of 8-63 bytes with no double quote, backslash or control byte, and a two-line wifi.txt; a refused
 * code leaves no SSID or password behind and always has a reason. */
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include "fz.h"
#include "../../src/qrscan/wifi_qr.c"

static void check_bytes(const char *s, size_t lo, size_t hi)
{
	size_t n = strlen(s), i;

	if (n < lo || n > hi) abort();
	for (i = 0; i < n; i++)
		if ((unsigned char)s[i] < 0x20 || s[i] == 0x7f || s[i] == '"' || s[i] == '\\') abort();
}

int LLVMFuzzerTestOneInput(const uint8_t *d, size_t n)
{
	struct wifi_qr w;
	char *p = fz_dup(d, n), out[160];
	int r = wifi_qr_parse((const unsigned char *)p, n, &w), m, nl = 0, i;

	if (r == WQ_OK) {
		if (n > WQ_MAX_PAYLOAD) abort();
		check_bytes(w.ssid, 1, WQ_SSID_MAX);
		check_bytes(w.psk, WQ_PSK_MIN, WQ_PSK_MAX);
		m = wifi_qr_format(&w, out, sizeof out);
		if (m <= 0 || strncmp(out, "SSID=", 5)) abort();
		for (i = 0; i < m; i++) nl += out[i] == '\n';
		if (nl != 2 || out[m - 1] != '\n') abort();
	} else if (r == WQ_REFUSED) {
		if (!w.reason || w.ssid[0] || w.psk[0]) abort();
	} else if (r != WQ_NOT_WIFI) {
		abort();
	}
	free(p);
	return 0;
}
