# tc100-onvifd: a program of the 3.0 system, built against musl 1.2.6, the C library of the camera's base system (see
# src/musl.mk; sysroot from v3/musl/build-musl.sh). Until 2026-11-07 it ran under the vendor uClibc loader with a
# stand-in libc made at link time.
all: tc100-onvifd
include ../musl.mk

SRCS = onvifd.c onvif_config.c onvif_xml.c onvif_services.c onvif_events.c onvif_net.c

tc100-onvifd.dbg: $(SRCS) onvifd.h Makefile ../musl.mk | $(MUSL)/bin/musl-gcc
	$(MUSL_CC) $(MUSL_CFLAGS) $(MUSL_LDFLAGS) $(SRCS) -o $@

tc100-onvifd: tc100-onvifd.dbg
	$(CROSS)strip --strip-unneeded -R .comment -o $@ $<

# host build for tests/test_onvifd.py (gcc of the build host)
host: $(SRCS) onvifd.h
	$(CC) -O1 -Wall -Wextra -std=gnu11 -o tc100-onvifd-host $(SRCS)

clean:
	rm -f tc100-onvifd tc100-onvifd.dbg tc100-onvifd-host *.o stubs.c defined.txt imports.txt libc.so.0
