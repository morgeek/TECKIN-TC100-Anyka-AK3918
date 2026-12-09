# wgctl: the WireGuard helper (docs/linux-port/upgrade-3.5/wireguard.md), a program of the 3.0 system built against
# musl (src/musl.mk). X25519 from Monocypher, vendored unchanged in src/sigcheck.
all: wgctl
include ../musl.mk

SRCS = wgctl.c ../sigcheck/monocypher.c

wgctl.dbg: $(SRCS) Makefile ../musl.mk | $(MUSL)/bin/musl-gcc
	$(MUSL_CC) $(MUSL_CFLAGS) $(MUSL_LDFLAGS) $(SRCS) -o $@

wgctl: wgctl.dbg
	$(CROSS)strip --strip-unneeded -R .comment -o $@ $<

# host build (tests/test_wgctl.py)
host: $(SRCS)
	$(CC) -O2 -Wall -Wextra -Werror -std=gnu11 -o wgctl-host $(SRCS)

clean:
	rm -f wgctl wgctl.dbg wgctl-host *.o
