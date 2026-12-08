/* wifi_qr.h: strict parser of the "WIFI:" QR payload (ZXing "Wi-Fi network config", the format the iOS and Android
 * camera / Wi-Fi sharing use), for tc100-qrscan (roadmap 3.5.0 R3, docs/linux-port/upgrade-3.5/qr-wifi.md 3.2).
 * No quirc dependency: the host tests (src/qrscan/test_wifi_qr.c) and the fuzzer (tests/fuzz/fuzz_qrwifi.c) link it alone.
 *
 *   WIFI:T:WPA;S:<ssid>;P:<password>;H:true;;      fields in any order, "\" escapes the next byte (\; \, \: \\ \")
 *
 * Accepted: T:WPA or T:WPA2 (WPA-PSK, what scripts/wifi-txt.sh writes), S 1-32 bytes, P 8-63 bytes, a value between
 * double quotes has them stripped, H and unknown keys are ignored. Refused (owner's decisions of 2026-12-07): an open
 * network (T:nopass, no T, no or empty P), WPA3-only (T:SAE / T:WPA3), WEP, enterprise (WPA2-EAP), a payload over
 * WQ_MAX_PAYLOAD bytes, a duplicate field, a malformed field, a lone trailing "\", and a double quote, a backslash or a
 * control byte in the SSID or password (the rule of the web page, scripts/action.d/network.sh: wpa_supplicant.conf and
 * wifi.txt cannot hold them). UTF-8 bytes are accepted as bytes. */
#ifndef TC100_WIFI_QR_H
#define TC100_WIFI_QR_H

#include <stddef.h>

#define WQ_MAX_PAYLOAD 200
#define WQ_SSID_MAX 32
#define WQ_PSK_MIN 8
#define WQ_PSK_MAX 63

enum wq_result {
	WQ_OK = 0,
	WQ_NOT_WIFI = 3,	/* not a WIFI: code (any other QR code): ignored silently */
	WQ_REFUSED = 4		/* a WIFI: code that is refused; wq_reason() says why (never the password) */
};

struct wifi_qr {
	char ssid[WQ_SSID_MAX + 1];
	char psk[WQ_PSK_MAX + 1];
	const char *reason;	/* static text, set on WQ_REFUSED */
};

/* parse len bytes of p (not NUL-terminated); out is always cleared first and cleared again on any failure */
int wifi_qr_parse(const unsigned char *p, size_t len, struct wifi_qr *out);

/* "SSID=<ssid>\nPASSWORD=<psk>\n" (the wifi.txt of scripts/wifi-txt.sh) into buf; the length, or -1 if it does not fit */
int wifi_qr_format(const struct wifi_qr *w, char *buf, size_t n);

/* clears the structure (the password) in a way the compiler keeps */
void wifi_qr_wipe(void *p, size_t n);

#endif
