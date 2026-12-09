/* Host test of qbuf.h: counting, rate-limited log, "every buffer is out" decision (ioctl, log and clock stubbed). */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>

struct v4l2_buffer { unsigned index; };
#define VIDIOC_QBUF 0x1234
static int stub_rc, stub_errno, stub_calls;
static double stub_time;
static int log_lines;
static char log_last[300];
static int stub_ioctl(int fd, unsigned long req, void *arg)
{
	(void)fd; (void)req; (void)arg;
	stub_calls++;
	if (stub_rc < 0) errno = stub_errno;
	return stub_rc;
}
#define ioctl stub_ioctl
#define QB_NOW() stub_time
#define QB_LOG(...) do { log_lines++; snprintf(log_last, sizeof log_last, __VA_ARGS__); } while (0)
#include "qbuf.h"

static int bad;
#define CHECK(c) do { if (!(c)) { printf("FAIL line %d: %s\n", __LINE__, #c); bad++; } } while (0)

int main(void)
{
	struct qb_state q;
	struct v4l2_buffer b = { 0 };

	/* success: nothing counted, no log, exactly one ioctl, errno untouched */
	memset(&q, 0, sizeof q); q.nbuf = 3;
	stub_rc = 0; errno = 77;
	CHECK(qbuf_ret(&q, 5, &b, "t") == 0 && stub_calls == 1 && q.err == 0 && q.out == 0 && log_lines == 0 && errno == 77);

	/* first failure: counted, logged with site and errno, errno preserved, not dead */
	stub_rc = -1; stub_errno = EINVAL; stub_time = 100; b.index = 1;
	CHECK(qbuf_ret(&q, 5, &b, "site-a") == -1 && errno == EINVAL);
	CHECK(q.err == 1 && q.out == 2 && !q.dead && log_lines == 1);
	CHECK(strstr(log_last, "site-a") && strstr(log_last, "Invalid argument") && strstr(log_last, "buffer 1") && strstr(log_last, "1 of 3"));

	/* rate limit: failures within QB_LOG_GAP are counted but not logged; one more after it is */
	stub_time = 105; b.index = 1; qbuf_ret(&q, 5, &b, "site-b");
	CHECK(q.err == 2 && q.out == 2 && log_lines == 1);
	stub_time = 111; qbuf_ret(&q, 5, &b, "site-b");
	CHECK(q.err == 3 && log_lines == 2 && !q.dead);

	/* second distinct buffer out: still one in the driver */
	stub_time = 112; b.index = 0; qbuf_ret(&q, 5, &b, "site-c");
	CHECK(q.out == 3 && !q.dead);

	/* the last one: dead, logged at once even inside the rate window */
	b.index = 2; qbuf_ret(&q, 5, &b, "site-d");
	CHECK(q.out == 7 && q.dead && q.err == 5 && strstr(log_last, "3 of 3"));

	/* unknown buffer count: never dead; an out-of-range index does not corrupt the mask */
	memset(&q, 0, sizeof q);
	b.index = 40; qbuf_ret(&q, 5, &b, "x"); b.index = 0; qbuf_ret(&q, 5, &b, "x");
	CHECK(!q.dead && q.err == 2 && q.out == 1);

	/* one buffer only: the first failure is already dead */
	memset(&q, 0, sizeof q); q.nbuf = 1; b.index = 0;
	CHECK(qb_fail(&q, 0, EIO, 1.0, "y") == 1);

	/* a later successful QBUF of the same index clears its bit; out == 0 keeps the success path to one compare */
	memset(&q, 0, sizeof q); q.nbuf = 3; b.index = 1; stub_rc = -1; stub_errno = EIO;
	qbuf_ret(&q, 5, &b, "z"); CHECK(q.out == 2);
	stub_rc = 0; qbuf_ret(&q, 5, &b, "z"); CHECK(q.out == 0 && !q.dead);

	if (bad) return 1;
	puts("test_qbuf: all OK");
	return 0;
}
