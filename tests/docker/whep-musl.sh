#!/bin/sh
# tc100-whep, tc100-httpsd and tc100-fetch compiled with musl, the C library of the camera's user space, against both
# Mbed TLS lines (3.6 LTS of the 3.4.x base image, 4.1 LTS of roadmap 3.5.0 R2) with DTLS-SRTP: the daemons are Buildroot
# packages built only in the 40-minute base image build, and the interop test uses glibc, which lets a missing header
# through (a struct timeval broke the base build of d5bf172). Runs in alpine (musl).
#   docker run --rm -v "$PWD:/src:ro" alpine:3.20 sh /src/tests/docker/whep-musl.sh
set -e
# . pins (fetch_sha256 "$MBEDTLS_SHA256" / "$MBEDTLS4_SHA256" happen in build-mbedtls.sh)
. /src/.github/ci-pins.sh
apk add -q build-base cmake python3 curl >/dev/null
for line in 3 4; do
	P=$(sh /src/tests/docker/build-mbedtls.sh "$line" /tmp/mb)
	for prog in whep/tc100_whep httpsd/tc100_httpsd fetch/tc100_fetch; do
		gcc -Os -Wall -Wextra -Werror -I "$P/include" -I /src/src/common -o "/tmp/$(basename $prog)-$line" "/src/src/$prog.c" \
			-L "$P/lib" -lmbedtls -lmbedx509 -lmbedcrypto
	done
	ls -l /tmp/tc100_*-"$line"
done
echo "whep-musl: ok"
