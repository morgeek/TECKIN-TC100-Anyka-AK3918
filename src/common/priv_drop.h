/* priv_drop.h: shared root-privilege drop helper for network daemons (AU-43, audit SEC-7).
 * Used by tc100-onvifd, tc100-logfwd, tc100-whep, and tc100-httpsd.
 * Order: setgroups(0, NULL) -> setgid -> setuid, verify all 4 IDs, verify setuid(0) fails. */
#ifndef TC100_PRIV_DROP_H
#define TC100_PRIV_DROP_H

#include <grp.h>
#include <stddef.h>
#include <unistd.h>

static int priv_drop(const char *spec)
{
	unsigned long v[2] = { 0, 0 };
	int k, n;

	if (!spec) return 0;
	for (k = 0; k < 2; k++) {
		for (n = 0; *spec >= '0' && *spec <= '9' && n < 6; n++) v[k] = v[k] * 10 + (unsigned long)(*spec++ - '0');
		if (!n || (k == 0 && *spec++ != ':')) return -1;
	}
	if (*spec || !v[0] || !v[1] || v[0] > 65534 || v[1] > 65534) return -1;	/* never "drop" to root */
	if (setgroups(0, NULL) || setgid((gid_t)v[1]) || setuid((uid_t)v[0])) return -1;
	if (getuid() != (uid_t)v[0] || geteuid() != (uid_t)v[0] || getgid() != (gid_t)v[1] || getegid() != (gid_t)v[1]) return -1;
	if (setuid(0) == 0) return -1;	/* root must be gone for good */
	return 0;
}

#endif
