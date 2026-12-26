#!/bin/sh
# reboot-tracker.sh — record why the camera restarted.
#
#   intent "<who>: <why>"  called right before a deliberate reboot
#   tick                   called every 5 min by cron: copies new critical
#                          syslog lines to important.log; every 15 min also
#                          runs heartbeat
#   heartbeat              last time seen alive (rewritten in place)
#   hk                     3.0: flush + heartbeat, every 15 min (housekeeper job)
#   boot                   called early by autorun.sh: classifies the previous
#                          shutdown and appends one line to the history
#
# 3.0 from the flash (/tmp/flashmode): the history and the intent go to
# /mnt/config/log, kept in the flash settings slots by cfg-persist (one save
# per start and per deliberate reboot, never per heartbeat); the heartbeat and
# important.log go to the SD card (/mnt/sd/logs) when there is one, else RAM.
#
# A boot with no recorded intent means the previous run ended without anyone
# asking for it: hardware watchdog, power loss or kernel crash. The last
# heartbeat then dates it to within 15 minutes, and
# says whether the SD card was failing at that time.
# Files live on the SD card, or in /mnt/config/log (flash settings slots) when the
# firmware runs from flash (survive reboots). SD writes are kept rare: the
# heartbeat is overwritten in place (same 64 bytes, no new cluster or directory
# entry, unlike a temp file + rename), 4 times an hour; important.log is only
# appended to when a critical line actually appeared.
# Camera-side shell: busybox ash.

LOGDIR="${REBOOT_TRACKER_DIR:-/mnt/log}"
# Firmware run from flash: /mnt/log is a RAM disk; keep these few files in the
# flash settings slots instead (small, saved by cfg-persist).
FASTDIR=
if [ -z "${REBOOT_TRACKER_DIR:-}" ] && [ -f "${REBOOT_TRACKER_FLASHMODE:-/tmp/flashmode}" ]; then
  # 3.0: /mnt is a RAM disk and there is no jffs2; /mnt/config is saved to the flash slots
  LOGDIR=/mnt/config/log
  FASTDIR=/tmp/log
  grep -q ' /mnt/sd vfat rw' /proc/mounts 2>/dev/null && FASTDIR=/mnt/sd/logs
fi
FASTDIR="${REBOOT_TRACKER_FASTDIR:-${FASTDIR:-$LOGDIR}}"
INTENT="$LOGDIR/.reboot-intent"
HEARTBEAT="$FASTDIR/.heartbeat"
HISTORY="$LOGDIR/reboot-history.log"
LAST="${REBOOT_TRACKER_LAST:-/tmp/last-reboot-reason}"
KEEP=50
[ "$LOGDIR" = /mnt/config/log ] && KEEP=30	# a flash settings slot holds 36 KB
IMPORTANT="$FASTDIR/important.log"
IMPORTANT_MAX_BYTES=65536
IMPORTANT_KEEP=400
IMPORTANT_MARK="${REBOOT_TRACKER_MARK:-/tmp/log/important.last}"
# The events of the camera itself (tc100-event: network outages with their length, changes of Wi-Fi network, repairs,
# services restarted), kept over a restart in log/events-last.log, EVENTS_KEEP lines. Written in RAM, copied next to the
# reboot history at each start, before a deliberate reboot, and at most once an hour when something was added.
# boot.conf EVENT_LOG=0: none.
EV_RAM="${IMPORTANT_MARK%/*}/events.log"
EVENTS="$LOGDIR/events-last.log"
EVENTS_KEEP=40
EVENTS_SKIP='gateway unreachable, reboot in|Wi-Fi settings applied$|wifi-recover: (gateway unreachable|wlan0 back: )|log-cap:|wifi-aim:|web interface back'
SYSLOG_FILES="${REBOOT_TRACKER_SYSLOG:-/var/log/messages.0 /var/log/messages}"
# What deserves to survive a reboot: storage, memory and kernel failures, and
# our own tc100_log_event lines. Everything else stays in the RAM syslog.
# IMPORTANT_IGNORE: harmless warnings printed at every boot.
IMPORTANT_IGNORE='does not support reading read-only switch'
IMPORTANT_PATTERN='FAT-fs|mmc[0-9]|mmcblk|get_card_status|I/O error|Out of memory|oom-killer|Killed process|page allocation failure|segfault|Unable to handle|Internal error|Oops|BUG:|Kernel panic|soft lockup|blocked for more than|tc100-event'

_rt_ts() { date '+%Y-%m-%d %H:%M:%S' 2>/dev/null; }

rt_intent()
{
  rt_flush_important
  mkdir -p "$LOGDIR" 2>/dev/null
  rt_events_save now
  printf '%s|%s\n' "$(_rt_ts)" "${1:-unspecified}" > "$INTENT" 2>/dev/null
  sync
  # a restart asked by a person is not one of the short runs that lead to the safe mode (v3/linux66-sd/boot-guard);
  # automatic ones (MQTT commands, watchdogs, network guard) still count. Flash mode only; saves the intent with it.
  case "$1" in
    "web UI"*|"reset button"*) sh "${BOOT_GUARD_SH:-/mnt/v3/linux66-sd/boot-guard}" clear >/dev/null 2>&1 ;;
  esac
  # the day / night log lives in RAM (/tmp/logs): its last lines go next to the reboot history, so a night is not lost
  # to an update reboot on a camera without SD card (flash mode: saved to the flash slot just below, 60 lines of
  # ~130 bytes, 2 KB packed (200 took 6.5-8 KB of the 36 KB slot); read it in /mnt/config/log/daynight-last.log). Before the flush on purpose.
  _dn="${DAYNIGHT_LOG:-/tmp/logs/daynight.log}"
  if [ -s "$_dn" ]; then
    tail -n "${DAYNIGHT_KEEP_LINES:-60}" "$_dn" > "$LOGDIR/.daynight-last.tmp" 2>/dev/null &&
      mv -f "$LOGDIR/.daynight-last.tmp" "$LOGDIR/daynight-last.log" 2>/dev/null
  fi
  # settings changed in the last minute are saved to the flash first (cfg-persist saves a change once it has been
  # stable for 30 s: a reboot sooner lost it, R10-01). Only in flash mode, only when something changed; waited for up
  # to 20 s and never interrupted (the two slots keep the previous settings if the power goes during a write).
  _cp="${CFG_PERSIST_SH:-/mnt/v3/linux66-sd/cfg-persist}"
  if [ -f "$_cp" ] && [ -f "${CFG_PERSIST_SIG:-/tmp/cfg-persist.sig}" ]; then
    CFG=/mnt/config sh "$_cp" flush >/dev/null 2>&1 &
    _cpp=$!; _cpi=0
    while kill -0 "$_cpp" 2>/dev/null && [ "$_cpi" -lt 40 ]; do sleep 0.5; _cpi=$((_cpi + 1)); done
  fi
  # the RAM logs go to the SD card before the restart (scripts/log-persist.sh; LOG_PERSIST=0 turns it off);
  # every deliberate reboot (web UI, MQTT, net-guard, the reset button) announces itself here. Bounded at 8 s.
  _lp="${LOG_PERSIST_SH:-/mnt/scripts/log-persist.sh}"
  if [ -f "$_lp" ]; then
    sh "$_lp" shutdown "${1:-reboot}" >/dev/null 2>&1 &
    _lpp=$!; _lpi=0
    while kill -0 "$_lpp" 2>/dev/null && [ "$_lpi" -lt 16 ]; do sleep 0.5; _lpi=$((_lpi + 1)); done
  fi
  rt_card_clean
}

# 3.0 from the flash: the card (video storage only) came back "not properly unmounted" after every deliberate reboot
# (.24, 2026-11-03). Pause the recorder like an eject does (scripts/rec-storage.sh), then remount the card read-only so
# that its FAT is marked clean. Bounded (5 s); a card still busy stays as it is (the remount is refused, nothing hangs).
rt_card_clean()
{
  # the web update (v3/install/update66.sh) still writes its backups to the card after the intent and remounts it
  # read-only itself right before its reboot (R18)
  [ -n "${REBOOT_TRACKER_KEEP_CARD:-}" ] && return 0
  [ -f "${REBOOT_TRACKER_FLASHMODE:-/tmp/flashmode}" ] || return 0
  grep -qE ' /mnt/sd (vfat|exfat) rw' "${REBOOT_TRACKER_MOUNTS:-/proc/mounts}" 2>/dev/null || return 0
  _cc_st="${TC100FIX_REC_STATUS:-/var/run/tc100rec}"
  : > "$_cc_st.pause" 2>/dev/null
  _cc_i=0
  while [ "$_cc_i" -lt 5 ] && ! grep -q '^state=\(paused\|waiting\|no-card\|error\)' "$_cc_st" 2>/dev/null; do
    sleep 1; _cc_i=$((_cc_i + 1))
  done
  sync
  ${REBOOT_TRACKER_REMOUNT:-mount -o remount,ro /mnt/sd} 2>/dev/null
  return 0
}

rt_heartbeat()
{
  _hb_up=""; read -r _hb_up _hb_rest < /proc/uptime 2>/dev/null
  _hb_load=""; read -r _hb_load _hb_rest < /proc/loadavg 2>/dev/null
  _hb_free="$(sed -n 's/^MemAvailable: *\([0-9]*\).*/\1/p' /proc/meminfo 2>/dev/null)"
  # SD card state (v3/linux66-sd/sdinfo-sd.sh): a failing card blocks the kernel in
  # its driver until the hardware watchdog resets the camera, so the boot line
  # can then name the likely cause (seen on a test camera, 2026-10-16).
  _hb_sd=""; _hb_err=0
  if [ -r "${SDH_OUT:-/tmp/sd-health}" ]; then
    while IFS='=' read -r _hb_k _hb_v; do
      case "$_hb_k" in state) _hb_sd="$_hb_v" ;; errors) _hb_err="$_hb_v" ;; esac
    done < "${SDH_OUT:-/tmp/sd-health}"
  fi
  case "$_hb_sd" in *[!a-z]*) _hb_sd="" ;; esac
  case "$_hb_err" in ''|*[!0-9]*) _hb_err=0 ;; esac
  mkdir -p "$FASTDIR" 2>/dev/null
  # Fixed 64-byte record written over the previous one (read -r trims the
  # padding back off).
  printf '%-63s\n' "$(_rt_ts)|${_hb_up%.*}|$_hb_load|$_hb_free|${_hb_sd}:$_hb_err" |
    dd of="$HEARTBEAT" bs=64 count=1 conv=notrunc 2>/dev/null
}

# Copy the critical lines logged since the last call to important.log. The
# last copied line is remembered in RAM; when it has rotated out of the RAM
# log (or after a boot) every matching line still there is new.
rt_flush_important()
{
  mkdir -p "${IMPORTANT_MARK%/*}" 2>/dev/null
  # shellcheck disable=SC2086
  _fi_new="$(cat $SYSLOG_FILES 2>/dev/null | grep -E "$IMPORTANT_PATTERN" |
    grep -E '\.(emerg|alert|crit|err|warn|warning) |tc100-event' | grep -vE "$IMPORTANT_IGNORE" |
    awk -v markfile="$IMPORTANT_MARK" '
      BEGIN { if ((getline last < markfile) <= 0) last = "\001" }
      { a[++n] = $0; if ($0 == last) m = n }
      END { for (i = m + 1; i <= n; i++) print a[i] }')"
  [ -n "$_fi_new" ] || return 0
  mkdir -p "$FASTDIR" 2>/dev/null
  printf '%s\n' "$_fi_new" >> "$IMPORTANT" 2>/dev/null || return 0
  printf '%s\n' "$_fi_new" | tail -n 1 > "$IMPORTANT_MARK" 2>/dev/null
  rt_events_add "$_fi_new"
  _fi_size="$(wc -c < "$IMPORTANT" 2>/dev/null)"
  if [ "${_fi_size:-0}" -gt "$IMPORTANT_MAX_BYTES" ] 2>/dev/null; then
    tail -n "$IMPORTANT_KEEP" "$IMPORTANT" > "$IMPORTANT.tmp" 2>/dev/null && mv -f "$IMPORTANT.tmp" "$IMPORTANT"
  fi
}

_rt_up() { _up=; read -r _up _ < /proc/uptime 2>/dev/null; _up=${REBOOT_TRACKER_UPTIME:-${_up%%.*}}; }
rt_events_on() { ! grep -q '^EVENT_LOG="\{0,1\}0' "${REBOOT_TRACKER_BOOTCONF:-/mnt/config/boot.conf}" 2>/dev/null; }
# the syslog lines $1, without the host name and the tag, at the end of the list in RAM
rt_events_add()
{
  rt_events_on || return 0
  _ea="$(printf '%s\n' "$1" | grep 'tc100-event: ' | grep -vE "$EVENTS_SKIP" |
    sed 's/ [^ ]* [a-z0-9]*\.[a-z]* tc100-event: / /' | cut -c1-170)"
  [ -n "$_ea" ] || return 0
  [ -f "$EV_RAM" ] || cp "$EVENTS" "$EV_RAM" 2>/dev/null
  printf '%s\n' "$_ea" >> "$EV_RAM" 2>/dev/null
  tail -n "$EVENTS_KEEP" "$EV_RAM" > "$EV_RAM.tmp" 2>/dev/null && mv -f "$EV_RAM.tmp" "$EV_RAM"
}
# rt_events_save [now]: the list next to the reboot history; without "now" at most once an hour
rt_events_save()
{
  [ -s "$EV_RAM" ] || return 0
  cmp -s "$EV_RAM" "$EVENTS" && return 0
  _rt_up; _es=; [ -r "$EV_RAM.at" ] && read -r _es < "$EV_RAM.at"
  if [ "$1" != now ] && [ -n "$_es" ] && [ $((_up - _es)) -lt 3600 ]; then return 0; fi
  echo "$_up" > "$EV_RAM.at"
  cp "$EV_RAM" "$LOGDIR/.events.tmp" 2>/dev/null && mv -f "$LOGDIR/.events.tmp" "$EVENTS"
}

rt_tick()
{
  rt_flush_important
  # every 15 minutes (fewer writes; 3.0 from the flash keeps it in RAM or on the card, see FASTDIR)
  case "$(date +%M 2>/dev/null)" in
    00|15|30|45) rt_heartbeat; rt_events_save ;;
  esac
}

rt_boot()
{
  mkdir -p "$LOGDIR" 2>/dev/null
  _bt_hb=""
  [ -r "$HEARTBEAT" ] && read -r _bt_hb < "$HEARTBEAT"
  if [ -r "$INTENT" ]; then
    read -r _bt_in < "$INTENT"
    _bt_line="requested at ${_bt_in%%|*}: ${_bt_in#*|}"
  elif [ -n "$_bt_hb" ]; then
    _bt_rest="${_bt_hb#*|}"
    _bt_line="UNEXPECTED (hardware watchdog, power loss or crash); last alive ${_bt_hb%%|*}, uptime ${_bt_rest%%|*}s"
    _bt_rest="${_bt_rest#*|}"
    _bt_line="$_bt_line, load ${_bt_rest%%|*}"
    _bt_rest="${_bt_rest#*|}"
    _bt_line="$_bt_line, MemAvailable ${_bt_rest%%|*} kB"
    case "$_bt_rest" in
      *'|'*) _bt_sd="${_bt_rest#*|}"; _bt_n="${_bt_sd#*:}"
             case "${_bt_sd%%:*}" in
               errors|failing|readonly) _bt_line="$_bt_line; SD card ${_bt_sd%%:*} ($_bt_n kernel errors): likely cause" ;;
               *) case "$_bt_n" in ''|0|*[!0-9]*) ;; *) _bt_line="$_bt_line; $_bt_n SD card errors in the kernel log" ;; esac ;;
             esac ;;
    esac
  else
    _bt_line="unknown (power cut, crash, or a restart from a shell)"
  fi
  echo "$_bt_line" > "$LAST" 2>/dev/null
  # Clock may not be set yet (NTP runs later): the line is dated by its content.
  echo "boot after: $_bt_line" >> "$HISTORY" 2>/dev/null
  if [ "$(wc -l < "$HISTORY" 2>/dev/null)" -gt "$KEEP" ] 2>/dev/null; then
    tail -n "$KEEP" "$HISTORY" > "$HISTORY.tmp" 2>/dev/null && mv -f "$HISTORY.tmp" "$HISTORY"
  fi
  # a longer copy left by an older version, or by a start too short to write a new one
  _dl="$LOGDIR/daynight-last.log"
  if [ -f "$_dl" ] && [ "$(wc -l < "$_dl")" -gt "${DAYNIGHT_KEEP_LINES:-60}" ]; then
    tail -n "${DAYNIGHT_KEEP_LINES:-60}" "$_dl" > "$LOGDIR/.daynight-last.tmp" 2>/dev/null && mv -f "$LOGDIR/.daynight-last.tmp" "$_dl"
  fi
  if rt_events_on; then
    mkdir -p "${EV_RAM%/*}" 2>/dev/null
    [ -f "$EVENTS" ] && tail -n $((EVENTS_KEEP - 1)) "$EVENTS" > "$EV_RAM" 2>/dev/null
    echo "== started, previous run: $_bt_line" | cut -c1-170 >> "$EV_RAM"
    rt_events_save now
  fi
  rm -f "$INTENT" "$HEARTBEAT" 2>/dev/null
  sync
}

case "${0##*/}" in
  reboot-tracker.sh)
    case "$1" in
      intent) shift; rt_intent "$*" ;;
      heartbeat) rt_heartbeat ;;
      tick) rt_tick ;;
      hk) rt_flush_important; rt_heartbeat; rt_events_save ;;
      flush) rt_flush_important ;;
      boot) rt_boot ;;
      *) echo "usage: $0 intent <reason> | tick | hk | heartbeat | flush | boot" >&2; exit 2 ;;
    esac ;;
esac
