#!/bin/sh
# Sensor tuning file (isp.conf) from the stock firmware that is still in the flash: for a trial from the card on a
# camera whose card has no copy (issue #18, TS100: the install hook had not copied it). Without that file the 6.6
# driver has no sensor init list: the sensor is found but sends no picture.
#
# Usage: isp-from-stock.sh DEST     copies the stock isp_f23*mipi*.conf (ISP_STOCK_GLOB) to DEST; exit 0 when done,
#                                   1 when the flash holds no stock /usr (a camera installed to the flash), 2 on misuse.
#
# Read only: the flash is read through /dev/mtdblock*, never written. The stock /usr of the 8 MiB TC100 and TS100 is
# an xz squashfs at flash offset 0x438000, 509 blocks of 4 KiB into the 6.6 'initrd' partition (0x23b000), 829 blocks
# long (3395584 bytes on the TS100 of issue #18): it ends at 0x775000, in 'vendor' (0x6ee000) of the old table, inside 'stack' with F6, so
# the three partitions are read one after the other ('vendor' when it exists). Block 509 is tried first, then every
# 4 KiB block. The 6.6 kernel mounts it through a loop device (CONFIG_BLK_DEV_LOOP since 3.2.3). Uses about 6 MB of
# RAM in /tmp for a few seconds.
DEST=$1
[ -n "$DEST" ] || { echo "usage: $0 DEST" >&2; exit 2; }
GLOB=${ISP_STOCK_GLOB:-isp_f23*mipi*.conf}
MTD_SYS=${ISP_STOCK_MTD_SYS:-/sys/class/mtd}
MTD_DEV=${ISP_STOCK_MTD_DEV:-/dev/mtdblock}
TMP=${ISP_STOCK_TMP:-/tmp}

mtdnum() {
	for d in "$MTD_SYS"/mtd[0-9]*; do
		case $d in *ro) continue ;; esac
		[ "$(cat "$d/name" 2>/dev/null)" = "$1" ] && { echo "${d##*/mtd}"; return 0; }
	done
	return 1
}
A=$(mtdnum initrd) && B=$(mtdnum stack) || { echo "isp-from-stock: no initrd/stack partition" >&2; exit 1; }
C=$(mtdnum vendor) || C=	# the end of the stock /usr (3.2.3-rc1 read only the first two: truncated, issue #18)

IMG=$TMP/isp-stock.$$.img
MNT=$TMP/isp-stock.$$.mnt
LOOP=
cleanup() {
	umount "$MNT" 2>/dev/null
	[ -n "$LOOP" ] && losetup -d "$LOOP" 2>/dev/null
	rm -f "$IMG"
	rmdir "$MNT" 2>/dev/null
}
trap cleanup EXIT INT TERM

cat "$MTD_DEV$A" "$MTD_DEV$B" ${C:+"$MTD_DEV$C"} > "$IMG" 2>/dev/null || { echo "isp-from-stock: cannot read the flash" >&2; exit 1; }
blocks=$(( $(wc -c < "$IMG") / 4096 ))

magic_at() { dd if="$IMG" bs=4096 skip="$1" count=1 2>/dev/null | head -c 4; }

try() {	# $1: 4 KiB block where a squashfs starts; copies the tuning file when that squashfs has one
	[ "$(magic_at "$1")" = hsqs ] || return 1
	LOOP=$(losetup -f 2>/dev/null) || return 1
	losetup -r -o $(( $1 * 4096 )) "$LOOP" "$IMG" 2>/dev/null || { LOOP=; return 1; }
	mkdir -p "$MNT"
	if mount -t squashfs -o ro "$LOOP" "$MNT" 2>/dev/null; then
		f=$(find "$MNT" -name "$GLOB" -type f 2>/dev/null | head -n 1)
		if [ -n "$f" ] && [ -s "$f" ] && cp "$f" "$DEST.tmp" && mv "$DEST.tmp" "$DEST"; then
			echo "isp-from-stock: ${f#$MNT} from the stock firmware in the flash (block $1) -> $DEST"
			return 0
		fi
		rm -f "$DEST.tmp"
		umount "$MNT" 2>/dev/null
	fi
	losetup -d "$LOOP" 2>/dev/null; LOOP=
	return 1
}

try 509 && exit 0
i=0
while [ $i -lt $blocks ]; do
	[ $i = 509 ] || { try $i && exit 0; }
	i=$((i + 1))
done
echo "isp-from-stock: no stock $GLOB in the flash (installed to the flash, or another layout)" >&2
exit 1
