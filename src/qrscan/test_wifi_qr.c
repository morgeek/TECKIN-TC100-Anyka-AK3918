/* test_wifi_qr: host table test of the WIFI: parser (wifi_qr.c); run by tests/test_qrscan.py (make test_wifi_qr).
 * Made-up networks only (qr-test-net / not-a-real-secret-123): never a real one. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "wifi_qr.h"

struct tc { const char *in; int len; int rc; const char *ssid, *psk, *why; };

#define S(x) x, (int)(sizeof(x) - 1)
static const struct tc T[] = {
	{ S("WIFI:T:WPA;S:qr-test-net;P:not-a-real-secret-123;;"), WQ_OK, "qr-test-net", "not-a-real-secret-123", 0 },
	{ S("WIFI:S:qr-test-net;T:WPA2;P:not-a-real-secret-123;H:false;;"), WQ_OK, "qr-test-net", "not-a-real-secret-123", 0 },
	{ S("wifi:t:wpa;s:qr-test-net;p:not-a-real-secret-123;;"), WQ_OK, "qr-test-net", "not-a-real-secret-123", 0 },
	{ S("WIFI:P:not-a-real-secret-123;H:true;S:qr-test-net;T:WPA;;"), WQ_OK, "qr-test-net", "not-a-real-secret-123", 0 },
	{ S("WIFI:T:WPA;S:qr-test-net;P:not-a-real-secret-123"), WQ_OK, "qr-test-net", "not-a-real-secret-123", 0 },
	{ S("WIFI:T:WPA;S:qr-test-net;P:not-a-real-secret-123;"), WQ_OK, "qr-test-net", "not-a-real-secret-123", 0 },
	{ S("WIFI:T:WPA;S:qr-test-net;P:not-a-real-secret-123;;\r\n"), WQ_OK, "qr-test-net", "not-a-real-secret-123", 0 },
	/* escapes */
	{ S("WIFI:T:WPA;S:qr\\;test\\,net\\:x;P:semi\\;colon-123;;"), WQ_OK, "qr;test,net:x", "semi;colon-123", 0 },
	{ S("WIFI:T:WPA;S:qr\\-net;P:a\\b\\c\\d1234;;"), WQ_OK, "qr-net", "abcd1234", 0 },
	/* quoted values */
	{ S("WIFI:T:WPA;S:\"1234\";P:\"not-a-real-secret-123\";;"), WQ_OK, "1234", "not-a-real-secret-123", 0 },
	{ S("WIFI:T:WPA;S:\\\"1234\\\";P:not-a-real-secret-123;;"), WQ_REFUSED, 0, 0, "no double quote" },
	{ S("WIFI:T:WPA;S:\";P:not-a-real-secret-123;;"), WQ_REFUSED, 0, 0, "no double quote" },
	/* unknown keys ignored, EAP-style long keys ignored */
	{ S("WIFI:T:WPA;R:abc;PH2:x;S:qr-test-net;P:not-a-real-secret-123;;"), WQ_OK, "qr-test-net", "not-a-real-secret-123", 0 },
	/* UTF-8 is bytes */
	{ S("WIFI:T:WPA;S:caf\xc3\xa9-net;P:not-a-real-secret-123;;"), WQ_OK, "caf\xc3\xa9-net", "not-a-real-secret-123", 0 },
	/* sizes */
	{ S("WIFI:T:WPA;S:abcdefghijklmnopqrstuvwxyz012345;P:12345678;;"), WQ_OK, "abcdefghijklmnopqrstuvwxyz012345", "12345678", 0 },
	{ S("WIFI:T:WPA;S:abcdefghijklmnopqrstuvwxyz0123456;P:12345678;;"), WQ_REFUSED, 0, 0, "longer than 32" },
	{ S("WIFI:T:WPA;S:n;P:1234567;;"), WQ_REFUSED, 0, 0, "8-63" },
	{ S("WIFI:T:WPA;S:n;P:123456789012345678901234567890123456789012345678901234567890123;;"), WQ_OK, "n",
	  "123456789012345678901234567890123456789012345678901234567890123", 0 },
	{ S("WIFI:T:WPA;S:n;P:1234567890123456789012345678901234567890123456789012345678901234;;"), WQ_REFUSED, 0, 0, "8-63" },
	/* refusals of the owner's decisions */
	{ S("WIFI:T:nopass;S:qr-open-net;;"), WQ_REFUSED, 0, 0, "open network" },
	{ S("WIFI:S:qr-open-net;;"), WQ_REFUSED, 0, 0, "open network" },
	{ S("WIFI:T:;S:qr-open-net;P:not-a-real-secret-123;;"), WQ_REFUSED, 0, 0, "open network" },
	{ S("WIFI:T:WPA;S:qr-test-net;;"), WQ_REFUSED, 0, 0, "open network" },
	{ S("WIFI:T:WPA;S:qr-test-net;P:;;"), WQ_REFUSED, 0, 0, "open network" },
	{ S("WIFI:T:SAE;S:qr-test-net;P:not-a-real-secret-123;;"), WQ_REFUSED, 0, 0, "WPA3" },
	{ S("WIFI:T:WPA3;S:qr-test-net;P:not-a-real-secret-123;;"), WQ_REFUSED, 0, 0, "WPA3" },
	{ S("WIFI:T:WEP;S:qr-test-net;P:0123456789;;"), WQ_REFUSED, 0, 0, "WEP" },
	{ S("WIFI:T:WPA2-EAP;S:qr-test-net;E:PEAP;I:me;P:not-a-real-secret-123;;"), WQ_REFUSED, 0, 0, "EAP" },
	{ S("WIFI:T:WPA4;S:qr-test-net;P:not-a-real-secret-123;;"), WQ_REFUSED, 0, 0, "unknown security" },
	/* characters the config files cannot hold */
	{ S("WIFI:T:WPA;S:qr-test-net;P:back\\\\slash123;;"), WQ_REFUSED, 0, 0, "backslash" },
	{ S("WIFI:T:WPA;S:qr\\\"net;P:not-a-real-secret-123;;"), WQ_REFUSED, 0, 0, "double quote" },
	{ S("WIFI:T:WPA;S:qr\nnet;P:not-a-real-secret-123;;"), WQ_REFUSED, 0, 0, "control" },
	{ S("WIFI:T:WPA;S:qr-test-net;P:not-a-real\x7f-secret;;"), WQ_REFUSED, 0, 0, "control" },
	{ "WIFI:T:WPA;S:qr\0net;P:not-a-real-secret-123;;", 45, WQ_REFUSED, 0, 0, "control" },
	/* malformed */
	{ S("WIFI:T:WPA;S:qr-test-net;P:not-a-real-secret-123\\"), WQ_REFUSED, 0, 0, "lone backslash" },
	{ S("WIFI:T:WPA;S:qr-test-net;P:not-a-real-secret-123;;garbage"), WQ_REFUSED, 0, 0, "after the end" },
	{ S("WIFI:T:WPA;S:a;S:b;P:not-a-real-secret-123;;"), WQ_REFUSED, 0, 0, "duplicate" },
	{ S("WIFI:T:WPA;T:WPA;S:a;P:not-a-real-secret-123;;"), WQ_REFUSED, 0, 0, "duplicate" },
	{ S("WIFI:T:WPA;S:a;P:not-a-real-secret-123;P:other-secret-456;;"), WQ_REFUSED, 0, 0, "duplicate" },
	{ S("WIFI:T:WPA;Sqr-test-net;P:not-a-real-secret-123;;"), WQ_REFUSED, 0, 0, "malformed" },
	{ S("WIFI:T:WPA;:x;S:a;P:not-a-real-secret-123;;"), WQ_REFUSED, 0, 0, "malformed" },
	{ S("WIFI:T:WPA;S:;P:not-a-real-secret-123;;"), WQ_REFUSED, 0, 0, "no network name" },
	{ S("WIFI:T:WPA;P:not-a-real-secret-123;;"), WQ_REFUSED, 0, 0, "no network name" },
	{ S("WIFI:"), WQ_REFUSED, 0, 0, "no network name" },
	/* not a Wi-Fi code */
	{ S("https://example.com/"), WQ_NOT_WIFI, 0, 0, 0 },
	{ S("WIFI"), WQ_NOT_WIFI, 0, 0, 0 },
	{ S(""), WQ_NOT_WIFI, 0, 0, 0 },
	{ S("XWIFI:T:WPA;S:a;P:12345678;;"), WQ_NOT_WIFI, 0, 0, 0 },
};

int main(void)
{
	unsigned i, fail = 0;
	struct wifi_qr w;
	char big[10001], out[160];
	int r;

	for (i = 0; i < sizeof T / sizeof T[0]; i++) {
		r = wifi_qr_parse((const unsigned char *)T[i].in, (size_t)T[i].len, &w);
		if (r != T[i].rc || (r == WQ_OK && (strcmp(w.ssid, T[i].ssid) || strcmp(w.psk, T[i].psk))) ||
		    (r == WQ_REFUSED && (!w.reason || !strstr(w.reason, T[i].why) || w.ssid[0] || w.psk[0]))) {
			printf("FAIL %u: rc %d (want %d) reason %s\n", i, r, T[i].rc, w.reason ? w.reason : "-");
			fail++;
		}
	}
	/* the 200-byte cap: a 10 000-byte code, and 201 bytes */
	memcpy(big, "WIFI:T:WPA;S:qr-test-net;P:", 27);
	memset(big + 27, 'a', sizeof big - 27);
	r = wifi_qr_parse((const unsigned char *)big, sizeof big, &w);
	if (r != WQ_REFUSED || !strstr(w.reason, "200")) { printf("FAIL cap 10000\n"); fail++; }
	r = wifi_qr_parse((const unsigned char *)big, 201, &w);
	if (r != WQ_REFUSED || !strstr(w.reason, "200")) { printf("FAIL cap 201\n"); fail++; }
	memcpy(big + 27 + 60, ";;", 2);	/* 89 bytes: within the cap */
	r = wifi_qr_parse((const unsigned char *)big, 89, &w);
	if (r != WQ_OK || strlen(w.psk) != 60) { printf("FAIL cap 89\n"); fail++; }
	/* the wifi.txt of scripts/wifi-txt.sh */
	r = wifi_qr_parse((const unsigned char *)T[0].in, (size_t)T[0].len, &w);
	if (r != WQ_OK || wifi_qr_format(&w, out, sizeof out) < 0 ||
	    strcmp(out, "SSID=qr-test-net\nPASSWORD=not-a-real-secret-123\n")) { printf("FAIL format\n"); fail++; }
	if (wifi_qr_format(&w, out, 10) != -1 || out[0]) { printf("FAIL format overflow\n"); fail++; }
	printf("test_wifi_qr: %u cases, %u failed\n", (unsigned)(sizeof T / sizeof T[0]) + 4, fail);
	if (!fail) printf("test_wifi_qr: all ok\n");
	return fail ? 1 : 0;
}
