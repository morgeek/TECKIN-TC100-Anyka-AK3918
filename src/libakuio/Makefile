# libakuio: free replacement for the vendor library (see libakuio.c)
# Built against musl (src/musl.mk) for Linux 6.6 / 3.x firmware; tc100_rtsp links libakuio.c directly.
CROSS ?= arm-linux-gnueabi-

all: musl

musl: libakuio-musl.so

include ../musl.mk

libakuio-musl.dbg.so: libakuio.c ak39_venc.h Makefile ../musl.mk | $(MUSL)/bin/musl-gcc
	$(MUSL_CC) $(filter-out -fno-pie,$(MUSL_CFLAGS)) -fPIC -shared -I. -Wl,-soname,libakuio.so -Wl,--hash-style=both -o $@ libakuio.c

libakuio-musl.so: libakuio-musl.dbg.so
	$(CROSS)strip --strip-unneeded -R .comment -o $@ $<

# host test of the allocator (no device needed)
selftest: libakuio.c selftest.c ak39_venc.h
	gcc -Wall -Wextra -O2 -DAKUIO_SELFTEST -I. libakuio.c selftest.c -o selftest.bin -lpthread
	./selftest.bin

clean:
	rm -f libakuio-musl.so libakuio-musl.dbg.so *.o selftest.bin
