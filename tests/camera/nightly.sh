#!/bin/sh
# nightly.sh: one silent health check of a camera a night, compared with the night before (plan 3.5.1, point 5).
#
# TEST TOOL, never part of a build. It runs on another machine of the LAN (a NAS, a Raspberry Pi: sh, ssh, optional curl)
# and only reads: no restart, no sound, no write on the camera's flash, card or settings, the video is not cut.
# With NIGHTLY_RECETTE=1 it also runs the harmless checks of recette.sh there (from /tmp, never --disruptive nor --wifi).
#
#   NIGHTLY_CAMERA=192.168.1.50 NIGHTLY_DIR=/data NIGHTLY_KEY=/data/key sh nightly.sh
#
# NIGHTLY_CAMERA  address (ssh as root)        NIGHTLY_NAME  name in the messages (default: camera)
# NIGHTLY_DIR     results, one file a night    NIGHTLY_KEY   ssh key; its host key goes to NIGHTLY_DIR/known_hosts
# NIGHTLY_URL     optional, an ntfy topic or a webhook: gets the text of the message, only when something changed
# NIGHTLY_MEM_KB  smallest available memory without a message (default 7168)
# Exit: 0 nothing to say, 1 something changed (printed, one line each), 2 the camera did not answer.

NAME=${NIGHTLY_NAME:-camera}; DIR=${NIGHTLY_DIR:-.}; MEM=${NIGHTLY_MEM_KB:-7168}
HERE=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$DIR" || exit 2
now="$DIR/$(date +%Y-%m-%d).txt"; prev="$DIR/last.txt"

ask() {	# stdin -> the camera's shell
	if [ -n "$NIGHTLY_SSH" ]; then $NIGHTLY_SSH; return; fi	# tests
	ssh ${NIGHTLY_KEY:+-i "$NIGHTLY_KEY"} -o BatchMode=yes -o IdentitiesOnly=yes -o ConnectTimeout=15 \
		-o StrictHostKeyChecking=accept-new -o UserKnownHostsFile="$DIR/known_hosts" "root@$NIGHTLY_CAMERA" sh
}
tell() {
	printf '%s\n' "$1"
	[ -z "$NIGHTLY_URL" ] || curl -fsS -m 20 -H "Title: $NAME" --data-binary "$1" "$NIGHTLY_URL" >/dev/null 2>&1 || echo "(message not sent)"
}
kv() { sed -n "s/^$2=//p" "$1" 2>/dev/null | tail -n 1; }
int() { case "$1" in ''|*[!0-9]*) echo 0 ;; *) echo "$1" ;; esac; }

ask > "$now.tmp" <<'CAM'
read -r v < /mnt/VERSION; echo "version=$v"
read -r u _ < /proc/uptime; echo "uptime=${u%.*}"
echo "epoch=$(date +%s)"
sed -n 's/^MemAvailable: *\([0-9]*\).*/mem=\1/p' /proc/meminfo
tr ' ' '\n' < /tmp/tc100_rtsp.counters
echo "why=$(head -n 1 /tmp/last-reboot-reason)"
echo "bad=$(dmesg | grep -cE 'Oops|BUG:|Unable to handle|WARNING:|soft lockup|blocked for more than|nobody cared|page allocation failure')"
echo "outages=$(cat /var/log/messages.0 /var/log/messages 2>/dev/null | grep -c 'net-guard: network back after')"
cat /tmp/health-facts 2>/dev/null | grep -E '^(net|outage_s|outage_at|cfg_pct)='
echo end=1
CAM
if [ "$(kv "$now.tmp" end)" != 1 ]; then rm -f "$now.tmp"; tell "$NAME: no answer to ssh"; exit 2; fi

if [ "$NIGHTLY_RECETTE" = 1 ]; then
	{ echo "cat > /tmp/recette.sh <<'RECETTE_END'"; cat "$HERE/recette.sh"; echo RECETTE_END
	  echo 'rm -rf /tmp/recette-n; sh /tmp/recette.sh --out /tmp/recette-n >/dev/null 2>&1 </dev/null; grep "^RESULT" /tmp/recette-n/results.txt; rm -rf /tmp/recette-n /tmp/recette.sh'
	} | ask | awk '$4 == "FAIL" { print "fail=" $2 "/" $3 } $4 == "PASS" { n++ } END { print "passed=" n + 0 }' >> "$now.tmp"
fi

msg=
add() { msg="$msg$1
"; }
if [ -s "$prev" ]; then
	v=$(kv "$now.tmp" version); [ "$v" = "$(kv "$prev" version)" ] || add "version $(kv "$prev" version) -> $v"
	up=$(int "$(kv "$now.tmp" uptime)"); gap=$(( $(int "$(kv "$now.tmp" epoch)") - $(int "$(kv "$prev" epoch)") ))
	restarted=0
	if [ "$up" -lt $((gap - 120)) ]; then restarted=1; add "restarted $((up / 3600)) h ago: $(kv "$now.tmp" why)"; fi
	for k in starts pic_fail cap_stall exit3 bad outages; do
		a=$(int "$(kv "$now.tmp" $k)"); b=$(int "$(kv "$prev" $k)")
		# the totals start again with the camera (its first video start is not news)
		if [ $restarted = 1 ]; then b=0; [ $k = starts ] && b=1; fi
		[ "$a" -le "$b" ] || add "$k: +$((a - b))"
	done
	c=$(int "$(kv "$now.tmp" cfg_pct)"); [ "$c" -le 85 ] || [ "$(int "$(kv "$prev" cfg_pct)")" -gt 85 ] || add "settings memory $c %"
	n=$(kv "$now.tmp" net); [ "$n" != backup ] || [ "$(kv "$prev" net)" = backup ] || add "on the fallback Wi-Fi network"
	m=$(int "$(kv "$now.tmp" mem)"); [ "$m" -ge "$MEM" ] || [ "$(int "$(kv "$prev" mem)")" -lt "$MEM" ] || add "memory available $((m / 1024)) MB"
	for f in $(sed -n 's/^fail=//p' "$now.tmp"); do grep -qx "fail=$f" "$prev" || add "new failed check $f"; done
fi
mv -f "$now.tmp" "$now"; cp "$now" "$prev"
[ -z "$msg" ] && { echo "$NAME: nothing new"; exit 0; }
tell "$NAME:
${msg%?}"
exit 1
