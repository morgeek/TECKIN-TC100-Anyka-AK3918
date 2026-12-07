#!/bin/sh
# timelapse.sh: a picture of the live view on the SD card every TIMELAPSE_INTERVAL seconds, inside a time window.
#   timelapse.sh once    one tick: window, card, free space, copy (the housekeeper job runs this every interval)
#   timelapse.sh run     the same in a loop of its own (HOUSEKEEPER=0, see controlscripts/timelapse)
#   timelapse.sh prune   delete the oldest day folders above TIMELAPSE_KEEP_DAYS / TIMELAPSE_MAX_MB
#   timelapse.sh status  the last state: "STATE DAY FRAMES TIME" (idle, ok, no_time, no_card, no_picture, disk_full, write_error)
# One copy of the picture tc100_rtsp keeps in /tmp/stream.jpg (made at least every 2 s): no encoding, no per-frame fork
# beyond date, stat and cp. Pictures go to the card only, never to the flash and never to RAM. Settings: config/timelapse.conf.
# Overridable for the tests: TL_CONF TL_SRC TL_ROOT TL_MNT TL_MOUNTS TL_STATUS TL_MINFREE_KB TL_MAXAGE TL_NOW.
TL_CONF=${TL_CONF:-/mnt/config/timelapse.conf}
TL_SRC=${TL_SRC:-/tmp/stream.jpg}
TL_MNT=${TL_MNT:-/mnt/sd}
TL_ROOT=${TL_ROOT:-$TL_MNT/timelapse}
TL_MOUNTS=${TL_MOUNTS:-/proc/mounts}
TL_STATUS=${TL_STATUS:-/tmp/timelapse.status}
TL_MINFREE_KB=${TL_MINFREE_KB:-65536}
TL_MAXAGE=${TL_MAXAGE:-30}

# tl_num VAR MIN MAX DEFAULT: VAR is a whole number in MIN..MAX, else DEFAULT
tl_num() {
  eval "_tn=\${$1}"
  case "$_tn" in ''|*[!0-9]*|??????*) _tn=$4 ;; esac
  while [ "${#_tn}" -gt 1 ] && [ "${_tn#0}" != "$_tn" ]; do _tn=${_tn#0}; done
  { [ "$_tn" -ge "$2" ] && [ "$_tn" -le "$3" ]; } || _tn=$4
  eval "$1=\$_tn"
}

tl_conf() {
  TIMELAPSE_INTERVAL=10; TIMELAPSE_START_HOUR=0; TIMELAPSE_END_HOUR=24; TIMELAPSE_DAYS=1234567
  TIMELAPSE_KEEP_DAYS=7; TIMELAPSE_MAX_MB=2048
  # shellcheck disable=SC1090
  [ -r "$TL_CONF" ] && . "$TL_CONF"
  tl_num TIMELAPSE_INTERVAL 2 3600 10
  tl_num TIMELAPSE_START_HOUR 0 23 0
  tl_num TIMELAPSE_END_HOUR 0 24 24
  tl_num TIMELAPSE_KEEP_DAYS 1 365 7
  tl_num TIMELAPSE_MAX_MB 16 65535 2048
  case "$TIMELAPSE_DAYS" in ''|*[!1-7]*) TIMELAPSE_DAYS=1234567 ;; esac
}

# tl_in_window HOUR DOW: 0 when a picture is due at that hour (0-23) and ISO weekday (1-7)
tl_in_window() {
  case "$TIMELAPSE_DAYS" in *"$2"*) ;; *) return 1 ;; esac
  _s=$TIMELAPSE_START_HOUR; _e=$TIMELAPSE_END_HOUR
  [ "$_s" -eq "$_e" ] && return 0
  [ "$_s" -eq 0 ] && [ "$_e" -eq 24 ] && return 0
  if [ "$_s" -lt "$_e" ]; then
    [ "$1" -ge "$_s" ] && [ "$1" -lt "$_e" ]
  else
    [ "$1" -ge "$_s" ] || [ "$1" -lt "$_e" ]
  fi
}

# the card is mounted read-write on TL_MNT (no fork)
tl_card() {
  while read -r _dev _mp _fs _opt _; do
    [ "$_mp" = "$TL_MNT" ] || continue
    case "$_fs" in vfat|exfat|ext2|ext3|ext4) ;; *) continue ;; esac
    case ",$_opt," in *,ro,*) return 1 ;; esac
    return 0
  done < "$TL_MOUNTS"
  return 1
}

# tl_state STATE DAY FRAMES TIME: kept in RAM (a few bytes), rewritten only when it changes
tl_state() {
  _new="$1 $2 $3 $4"; _old=
  [ -r "$TL_STATUS" ] && read -r _old < "$TL_STATUS"
  [ "$_old" = "$_new" ] || echo "$_new" > "$TL_STATUS"
}

tl_free_kb() {
  set -- $(df -kP "$TL_MNT" 2>/dev/null | tail -n 1)
  case "$4" in ''|*[!0-9]*) FREE_KB=0 ;; *) FREE_KB=$4 ;; esac
}

# tl_daynum YYYY-MM-DD -> _dn = YYYYMMDD (no fork)
tl_daynum() { _dn=${1%%-*}; _r=${1#*-}; _dn=$_dn${_r%%-*}${_r#*-}; }

# tl_prune [DAY]: delete the oldest day folders until the count (TIMELAPSE_KEEP_DAYS) and the size (TIMELAPSE_MAX_MB) are
# right. Only the timelapse's own limits count, never the free space (other data on the card is not ours to make room for).
# DAY is today (default: the clock). The folder of DAY and the newest one always stay; folders dated after DAY (a clock that
# was wrong once) are neither counted, nor deleted, nor taken for the newest.
tl_prune() {
  tl_conf
  [ -d "$TL_ROOT" ] || return 0
  _today=$1
  [ -n "$_today" ] || { set -- ${TL_NOW:-$(date '+%Y-%m-%d')}; _today=$1; }
  tl_daynum "$_today"; _tn=$_dn
  while :; do
    _n=0; _last=; _victim=
    for _f in "$TL_ROOT"/????-??-??; do
      [ -d "$_f" ] || continue
      _b=${_f##*/}
      case "$_b" in [0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]) ;; *) continue ;; esac
      tl_daynum "$_b"; [ "$_dn" -gt "$_tn" ] && continue
      _n=$((_n + 1)); _last=$_b
      [ -n "$_victim" ] || { [ "$_b" = "$_today" ] || _victim=$_b; }
    done
    [ "$_victim" != "$_last" ] || return 0
    [ -n "$_victim" ] || return 0
    _drop=0
    [ "$_n" -gt "$TIMELAPSE_KEEP_DAYS" ] && _drop=1
    if [ "$_drop" = 0 ]; then
      set -- $(du -sk "$TL_ROOT" 2>/dev/null)
      case "$1" in ''|*[!0-9]*) ;; *) [ "$1" -gt $((TIMELAPSE_MAX_MB * 1024)) ] && _drop=1 ;; esac
    fi
    [ "$_drop" = 1 ] || return 0
    rm -rf "$TL_ROOT/$_victim"
  done
}

tl_once() {
  tl_conf
  # TL_NOW (tests): "DAY HOUR ISO-WEEKDAY EPOCH HHMMSS" in place of date
  # shellcheck disable=SC2086
  set -- ${TL_NOW:-$(date '+%Y-%m-%d %H %u %s %H%M%S')}
  _day=$1; _hour=${2#0}; _dow=$3; _now=$4; _hms=$5
  [ -n "$_hour" ] || _hour=0
  # frames of the day so far (the counter of the state line)
  _frames=0; _st=; _sd=; _sf=
  [ -r "$TL_STATUS" ] && read -r _st _sd _sf _ < "$TL_STATUS"
  [ "$_sd" = "$_day" ] && case "$_sf" in ''|*[!0-9]*) ;; *) _frames=$_sf ;; esac
  # before the clock is set (1970 until NTP answers) a folder would be named after a wrong day: nothing is written
  if [ "${_day%%-*}" -lt 2025 ] 2>/dev/null || [ "$_now" -lt 1735689600 ] 2>/dev/null; then
    tl_state no_time "$_day" 0 "$_hms"; return 1
  fi
  if ! tl_in_window "$_hour" "$_dow"; then tl_state idle "$_day" "$_frames" "$_hms"; return 0; fi
  if ! tl_card; then tl_state no_card "$_day" "$_frames" "$_hms"; return 1; fi
  tl_free_kb
  if [ "$FREE_KB" -lt "$TL_MINFREE_KB" ]; then tl_state disk_full "$_day" "$_frames" "$_hms"; return 1; fi
  _mt=$(stat -c %Y "$TL_SRC" 2>/dev/null)
  case "$_mt" in ''|*[!0-9]*) tl_state no_picture "$_day" "$_frames" "$_hms"; return 1 ;; esac
  if [ $((_now - _mt)) -gt "$TL_MAXAGE" ]; then tl_state no_picture "$_day" "$_frames" "$_hms"; return 1; fi
  if [ ! -d "$TL_ROOT/$_day" ]; then
    mkdir -p "$TL_ROOT/$_day" 2>/dev/null && tl_prune "$_day"
  fi
  if cp "$TL_SRC" "$TL_ROOT/$_day/$_hms.jpg" 2>/dev/null; then
    _frames=$((_frames + 1))
    tl_state ok "$_day" "$_frames" "$_hms"
    # the size cap is looked at every 100 pictures (du of the whole tree is not free)
    [ $((_frames % 100)) -eq 0 ] && tl_prune "$_day"
    return 0
  fi
  rm -f "$TL_ROOT/$_day/$_hms.jpg" 2>/dev/null
  tl_state write_error "$_day" "$_frames" "$_hms"
  return 1
}

case "${1:-once}" in
  once)   tl_once ;;
  run)    tl_conf; while :; do tl_once; tl_conf; sleep "$TIMELAPSE_INTERVAL"; done ;;
  prune)  tl_prune ;;
  status) [ -r "$TL_STATUS" ] && cat "$TL_STATUS" ;;
  *) echo "Usage: $0 {once|run|prune|status}" >&2; exit 1 ;;
esac
