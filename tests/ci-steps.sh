#!/bin/sh
# tests/ci-steps.sh — shared build and verification steps for local-ci.sh and GitHub Actions (AU-46).
# Usage:
#   sh tests/ci-steps.sh freestanding [OUTDIR]   # build httpfront, tc100-mdnsd, isp_flip (respects HARDEN=0|1)
#   sh tests/ci-steps.sh musl                    # build musl sysroot + all musl daemons + libnetacl-musl.so
#   sh tests/ci-steps.sh kernel-size <oipc.img>  # enforce 0x1ce000 (1,892,352 B) U-Boot load limit
set -eu
CROSS="${CROSS:-arm-linux-gnueabi-}"
case "${HARDEN:-1}" in 0) FSSP=-fno-stack-protector ;; *) FSSP=-fstack-protector-strong ;; esac

case "${1:-}" in
  freestanding)
    OUT="${2:-/tmp}"
    mkdir -p "$OUT"
    "${CROSS}gcc" -Os -Wall $FSSP -marm -march=armv5te -nostdlib -static -fno-builtin -fno-pic -no-pie -Wl,--build-id=none -s src/httpfront/httpfront.c -o "$OUT/httpfront"
    "${CROSS}gcc" -Os -Wall $FSSP -marm -march=armv5te -nostdlib -static -fno-builtin -fno-pic -no-pie -Wl,--build-id=none -s src/mdnsd/mdnsd.c -o "$OUT/tc100-mdnsd"
    "${CROSS}gcc" -Os -Wall -Werror $FSSP -marm -march=armv5te -nostdlib -static -fno-builtin -fno-pic -no-pie -Wl,--build-id=none -s src/ispflip/isp_flip.c -o "$OUT/isp_flip"
    ;;
  musl)
    sh v3/musl/build-musl.sh
    for d in mqttd supervisord onvifd rwconf pcm sigcheck logfwd qrscan; do
      make -C "src/$d" CROSS="$CROSS" >/dev/null
    done
    make -C src/netacl CROSS="$CROSS" musl >/dev/null
    ;;
  kernel-size)
    IMG="${2:-output/oipc.img}"
    MAX=1892352 # 0x1ce000: U-Boot load ceiling before 0x821ce000
    SZ=$(wc -c < "$IMG")
    echo "kernel-size: $IMG = $SZ bytes (max $MAX)"
    [ "$SZ" -le "$MAX" ] || { echo "ERROR: $IMG exceeds 0x1ce000 limit ($SZ > $MAX)" >&2; exit 1; }
    ;;
  *)
    echo "usage: $0 freestanding [OUTDIR] | musl | kernel-size <oipc.img>" >&2
    exit 2
    ;;
esac
