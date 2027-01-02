#!/bin/sh
# The ONE reader of the Wi-Fi signal. Source it, then call (no fork):
#   wifi_signal_read [any]
# Sets WIFI_DBM   signal level in dBm (-110..-1), empty when unknown. The RTL8188FU driver reports -256 for "no
#                 reading" and 0 on an idle interface: both are "unknown", never a level.
#      WIFI_QUAL  link quality, a number (0-100 scale of the driver), empty when unknown
#      WIFI_IF    the interface the values come from
# Signal: the access point's averaged signal that wifi-quality.sh writes each minute from `iw station dump`
# ($WIFI_AVG_FILE, "<uptime s> <dBm>": the "beacon signal avg" of the access point, used while less than 3 minutes old;
# it agrees with the link rate, while iw's "signal avg" of rtl8xxxu can be far off), else the level of /proc/net/wireless.
# Reads wlan0 of /proc/net/wireless; "any" falls back to the first interface with a non-zero link quality (the idle
# AP interface wlan1 is all zeros). Returns 1 when no interface was found. Test hook: WIFI_PROC_FILE (a file instead
# of /proc/net/wireless).
# Used by wifi-quality.sh, mqtt-bridge.sh, www/cgi-bin/{dash,metrics,statelib}.cgi. Each caller decides how
# "unknown" is printed (JSON null, Prometheus: no sample).
_wifi_dbm_to_qual() {
  # Standard 0..100 quality approximation from dBm (-100 dBm -> 0, -50 dBm or better -> 100).
  _wdq=$(( ($1 + 100) * 2 ))
  [ "$_wdq" -lt 0 ] && _wdq=0
  [ "$_wdq" -gt 100 ] && _wdq=100
  WIFI_QUAL="$_wdq"
}
_wifi_read_avg() {
  _ws_avg="${WIFI_AVG_FILE:-/tmp/wifi-signal.avg}"
  [ -r "$_ws_avg" ] || return 1
  _ws_t=""; _ws_a=""; read -r _ws_t _ws_a < "$_ws_avg"
  _ws_u=0; read -r _ws_u _ws_r < "${WIFI_UPTIME_FILE:-/proc/uptime}" 2>/dev/null; _ws_u=${_ws_u%.*}
  case "$_ws_t" in ''|*[!0-9]*) return 1 ;; esac
  case "$_ws_a" in -[0-9]|-[0-9][0-9]|-10[0-9]|-110) ;; *) return 1 ;; esac
  [ $((_ws_u - _ws_t)) -ge 0 ] && [ $((_ws_u - _ws_t)) -le 180 ] || return 1
  WIFI_IF=wlan0; WIFI_DBM="$_ws_a"; _wifi_dbm_to_qual "$_ws_a"
  return 0
}
wifi_signal_read() {
  WIFI_DBM=""; WIFI_QUAL=""; WIFI_IF=""
  # Always prefer a fresh /tmp/wifi-signal.avg first so no caller opens /proc/net/wireless (WEXT-free).
  _wifi_read_avg && return 0
  # With "nl80211", also fall back to `iw dev wlan0 link` before ever touching /proc/net/wireless.
  if [ "${1:-}" = nl80211 ] && [ -z "${WIFI_PROC_FILE:-}" ]; then
    _ws_iw=/mnt/ext/bin/iw
    [ -x "$_ws_iw" ] || _ws_iw=$(command -v iw 2>/dev/null || true)
    if [ -n "$_ws_iw" ] && [ -d /sys/class/net/wlan0 ]; then
      _ws_sig=$("$_ws_iw" dev wlan0 link 2>/dev/null | sed -n 's/^[[:space:]]*signal:[[:space:]]*\(-[0-9]*\).*/\1/p' | head -n 1)
      case "$_ws_sig" in -[0-9]|-[0-9][0-9]|-10[0-9]|-110)
        WIFI_IF=wlan0; WIFI_DBM="$_ws_sig"; _wifi_dbm_to_qual "$_ws_sig"
        return 0 ;; esac
    fi
  fi
  _ws_src="${WIFI_PROC_FILE:-/proc/net/wireless}"
  [ -r "$_ws_src" ] || return 1
  while read -r _ws_if _ws_st _ws_lk _ws_lv _ws_rest; do
    case "$_ws_if" in *:) ;; *) continue ;; esac
    _ws_if="${_ws_if%:}"
    _ws_lk="${_ws_lk%%.*}"; _ws_lv="${_ws_lv%%.*}"
    case "$_ws_lk" in ''|*[!0-9]*) _ws_lk="" ;; esac
    if [ "$_ws_if" != wlan0 ]; then
      [ "$1" = any ] && [ -z "$WIFI_IF" ] && [ -n "$_ws_lk" ] && [ "$_ws_lk" -gt 0 ] || continue
    fi
    WIFI_IF="$_ws_if"; WIFI_QUAL="$_ws_lk"; WIFI_DBM=""
    case "$_ws_lv" in -[0-9]|-[0-9][0-9]|-10[0-9]|-110) WIFI_DBM="$_ws_lv" ;; esac
    [ "$_ws_if" = wlan0 ] && break
  done < "$_ws_src"
  [ -n "$WIFI_IF" ]
}
