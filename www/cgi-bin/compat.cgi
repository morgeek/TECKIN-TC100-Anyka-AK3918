#!/bin/sh
# compat.cgi: the compatibility report of this camera (v3/install/compat-check.sh), for the web page Hardware ->
# Compatibility check and for a GitHub issue "Hardware compatibility report".
#   GET                       the last report, text/plain (none yet: says so)
#   POST ?cmd=save&blue_led=yes|no|none|skip&red_led=...&ir_leds=...&ir_cut=...&speaker=...&button=...&mic_live=...
#                             keeps the answers of the person in front of the camera (tc100-3/compat-manual.txt on the
#                             card, /tmp without one); JSON
#   POST ?cmd=run             runs the checks again (about 10 s) and returns the new report, text/plain
# The POSTs need the CSRF token (mutation_guard). Nothing is written to the flash.
. /mnt/www/cgi-bin/func.cgi
I=${COMPAT_INSTALL:-/mnt/v3/install}
SD=${COMPAT_SD:-/mnt/sd}
if grep -q " $SD vfat " /proc/mounts 2>/dev/null; then
	OUT=${COMPAT_OUT:-$SD/tc100-3/compat-report.txt}; MANUAL=${COMPAT_MANUAL:-$SD/tc100-3/compat-manual.txt}
else
	OUT=${COMPAT_OUT:-/tmp/compat-report.txt}; MANUAL=${COMPAT_MANUAL:-/tmp/compat-manual.txt}
fi

case "${F_cmd:-}" in
	save|run) mutation_guard ;;
esac

case "${F_cmd:-}" in
	save)
		printf 'Content-Type: application/json\r\nCache-Control: no-store\r\n\r\n'
		mkdir -p "${MANUAL%/*}" 2>/dev/null
		{
			echo "# answers of Hardware -> Compatibility check ($(date '+%Y-%m-%d %H:%M' 2>/dev/null))"
			for k in blue_led red_led ir_leds ir_cut speaker button mic_live; do
				eval "v=\${F_$k:-}"
				case "$v" in yes|no|none|skip) echo "$k=$v" ;; esac
			done
		} > "$MANUAL.tmp" 2>/dev/null && mv -f "$MANUAL.tmp" "$MANUAL" 2>/dev/null
		if [ -s "$MANUAL" ]; then
			json_body_ok "Answers saved"
		else
			json_body_err "SAVE_FAILED" "The answers could not be saved"
		fi
		;;
	run)
		printf 'Content-Type: text/plain; charset=utf-8\r\nCache-Control: no-store\r\n\r\n'
		COMPAT_OUT="$OUT" COMPAT_MANUAL="$MANUAL" sh "$I/compat-check.sh" 2>/dev/null
		;;
	*)
		printf 'Content-Type: text/plain; charset=utf-8\r\nCache-Control: no-store\r\n\r\n'
		if [ -s "$OUT" ]; then cat "$OUT"
		else echo "No compatibility report yet: open Hardware -> Compatibility check and run it."; fi
		;;
esac
exit 0
