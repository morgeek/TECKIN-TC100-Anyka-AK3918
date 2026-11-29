#!/bin/sh
# hwcheck.sh INVENTORY [BOARD_DIR]   which board profile is this camera?
#
# Compares an inventory (v3/install/inventory.sh output) with each v3/board/*.conf. Prints "board=<file name>" and
# exits 0 for the first profile that matches, or prints "unknown: <what differs>" and exits 1. Read-only.
#   sensor  the id logged by the 3.0 kernel when there is one (SENSOR_ID), else the stock sensor module
#           (STOCK_SENSOR_MODULE): the stock kernel's log does not keep the id
#   Wi-Fi   USB vendor:product (WIFI_USB)
#   flash   size (FLASH_SIZE), erase size (FLASH_ERASE), and JEDEC id / part name (FLASH_JEDEC, FLASH_NAME);
#           HWCHECK_FLASH_ID=1 (flash install, on Linux 6.6) also refuses a chip the kernel did not identify;
#           HWCHECK_TRIAL=1 (SD trial only, ignored if HWCHECK_FLASH_ID=1) allows an unlisted 8 MiB / 4 KiB flash chip
INV=${1:?usage: hwcheck.sh INVENTORY [BOARD_DIR]}
BD=${2:-$(cd "$(dirname "$0")/../board" 2>/dev/null && pwd)}
# an applet missing from the camera's own busybox: the card's busybox (bin/busybox, 1.35) has them all
for a in sed awk tr md5sum cut grep head tail readlink; do
	command -v $a >/dev/null 2>&1 && continue
	for b in /mnt/bin/busybox /mnt/sd/bin/busybox; do [ -x $b ] && { eval "$a() { $b $a \"\$@\"; }"; break; }; done
done
iv() { sed -n "s/^$1=//p" "$INV" | head -n 1; }
bv() { sed -n "s/^$1=//p" "$2" | head -n 1; }
[ -r "$INV" ] || { echo "unknown: no inventory ($INV)"; exit 1; }
sid=$(iv sensor_id); smod=$(iv sensor_module); wifi=$(iv wifi_usb); wdrv=$(iv wifi_driver)
fw=$(iv firmware); kern=$(iv kernel)
fsz=$(iv flash_size); ferase=$(iv flash_erase); fj=$(iv flash_jedec); fn=$(iv flash_name)
why=
for f in "$BD"/*.conf; do
	[ -f "$f" ] || continue
	b=${f##*/}; b=${b%.conf}; r=
	if [ -n "$sid" ] && [ "$sid" != unknown ]; then
		[ "$sid" = "$(bv SENSOR_ID "$f")" ] || r="$r sensor $sid"
	elif [ -n "$smod" ] && [ "$smod" != unknown ]; then
		[ "$smod" = "$(bv STOCK_SENSOR_MODULE "$f")" ] || r="$r sensor module $smod"
	else r="$r sensor not identified"; fi
	if [ -n "$wifi" ] && [ "$wifi" != unknown ]; then
		echo " $wifi " | grep -q " $(bv WIFI_USB "$f") " || r="$r Wi-Fi $wifi"
	else
		swd=$(bv STOCK_WIFI_DRIVER "$f")
		case "$HWCHECK_FLASH_ID:$kern:$fw" in
			:3.4*:stock|:3.4*:2.x*)
				[ -n "$swd" ] && [ "$wdrv" = "$swd" ] || r="$r Wi-Fi ${wifi:-unknown}" ;;
			*)
				r="$r Wi-Fi ${wifi:-unknown}" ;;
		esac
	fi
	[ "$fsz" = "$(bv FLASH_SIZE "$f")" ] || r="$r flash size $fsz"
	want_erase=$(bv FLASH_ERASE "$f")
	if [ -n "$want_erase" ] && [ -n "$ferase" ] && [ "$ferase" != unknown ]; then
		[ "$ferase" = "$want_erase" ] || r="$r flash erase $ferase"
	fi
	if [ -n "$fj$fn" ] && [ "$fj" != unknown -o "$fn" != unknown ]; then
		fnl=$(echo "$fn" | awk '{ print tolower($0) }')
		j_ok=0; n_ok=0
		[ -n "$fj" ] && [ "$fj" != unknown ] && echo " $(bv FLASH_JEDEC "$f") " | grep -q " $fj " && j_ok=1
		[ -n "$fnl" ] && [ "$fnl" != unknown ] && echo " $(bv FLASH_NAME "$f") " | grep -q " $fnl " && n_ok=1
		if [ $j_ok = 0 ] && [ $n_ok = 0 ]; then
			if [ -n "$HWCHECK_FLASH_ID" ] || [ -z "$HWCHECK_TRIAL" ]; then
				r="$r flash chip $fj $fn"
			fi
		fi
	elif [ -n "$HWCHECK_FLASH_ID" ]; then r="$r flash chip not identified"
	fi
	[ -z "$r" ] && { echo "board=$b"; exit 0; }
	why="$why [$b:$r]"
done
[ -n "$why" ] || why=" no board profile in $BD"
echo "unknown:$why"
exit 1
