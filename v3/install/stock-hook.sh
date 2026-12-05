#!/bin/sh
# wifitest/wifi_test.sh of the 3.0 SD card: first start of a TECKIN TC100 that still runs its stock firmware.
#
# The stock firmware runs /mnt/wifitest/wifi_test.sh when that folder is on the card (a factory test hook) instead of
# the cloud app, with the card mounted at /mnt. This script, once:
#   1. checks that this is the camera the 3.0 firmware was made for (partition table, md5 of the stock /usr, and of
#      U-Boot and the stock root filesystem when tc100-3/known-stock.txt lists them), and that the U-Boot
#      environment reads correctly and has the stock "boot_normal" command;
#   2. saves the whole flash (8 MiB) on the card: tc100-3/backup/flash-stock.bin (read twice, md5 compared);
#   3. copies the camera's sensor tuning file (isp_f23*mipi*.conf) into config/ of the card: the 3.0 image processor
#      needs it for this sensor's colours and exposure, and no vendor library is needed since 3.0.1-rc34 (tc100_rtsp is
#      a musl program with the free encoder);
#   4. adds the 3.0 boot commands to the U-Boot environment (tc100-3/envtool, environment backed up first):
#        bootcmd = run sdload sdboot; run flashcheck flashboot; run boot_normal
#      sdload/sdboot start Linux 6.6 from this card (tc100test/c66.img); flashcheck/flashboot start the 3.0 firmware
#      from the flash once it is installed there (they check that the "initrd" area holds an xz image, which the
#      stock firmware never has); boot_normal is the stock start, unchanged: without a card, or with a card without
#      tc100test/c66.img, the camera starts its stock firmware as before.
#   5. restarts: U-Boot then starts Linux 6.6 from the card. Nothing else in the flash is written here; the 3.0 side
#      (v3/install/auto-install.sh) then checks the camera and the copy again and installs to the flash, unless
#      ESSAI.txt is on the card (trial mode).
# Before all of this, a read-only hardware inventory goes to tc100-inventory.txt at the root of the card, and a
# camera that matches no board profile (v3/board/*.conf: sensor, Wi-Fi chip, flash) is left alone. With a file
# INVENTORY-ONLY at the root of the card (the inventory package), the hook stops right after the inventory.
# Any doubt: nothing is written, the reason is in tc100-3/STATUS.txt, and the camera stays on its stock firmware
# (without the cloud app while this card is in). U-Boot itself is never written.
C=/mnt
K=$C/tc100-3
LOG=$K/STATUS.txt
MTD=/dev/mtd
MTD_TABLE='mtd0: 00800000 00001000 "spi0.0"
mtd1: 00200000 00001000 "KERNEL"
mtd2: 00001000 00001000 "MAC"
mtd3: 00001000 00001000 "ENV"
mtd4: 00180000 00001000 "A"
mtd5: 0007d000 00001000 "B"
mtd6: 003b6000 00001000 "C"'
INITRD_SIZE=2012654
BOOTARGS="initrd=0x81000000,$INITRD_SIZE console=ttySAK0,115200n8 mem=64M panic=10 ak_wdt_reboot=300 initcall_blacklist=gpio_keys_init oops=panic cma=18M root=/dev/ram0 rdinit=/init ak39_vi.sub_channel=1"

say() { echo "$(date '+%Y-%m-%d %H:%M:%S' 2>/dev/null) $*" >> "$LOG"; sync; }
# The LEDs tell what happens (nothing else is visible without the card): blue blinking while it works, blue on just
# before the restart into 3.0, red on when it stopped (the reason is in tc100-3/STATUS.txt).
led() { for n in $1_led $1; do [ -w /sys/class/leds/$n/brightness ] && echo $2 > /sys/class/leds/$n/brightness; done 2>/dev/null; }
BLINK=/tmp/tc100-3.blink
blink_start() { : > $BLINK; ( while [ -f $BLINK ]; do led blue 1; sleep 1; led blue 0; sleep 1; done ) </dev/null >/dev/null 2>&1 & }
blink_stop() { rm -f $BLINK; sleep 2; }
stop() { say "STOPPED: $*"; say "Nothing was written to the flash. The camera keeps its stock firmware."
	blink_stop; led blue 0; led red 1; exit 1; }
md5() { md5sum | cut -d' ' -f1; }

mkdir -p "$K/backup" || exit 1
led red 0; blink_start
say "3.0 install, step 1 (stock firmware): $(cat $C/VERSION 2>/dev/null)"

# 0. Hardware inventory (read-only), then: is this a known variant?
[ -f "$C/v3/install/inventory.sh" ] || stop "v3/install/inventory.sh is missing from the card (copy the whole package)"
TRIAL=0; { [ -e "$C/ESSAI.txt" ] || [ -e "$C/TRIAL.txt" ]; } && TRIAL=1
FORCE_TRIAL=0
sh "$C/v3/install/inventory.sh" > "$K/inventory.txt" 2>/dev/null
hw=$(sh "$C/v3/install/hwcheck.sh" "$K/inventory.txt" "$C/v3/board"); hwrc=$?
if [ $hwrc != 0 ] && [ $TRIAL = 1 ]; then
	hw_trial=$(HWCHECK_TRIAL=1 sh "$C/v3/install/hwcheck.sh" "$K/inventory.txt" "$C/v3/board")
	if [ $? = 0 ]; then
		hw="$hw_trial"; hwrc=0; FORCE_TRIAL=1
		say "TRIAL MODE: continuing with unlisted 8 MiB flash chip ($hw); automatic flash write stays disabled"
	fi
fi
{ echo "board_check=$hw"; cat "$K/inventory.txt"; } > "$C/tc100-inventory.txt" 2>/dev/null; sync
say "inventory: $(grep -E '^(board|sensor_id|sensor_module|wifi_usb|flash_size|flash_name|uboot_version|uboot_md5|env_format)=' "$K/inventory.txt" | awk '{ printf "%s ", $0 }')"
if [ -e "$C/INVENTORY-ONLY" ]; then
	say "inventory only: written to tc100-inventory.txt on the card ($hw). Nothing else was done."
	blink_stop; led blue 1; exit 0
fi
[ $hwrc = 0 ] ||
	stop "this camera is not a TC100 variant the firmware knows ($hw). Please send the file tc100-inventory.txt of this card in a GitHub issue (Hardware inventory), so that it can be supported."
say "hardware: $hw"
BC=$C/v3/board/${hw#board=}.conf
bconf() { awk -v k="$1" 'index($0, k "=") == 1 { print substr($0, length(k) + 2); exit }' "$BC"; }
ISP_GLOB=$(bconf ISP_STOCK_GLOB); ISP_NAME=$(bconf ISP_CONF)
[ -f "$K/stage1.done" ] && stop "step 1 was already done ($K/stage1.done): the camera should start from the card. Check that tc100test/c66.img is on it."
# known-stock.txt too: without it the U-Boot / root / /usr identity checks below would be skipped (only noted)
for f in "$K/envtool" "$K/known-stock.txt" "$C/tc100test/c66.img" "$C/tc100test/c66rd.gz"; do
	[ -f "$f" ] || stop "$f is missing from the card (copy the whole 3.0 package)"
done
awk '$1 == "uboot" && length($2) == 32 { f = 1 } END { exit !f }' "$K/known-stock.txt" ||
	stop "$K/known-stock.txt is damaged (no U-Boot md5): copy the whole 3.0 package again"
for f in c66.img c66rd.gz; do
	want=$(cut -d' ' -f1 "$C/tc100test/$f.md5" 2>/dev/null)
	[ -n "$want" ] && [ "$(md5 < "$C/tc100test/$f")" = "$want" ] || stop "tc100test/$f does not match its md5 (copy it again)"
done
[ "$(wc -c < "$C/tc100test/c66rd.gz")" -eq $INITRD_SIZE ] || stop "tc100test/c66rd.gz is not $INITRD_SIZE bytes"

# 1. Is this the camera?
[ "$(grep '^mtd' /proc/mtd)" = "$MTD_TABLE" ] || stop "the flash partitions are not the ones of a TECKIN TC100 (8 MB, 7 partitions)"
uboot=$(dd if=${MTD}0 bs=4096 count=57 2>/dev/null | md5)
rootfs=$(dd if=${MTD}4 bs=4096 2>/dev/null | md5)
usr=$(dd if=${MTD}6 bs=4096 2>/dev/null | md5)
# /usr: the stock one, or the one the 2.x firmware put there when it was installed to flash (its own install
# checked the stock V1.1.41 /usr first and kept the vendor libraries in it)
usrkind=other
awk -v m="$usr" '$1 == "usr" && $2 == m { f = 1 } END { exit !f }' "$K/known-stock.txt" 2>/dev/null && usrkind=stock
[ $usrkind = other ] && [ -e /usr/tc100/VERSION ] && [ "$(dd if=${MTD}6 bs=4 count=1 2>/dev/null)" = hsqs ] && usrkind="2.x $(cat /usr/tc100/VERSION)"
{ echo "uboot $uboot"; echo "rootfs $rootfs"; echo "usr $usr"; echo "usrkind $usrkind"; } > "$K/camera.txt"
say "camera: U-Boot $uboot, root $rootfs, /usr $usr ($usrkind)"
ucmds=$(sed -n 's/^uboot_cmds=//p' "$K/inventory.txt" 2>/dev/null | head -n 1)
for k in uboot rootfs usr; do
	case "$k:$usrkind" in usr:2.x*) continue ;; esac
	want=$(awk -v k=$k '$1 == k { printf "%s ", $2 }' "$K/known-stock.txt" 2>/dev/null)
	eval got=\$$k
	[ -z "$want" ] && { say "note: no known $k md5 to compare with"; continue; }
	case " $want" in *" $got "*) continue ;; esac
	if [ "$k" != uboot ]; then
		# Since 3.0.1-rc35 only the tiny isp.conf tuning file is copied, never vendor libraries: log rootfs/usr diffs without stopping
		say "note: stock $k ($got) differs from listed ($want); continuing (only isp tuning is used)"
		continue
	fi
	[ -e "$K/ALLOW-OTHER-STOCK" ] && { say "WARNING: $k differs from the tested camera, going on (ALLOW-OTHER-STOCK)"; continue; }
	if [ $TRIAL = 1 ]; then
		case " $ucmds " in
			*" fatload "*" bootm "*|*" bootm "*" fatload "*)
				FORCE_TRIAL=1
				say "TRIAL MODE: U-Boot $uboot is unlisted in known-stock.txt, but supports fatload+bootm; continuing in SD trial mode only"
				continue ;;
		esac
	fi
	stop "$k ($got) is not in tc100-3/known-stock.txt ($want). Rename ESSAI.txt.example to ESSAI.txt to test safely in SD trial mode, or create tc100-3/ALLOW-OTHER-STOCK (at your own risk)."
done
chmod 755 "$K/envtool"
"$K/envtool" show ${MTD}3 > "$K/env-stock.txt" 2>&1 || stop "the U-Boot environment does not read correctly: $(tail -n 1 "$K/env-stock.txt")"
grep -q '^boot_normal=' "$K/env-stock.txt" || stop "the U-Boot environment has no boot_normal command"
grep -q '^bootcmd=' "$K/env-stock.txt" || stop "the U-Boot environment has no bootcmd"

# 2. The whole flash on the card
say "saving the whole flash (8 MB, the system it runs now) to tc100-3/backup/flash-stock.bin..."
dd if=${MTD}0 of="$K/backup/flash-stock.bin" bs=65536 2>/dev/null && sync
# read the copy back from the card, not from the page cache (a card that loses writes must fail here)
echo 3 > /proc/sys/vm/drop_caches 2>/dev/null
a=$(md5 < "$K/backup/flash-stock.bin"); b=$(dd if=${MTD}0 bs=65536 2>/dev/null | md5)
[ "$a" = "$b" ] && [ "$(wc -c < "$K/backup/flash-stock.bin")" -eq 8388608 ] || stop "the flash copy on the card differs from the flash (card?)"
echo "$a  flash-stock.bin" > "$K/backup/flash-stock.bin.md5"
say "flash saved, md5 $a. KEEP IT: it is the way back to the system the camera had before 3.0 ($usrkind), and it holds vendor files: do not publish it."

# 3. Sensor tuning of this camera (colours, exposure): without it the image processor runs untuned (green/magenta cast).
#    No vendor library is copied since 3.0.1-rc35 (tc100_rtsp is a musl program with the free encoder).
mkdir -p "$C/config"
ISP_GLOB=${ISP_GLOB:-isp_f23*mipi*.conf}; ISP_NAME=${ISP_NAME:-isp_f23_mipi_2lane.conf}
# BEGIN isp
# Issue #18 (TS100): the card ended without a usable file. An empty file on the card counted as present (-f), and the
# first match of find was taken whatever it was. Now: empty files do not count, the board's known file (ISP_MD5)
# wins, else the first non-empty match; every candidate is logged, and the copy is checked.
if [ ! -s "$C/config/$ISP_NAME" ]; then
	IM=$(bconf ISP_MD5); I=
	for f in $(find /etc /usr -name "$ISP_GLOB" 2>/dev/null); do
		[ -s "$f" ] || { say "sensor tuning candidate $f: empty, skipped"; continue; }
		m=$(md5 < "$f"); say "sensor tuning candidate $f: $(wc -c < "$f") bytes, md5 $m"
		[ -z "$I" ] && I=$f
		[ -n "$IM" ] && [ "$m" = "$IM" ] && { I=$f; break; }
	done
	[ -n "$I" ] || stop "the sensor tuning file of the camera ($ISP_GLOB) was not found"
	cp "$I" "$C/config/$ISP_NAME" && sync && [ "$(md5 < "$C/config/$ISP_NAME")" = "$(md5 < "$I")" ] ||
		stop "the sensor tuning file could not be copied to the card"
	say "sensor tuning copied from $I"
fi
# END isp

# 3b. Settings and Wi-Fi of the system the camera runs now, so that the trial mode starts with them: the 2.x
#     firmware installed to flash keeps them in jffs2; the stock firmware has its Wi-Fi in anyka_cfg.ini.
#     Files already on the card win.
P=/etc/jffs2/tc100
mkdir -p "$C/config"
if [ -d "$P/config" ]; then
	for f in "$P"/config/* "$P"/config/.wizard_done; do
		[ -e "$f" ] || continue
		n=${f##*/}
		case "$n" in *.dist|*.pre-migrate|*.expired|*.bak*|*-bak|openssl.cnf|packages.lock|ssl|.lkg|lighttpd*) continue ;; esac
		[ -e "$C/config/$n" ] || cp -r "$f" "$C/config/" 2>/dev/null
	done
	say "settings of the 2.x firmware copied to config/"
fi
W=$C/config/wpa_supplicant.conf
if [ ! -f "$W" ]; then
	if [ -f "$P/wpa_supplicant.conf" ]; then cp "$P/wpa_supplicant.conf" "$W"
	elif [ -r /etc/jffs2/anyka_cfg.ini ]; then
		awk -f "$C/v3/install/anyka-wifi.awk" /etc/jffs2/anyka_cfg.ini > "$W.tmp" && mv "$W.tmp" "$W" || rm -f "$W.tmp"
	fi
	[ -f "$W" ] && chmod 600 "$W" && say "Wi-Fi settings of the camera copied to config/wpa_supplicant.conf"
fi
sync

# 4. Boot commands
grep -q '^flashcheck=' "$K/env-stock.txt" && say "note: 3.0 boot commands already present, written again"
# The Anyka U-Boot forks with the 8-byte environment header (envtool "format anyka8", GitHub #17 / #18) do not set the
# card up by themselves: they need "mmc dev 0; mmc rescan" and the first partition named ("mmc 0:1"), as found on the
# camera of #17. The mainline 4-byte one (the tested TC100s) keeps its commands unchanged. envtool writes the
# environment back in the format it found.
envfmt=$(sed -n '1s/.*, format \([a-z0-9]*\)$/\1/p' "$K/env-stock.txt")
SDDEV=0; SDINIT=
if [ "$envfmt" = anyka8 ]; then
	case " $ucmds " in
		*" mmc "*) SDDEV=0:1; SDINIT="mmc dev 0; mmc rescan; " ;;
		*) stop "this U-Boot has the Anyka 8-byte environment but no mmc command: the card could not be read at boot" ;;
	esac
	say "U-Boot environment: Anyka 8-byte header, card loaded with 'mmc dev 0; mmc rescan; fatload mmc 0:1'"
fi
"$K/envtool" set ${MTD}3 "$K/backup/env-stock.bin" \
	"sdargs=$BOOTARGS" \
	"flashargs=$BOOTARGS flashroot=1" \
	"sdload=${SDINIT}fatload mmc $SDDEV 0x82000000 tc100test/c66.img; fatload mmc $SDDEV 0x81000000 tc100test/c66rd.gz" \
	"sdboot=setenv bootargs \${sdargs}; bootm 0x82000000" \
	"flashcheck=sf probe 0:0 20000000 0; sf read 0x81000000 0x23b000 0x1ec000; mw.b 0x80800000 0xfd; mw.b 0x80800001 0x37; mw.b 0x80800002 0x7a; mw.b 0x80800003 0x58; mw.b 0x80800004 0x5a; mw.b 0x80800005 0x00; cmp.b 0x80800000 0x81000000 6" \
	"flashload=sf read 0x82000000 0x39000 0x200000" \
	"flashboot=run flashload; setenv bootargs \${flashargs}; bootm 0x82000000" \
	"bootcmd=run sdload sdboot; run flashcheck flashboot; run boot_normal" >> "$LOG" 2>&1
rc=$?
case $rc in
	0) ;;
	4) stop "the U-Boot environment could not be written; the original was put back (envtool $rc)" ;;
	5) say "FAILED: the U-Boot environment could not be written nor restored (envtool 5). U-Boot will use its built-in environment: the camera starts its stock firmware. Backup: tc100-3/backup/env-stock.bin"; blink_stop; led red 1; exit 1 ;;
	1|2|3) stop "envtool failed ($rc)" ;;	# usage, read / CRC problem, backup failed: nothing written
	*) say "FAILED: envtool stopped during the U-Boot environment write (exit $rc): the environment may be incomplete. U-Boot then uses its built-in environment. Backup: tc100-3/backup/env-stock.bin"; blink_stop; led red 1; exit 1 ;;
esac
"$K/envtool" show ${MTD}3 > "$K/env-3.0.txt" 2>&1
[ $FORCE_TRIAL = 1 ] && echo "trial-only: unverified uboot or flash chip" > "$K/FORCE-TRIAL"
date > "$K/stage1.done"; sync
say "step 1 DONE: restarting; the camera now starts the 3.0 firmware from this card, checks itself and installs to the flash (unless ESSAI.txt is on the card: trial mode)."
blink_stop; led blue 1
sleep 2
reboot
