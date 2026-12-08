#!/bin/sh
# update.cgi: firmware update (Settings -> Update & backup -> Firmware update):
#   GET  ?cmd=status    {"ok":true,"current":…,"state":"idle|staged|installing","staged":…,"kind":"linux66","message":…}
#   POST ?cmd=upload    raw body = tc100-<version>-update.tar; unpacked as it arrives (card if present, else RAM) and checked
#   POST ?cmd=install   v3/install/update66.sh apply in the background (the camera restarts). Without an SD card there
#                       is no backup of the flash: refused (error "nobackup") until the page asks again with
#                       &nobackup=1 after the user confirmed (review 2026-11-06, owner's decision). An install card
#                       (wifitest/, not mounted for recordings) counts as a card: update66.sh mounts it for the backups
#                       only ("backup":"installcard" in the answers of upload and install, UPDATE-INSTALLCARD)
#   POST ?cmd=discard   drop the uploaded package
# POSTs need the X-CSRF-Token header.
# Without a card the upload may stop the video, recording and ONVIF services to make room in RAM (/tmp/update66.stopped):
# they come back with a restart of the camera (restart_stopped) when the upload fails or the package is refused
# ("restarting":true in the answer), after a discard, and when a staged package is not installed within
# UPDATE66_IDLE_S seconds (900; "idle_restart":N in the answer of the upload). Nothing is written to the flash then.
U=/mnt/v3/install/update66.sh
if grep -q ' /mnt/sd vfat ' /proc/mounts; then WORK=/mnt/sd/tc100-3/update; else WORK=/tmp/update66; fi
MAX_BYTES=$((12 * 1024 * 1024))
SIGST=${UPDATE66_SIGST:-/tmp/update66.sig}
IDLE_S=${UPDATE66_IDLE_S:-900}
case "$IDLE_S" in ''|*[!0-9]*) IDLE_S=900 ;; esac

printf 'Content-Type: application/json\r\nCache-Control: no-store\r\n\r\n'
js() { printf '%s' "$1" | awk '{ gsub(/[\\"]/, ""); gsub(/[\001-\037]/, " "); printf "%s", $0 }'; }
_cmd=""
_qs="&${QUERY_STRING:-}&"
case "$_qs" in *"&cmd="*) _cmd="${_qs#*&cmd=}"; _cmd="${_cmd%%&*}" ;; esac
case "$_cmd" in *[!a-z]*) _cmd="" ;; esac
if [ "${REQUEST_METHOD:-GET}" = "POST" ]; then
	_csrf_stored=""
	[ -r /tmp/csrf_token ] && read -r _csrf_stored < /tmp/csrf_token
	_csrf_stored="$(printf '%s' "$_csrf_stored" | awk '{ gsub(/[^0-9a-fA-F]/, ""); print }')"
	_csrf_hdr="$(printf '%s' "${HTTP_X_CSRF_TOKEN:-}" | awk '{ gsub(/[^0-9a-fA-F]/, ""); print }')"
	if [ -z "$_csrf_stored" ] || [ "$_csrf_hdr" != "$_csrf_stored" ]; then
		echo '{"ok":false,"error":"csrf_invalid","message":"CSRF token invalid, reload the page."}'; exit 0
	fi
fi
cur=$(js "$(cat /mnt/VERSION 2>/dev/null)")
# signature state left by "update66.sh check" (/tmp/update66.sig: "signed ID" | "unsigned WHY" | "refused WHY") as JSON
# members: "sig":"signed|unsigned|refused" and "sig_info" (key id, or the reason); nothing when the check did not run
sig_json() {
	[ -f "$SIGST" ] || return 0
	read -r _s _i < "$SIGST"
	case "$_s" in signed|unsigned|refused) printf ',"sig":"%s","sig_info":"%s"' "$_s" "$(js "$_i")" ;; esac
}
# R26 (IPCAM1, rc31): the work folder is on the card when there is one, and a package left there by an earlier session
# (an rc28 on a camera in rc31) was shown as staged and could be installed. A package is staged only when it was
# uploaded and checked since the camera started: the mark is in RAM (/tmp), gone at the next start.
STAGED_MARK=${UPDATE_STAGED_MARK:-/tmp/update66.staged}
staged_ok() { [ -f "$WORK/ok" ] && [ -f "$WORK/VERSION" ] && [ "$(cat "$STAGED_MARK" 2>/dev/null)" = "$WORK" ]; }
# ver_older A B: 0 when version A is older than B (3.0.1-rc28 < 3.0.1-rc31 < 3.0.1; a -dev suffix counts as its rc)
ver_older() {
	awk -v a="$1" -v b="$2" 'function key(v,   base, rc, n, p) {
		base = v; sub(/-.*/, "", base); n = split(base, p, ".")
		rc = 999999; if (match(v, /-rc[0-9]+/)) rc = substr(v, RSTART + 3, RLENGTH - 3) + 0
		return sprintf("%06d%06d%06d%06d", p[1], p[2], p[3], rc) }
		BEGIN { exit !(key(a) < key(b)) }'
}

# an install under way, or one that failed after touching the flash (update66.sh leaves /tmp/update66.failed): no other
# upload, discard or install until a restart (review 2026-11-12)
# a lock whose apply run is dead, or older than 30 min, is removed (scripts/update-locked.sh): a hung or killed run must not
# block every new install and every restart
stale_lock() {
	[ -e /tmp/update66.running ] && [ -f /mnt/scripts/update-locked.sh ] && ! sh /mnt/scripts/update-locked.sh && rm -rf /tmp/update66.running
	return 0
}
busy_or_failed() {
	stale_lock
	[ -e /tmp/update66.failed ] && { echo '{"ok":false,"error":"failed","message":"The last install failed half way: start the camera from the SD card (tc100test/c66.img), then Settings -> Install to flash."}'; exit 0; }
	[ -e /tmp/update66.running ] && { echo '{"ok":false,"error":"busy","message":"Already installing."}'; exit 0; }
}
# restart_stopped WHY: the services stopped for a package in RAM (/tmp/update66.stopped) come back with a restart of the
# camera, in the background (audit 2026-12-03: a refused package left the camera without video until a manual restart).
# Nothing has been written to the flash: only the package in RAM is lost. Never during an install or after one that failed
# half way (B1: no automatic restart then): the install lock is taken first (atomic mkdir, as the install command), so
# an install can no longer start either; the pid of the restarting subshell keeps the lock live for update-locked.sh.
# 0 = a restart is on its way; 1 = nothing to do or not now.
restart_stopped() {
	[ -e /tmp/update66.stopped ] || return 1
	[ -e /tmp/update66.failed ] && return 1
	mkdir /tmp/update66.running 2>/dev/null || return 1
	read -r _up _r < /proc/uptime; echo "${_up%.*}" > /tmp/update66.running/ts
	( trap '' HUP; sh /mnt/scripts/reboot-tracker.sh intent "$1" >/dev/null 2>&1; sleep 2; reboot ) </dev/null >/dev/null 2>&1 &
	echo $! > /tmp/update66.running/pid
	return 0
}
# fail_upload ERROR MESSAGE [EXTRA_JSON]: an upload that is refused after the old package was removed. The services stopped
# for it (now or by an earlier upload since the camera started) come back with a restart.
fail_upload() {
	rm -rf "$WORK"; rm -f "$STAGED_MARK" /tmp/update66.idle
	if restart_stopped "web UI update: package refused ($1), services restarted"; then
		printf '{"ok":false,"error":"%s","message":"%s The camera restarts now to bring the video back."%s,"restarting":true}\n' "$1" "$(js "$2")" "$3"
	else
		printf '{"ok":false,"error":"%s","message":"%s"%s}\n' "$1" "$(js "$2")" "$3"
	fi
	exit 0
}
# idle_watch: a staged package with the services stopped and nobody installing it: the camera restarts after IDLE_S
# seconds (the services come back, the package in RAM is dropped). Each upload writes a new token to /tmp/update66.idle;
# a watcher whose token is gone (new upload, discard) ends. While an install runs, restart_stopped does nothing and the
# watcher waits: an install that ends without restarting the camera (refused before any write) leaves the services
# stopped, so the watcher restarts it then; an install that failed half way (/tmp/update66.failed) ends the watcher.
idle_watch() {
	[ -e /tmp/update66.stopped ] || return 0
	_tok="$$.$(cut -d' ' -f1 /proc/uptime)"
	echo "$_tok" > /tmp/update66.idle
	(
		trap '' HUP
		_left=$IDLE_S
		while :; do
			_n=60; [ "$_left" -gt 0 ] && [ "$_left" -lt 60 ] && _n=$_left
			sleep "$_n"
			_left=$((_left - _n))
			[ "$(cat /tmp/update66.idle 2>/dev/null)" = "$_tok" ] || exit 0
			[ -e /tmp/update66.failed ] && exit 0
			[ "$_left" -le 0 ] || continue
			stale_lock
			restart_stopped "web UI update: package not installed within $((IDLE_S / 60)) min, services restarted" && exit 0
		done
	) </dev/null >/dev/null 2>&1 &
}

case "${REQUEST_METHOD:-GET}:$_cmd" in
GET:status|GET:)
	stale_lock
	st=idle; staged=""; msg=$(js "$(cat /tmp/update66.status 2>/dev/null)")
	if [ -e /tmp/update66.running ]; then st=installing
	elif staged_ok; then st=staged; staged=$(js "$(cat "$WORK/VERSION")"); fi
	sj=; [ "$st" = staged ] && sj=$(sig_json)
	printf '{"ok":true,"current":"%s","state":"%s","staged":"%s","kind":"linux66","message":"%s"%s}\n' "$cur" "$st" "$staged" "$msg" "$sj" ;;
POST:upload)
	# never during an install: it would delete the package being written (review 2026-11-12)
	busy_or_failed
	[ -f /tmp/flashmode ] || { echo '{"ok":false,"error":"sd_mode","message":"Running from the SD card (trial): copy the new firmware package to the card and restart."}'; exit 0; }
	n=${CONTENT_LENGTH:-0}
	case "$n" in ''|*[!0-9]*) n=0 ;; esac
	[ "$n" -gt 0 ] && [ "$n" -le $MAX_BYTES ] || { echo '{"ok":false,"error":"size","message":"Not a valid firmware update package (size)."}'; exit 0; }
	rm -rf "$WORK"; rm -f /tmp/update66.idle
	mkdir -p "$WORK" || fail_upload space "Cannot store the package."
	# Without a card the package is kept in RAM, which holds about 6 MB next to the running services: it is unpacked
	# as it arrives (no copy of the tar), and when the free memory is still short the services that need the most
	# are stopped first (the camera restarts after the install, after a discard, when the package is refused, or when
	# it is not installed within IDLE_S seconds). Without that the kernel ran out of memory and restarted the camera half
	# way through the upload.
	if [ "$WORK" = /tmp/update66 ]; then
		need=$(( n / 1024 + 3072 )); avail=$(awk '$1 == "MemAvailable:" { print $2 }' /proc/meminfo)
		if [ "${avail:-0}" -lt "$need" ]; then
			: > /tmp/update66.stopped
			for sv in recording motion-detection auto-night-detection; do	# halt: their stop writes a setting for good
				[ -x /mnt/controlscripts/$sv ] && sh /mnt/controlscripts/$sv halt >/dev/null 2>&1
			done
			for sv in rtsp-h26x mqtt-bridge onvif; do
				[ -x /mnt/controlscripts/$sv ] && sh /mnt/controlscripts/$sv stop >/dev/null 2>&1
			done
			killall tc100_rtsp tc100-onvifd 2>/dev/null; sleep 2; sync; echo 3 > /proc/sys/vm/drop_caches 2>/dev/null
			avail=$(awk '$1 == "MemAvailable:" { print $2 }' /proc/meminfo)
			[ "${avail:-0}" -ge "$need" ] || {
				head -c "$n" > /dev/null
				fail_upload memory "Not enough free memory for the package (${avail:-0} KB free, $need KB needed): put a FAT32 card in the camera and upload again."
			}
		fi
	fi
	head -c "$n" | ( cd "$WORK" && tar xf - VERSION stack.sqfs c66.img c66rd.gz MD5SUMS SHA256SUMS SHA256SUMS.sig 2>/dev/null )
	t=0; for f in VERSION stack.sqfs c66.img c66rd.gz MD5SUMS; do [ -f "$WORK/$f" ] && t=$((t + $(wc -c < "$WORK/$f"))); done
	[ "$t" -gt 0 ] || fail_upload upload "Upload incomplete or not a valid firmware update package."
	rm -f "$SIGST"
	r=$(sh $U check "$WORK" 2>&1)
	[ "$r" = ok ] || fail_upload invalid "$r" "$(sig_json)"
	: > "$WORK/ok"; printf '%s' "$WORK" > "$STAGED_MARK"
	# services stopped (now or by an earlier upload): the camera restarts by itself if the package is not installed in time
	ij=; [ -e /tmp/update66.stopped ] && { idle_watch; ij=",\"idle_restart\":$IDLE_S"; }
	# where the install will save the flash first: "card" (/mnt/sd), "installcard" (UPDATE-INSTALLCARD: a boot / install
	# card, not mounted for recordings, mounted by update66.sh for the backups only; probed read-only here) or "none"
	bk=none
	if grep -q ' /mnt/sd vfat ' /proc/mounts; then bk=card
	elif [ "$(sh $U cardprobe 2>/dev/null)" = installcard ]; then bk=installcard; fi
	printf '{"ok":true,"kind":"linux66","version":"%s","current":"%s"%s%s,"backup":"%s"}\n' "$(js "$(cat "$WORK/VERSION")")" "$cur" "$(sig_json)" "$ij" "$bk" ;;
POST:install)
	staged_ok || { echo '{"ok":false,"error":"state","message":"Upload a package first."}'; exit 0; }
	new=$(js "$(cat "$WORK/VERSION")")
	case "$_qs" in *"&older=1&"*) ;; *)
		if [ -n "$cur" ] && ver_older "$new" "$cur"; then
			printf '{"ok":false,"error":"older","message":"This package is older than the firmware installed now (%s is older than %s). Install it anyway? Settings stay as they are; a setting the older version does not know is ignored by it."}\n' "$new" "$cur"; exit 0
		fi ;;
	esac
	busy_or_failed
	_nb=0; case "$_qs" in *"&nobackup=1&"*) _nb=1 ;; esac
	# UPDATE-INSTALLCARD: an install card (wifitest/ at its root, not mounted for recordings) takes the backups when it
	# mounts read-write (update66.sh cardprobe rw: mounted, tc100-3/backup created, unmounted); otherwise the confirmation
	_bk=; grep -q ' /mnt/sd vfat ' /proc/mounts && _bk=card
	[ -z "$_bk" ] && [ "$(sh $U cardprobe rw 2>/dev/null)" = installcard ] && _bk=installcard
	if [ -z "$_bk" ] && [ "$_nb" != 1 ]; then
		echo '{"ok":false,"error":"nobackup","message":"No SD card: the firmware now in the flash cannot be saved before it is overwritten, so the only way back is the 3.0 SD card. Install without a backup? (Or cancel, put a FAT32 card in the camera and install again.)"}'; exit 0
	fi
	# atomic lock: mkdir fails for the second of two simultaneous POSTs (a test-then-create let both start an apply run).
	# It is a directory, so every "[ -e /tmp/update66.running ]" reader keeps working; the run removes it when it ends (a stale one is cleaned by stale_lock).
	mkdir /tmp/update66.running 2>/dev/null && read -r _up _r < /proc/uptime && echo "${_up%.*}" > /tmp/update66.running/ts ||
	{ echo '{"ok":false,"error":"busy","message":"Already installing."}'; exit 0; }
	( trap '' HUP; UPDATE66_NOBACKUP=$_nb sh $U apply "$WORK"; rm -rf /tmp/update66.running ) </dev/null >/dev/null 2>&1 &
	echo $! > /tmp/update66.running/pid		# the subshell lives as long as the apply run
	printf '{"ok":true,"started":"install","backup":"%s"}\n' "${_bk:-none}" ;;
POST:discard)
	# never during an install: it would delete the package being written, and the restart below would cut a flash erase
	busy_or_failed
	rm -rf "$WORK"; rm -f "$STAGED_MARK" /tmp/update66.idle
	# services stopped to make room for the package: back to normal with a restart
	if restart_stopped "web UI update discarded, services restarted"; then echo '{"ok":true,"restarting":true}'; else echo '{"ok":true}'; fi ;;
POST:rollback)
	echo '{"ok":false,"error":"unsupported","message":"No rollback on 3.0: install the previous package."}' ;;
*)
	echo '{"ok":false,"error":"unknown_command"}' ;;
esac
