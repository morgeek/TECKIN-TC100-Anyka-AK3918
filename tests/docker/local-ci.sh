#!/bin/sh
# Local CI in Docker, run BEFORE pushing (the GitHub runs take 15-20 minutes each).
#   sh tests/docker/local-ci.sh tests    # Python regressions + frontend tests (as the CI job)
#   sh tests/docker/local-ci.sh cross    # ARM build of tc100_rtsp, libakuio, httpfront, tc100-mqttd, tc100-onvifd, tc100-logfwd, libnetacl.so (as the kernel job)
#   sh tests/docker/local-ci.sh kernel   # Linux 6.6.y (LINUX_TAG) + patches/kernel-6.6/series + zImage + dtbs (slow the first time)
#   sh tests/docker/local-ci.sh kernel618  # [kernel-6.18] roadmap R4: Linux 6.18.y (LINUX618_TAG) + patches/kernel-6.18 (volume tc100-linux618; NO_DCE=1 = the SD trial build without dead-code elimination; not part of all)
#   sh tests/docker/local-ci.sh whep     # item 35 / R2: whep, httpsd, fetch against real clients on Mbed TLS 3.6 and 4.1 (builds both, needs network; not part of all)
#   sh tests/docker/local-ci.sh fuzz      # [up-fuzz] libFuzzer on the network parsers (clang, 60 s per target; FUZZ_SECONDS=300 for longer, FUZZ_TARGETS="httpsd fetch_resp" for some; not part of all)
#   sh tests/docker/local-ci.sh all      # tests, cross, kernel
# Works from Git Bash on Windows (Docker Desktop) and from Linux. The tree is copied into the container (read-only
# mount): nothing in the working copy is changed. The kernel source and the build objects are kept in the Docker
# volume tc100-linux66 between runs.
set -e
cd "$(dirname "$0")/../.."
SRC=$(pwd -W 2>/dev/null || pwd)
export MSYS_NO_PATHCONV=1
what=${1:-all}
rc=0

run_tests() {
	echo "== tests (python + node, busybox ash)"
	docker run --rm -v "$SRC:/src:ro" node:22-bookworm sh -c '
		apt-get update -qq >/dev/null && apt-get install -y -qq busybox-static python3 gawk mawk original-awk ffmpeg squashfs-tools >/dev/null 2>&1
		cp -r /src /w && cd /w && rm -rf /w/.claude && git config --global --add safe.directory /w
		# host test programs left in the working tree (ignored by git) look newer than their sources after the copy:
		# make would run them instead of building the current code
		rm -f src/tc100rtsp/test_rec src/tc100rtsp/test_rtsp src/tc100rtsp/test_util src/tc100rtsp/test_livemp4 src/tc100rtsp/test_clip src/tc100rtsp/test_adsp src/tc100rtsp/test_aec src/tc100rtsp/test_aacenc src/tc100rtsp/test_sndq src/mqttd/tc100-mqttd-host src/rwconf/rwconf-host src/pcm/tc100-pcm-host src/sigcheck/tc100-sigcheck-host src/supervisord/tc100-supervisord-host src/qrscan/tc100-qrscan-host src/qrscan/test_wifi_qr
		# a git worktree has a .git file pointing outside the copy: give the tests a repository of their own
		if [ -f .git ]; then rm -f .git; git init -q && git add -A >/dev/null 2>&1; fi
		node --test tests/frontend.test.js tests/settings-save.test.js tests/records-timeline.test.js $(ls tests/live-video.test.js tests/whep-live.test.js 2>/dev/null) >/tmp/node.log 2>&1 && echo "node: ok" || { echo "node: FAILED"; tail -30 /tmp/node.log; exit 1; }
		# [up-privdrop] the drop itself needs root: this module runs once as root here (the run below, as an ordinary user,
		# skips those tests and keeps the failing-setuid ones)
		python3 -m unittest tests.test_privdrop >/tmp/privdrop-root.log 2>&1 && echo "privdrop (as root): ok" || { echo "privdrop (as root): FAILED"; tail -30 /tmp/privdrop-root.log; exit 1; }
		# as an ordinary user, like the GitHub runner: root reads through missing permission bits (a restore test
		# passed here and failed there for a week)
		chown -R node /w
		su node -c "git config --global --add safe.directory /w; cd /w && python3 -m unittest discover -s tests" >/tmp/py.log 2>&1
		grep -E "^(FAIL|ERROR):|^Ran|^FAILED|^OK" /tmp/py.log
		# no "Ran N tests" (python3 missing, an import error): not a pass
		grep -q "^Ran [1-9]" /tmp/py.log || { echo "python tests did not run"; tail -20 /tmp/py.log; exit 1; }
		# no known failure any more (audit D1: scripts/jsonflat.awk is portable, tested with every awk present)
		! grep -qE "^(FAIL|ERROR):" /tmp/py.log || { grep -A25 -E "^(FAIL|ERROR):" /tmp/py.log | head -80; exit 1; }' || rc=1
}

run_cross() {
	echo "== ARM cross build (arm-linux-gnueabi, as CI)"
	# [harden] HARDEN=0 in the environment builds without the stack protector and full RELRO, as the CI input "harden"
	docker run --rm -e HARDEN="${HARDEN:-1}" -v "$SRC:/src:ro" debian:bookworm sh -c '
		apt-get update -qq >/dev/null && apt-get install -y -qq gcc-arm-linux-gnueabi make gcc libc6-dev qemu-user python3 busybox-static curl ca-certificates >/dev/null 2>&1
		cp -r /src /w && cd /w && rm -rf /w/.claude && set -e
		# versioned binaries that nothing ships (audit D2): a failed make must not pass on them
		rm -f src/libakuio/libakuio-musl.so src/tc100rtsp/tc100_rtsp src/mqttd/tc100-mqttd src/supervisord/tc100-supervisord src/onvifd/tc100-onvifd src/rwconf/rwconf src/pcm/tc100-pcm src/sigcheck/tc100-sigcheck src/logfwd/tc100-logfwd src/wgctl/wgctl src/mdnsbrowse/tc100-mdnsbrowse src/qrscan/tc100-qrscan src/netacl/libnetacl-musl.so
		case "$HARDEN" in 0) FSSP=-fno-stack-protector ;; *) FSSP=-fstack-protector-strong ;; esac
		arm-linux-gnueabi-gcc -Os -Wall $FSSP -marm -march=armv5te -nostdlib -static -fno-builtin -fno-pic -no-pie -Wl,--build-id=none -s src/httpfront/httpfront.c -o /tmp/httpfront
		arm-linux-gnueabi-gcc -Os -Wall $FSSP -marm -march=armv5te -nostdlib -static -fno-builtin -fno-pic -no-pie -Wl,--build-id=none -s src/mdnsd/mdnsd.c -o /tmp/tc100-mdnsd
		# the freestanding ISP tool (audit D3/D9: isp_flip is rebuilt by the release build)
		arm-linux-gnueabi-gcc -Os -Wall -Werror $FSSP -marm -march=armv5te -nostdlib -static -fno-builtin -fno-pic -no-pie -Wl,--build-id=none -s src/ispflip/isp_flip.c -o /tmp/isp_flip
		# item 35: the SRTP self-test under qemu (the published vectors, on the instruction set of the camera); srtp_bench.c is no longer shipped
		arm-linux-gnueabi-gcc -O2 -Wall -Wextra -Werror -static -march=armv5te -mtune=arm926ej-s -s -o /tmp/srtp-bench src/whep/srtp_bench.c
		qemu-arm /tmp/srtp-bench -t | tail -n 1 | grep -q "all ok" || { qemu-arm /tmp/srtp-bench -t; exit 1; }
		# item 35: STUN (RFC 5769 vectors), SDP and base64 of the WebRTC gateway on the instruction set of the camera
		arm-linux-gnueabi-gcc -O2 -Wall -Wextra -Werror -Wno-unused-function -static -march=armv5te -mtune=arm926ej-s -o /tmp/whep_test src/whep/whep_test.c
		qemu-arm /tmp/whep_test | grep -q "whep_test: all ok" || { qemu-arm /tmp/whep_test; exit 1; }
		# [rec-aac] the AAC encoder (integer only) gives the same bytes on the ARM926 instruction set as on the build host
		gcc -O2 -Wall -Wextra -Werror -o /tmp/aac_host src/tc100rtsp/test_aacenc.c src/tc100rtsp/aacenc.c -lm
		arm-linux-gnueabi-gcc -Os -Wall -Wextra -Werror -static -march=armv5te -mtune=arm926ej-s -mfloat-abi=soft -o /tmp/aac_arm src/tc100rtsp/test_aacenc.c src/tc100rtsp/aacenc.c -lm
		/tmp/aac_host sine /tmp/aac.s16 1000 9000 2 && /tmp/aac_host raw /tmp/aac.s16 /tmp/aac_h.bin 24000 2>/dev/null && qemu-arm /tmp/aac_arm raw /tmp/aac.s16 /tmp/aac_a.bin 24000 2>/dev/null
		cmp /tmp/aac_h.bin /tmp/aac_a.bin && test -s /tmp/aac_a.bin && echo "aacenc: ARM (qemu) = host, $(wc -c < /tmp/aac_a.bin) bytes"
		# [t1-qp] the T1 bench (docs/linux-port/frontier/t1-qp-bench.md): a bench tool, in the test pack only
		make -C src/h265enc CROSS=arm-linux-gnueabi- CFLAGS="-O2 -Wall -Wextra -Werror -march=armv5te -mtune=arm926ej-s -mfloat-abi=soft" qpbench >/tmp/make.log 2>&1 || { tail -30 /tmp/make.log; exit 1; }
		qemu-arm src/h265enc/qpbench --dry -x map=+10,top | grep -q "^p tables 0x0040 1020 0x0a" || { echo "qpbench --dry (qemu)"; exit 1; }
		# [vi-gphys] the camera-side probe of AK39_VI_G_PHYS (test pack only)
		arm-linux-gnueabi-gcc -Os -Wall -Wextra -Werror -static -march=armv5te -mtune=arm926ej-s -mfloat-abi=soft -idirafter /usr/include -idirafter /usr/include/x86_64-linux-gnu -s v3/dev/vi_gphys_probe.c -o /tmp/vi-gphys-probe
		qemu-arm /tmp/vi-gphys-probe --dev /nonexistent 2>&1 | grep -q "open /nonexistent" || { echo "vi-gphys-probe (qemu)"; exit 1; }
		make -C src/tc100rtsp CROSS=arm-linux-gnueabi- >/tmp/make.log 2>&1 || { tail -30 /tmp/make.log; exit 1; }; grep -iE "warning" /tmp/make.log || true
		sh v3/musl/build-musl.sh	# 2026-11-07: the daemons below are musl programs (src/musl.mk)
		make -C src/libakuio CROSS=arm-linux-gnueabi- musl >/tmp/make.log 2>&1 || { tail -30 /tmp/make.log; exit 1; }; grep -iE "warning" /tmp/make.log || true
		make -C src/mqttd CROSS=arm-linux-gnueabi- >/tmp/make.log 2>&1 || { tail -30 /tmp/make.log; exit 1; }; grep -iE "warning" /tmp/make.log || true
		make -C src/supervisord CROSS=arm-linux-gnueabi- >/tmp/make.log 2>&1 || { tail -30 /tmp/make.log; exit 1; }; grep -iE "warning" /tmp/make.log || true
		make -C src/onvifd CROSS=arm-linux-gnueabi- >/tmp/make.log 2>&1 || { tail -30 /tmp/make.log; exit 1; }; grep -iE "warning" /tmp/make.log || true
		make -C src/rwconf CROSS=arm-linux-gnueabi- >/tmp/make.log 2>&1 || { tail -30 /tmp/make.log; exit 1; }; grep -iE "warning" /tmp/make.log || true
		make -C src/pcm CROSS=arm-linux-gnueabi- >/tmp/make.log 2>&1 || { tail -30 /tmp/make.log; exit 1; }; grep -iE "warning" /tmp/make.log || true
		make -C src/sigcheck CROSS=arm-linux-gnueabi- >/tmp/make.log 2>&1 || { tail -30 /tmp/make.log; exit 1; }; grep -iE "warning" /tmp/make.log || true
		make -C src/logfwd CROSS=arm-linux-gnueabi- >/tmp/make.log 2>&1 || { tail -30 /tmp/make.log; exit 1; }; grep -iE "warning" /tmp/make.log || true
		make -C src/qrscan CROSS=arm-linux-gnueabi- >/tmp/make.log 2>&1 || { tail -30 /tmp/make.log; exit 1; }; grep -iE "warning" /tmp/make.log || true
		make -C src/wgctl CROSS=arm-linux-gnueabi- >/tmp/make.log 2>&1 || { tail -30 /tmp/make.log; exit 1; }; grep -iE "warning" /tmp/make.log || true
		make -C src/mdnsbrowse CROSS=arm-linux-gnueabi- >/tmp/make.log 2>&1 || { tail -30 /tmp/make.log; exit 1; }; grep -iE "warning" /tmp/make.log || true
		make -C src/netacl CROSS=arm-linux-gnueabi- musl >/tmp/make.log 2>&1 || { tail -30 /tmp/make.log; exit 1; }; grep -iE "warning" /tmp/make.log || true
		sh tests/check-libc-data-imports.sh src/tc100rtsp	# rc27 R3: no libc variable through the stand-in libc
		python3 -m unittest tests.test_musl_programs_qemu	# the musl programs under qemu with the real musl loader
		python3 -m unittest tests.test_qrscan 2>&1 | tail -n 3; python3 -m unittest tests.test_qrscan.QrScanArm 2>&1 | grep -q "^OK$" || { python3 -m unittest -v tests.test_qrscan.QrScanArm; exit 1; }	# [qrwifi-3.5] the ARM build decodes a frame (qemu)
		# [harden] the canary and full RELRO in the ARM builds (and a smashed stack caught under qemu); HARDEN=0: absent
		python3 -m unittest tests.test_harden
		for b in src/mqttd/tc100-mqttd src/supervisord/tc100-supervisord src/onvifd/tc100-onvifd src/rwconf/rwconf src/pcm/tc100-pcm src/sigcheck/tc100-sigcheck src/logfwd/tc100-logfwd src/wgctl/wgctl src/mdnsbrowse/tc100-mdnsbrowse src/qrscan/tc100-qrscan src/netacl/libnetacl-musl.so; do
			n=$(arm-linux-gnueabi-readelf --dyn-syms -W $b | grep -c " __stack_chk_fail$" || true)
			if [ "$HARDEN" != 0 ] && [ "$n" = 0 ]; then echo "$b: no stack protector"; exit 1; fi
			if [ "$HARDEN" = 0 ] && [ "$n" != 0 ]; then echo "$b: stack protector with HARDEN=0"; exit 1; fi
		done
		for b in /tmp/httpfront /tmp/tc100-mdnsd /tmp/isp_flip; do
			if [ "$HARDEN" != 0 ]; then grep -q "stack smashing detected" $b || { echo "$b: no stack protector"; exit 1; }; fi
		done
		echo "harden (HARDEN=$HARDEN): ok"
		test -s src/tc100rtsp/tc100_rtsp && test -s src/libakuio/libakuio-musl.so && test -s src/mqttd/tc100-mqttd && test -s src/supervisord/tc100-supervisord && test -s src/onvifd/tc100-onvifd && test -s src/rwconf/rwconf && test -s src/pcm/tc100-pcm && test -s src/sigcheck/tc100-sigcheck && test -s src/logfwd/tc100-logfwd && test -s src/qrscan/tc100-qrscan && test -s src/netacl/libnetacl-musl.so
		echo "rwconf (stripped, bytes): $(wc -c < src/rwconf/rwconf)"
		echo "tc100-pcm (stripped, bytes): $(wc -c < src/pcm/tc100-pcm)"
		echo "tc100-sigcheck (stripped, bytes): $(wc -c < src/sigcheck/tc100-sigcheck)"
		echo "httpfront (stripped, bytes): $(wc -c < /tmp/httpfront)"
		echo "tc100-mqttd (stripped, bytes): $(wc -c < src/mqttd/tc100-mqttd)"
		echo "tc100-supervisord (stripped, bytes): $(wc -c < src/supervisord/tc100-supervisord)"
		echo "tc100-onvifd (stripped, bytes): $(wc -c < src/onvifd/tc100-onvifd)"
		echo "tc100-logfwd (stripped, bytes): $(wc -c < src/logfwd/tc100-logfwd)"
		echo "tc100-qrscan (stripped, bytes): $(wc -c < src/qrscan/tc100-qrscan)"
		echo "wgctl (stripped, bytes): $(wc -c < src/wgctl/wgctl)"
		echo "tc100-mdnsbrowse (stripped, bytes): $(wc -c < src/mdnsbrowse/tc100-mdnsbrowse)"
		echo "libnetacl-musl.so (stripped, bytes): $(wc -c < src/netacl/libnetacl-musl.so)"
		make -C src/tc100rtsp test_rtsp >/dev/null 2>&1 && echo "host test build: ok"
		# the httpfront native routes against their CGIs under busybox ash (audit 2026-11-24 T1: test_httpfront_poll ran
		# nowhere); they skip without qemu-arm, which is here: a skip is a failure
		python3 -m unittest -v tests.test_httpfront_qemu tests.test_httpfront_native tests.test_httpfront_dash tests.test_httpfront_poll tests.test_httpfront_apitoken tests.test_httpfront_e2e >/tmp/hf.log 2>&1 || { cat /tmp/hf.log; exit 1; }; grep -E "^(Ran|OK)|skipped" /tmp/hf.log
		! grep -q "skipped" /tmp/hf.log || { echo "httpfront qemu tests skipped"; exit 1; }
		echo "cross: ok"' || rc=1
}

run_whep() {
	echo "== item 35 / R2: tc100-whep (aiortc), tc100-httpsd, tc100-fetch on Mbed TLS 3.6 and 4.1 (built in the container; needs network)"
	docker volume create tc100-whep >/dev/null
	# the Mbed TLS programs no longer build against the distribution's libmbedtls-dev (2.28): the tests stage runs
	# tests.test_fetch over HTTP only, its HTTPS half runs here once per Mbed TLS line
	docker run --rm -v "$SRC:/src:ro" -v tc100-whep:/tmp/whep-work python:3.12-bookworm sh -c 'apt-get update -qq >/dev/null && apt-get install -y -qq cmake >/dev/null 2>&1; cp -r /src /w && cd /w && rm -rf /w/.claude && sh tests/docker/whep-interop.sh' || rc=1
	docker run --rm -v "$SRC:/src:ro" alpine:3.20 sh /src/tests/docker/whep-musl.sh | tail -n 1 || rc=1
}

run_fuzz() {
	echo "== fuzz (libFuzzer + AddressSanitizer + UBSan, ${FUZZ_SECONDS:-60} s per target; crash inputs and logs in tests/fuzz/out/)"
	# the same script as the CI job (tests/fuzz/run.sh), on the runner's distribution; the tree is read-only, only
	# tests/fuzz/out (ignored by git) is written, by the container user
	rm -rf tests/fuzz/out; mkdir -p tests/fuzz/out
	docker run --rm -v "$SRC:/src:ro" -v "$SRC/tests/fuzz/out:/out" ubuntu:24.04 sh -c '
		apt-get update -qq >/dev/null && apt-get install -y -qq clang >/dev/null 2>&1
		cp -r /src /w && cd /w && rm -rf /w/.claude /w/tests/fuzz/out
		# the work directory is in the container (a bind mount of a Windows folder is slow for the thousands of corpus files);
		# only what a finding needs is copied back: the logs and the crash, timeout, oom and leak inputs
		sh tests/fuzz/run.sh -t '"${FUZZ_SECONDS:-60}"' -j "$(nproc)" -o /tmp/fuzz-out '"${FUZZ_TARGETS:-}"'; r=$?
		for d in /tmp/fuzz-out/*/; do
			t=$(basename "$d"); [ "$t" = bin ] && continue
			mkdir -p "/out/$t"; cp "$d"log "$d"crash-* "$d"timeout-* "$d"oom-* "$d"leak-* "/out/$t/" 2>/dev/null
		done
		exit $r' || rc=1
}

run_kernel() {
	echo "== kernel (stable tag from ci-pins.sh + series, zImage + dtbs)"
	docker volume create tc100-linux66 >/dev/null
	docker run --rm -v "$SRC:/src:ro" -v tc100-linux66:/k debian:bookworm sh -c '
		apt-get update -qq >/dev/null && apt-get install -y -qq build-essential bc libssl-dev libelf-dev flex bison \
			gcc-arm-linux-gnueabi git curl ca-certificates device-tree-compiler u-boot-tools python3 >/dev/null 2>&1
		set -e
		. /src/.github/ci-pins.sh
		# one directory per pinned tag, so that an old volume content never mixes with a new base
		KD=/k/linux-$LINUX_TAG
		[ -d "$KD" ] || git_clone_pinned "$LINUX_TAG" "$LINUX_COMMIT" "$KD" $LINUX_URLS
		cd "$KD" && git config user.email ci@example.invalid && git config user.name ci
		git am --abort >/dev/null 2>&1 || true
		git reset -q --hard "$LINUX_COMMIT"
		git am -q --whitespace=nowarn /src/patches/kernel-6.6/series/*.patch
		mkdir -p firmware/rtlwifi
		echo "$RTL8188FU_FW_SHA256  firmware/rtlwifi/rtl8188fufw.bin" | sha256sum -c - >/dev/null 2>&1 || fetch_sha256 "$RTL8188FU_FW_SHA256" firmware/rtlwifi/rtl8188fufw.bin $RTL8188FU_FW_URLS
		cp /src/patches/kernel-6.6/defconfig_cma .config
		make -s ARCH=arm CROSS_COMPILE=arm-linux-gnueabi- olddefconfig
		# no stale image may pass for a new one: the pipe below hides the exit status of make
		rm -f arch/arm/boot/zImage vmlinux
		make -s ARCH=arm CROSS_COMPILE=arm-linux-gnueabi- -j"$(nproc)" zImage dtbs >/k/build.log 2>&1 || echo "make failed" >>/k/build.log
		grep -E "warning:|error:|Error|undefined reference|ld: |make failed" /k/build.log | grep -v "^scripts/" | head -60
		! grep -q "make failed" /k/build.log
		test -s arch/arm/boot/zImage && ls -l arch/arm/boot/zImage arch/arm/boot/dts/anyka/*.dtb
		# [ci-1204] AU-46: the flash budget gate of the CI kernel job, on the same uImage (zImage + DTB, oipc.img):
		# the KERNEL partition, and the 0x1ce000 bytes that the hand-made flashload of the cameras of 2026-10-24 reads
		DTB=$(find arch/arm/boot/ -name "*tc100*.dtb" | head -n 1); test -n "$DTB"
		cat arch/arm/boot/zImage "$DTB" > /tmp/zImage-dtb
		mkimage -A arm -O linux -T kernel -C none -a 0x80008000 -e 0x80008000 -n "Linux 6.6 True V3 CMA16+ALSA" -d /tmp/zImage-dtb /tmp/oipc.img >/dev/null
		python3 /src/scripts/flash_budget.py --kernel /tmp/oipc.img
		n=$(wc -c < /tmp/oipc.img); echo "oipc.img: $n bytes (limit 1892352 = 0x1ce000)"
		[ "$n" -le 1892352 ] || { echo "kernel is $n bytes: more than the 0x1ce000 that the first hand-made flashload reads"; exit 1; }
		echo "kernel: ok"' || rc=1
}

# [kernel-6.18] roadmap 3.5.0 R4: the 6.18 series, as the second CI kernel job (build-kernel-linux618.yml), in a volume of
# its own (never tc100-linux66). The 0x1ce000 gate applies unless NO_DCE=1 (SD trial kernel of KERNEL-6.18-A, never flashed).
run_kernel618() {
	echo "== kernel618 (LINUX618_TAG + patches/kernel-6.18/series, zImage + dtbs${NO_DCE:+, without dead-code elimination})"
	docker volume create tc100-linux618 >/dev/null
	docker run --rm -e NO_DCE="${NO_DCE:-}" -v "$SRC:/src:ro" -v tc100-linux618:/k debian:bookworm sh -c '
		apt-get update -qq >/dev/null && apt-get install -y -qq build-essential bc libssl-dev libelf-dev flex bison 			gcc-arm-linux-gnueabi git curl ca-certificates device-tree-compiler u-boot-tools python3 >/dev/null 2>&1
		set -e
		. /src/.github/ci-pins.sh
		KD=/k/linux-$LINUX618_TAG
		[ -d "$KD" ] || git_clone_pinned "$LINUX618_TAG" "$LINUX618_COMMIT" "$KD" $LINUX_URLS
		cd "$KD" && git config user.email ci@example.invalid && git config user.name ci
		git am --abort >/dev/null 2>&1 || true
		git reset -q --hard "$LINUX618_COMMIT"
		git am -q --whitespace=nowarn /src/patches/kernel-6.18/series/*.patch
		mkdir -p firmware/rtlwifi
		echo "$RTL8188FU_FW_SHA256  firmware/rtlwifi/rtl8188fufw.bin" | sha256sum -c - >/dev/null 2>&1 || fetch_sha256 "$RTL8188FU_FW_SHA256" firmware/rtlwifi/rtl8188fufw.bin $RTL8188FU_FW_URLS
		cp /src/patches/kernel-6.18/defconfig .config
		[ -z "$NO_DCE" ] || sed -i "s/^CONFIG_LD_DEAD_CODE_DATA_ELIMINATION=y$/# CONFIG_LD_DEAD_CODE_DATA_ELIMINATION is not set/" .config
		make -s ARCH=arm CROSS_COMPILE=arm-linux-gnueabi- olddefconfig
		rm -f arch/arm/boot/zImage vmlinux
		make -s ARCH=arm CROSS_COMPILE=arm-linux-gnueabi- -j"$(nproc)" zImage dtbs >/k/build618.log 2>&1 || echo "make failed" >>/k/build618.log
		grep -E "error:|Error|undefined reference|ld: |make failed" /k/build618.log | grep -v "^scripts/" | head -60
		! grep -q "make failed" /k/build618.log
		test -s arch/arm/boot/zImage && ls -l arch/arm/boot/zImage arch/arm/boot/dts/anyka/*.dtb
		echo "warnings: $(grep -c "warning:" /k/build618.log) (README of the series: 59 -Wmissing-prototypes and 1 -Wempty-body are the 6.18 flags)"
		DTB=$(find arch/arm/boot/ -name "*tc100*.dtb" | head -n 1); test -n "$DTB"
		cat arch/arm/boot/zImage "$DTB" > /tmp/zImage-dtb
		mkimage -A arm -O linux -T kernel -C none -a 0x80008000 -e 0x80008000 -n "Linux 6.18 TC100 R4 trial" -d /tmp/zImage-dtb /tmp/oipc.img >/dev/null
		python3 /src/scripts/flash_budget.py --kernel /tmp/oipc.img
		n=$(wc -c < /tmp/oipc.img); echo "oipc.img (6.18): $n bytes (limit 1892352 = 0x1ce000, margin $((1892352 - n)))"
		if [ -n "$NO_DCE" ]; then echo "NO_DCE: SD trial only, 0x1ce000 gate skipped"; else
		[ "$n" -le 1892352 ] || { echo "kernel is $n bytes: more than the 0x1ce000 that the first hand-made flashload reads"; exit 1; }; fi
		echo "kernel618: ok"' || rc=1
}

case "$what" in
	tests) run_tests ;;
	cross) run_cross ;;
	kernel) run_kernel ;;
	kernel618) run_kernel618 ;;
	whep) run_whep ;;
	fuzz) run_fuzz ;;
	all) run_tests; run_cross; run_kernel ;;
	*) echo "usage: $0 tests|cross|kernel|kernel618|whep|fuzz|all"; exit 2 ;;
esac
[ "$rc" = 0 ] && echo "== local CI: ok" || echo "== local CI: FAILED"
exit $rc
