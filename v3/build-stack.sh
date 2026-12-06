#!/bin/sh
# build-stack.sh: the free user space of the 3.0 firmware, from git and the CI build products only.
#
#   v3/build-stack.sh PACK BASE.cpio.gz OUT
#     PACK  folder with the binaries CI compiles: tc100_rtsp (musl, libakuio linked in), httpfront, tc100-mdnsd, tc100-mqttd, tc100-onvifd, tc100-supervisord (optional)
#     BASE  our Buildroot base root filesystem (artifact tc100-base-rootfs)
#     OUT   gets tree/ (the user space as plain files, also what goes on the SD card) and stack.sqfs (+ .md5),
#           the image of the flash partition "stack"
#
# No vendor file goes in: only the camera's sensor tuning (isp.conf) comes from the user's own camera at install
# time (partition "vendor", or config/ on the card; see v3/install/; no vendor library is used since 3.0.1-rc34). Every file is a plain file (no symbolic links),
# so the same tree can be copied to a FAT card. Needs: cpio, gzip, xz, mksquashfs, and readelf (READELF, default
# arm-linux-gnueabi-readelf).
set -eu
PACK=${1:?usage: build-stack.sh PACK BASE.cpio.gz OUT}
BASE=${2:?base rootfs}
OUT=${3:?output folder}
REPO=$(cd "$(dirname "$0")/.." && pwd)
READELF=${READELF:-arm-linux-gnueabi-readelf}
# The stack partition is 0x393000 bytes since the flash layout F6, but this release is the migration one: the cameras
# still on the old layout (stack 0x2b3000) install it with their own update66.sh, which refuses an image larger than
# their partition, and the old vendor image stays readable only while the stack image ends before 0x2b3000
# (docs/linux-port/a-faire-implementeur.md, F6). The next release raises it to 3747840.
STACK_MAX=${STACK_MAX:-2830336}		# F6 migration release: the old partition size (0x2b3000)
case "$BASE" in /*) ;; *) BASE=$PWD/$BASE ;; esac
mkdir -p "$OUT"; OUT=$(cd "$OUT" && pwd)
W=$(mktemp -d); trap 'rm -rf "$W"' EXIT
T=$OUT/tree; rm -rf "$T"; mkdir -p "$T"

# 1. From git: web UI, scripts, services, defaults, sounds, the 6.6 glue and the install / update tools
cd "$REPO"
cp -r www scripts controlscripts sounds VERSION "$T"/
# the built-in speaker clips as G.711 A-law, half the size (audit 2026-11-06 S7, owner); speaker-play.sh plays both
python3 scripts/pcm2alaw.py "$T/sounds"
mkdir -p "$T/v3/linux66-sd" "$T/config"
cp v3/autorun-linux66.sh "$T/v3/"
for f in v3/linux66-sd/*; do
	case "${f##*/}" in README.md) continue ;; esac
	cp "$f" "$T/v3/linux66-sd/"
done
[ -d v3/install ] && cp -r v3/install "$T/v3/"
cp -r v3/board "$T/v3/"	# board profiles, chosen at each start (v3/install/hwcheck.sh)
cp config/*.dist "$T/config/"	# the sensor tuning comes from the camera (v3/install)
cp -r config/autostart "$T/config/"
rm -f "$T/config/autostart/ftp-server"
# free programs of the repo that the 6.6 system uses: rwconf and tc100-logfwd are musl programs since 2026-11-07 (the
# camera's own libc, src/musl.mk); busybox (bin/) is the stock firmware's uClibc helper of the SD hook
mkdir -p "$T/bin" "$T/lib" "$T/tc100test"
for b in busybox isp_flip rwconf setconf tc100-logfwd tc100-sigcheck telegram; do
	[ -f "bin/$b" ] || { echo "build-stack: bin/$b missing (rwconf, tc100-sigcheck and isp_flip are built from src/ by the release build: make -C src/rwconf, see build-kernel-linux66.yml)"; exit 1; }
	cp "bin/$b" "$T/bin/"
done
[ -f "lib/libnetacl-musl.so" ] || { echo "build-stack: lib/libnetacl-musl.so missing (built from src/netacl by the release build, see build-kernel-linux66.yml)"; exit 1; }
cp lib/libnetacl-musl.so "$T/lib/"	# the filter for the musl programs (busybox telnetd/ftpd; netacl_exec preloads it)
# what CI compiles
cp "$PACK/tc100_rtsp" "$PACK/httpfront" "$PACK/tc100-mdnsd" "$PACK/tc100-mqttd" "$PACK/tc100-onvifd" "$T/tc100test/"
[ -f "$PACK/tc100-supervisord" ] && cp "$PACK/tc100-supervisord" "$T/tc100test/"
cp v3/linux66-sd/rtsp-launch.sh "$T/tc100test/"
find "$T" \( -name '*.bak*' -o -name '*.orig' -o -name '._*' -o -name '*.pyc' \) -exec rm -f {} +
find "$T" -type d -name '__pycache__' -exec rm -rf {} +
# JavaScript and the inline <script>/<style> of the pages minified in this tree only (audit 2026-11-06 S5, owner: not
# the shell, which stays readable over ssh; git keeps the readable files). src/webui/minify.mjs needs esbuild
# (npm install --prefix src/webui): MINIFY_WWW=1 (the CI) makes it mandatory; otherwise a build without it ships the
# files as they are, which work the same, only bigger.
if command -v node >/dev/null 2>&1; then
	node src/webui/minify.mjs "$T/www" && mrc=0 || mrc=$?
else
	echo "build-stack: no node" >&2; mrc=3
fi
if [ "$mrc" != 0 ]; then
	[ "$mrc" = 3 ] && [ "${MINIFY_WWW:-auto}" != 1 ] || { echo "build-stack: web minification failed ($mrc)" >&2; exit 1; }
	echo "build-stack: web files not minified (no esbuild)" >&2
fi
# the big files every page load fetches also as .gz: busybox httpd (FEATURE_HTTPD_GZIP) sends the .gz to browsers that
# accept gzip (about a quarter of the bytes over Wi-Fi) and the plain file otherwise, so a file without .gz still works.
# Only these four (audit 2026-11-06 S1b, owner; item 60.1: fr.js stays plain in squashfs xz, saving ~40 KB)
GZ_WWW="scripts/index.bundle.min.js settings.html css/ui.pico.min.css scripts/view_records.bundle.min.js"
for f in $GZ_WWW; do
	[ -f "$T/www/$f" ] || { echo "build-stack: www/$f missing (GZ_WWW)" >&2; exit 1; }
	gzip -9 -k -n "$T/www/$f"
done

# 2. Free tools of the Buildroot base that the initramfs leaves out (v3/initramfs-prune.txt), with the libraries
#    they need that the initramfs does not have, and the CA bundle for curl
mkdir "$W/base"; cd "$W/base"
gzip -dc "$BASE" | cpio -idu --quiet --no-absolute-filenames 'bin/*' 'sbin/*' 'usr/*' 'lib/*' 'etc/ssl/*' 2>/dev/null || true
pruned() { grep -vE '^(#|$)' "$REPO/v3/initramfs-prune.txt" | grep -qxF "$1"; }
find_lib() { for d in lib usr/lib; do [ -e "$d/$1" ] && { echo "$d/$1"; return 0; }; done; return 1; }
mkdir -p "$T/ext/bin" "$T/ext/lib" "$T/ext/etc/ssl/certs"
: > "$W/libs"
for b in usr/bin/curl usr/sbin/iw usr/sbin/wpa_cli usr/sbin/hostapd usr/bin/mksquashfs \
	usr/bin/aplay usr/bin/arecord usr/bin/amixer usr/sbin/dropbear; do
	[ -f "$b" ] || { echo "build-stack: $b missing from the base" >&2; exit 1; }
	cp -L "$b" "$T/ext/bin/"
	echo "$b" >> "$W/todo"
done
# fsck.fat & mkfs.fat (dosfstools, items 41 & F4): optional, the base of an older CI run may not have it yet
for b in sbin/fsck.fat usr/sbin/fsck.fat; do
	[ -f "$b" ] && { cp -L "$b" "$T/ext/bin/"; echo "$b" >> "$W/todo"; break; }
done
for b in sbin/mkfs.fat usr/sbin/mkfs.fat; do
	[ -f "$b" ] && { cp -L "$b" "$T/ext/bin/"; echo "$b" >> "$W/todo"; break; }
done
# tc100-whep (item 35, WebRTC gateway, ~45 KB; built by Buildroot against the system mbedTLS, which is already in ext/lib
# for curl): required because WHEP is enabled by default. Rebuild the base image if this binary is absent.
[ -f usr/bin/tc100-whep ] || { echo "build-stack: usr/bin/tc100-whep missing from base (rebuild with BR2_PACKAGE_TC100_WHEP=y)" >&2; exit 1; }
cp -L usr/bin/tc100-whep "$T/ext/bin/"
echo usr/bin/tc100-whep >> "$W/todo"
[ -f usr/bin/tc100-httpsd ] || { echo "build-stack: usr/bin/tc100-httpsd missing from base (rebuild with BR2_PACKAGE_TC100_HTTPSD=y)" >&2; exit 1; }
cp -L usr/bin/tc100-httpsd "$T/ext/bin/"
echo usr/bin/tc100-httpsd >> "$W/todo"
# tc100-fetch (flash item F3): the small curl-compatible client; shipped NEXT TO curl in this release (the wrapper below
# runs it unless boot.conf FETCH_CURL=1, and it hands over to curl for what it does not implement)
[ -f usr/bin/tc100-fetch ] || { echo "build-stack: usr/bin/tc100-fetch missing from base (rebuild with BR2_PACKAGE_TC100_FETCH=y)" >&2; exit 1; }
cp -L usr/bin/tc100-fetch "$T/ext/bin/"
echo usr/bin/tc100-fetch >> "$W/todo"
while [ -s "$W/todo" ]; do
	f=$(head -n 1 "$W/todo"); sed -i 1d "$W/todo"
	for n in $($READELF -d "$f" 2>/dev/null | sed -n 's/.*Shared library: \[\(.*\)\]/\1/p'); do
		grep -qxF "$n" "$W/libs" && continue
		echo "$n" >> "$W/libs"
		p=$(find_lib "$n") || { echo "build-stack: library $n not in the base" >&2; exit 1; }
		echo "$p" >> "$W/todo"
		# a library the initramfs keeps is found in /lib or /usr/lib on the camera; the others go to ext/lib
		real=$(readlink -f "$p"); rel=${real#$W/base/}
		if pruned "$p" || pruned "$rel"; then cp -L "$p" "$T/ext/lib/$n"; fi
	done
done
# [flash-f5] trim the Mozilla CA bundle to major public root CAs (GitHub, Telegram, ntfy, Let's Encrypt, Google, etc.)
sh "$REPO/v3/trim-ca-bundle.sh" etc/ssl/certs/ca-certificates.crt "$T/ext/etc/ssl/certs/ca-certificates.crt"
# ALSA configuration (the initramfs links /usr/share/alsa to /mnt/ext/share/alsa); alsactl init files, ucm and topology
# are not used (no alsactl, no UCM on this sound chip). Of cards/ only aliases.conf: alsa.conf includes it, and without
# it every "-c 0" (amixer -c 0, card names) fails with "cannot stat cards/aliases.conf" (rc7 on IPCAM2). The base image
# drops cards/ (v3/buildroot post-build.sh); then its working part is written here: the four includes at its end define
# sysdefault, dmix and dsnoop (checked against alsa-lib 1.2: same result as the full file); the aliases of PC sound
# cards are not needed
mkdir -p "$T/ext/share/alsa/cards"
for d in usr/share/alsa/*; do
	case "${d##*/}" in init|cards|ucm|ucm2|topology) continue ;; esac
	cp -rL "$d" "$T/ext/share/alsa/"
done
if [ -s usr/share/alsa/cards/aliases.conf ]; then
	cp -L usr/share/alsa/cards/aliases.conf "$T/ext/share/alsa/cards/"
else
	printf '%s\n' '# cards/aliases.conf of alsa-lib without the aliases of PC sound cards (v3/build-stack.sh)' \
		'<confdir:ctl/default.conf>' '<confdir:pcm/default.conf>' '<confdir:pcm/dmix.conf>' '<confdir:pcm/dsnoop.conf>' \
		> "$T/ext/share/alsa/cards/aliases.conf"
fi
for f in ext/bin/aplay ext/bin/arecord ext/bin/amixer ext/bin/dropbear ext/lib/libasound.so.2 ext/share/alsa/alsa.conf \
	ext/share/alsa/cards/aliases.conf ext/share/alsa/ctl/default.conf ext/share/alsa/pcm/default.conf \
	ext/share/alsa/pcm/dmix.conf ext/share/alsa/pcm/dsnoop.conf; do
	[ -s "$T/$f" ] || { echo "build-stack: $f missing from the tree" >&2; exit 1; }
done
# [flash-f4] tc100-pcm (src/pcm, ~20 KB): aplay, arecord and amixer by the kernel's ALSA ioctls, without libasound. This
# release ships BOTH: the callers find ext/bin/aplay, arecord and amixer (the initramfs links /usr/bin/* to them) and get
# tc100-pcm (copies, not links: a FAT card cannot hold links; the squashfs stores identical files once); the real
# alsa-utils moved to ext/bin/alsa/ and run when boot.conf has PCM_ALSA_UTILS=1 (autorun-linux66.sh makes
# /tmp/pcm-alsa-utils) or for an option tc100-pcm does not do. The release after the camera test drops ext/bin/alsa,
# ext/lib/libasound.so.2 and ext/share/alsa.
[ -s "$REPO/bin/tc100-pcm" ] || { echo "build-stack: bin/tc100-pcm missing (make -C src/pcm, see build-kernel-linux66.yml)" >&2; exit 1; }
grep -q 'ld-musl-arm' "$REPO/bin/tc100-pcm" || { echo "build-stack: bin/tc100-pcm is not a musl program" >&2; exit 1; }
mkdir -p "$T/ext/bin/alsa"
for b in aplay arecord amixer; do
	mv "$T/ext/bin/$b" "$T/ext/bin/alsa/$b"
	cp "$REPO/bin/tc100-pcm" "$T/ext/bin/$b"
done
# the LAN-only filter of ssh is an LD_PRELOAD (netacl_exec): a static dropbear would silently ignore it
grep -q 'ld-musl-arm' "$T/ext/bin/dropbear" || { echo "build-stack: ext/bin/dropbear is not a dynamic musl program: NET_LAN_ONLY cannot filter ssh" >&2; exit 1; }
# every dynamically linked program of the user space must find its libraries: in ext/lib or lib of this tree, or in
# /lib and /usr/lib of the initramfs (the base without what v3/initramfs-prune.txt removes); bin/busybox is the stock
# uClibc helper of the SD hook, left out of the flash image
mkdir -p "$W/rdlib"
for d in lib usr/lib; do
	for f in "$W/base/$d"/*; do
		[ -f "$f" ] || continue
		pruned "$d/${f##*/}" || pruned "$(readlink -f "$f" | sed "s|^$W/base/||")" || cp -L "$f" "$W/rdlib/"
	done
done
CHECK_SKIP="bin/busybox" READELF="$READELF" sh "$REPO/v3/check-needed.sh" "$T" "$T/ext/lib:$T/lib:$W/rdlib"
cd "$REPO"
# scripts call /mnt/bin/curl: a wrapper (a FAT card cannot hold links) that runs tc100-fetch, or curl with FETCH_CURL=1
# (v3/curl-wrapper.sh, flash item F3). No jq any more (audit 2026-11-06 S1: the two
# scripts that used it read JSON with scripts/jsonflat.awk; jq, libjq and oniguruma were ~110-240 KB of the image)
for b in curl; do cp "$REPO/v3/curl-wrapper.sh" "$T/bin/$b"; done
chmod -R a+rX "$T"; chmod 755 "$T"/bin/* "$T"/ext/bin/* "$T"/tc100test/tc100_rtsp "$T"/tc100test/httpfront "$T"/tc100test/tc100-mdnsd "$T"/tc100test/tc100-mqttd "$T"/tc100test/tc100-onvifd; [ -f "$T/tc100test/tc100-supervisord" ] && chmod 755 "$T/tc100test/tc100-supervisord"

# 3. The flash image. Left out of it (they stay in the tree, which is the SD card package):
#    - ext/bin/mksquashfs: only the install uses it, and it runs from the card; with it ext/lib/liblzma.so.5 (149 KB,
#      68 KB in the image), which no other program of the image needs (busybox has its own unxz)
#    - bin/busybox, the uClibc busybox of the 2.x era (1.1 MB): it is the stock firmware's helper of the SD hook;
#      on 3.0 /mnt/bin/busybox becomes a link to the system busybox, which has every applet the scripts call
#      (tests/test_flash_image.py checks the list)
#    - build and development files that never run on the camera, and the bench tool scripts/wifi-stall-watch.sh
#      (nothing calls it; copied to the card by hand when needed)
#    - the 1 kHz test tones sounds/test-1k-m*.pcm (bench only: scripts/generate_sounds.py, and the SD card package)
#    - the style sheets www/css/pico-2.0.6.min.css (Pico CSS as published), pico-shim.css and ui.css: they are the
#      sources of css/ui.pico.min.css, the only one a page loads (the wizard has its own styles)
#    - ext/bin/hostapd (item F2, ~245 KB): wpa_supplicant AP mode (CONFIG_AP) passed WIFI-RESCUE-F2 on hardware;
#      hostapd stays in the SD card tree for WIFI_RESCUE_HOSTAPD=1 fallback, dropped from stack.sqfs.
#    - ext/bin/alsa, ext/lib/libasound.so.2, ext/share/alsa (item F4, ~230 KB): tc100-pcm passed FLASH-F4 on hardware
#      and no binary in stack.sqfs links libasound; the real alsa-utils stay in the SD card tree (/mnt/sd/ext/bin/alsa)
#      for PCM_ALSA_UTILS=1 fallback.
#    - ext/bin/curl, ext/lib/libcurl.so.4, ext/lib/libz.so.1, ext/lib/libatomic.so.1 (item F3, ~310 KB): tc100-fetch
#      passed FETCH-01 on hardware, action.cgi/state.cgi DESCRIBE use BusyBox nc, and no other binary in stack.sqfs
#      links libcurl, libz, or libatomic; curl stays in the SD card tree for FETCH_CURL=1 fallback.
# 128 KiB blocks: a page read from the flash decompresses half as much as with 256 KiB, and the kernel's squashfs
# caches (data, fragment, xz dictionary: one block each) take about 384 KB less RAM; about 45 KB more flash
# (2026-10-30: 2,240,512 B against 2,195,456; lzo 2.96 MB and lz4 3.2-3.9 MB do not fit the 2.83 MB partition)
# -Xbcj arm (item 54): xz also tries the ARM branch filter on every block and keeps it where the block is smaller
# (the ELF programs); the kernel decodes it (CONFIG_XZ_DEC_ARM, CONFIG_XZ_DEC_BCJ) with no extra memory.
# SQFS_BCJ=none builds without it.
case "${SQFS_BCJ:-arm}" in none) bcj= ;; *) bcj="-Xbcj ${SQFS_BCJ:-arm}" ;; esac
# reproducible image (item CI-PIN): with SOURCE_DATE_EPOCH (the CI sets it to the commit time) every inode and the
# filesystem carry that time, so two builds of one commit give the same bytes (the entries are sorted, xz is deterministic).
# mksquashfs 4.6 refuses the variable together with these options (it reads the variable itself, but only clamps the
# times): the flags are given and the variable removed from its environment
sdt=; [ -z "${SOURCE_DATE_EPOCH:-}" ] || sdt="-mkfs-time $SOURCE_DATE_EPOCH -all-time $SOURCE_DATE_EPOCH"
# shellcheck disable=SC2086
env -u SOURCE_DATE_EPOCH mksquashfs "$T" "$OUT/stack.sqfs" -comp xz $bcj $sdt -b 128K -noappend -all-root -quiet \
	-p "bin/busybox s 777 0 0 /bin/busybox" \
	-e ext/bin/mksquashfs ext/lib/liblzma.so.5 ext/bin/hostapd ext/bin/alsa ext/lib/libasound.so.2 ext/share/alsa ext/bin/curl ext/lib/libcurl.so.4 ext/lib/libz.so.1 ext/lib/libatomic.so.1 bin/busybox scripts/build-kernel-docker.sh scripts/flash_budget.py scripts/generate_sounds.py scripts/pcm2alaw.py \
	scripts/sbom.py scripts/cve-report.py scripts/cve-report.sh scripts/sign_update.py scripts/wifi-stall-watch.sh \
	v3/install/envtool.c v3/install/RELEASE-NOTES.md v3/install/README-SD.txt \
	v3/install/LISEZ-MOI.txt v3/install/LISEZ-MOI-INVENTAIRE.txt v3/install/stock-hook.sh \
	v3/install/wifi.txt.dist v3/install/anyka-wifi.awk v3/install/known-stock.txt \
	v3/install/update-keys/README.txt \
	sounds/test-1k-m6.pcm sounds/test-1k-m12.pcm sounds/test-1k-m20.pcm \
	www/css/ui.css www/css/pico-2.0.6.min.css www/css/pico-shim.css
n=$(wc -c < "$OUT/stack.sqfs")
( cd "$OUT" && md5sum stack.sqfs > stack.sqfs.md5 )
echo "stack.sqfs: $n bytes (partition $STACK_MAX)"
du -sk "$T"/* | sort -rn | head -12
[ "$n" -le "$STACK_MAX" ] || { echo "build-stack: stack.sqfs does not fit the stack partition" >&2; exit 1; }
