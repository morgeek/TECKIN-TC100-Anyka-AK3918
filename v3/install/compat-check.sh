#!/bin/sh
# compat-check.sh [--quiet]: compatibility report of a camera of the TC100 family (TECKIN TC100 and the cameras with the
# same board, such as the TECKIN TS100 of issue #18), one line per function with a status, and a verdict.
#
# Read only, except a 1-byte test file on the card (written, read back, removed). Nothing personal in the report: no
# MAC address, Wi-Fi name, password or IP address. Run in the SD trial (v3/autorun-linux66.sh, about 90 s after the
# start, when the video has run a while), by the web page Hardware -> Compatibility check (cgi-bin/compat.cgi), or by
# hand: sh /mnt/v3/install/compat-check.sh
#
# Status of each line:
#   OK     measured and works
#   CHECK  not measured, or needs a person (the LEDs, the IR-cut filter, the speaker, the button): answer the steps of
#          Hardware -> Compatibility check, whose answers (COMPAT_MANUAL) are merged here
#   FAIL   measured and does not work
# Verdict: "compatible" (every line OK), "compatible, still to check: ..." (no FAIL, some CHECK), "not compatible
# yet: ..." (a FAIL). The flash install line says whether this U-Boot is one the installer knows; a camera whose U-Boot
# is not known stays on the SD trial (nothing is written to its flash) until an install has been tested on it.
#
# Output: stdout (unless --quiet) and COMPAT_OUT (tc100-3/compat-report.txt on the card, /tmp/compat-report.txt
# without one). Every input is overridable for the host tests (tests/test_compat_check.py).
QUIET=; [ "$1" = --quiet ] && QUIET=1
I=${COMPAT_INSTALL:-/mnt/v3/install}
BOARDS=${COMPAT_BOARDS:-/mnt/v3/board}
INV=${COMPAT_INV:-/tmp/inventory.txt}
SD=${COMPAT_SD:-/mnt/sd}
FULLINV=${COMPAT_FULLINV:-$SD/tc100-inventory.txt}
RTSPLOG=${COMPAT_RTSPLOG:-/tmp/logs/tc100_rtsp.log}
COUNTERS=${COMPAT_COUNTERS:-/tmp/tc100_rtsp.counters}
SOUND=${COMPAT_SOUND:-/var/run/sound_level}
ISP=${COMPAT_ISP:-/lib/firmware/anyka/isp.conf}
WIRELESS=${COMPAT_WIRELESS:-/proc/net/wireless}
NETSYS=${COMPAT_NETSYS:-/sys/class/net}
MOUNTS=${COMPAT_MOUNTS:-/proc/mounts}
KNOWN=${COMPAT_KNOWN:-$I/known-stock.txt}
WAIT=${COMPAT_WAIT:-6}
FLASHMODE=${COMPAT_FLASHMODE:-/tmp/flashmode}
if grep -q " $SD vfat " "$MOUNTS" 2>/dev/null; then CARD=1; else CARD=; fi
if [ -n "$CARD" ]; then
	OUT=${COMPAT_OUT:-$SD/tc100-3/compat-report.txt}; MANUAL=${COMPAT_MANUAL:-$SD/tc100-3/compat-manual.txt}
else
	OUT=${COMPAT_OUT:-/tmp/compat-report.txt}; MANUAL=${COMPAT_MANUAL:-/tmp/compat-manual.txt}
fi
dmesg_text() { if [ -n "$COMPAT_DMESG" ]; then cat "$COMPAT_DMESG" 2>/dev/null; else dmesg 2>/dev/null; fi; }
kv() { sed -n "s/^$1=//p" "$2" 2>/dev/null | head -n 1; }

LINES=/tmp/compat-lines.$$
: > "$LINES"
trap 'rm -f "$LINES"' EXIT INT TERM
line() { printf '%-6s %-14s %s\n' "$1" "$2" "$3" >> "$LINES"; }

[ -s "$INV" ] || { mkdir -p "${INV%/*}" 2>/dev/null; sh "$I/inventory.sh" --quick > "$INV" 2>/dev/null; }

# --- board profile: the identity of sensor, Wi-Fi and flash (v3/install/hwcheck.sh)
hw=$(HWCHECK_TRIAL=1 sh "$I/hwcheck.sh" "$INV" "$BOARDS" 2>&1); hw_rc=$?
case "$hw_rc:$hw" in
	0:board=*) prof=${hw#board=}; line OK board "profile ${prof%.conf}: sensor $(kv sensor_id "$INV"), Wi-Fi $(kv wifi_usb "$INV"), flash $(kv flash_name "$INV") $(( $(kv flash_size "$INV" | tr -cd 0-9 | sed 's/^$/0/') / 1048576 )) MiB" ;;
	*) prof=; line FAIL board "no TC100-family profile: ${hw#unknown: }" ;;
esac
PROF=
if [ -n "$prof" ]; then
	for f in "$BOARDS/$prof" "$BOARDS/$prof.conf"; do [ -f "$f" ] && PROF=$f; done
fi

# --- SoC and memory
soc=$(kv board "$INV"); ram=$(kv ram_kb "$INV" | tr -cd 0-9)
case "$soc" in
	*[Aa][Kk]39*|*[Aa][Kk]3918*|*[Aa]nyka*) line OK soc "$soc, ${ram:-?} kB of RAM for Linux" ;;
	'') line CHECK soc "not read" ;;
	*) line FAIL soc "$soc: not an Anyka AK3918EV300" ;;
esac

# --- image sensor: found, and its reset (kernel patch 0026)
dm=$(dmesg_text)
sid=$(printf '%s\n' "$dm" | sed -n 's/.*sensor id \(0x[0-9a-fA-F]*\).*/\1/p' | tail -n 1)
mipi=$(printf '%s\n' "$dm" | sed -n 's/.*\(MIPI [0-9] lane[^,]*\).*/\1/p' | tail -n 1)
rst=; printf '%s\n' "$dm" | grep -q 'sensor reset pulsed' && rst=", reset pulsed"
if [ -n "$sid" ]; then
	want=$( [ -n "$PROF" ] && kv SENSOR_ID "$PROF" )
	if [ -z "$want" ] || [ "$sid" = "$want" ]; then line OK sensor "id $sid${mipi:+, $mipi}$rst"
	else line FAIL sensor "id $sid, the profile expects $want"; fi
elif printf '%s\n' "$dm" | grep -q 'no sensor answered'; then
	line FAIL sensor "no sensor answered on I2C (reset pin? see docs/hardware-variants.md, GPIO 49)"
else
	line CHECK sensor "no sensor line in the kernel log yet (the video has not started)"
fi

# --- sensor tuning (isp.conf: also the sensor's register init list)
if [ -s "$ISP" ]; then
	isz=$(wc -c < "$ISP" | tr -cd 0-9); imd=$(md5sum "$ISP" 2>/dev/null | cut -d' ' -f1)
	known=$( [ -n "$PROF" ] && kv ISP_MD5 "$PROF" )
	case " $known " in
		*" $imd "*) line OK tuning "isp.conf $isz bytes, the known file of this board (md5 $imd)" ;;
		*) line CHECK tuning "isp.conf $isz bytes, md5 $imd: not the file of the tested cameras (colours to check)" ;;
	esac
else
	line FAIL tuning "no sensor tuning file: no picture (the stock firmware's isp_f23*mipi*.conf is needed)"
fi

# --- video: the last statistics window of the video server (5 s), and its failure counters
st=$(grep '^STAT ' "$RTSPLOG" 2>/dev/null | tail -n 1)
cap=$(printf '%s\n' "$st" | sed -n 's/.*STAT cap \([0-9]*\).*/\1/p')
pf=$(sed -n 's/.*pic_fail=\([0-9]*\).*/\1/p' "$COUNTERS" 2>/dev/null)
cs=$(sed -n 's/.*cap_stall=\([0-9]*\).*/\1/p' "$COUNTERS" 2>/dev/null)
if [ -z "$cap" ]; then
	line FAIL video "no statistics from the video server (no picture, or not started)"
elif [ "$cap" -ge 100 ]; then
	line OK video "$cap pictures per 5 s window, failed pictures ${pf:-0}, capture stalls ${cs:-0}"
elif [ "$cap" -gt 0 ]; then
	line CHECK video "only $cap pictures per 5 s window (25 fps gives 125; privacy mode halves it)"
else
	line FAIL video "0 pictures per 5 s window: the sensor sends nothing"
fi

# --- Wi-Fi: the chip, and whether the link is up (no name, no address in the report)
wu=$(kv wifi_usb "$INV")
wl=
if [ -r "${COMPAT_WIFI_AVG:-/tmp/wifi-signal.avg}" ]; then
	read -r _wt _wa < "${COMPAT_WIFI_AVG:-/tmp/wifi-signal.avg}" 2>/dev/null
	case "$_wa" in -[0-9]|-[0-9][0-9]|-10[0-9]|-110) wl="$_wa" ;; esac
fi
if [ -z "$wl" ] && [ -r "$WIRELESS" ]; then
	wl=$(awk '$1 == "wlan0:" { gsub(/\./, "", $4); print $4 }' "$WIRELESS" 2>/dev/null)
fi
op=$(cat "$NETSYS/wlan0/operstate" 2>/dev/null)
if [ "$op" = up ]; then line OK wifi "chip ${wu:-?}, connected${wl:+, signal $wl dBm}"
elif [ -d "$NETSYS/wlan0" ]; then line CHECK wifi "chip ${wu:-?}, interface present but not connected (wifi.txt?)"
else line FAIL wifi "no Wi-Fi interface (chip ${wu:-not found})"; fi

# --- microphone: the level the video server writes (only while the sound detection runs)
lv=; n=0
while [ $n -lt $((WAIT / 2 + 1)) ]; do
	t=; r=; read -r t r _ < "$SOUND" 2>/dev/null
	now=$(date +%s); case "$t" in ''|*[!0-9]*) ;; *) [ $((now - t)) -le 10 ] && case "$r" in -[0-9]*|0) lv="$lv $r" ;; esac ;; esac
	n=$((n + 1)); [ $n -lt $((WAIT / 2 + 1)) ] && sleep 2
done
lo=; hi=; for v in $lv; do [ -z "$lo" ] || [ "$v" -lt "$lo" ] && lo=$v; [ -z "$hi" ] || [ "$v" -gt "$hi" ] && hi=$v; done
if [ -n "$lo" ]; then
	if [ "$lo" -le -90 ] && [ "$hi" -le -90 ]; then line CHECK microphone "level stays at $lo dBFS: silent room, or no microphone"
	else line OK microphone "level heard: $lo to $hi dBFS"; fi
else
	line CHECK microphone "no level (switch the sound detection on, Settings -> Detection, or answer the check page)"
fi

# --- microSD card: mounted and writable (1-byte file written, read back, removed)
if [ -n "$CARD" ]; then
	free=$(df -k "$SD" 2>/dev/null | awk 'NR == 2 { print int($4 / 1024) }')
	tf=$SD/tc100-3/.compat-write.$$
	if mkdir -p "$SD/tc100-3" 2>/dev/null && echo x > "$tf" 2>/dev/null && [ "$(cat "$tf" 2>/dev/null)" = x ]; then
		line OK sdcard "FAT card, ${free:-?} MiB free, written and read back"
	else line FAIL sdcard "card mounted but not writable"; fi
	rm -f "$tf"
else
	line CHECK sdcard "no card mounted"
fi

# --- flash install: is this U-Boot one the installer knows?
if [ -f "$FLASHMODE" ]; then
	line OK flash-install "running from the flash"
else
	um=$(kv uboot_md5 "$FULLINV"); [ -n "$um" ] || um=$(kv uboot_md5 "$INV")
	ef=$(kv env_format "$FULLINV"); [ -n "$ef" ] || ef=$(kv env_format "$INV")
	if [ -z "$um" ]; then
		line CHECK flash-install "U-Boot md5 not read (tc100-inventory.txt of the stock firmware missing): SD trial only"
	elif grep -q "^uboot $um\$" "$KNOWN" 2>/dev/null; then
		line OK flash-install "U-Boot known (md5 $um, environment ${ef:-?}): the flash install is possible"
	else
		line CHECK flash-install "U-Boot md5 $um (environment ${ef:-?}) not in known-stock.txt: SD trial only until a flash install is tested on it"
	fi
fi

# --- what a person must see or hear: answers of Hardware -> Compatibility check
for k in blue_led:"blue LED" red_led:"red LED" ir_leds:"infrared LEDs (night)" ir_cut:"IR-cut filter (click)" speaker:"speaker" button:"reset button" mic_live:"microphone (clap)"; do
	key=${k%%:*}; what=${k#*:}
	a=$(sed -n "s/^$key=//p" "$MANUAL" 2>/dev/null | tail -n 1)
	case "$a" in
		yes) line OK "$key" "$what: works (checked by a person)" ;;
		no) line FAIL "$key" "$what: does not work (checked by a person)" ;;
		none) line OK "$key" "$what: this camera has none" ;;
		*) line CHECK "$key" "$what: not checked yet (Hardware -> Compatibility check)" ;;
	esac
done

fails=$(awk '$1 == "FAIL" { printf "%s%s", s, $2; s = ", " }' "$LINES")
checks=$(awk '$1 == "CHECK" { printf "%s%s", s, $2; s = ", " }' "$LINES")
if [ -n "$fails" ]; then verdict="not compatible yet: $fails"
elif [ -n "$checks" ]; then verdict="compatible, still to check: $checks"
else verdict=compatible; fi
ver=$(head -n 1 /mnt/VERSION 2>/dev/null); mode=trial; [ -f "$FLASHMODE" ] && mode=flash

{
	echo "# TC100-family compatibility report ($(date '+%Y-%m-%d %H:%M' 2>/dev/null), firmware ${ver:-?}, $mode)"
	echo "# OK = works, CHECK = to check (by a person, or not measured), FAIL = does not work. No MAC, Wi-Fi name or IP here."
	echo "verdict=$verdict"
	cat "$LINES"
} > "$OUT.tmp" 2>/dev/null && mv -f "$OUT.tmp" "$OUT" 2>/dev/null
[ -n "$CARD" ] && sync
[ -n "$QUIET" ] || cat "$OUT" 2>/dev/null || { echo "verdict=$verdict"; cat "$LINES"; }
exit 0
