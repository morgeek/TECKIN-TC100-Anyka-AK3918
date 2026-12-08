/* tc100-qrscan: decodes one grey picture and, when it holds a Wi-Fi QR code, writes the wifi.txt of
 * scripts/wifi-txt.sh to its standard output. Roadmap 3.5.0 R3, docs/linux-port/upgrade-3.5/qr-wifi.md.
 *
 *   tc100-qrscan [-D uid:gid] [-s WxH] [-f FILE]
 *
 * Input (standard input, or FILE): the 640x360 luma plane tc100_rtsp dumps to /tmp/qr-luma.y while /tmp/qr_scan exists
 * (raw, exactly W*H bytes, -s for another size), or a binary PGM (P5, maxval 255: the host tests). scripts/qr-wifi.sh opens
 * the frame as root and gives it as standard input, so that with -D (PRIVDROP, the tc100net user) this process drops root
 * before it reads a byte and needs no access to any file: what it decodes is untrusted (a picture shown to the lens).
 * Output: "SSID=...\nPASSWORD=...\n" on standard output only (qr-wifi.sh redirects it to a 0600 file). The password is
 * never written anywhere else: standard error gets one status word and, for a refused code, the reason.
 * Exit: 0 Wi-Fi code accepted, 1 error (usage, input, privilege drop, output), 2 no QR code decoded, 3 QR code(s) but none
 * is a WIFI: code, 4 a WIFI: code refused (open, WPA3-only, WEP, characters, sizes: wifi_qr.h). */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include "quirc/quirc.h"
#include "wifi_qr.h"
#include "../common/priv_drop.h"

#define MAX_DIM 2048
#define MAX_IN (MAX_DIM * MAX_DIM + 64)

static int usage(void)
{
	fputs("usage: tc100-qrscan [-D uid:gid] [-s WxH] [-f FILE]  (frame on standard input, wifi.txt on standard output)\n", stderr);
	return 1;
}

static int dims(const char *s, int *w, int *h)
{
	char *e;
	long a = strtol(s, &e, 10), b;

	if (e == s || *e != 'x') return -1;
	s = e + 1;
	b = strtol(s, &e, 10);
	if (e == s || *e || a < 32 || b < 32 || a > MAX_DIM || b > MAX_DIM) return -1;
	*w = (int)a; *h = (int)b;
	return 0;
}

/* the whole input, at most MAX_IN bytes; NULL on a read error or a larger input */
static unsigned char *slurp(int fd, size_t *n)
{
	size_t cap = 256 * 1024, len = 0;
	unsigned char *b = malloc(cap), *nb;

	if (!b) return NULL;
	for (;;) {
		ssize_t r;

		if (len == cap) {
			if (cap >= MAX_IN) { free(b); return NULL; }
			cap = cap * 2 > MAX_IN ? MAX_IN : cap * 2;
			if (!(nb = realloc(b, cap))) { free(b); return NULL; }
			b = nb;
		}
		r = read(fd, b + len, cap - len);
		if (r < 0) { if (errno == EINTR) continue; free(b); return NULL; }
		if (!r) break;
		len += (size_t)r;
	}
	*n = len;
	return b;
}

/* a decimal of a PGM header after blanks and comments; -1 on a malformed header */
static long pgm_num(const unsigned char *b, size_t n, size_t *i)
{
	long v = 0;
	int d = 0;

	for (;;) {
		while (*i < n && (b[*i] == ' ' || b[*i] == '\t' || b[*i] == '\r' || b[*i] == '\n')) (*i)++;
		if (*i < n && b[*i] == '#') { while (*i < n && b[*i] != '\n') (*i)++; continue; }
		break;
	}
	while (*i < n && b[*i] >= '0' && b[*i] <= '9' && d < 7) { v = v * 10 + (b[*i] - '0'); (*i)++; d++; }
	return d && d < 7 ? v : -1;
}

int main(int argc, char **argv)
{
	const char *drop = NULL, *file = NULL;
	int w = 640, h = 360, o, fd = 0, rc = 2, n, k, qw, qh;
	unsigned char *in, *px, *img;
	size_t len, off = 0;
	struct quirc *q;
	const char *why = NULL;

	while ((o = getopt(argc, argv, "D:s:f:")) != -1) {
		switch (o) {
		case 'D': drop = optarg; break;
		case 's': if (dims(optarg, &w, &h)) return usage(); break;
		case 'f': file = optarg; break;
		default: return usage();
		}
	}
	if (optind != argc) return usage();
	if (file && (fd = open(file, O_RDONLY | O_CLOEXEC)) < 0) { fputs("error: cannot open the input\n", stderr); return 1; }
	/* PRIVDROP: before the first byte of the untrusted picture is read */
	if (drop && priv_drop(drop)) { fputs("error: cannot drop privileges\n", stderr); return 1; }
	in = slurp(fd, &len);
	if (fd) close(fd);
	if (!in) { fputs("error: cannot read the input\n", stderr); return 1; }
	if (len >= 2 && in[0] == 'P' && in[1] == '5') {
		size_t i = 2;
		long pw = pgm_num(in, len, &i), ph = pgm_num(in, len, &i), mx = pgm_num(in, len, &i);

		if (pw < 32 || ph < 32 || pw > MAX_DIM || ph > MAX_DIM || mx != 255 || i >= len) {
			fputs("error: unsupported PGM\n", stderr); free(in); return 1;
		}
		w = (int)pw; h = (int)ph; off = i + 1;
	}
	if (len - off != (size_t)w * (size_t)h) { fputs("error: input size is not the frame size\n", stderr); free(in); return 1; }
	px = in + off;
	if (!(q = quirc_new()) || quirc_resize(q, w, h) < 0) { fputs("error: out of memory\n", stderr); free(in); return 1; }
	img = quirc_begin(q, &qw, &qh);
	memcpy(img, px, (size_t)w * (size_t)h);
	wifi_qr_wipe(in, len);	/* the picture of the code is the password in pixels */
	free(in);
	quirc_end(q);
	n = quirc_count(q);
	for (k = 0; k < n && rc != 0; k++) {
		struct quirc_code *code = malloc(sizeof *code);
		struct quirc_data *data = malloc(sizeof *data);
		struct wifi_qr wq;
		int r;

		if (!code || !data) { free(code); free(data); rc = 1; break; }
		quirc_extract(q, k, code);
		if (quirc_decode(code, data) != QUIRC_SUCCESS) {	/* a mirrored picture (sensor flip) */
			quirc_flip(code);
			if (quirc_decode(code, data) != QUIRC_SUCCESS) { free(code); free(data); if (rc == 2) rc = 3; continue; }
		}
		r = data->payload_len > 0 ? wifi_qr_parse(data->payload, (size_t)data->payload_len, &wq) : WQ_NOT_WIFI;
		wifi_qr_wipe(data, sizeof *data);
		wifi_qr_wipe(code, sizeof *code);
		free(code); free(data);
		if (r == WQ_OK) {
			char out[160];
			int m = wifi_qr_format(&wq, out, sizeof out);
			ssize_t wr = m > 0 ? write(1, out, (size_t)m) : -1;

			wifi_qr_wipe(out, sizeof out);
			wifi_qr_wipe(&wq, sizeof wq);
			rc = wr == m ? 0 : 1;
			if (rc) why = "cannot write the output";
		} else if (r == WQ_REFUSED) {
			rc = 4; why = wq.reason;
		} else if (rc != 4) {
			rc = 3;
		}
	}
	img = quirc_begin(q, &qw, &qh);	/* wipe the picture before the memory goes back */
	wifi_qr_wipe(img, (size_t)qw * (size_t)qh);
	quirc_destroy(q);
	switch (rc) {
	case 0: fputs("ok\n", stderr); break;
	case 2: fputs("none\n", stderr); break;
	case 3: fputs("not-wifi\n", stderr); break;
	case 4: fprintf(stderr, "refused: %s\n", why ? why : "?"); break;
	default: fprintf(stderr, "error: %s\n", why ? why : "?"); break;
	}
	return rc;
}
