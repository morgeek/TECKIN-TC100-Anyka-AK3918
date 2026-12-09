#!/bin/sh
# restore-stock.sh [--check] [FLASH-STOCK.BIN]   put the stock TECKIN firmware back into the flash.
#
# Run from the 3.0 trial mode on the SD card (Linux 6.6 started from tc100test/c66.img), over ssh or telnet, or by
# auto-install.sh when RESTAURER.txt is at the root of the card.
# Writes back, from the 8 MiB copy the stock-firmware hook saved (tc100-3/backup/flash-stock.bin), the areas 3.0
# uses: kernel (0x39000, 2 MiB) and initrd + stack + vendor (0x23b000-0x7ee000, the stock A, B and C partitions),
# and erases the settings slots cfga / cfgb (blank in the stock flash). U-Boot, mac and env are not touched: the
# 3.0 boot commands stay in the U-Boot environment but do nothing any more (flashcheck no longer finds an xz image,
# so boot_normal starts the stock firmware), and the 3.0 card still starts the trial mode.
# The copy must be this camera's: its U-Boot and mac areas (never written by 3.0) must equal the flash.
# --check: only the checks of the copy (size, md5, this camera), nothing written; prints "ok ..." and exits 0.
# The writes hold the flash-write lock /tmp/update66.running (v3/install/flash-lock.sh, AU-06): the web restart and
# shutdown, the reset button, the scheduled reboot, a web update and an SD install refuse until the run ends. The same
# services as the web update are stopped first; crond and the reset button come back at the end (the camera still runs
# the 3.0 card: the button can restart it), the other services with the restart.
CHECK=; [ "$1" = --check ] && { CHECK=1; shift; }
F=${1:-/mnt/sd/tc100-3/backup/flash-stock.bin}
FLASHW=/mnt/v3/linux66-sd/flashw
W=/mnt/sd/tc100-3/restore
fail() { echo "restore-stock: $*"; exit 1; }
find_mtd() { for d in /sys/class/mtd/mtd[0-9]*; do case $d in *ro) continue;; esac; [ "$(cat $d/name)" = "$1" ] && { echo "${d##*/}"; return 0; }; done; return 1; }
md5() { md5sum | cut -d' ' -f1; }
[ -f /tmp/linux66 ] && [ ! -f /tmp/flashmode ] || fail "run it from the 3.0 trial mode on the SD card"
[ -f "$F" ] || fail "$F not found"
[ "$(wc -c < "$F")" -eq 8388608 ] || fail "$F is not an 8 MiB flash copy"
[ -f "$F.md5" ] || fail "$F.md5 not found (the hook writes it next to the copy)"
sum=$(md5 < "$F"); [ "$sum" = "$(cut -d' ' -f1 "$F.md5")" ] || fail "$F does not match its md5"
for p in boot:0:57 mac:569:1; do	# name:first 4 KiB sector:sectors
	n=${p%%:*}; r=${p#*:}
	m=$(find_mtd $n) || fail "the running kernel has no '$n' flash partition"
	[ "$(dd if=/dev/${m}ro bs=4096 2>/dev/null | md5)" = "$(dd if="$F" bs=4096 skip=${r%:*} count=${r#*:} 2>/dev/null | md5)" ] ||
		fail "the $n area of $F is not this camera's: it is the copy of another camera"
done
[ -n "$CHECK" ] && { echo "ok: tc100-3/backup/flash-stock.bin, md5 $sum, U-Boot and mac of this camera"; exit 0; }
. "${RESTORE_STOCK_LIB:-/mnt/v3/install}/flash-lock.sh"
flash_lock_take || fail "another flash write is under way (web update or SD install): nothing written"
GUARDS_OFF=; CROND_WAS=; BUTTON_WAS=
# every exit (a failure, INT / TERM, the end) puts crond and the reset button back if they ran, best effort, then
# releases the lock
restore_guards() {
	if [ -n "$GUARDS_OFF" ]; then
		[ -n "$CROND_WAS" ] && crond -c /mnt/config/cron/crontabs </dev/null >/dev/null 2>&1
		[ -n "$BUTTON_WAS" ] && sh /mnt/controlscripts/button-actions start >/dev/null 2>&1
	fi
	flash_lock_release
}
trap restore_guards EXIT
trap 'exit 1' INT TERM HUP
# the same list as update66.sh and install66.sh: what restarts services (housekeeper; net-guard, one of its jobs, may
# reboot) and what reads the card or the flash heavily. halt, not stop, for the services whose stop is a setting.
sh /mnt/scripts/housekeeper.sh stop >/dev/null 2>&1
for p in $(ps 2>/dev/null | awk '/web-guard\.sh run/ && !/awk/ { print $1 }'); do kill "$p" 2>/dev/null; done
for s in recording motion-detection auto-night-detection; do sh /mnt/controlscripts/$s halt >/dev/null 2>&1; done
for s in rtsp-h26x mqtt-bridge onvif; do sh /mnt/controlscripts/$s stop >/dev/null 2>&1; done
killall tc100_rtsp tc100-onvifd 2>/dev/null
# the scheduled-reboot entry of crond and the reset button (hold 8 s = reboot) would restart the camera in the middle of
# a flash write
# [crond-dup] also a crond started as "busybox crond" (process name busybox: pidof and killall crond miss it)
CROND_WAS=$(ps 2>/dev/null | awk '/crond -c \/mnt\/config\/cron/ && !/awk/ { print $1 }')
# the reset button is put back only if it ran (the user can turn it off: no config/autostart entry)
BUTTON_WAS=$(sh /mnt/controlscripts/button-actions status 2>/dev/null)
[ -n "$BUTTON_WAS" ] || BUTTON_WAS=$(ps 2>/dev/null | awk '/button-watch\.sh/ && !/awk/ { print $1 }')
GUARDS_OFF=1
killall crond 2>/dev/null
for _cp in $CROND_WAS; do kill "$_cp" 2>/dev/null; done
sh /mnt/controlscripts/button-actions stop >/dev/null 2>&1
for p in $(ps 2>/dev/null | awk '/button-watch\.sh/ && !/awk/ { print $1 }'); do kill "$p" 2>/dev/null; done
sleep 2; sync; echo 3 > /proc/sys/vm/drop_caches 2>/dev/null
for p in $(pidof watchdog); do echo -1000 > /proc/$p/oom_score_adj 2>/dev/null; done
mkdir -p "$W"
cut_part() { dd if="$F" of="$W/$1.bin" bs=4096 skip=$(( $2 / 4096 )) count=$(( $3 / 4096 )) 2>/dev/null; }
cut_part kernel 0x39000 0x200000
cut_part initrd 0x23b000 0x200000
# stack and vendor as the running kernel cuts them (layout F6: stack 0x393000 + vendor 0x20000; before: 0x2b3000 +
# 0x100000): in both tables they cover 0x43b000-0x7ee000, the stock area C, which is written back whole
SS=$(cat /sys/class/mtd/$(find_mtd stack)/size 2>/dev/null); VS=$(cat /sys/class/mtd/$(find_mtd vendor)/size 2>/dev/null)
case "$SS$VS" in ''|*[!0-9]*) fail "cannot read the stack / vendor partition sizes" ;; esac
[ $((0x43b000 + SS + VS)) -eq $((0x7ee000)) ] || fail "unexpected flash layout (stack $SS + vendor $VS bytes do not end at 0x7ee000)"
cut_part stack 0x43b000 $SS
cut_part vendor $((0x43b000 + SS)) $VS
dd if=/dev/zero bs=4096 count=9 2>/dev/null | tr '\000' '\377' > "$W/blank.bin"
[ "$(wc -c < "$W/blank.bin")" -eq 36864 ] || fail "could not make the blank slot image"
echo "Writing the stock firmware back (about 10 minutes). Do not unplug the camera."
for p in kernel stack vendor initrd; do
	flash_lock_touch
	FLASHW_ALLOW="kernel initrd stack vendor" sh $FLASHW -m "$(md5sum < "$W/$p.bin" | cut -d' ' -f1)" "$p" "$W/$p.bin" || fail "writing $p failed (the 3.0 card still starts the camera)"
done
for p in cfga cfgb; do sh $FLASHW "$p" "$W/blank.bin" || echo "restore-stock: $p not erased (harmless)"; done
rm -rf "$W"
echo "Done. Take the card out and restart the camera: it starts its stock firmware."
