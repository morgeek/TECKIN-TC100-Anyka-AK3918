#!/bin/sh
# Item 35: the WHEP daemon against a real WebRTC client (aiortc), inside a container (run by
# `sh tests/docker/local-ci.sh whep` and by the CI job "whep-interop"). Builds Mbed TLS 3.6.7 (3.6 LTS) the way the base image
# does (default configuration + MBEDTLS_SSL_DTLS_SRTP), the daemon against it with -Wall -Wextra -Werror, runs the host
# unit tests, then tests/whep_interop.py: a fake RTSP source (H.264 from aiortc's own encoder, PCMA), the daemon, and
# aiortc as the browser. Needs: gcc, make, python3-pip, bzip2, curl (python:3.12-bookworm has them), network access.
set -eu
REPO=$(cd "$(dirname "$0")/../.." && pwd)
W=${WHEP_WORK:-/tmp/whep-work}
# . pins: MBEDTLS_VERSION, MBEDTLS_SHA256, fetch_sha256 (one place for the checksum)
. "$REPO/.github/ci-pins.sh"
MB=$MBEDTLS_VERSION
mkdir -p "$W"; cd "$W"
if [ ! -f "mbedtls-$MB/library/libmbedtls.a" ]; then
	rm -rf "mbedtls-$MB"
	fetch_sha256 "$MBEDTLS_SHA256" "mbedtls-$MB.tar.bz2" "$MBEDTLS_URL"
	tar xjf "mbedtls-$MB.tar.bz2"
	cd "mbedtls-$MB"
	python3 scripts/config.py set MBEDTLS_SSL_DTLS_SRTP
	make -s -j"$(nproc)" lib >/dev/null
fi
cd "$W"
gcc -O2 -Wall -Wextra -Werror -Wno-unused-function -o whep_test "$REPO/src/whep/whep_test.c"
./whep_test
gcc -Os -Wall -Wextra -Werror -I "mbedtls-$MB/include" -I "$REPO/src/common" -o tc100-whep "$REPO/src/whep/tc100_whep.c" \
	-L "mbedtls-$MB/library" -lmbedtls -lmbedx509 -lmbedcrypto
strip tc100-whep
echo "tc100-whep (host build, stripped, bytes): $(wc -c < tc100-whep)"
gcc -O2 -Wall -Wextra -Werror -Wno-unused-function -o httpsd_test "$REPO/src/httpsd/httpsd_test.c"
./httpsd_test
gcc -Os -Wall -Wextra -Werror -I "mbedtls-$MB/include" -I "$REPO/src/common" -o tc100-httpsd "$REPO/src/httpsd/tc100_httpsd.c" \
	-L "mbedtls-$MB/library" -lmbedtls -lmbedx509 -lmbedcrypto
strip tc100-httpsd
echo "tc100-httpsd (host build, stripped, bytes): $(wc -c < tc100-httpsd)"
# hash-pinned (every package and its dependencies): tests/docker/requirements-whep-interop.txt, made from the .in file with
# pip-compile --generate-hashes
pip install -q --require-hashes -r "$REPO/tests/docker/requirements-whep-interop.txt" 2>&1 | tail -2
cd "$REPO"
WHEP_DEBUG="${WHEP_DEBUG:-}" WHEP_BIN="$W/tc100-whep" LD_LIBRARY_PATH="$W/mbedtls-$MB/library" python3 tests/whep_interop.py -v
HTTPSD_BIN="$W/tc100-httpsd" LD_LIBRARY_PATH="$W/mbedtls-$MB/library" python3 tests/httpsd_interop.py -v
