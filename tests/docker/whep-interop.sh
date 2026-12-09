#!/bin/sh
# Item 35 and roadmap 3.5.0 R2: the Mbed TLS programs against real clients, inside a container (run by
# `sh tests/docker/local-ci.sh whep` and by the CI job "whep-interop"), once per Mbed TLS line: 3.6 LTS (the base image
# of 3.4.x) and 4.1 LTS (docs/linux-port/upgrade-3.5/mbedtls4.md). For each line: Mbed TLS built the way the base image
# does (default configuration + MBEDTLS_SSL_DTLS_SRTP, tests/docker/build-mbedtls.sh), tc100-whep, tc100-httpsd and
# tc100-fetch against it with -Wall -Wextra -Werror, the PRF test of the SRTP keys (src/whep/prf_test.c), then
# tests/whep_interop.py (a fake RTSP source, the daemon, aiortc as the browser), tests/httpsd_interop.py (Python's TLS
# client) and tests/test_fetch.py with HTTPS. The host unit tests without Mbed TLS run once.
# Needs: gcc, cmake, make, python3-pip, bzip2, curl (python:3.12-bookworm plus cmake), network access.
# MBEDTLS_LINES="3 4" (default) selects the lines.
set -eu
REPO=$(cd "$(dirname "$0")/../.." && pwd)
W=${WHEP_WORK:-/tmp/whep-work}
# . pins: MBEDTLS_VERSION/SHA256 (3.6), MBEDTLS4_VERSION/SHA256 (4.1), fetch_sha256 (one place for the checksums)
. "$REPO/.github/ci-pins.sh"
mkdir -p "$W"; cd "$W"
gcc -O2 -Wall -Wextra -Werror -Wno-unused-function -o whep_test "$REPO/src/whep/whep_test.c"
./whep_test
gcc -O2 -Wall -Wextra -Werror -Wno-unused-function -o httpsd_test "$REPO/src/httpsd/httpsd_test.c"
./httpsd_test
# hash-pinned (every package and its dependencies): tests/docker/requirements-whep-interop.txt, made from the .in file with
# pip-compile --generate-hashes
pip install -q --require-hashes -r "$REPO/tests/docker/requirements-whep-interop.txt" 2>&1 | tail -2
for line in ${MBEDTLS_LINES:-3 4}; do
	P=$(sh "$REPO/tests/docker/build-mbedtls.sh" "$line" "$W")
	B="$W/bin-$line"; mkdir -p "$B"
	echo "== Mbed TLS $(basename "$(dirname "$P")") ($P)"
	CF="-Wall -Wextra -Werror -I $P/include -I $REPO/src/common"
	LIBS="-L $P/lib -lmbedtls -lmbedx509 -lmbedcrypto"
	# shellcheck disable=SC2086
	gcc -O2 $CF -I "$REPO/src/whep" -o "$B/prf_test" "$REPO/src/whep/prf_test.c" $LIBS
	"$B/prf_test"
	for prog in whep/tc100_whep httpsd/tc100_httpsd fetch/tc100_fetch; do
		n=$(basename "$prog" | tr _ -)
		# shellcheck disable=SC2086
		gcc -Os $CF -o "$B/$n" "$REPO/src/$prog.c" $LIBS
		strip "$B/$n"
		echo "$n (host build, Mbed TLS static, stripped, bytes): $(wc -c < "$B/$n")"
	done
	cd "$REPO"
	WHEP_DEBUG="${WHEP_DEBUG:-}" WHEP_BIN="$B/tc100-whep" python3 tests/whep_interop.py -v
	HTTPSD_BIN="$B/tc100-httpsd" python3 tests/httpsd_interop.py -v
	# [e2e-tests] the 401 lockout on a kept-alive TLS connection (a skip is a failure here: the address of the container is needed)
	HTTPSD_BIN="$B/tc100-httpsd" python3 -m unittest -v tests.test_httpsd_keepalive_lockout 2>&1 | tee /tmp/lock.log
	! grep -q skipped /tmp/lock.log
	# P36-01: the certificate import (needs the openssl command; keys and certificates are made in a temporary folder)
	command -v openssl >/dev/null || { echo "whep-interop: openssl is needed for tests/httpsd_cert.py"; exit 1; }
	HTTPSD_BIN="$B/tc100-httpsd" python3 tests/httpsd_cert.py -v
	# test_fetch builds tc100_fetch.c itself; with this prefix it must take the HTTPS path (a skip is a failure here)
	TC100_MBEDTLS_PREFIX="$P" TC100_FETCH_REQUIRE_TLS=1 python3 -m unittest tests.test_fetch -v
	cd "$W"
done
echo "whep-interop: ok (Mbed TLS lines: ${MBEDTLS_LINES:-3 4})"
