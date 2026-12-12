# shellcheck shell=sh
# action.cgi commands of the Schedules card (Settings -> System; scripts/schedules.sh does the work, P36-02).
# Sourced by www/cgi-bin/action.cgi after its checks and helpers; F_* are the request fields.
#   schedules_info   (read only) the table, the switch and the entry in force, as JSON
#   schedules_save   sch_enable (0/1) and sch_1..sch_16 ("<days> <HH:MM> <profile>", days as ISO digits 1-7 or
#                    mon,tue..) -> config/schedules.conf (its one place), then the crontab block and the profile of
#                    the current period. An empty row is dropped; a bad row refuses the whole save (nothing written).

  # a function: its positional parameters are its own (action.cgi's stay)
  _sc_split() { _sc_d="$1"; _sc_tm="${2:-}"; _sc_pr="${3:-}"; _sc_x="${4:-}"; }

  # [rc12] every profile named by a row of FILE is set up (PRESENCE_<P>_CONFIGURED=1 in presence.conf); no presence.conf =
  # nothing to compare with (left to the presence script)
  _sc_profiles_set_up() {
    _sc_pc=/mnt/config/presence.conf
    [ -r "$_sc_pc" ] || return 0
    for _sc_pp in $(sed -n 's/^SCHEDULE_[0-9]*="[^ ]* [^ ]* \([a-z]*\)"$/\1/p' "$1" | sort -u); do
      _sc_up=$(printf '%s' "$_sc_pp" | tr 'a-z' 'A-Z')
      grep -q "^PRESENCE_${_sc_up}_CONFIGURED=\"\{0,1\}1\"\{0,1\}\$" "$_sc_pc" || return 1
    done
    return 0
  }

  case "$F_cmd" in

    schedules_info)
      sh /mnt/scripts/schedules.sh info
    ;;

    schedules_save)
      _sc_c=/mnt/config/schedules.conf
      _sc_t="$_sc_c.tmp.$$"
      _sc_en=0
      case "${F_sch_enable:-0}" in 1|on|true|yes) _sc_en=1 ;; esac
      {
        echo "# Schedules (P36-02): written by Settings -> System -> Schedules; see config/schedules.conf.dist"
        echo "SCHEDULES_ENABLE=$_sc_en"
      } > "$_sc_t" 2>/dev/null
      _sc_n=0; _sc_i=1
      while [ "$_sc_i" -le 16 ]; do
        eval "_sc_row=\${F_sch_$_sc_i:-}"
        _sc_i=$((_sc_i + 1))
        [ -n "$_sc_row" ] || continue
        case "$_sc_row" in *[!\ A-Za-z0-9:,]*) _sc_n=-1; break ;; esac
        _sc_n=$((_sc_n + 1))
        # the days of the UI are digits ("135"): the table wants a comma list
        set -f; _sc_split $_sc_row; set +f
        [ -z "$_sc_x" ] || { _sc_n=-1; break; }
        case "$_sc_d" in
          [1-7]*[1-7]|[1-7])
            case "$_sc_d" in *[!1-7]*) ;; *)
              _sc_dd=""; _sc_rest="$_sc_d"
              while [ -n "$_sc_rest" ]; do _sc_dd="${_sc_dd:+$_sc_dd,}${_sc_rest%"${_sc_rest#?}"}"; _sc_rest="${_sc_rest#?}"; done
              _sc_d="$_sc_dd" ;;
            esac ;;
        esac
        echo "SCHEDULE_$_sc_n=\"$_sc_d $_sc_tm $_sc_pr\"" >> "$_sc_t"
      done
      if [ "$_sc_n" -lt 0 ]; then
        rm -f "$_sc_t"
        json_body_err "INVALID_VALUE" "A schedule row holds characters that are not allowed."
      elif ! _sc_why="$(sh /mnt/scripts/schedules.sh check "$_sc_t" 2>/dev/null)"; then
        rm -f "$_sc_t"
        json_body_err "INVALID_VALUE" "Schedules refused (${_sc_why:-invalid}): days, a HH:MM time, a known profile, 16 rows at most."
      elif ! _sc_profiles_set_up "$_sc_t"; then
        # [rc12] a row for a profile never set up (PRESENCE_<P>_CONFIGURED=0) was saved, then refused at its time with
        # nothing shown (found on IPCAM1, 2026-12-12: "away fire refused", profile_not_configured)
        rm -f "$_sc_t"
        json_body_err "PROFILE_NOT_SET_UP" "A schedule uses a presence profile that is not set up yet: set it up first in the Presence card."
      elif mv -f "$_sc_t" "$_sc_c"; then
        sync
        sh /mnt/scripts/schedules.sh apply >/dev/null 2>&1 || true
        # the profile of the current period: the presence script can take a few seconds, the answer does not wait
        ( sh /mnt/scripts/schedules.sh now </dev/null >/dev/null 2>&1 & )
        json_body_ok "Schedules saved."
      else
        rm -f "$_sc_t"
        json_body_err "WRITE_FAILED" "Cannot write config/schedules.conf (SD card?)."
      fi
    ;;

  esac
