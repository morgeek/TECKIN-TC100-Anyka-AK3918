/* fuzz_fetch: what tc100-fetch (src/fetch/tc100_fetch.c, the only HTTP(S) client of the image since curl left) does with
 * bytes it did not write, in process, without a network or TLS (the file is built with FETCH_NO_TLS: the TLS layer is
 * Mbed TLS, not ours).  The file's own main() is put aside; exit() is turned into a longjmp so that die() and
 * unsupported() end one input, not the fuzzer.
 * Input: byte 0 = switches, the rest = the payload.  Bits 0-1 choose the part under test (run.sh builds three targets from
 * this file, -DMODE_RESP / -DMODE_URL / -DMODE_ARGS, each with its own seeds: the mode bits are forced, so that a seed of
 * one mode is not spent on the others):
 *   0  the response of a server: read_response() reads it from a socketpair (the same recv() path as the real
 *      connection): status line, header fields (Content-Length, Transfer-Encoding, Location), the three body framings
 *      (length, chunked with extensions and trailers, until close), 1xx blocks, the redirect target left in loc.
 *      Bit 2 = -L (may_follow), bit 3 = -I, bit 4 = -f, bit 5 = -i / -D (headers dumped).
 *   1  the redirect target: payload = "<current URL>\n<Location value>": parse_url() of the first line, then
 *      resolve() of the second against it (relative, absolute, //host, ?query, user@, a scheme: it refuses).
 *   2  the command line: payload split at NUL into the arguments: parse_args(), parse_url(), validate_w(), then
 *      build_request() for the URL and the -H / -u / -d values (the request is built, never sent). */
#define _GNU_SOURCE
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <setjmp.h>
#include <fcntl.h>
#include <unistd.h>
#include <sys/socket.h>
#include "fz.h"
#define FETCH_NO_TLS 1
#define main fetch_main
static jmp_buf g_jb;
static void fz_exit(int c) __attribute__((noreturn));
static void fz_exit(int c) { longjmp(g_jb, c + 1); }
#define exit(c) fz_exit(c)
#include "../../src/fetch/tc100_fetch.c"
#undef exit

static int g_null = -1;

static void mode_response(const uint8_t *d, size_t n, unsigned sw)
{
	int sp[2];
	char loc[URL_MAX];

	if (socketpair(AF_UNIX, SOCK_STREAM, 0, sp) < 0) abort();
	if (n && write(sp[1], d, n) != (ssize_t)n) abort();	/* up to max_len bytes fit the socket buffer */
	shutdown(sp[1], SHUT_WR);
	close(sp[1]);
	g_fd = sp[0];
	ib_len = ib_pos = 0;
	g_got = 0; g_httpcode = 0;
	O.head = !!(sw & 8); O.fail = !!(sw & 16);
	O.dumph = (sw & 32) ? "x" : NULL;
	if (!setjmp(g_jb))
		(void)read_response(!!(sw & 4), loc, sizeof loc);
	close(g_fd); g_fd = -1;
}

static void mode_url(char *s)
{
	struct url cur, nu;
	char *nl = strchr(s, '\n');

	if (!nl) { (void)parse_url(s, &cur); return; }
	*nl = 0;
	if (parse_url(s, &cur)) return;
	if (!setjmp(g_jb))
		(void)resolve(&cur, nl + 1, &nu);
}

static void mode_args(const uint8_t *d, size_t n)
{
	char *buf = fz_dup(d, n), *av[24];
	size_t i, ac = 1;
	struct url u;

	av[0] = "tc100-fetch";
	for (i = 0; ac < 23; ) {
		av[ac++] = buf + i;
		while (i < n && buf[i]) i++;
		if (i >= n) break;
		i++;
	}
	av[ac] = NULL;
	if (!setjmp(g_jb)) {
		O.maxredir = DEF_REDIR;
		parse_args((int)ac, av);
		validate_w();
		if (O.url && !parse_url(O.url, &u)) {
			reqn = 0; reqover = 0;
			build_request(&u, O.method ? O.method : "GET", O.data != NULL, O.datalen, O.user);
		}
	}
	free(buf);
}

int LLVMFuzzerTestOneInput(const uint8_t *data, size_t size)
{
	unsigned sw;

	FZ_SPLIT(data, size, sw);
	if (g_null < 0) {
		g_null = open("/dev/null", O_WRONLY);
		setenv("TC100_FETCH_LOG", "/dev/null", 1);
		g_outfd = g_dumpfd = g_null;	/* body and headers go nowhere */
	}
	memset(&O, 0, sizeof O);
	O.silent = 1;
	g_strip = 0;
#if defined(MODE_RESP)
	sw &= ~3u;
#elif defined(MODE_URL)
	sw = (sw & ~3u) | 1;
#elif defined(MODE_ARGS)
	sw = (sw & ~3u) | 2;
#endif
	switch (sw & 3) {
	case 0: mode_response(data, size, sw); break;
	case 1: { char *s = fz_dup(data, size); mode_url(s); free(s); break; }
	default: mode_args(data, size); break;
	}
	return 0;
}
