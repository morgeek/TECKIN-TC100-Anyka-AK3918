# tc100_rtsp: runs under the uClibc loader of the camera (vendor libs), built with the glibc cross compiler.
# What keeps it loadable by uClibc: no fortify / stack protector / time64 / C2x redirects, and NEEDED =
# libpthread.so.0, libc.so.0 and libdl.so.0 (stand-ins that define every imported name, made at link time) instead of
# libc.so.6. The imports then resolve by name against the real uClibc at run time. libpthread.so.0 comes first: the
# uClibc libc.so.0 carries do-nothing pthread_* fallbacks, the real ones must be found before them. libpthread is
# already in the process anyway (libakuio.so needs it); the recorder's card writer (rec.c) is a thread.
CROSS ?= arm-linux-gnueabi-
SYSROOT ?= /usr/arm-linux-gnueabi
CFLAGS ?= -I../jpegenc -I../h265enc -O2 -Wall -std=gnu11 -U_FORTIFY_SOURCE -fno-stack-protector -fno-pie -march=armv5te -mtune=arm926ej-s -mfloat-abi=soft \
	-U_TIME_BITS -D_FILE_OFFSET_BITS=32 -U_LARGEFILE64_SOURCE
RTSP_CORE_SRCS = tc100_rtsp.c rtsp_isp.c rtsp_auth.c rtsp_proto.c rtsp_audio.c rtsp_motion.c rtsp_night.c
RTSP_MOD_SRCS = rec.c mp4box.c aacenc.c livemp4.c clip.c talk.c alisten.c acap.c adsp.c aec.c apb.c
RTSP_CORE_HDRS = rtsp_internal.h rec.h util.h qbuf.h sndq.h talk.h alisten.h livemp4.h clip.h acap.h adsp.h aec.h apb.h
OBJS = $(RTSP_CORE_SRCS:.c=.o) $(RTSP_MOD_SRCS:.c=.o)

all: tc100_rtsp

# Pure musl build (with libakuio linked in and freeenc.h active by default, no uClibc or vendor libraries)
musl: tc100_rtsp-musl

include ../musl.mk

RTSP_HOT_SRCS = tc100_rtsp.c rtsp_isp.c rtsp_proto.c rtsp_motion.c adsp.c
RTSP_COLD_SRCS = rtsp_auth.c rtsp_audio.c rtsp_night.c rec.c mp4box.c aacenc.c livemp4.c clip.c talk.c alisten.c acap.c aec.c apb.c
RTSP_HOT_MUSL_OBJS = $(RTSP_HOT_SRCS:.c=.musl.o)
RTSP_COLD_MUSL_OBJS = $(RTSP_COLD_SRCS:.c=.musl.o)
MUSL_INC = -Wno-unused -I../jpegenc -I../h265enc -I../libakuio

$(RTSP_HOT_MUSL_OBJS): %.musl.o: %.c $(RTSP_CORE_HDRS) mp4box.h aacenc_tab.h ../h265enc/freeenc.h Makefile ../musl.mk | $(MUSL)/bin/musl-gcc
	$(MUSL_CC) $(MUSL_CFLAGS) -O2 $(MUSL_INC) -c $< -o $@

$(RTSP_COLD_MUSL_OBJS): %.musl.o: %.c $(RTSP_CORE_HDRS) mp4box.h aacenc_tab.h Makefile ../musl.mk | $(MUSL)/bin/musl-gcc
	$(MUSL_CC) $(MUSL_CFLAGS) $(MUSL_INC) -c $< -o $@

libakuio.musl.o: ../libakuio/libakuio.c Makefile ../musl.mk | $(MUSL)/bin/musl-gcc
	$(MUSL_CC) $(MUSL_CFLAGS) $(MUSL_INC) -c $< -o $@

tc100_rtsp-musl.dbg: $(RTSP_HOT_MUSL_OBJS) $(RTSP_COLD_MUSL_OBJS) libakuio.musl.o Makefile ../musl.mk | $(MUSL)/bin/musl-gcc
	$(MUSL_CC) $(MUSL_CFLAGS) $(MUSL_LDFLAGS) -Wl,--export-dynamic \
		$(RTSP_HOT_MUSL_OBJS) $(RTSP_COLD_MUSL_OBJS) libakuio.musl.o -o $@

tc100_rtsp-musl: tc100_rtsp-musl.dbg
	$(CROSS)strip --strip-unneeded -R .comment -o $@ $<

tc100_rtsp.o: tc100_rtsp.c $(RTSP_CORE_HDRS)
	$(CROSS)gcc $(CFLAGS) -c tc100_rtsp.c -o $@

rtsp_%.o: rtsp_%.c $(RTSP_CORE_HDRS)
	$(CROSS)gcc $(CFLAGS) -c $< -o $@

acap.o: acap.c acap.h
	$(CROSS)gcc $(CFLAGS) -Os -c acap.c -o $@

adsp.o: adsp.c adsp.h
	$(CROSS)gcc $(CFLAGS) -c adsp.c -o $@

aec.o: aec.c aec.h
	$(CROSS)gcc $(CFLAGS) -Os -c aec.c -o $@

apb.o: apb.c apb.h
	$(CROSS)gcc $(CFLAGS) -Os -c apb.c -o $@

talk.o: talk.c talk.h aec.h apb.h
	$(CROSS)gcc $(CFLAGS) -Os -c talk.c -o $@

alisten.o: alisten.c alisten.h
	$(CROSS)gcc $(CFLAGS) -Os -c alisten.c -o $@

mp4box.o: mp4box.c mp4box.h
	$(CROSS)gcc $(CFLAGS) -Os -c mp4box.c -o $@

livemp4.o: livemp4.c livemp4.h mp4box.h
	$(CROSS)gcc $(CFLAGS) -Os -c livemp4.c -o $@

clip.o: clip.c clip.h mp4box.h
	$(CROSS)gcc $(CFLAGS) -Os -c clip.c -o $@

aacenc.o: aacenc.c aacenc.h aacenc_tab.h
	$(CROSS)gcc $(CFLAGS) -Os -c aacenc.c -o $@

rec.o: rec.c rec.h mp4box.h aacenc.h	# card I/O bound: -Os keeps the binary small (the flash stack has a size budget)
	$(CROSS)gcc $(CFLAGS) -Os -c rec.c -o $@

defined.txt: $(OBJS)
	$(CROSS)nm -g --defined-only $(OBJS) | awk 'NF == 3 {print $$3}' | sort -u > $@

imports.txt: $(OBJS) defined.txt Makefile
	{ $(CROSS)nm -u $(OBJS); echo 'U __uClibc_main'; echo 'U abort'; } | \
		awk '$$1=="U" && $$2!~/^(__gmon|__aeabi|_GLOBAL_OFFSET|main$$)/ {print $$2}' | sort -u | grep -vxF -f defined.txt > $@

stubs.c: imports.txt
	grep -v '^pthread_' imports.txt | awk '{print "void " $$1 "(void) {}"}' > $@; \
		for x in raise abort; do grep -q "void $$x(" $@ || echo "void $$x(void) {}" >> $@; done

stub_pthread.c: imports.txt
	grep '^pthread_' imports.txt | awk '{print "void " $$1 "(void) {}"}' > $@

libc.so.0: stubs.c
	$(CROSS)gcc -shared -nostdlib -Wl,-soname,libc.so.0 -o $@ stubs.c

libpthread.so.0: stub_pthread.c
	$(CROSS)gcc -shared -nostdlib -Wl,-soname,libpthread.so.0 -o $@ stub_pthread.c

libdl.so.0: dummy.c
	$(CROSS)gcc -shared -nostdlib -Wl,-soname,libdl.so.0 -o $@ dummy.c

start.o: start.S
	$(CROSS)gcc -march=armv5te -c start.S -o $@

# The camera copies it to /tmp (RAM): the symbol table stays out of it, in tc100_rtsp.dbg (CI symbols artifact).
tc100_rtsp: tc100_rtsp.dbg
	$(CROSS)strip --strip-unneeded -R .comment -o $@ $<

tc100_rtsp.dbg: start.o $(OBJS) libpthread.so.0 libc.so.0 libdl.so.0
	$(CROSS)gcc -nostdlib -no-pie -Wl,--dynamic-linker=/lib/ld-uClibc.so.0 -Wl,--hash-style=sysv -Wl,--no-as-needed \
		-nostartfiles -o $@ start.o $(OBJS) -L. -l:libpthread.so.0 -l:libc.so.0 -l:libdl.so.0 \
		$$($(CROSS)gcc -print-libgcc-file-name)

# host tests of the pure parts (util.h, rec.c): gcc of the build host, no camera needed
test: test_util test_qbuf test_rec test_livemp4 test_clip test_rtsp test_adsp test_aec test_aacenc test_sndq
	./test_util
	./test_qbuf

# the whole server without camera and encoder (RTSP, audio, backchannel, listeners): tests/test_tc100rtsp.py runs it
test_rtsp: $(RTSP_CORE_SRCS) $(RTSP_MOD_SRCS) $(RTSP_CORE_HDRS) mp4box.h aacenc_tab.h ../h265enc/freeenc.h
	gcc -O1 -Wall -Wno-unused -std=gnu11 -DTC100_HOST_TEST -DCONF='"conf/"' -I../jpegenc -I../h265enc -o $@ $(RTSP_CORE_SRCS) $(RTSP_MOD_SRCS) -ldl -lpthread -lm

# the frame queue of the sender thread alone (RTSP_SENDER_THREAD): tests/test_tc100rtsp.py runs it
test_sndq: test_sndq.c sndq.h
	gcc -O2 -Wall -Wextra -o $@ test_sndq.c -lpthread

# the microphone processing alone: tests/test_tc100rtsp.py feeds it tones and silence
test_adsp: test_adsp.c adsp.c adsp.h
	gcc -O2 -Wall -Wextra -o $@ test_adsp.c adsp.c -lm

# the echo canceller alone: synthetic far end, room and skew (tests/test_tc100rtsp.py); -f evaluates a recording of the camera
test_aec: test_aec.c aec.c aec.h
	gcc -O2 -Wall -Wextra -o $@ test_aec.c aec.c -lm

test_util: test_util.c util.h
	gcc -O2 -Wall -Wextra -o $@ test_util.c -lm

test_qbuf: test_qbuf.c qbuf.h
	gcc -O2 -Wall -Wextra -o $@ test_qbuf.c

test_rec: test_rec.c rec.c rec.h mp4box.c mp4box.h aacenc.c aacenc.h aacenc_tab.h
	gcc -O2 -Wall -Wextra -DREC_HOST_TEST -o $@ test_rec.c rec.c mp4box.c aacenc.c -lpthread -lm

# the AAC encoder alone: tests/test_tc100rtsp.py feeds it tones and decodes the result with ffmpeg
test_aacenc: test_aacenc.c aacenc.c aacenc.h aacenc_tab.h
	gcc -O2 -Wall -Wextra -o $@ test_aacenc.c aacenc.c -lm

# the live muxer alone: frames in, the fMP4 a browser gets out of a FIFO (tests/test_tc100rtsp.py checks it)
test_livemp4: test_livemp4.c livemp4.c livemp4.h mp4box.c mp4box.h
	gcc -O2 -Wall -Wextra -o $@ test_livemp4.c livemp4.c mp4box.c

# the notification clip alone: requests, frames in, the MP4 out (tests/test_clip.py checks it, ffprobe when present)
test_clip: test_clip.c clip.c clip.h mp4box.c mp4box.h
	gcc -O2 -Wall -Wextra -o $@ test_clip.c clip.c mp4box.c

clean:
	rm -f tc100_rtsp tc100_rtsp.dbg tc100_rtsp-musl tc100_rtsp-musl.dbg *.o stubs.c stub_pthread.c defined.txt imports.txt libc.so.0 libpthread.so.0 libdl.so.0 test_util test_qbuf test_rec test_livemp4 test_clip test_rtsp test_adsp test_aec test_aacenc test_sndq
