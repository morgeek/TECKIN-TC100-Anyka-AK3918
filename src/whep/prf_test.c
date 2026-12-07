/* prf_test.c: the TLS 1.2 PRF of tc100-whep (whep_prf.h, HMAC-SHA-256 through PSA) gives the same bytes as before.
 * Built against Mbed TLS (3.6 LTS and 4.x) by tests/docker/whep-interop.sh:
 *   1. the published TLS 1.2 PRF test vector (SHA-256, "test label", 100 bytes; IETF TLS working group list, the one
 *      the TLS libraries test against);
 *   2. an RFC 5764-shaped case (48-byte master secret, "EXTRACTOR-dtls_srtp", client + server random, 60 bytes of key
 *      material), expected bytes from Python's hmac module;
 *   3. on Mbed TLS 3.6 only (mbedtls_md_hmac() is private in 4.x): the former implementation of tc100_whep.c on
 *      200 pseudo-random inputs, byte for byte. */
#include <stdio.h>
#include <stdlib.h>
#include "tc100_tls.h"
#include "whep_prf.h"
#if MBEDTLS_VERSION_MAJOR < 4
#include "mbedtls/md.h"
#endif

static int hex(const char *h, uint8_t *o)
{
	int n = 0;
	unsigned v;

	while (h[0] && h[1] && sscanf(h, "%2x", &v) == 1) { o[n++] = (uint8_t)v; h += 2; }
	return n;
}

#if MBEDTLS_VERSION_MAJOR < 4
/* the PRF of tc100_whep.c before the move to PSA (3.4.x and earlier) */
static int prf256_md(const uint8_t *secret, size_t sn, const char *label, const uint8_t *seed, size_t seedn, uint8_t *out, size_t outn)
{
	const mbedtls_md_info_t *md = mbedtls_md_info_from_type(MBEDTLS_MD_SHA256);
	uint8_t a[32], buf[32 + 19 + 64], h[32];
	size_t ln = strlen(label), done = 0;

	if (ln + seedn > 83) return -1;
	memcpy(buf + 32, label, ln); memcpy(buf + 32 + ln, seed, seedn);
	if (mbedtls_md_hmac(md, secret, sn, buf + 32, ln + seedn, a)) return -1;
	while (done < outn) {
		size_t k = outn - done < 32 ? outn - done : 32;

		memcpy(buf, a, 32);
		if (mbedtls_md_hmac(md, secret, sn, buf, 32 + ln + seedn, h)) return -1;
		memcpy(out + done, h, k); done += k;
		if (mbedtls_md_hmac(md, secret, sn, buf, 32, h)) return -1;
		memcpy(a, h, 32);
	}
	return 0;
}
#endif

int main(void)
{
	uint8_t sec[64], seed[64], exp[100], got[100];
	int n, fails = 0, i;

	if (psa_crypto_init() != PSA_SUCCESS) { puts("prf_test: psa_crypto_init failed"); return 1; }

	hex("9bbe436ba940f017b17652849a71db35", sec);
	hex("a0ba9f936cda311827a6f796ffd5198c", seed);
	n = hex("e3f229ba727be17b8d122620557cd453c2aab21d07c3d495329b52d4e61edb5a6b301791e90d35c9c9a46b4e14baf9af"
		"0fa022f7077def17abfd3797c0564bab4fbc91666e9def9b97fce34f796789baa48082d122ee42c5a72e5a5110fff70187347b66", exp);
	if (n != 100 || prf256(sec, 16, "test label", seed, 16, got, 100) || memcmp(got, exp, 100)) { puts("prf_test: published vector FAILED"); fails++; }

	for (i = 0; i < 48; i++) sec[i] = (uint8_t)i;
	for (i = 0; i < 64; i++) seed[i] = (uint8_t)(i * 7 + 3);
	n = hex("dc7ecd3ec2c3edcbf0de2b5809a3bba498cc64d48ed12c066eff1545155a5d5cfdc25391eca33babe69d5a5f935f57266d7f29f4ac8e4a8c91ebafda", exp);
	if (n != 60 || prf256(sec, 48, "EXTRACTOR-dtls_srtp", seed, 64, got, 60) || memcmp(got, exp, 60)) { puts("prf_test: DTLS-SRTP case FAILED"); fails++; }

	if (prf256(sec, 48, "EXTRACTOR-dtls_srtp-too-long-label", seed, 64, got, 60) != -1) { puts("prf_test: length limit FAILED"); fails++; }

#if MBEDTLS_VERSION_MAJOR < 4
	{
		uint32_t x = 12345;
		uint8_t ref[100];
		int t, j;

		for (t = 0; t < 200; t++) {
			size_t sn = 1 + (size_t)(t % 64), seedn = (size_t)(t % 65), outn = 1 + (size_t)(t % 100);

			for (j = 0; j < 64; j++) { x = x * 1103515245u + 12345u; sec[j] = (uint8_t)(x >> 16); x = x * 1103515245u + 12345u; seed[j] = (uint8_t)(x >> 16); }
			if (prf256(sec, sn, "EXTRACTOR-dtls_srtp", seed, seedn, got, outn) ||
			    prf256_md(sec, sn, "EXTRACTOR-dtls_srtp", seed, seedn, ref, outn) || memcmp(got, ref, outn)) {
				printf("prf_test: PSA and mbedtls_md_hmac differ (case %d)\n", t); fails++; break;
			}
		}
		if (t == 200) puts("prf_test: PSA = mbedtls_md_hmac on 200 inputs");
	}
#endif
	mbedtls_psa_crypto_free();
	if (fails) return 1;
	printf("prf_test: all ok (Mbed TLS %s)\n", MBEDTLS_VERSION_STRING);
	return 0;
}
