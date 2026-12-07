/* whep_prf.h: the TLS 1.2 PRF with HMAC-SHA-256 (RFC 5246 section 5) that turns the DTLS master secret into the SRTP
 * keys (RFC 5764 section 4.2, label "EXTRACTOR-dtls_srtp"); the one cipher suite tc100-whep offers uses this PRF.
 * HMAC through the PSA API, the only one of Mbed TLS 4.x and present in 3.6 (it replaces mbedtls_md_hmac(), private in
 * 4.x). Needs psa_crypto_init(). Same bytes as the former mbedtls_md_hmac() version: src/whep/prf_test.c checks the
 * published TLS 1.2 PRF vector, an RFC 5764-shaped case, and on 3.6 the old code itself. */
#ifndef WHEP_PRF_H
#define WHEP_PRF_H

#include <stdint.h>
#include <string.h>
#include "psa/crypto.h"

/* out = PRF(secret, label, seed)[0..outn); label + seed at most 83 bytes. 0, or -1 */
static int prf256(const uint8_t *secret, size_t sn, const char *label, const uint8_t *seed, size_t seedn, uint8_t *out, size_t outn)
{
	const psa_algorithm_t alg = PSA_ALG_HMAC(PSA_ALG_SHA_256);
	psa_key_attributes_t at = PSA_KEY_ATTRIBUTES_INIT;
	mbedtls_svc_key_id_t key = MBEDTLS_SVC_KEY_ID_INIT;
	uint8_t a[32], buf[32 + 19 + 64], h[32];
	size_t ln = strlen(label), done = 0, hl;
	int r = -1;

	if (ln + seedn > 83) return -1;
	memcpy(buf + 32, label, ln); memcpy(buf + 32 + ln, seed, seedn);
	psa_set_key_type(&at, PSA_KEY_TYPE_HMAC);
	psa_set_key_usage_flags(&at, PSA_KEY_USAGE_SIGN_MESSAGE);
	psa_set_key_algorithm(&at, alg);
	if (psa_import_key(&at, secret, sn, &key) != PSA_SUCCESS) return -1;
	if (psa_mac_compute(key, alg, buf + 32, ln + seedn, a, sizeof a, &hl) != PSA_SUCCESS) goto out;		/* A(1) */
	while (done < outn) {
		size_t k = outn - done < 32 ? outn - done : 32;

		memcpy(buf, a, 32);
		if (psa_mac_compute(key, alg, buf, 32 + ln + seedn, h, sizeof h, &hl) != PSA_SUCCESS) goto out;
		memcpy(out + done, h, k); done += k;
		if (psa_mac_compute(key, alg, buf, 32, a, sizeof a, &hl) != PSA_SUCCESS) goto out;		/* A(i+1) */
	}
	r = 0;
out:
	psa_destroy_key(key);
	memset(a, 0, sizeof a); memset(h, 0, sizeof h); memset(buf, 0, 32);
	return r;
}

#endif
