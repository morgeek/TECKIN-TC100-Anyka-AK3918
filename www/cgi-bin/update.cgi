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
#   POST ?cmd=check     scripts/update-check.sh --force, then the answer of status
#   POST ?cmd=fetch     one-click update (roadmap 3.5.0 R3, docs/linux-port/upgrade-3.5/r3-clips-failover-ota.md (c)): downloads
#                       the tc100-<version>-update.tar of the latest GitHub release, in the background, into the SAME tail as
#                       upload (unpacked as it arrives, room made in RAM, size cap, update66.sh check); never installs
#   GET  ?cmd=fetchstatus  {"ok":true,"state":"idle|running|done","phase":…,"kb":…,"total_kb":…,"result":<answer of upload>}
# POSTs need the X-CSRF-Token header.
# fetch (owner's decisions of 2026-12-07): the URL comes only from /tmp/update_status.json (never from the browser) and must
# be exactly OTA_PREFIX<tag>/tc100-<version>-update.tar of the repository fixed below; refused when UPDATE_REQUIRE_SIG is
# not 1 or no public key is installed (update66.sh sigpolicy: a download is never accepted unsigned, the manual upload
# stays as it is), when the release is not newer, when the clock is before the build of this firmware (certificates);
# the staged package must be "signed" by a key of this camera and carry the VERSION of the tag.
# Without a card the upload may stop the video, recording and ONVIF services to make room in RAM (/tmp/update66.stopped):
# they come back with a restart of the camera (restart_stopped) when the upload fails or the package is refused
# ("restarting":true in the answer), after a discard, and when a staged package is not installed within
# UPDATE66_IDLE_S seconds (900; "idle_restart":N in the answer of the upload). Nothing is written to the flash then.
U=/mnt/v3/install/update66.sh
if grep -q ' /mnt/sd vfat ' /proc/mounts; then WORK=/mnt/sd/tc100-3/update; else WORK=/tmp/update66; fi
MAX_BYTES=$((12 * 1024 * 1024))
# the only source of a one-click update (scripts/update-check.sh has the same constant: keep the two in step)
OTA_PREFIX="https://github.com/morgeek/TECKIN-TC100-Anyka-AK3918/releases/download/"
CURL=/mnt/bin/curl
FLOCK=/tmp/update66.fetching	# directory while a download runs: pid, phase, total, rc, err
FRES=/tmp/update66.fetch	# the answer of the last download (the same JSON as upload's)
OTA_TAG=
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
# ver_older A B: 0 when version A is older than B (3.0.1-rc28 < 3.0.1-rc31 < 3.0.1; -devN is a pre-release before the
# rcs: 3.5.0-dev3 < 3.5.0-rc1 < 3.5.0)
ver_older() {
	awk -v a="$1" -v b="$2" 'function key(v,   base, rc, n, p) {
		base = v; sub(/-.*/, "", base); n = split(base, p, ".")
		rc = 999999; if (match(v, /-rc[0-9]+/)) rc = 500000 + substr(v, RSTART + 3, RLENGTH - 3)
		else if (match(v, /-dev[0-9]*/)) rc = substr(v, RSTART + 4, RLENGTH - 4) + 0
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
	fetch_alive && { echo '{"ok":false,"error":"fetching","message":"A firmware upload, download or discard is under way."}'; exit 0; }
	return 0
}
# fetch_alive: 0 while a download runs. A lock whose worker is dead (killed, out of memory) is reaped: the partial package
# is dropped, the services stopped for it come back with a restart, and the result says "interrupted"
# A live pid is trusted for FLOCK_MAX_S (30 min, the age update-locked.sh gives the install lock; a download is cut at 15 min by
# curl): a lock older than that is taken over and its worker stopped (a hung one must not block every later update).
FLOCK_MAX_S=${UPDATE66_FLOCK_MAX_S:-1800}
case "$FLOCK_MAX_S" in ''|*[!0-9]*) FLOCK_MAX_S=1800 ;; esac
fetch_alive() {
	[ -d "$FLOCK" ] || return 1
	_p=$(cat "$FLOCK/pid" 2>/dev/null)
	if [ -n "$_p" ]; then
		kill -0 "$_p" 2>/dev/null || _p=
		if [ -n "$_p" ]; then
			_t0=; read -r _t0 2>/dev/null < "$FLOCK/ts"; read -r _up _r < /proc/uptime
			case "$_t0" in ''|*[!0-9]*) return 0 ;; esac
			[ $(( ${_up%.*} - _t0 )) -le "$FLOCK_MAX_S" ] && return 0
			kill "$_p" 2>/dev/null	# older than the limit: stopped and taken over
		fi
	else [ $(( $(date +%s) - $(stat -c %Y "$FLOCK" 2>/dev/null || echo 0) )) -lt 30 ] && return 0; fi	# just started
	rm -rf "$FLOCK" "$WORK"; rm -f "$STAGED_MARK" /tmp/update66.idle
	_rs=; restart_stopped "web UI update: download interrupted, services restarted" && _rs=',"restarting":true'
	printf '{"ok":false,"error":"interrupted","message":"The download stopped before the end. Nothing was written to the flash."%s}\n' "$_rs" > "$FRES"
	return 1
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

# make_room BYTES: without a card the package is kept in RAM, which holds about 6 MB next to the running services: it is
# unpacked as it arrives (no copy of the tar), and when the free memory is still short the services that need the most
# are stopped first (the camera restarts after the install, after a discard, when the package is refused, or when it is
# not installed within IDLE_S seconds). Without that the kernel ran out of memory and restarted the camera half way
# through the upload. 1 = still not enough (MR_AVAIL, MR_NEED in KB); shared by upload and fetch.
make_room() {
	[ "$WORK" = /tmp/update66 ] || return 0
	MR_NEED=$(( $1 / 1024 + 3072 )); MR_AVAIL=$(awk '$1 == "MemAvailable:" { print $2 }' /proc/meminfo)
	[ "${MR_AVAIL:-0}" -lt "$MR_NEED" ] || return 0
	: > /tmp/update66.stopped
	for sv in recording motion-detection auto-night-detection; do	# halt: their stop writes a setting for good
		[ -x /mnt/controlscripts/$sv ] && sh /mnt/controlscripts/$sv halt >/dev/null 2>&1
	done
	for sv in rtsp-h26x mqtt-bridge onvif; do
		[ -x /mnt/controlscripts/$sv ] && sh /mnt/controlscripts/$sv stop >/dev/null 2>&1
	done
	killall tc100_rtsp tc100-onvifd 2>/dev/null; sleep 2; sync; echo 3 > /proc/sys/vm/drop_caches 2>/dev/null
	MR_AVAIL=$(awk '$1 == "MemAvailable:" { print $2 }' /proc/meminfo); MR_AVAIL=${MR_AVAIL:-0}
	[ "$MR_AVAIL" -ge "$MR_NEED" ]
}
# stage_tail ERROR MESSAGE: the end of upload and fetch, once the tar went into $WORK: something unpacked (else ERROR
# MESSAGE), update66.sh check (signature -> SHA256SUMS -> md5 -> sizes -> images; it writes nothing), then staged. A
# download (OTA_TAG set) must also be signed by a key of this camera and carry the version of its release tag.
# TAR-HARDEN: the package is a stream (no seek, no second copy in RAM): it is unpacked into the private empty $WORK
# (mode 700, made by the caller) and, BEFORE anything reads a file (stage_tail, the signature check), every entry is
# checked: only the expected names, each a regular file (no symlink, no hardlink: link count 1). Anything else is
# deleted and the package refused (PKG_BAD=1; stage_tail then answers "invalid").
PKG_BAD=
# unpack_pkg is the LAST stage of a pipeline (a subshell): it only extracts; pkg_check runs in the CGI itself afterwards.
unpack_pkg() {
	( cd "$WORK" && tar xf - VERSION stack.sqfs c66.img c66rd.gz MD5SUMS SHA256SUMS SHA256SUMS.sig 2>/dev/null )
}
pkg_check() {
	PKG_BAD=
	for _e in "$WORK"/* "$WORK"/.[!.]* "$WORK"/..?*; do
		[ -e "$_e" ] || [ -L "$_e" ] || continue
		case "${_e##*/}" in VERSION|stack.sqfs|c66.img|c66rd.gz|MD5SUMS|SHA256SUMS|SHA256SUMS.sig) ;; *) PKG_BAD=1; rm -rf "$_e"; continue ;; esac
		if [ -L "$_e" ] || [ ! -f "$_e" ] || [ "$(stat -c %h "$_e" 2>/dev/null)" != 1 ]; then PKG_BAD=1; rm -rf "$_e"; fi
	done
	[ -z "$PKG_BAD" ] || rm -rf "$WORK"/* "$WORK"/.[!.]* "$WORK"/..?* 2>/dev/null
	return 0
}
stage_tail() {
	[ -z "$PKG_BAD" ] || fail_upload invalid "Not a valid firmware update package (unexpected member, link or special file): refused."
	t=0; for f in VERSION stack.sqfs c66.img c66rd.gz MD5SUMS; do [ -f "$WORK/$f" ] && t=$((t + $(wc -c < "$WORK/$f"))); done
	[ "$t" -gt 0 ] || fail_upload "$1" "$2"
	rm -f "$SIGST"
	r=$(sh $U check "$WORK" 2>&1)
	[ "$r" = ok ] || fail_upload invalid "$r" "$(sig_json)"
	if [ -n "$OTA_TAG" ]; then
		_s=; [ -f "$SIGST" ] && read -r _s _i < "$SIGST"
		[ "$_s" = signed ] || fail_upload unsigned "The downloaded package is not signed by a key of this camera: refused." "$(sig_json)"
		[ "$(awk '{ gsub(/[ \r]/, ""); print; exit }' "$WORK/VERSION")" = "${OTA_TAG#v}" ] ||
			fail_upload mismatch "The downloaded package does not carry the version of its release ($(js "$OTA_TAG")): refused."
	fi
	: > "$WORK/ok"; printf '%s' "$WORK" > "$STAGED_MARK"
	# services stopped (now or by an earlier upload): the camera restarts by itself if the package is not installed in time
	ij=; [ -e /tmp/update66.stopped ] && { idle_watch; ij=",\"idle_restart\":$IDLE_S"; }
	# where the install will save the flash first: "card" (/mnt/sd), "installcard" (UPDATE-INSTALLCARD: a boot / install
	# card, not mounted for recordings, mounted by update66.sh for the backups only; probed read-only here) or "none"
	bk=none
	if grep -q ' /mnt/sd vfat ' /proc/mounts; then bk=card
	elif [ "$(sh $U cardprobe 2>/dev/null)" = installcard ]; then bk=installcard; fi
	printf '{"ok":true,"kind":"linux66","version":"%s","current":"%s"%s%s,"backup":"%s"}\n' "$(js "$(cat "$WORK/VERSION")")" "$cur" "$(sig_json)" "$ij" "$bk"
}

# f7_layout: 0 when the kernel MTD table exposes symmetric stack_a and stack_b slots
f7_mtd() { for _d in "${MTD_SYS:-/sys/class/mtd}"/mtd[0-9]*; do case "$_d" in *ro) continue ;; esac; [ -r "$_d/name" ] && [ "$(cat "$_d/name" 2>/dev/null)" = "$1" ] && { echo "${_d##*/}"; return 0; }; done; return 1; }
f7_has() { f7_mtd "$1" >/dev/null 2>&1; }
f7_layout() { f7_has stack_a && f7_has stack_b; }

# upst KEY: a member of the one-line /tmp/update_status.json of update-check.sh (string or number), or nothing
upst() {
	[ -r /tmp/update_status.json ] || return 0
	read -r _l < /tmp/update_status.json
	case "$_l" in *"\"$1\":"*) ;; *) return 0 ;; esac
	_v="${_l#*\"$1\":}"; _v="${_v#\"}"; _v="${_v%%[\",\}]*}"
	case "$_v" in *[!0-9A-Za-z._/:-]*) return 0 ;; esac
	printf '%s' "$_v"
}
# ota_check: may the one-click update run now? 0 = yes (OTA_TAG, OTA_URL, OTA_SIZE set); else OTA_ERR and OTA_MSG
ota_check() {
	OTA_ERR=; OTA_MSG=; OTA_TAG=; OTA_URL=; OTA_SIZE=0
	[ -f /tmp/flashmode ] || { OTA_ERR=sd_mode; OTA_MSG="Running from the SD card (trial): copy the new firmware package to the card and restart."; return 1; }
	set -- $(sh $U sigpolicy 2>/dev/null)
	[ "$1" = 1 ] || { OTA_ERR=nosig; OTA_MSG="One-click update needs signed packages: turn on Require Ed25519 signature for firmware updates below (UPDATE_REQUIRE_SIG=1), or upload the package by hand."; return 1; }
	case "$2" in ''|0|*[!0-9]*) OTA_ERR=nokey; OTA_MSG="One-click update needs a public signing key on the camera (update-keys): upload the package by hand."; return 1 ;; esac
	_t=$(upst latest_version)
	# a tag goes into the URL: letters, digits, dot, dash, underscore; never "/" or ".." (a planted status file)
	case "$_t" in *[!0-9A-Za-z._-]*|*..*) OTA_ERR=url; OTA_MSG="The download address is not the one of the firmware's own GitHub releases: refused."; return 1 ;; esac
	[ -n "$_t" ] || { OTA_ERR=nocheck; OTA_MSG="Check for an update first (GitHub could not be reached)."; return 1; }
	{ [ -n "$cur" ] && ver_older "$cur" "${_t#v}"; } || { OTA_ERR=noupdate; OTA_MSG="No newer firmware on GitHub: this camera has the latest release."; return 1; }
	_u=$(upst asset_url); _z=$(upst asset_size)
	# Since R4c update-check.sh writes no asset_url (and latest = current) when the signed asset is missing, so this is
	# normally unreachable; kept as a guard: a status file of another format or a planted one must not fall through.
	[ -n "$_u" ] || { OTA_ERR=noasset; OTA_MSG="The latest release has no web update package (tc100-<version>-update.tar): update by hand."; return 1; }
	# the exact asset of the fixed repository, matching F7 A/B vs F6 flash layout (a stale or planted status file cannot redirect)
	_pkg_sfx="-update.tar"
	f7_layout && _pkg_sfx="-f7-update.tar"
	[ "$_u" = "$OTA_PREFIX$_t/tc100-${_t#v}$_pkg_sfx" ] || { OTA_ERR=url; OTA_MSG="The download address is not the one of the firmware's own GitHub releases: refused."; return 1; }
	case "$_z" in ''|*[!0-9]*) _z=0 ;; esac
	[ "$_z" -gt 0 ] && [ "$_z" -le $MAX_BYTES ] || { OTA_ERR=size; OTA_MSG="Not a valid firmware update package (size)."; return 1; }
	# certificates are checked against the clock: before the build of this firmware it is surely wrong
	[ "$(date +%s)" -ge "$(stat -c %Y /mnt/VERSION 2>/dev/null || echo 0)" ] || { OTA_ERR=clock; OTA_MSG="The camera's clock is not set: set the time first (Settings -> Time), then try again."; return 1; }
	OTA_TAG=$_t; OTA_URL=$_u; OTA_SIZE=$_z
}
# fetch_run: the background download. Its stdout is the answer (as upload's), kept in $FRES for fetchstatus
fetch_run() {
	# the lock order (fetch: FLOCK then running; install: running then FLOCK) makes this impossible; checked anyway
	[ -e /tmp/update66.running ] && { echo '{"ok":false,"error":"busy","message":"Already installing."}'; exit 0; }
	rm -rf "$WORK"; rm -f /tmp/update66.idle "$STAGED_MARK"
	mkdir -p -m 700 "$WORK" || fail_upload space "Cannot store the package."
	echo room > "$FLOCK/phase"
	make_room "$OTA_SIZE" || fail_upload memory "Not enough free memory for the package ($MR_AVAIL KB free, $MR_NEED KB needed): put a FAT32 card in the camera and try again."
	echo download > "$FLOCK/phase"
	# streamed into the unpack, never a second copy; no pipefail in ash: the exit code of the client goes to a file.
	# -L follows GitHub's redirect to its CDN (new TLS session, host name checked for that host); head -c caps the size
	{ "$CURL" -s -S -f -L --max-redirs 5 --connect-timeout 15 --max-time 900 -H "User-Agent: TC100-Updater" \
		${CURL_CA_BUNDLE:+--cacert "$CURL_CA_BUNDLE"} -o - "$OTA_URL" 2> "$FLOCK/err"; echo $? > "$FLOCK/rc"; } |
		head -c $MAX_BYTES | unpack_pkg
	pkg_check
	rc=$(cat "$FLOCK/rc" 2>/dev/null)
	_d=",\"detail\":\"$(js "$(head -c 200 "$FLOCK/err" 2>/dev/null)")\""	# the client's own error text (-S)
	case "$rc" in
	0) ;;
	6|7) fail_upload network "The camera could not reach GitHub (internet connection or name server). Nothing was written to the flash." "$_d" ;;
	35|51|58|60|77) fail_upload tls "The certificate of github.com was not accepted (check the camera's clock): update by hand or with the SD card. Nothing was written to the flash." "$_d" ;;
	22) fail_upload http "GitHub refused the download (the release file may have been removed). Nothing was written to the flash." "$_d" ;;
	28) fail_upload timeout "The download took too long (slow connection). Nothing was written to the flash." "$_d" ;;
	*) fail_upload download "The download stopped before the end or the file is not a firmware update package. Nothing was written to the flash." "$_d" ;;
	esac
	echo check > "$FLOCK/phase"
	stage_tail download "The download stopped before the end or the file is not a firmware update package. Nothing was written to the flash."
}
# status_json: the answer of status (and of check): state of the staged package, and what the latest release offers
status_json() {
	stale_lock
	st=idle; staged=""; msg=$(js "$(cat /tmp/update66.status 2>/dev/null)")
	if [ -e /tmp/update66.running ]; then st=installing
	elif staged_ok; then st=staged; staged=$(js "$(cat "$WORK/VERSION")"); fi
	sj=; [ "$st" = staged ] && sj=$(sig_json)
	oj=
	if [ "$st" != installing ]; then
		ota_check; _t=$(upst latest_version); _z=$(upst asset_size); _r=$(upst release_url)
		oj=",\"latest\":\"$_t\",\"ota\":\"${OTA_ERR:-ok}\",\"ota_message\":\"$(js "$OTA_MSG")\""
		case "$_z" in ''|*[!0-9]*) ;; *) oj="$oj,\"asset_size\":$_z" ;; esac
		case "$_r" in https://github.com/morgeek/TECKIN-TC100-Anyka-AK3918/releases/*) oj="$oj,\"release_url\":\"$_r\"" ;; esac
		fetch_alive && oj="$oj,\"fetching\":true"
	fi
	lj=
	if f7_layout; then
		_ab_s=; [ -r "${AB_ACTIVE_FILE:-/tmp/ab-slot}" ] && read -r _ab_s < "${AB_ACTIVE_FILE:-/tmp/ab-slot}"
		case "$_ab_s" in a|b) ;; *) _ab_s=a ;; esac
		_ab_ok=true
		_ab_cmd="${AB_SLOT_CMD:-/usr/sbin/ab-slot}"
		[ -x "$_ab_cmd" ] || _ab_cmd=/mnt/v3/linux66-sd/ab-slot.sh
		if [ -r "$_ab_cmd" ]; then
			_ab_st=$(sh "$_ab_cmd" read-state 2>/dev/null)
			case "$_ab_st" in *" 0") _ab_ok=false ;; *" 0 "*) _ab_ok=false ;; esac
		fi
		lj=",\"flash_layout\":\"f7\",\"ab_slot\":\"$_ab_s\",\"ab_confirmed\":$_ab_ok,\"cfg_cap_kb\":64"
	else
		lj=",\"flash_layout\":\"f6\",\"cfg_cap_kb\":32"
	fi
	printf '{"ok":true,"current":"%s","state":"%s","staged":"%s","kind":"linux66","message":"%s"%s%s%s%s}\n' "$cur" "$st" "$staged" "$msg" "$sj" "$oj" "$lj" "$1"
}

# take_flock: the package folder belongs to one request at a time. upload, discard and fetch take the lock FLOCK (atomic
# mkdir, then the pid of this CGI, or later of the download worker), then look for an install; install takes its own lock
# (/tmp/update66.running), then looks for FLOCK. Whichever comes second sees the other: an install never starts while a
# package is being written, and nothing writes the folder an install reads (review of c903a4cf). Released on exit,
# except by fetch, whose worker keeps it.
# The pid file is replaced atomically (flock_pid): a reader sees the whole old or the whole new pid, never an empty file.
# FLOCK_PID_TMP: the temporary name of the writer; the CGI and its worker both write the pid file, so each has its own
# (one shared pid.new let the second writer find it moved away: the worker then stopped as if the lock were reaped)
flock_pid() { _ft="$FLOCK/pid.new${2:+.$2}"; echo "$1" > "$_ft" 2>/dev/null && mv -f "$_ft" "$FLOCK/pid" 2>/dev/null; }
take_flock() {
	mkdir "$FLOCK" 2>/dev/null || { echo '{"ok":false,"error":"fetching","message":"A firmware upload, download or discard is under way."}'; exit 0; }
	read -r _up _r < /proc/uptime; echo "${_up%.*}" > "$FLOCK/ts"
	flock_pid $$
	[ "$1" = keep ] || trap 'rm -rf "$FLOCK"' EXIT
	if [ -e /tmp/update66.running ] || [ -e /tmp/update66.failed ]; then
		rm -rf "$FLOCK"; trap - EXIT
		busy_or_failed
		echo '{"ok":false,"error":"busy","message":"Already installing."}'; exit 0
	fi
}

case "${REQUEST_METHOD:-GET}:$_cmd" in
GET:status|GET:)
	status_json ;;
GET:fetchstatus)
	if fetch_alive; then
		_ph=$(cat "$FLOCK/phase" 2>/dev/null); case "$_ph" in room|download|check) ;; *) _ph=start ;; esac
		_tot=$(cat "$FLOCK/total" 2>/dev/null); case "$_tot" in ''|*[!0-9]*) _tot=0 ;; esac
		_kb=$(du -sk "$WORK" 2>/dev/null | awk '{ print $1 + 0; exit }')
		printf '{"ok":true,"state":"running","phase":"%s","kb":%s,"total_kb":%s,"version":"%s"}\n' "$_ph" "${_kb:-0}" "$((_tot / 1024))" "$(js "$(cat "$FLOCK/tag" 2>/dev/null)")"
	elif [ -s "$FRES" ] && _res=$(head -n 1 "$FRES") && case "$_res" in '{"ok":'*'}') true ;; *) false ;; esac; then
		printf '{"ok":true,"state":"done","result":%s}\n' "$_res"
	else
		echo '{"ok":true,"state":"idle"}'
	fi ;;
POST:check)
	_ce=; sh /mnt/scripts/update-check.sh --force >/dev/null 2>&1 || _ce=',"check_error":"GitHub could not be reached (internet connection, clock or certificate)."'
	status_json "$_ce" ;;
POST:fetch)
	busy_or_failed
	take_flock keep
	# the answer of the daily check may be a day old: asked again when older than 10 min
	_age=$(( $(date +%s) - $(stat -c %Y /tmp/update_status.json 2>/dev/null || echo 0) ))
	[ "$_age" -lt 600 ] || sh /mnt/scripts/update-check.sh --force >/dev/null 2>&1
	ota_check || { rm -rf "$FLOCK"; printf '{"ok":false,"error":"%s","message":"%s"}\n' "$OTA_ERR" "$(js "$OTA_MSG")"; exit 0; }
	rm -f "$FRES"; echo "$OTA_SIZE" > "$FLOCK/total"; printf '%s' "$OTA_TAG" > "$FLOCK/tag"; echo start > "$FLOCK/phase"
	# the inner subshell is the worker: fail_upload ends it with "exit", the outer one still keeps the answer and drops the lock
	# The worker writes its own pid into the lock first thing (/proc/self/stat read by the subshell itself): a CGI killed
	# between the fork and the line below left its dead pid in the lock, and fetch_alive could reap it under a live
	# worker. A worker that finds the lock already reaped (flock_pid fails) stops before touching anything.
	( trap '' HUP; read -r _wp _ < /proc/self/stat; flock_pid "$_wp" w || exit 0
	  ( fetch_run ) > "$FRES.new" 2>/dev/null; mv -f "$FRES.new" "$FRES"; rm -rf "$FLOCK" ) </dev/null >/dev/null 2>&1 &
	flock_pid $!		# same pid, normally already there: the CGI keeps it for a worker slow to start
	printf '{"ok":true,"started":"fetch","version":"%s","size":%s}\n' "$(js "$OTA_TAG")" "$OTA_SIZE" ;;
POST:upload)
	# never during an install: it would delete the package being written (review 2026-11-12)
	busy_or_failed
	[ -f /tmp/flashmode ] || { echo '{"ok":false,"error":"sd_mode","message":"Running from the SD card (trial): copy the new firmware package to the card and restart."}'; exit 0; }
	n=${CONTENT_LENGTH:-0}
	case "$n" in ''|*[!0-9]*) n=0 ;; esac
	[ "$n" -gt 0 ] && [ "$n" -le $MAX_BYTES ] || { echo '{"ok":false,"error":"size","message":"Not a valid firmware update package (size)."}'; exit 0; }
	take_flock
	rm -rf "$WORK"; rm -f /tmp/update66.idle "$FRES"
	mkdir -p -m 700 "$WORK" || fail_upload space "Cannot store the package."
	# without a card: room made in RAM, services stopped if needed (make_room)
	make_room "$n" || {
		head -c "$n" > /dev/null
		fail_upload memory "Not enough free memory for the package ($MR_AVAIL KB free, $MR_NEED KB needed): put a FAT32 card in the camera and upload again."
	}
	head -c "$n" | unpack_pkg
	pkg_check
	stage_tail upload "Upload incomplete or not a valid firmware update package." ;;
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
	mkdir /tmp/update66.running 2>/dev/null || { echo '{"ok":false,"error":"busy","message":"Already installing."}'; exit 0; }
	# then the package lock (take_flock): an upload, discard or download that holds it is writing the folder
	[ -d "$FLOCK" ] && { rm -rf /tmp/update66.running; echo '{"ok":false,"error":"fetching","message":"A firmware upload, download or discard is under way."}'; exit 0; }
	read -r _up _r < /proc/uptime; echo "${_up%.*}" > /tmp/update66.running/ts
	( trap '' HUP; UPDATE66_NOBACKUP=$_nb sh $U apply "$WORK"; rm -rf /tmp/update66.running ) </dev/null >/dev/null 2>&1 &
	echo $! > /tmp/update66.running/pid		# the subshell lives as long as the apply run
	printf '{"ok":true,"started":"install","backup":"%s"}\n' "${_bk:-none}" ;;
POST:discard)
	# never during an install: it would delete the package being written, and the restart below would cut a flash erase
	busy_or_failed
	take_flock
	rm -rf "$WORK"; rm -f "$STAGED_MARK" /tmp/update66.idle "$FRES"
	# services stopped to make room for the package: back to normal with a restart
	if restart_stopped "web UI update discarded, services restarted"; then echo '{"ok":true,"restarting":true}'; else echo '{"ok":true}'; fi ;;
POST:rollback)
	busy_or_failed
	if ! f7_layout; then
		echo '{"ok":false,"error":"unsupported","message":"No rollback on 3.0: install the previous package."}'
		exit 0
	fi
	_ab_cmd="${AB_SLOT_CMD:-/usr/sbin/ab-slot}"
	[ -x "$_ab_cmd" ] || _ab_cmd=/mnt/v3/linux66-sd/ab-slot.sh
	[ -r "$_ab_cmd" ] || { echo '{"ok":false,"error":"missing_helper","message":"ab-slot helper not found."}'; exit 0; }
	_cur=; [ -r "${AB_ACTIVE_FILE:-/tmp/ab-slot}" ] && read -r _cur < "${AB_ACTIVE_FILE:-/tmp/ab-slot}"
	case "$_cur" in a|b) ;; *) _cur=$(AB_SYS="${MTD_SYS:-/sys/class/mtd}" sh "$_ab_cmd" active 2>/dev/null) ;; esac
	case "$_cur" in a) _oth=b ;; b) _oth=a ;; *) echo '{"ok":false,"error":"bad_slot","message":"Cannot determine active A/B slot."}'; exit 0 ;; esac
	_omtd=$(f7_mtd "stack_$_oth")
	_odev="${AB_DEV_DIR:-/dev}/$_omtd"
	[ -r "$_odev" ] || { echo '{"ok":false,"error":"missing_dev","message":"Inactive slot device is not readable."}'; exit 0; }
	_magic=$(dd if="$_odev" bs=4 count=1 2>/dev/null)
	[ "$_magic" = "hsqs" ] || { printf '{"ok":false,"error":"invalid_slot","message":"Inactive slot %s does not contain a valid SquashFS image."}\n' "$_oth"; exit 0; }
	AB_SYS="${MTD_SYS:-/sys/class/mtd}" sh "$_ab_cmd" set-pending "$_oth" 2 "${AB_STATE:-/mnt/config/ab-slot.state}" \
		|| { echo '{"ok":false,"error":"state_write","message":"Could not update A/B boot state."}'; exit 0; }
	if [ "${AB_NO_REBOOT:-0}" != 1 ]; then
		( trap '' HUP; sleep 2; ${AB_REBOOT_CMD:-reboot} ) </dev/null >/dev/null 2>&1 &
	fi
	printf '{"ok":true,"slot":"%s","rebooting":true}\n' "$_oth" ;;
*)
	echo '{"ok":false,"error":"unknown_command"}' ;;
esac
