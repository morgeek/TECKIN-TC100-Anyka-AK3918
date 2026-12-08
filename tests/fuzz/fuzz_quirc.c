/* fuzz_quirc: the QR-code decoder of tc100-qrscan (src/qrscan/quirc, vendored unchanged, audit DA-08 of 2026-12-08).
 * What the lens sees is untrusted while a QR window is open (no network configured, or a press of the button), so the
 * decoder gets the same fuzzing as the network parsers. Built with the flags of src/qrscan/Makefile.
 *
 *   -DMODE_CODE   quirc_decode() on a grid: byte 0 is the grid size (any value up to QUIRC_MAX_GRID_SIZE, valid or
 *                 not), the rest is the cell bitmap. This is where the decoder's own bugs were (format, version, data
 *                 bits, Reed-Solomon); then the mirrored grid (quirc_flip), then the WIFI: parser on the payload, as
 *                 qrscan.c does.
 *   -DMODE_IMAGE  the whole path of a frame: bytes 0-1 are the width and height (16-160 pixels), the rest the grey
 *                 picture; quirc_end() (finder search, regions, perspective), then every code it extracts. */
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include "fz.h"
#include "../../src/qrscan/quirc/quirc.c"
#include "../../src/qrscan/quirc/decode.c"
#include "../../src/qrscan/quirc/identify.c"
#include "../../src/qrscan/quirc/version_db.c"
#include "../../src/qrscan/wifi_qr.c"

static void use_payload(const struct quirc_data *data)
{
	struct wifi_qr w;

	if (data->payload_len < 0 || data->payload_len > QUIRC_MAX_PAYLOAD) abort();
	(void)wifi_qr_parse(data->payload, (size_t)data->payload_len, &w);
	wifi_qr_wipe(&w, sizeof w);
}

static void decode_both_ways(struct quirc_code *code)
{
	struct quirc_data data;

	if (quirc_decode(code, &data) == QUIRC_SUCCESS) { use_payload(&data); return; }
	quirc_flip(code);
	if (quirc_decode(code, &data) == QUIRC_SUCCESS) use_payload(&data);
}

#ifdef MODE_CODE
int LLVMFuzzerTestOneInput(const uint8_t *d, size_t n)
{
	struct quirc_code code;

	if (n < 1 || d[0] > QUIRC_MAX_GRID_SIZE) return 0;
	memset(&code, 0, sizeof code);
	code.size = d[0];
	n--;
	memcpy(code.cell_bitmap, d + 1, n < sizeof code.cell_bitmap ? n : sizeof code.cell_bitmap);
	decode_both_ways(&code);
	return 0;
}
#endif

#ifdef MODE_IMAGE
int LLVMFuzzerTestOneInput(const uint8_t *d, size_t n)
{
	struct quirc *q;
	struct quirc_code code;
	int w, h, qw, qh, i, k;
	uint8_t *img;

	if (n < 2) return 0;
	w = 16 + d[0] % 145;
	h = 16 + d[1] % 145;
	if (!(q = quirc_new())) return 0;
	if (quirc_resize(q, w, h) < 0) { quirc_destroy(q); return 0; }
	img = quirc_begin(q, &qw, &qh);
	if (qw != w || qh != h) abort();
	for (i = 0; i < w * h; i++) img[i] = 2 + (size_t)i < n ? d[2 + i] : 255;	/* white past the end of the input */
	quirc_end(q);
	k = quirc_count(q);
	if (k < 0 || k > QUIRC_MAX_REGIONS) abort();
	for (i = 0; i < k; i++) {
		quirc_extract(q, i, &code);
		if (code.size < 0 || code.size > QUIRC_MAX_GRID_SIZE) abort();
		decode_both_ways(&code);
	}
	quirc_destroy(q);
	return 0;
}
#endif
