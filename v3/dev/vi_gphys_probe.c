/*
 * vi_gphys_probe: camera-side probe of the private ioctl AK39_VI_G_PHYS (test-queue entry VI-GPHYS, step 3;
 * audit item AU-19 (e)).
 *
 * Kernel patch 0030 makes AK39_VI_G_PHYS of the Anyka ISP video driver return -EINVAL for a queue that is not MMAP.
 * Before it, a USERPTR or DMABUF queue made the ioctl dereference a NULL plane cookie with the device lock held (oops,
 * video dead until reboot).  This tool opens /dev/video0, asks for two buffers with the memory type under test, calls
 * AK39_VI_G_PHYS index 0 and prints one verdict line.  It only opens the video device and issues ioctls: it never
 * writes the flash, a file or a setting.  It must not run while tc100_rtsp holds /dev/video0 (refused unless --force).
 *
 *   vi-gphys-probe              USERPTR queue: G_PHYS must fail with EINVAL, then DMABUF (skipped if REQBUFS refuses)
 *   vi-gphys-probe --mmap       MMAP queue: G_PHYS must succeed (control: the normal path still works)
 *   vi-gphys-probe --force      run although tc100_rtsp holds the device
 *   vi-gphys-probe --dev PATH   another video device node
 *
 * Exit code 0 = PASS (or only skipped DMABUF), 1 = FAIL, 2 = cannot run (device busy, open failed, usage).
 * If the program never prints a verdict and does not exit, the kernel has oopsed: see "dmesg | tail -50".
 *
 * Built by the CI test pack and tests/docker/local-ci.sh cross (static, ARM), shipped in tc100test/ only.
 */
#include <errno.h>
#include <fcntl.h>
#include <dirent.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <unistd.h>
#include <linux/videodev2.h>

/* Copy of the definition of kernel patch 0006 (patches/kernel-6.18/series/0006-media-anyka-isp-add-ISP-video-input-and-
 * sensor-drive.patch, ak39_vi.h) and of src/tc100rtsp/tc100_rtsp.c (direct_setup).  tests/test_vi_gphys_probe.py checks it. */
struct ak39_vi_phys { uint32_t index, phys_y, phys_uv, size; };
#define AK39_VI_G_PHYS _IOWR('V', BASE_VIDIOC_PRIVATE + 0, struct ak39_vi_phys)

/* 1 if a process other than this one has the device open (looks at /proc/<pid>/fd), and its name in who */
static int device_busy(const char *dev, char *who, size_t wl)
{
	DIR *d = opendir("/proc");
	struct dirent *e;
	int busy = 0;

	if (!d) return 0;
	while (!busy && (e = readdir(d))) {
		char p[320], l[256];
		DIR *fd;
		struct dirent *f;

		if (e->d_name[0] < '0' || e->d_name[0] > '9' || atoi(e->d_name) == (int)getpid()) continue;
		snprintf(p, sizeof p, "/proc/%s/fd", e->d_name);
		if (!(fd = opendir(p))) continue;
		while ((f = readdir(fd))) {
			char q[640];
			ssize_t n;

			snprintf(q, sizeof q, "%s/%s", p, f->d_name);
			n = readlink(q, l, sizeof l - 1);
			if (n <= 0) continue;
			l[n] = 0;
			if (strcmp(l, dev)) continue;
			snprintf(p, sizeof p, "/proc/%s/comm", e->d_name);
			snprintf(who, wl, "pid %.20s", e->d_name);
			{
				FILE *c = fopen(p, "r");

				if (c) {
					char nm[64] = "";

					if (fgets(nm, sizeof nm, c)) {
						nm[strcspn(nm, "\n")] = 0;
						snprintf(who, wl, "pid %.20s (%.40s)", e->d_name, nm);
					}
					fclose(c);
				}
			}
			busy = 1;
			break;
		}
		closedir(fd);
	}
	closedir(d);
	return busy;
}

static int reqbufs(int fd, unsigned memory, unsigned count)
{
	struct v4l2_requestbuffers rb;

	memset(&rb, 0, sizeof rb);
	rb.count = count;
	rb.type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
	rb.memory = memory;
	return ioctl(fd, VIDIOC_REQBUFS, &rb);
}

/* USERPTR / DMABUF: returns 0 PASS, 1 FAIL, 3 skipped (REQBUFS refused) */
static int refused_case(int fd, unsigned memory, const char *name)
{
	struct ak39_vi_phys ph = { 0, 0, 0, 0 };
	int r, e;

	if (reqbufs(fd, memory, 2) < 0) {
		printf("SKIP: %s not supported by REQBUFS (%s), skipped\n", name, strerror(errno));
		return 3;
	}
	printf("%s queue: 2 buffers requested, calling AK39_VI_G_PHYS index 0 (a hang here = kernel oops, see dmesg)\n", name);
	fflush(stdout);
	errno = 0;
	r = ioctl(fd, AK39_VI_G_PHYS, &ph);
	e = errno;
	reqbufs(fd, memory, 0);
	if (r == -1 && e == EINVAL) {
		printf("PASS: G_PHYS refused on a %s queue (EINVAL)\n", name);
		return 0;
	}
	if (r == 0)
		printf("FAIL: G_PHYS returned 0 on a %s queue (phys_y %#x, size %u): it must refuse\n", name, ph.phys_y, ph.size);
	else
		printf("FAIL: G_PHYS on a %s queue failed with %s (errno %d), expected EINVAL\n", name, strerror(e), e);
	return 1;
}

static int mmap_case(int fd)
{
	struct ak39_vi_phys ph = { 0, 0, 0, 0 };
	int r, e;

	if (reqbufs(fd, V4L2_MEMORY_MMAP, 2) < 0) {
		printf("FAIL: REQBUFS MMAP count 2: %s\n", strerror(errno));
		return 1;
	}
	errno = 0;
	r = ioctl(fd, AK39_VI_G_PHYS, &ph);
	e = errno;
	reqbufs(fd, V4L2_MEMORY_MMAP, 0);
	if (r == 0 && ph.phys_y && ph.size) {
		printf("PASS: G_PHYS on an MMAP queue: buffer 0 at %#x (%u bytes)\n", ph.phys_y, ph.size);
		return 0;
	}
	if (r == 0)
		printf("FAIL: G_PHYS on an MMAP queue returned 0 but no address (phys_y %#x, size %u)\n", ph.phys_y, ph.size);
	else
		printf("FAIL: G_PHYS on an MMAP queue failed with %s (errno %d), expected success\n", strerror(e), e);
	return 1;
}

int main(int argc, char **argv)
{
	const char *dev = "/dev/video0";
	int force = 0, mmap_mode = 0, i, fd, rc;
	char who[96];

	for (i = 1; i < argc; i++) {
		if (!strcmp(argv[i], "--force")) force = 1;
		else if (!strcmp(argv[i], "--mmap")) mmap_mode = 1;
		else if (!strcmp(argv[i], "--dev") && i + 1 < argc) dev = argv[++i];
		else {
			fprintf(stderr, "usage: %s [--mmap] [--force] [--dev /dev/videoN]\n", argv[0]);
			return 2;
		}
	}
	if (!force && device_busy(dev, who, sizeof who)) {
		fprintf(stderr, "%s is held by %s. Stop the video server first and restart it afterwards:\n"
			"  sh /mnt/controlscripts/rtsp-h26x stop\n  %s%s\n  sh /mnt/controlscripts/rtsp-h26x start\n"
			"(or pass --force at your own risk).\n", dev, who, argv[0], mmap_mode ? " --mmap" : "");
		return 2;
	}
	fd = open(dev, O_RDWR);
	if (fd < 0) {
		fprintf(stderr, "open %s: %s\n", dev, strerror(errno));
		return 2;
	}
	if (mmap_mode) {
		rc = mmap_case(fd);
	} else {
		int a = refused_case(fd, V4L2_MEMORY_USERPTR, "USERPTR");
		int b = refused_case(fd, V4L2_MEMORY_DMABUF, "DMABUF");

		rc = (a == 1 || b == 1) ? 1 : 0;
		if (a == 3 && b == 3) {
			printf("FAIL: neither USERPTR nor DMABUF could be tested\n");
			rc = 1;
		}
	}
	close(fd);
	return rc;
}
