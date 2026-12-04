/* rwconf: read or write keys of an INI-like file. Free replacement (item 53) of the prebuilt 2.x bin/rwconf, which is
 * ReadWriteConfig.cpp + ConfigFile.cpp of anyka-v4l2rtspserver (Unlicense, public domain); this is the same behaviour
 * in C, byte for byte on what the scripts of this repository use:
 *
 *   rwconf FILE r SECTION KEY [SECTION KEY ...]   prints the values separated by one space, then a newline
 *   rwconf FILE w SECTION KEY VALUE [...]         sets the values, rewrites the file
 *
 * Behaviour of the original that is kept on purpose:
 *  - SECTION " " (or "") is the top level; names and values are trimmed (space \t \n \v \f \r) on both sides.
 *  - a line is "[section]" (after trimming, longer than 2 characters, '[' first and ']' last) or "key=value" (first
 *    '=' splits; empty key ignored); a trimmed line of 2 characters or less is ignored, so "a=" is lost and "a=1" is
 *    not; any other line (comments without '=') is ignored, "#x=1" is the key "#x". The last duplicate wins.
 *  - missing file, section or key reads as an empty string (still one field and the newline); exit status always 0.
 *  - a write keeps nothing of the old layout: top level keys first, then each "[section]" with its keys, sections and
 *    keys sorted by byte value, written as "key=value\n"; comments and blank lines are dropped, CRLF becomes LF.
 *  - the file is written (a temp file in its directory, fsync, rename; its mode kept) only when a value changed and there is at least one entry; a file that
 *    cannot be opened for writing is silently left alone. Writing an empty value to a key that does not exist is
 *    not a change (but the empty key is written if another value changes).
 *  - a write with a CR or LF inside a section, key or value (after trimming): status 1, nothing written.
 *  - fewer than 5 arguments or a mode not starting with r/w: the help text on stdout, status 0. Incomplete trailing
 *    groups of arguments are ignored.
 * Not kept: a NUL byte inside the file ends its line (the original keeps it inside the string).
 * Added (AU-18): a write holds the settings file lock of scripts/cfg-lock.sh from the read to the rename, the same
 * directory $CFG_LOCK_DIR/cfglock.<basename> (default /tmp) and the same rules (pid + uptime ts inside, taken over when
 * the pid is gone or still without pid at the end of the wait, a live pid only when older than CFG_LOCK_MAX_S = 120 s;
 * wait at most CFG_LOCK_WAIT = 5 s): a write from a web page cannot lose, or be lost by, a write of MQTT or the editor at the same
 * moment. Still busy after the wait: status 1, nothing written. A read takes no lock (the writers rename whole files).
 * Built against musl (src/musl.mk) like the other 3.0 programs. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
#include <signal.h>
#include <time.h>
#include <unistd.h>
#include <sys/stat.h>

/* to stderr by fd 2: the stand-in builds must not import a libc data symbol such as stderr (tests/test_audit_fixes.py) */
static void say_err(const char *m)
{
	if (write(2, m, strlen(m)) < 0) { /* nothing more to do */ }
}

struct ent { char *sec, *key, *val; };
static struct ent *E;
static size_t nE, capE;
static int changed;

static char *dup_trim(const char *s, size_t n)
{
	while (n && strchr(" \t\n\v\f\r", s[0])) { s++; n--; }
	while (n && strchr(" \t\n\v\f\r", s[n - 1])) n--;
	char *r = malloc(n + 1);
	if (!r) exit(1);
	memcpy(r, s, n);
	r[n] = 0;
	return r;
}

static struct ent *find(const char *sec, const char *key)
{
	for (size_t i = 0; i < nE; i++)
		if (!strcmp(E[i].sec, sec) && !strcmp(E[i].key, key)) return &E[i];
	return NULL;
}

/* takes ownership of the three strings; returns the entry */
static struct ent *put(char *sec, char *key, char *val)
{
	struct ent *e = find(sec, key);
	if (e) {
		free(sec); free(key);
		if (strcmp(e->val, val)) changed = 1;
		free(e->val);
		e->val = val;
		return e;
	}
	if (nE == capE) {
		capE = capE ? capE * 2 : 16;
		E = realloc(E, capE * sizeof *E);
		if (!E) exit(1);
	}
	e = &E[nE++];
	e->sec = sec; e->key = key; e->val = val;
	if (*val) changed = 1;	/* a new entry starts as "" in the original */
	return e;
}

static void load(const char *path)
{
	FILE *f = fopen(path, "rb");
	if (!f) return;
	size_t n = 0, cap = 4096, r;
	char *buf = malloc(cap + 1);
	if (!buf) exit(1);
	while ((r = fread(buf + n, 1, cap - n, f)) > 0) {
		n += r;
		if (n == cap) { cap *= 2; buf = realloc(buf, cap + 1); if (!buf) exit(1); }
	}
	fclose(f);
	buf[n] = 0;
	/* the file opened: the original clears the config, and reading only adds */
	char *sec = dup_trim("", 0);
	for (char *p = buf; ; ) {
		char *nl = strchr(p, '\n');
		size_t len = nl ? (size_t)(nl - p) : strlen(p);
		char *next = nl ? nl + 1 : p + len;
		char *t = dup_trim(p, len);
		size_t tl = strlen(t);
		if (tl > 2) {
			if (t[0] == '[' && t[tl - 1] == ']') {
				free(sec);
				sec = dup_trim(t + 1, tl - 2);
			} else {
				char *eq = strchr(t, '=');
				if (eq) {
					char *key = dup_trim(t, (size_t)(eq - t));
					if (*key) {
						struct ent *e = find(sec, key);
						char *val = dup_trim(eq + 1, strlen(eq + 1));
						if (e) { free(e->val); e->val = val; free(key); }
						else {
							int c = changed;
							put(strdup(sec), key, val);
							changed = c;	/* reading is not a change */
						}
					} else free(key);
				}
			}
		}
		free(t);
		if (!nl) break;
		p = next;
	}
	free(sec);
	free(buf);
}

static int cmp(const void *a, const void *b)
{
	const struct ent *x = a, *y = b;
	int c = strcmp(x->sec, y->sec);
	return c ? c : strcmp(x->key, y->key);
}

static void save(const char *path)
{
	if (!nE || !changed) return;
	/* a temp file in the same directory, fsync, rename: a power cut or a full disk leaves the old file whole (the
	 * in-place truncation could leave the login or the Wi-Fi settings empty); the old mode is kept */
	char *real = realpath(path, NULL);	/* a symlinked file: the target is replaced, not the link */
	if (real) path = real;
	size_t pl = strlen(path);
	char *tmp = malloc(pl + 16);
	struct stat st;
	if (!tmp) exit(1);
	snprintf(tmp, pl + 16, "%s.%d.tmp", path, (int)getpid());
	FILE *f = fopen(tmp, "wb");
	if (!f) { free(tmp); free(real); return; }
	if (!stat(path, &st)) {
		/* [up-privdrop] the new file keeps the owner and the group of the one it replaces: rtspserver.conf and user.pwd are
		 * root:tc100svc 640, read by daemons that no longer run as root. Only asked when they differ from ours (a FAT card
		 * has no owners and shows the mount's). A refused change (a card mounted with uid= / gid=, a caller that is not root)
		 * only warns and the write goes on, as before: tc100-onvifd keeps its last good settings and secret_modes_fix puts
		 * the group back at the next boot or restore */
		if ((st.st_uid != geteuid() || st.st_gid != getegid()) && fchown(fileno(f), st.st_uid, st.st_gid))
			say_err("rwconf: warning: cannot keep the owner of the file\n");
		fchmod(fileno(f), st.st_mode & 07777);
	}
	qsort(E, nE, sizeof *E, cmp);
	const char *cur = "";
	for (size_t i = 0; i < nE; i++) {
		if (strcmp(E[i].sec, cur)) {
			cur = E[i].sec;
			fprintf(f, "[%s]\n", cur);
		}
		fprintf(f, "%s=%s\n", E[i].key, E[i].val);
	}
	/* musl: a failed buffered write only sets the stream's error flag and a later fflush can return 0, so ferror is
	 * asked first; any failure leaves the old file in place and the status non-zero */
	int bad = ferror(f);
	if (fflush(f)) bad = 1;
	if (fsync(fileno(f))) bad = 1;
	if (fclose(f)) bad = 1;
	if (!bad && rename(tmp, path)) bad = 1;
	if (bad) unlink(tmp);
	free(tmp);
	free(real);
	if (bad) { say_err("rwconf: write failed, file unchanged\n"); exit(1); }
}

/* ---- the settings file lock (scripts/cfg-lock.sh in C) ---- */
static char lockdir[4096];
static int locked;

static long env_num(const char *name, long def)
{
	/* digits by hand: no strtol (glibc headers redirect it, tests/test_audit_fixes.py StandInLibcNoGlibcOnlyCalls) */
	const char *v = getenv(name);
	long n = 0;
	if (!v || !*v) return def;
	for (; *v; v++) {
		if (*v < '0' || *v > '9' || n > 100000L) return def;
		n = n * 10 + (*v - '0');
	}
	return n;
}

/* the first decimal number of a small file (the fraction of /proc/uptime is cut), -1 when absent or not a number */
static long read_num(const char *path)
{
	char b[64];
	FILE *f = fopen(path, "r");
	size_t n;
	long v = 0;
	if (!f) return -1;
	n = fread(b, 1, sizeof b - 1, f);
	fclose(f);
	b[n] = 0;
	if (b[0] < '0' || b[0] > '9') return -1;
	for (char *p = b; *p >= '0' && *p <= '9' && v < 100000000L; p++) v = v * 10 + (*p - '0');
	return v;
}

static long lock_file_num(const char *dir, const char *name)
{
	char p[4200];
	snprintf(p, sizeof p, "%s/%s", dir, name);
	return read_num(p);
}

static long uptime_s(void)
{
	const char *u = getenv("CFG_LOCK_UPTIME");
	long v = read_num(u && *u ? u : "/proc/uptime");
	return v < 0 ? 0 : v;
}

/* 1 when the lock may be taken over; end = 1 once the wait is over (a lock without pid is live until then) */
static int lock_stale(int end, long *pid)
{
	long t;
	*pid = lock_file_num(lockdir, "pid");
	if (*pid <= 0) return end;
	if (kill((pid_t)*pid, 0) && errno == ESRCH) return 1;
	t = lock_file_num(lockdir, "ts");
	if (t < 0) return 0;
	return uptime_s() - t > env_num("CFG_LOCK_MAX_S", 120);
}

static void rm_lockdir(const char *d)
{
	char p[4200];
	snprintf(p, sizeof p, "%s/pid", d); unlink(p);
	snprintf(p, sizeof p, "%s/ts", d); unlink(p);
	rmdir(d);
}

static void write_lock_file(const char *name, long v)
{
	char p[4200];
	FILE *f;
	snprintf(p, sizeof p, "%s/%s", lockdir, name);
	f = fopen(p, "w");
	if (!f) return;
	fprintf(f, "%ld\n", v);
	fclose(f);
}

static void cfg_unlock(void)
{
	if (locked && lock_file_num(lockdir, "pid") == (long)getpid()) rm_lockdir(lockdir);
	locked = 0;
}

static int cfg_lock(const char *path)
{
	const char *dir = getenv("CFG_LOCK_DIR"), *b = strrchr(path, '/');
	long steps = env_num("CFG_LOCK_WAIT", 5) * 5, n = 0, pid;	/* steps of 0.2 s */
	struct timespec ts = { 0, 200000000L };
	if (!dir || !*dir) dir = "/tmp";
	b = b ? b + 1 : path;
	if ((size_t)snprintf(lockdir, sizeof lockdir, "%s/cfglock.%s", dir, b) >= sizeof lockdir) return -1;
	while (mkdir(lockdir, 0755)) {
		int end = n >= steps;
		if (errno != EEXIST) return -1;
		if (lock_stale(end, &pid)) {
			/* moved aside first (one rename wins), then checked to be still the lock judged stale */
			char s[4200];
			snprintf(s, sizeof s, "%s.stale.%ld", lockdir, (long)getpid());
			if (!rename(lockdir, s)) {
				long now = lock_file_num(s, "pid");
				if (now == pid || (pid <= 0 && now <= 0)) {
					say_err("rwconf: stale settings lock taken over\n");
					rm_lockdir(s);
				} else if (rename(s, lockdir)) {
					rm_lockdir(s);	/* a fresh lock: put back when possible */
				}
				continue;
			}
		}
		if (end) return -1;
		n++;
		nanosleep(&ts, NULL);
	}
	write_lock_file("pid", (long)getpid());
	write_lock_file("ts", uptime_s());
	locked = 1;
	atexit(cfg_unlock);	/* every exit path, the exit(1) of a failed write included */
	return 0;
}

static void help(void)
{
	printf("Read/Write ini-file utility\n"
	       "Params:\n"
	       "   <ini file path>\n"
	       "   r/w   - read or write param\n"
	       "   <section name>\n"
	       "   <key name>\n"
	       "   <value>\n\n"
	       "rwconf \"myconf.ini\" r main mykey\n"
	       "rwconf \"myconf.ini\" r main mykey main mykey2 main mykey3\n"
	       "rwconf \"myconf.ini\" w main mykey mynewvalue\n"
	       "rwconf \"myconf.ini\" w main mykey mynewvalue main mykey2 mynewvalue2\n");
}

int main(int argc, char **argv)
{
	if (argc > 4 && (argv[2][0] == 'r' || argv[2][0] == 'w')) {
		if (argv[2][0] == 'w') {
			/* a newline inside a name or value would write a second line (a forged key, e.g. in a password
			 * field): refused before anything is written. Trimmed first: a trailing newline stays harmless. */
			for (int i = 3; i <= argc - 3; i += 3)
				for (int j = 0; j < 3; j++) {
					char *t = dup_trim(argv[i + j], strlen(argv[i + j]));
					int bad = strpbrk(t, "\r\n") != NULL;
					free(t);
					if (bad) { say_err("rwconf: newline in a name or value, nothing written\n"); return 1; }
				}
			/* AU-18: the read and the rename under the file's lock */
			if (cfg_lock(argv[1])) {
				say_err("rwconf: the file is being written by another process, nothing written\n");
				return 1;
			}
		}
		load(argv[1]);
		if (argv[2][0] == 'r') {
			for (int i = 3; i <= argc - 2; i += 2) {
				char *s = dup_trim(argv[i], strlen(argv[i])), *k = dup_trim(argv[i + 1], strlen(argv[i + 1]));
				struct ent *e = find(s, k);
				printf(i == 3 ? "%s" : " %s", e ? e->val : "");
				free(s); free(k);
			}
			printf("\n");
		} else {
			for (int i = 3; i <= argc - 3; i += 3)
				put(dup_trim(argv[i], strlen(argv[i])), dup_trim(argv[i + 1], strlen(argv[i + 1])),
				    dup_trim(argv[i + 2], strlen(argv[i + 2])));
			save(argv[1]);
		}
	} else help();
	return 0;
}
