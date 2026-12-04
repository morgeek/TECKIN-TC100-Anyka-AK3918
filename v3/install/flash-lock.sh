#!/bin/sh
# flash-lock.sh: the flash-write lock of the SD install (install66.sh) and of the restore to stock (restore-stock.sh),
# sourced by both (audit 2026-12-03 AU-06).
#
# It is the lock of the web update: the directory /tmp/update66.running with <lock>/pid (the pid of the run) and
# <lock>/ts (the uptime in seconds), so that every place that already honours it refuses while the run lives: the web
# restart and shutdown (scripts/action.d/system.sh), the reset button (scripts/button-watch.sh), the scheduled-reboot
# cron line (www/cgi-bin/action.cgi) and a second flash write (update.cgi, another install or restore). Like the web
# update's, it counts only while its pid lives and for UPDATE_LOCK_MAX_S (1800 s) after its last step
# (scripts/update-locked.sh); the ts is renewed before each partition (flash_lock_touch). /tmp is in RAM: a lock never
# survives a restart. The status of the web page (flashinstall.cgi, wizard.cgi) stays /tmp/install66.running.
# Test hooks: UPDATE_LOCK (the lock path), FLASH_LOCK_SH (update-locked.sh), UPDATE_LOCK_UPTIME (/proc/uptime).
FLASH_LOCK=${UPDATE_LOCK:-/tmp/update66.running}
FLASH_LOCK_HELD=

flash_lock_ours() { _fl_p=; read -r _fl_p < "$FLASH_LOCK/pid" 2>/dev/null; [ "$_fl_p" = "$$" ]; }
flash_lock_ts() { _fl_u=; read -r _fl_u _fl_r < "${UPDATE_LOCK_UPTIME:-/proc/uptime}" 2>/dev/null; echo "${_fl_u%.*}" > "$FLASH_LOCK/ts" 2>/dev/null; }

# flash_lock_take: 0 = the lock is ours; 1 = a live flash write (web update, SD install, restore) holds it: write nothing.
# mkdir is atomic: of two runs started together only one gets it. A stale lock (its run is dead, or no step for
# UPDATE_LOCK_MAX_S) is taken over, as update.cgi's stale_lock does; without update-locked.sh a lock always counts.
flash_lock_take() {
	if ! mkdir "$FLASH_LOCK" 2>/dev/null; then
		_fl_sh=${FLASH_LOCK_SH:-/mnt/scripts/update-locked.sh}
		[ -f "$_fl_sh" ] && ! UPDATE_LOCK="$FLASH_LOCK" sh "$_fl_sh" || return 1
		rm -rf "$FLASH_LOCK"
		mkdir "$FLASH_LOCK" 2>/dev/null || return 1
	fi
	echo $$ > "$FLASH_LOCK/pid"
	flash_lock_ts
	FLASH_LOCK_HELD=1
	return 0
}

# flash_lock_touch: a new ts before each partition, so that a long run stays live and a hung one turns stale
flash_lock_touch() { [ -n "$FLASH_LOCK_HELD" ] && flash_lock_ours && flash_lock_ts; return 0; }

# flash_lock_release: from the EXIT trap of the caller, on every way out. Only a lock that is still ours is removed
# (one taken over as stale by another run stays theirs).
flash_lock_release() {
	[ -n "$FLASH_LOCK_HELD" ] || return 0
	flash_lock_ours && rm -rf "$FLASH_LOCK"
	FLASH_LOCK_HELD=
	return 0
}
