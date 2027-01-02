"""CMA-FRAG and IRQ-SAMPLE (2026-12-08, IPCAM1, 3.5.0-rc3).

CMA-FRAG: the capture buffers are contiguous CMA allocations; REQBUFS failed with ENOMEM in 4 stop / start cycles of
20 (SD mode) and tc100_rtsp left. reqbufs_retry() compacts memory and tries again before giving up.
IRQ-SAMPLE: JPEG pictures share the encoder interrupt; the STAT line counts them ("jpeg") and the bench adds them.
"""
import os
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, 'src', 'tc100rtsp', 'tc100_rtsp.c')
RECETTE = os.path.join(ROOT, 'tests', 'camera', 'recette.sh')


def read(p):
    with open(p, encoding='utf-8') as f:
        return f.read()


def func(src, name):
    """the text of 'static ... name(...) { ... }' up to its closing brace at column 0"""
    m = re.search(r'^static [^\n]*\b' + name + r'\(', src, re.M)
    assert m, name
    end = src.index('\n}\n', m.start()) + 3
    return src[m.start():end]


HARNESS = r'''
#include <errno.h>
#include <stdio.h>
#include <string.h>
#include <linux/videodev2.h>
#define LOG(...) printf(__VA_ARGS__)
static int fails_left, calls, compacts, drops, syncs, slept;
static unsigned last_count;
static int fake_ioctl(int fd, unsigned long req, void *a)
{
	struct v4l2_requestbuffers *rq = a;
	(void)fd; (void)req;
	calls++;
	if (rq->count != 2) { errno = EINVAL; return -1; }	/* each try starts from the request asked for */
	if (fails_left > 0) { fails_left--; rq->count = 0; errno = fail_errno; return -1; }
	last_count = rq->count;
	return 0;
}
#define ioctl fake_ioctl
static void vm_poke(const char *path, const char *v)
{
	(void)v;
	if (strstr(path, "compact_memory")) compacts++;
	if (strstr(path, "drop_caches")) drops++;
}
static void sync(void) { syncs++; }
static unsigned sleep(unsigned s) { slept += (int)s; return 0; }
#include <stdlib.h>
'''

MAIN = r'''
int main(int argc, char **argv)
{
	struct v4l2_requestbuffers rq;
	int r;

	fails_left = atoi(argv[1]);
	memset(&rq, 0, sizeof rq);
	rq.count = 2; rq.type = V4L2_BUF_TYPE_VIDEO_CAPTURE; rq.memory = V4L2_MEMORY_MMAP;
	r = reqbufs_retry(0, &rq);
	printf("RESULT r=%d errno=%d calls=%d compacts=%d drops=%d syncs=%d slept=%d count=%u\n",
	       r, r ? errno : 0, calls, compacts, drops, syncs, slept, rq.count);
	return 0;
}
'''


@unittest.skipUnless(shutil.which('cc') or shutil.which('gcc'), 'no C compiler')
class ReqbufsRetryRun(unittest.TestCase):
    """reqbufs_tries / reqbufs_retry compiled with a fake ioctl"""

    @classmethod
    def setUpClass(cls):
        src = read(SRC)
        cls.tmp = tempfile.mkdtemp()
        cls.bins = {}
        for name, err in (('enomem', 'ENOMEM'), ('ebusy', 'EBUSY')):
            code = HARNESS.replace('static int fails_left,', 'static int fail_errno = %s;\nstatic int fails_left,' % err)
            code += func(src, 'reqbufs_tries') + func(src, 'reqbufs_retry') + MAIN
            c = os.path.join(cls.tmp, name + '.c')
            b = os.path.join(cls.tmp, name)
            with open(c, 'w') as f:
                f.write(code)
            cc = shutil.which('cc') or shutil.which('gcc')
            subprocess.run([cc, '-std=gnu99', '-Wall', '-Werror', '-o', b, c], check=True, capture_output=True)
            cls.bins[name] = b

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def run_bin(self, name, fails, env=None):
        e = dict(os.environ)
        e.pop('RTSP_REQBUFS_RETRY', None)
        if env:
            e.update(env)
        out = subprocess.run([self.bins[name], str(fails)], capture_output=True, text=True, env=e).stdout
        m = re.search(r'RESULT (.*)', out)
        self.assertIsNotNone(m, out)
        return dict(kv.split('=') for kv in m.group(1).split()), out

    def test_first_try_ok_touches_nothing(self):
        r, out = self.run_bin('enomem', 0)
        self.assertEqual((r['r'], r['calls'], r['compacts'], r['drops'], r['slept']), ('0', '1', '0', '0', '0'))
        self.assertNotIn('compacting', out)

    def test_two_enomem_then_ok(self):
        r, out = self.run_bin('enomem', 2)
        self.assertEqual(r['r'], '0')
        self.assertEqual(r['calls'], '3')
        self.assertEqual(r['compacts'], '2')
        self.assertEqual(r['drops'], '1')          # page cache dropped from the second retry on
        self.assertEqual(r['syncs'], '1')
        self.assertEqual(r['slept'], '3')          # 1 + 2 s
        self.assertEqual(r['count'], '2')
        self.assertIn('REQBUFS: capture buffers allocated at try 3 (after memory compaction)', out)

    def test_gives_up_after_three_retries(self):
        r, out = self.run_bin('enomem', 9)
        self.assertEqual(r['r'], '-1')
        self.assertEqual(r['errno'], str(12))      # ENOMEM kept for the caller's log line
        self.assertEqual(r['calls'], '4')
        self.assertEqual(r['slept'], '6')          # 1 + 2 + 3 s at most

    def test_switch_off_is_the_rc3_behaviour(self):
        r, out = self.run_bin('enomem', 1, {'RTSP_REQBUFS_RETRY': '0'})
        self.assertEqual((r['r'], r['calls'], r['compacts'], r['slept']), ('-1', '1', '0', '0'))

    def test_switch_bounded(self):
        r, _ = self.run_bin('enomem', 99, {'RTSP_REQBUFS_RETRY': '50'})
        self.assertEqual(r['calls'], '11')         # capped at 10 retries

    def test_ebusy_is_not_retried(self):
        """EBUSY on REQBUFS is another instance owning the device: no compaction, no wait"""
        r, _ = self.run_bin('ebusy', 1)
        self.assertEqual((r['r'], r['calls'], r['compacts'], r['slept']), ('-1', '1', '0', '0'))


class SourceChecks(unittest.TestCase):
    def setUp(self):
        self.src = read(SRC) + '\n' + read(os.path.join(ROOT, 'src', 'tc100rtsp', 'rtsp_internal.h'))

    def test_reqbufs_goes_through_the_retry(self):
        self.assertIn('if (reqbufs_retry(fd, &rq) < 0) { LOG("REQBUFS: %s\\n", strerror(errno)); return 1; }', self.src)
        self.assertNotIn('ioctl(fd, VIDIOC_REQBUFS, &rq) < 0', self.src)
        self.assertIn('"/proc/sys/vm/compact_memory"', self.src)
        self.assertIn('getenv("RTSP_REQBUFS_RETRY")', self.src)

    def test_stat_line_counts_jpeg_last(self):
        i = self.src.index('LOG("STAT cap %lu')
        line = self.src[i:self.src.index(';', i)]
        self.assertIn('exit3 %lu jpeg %lu qbuf_err %lu jit_us %u jit_max %u\\n"', line)
        self.assertIn('ct_tot(CT_EXIT3), n_jpeg, ct_tot(CT_QBUF_ERR), rtp_jit.ewma_us, rtp_jit.max_us)', line)
        self.assertIn('n_jpeg = 0;', self.src[i:i + 2000])
        jr = func(self.src, 'jpeg_run')
        self.assertIn('n_jpeg++;', jr)

    def test_log_buffer_holds_the_longest_stat_line(self):
        self.assertIn('char _b[512]', self.src)
        worst = ('STAT cap 4294967295 enc 4294967295 bytes 4294967295 enc_ms 99999 snd_ms 99999 clients 16 dropped '
                 '4294967295 sub_enc 4294967295 sub_bytes 4294967295 rec 1 pp_ms 99999 sub_ms 99999 snd_q 999 snd_qdrop '
                 '4294967295 snd_thr_ms 99999 snd_wait 99999 starts 4000000 pic_fail 4000000 enc_reopen 4000000 cap_stall '
                 '4000000 dq_err 4000000 sub_off 4000000 exit3 4000000 jpeg 4294967295 qbuf_err 4000000 jit_us 2000000 jit_max 2000000\n')
        self.assertLess(len(worst), 512 - 32)


@unittest.skipUnless(shutil.which('sh') and shutil.which('awk'), 'no sh / awk')
class RecetteIrqSample(unittest.TestCase):
    def test_jpeg_field_summed(self):
        body = read(RECETTE)
        self.assertIn('_is_j=$(stat_sum jpeg "$_is_n0" "$_is_n1")', body)
        self.assertIn('_de=$((_is_e + _is_s + _is_j))', body)
        start = body.index('stat_sum() {')
        fn = body[start:body.index('\n}\n', start) + 3]
        with tempfile.TemporaryDirectory() as d:
            log = os.path.join(d, 'log')
            with open(log, 'w') as f:
                f.write('STAT cap 50 enc 50 sub_enc 0 exit3 0 jpeg 20\n' * 12)
                f.write('STAT cap 50 enc 50 sub_enc 0 exit3 0\n')     # an older server: no jpeg field
            out = subprocess.run(['sh', '-c', fn + 'LOG=%s; stat_sum jpeg 0 13; echo; stat_sum enc 0 13' % log],
                                 capture_output=True, text=True).stdout.split()
        self.assertEqual(out, ['240', '650'])


if __name__ == '__main__':
    unittest.main()
