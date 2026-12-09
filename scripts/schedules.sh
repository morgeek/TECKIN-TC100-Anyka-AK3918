#!/bin/sh
# Schedules (P36-02): a weekly time table that switches the presence profiles (scripts/presence-mode.sh) on the camera
# itself, with busybox crond, without Home Assistant. OFF by default (SCHEDULES_ENABLE=0 in config/schedules.conf).
#
#   schedules.sh check <file>   validate a schedules.conf (prints the reason, exit 1); used by config-transaction.sh
#   schedules.sh apply          regenerate the crontab block between the TC100 SCHEDULES markers (idempotent, no other
#                               line is touched); with SCHEDULES_ENABLE=0 or an empty table the block is removed
#   schedules.sh now            apply the profile that should be active at this moment (the last entry before now,
#                               across midnight and the week boundary); skipped while the clock is not set
#   schedules.sh sync           apply, then now (after a settings save)
#   schedules.sh boot           wait for a valid clock (SCHEDULES_WAIT s, default 600), then now (run detached at boot)
#   schedules.sh fire <profile> what a crontab line runs at its time
#   schedules.sh info           the table and the active entry as JSON
#
# The one config file is /mnt/config/schedules.conf (never duplicated elsewhere):
#   SCHEDULES_ENABLE=0
#   SCHEDULE_1="mon,tue,wed,thu,fri 08:30 away"     # SCHEDULE_<1-16>="<days> <HH:MM> <profile>"
# days: mon..sun (or ISO numbers 1..7, 1 = Monday), comma separated, or "all"; time: 24 h local time (config/timezone.conf);
# profile: present, away or night (the saved profiles of Settings -> Presence modes).
# Test hooks: SCHED_CONF, SCHED_CRON, SCHED_NOW ("YYYY ISO-weekday HH MM"), SCHED_PRESENCE, SCHED_LOG, SCHED_STATUS.

SCHED_CONF="${SCHED_CONF:-/mnt/config/schedules.conf}"
SCHED_CRON="${SCHED_CRON:-/mnt/config/cron/crontabs/root}"
SCHED_PRESENCE="${SCHED_PRESENCE:-/mnt/scripts/presence-mode.sh}"
SCHED_SELF="${SCHED_SELF:-/mnt/scripts/schedules.sh}"
SCHED_LOG="${SCHED_LOG:-/tmp/schedules.log}"
SCHED_STATUS="${SCHED_STATUS:-/tmp/schedules.status}"
SCHED_MAX=16
SCHED_BEGIN="# BEGIN TC100 SCHEDULES"
SCHED_END="# END TC100 SCHEDULES"

# crond and the date below use the camera's zone even when this runs from a CGI (no TZ in its environment)
if [ -z "${SCHED_NOW:-}" ] && [ -r /mnt/scripts/update_timezone.sh ]; then . /mnt/scripts/update_timezone.sh; fi

sched_log()
{
  _sl_t="$(date '+%Y-%m-%d %H:%M:%S' 2>/dev/null)"
  printf '%s %s\n' "$_sl_t" "$1" >> "$SCHED_LOG" 2>/dev/null || return 0
  _sl_n=0
  while IFS= read -r _sl_l; do _sl_n=$((_sl_n + 1)); done < "$SCHED_LOG"
  if [ "$_sl_n" -gt 60 ]; then
    tail -n 40 "$SCHED_LOG" > "$SCHED_LOG.tmp" 2>/dev/null && mv "$SCHED_LOG.tmp" "$SCHED_LOG"
  fi
  return 0
}

# "mon,tue" / "1,3" / "all" -> SCH_DAYS = the ISO digits, sorted, no duplicate ("12"); 1 on a bad token
sched_days()
{
  SCH_DAYS=""
  _sd_1=0; _sd_2=0; _sd_3=0; _sd_4=0; _sd_5=0; _sd_6=0; _sd_7=0
  _sd_old_ifs="$IFS"; IFS=,
  set -f
  set -- $1
  set +f
  IFS="$_sd_old_ifs"
  [ $# -ge 1 ] && [ $# -le 7 ] || return 1
  for _sd_t in "$@"; do
    case "$_sd_t" in
      mon|1) _sd_1=1 ;; tue|2) _sd_2=1 ;; wed|3) _sd_3=1 ;; thu|4) _sd_4=1 ;;
      fri|5) _sd_5=1 ;; sat|6) _sd_6=1 ;; sun|7) _sd_7=1 ;;
      all) _sd_1=1; _sd_2=1; _sd_3=1; _sd_4=1; _sd_5=1; _sd_6=1; _sd_7=1 ;;
      *) return 1 ;;
    esac
  done
  [ "$_sd_1" = 1 ] && SCH_DAYS="${SCH_DAYS}1"
  [ "$_sd_2" = 1 ] && SCH_DAYS="${SCH_DAYS}2"
  [ "$_sd_3" = 1 ] && SCH_DAYS="${SCH_DAYS}3"
  [ "$_sd_4" = 1 ] && SCH_DAYS="${SCH_DAYS}4"
  [ "$_sd_5" = 1 ] && SCH_DAYS="${SCH_DAYS}5"
  [ "$_sd_6" = 1 ] && SCH_DAYS="${SCH_DAYS}6"
  [ "$_sd_7" = 1 ] && SCH_DAYS="${SCH_DAYS}7"
  return 0
}

# "<days> <HH:MM> <profile>" -> SCH_DAYS, SCH_HH, SCH_MM (numbers without a leading zero), SCH_TIME ("08:30"), SCH_PROF
sched_entry()
{
  set -f
  set -- $1
  set +f
  [ $# -eq 3 ] || return 1
  sched_days "$1" || return 1
  case "$2" in
    [01][0-9]:[0-5][0-9]|2[0-3]:[0-5][0-9]) ;;
    *) return 1 ;;
  esac
  SCH_TIME="$2"
  SCH_HH="${2%%:*}"; SCH_MM="${2#*:}"
  SCH_HH="${SCH_HH#0}"; SCH_MM="${SCH_MM#0}"
  [ -n "$SCH_HH" ] || SCH_HH=0
  [ -n "$SCH_MM" ] || SCH_MM=0
  case "$3" in present|away|night) SCH_PROF="$3" ;; *) return 1 ;; esac
  return 0
}

# Read and validate $1 (strict). SCH_ENABLE, SCH_COUNT, SCH_N_<i> (the key number), SCH_V_<i> (days time profile of the
# i-th entry, in file order). On error SCH_ERR names the reason and the return is 1.
sched_load()
{
  SCH_ENABLE=0; SCH_COUNT=0; SCH_ERR=""
  _sl_seen_enable=0; _sl_keys=" "
  [ -r "$1" ] || return 0
  while IFS= read -r _sl_line || [ -n "$_sl_line" ]; do
    case "$_sl_line" in ''|'#'*) continue ;; esac
    case "$_sl_line" in *[![:print:]]*) SCH_ERR=bad_character; return 1 ;; esac
    case "$_sl_line" in
      SCHEDULES_ENABLE=*)
        [ "$_sl_seen_enable" = 0 ] || { SCH_ERR=duplicate_key; return 1; }
        _sl_seen_enable=1
        case "${_sl_line#*=}" in
          0|1|'"0"'|'"1"') SCH_ENABLE="${_sl_line#*=}"; SCH_ENABLE="${SCH_ENABLE#\"}"; SCH_ENABLE="${SCH_ENABLE%\"}" ;;
          *) SCH_ERR=bad_enable; return 1 ;;
        esac ;;
      SCHEDULE_*=*)
        _sl_k="${_sl_line%%=*}"; _sl_n="${_sl_k#SCHEDULE_}"
        case "$_sl_n" in [1-9]|1[0-6]) ;; *) SCH_ERR=bad_key; return 1 ;; esac
        case "$_sl_keys" in *" $_sl_n "*) SCH_ERR=duplicate_key; return 1 ;; esac
        _sl_keys="$_sl_keys$_sl_n "
        _sl_v="${_sl_line#*=}"
        case "$_sl_v" in \"*\") ;; *) SCH_ERR=unquoted_entry; return 1 ;; esac
        _sl_v="${_sl_v#\"}"; _sl_v="${_sl_v%\"}"
        sched_entry "$_sl_v" || { SCH_ERR="bad_entry_$_sl_n"; return 1; }
        SCH_COUNT=$((SCH_COUNT + 1))
        eval "SCH_N_$SCH_COUNT=\$_sl_n; SCH_V_$SCH_COUNT=\"\$SCH_DAYS \$SCH_TIME \$SCH_PROF\"" ;;
      *) SCH_ERR=unknown_key; return 1 ;;
    esac
  done < "$1"
  [ "$SCH_COUNT" -le "$SCHED_MAX" ] || { SCH_ERR=too_many_entries; return 1; }
  return 0
}

sched_check()
{
  [ -f "$1" ] || { echo missing; return 1; }
  /bin/sh -n "$1" >/dev/null 2>&1 || { echo shell_syntax; return 1; }
  sched_load "$1" || { echo "${SCH_ERR:-invalid}"; return 1; }
  return 0
}

# "YYYY ISO-weekday HH MM" in SCH_Y SCH_D SCH_H SCH_I (numbers, no leading zero); 1 when the clock is not set
sched_clock()
{
  _sc_now="${SCHED_NOW:-}"
  [ -n "$_sc_now" ] || _sc_now="$(date '+%Y %u %H %M' 2>/dev/null)"
  set -- $_sc_now
  [ $# -eq 4 ] || return 1
  SCH_Y="$1"; SCH_D="$2"; SCH_H="${3#0}"; SCH_I="${4#0}"
  [ -n "$SCH_H" ] || SCH_H=0
  [ -n "$SCH_I" ] || SCH_I=0
  case "$SCH_Y$SCH_D$SCH_H$SCH_I" in ''|*[!0-9]*) return 1 ;; esac
  # the SoC starts in 1970 until ntpd or the HTTP fallback set it
  [ "$SCH_Y" -ge 2025 ] || return 1
  return 0
}

# The entry in force at the clock SCH_*: SCH_ACT_I (its position), SCH_ACT_PROF, SCH_ACT_TIME; 1 with no entry
sched_active()
{
  SCH_ACT_I=""; SCH_ACT_PROF=""; SCH_ACT_TIME=""
  [ "$SCH_COUNT" -ge 1 ] || return 1
  _sa_now=$(( (SCH_D - 1) * 1440 + SCH_H * 60 + SCH_I ))
  _sa_best=-1; _sa_last=-1; _sa_bi=""; _sa_li=""
  _sa_i=1
  while [ "$_sa_i" -le "$SCH_COUNT" ]; do
    eval "_sa_v=\$SCH_V_$_sa_i"
    set -- $_sa_v
    _sa_days="$1"; _sa_t="$2"
    _sa_h="${_sa_t%%:*}"; _sa_m="${_sa_t#*:}"; _sa_h="${_sa_h#0}"; _sa_m="${_sa_m#0}"
    [ -n "$_sa_h" ] || _sa_h=0
    [ -n "$_sa_m" ] || _sa_m=0
    _sa_day=1
    while [ "$_sa_day" -le 7 ]; do
      case "$_sa_days" in
        *"$_sa_day"*)
          _sa_at=$(( (_sa_day - 1) * 1440 + _sa_h * 60 + _sa_m ))
          # the latest start at or before now; a later entry of the same minute wins (>=)
          if [ "$_sa_at" -le "$_sa_now" ] && [ "$_sa_at" -ge "$_sa_best" ]; then _sa_best="$_sa_at"; _sa_bi="$_sa_i"; fi
          # none before now: the last start of the week is still in force (Sunday night into Monday)
          if [ "$_sa_at" -ge "$_sa_last" ]; then _sa_last="$_sa_at"; _sa_li="$_sa_i"; fi ;;
      esac
      _sa_day=$((_sa_day + 1))
    done
    _sa_i=$((_sa_i + 1))
  done
  [ -n "$_sa_bi" ] || _sa_bi="$_sa_li"
  [ -n "$_sa_bi" ] || return 1
  eval "_sa_v=\$SCH_V_$_sa_bi"
  set -- $_sa_v
  SCH_ACT_I="$_sa_bi"; SCH_ACT_TIME="$2"; SCH_ACT_PROF="$3"
  return 0
}

sched_crond()
{
  if [ -n "${SCHED_CROND_START:-}" ]; then sh -c "$SCHED_CROND_START" >/dev/null 2>&1; return 0; fi
  # [crond-dup] a crond of our crontab folder, found by its command line: one started as "busybox crond" has the
  # process name busybox and pidof crond misses it (each save of the rc7 trial added a crond, every row fired twice)
  ps 2>/dev/null | awk '/crond -c \/mnt\/config\/cron/ && !/awk/ { f = 1 } END { exit !f }' && return 0
  mkdir -p /mnt/config/cron/crontabs >/dev/null 2>&1
  if command -v crond >/dev/null 2>&1; then crond -c /mnt/config/cron/crontabs >/dev/null 2>&1 || true; return 0; fi
  _bb=busybox
  for _cb in /bin/busybox /mnt/bin/busybox; do
    if [ -x "$_cb" ] && "$_cb" true >/dev/null 2>&1; then _bb="$_cb"; break; fi
  done
  "$_bb" crond -c /mnt/config/cron/crontabs >/dev/null 2>&1 || true
}

# the crontab: the lines outside our markers stay byte for byte; our block is replaced where it is, else appended
sched_apply()
{
  sched_load "$SCHED_CONF" || { sched_log "apply: schedules.conf refused ($SCH_ERR), crontab left as it is"; return 1; }
  # temporary files outside the crontab directory: crond reads every file of it as a user's crontab
  _sa_new="${SCHED_TMP:-/tmp}/schedules.new.$$"
  _sa_blk="${SCHED_TMP:-/tmp}/schedules.blk.$$"
  : > "$_sa_blk" || return 1
  if [ "$SCH_ENABLE" = 1 ] && [ "$SCH_COUNT" -ge 1 ]; then
    printf '%s\n' "$SCHED_BEGIN" >> "$_sa_blk"
    printf '%s\n' '# generated by scripts/schedules.sh from config/schedules.conf: edit that file, not these lines' >> "$_sa_blk"
    _sa_i=1
    while [ "$_sa_i" -le "$SCH_COUNT" ]; do
      eval "_sa_v=\$SCH_V_$_sa_i"
      set -- $_sa_v
      _sa_days="$1"; _sa_t="$2"; _sa_p="$3"
      _sa_h="${_sa_t%%:*}"; _sa_m="${_sa_t#*:}"; _sa_h="${_sa_h#0}"; _sa_m="${_sa_m#0}"
      [ -n "$_sa_h" ] || _sa_h=0
      [ -n "$_sa_m" ] || _sa_m=0
      # cron weekday: 0 = Sunday .. 6 = Saturday
      _sa_cd=""; _sa_k=1
      while [ "$_sa_k" -le 7 ]; do
        case "$_sa_days" in
          *"$_sa_k"*) if [ "$_sa_k" = 7 ]; then _sa_cd="${_sa_cd:+$_sa_cd,}0"; else _sa_cd="${_sa_cd:+$_sa_cd,}$_sa_k"; fi ;;
        esac
        _sa_k=$((_sa_k + 1))
      done
      printf '%s %s * * %s /bin/sh %s fire %s >/dev/null 2>&1\n' "$_sa_m" "$_sa_h" "$_sa_cd" "$SCHED_SELF" "$_sa_p" >> "$_sa_blk"
      _sa_i=$((_sa_i + 1))
    done
    printf '%s\n' "$SCHED_END" >> "$_sa_blk"
  fi
  if [ ! -f "$SCHED_CRON" ]; then
    # nothing to remove and nothing to add: do not create a crontab for nothing
    if [ ! -s "$_sa_blk" ]; then rm -f "$_sa_blk"; return 0; fi
    mkdir -p "${SCHED_CRON%/*}" >/dev/null 2>&1
    : > "$SCHED_CRON" || { rm -f "$_sa_blk"; return 1; }
  fi
  if [ -f "$SCHED_CRON" ]; then
    # a begin marker without its end would make the filter drop every line after it: refuse
    _sa_b=0; _sa_e=0
    while IFS= read -r _sa_l || [ -n "$_sa_l" ]; do
      [ "$_sa_l" = "$SCHED_BEGIN" ] && _sa_b=$((_sa_b + 1))
      [ "$_sa_l" = "$SCHED_END" ] && _sa_e=$((_sa_e + 1))
    done < "$SCHED_CRON"
    if [ "$_sa_b" != "$_sa_e" ] || [ "$_sa_b" -gt 1 ]; then
      rm -f "$_sa_blk"; sched_log "apply: the TC100 SCHEDULES markers of the crontab are damaged, crontab left as it is"; return 1
    fi
  fi
  awk -v blk="$_sa_blk" '
    function emit(   l) { if (done) return; while ((getline l < blk) > 0) print l; close(blk); done = 1 }
    BEGIN { skip = 0; done = 0 }
    $0 == "'"$SCHED_BEGIN"'" { skip = 1; emit(); next }
    $0 == "'"$SCHED_END"'" { skip = 0; next }
    skip == 0 { print }
    END { emit() }
  ' "$SCHED_CRON" > "$_sa_new" 2>/dev/null || { rm -f "$_sa_new" "$_sa_blk"; return 1; }
  rm -f "$_sa_blk"
  if cmp -s "$_sa_new" "$SCHED_CRON"; then
    rm -f "$_sa_new"
  else
    mv -f "$_sa_new" "$SCHED_CRON" || { rm -f "$_sa_new"; return 1; }
    sched_log "apply: crontab block rewritten ($SCH_COUNT entries, enabled=$SCH_ENABLE)"
  fi
  if [ "$SCH_ENABLE" = 1 ] && [ "$SCH_COUNT" -ge 1 ]; then sched_crond; fi
  return 0
}

sched_set_profile()
{
  _sp_p="$1"; _sp_why="$2"
  _sp_cur="$(sh "$SCHED_PRESENCE" current 2>/dev/null)"
  if [ "$_sp_cur" = "$_sp_p" ]; then
    sched_log "$_sp_why: $_sp_p already active"
    printf '%s %s ok\n' "$_sp_p" "$_sp_why" > "$SCHED_STATUS" 2>/dev/null
    return 0
  fi
  _sp_out="$(sh "$SCHED_PRESENCE" apply "$_sp_p" 2>&1)"
  case "$_sp_out" in
    *'"ok":true'*) sched_log "$_sp_why: profile $_sp_p applied"; printf '%s %s ok\n' "$_sp_p" "$_sp_why" > "$SCHED_STATUS" 2>/dev/null; return 0 ;;
    *) sched_log "$_sp_why: profile $_sp_p refused: $_sp_out"; printf '%s %s refused\n' "$_sp_p" "$_sp_why" > "$SCHED_STATUS" 2>/dev/null; return 1 ;;
  esac
}

sched_now()
{
  sched_load "$SCHED_CONF" || { sched_log "now: schedules.conf refused ($SCH_ERR)"; return 1; }
  [ "$SCH_ENABLE" = 1 ] && [ "$SCH_COUNT" -ge 1 ] || return 0
  if ! sched_clock; then sched_log "now: clock not set yet, skipped"; return 2; fi
  sched_active || return 0
  sched_set_profile "$SCH_ACT_PROF" "now (entry $SCH_ACT_I at $SCH_ACT_TIME)"
}

sched_fire()
{
  case "$1" in present|away|night) ;; *) return 1 ;; esac
  sched_load "$SCHED_CONF" || return 1
  # disabled since the crontab was written: the line does nothing
  [ "$SCH_ENABLE" = 1 ] || return 0
  sched_clock || { sched_log "fire $1: clock not set, skipped"; return 2; }
  sched_set_profile "$1" fire
}

sched_boot()
{
  sched_load "$SCHED_CONF" || return 1
  [ "$SCH_ENABLE" = 1 ] && [ "$SCH_COUNT" -ge 1 ] || return 0
  _sb_left="${SCHEDULES_WAIT:-600}"
  while ! sched_clock; do
    if [ "$_sb_left" -le 0 ]; then sched_log "boot: clock still not set, the current period is not applied (the next entry will be)"; return 2; fi
    sleep 10; _sb_left=$((_sb_left - 10))
  done
  sched_now
}

sched_info()
{
  if ! sched_load "$SCHED_CONF"; then
    printf '{"ok":true,"valid":false,"error":"%s","enabled":0,"entries":[]}\n' "$SCH_ERR"
    return 0
  fi
  printf '{"ok":true,"valid":true,"enabled":%s,"entries":[' "$SCH_ENABLE"
  _si_i=1; _si_sep=""
  while [ "$_si_i" -le "$SCH_COUNT" ]; do
    eval "_si_v=\$SCH_V_$_si_i"
    set -- $_si_v
    printf '%s{"days":"%s","time":"%s","profile":"%s"}' "$_si_sep" "$1" "$2" "$3"
    _si_sep=","; _si_i=$((_si_i + 1))
  done
  printf '],"active":'
  if [ "$SCH_ENABLE" = 1 ] && sched_clock && sched_active; then
    printf '{"entry":%s,"time":"%s","profile":"%s"}' "$SCH_ACT_I" "$SCH_ACT_TIME" "$SCH_ACT_PROF"
  else
    printf 'null'
  fi
  printf '}\n'
}

if [ -z "${SCHED_LIB_ONLY:-}" ]; then
case "$1" in
  check) sched_check "$2" ;;
  apply) sched_apply ;;
  now) sched_now ;;
  sync) sched_apply; sched_now ;;
  boot) sched_boot ;;
  fire) sched_fire "$2" ;;
  info) sched_info ;;
  enabled) sched_load "$SCHED_CONF" && [ "$SCH_ENABLE" = 1 ] && [ "$SCH_COUNT" -ge 1 ] ;;
  *) echo "usage: schedules.sh check|apply|now|sync|boot|fire|info|enabled" >&2; exit 1 ;;
esac
fi
