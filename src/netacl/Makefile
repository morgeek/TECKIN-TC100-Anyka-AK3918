# libnetacl-musl.so: LD_PRELOAD LAN-only filter for musl programs (dropbear, busybox telnetd/ftpd).
# Built against musl 1.2.6 (src/musl.mk), the camera's libc on Linux 6.6 / 3.x.
CROSS ?= arm-linux-gnueabi-

all: musl

musl: libnetacl-musl.so

include ../musl.mk

libnetacl-musl.dbg.so: netacl.c netacl.h Makefile ../musl.mk | $(MUSL)/bin/musl-gcc
	$(MUSL_CC) $(filter-out -fno-pie,$(MUSL_CFLAGS)) -fPIC -shared -Wl,-soname,libnetacl.so -Wl,-z,max-page-size=4096,-z,common-page-size=4096 -Wl,--hash-style=both $(HARDEN_LDFLAGS) -o $@ netacl.c

libnetacl-musl.so: libnetacl-musl.dbg.so
	$(CROSS)strip --strip-unneeded -R .comment -o $@ $<

clean:
	rm -f libnetacl-musl.so libnetacl-musl.dbg.so *.o
