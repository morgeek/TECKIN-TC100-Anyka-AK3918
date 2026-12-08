# tc100-qrscan: the QR-code decoder of the Wi-Fi provisioning by QR code (roadmap 3.5.0 R3,
# docs/linux-port/upgrade-3.5/qr-wifi.md), a program of the 3.0 system built against musl (src/musl.mk).
# quirc (quirc/, ISC, vendored unchanged: quirc/README.md has the commit and the SHA-256 of each file).
all: tc100-qrscan
include ../musl.mk

QUIRC = quirc/quirc.c quirc/decode.c quirc/identify.c quirc/version_db.c
SRCS = qrscan.c wifi_qr.c $(QUIRC)
HDRS = wifi_qr.h quirc/quirc.h quirc/quirc_internal.h ../common/priv_drop.h
# float: the ARM926 has no FPU, single precision soft-float is the cheaper call. QUIRC_MAX_REGIONS=65534: with the
# default 254, a textured scene with sensor noise uses up the region table on false finder candidates and the code is
# never found (tests/test_qrscan.py: every noisy frame of the tests failed with 254). Its memory, only while a frame is
# decoded (a window, at most 60 s): struct quirc embeds regions[65534] x 16 B = 1 MB (zeroed by quirc_new), the 16-bit
# label map 460 KB, the image 230 KB, the input buffer 256 KB: about 2.0 MB, 2.2 MB with the process. quirc's own code
# is not ours to warn about.
QFLAGS = -DQUIRC_FLOAT_TYPE=float -DQUIRC_MAX_REGIONS=65534 -Wno-sign-compare -Wno-unused-parameter -Wno-missing-field-initializers

tc100-qrscan.dbg: $(SRCS) $(HDRS) Makefile ../musl.mk | $(MUSL)/bin/musl-gcc
	$(MUSL_CC) $(MUSL_CFLAGS) $(MUSL_LDFLAGS) $(QFLAGS) $(SRCS) -lm -o $@

tc100-qrscan: tc100-qrscan.dbg
	$(CROSS)strip --strip-unneeded -R .comment -o $@ $<

# host builds: the program (tests/test_qrscan.py decodes generated frames with it) and the parser test
host: $(SRCS) $(HDRS)
	$(CC) -O2 -Wall -Wextra -std=gnu11 $(QFLAGS) -o tc100-qrscan-host $(SRCS) -lm

test_wifi_qr: test_wifi_qr.c wifi_qr.c wifi_qr.h
	$(CC) -O1 -g -Wall -Wextra -Werror -std=gnu11 -o $@ test_wifi_qr.c wifi_qr.c

clean:
	rm -f tc100-qrscan tc100-qrscan.dbg tc100-qrscan-host test_wifi_qr *.o
