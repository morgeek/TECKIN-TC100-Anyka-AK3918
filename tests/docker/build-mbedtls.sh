#!/bin/sh
# Mbed TLS for the host tests of tc100-httpsd, tc100-whep and tc100-fetch, one line at a time (roadmap 3.5.0 R2: the
# programs build against Mbed TLS 3.6 LTS, the base image of 3.4.x, and 4.1 LTS, docs/linux-port/upgrade-3.5/mbedtls4.md):
#   sh tests/docker/build-mbedtls.sh 3|4 WORKDIR    -> prints the install prefix (include/, lib/ with static libraries)
# The pinned release tarball (.github/ci-pins.sh: MBEDTLS_* = 3.6, MBEDTLS4_* = 4.1; the 4.x tarball carries
# TF-PSA-Crypto), the default configuration plus MBEDTLS_SSL_DTLS_SRTP (as the base image), built with CMake (the only
# build system of 4.x). Kept in WORKDIR between runs. Needs: cmake, make, gcc, python3, bzip2, curl.
set -eu
REPO=$(cd "$(dirname "$0")/../.." && pwd)
. "$REPO/.github/ci-pins.sh"
case "${1:-}" in
	3) V=$MBEDTLS_VERSION; SHA=$MBEDTLS_SHA256; URL=$MBEDTLS_URL ;;
	4) V=$MBEDTLS4_VERSION; SHA=$MBEDTLS4_SHA256; URL=$MBEDTLS4_URL ;;
	*) echo "usage: $0 3|4 WORKDIR" >&2; exit 2 ;;
esac
W=${2:?WORKDIR}
P="$W/mbedtls-$V/inst"
if [ ! -f "$P/lib/libmbedtls.a" ]; then
	mkdir -p "$W"; cd "$W"
	rm -rf "mbedtls-$V"
	[ -f "mbedtls-$V.tar.bz2" ] && echo "$SHA  mbedtls-$V.tar.bz2" | sha256sum -c - >/dev/null 2>&1 || fetch_sha256 "$SHA" "mbedtls-$V.tar.bz2" "$URL"
	tar xjf "mbedtls-$V.tar.bz2"
	cd "mbedtls-$V"
	python3 scripts/config.py set MBEDTLS_SSL_DTLS_SRTP
	cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DENABLE_TESTING=OFF -DENABLE_PROGRAMS=OFF \
		-DMBEDTLS_FATAL_WARNINGS=OFF -DCMAKE_INSTALL_PREFIX="$P" -DCMAKE_INSTALL_LIBDIR=lib >"$W/cmake-$V.log" 2>&1 \
		|| { tail -20 "$W/cmake-$V.log" >&2; exit 1; }
	cmake --build build -j"$(nproc)" >"$W/build-$V.log" 2>&1 || { grep -m10 -E "error|Error" "$W/build-$V.log" >&2; exit 1; }
	cmake --install build >/dev/null
	test -f "$P/lib/libmbedtls.a" && test -f "$P/lib/libmbedcrypto.a"
fi
echo "$P"
