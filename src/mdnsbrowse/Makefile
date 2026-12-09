# tc100-mdnsbrowse: the TC100 cameras of the network from one DNS-SD browse (P36-05, the fleet page). A program of the
# 3.0 system built against musl (src/musl.mk); the packet code is the responder's (src/mdnsd/mdns_pkt.h).
all: tc100-mdnsbrowse
include ../musl.mk

SRCS = mdnsbrowse.c

tc100-mdnsbrowse.dbg: $(SRCS) ../mdnsd/mdns_pkt.h Makefile ../musl.mk | $(MUSL)/bin/musl-gcc
	$(MUSL_CC) $(MUSL_CFLAGS) $(MUSL_LDFLAGS) $(SRCS) -o $@

tc100-mdnsbrowse: tc100-mdnsbrowse.dbg
	$(CROSS)strip --strip-unneeded -R .comment -o $@ $<

# host build (tests/test_fleet.py)
host: $(SRCS)
	$(CC) -O2 -Wall -Wextra -Werror -std=gnu11 -o tc100-mdnsbrowse-host $(SRCS)

clean:
	rm -f tc100-mdnsbrowse tc100-mdnsbrowse.dbg tc100-mdnsbrowse-host *.o
