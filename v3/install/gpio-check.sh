#!/bin/sh
# gpio-check.sh: which GPIOs a camera of the TC100 family really uses (issue #18, TS100), before a board profile is
# written for it. Run by hand on the camera (SD trial or flash); nothing calls it at boot.
#
# Usage: sh /mnt/v3/install/gpio-check.sh [read|button|outputs|all]      (default: all)
#   read     the GPIO direction and level registers and the pin-share registers, read from /dev/mem (read only: no
#            pin is requested, no direction, level or pin function changes), then the LED and IR-cut state;
#   button   samples the level registers for GPIO_CHECK_SECONDS (15) while the reset button is pressed and released
#            three times, and lists the pins that changed (read only);
#   outputs  turns each output of the TC100 map off and on, then back to how it was, through the controls the
#            firmware itself uses on a TC100 (blue LED, red LED, IR LEDs, IR-cut filter, speaker): on a TS100 this
#            does nothing the running firmware does not already do. Each step says what to look or listen for.
# The report goes to the console and to tc100-3/gpio-check.txt on the card (GPIO_CHECK_OUT; /tmp without a card).
# Never writes the flash, never writes /dev/mem, never drives a pin outside the TC100 map.
#
# TC100 map (stock 3.4 board table; Linux 6.6 numbers = 512 + pin): reset button 10 (input, active low), speaker
# amplifier 14, blue LED 15, IR LEDs 19, red LED 47, sensor reset 49, IR-cut 80 (day) / 81 (night).

MODE=${1:-all}
MEM=${GPIO_CHECK_MEM:-/dev/mem}
MEMOFF=${GPIO_CHECK_MEMOFF:-0}			# tests: the fake /dev/mem starts at this address
# Linux ARM /dev/mem refuses read() (dd) on MMIO ranges (0x08000074, 0x20170000); use devmem (mmap) on real /dev/mem
DEVMEM=${GPIO_CHECK_DEVMEM:-}
if [ -z "$DEVMEM" ] && [ "$MEM" = /dev/mem ] && [ "$MEMOFF" = 0 ]; then
	DEVMEM=$(command -v devmem 2>/dev/null || true)
fi
SYS=${GPIO_CHECK_SYS:-/sys}
SECONDS_BUTTON=${GPIO_CHECK_SECONDS:-15}
PAUSE=${GPIO_CHECK_PAUSE:-4}			# seconds each output step holds its state
NAP=${GPIO_CHECK_NAP:-}				# tests: command run between two button samples
SETCONF=${GPIO_CHECK_SETCONF:-/mnt/bin/setconf}
PLAY=${GPIO_CHECK_PLAY:-/mnt/scripts/speaker-play.sh}
IRCUT_STATE=${GPIO_CHECK_IRCUT_STATE:-/var/run/ircut}

case $MODE in read|button|outputs|all) ;; *) echo "usage: $0 [read|button|outputs|all]" >&2; exit 2 ;; esac

if [ -n "$GPIO_CHECK_OUT" ]; then OUT=$GPIO_CHECK_OUT
elif grep -q " /mnt/sd " /proc/mounts 2>/dev/null && mkdir -p /mnt/sd/tc100-3 2>/dev/null; then OUT=/mnt/sd/tc100-3/gpio-check.txt
else OUT=/tmp/gpio-check.txt
fi
: > "$OUT" || { echo "gpio-check: cannot write $OUT" >&2; exit 1; }
say() { echo "$*"; echo "$*" >> "$OUT"; }

# GPIO banks (patch 0009): direction 0x20170000 + 4b (bit set = output), level 0x20170018 + 4b; 32, 32, 22 pins
GPIO_DIR=0x20170000
GPIO_DAT=0x20170018
SHARE=0x08000074				# SYSCTRL pin-share registers 0x74, 0x78, 0x7c, 0x80
NGPIO="32 32 22"

rd32() {	# $1: physical address; prints the 32-bit word in hex (little endian, as the CPU reads it)
	if [ -n "$DEVMEM" ]; then
		_v=$("$DEVMEM" "$1" 32 2>/dev/null | sed 's/^0[xX]//' | tr 'A-F' 'a-f')
	else
		# od -x: two 16-bit hex words after the offset, low one first; the form busybox od accepts with and without
		# CONFIG_DESKTOP (-t, -X are not in both)
		_v=$(dd if="$MEM" bs=4 count=1 skip=$(( ($1 - MEMOFF) / 4 )) 2>/dev/null | od -x | awk 'NR == 1 && $3 != "" { print $3 $2 }')
	fi
	[ -n "$_v" ] && echo "$_v" || echo "--------"
}

func() {	# $1: pin; the TC100 function of that pin
	case $1 in
		10) echo "reset button (TC100, input, active low)" ;;
		14) echo "speaker amplifier (TC100)" ;;
		15) echo "blue LED (TC100)" ;;
		19) echo "IR LEDs (TC100)" ;;
		47) echo "red LED (TC100)" ;;
		49) echo "sensor reset (TC100 and TS100)" ;;
		80) echo "IR-cut day (TC100)" ;;
		81) echo "IR-cut night (TC100)" ;;
		*) echo "" ;;
	esac
}

do_read() {
	say "== Board"
	say "version: $(cat /mnt/VERSION 2>/dev/null)  kernel: $(uname -r 2>/dev/null)"
	say "board profile: $(cat /tmp/board 2>/dev/null || echo unknown)"
	say ""
	say "== Pin-share registers (SYSCTRL 0x74 0x78 0x7c 0x80)"
	say "$(rd32 $SHARE) $(rd32 $((SHARE + 4))) $(rd32 $((SHARE + 8))) $(rd32 $((SHARE + 12)))"
	say ""
	say "== GPIO registers (direction: 1 = output; level)"
	b=0
	for n in $NGPIO; do
		say "bank $b: dir $(rd32 $((GPIO_DIR + 4 * b)))  level $(rd32 $((GPIO_DAT + 4 * b)))"
		b=$((b + 1))
	done
	say ""
	say "== Pins (Linux number = 512 + pin): direction, level, TC100 function"
	b=0
	for n in $NGPIO; do
		d=$(rd32 $((GPIO_DIR + 4 * b))); v=$(rd32 $((GPIO_DAT + 4 * b)))
		case $d$v in *-*) say "bank $b: registers not readable"; b=$((b + 1)); continue ;; esac
		i=0
		while [ $i -lt "$n" ]; do
			p=$((32 * b + i))
			dir=in; [ $(( (0x$d >> i) & 1 )) = 1 ] && dir=out
			fn=$(func $p)
			# every output, and every pin of the TC100 map
			if [ $dir = out ] || [ -n "$fn" ]; then
				say "pin $p ($((512 + p))): $dir level $(( (0x$v >> i) & 1 ))${fn:+  - $fn}"
			fi
			i=$((i + 1))
		done
		b=$((b + 1))
	done
	say ""
	say "== LEDs (/sys/class/leds)"
	for l in "$SYS"/class/leds/*; do
		[ -e "$l/brightness" ] && say "${l##*/}: brightness $(cat "$l/brightness" 2>/dev/null) trigger $(sed 's/.*\[\(.*\)\].*/\1/' "$l/trigger" 2>/dev/null)"
	done
	say "IR-cut state file: $(cat "$IRCUT_STATE" 2>/dev/null || echo none) (1 = day, 0 = night)"
	say ""
}

do_button() {
	say "== Reset button: press and release it 3 times within $SECONDS_BUTTON s (read only)"
	samples=$((SECONDS_BUTTON * 10))
	l0=$(rd32 $GPIO_DAT); l1=$(rd32 $((GPIO_DAT + 4))); l2=$(rd32 $((GPIO_DAT + 8)))
	case $l0$l1$l2 in *-*) say "level registers not readable: skipped"; say ""; return ;; esac
	st0=$l0; st1=$l1; st2=$l2; c0=0; c1=0; c2=0	# first levels; bits that changed at least once
	t=""					# "pin:transitions" list
	s=0
	while [ $s -lt $samples ]; do
		if [ -n "$NAP" ]; then sh -c "$NAP"; else usleep 100000 2>/dev/null || sleep 1; fi
		n0=$(rd32 $GPIO_DAT); n1=$(rd32 $((GPIO_DAT + 4))); n2=$(rd32 $((GPIO_DAT + 8)))
		for b in 0 1 2; do
			eval "o=\$l$b; n=\$n$b"
			x=$(( 0x$o ^ 0x$n ))
			if [ $x != 0 ]; then
				eval "c$b=\$(( c$b | x ))"
				i=0
				while [ $i -lt 32 ]; do
					if [ $(( (x >> i) & 1 )) = 1 ]; then
						p=$((32 * b + i)); k=$(eval "echo \${tr_$p:-0}"); eval "tr_$p=$((k + 1))"
					fi
					i=$((i + 1))
				done
			fi
			eval "l$b=\$n$b"
		done
		s=$((s + 1))
	done
	found=0
	for b in 0 1 2; do
		eval "c=\$c$b; st=\$st$b"
		i=0
		while [ $i -lt 32 ]; do
			if [ $(( (c >> i) & 1 )) = 1 ]; then
				p=$((32 * b + i)); k=$(eval "echo \${tr_$p:-0}")
				fn=$(func $p)
				say "pin $p ($((512 + p))): $k changes, level at start $(( (0x$st >> i) & 1 ))${fn:+  - $fn}"
				found=1
			fi
			i=$((i + 1))
		done
	done
	[ $found = 1 ] || say "no pin changed: the button was not pressed, or it is not on a GPIO"
	say "(TC100: pin 10, 6 changes for 3 presses, level 1 at rest)"
	say ""
}

hold() {	# $1: what to look for; waits PAUSE seconds (or Enter on a terminal)
	say "   -> $1"
	if [ -t 0 ] && [ "$PAUSE" != 0 ]; then
		printf '      (Enter when seen) '; read -r _ </dev/tty 2>/dev/null || sleep "$PAUSE"
	elif [ "$PAUSE" != 0 ]; then
		sleep "$PAUSE"
	fi
}

led_step() {	# $1: LED name in /sys/class/leds, $2: what it is
	f=$SYS/class/leds/$1/brightness
	if [ ! -w "$f" ]; then say "$2: no /sys/class/leds/$1 (skipped)"; return; fi
	was=$(cat "$f")
	say "$2 (/sys/class/leds/$1, now $was):"
	echo 0 > "$f"; hold "$2 OFF"
	echo 1 > "$f"; hold "$2 ON"
	echo "$was" > "$f"
	say "   restored to $was"
}

do_outputs() {
	say "== Outputs of the TC100 map, one at a time (each one put back as it was)"
	say "Do this in daylight: the day/night service may switch the IR LEDs or the IR-cut back within a minute."
	led_step blue "blue LED (front, pin 15)"
	led_step red "red LED (pin 47)"
	led_step ir "IR LEDs (pin 19; look at the front through a phone camera: they glow purple)"
	if [ -x "$SETCONF" ]; then
		was=$(cat "$IRCUT_STATE" 2>/dev/null); [ "$was" = 0 ] || was=1
		say "IR-cut filter (pins 80 / 81, now $([ "$was" = 1 ] && echo day || echo night)):"
		"$SETCONF" -k e -v 0 >/dev/null 2>&1; hold "a click; filter out (night position: the picture turns pink in daylight)"
		"$SETCONF" -k e -v 1 >/dev/null 2>&1; hold "a click; filter back (day position: normal colours)"
		"$SETCONF" -k e -v "$was" >/dev/null 2>&1
		say "   restored to $([ "$was" = 1 ] && echo day || echo night)"
	else
		say "IR-cut filter: no $SETCONF (skipped)"
	fi
	clip=""
	for c in ${GPIO_CHECK_CLIP:-} /mnt/sounds/test-1k-m12.pcm /mnt/sd/sounds/test-1k-m12.pcm /mnt/sounds/startup.alaw /mnt/sounds/startup.pcm; do
		[ -f "$c" ] && { clip=$c; break; }
	done
	if [ -x "$PLAY" ] && [ -n "$clip" ]; then
		say "Speaker (amplifier pin 14), playing ${clip##*/}:"
		"$PLAY" "$clip" 80 >/dev/null 2>&1
		hold "a tone or the start-up sound from the speaker"
	else
		say "Speaker: no player or no clip (skipped)"
	fi
	say ""
}

say "gpio-check $(date '+%Y-%m-%d %H:%M:%S' 2>/dev/null), mode $MODE"
say ""
case $MODE in
	read) do_read ;;
	button) do_button ;;
	outputs) do_outputs ;;
	all) do_read; do_button; do_outputs ;;
esac
say "Report: $OUT. Post it on the issue with what you saw at each output step (which LED, its colour, the IR glow,"
say "the click and the colour change, the sound), and what the stock firmware does with the third LED"
say "(system_state_led) if your camera has one."
exit 0
