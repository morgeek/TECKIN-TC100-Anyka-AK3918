# tc100-pcm: aplay / arecord / amixer of the camera by the kernel's ALSA ioctls (item F4), built against musl 1.2.6 like
# rwconf (src/musl.mk; sysroot from v3/musl/build-musl.sh, which also gives the kernel's sound/asound.h).
all: tc100-pcm
include ../musl.mk

tc100-pcm.dbg: pcm.c Makefile ../musl.mk | $(MUSL)/bin/musl-gcc
	$(MUSL_CC) $(MUSL_CFLAGS) $(MUSL_LDFLAGS) pcm.c -o $@

tc100-pcm: tc100-pcm.dbg
	$(CROSS)strip --strip-unneeded -R .comment -o $@ $<

# host build for tests/test_pcm.py: the sound devices are plain files (TC100_PCM_SNDDIR), see the header of pcm.c
host: pcm.c
	$(CC) -O1 -Wall -Wextra -std=gnu11 -DPCM_FAKE -o tc100-pcm-host pcm.c

clean:
	rm -f tc100-pcm tc100-pcm.dbg tc100-pcm-host
