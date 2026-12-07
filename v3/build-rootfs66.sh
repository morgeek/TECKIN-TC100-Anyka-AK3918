#!/bin/sh
# Build the Linux 6.6 test initramfs of the V3 firmware from our Buildroot base
# (v3/buildroot: musl, busybox, dropbear, wpa_supplicant), cpio.gz as built by CI:
#   - replaces the boot script with v3/S39tc100-linux66 (SD card, Wi-Fi, password, V3 services)
#   - drops the Linux 4.4 kernel modules (the 6.6 kernel has Wi-Fi, SD and USB built in)
#   - locks the default root password of the OpenIPC image (set from config/user.pwd at boot)
# Needs root (device nodes in the archive) and cpio, gzip, xz.
# Usage: v3/build-rootfs66.sh in.cpio.gz [out.gz]
#   Output: xz with a 2 MiB dictionary (a bigger one makes the kernel run out of memory while unpacking), zero-padded
#   to INITRD_SIZE bytes (default 2012654): the U-Boot boot commands (SD and flash) pass this fixed size, and the
#   flash initrd partition holds it. Fails if the image is bigger.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
IN=${1:?usage: build-rootfs66.sh BASE-rootfs.cpio.gz [out.gz]}
OUT=${2:-oipcrd66.gz}
case "$IN" in /*) ;; *) IN=$PWD/$IN ;; esac
case "$OUT" in /*) ;; *) OUT=$PWD/$OUT ;; esac
[ "$(id -u)" = 0 ] || { echo "run as root" >&2; exit 1; }
W=$(mktemp -d); trap 'rm -rf "$W"' EXIT
mkdir "$W/rd"; cd "$W/rd"
gzip -dc "$IN" | cpio -id --quiet
install -m 755 "$HERE/S39tc100-linux66" etc/init.d/S39tc100
rm -rf lib/modules/4.4.302
# RAM-only: drop what the self-test does not need (see initramfs-prune.txt)
grep -vE '^(#|$)' "$HERE/initramfs-prune.txt" | while read -r f; do rm -rf "./$f"; done
# What the prune list moved to ext/ of the user space (build-stack.sh puts it there): links into /mnt/ext, which is the
# user space in both modes (flash: link to /rom/ext; SD: the card, mounted at /mnt by autorun-linux66.sh). A link costs no
# RAM and is dangling until then, as the program would be missing. dropbear has its own start script.
for b in aplay arecord amixer; do ln -sf /mnt/ext/bin/$b usr/bin/$b; done
ln -sfn /mnt/ext/share/alsa usr/share/alsa	# the ALSA configuration directory compiled into libasound
install -m 755 "$HERE/S50dropbear-linux66" etc/init.d/S50dropbear
# telnet is a Services entry now (off by default): the base S50telnet started telnetd at every boot
install -m 755 "$HERE/S50telnet-linux66" etc/init.d/S50telnet
# the way back in without the user space (damaged "stack" partition, or one that gives no access): the rescue mode of
# S39tc100 (v3/initrd-rescue: settings slots read-only, telnet for the private networks) and the flash writer, with
# which the owner puts a user space back by hand (nothing in the initramfs writes the flash by itself). Both are
# shell scripts: under 6 KB of the xz image.
mkdir -p etc/tc100
install -m 755 "$HERE/initrd-rescue" etc/tc100/rescue
install -m 755 "$HERE/linux66-sd/flashw" usr/sbin/flashw
# musl library search path, same content as autorun-linux66.sh writes: the moved libraries (ext/lib) are found by a
# rescue shell too, before autorun runs
for l in lib/ld-musl-*.so.1; do
  n=${l##*/ld-musl-}; printf '/lib\n/usr/lib\n/mnt/ext/lib\n' > "etc/ld-musl-${n%.so.1}.path"
done
# login shells (ssh, telnet, console): the tools of ext/ (tc100-fetch, iw, ...) on the PATH, and the CA bundle
# (as autorun gives the services; without it HTTPS through /mnt/bin/curl = tc100-fetch exits 60)
printf 'export PATH="$PATH:/mnt/ext/bin"\nexport CURL_CA_BUNDLE=/mnt/ext/etc/ssl/certs/ca-certificates.crt\n' \
  > etc/profile.d/tc100-ext.sh
# the serial console is started by S39tc100 (login prompt, or a shell if tc100test/consoleshell exists)
sed -i '/ttySAK0/d' etc/inittab
# default password of the OpenIPC image: lock it, S39tc100 sets the real one
sed -i 's|^root:[^:]*:|root:*:|' etc/shadow
# no credentials of any kind may be baked in
if grep -qE '^(psk|ssid)=' etc/wpa_supplicant.conf 2>/dev/null; then
  : > etc/wpa_supplicant.conf
fi
# the kernel reads the Wi-Fi rules per country from here at boot (Buildroot wireless-regdb, in tc100_defconfig): a base
# without it is an error (audit D6); ALLOW_NO_REGDB=1 builds anyway from an older base image (world rules only)
if [ ! -f lib/firmware/regulatory.db ]; then
  [ "${ALLOW_NO_REGDB:-0}" = 1 ] || { echo "no lib/firmware/regulatory.db in the base image (ALLOW_NO_REGDB=1 to build anyway)" >&2; exit 1; }
  echo "warning: no lib/firmware/regulatory.db, the Wi-Fi keeps the world rules" >&2
fi
# rescue safety: every dynamically linked program left in the image (wpa_supplicant, BusyBox, the scripts' tools) must find
# each NEEDED library in /lib or /usr/lib of this image after the prune above (what the prune list moved to ext/ is not
# there before the user space is mounted); a prune entry or a base image change that breaks it fails the build here
sh "$HERE/check-needed.sh" "$PWD" "$PWD/lib:$PWD/usr/lib"
# [audit 3.2] the unpacked size stays in RAM for good (ramfs): reported, and a warning above the ~7 MB budget of
# initramfs-prune.txt (compare MemAvailable with 3.0.2 on the SD boot)
u=$(du -sk . | cut -f1)
echo "initramfs: $u KiB unpacked"
[ "$u" -le 7168 ] || echo "::warning title=initramfs::$u KiB unpacked, more than the 7 MiB budget of v3/initramfs-prune.txt"
INITRD_SIZE=${INITRD_SIZE:-2012654}
# reproducible image (item CI-PIN): with SOURCE_DATE_EPOCH (the CI sets it to the commit time) every file gets that time,
# the list is sorted and GNU cpio renumbers the inodes (--reproducible, cpio 2.14 or later: without it
# the inode numbers can differ between two builds); xz keeps the same input as before otherwise
cpio_opt=
if [ -n "${SOURCE_DATE_EPOCH:-}" ]; then
  find . -exec touch -h -d "@$SOURCE_DATE_EPOCH" {} +
  if cpio --help 2>&1 | grep -q -- --reproducible; then cpio_opt=--reproducible; else echo "warning: this cpio has no --reproducible (inode numbers may differ)" >&2; fi
fi
# shellcheck disable=SC2086
find . | LC_ALL=C sort | cpio -o -H newc --quiet $cpio_opt | xz -9 --check=crc32 --lzma2=dict=2MiB > "$OUT.tmp"
n=$(wc -c < "$OUT.tmp")
[ "$n" -le "$INITRD_SIZE" ] || { echo "initramfs is $n bytes, more than $INITRD_SIZE" >&2; rm -f "$OUT.tmp"; exit 1; }
head -c $((INITRD_SIZE - n)) /dev/zero >> "$OUT.tmp"
mv "$OUT.tmp" "$OUT"
echo "initramfs: $n bytes of xz, padded to $(wc -c < "$OUT") (initrd=0x81000000,$INITRD_SIZE)"
