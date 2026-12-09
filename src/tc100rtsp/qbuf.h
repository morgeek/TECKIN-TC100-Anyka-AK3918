/* qbuf.h: VIDIOC_QBUF with its result checked (RTSP-QBUF). With 3 capture buffers (ak39_vi.slots=3) a QBUF that fails
 * (EINVAL after a driver reset, EIO, a race at stream stop) keeps that buffer out of the driver for good; when every
 * buffer is out the capture starves and the stream freezes. The success path is one compare (no extra syscall, no
 * allocation). On failure: the error is counted (STAT "qbuf_err"), logged at most once per QB_LOG_GAP seconds with the call
 * site and errno, the buffer index is remembered, and when no buffer is left in the driver `dead` is set: the capture
 * loop then leaves with status 3, like a capture stall, and the service watchdog starts the server again.
 * Host test: test_qbuf.c (ioctl, the log and the clock are stubbed through the macros below). */
#ifndef QBUF_H
#define QBUF_H

#include <errno.h>

#define QB_LOG_GAP 10.0	/* seconds between two log lines (the first failure is always logged) */

struct qb_state {
	unsigned out;		/* bit i: buffer i failed to go back to the driver (it never comes back) */
	unsigned nbuf;		/* buffers requested (0 = unknown: never dead) */
	unsigned long err;	/* QBUF failures since the start of the process */
	double t_log;		/* time of the last log line */
	int dead;		/* every buffer is out: nothing can be captured any more */
};

/* record a failed QBUF of buffer idx; returns 1 when no buffer is left in the driver */
static inline int qb_fail(struct qb_state *q, unsigned idx, int err, double now, const char *where)
{
	unsigned n = 0;

	q->err++;
	if (idx < 32) q->out |= 1u << idx;
	for (unsigned i = 0; i < q->nbuf && i < 32; i++) n += (q->out >> i) & 1u;
	if (q->nbuf && n >= q->nbuf) q->dead = 1;
	if (q->err == 1 || now - q->t_log >= QB_LOG_GAP || q->dead) {
		q->t_log = now;
		QB_LOG("capture: VIDIOC_QBUF failed at %s: buffer %u, %s (%lu failures, %u of %u buffers out of the driver)\n",
		       where, idx, strerror(err), q->err, n, q->nbuf);
	}
	return q->dead;
}

/* 0 when the buffer went back to the driver, -1 (errno kept) otherwise */
static inline int qbuf_ret(struct qb_state *q, int fd, struct v4l2_buffer *b, const char *where)
{
	int e;

	if (__builtin_expect(ioctl(fd, VIDIOC_QBUF, b) >= 0, 1)) {
		if (__builtin_expect(q->out != 0, 0) && b->index < 32) q->out &= ~(1u << b->index);	/* back in the driver after all */
		return 0;
	}
	e = errno;
	qb_fail(q, b->index, e, QB_NOW(), where);
	errno = e;
	return -1;
}

#endif
