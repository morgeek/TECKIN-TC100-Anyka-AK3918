/* openpaths.h: the only files httpfront serves without the web login (PWA-AUTH, test-queue PWA-01), with no C library.
 * Chrome fetches the web app icons without credentials, whatever the manifest link says, so with a password set the
 * install failed on a 401. The list is these exact request targets and nothing else: no prefix, no query string, GET and
 * HEAD only. The files hold no private data (name, colours, two PNGs). A match runs busybox httpd with its "open"
 * configuration (media types, no login line), the way a bearer request does (bearer.h).
 * Included by httpfront.c and by its host test (tests/test_httpfront_open.py). */
#ifndef HF_OPENPATHS_H
#define HF_OPENPATHS_H

#define OPEN_PATHS { "/manifest.webmanifest", "/icons/icon-192.png", "/icons/icon-512.png", 0 }

/* 1 when the request line of b is "GET <path> " or "HEAD <path> " for a path of OPEN_PATHS, followed by the version */
static int open_route(const char *b)
{
	static const char *const ok[] = OPEN_PATHS;
	const char *p = b;
	int i, j;

	if (p[0] == 'G' && p[1] == 'E' && p[2] == 'T' && p[3] == ' ') p += 4;
	else if (p[0] == 'H' && p[1] == 'E' && p[2] == 'A' && p[3] == 'D' && p[4] == ' ') p += 5;
	else return 0;
	for (i = 0; ok[i]; i++) {
		for (j = 0; ok[i][j] && p[j] == ok[i][j]; j++) ;
		if (!ok[i][j] && p[j] == ' ') return 1;
	}
	return 0;
}

#endif
