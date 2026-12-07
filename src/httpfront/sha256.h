/* sha256.h: SHA-256 (FIPS 180-4) with no C library (httpfront is freestanding): the hash of the read-only API token
 * (bearer.h). Included by httpfront.c and by its host test (tests/test_httpfront_apitoken.py, against hashlib). */
#ifndef HF_SHA256_H
#define HF_SHA256_H

struct sha256 { unsigned int s[8]; unsigned char b[64]; unsigned int n, len; };

#define SHA_ROR(x, k) ((x) >> (k) | (x) << (32 - (k)))

static void sha256_block(unsigned int s[8], const unsigned char *p)
{
	static const unsigned int K[64] = {
		0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
		0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
		0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
		0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
		0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
		0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
		0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
		0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2 };
	unsigned int w[64], v[8], t1, t2;
	int i;

	for (i = 0; i < 16; i++)
		w[i] = (unsigned int)p[i * 4] << 24 | (unsigned int)p[i * 4 + 1] << 16 | (unsigned int)p[i * 4 + 2] << 8 | p[i * 4 + 3];
	for (; i < 64; i++)
		w[i] = (SHA_ROR(w[i - 2], 17) ^ SHA_ROR(w[i - 2], 19) ^ (w[i - 2] >> 10)) + w[i - 7] +
		       (SHA_ROR(w[i - 15], 7) ^ SHA_ROR(w[i - 15], 18) ^ (w[i - 15] >> 3)) + w[i - 16];
	for (i = 0; i < 8; i++) v[i] = s[i];
	for (i = 0; i < 64; i++) {
		t1 = v[7] + (SHA_ROR(v[4], 6) ^ SHA_ROR(v[4], 11) ^ SHA_ROR(v[4], 25)) + ((v[4] & v[5]) ^ (~v[4] & v[6])) + K[i] + w[i];
		t2 = (SHA_ROR(v[0], 2) ^ SHA_ROR(v[0], 13) ^ SHA_ROR(v[0], 22)) + ((v[0] & v[1]) ^ (v[0] & v[2]) ^ (v[1] & v[2]));
		v[7] = v[6]; v[6] = v[5]; v[5] = v[4]; v[4] = v[3] + t1;
		v[3] = v[2]; v[2] = v[1]; v[1] = v[0]; v[0] = t1 + t2;
	}
	for (i = 0; i < 8; i++) s[i] += v[i];
}

static void sha256_init(struct sha256 *c)
{
	static const unsigned int H[8] = { 0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c,
					   0x1f83d9ab, 0x5be0cd19 };

	for (int i = 0; i < 8; i++) c->s[i] = H[i];
	c->n = 0;
	c->len = 0;
}

/* inputs below 512 MB (a token, a header line): the bit length fits the 32-bit counter used below */
static void sha256_update(struct sha256 *c, const void *d, unsigned int l)
{
	const unsigned char *p = d;

	c->len += l;
	while (l--) {
		c->b[c->n++] = *p++;
		if (c->n == 64) { sha256_block(c->s, c->b); c->n = 0; }
	}
}

static void sha256_final(struct sha256 *c, unsigned char out[32])
{
	unsigned int bits = c->len << 3, hi = c->len >> 29;
	int i;

	c->b[c->n++] = 0x80;
	if (c->n > 56) { while (c->n < 64) c->b[c->n++] = 0; sha256_block(c->s, c->b); c->n = 0; }
	while (c->n < 56) c->b[c->n++] = 0;
	for (i = 0; i < 4; i++) c->b[56 + i] = (unsigned char)(hi >> (24 - 8 * i));
	for (i = 0; i < 4; i++) c->b[60 + i] = (unsigned char)(bits >> (24 - 8 * i));
	sha256_block(c->s, c->b);
	for (i = 0; i < 32; i++) out[i] = (unsigned char)(c->s[i >> 2] >> (24 - 8 * (i & 3)));
}

#endif
