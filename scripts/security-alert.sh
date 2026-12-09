#!/bin/sh
# security-alert.sh — active security alerts (P36-06, off by default: NOTIFY_SECURITY=1 in /mnt/config/notify.conf).
#
# One notify.sh event "security" (Telegram / Ntfy / webhook, whatever is configured) and one MQTT event
# {"type":"security",...} when
#   * an address got locked out after repeated wrong logins: src/httpfront (port 80) and src/httpsd (tc100-httpsd,
#     the HTTPS front) each write ONE line when they lock an address, "<front>: login failures, a.b.c.d locked out for ...",
#     to /tmp/log/httpfront.log and (stderr of the HTTPS front) /tmp/logs/https-server.log. The fronts spawn nothing:
#     this script, a housekeeper job every 60 s, reads the new lines (a line cursor per log, no fork when nothing is new);
#   * the web password, the update signature policy or the API token changed (the CGI paths call "change KIND").
# A message holds the address or the name of what changed: never a password, token, user name or value.
#
#   security-alert.sh watch            one pass over the two logs (housekeeper job "security-alert")
#   security-alert.sh arm              put the cursors at the end of the logs (when the switch is turned on: old locks are not replayed)
#   security-alert.sh change KIND      KIND = password | update_policy | api_token_create | api_token_revoke
#
# Rate limits: one alert per address per SA_LOCK_S (300 s, the lock period), at most SA_MAX_HOUR (6) lock alerts an hour
# in all; changes: at most SA_MAX_HOUR an hour too (separate bucket). Both counters live in RAM (SA_STATE).

SA_CONF="${NOTIFY_CONF:-/mnt/config/notify.conf}"
SA_STATE="${SA_STATE:-/tmp/security-alert}"
SA_NOTIFY="${SA_NOTIFY:-/mnt/scripts/notify.sh}"
SA_MQTT="${SA_MQTT:-/mnt/scripts/mqtt-bridge.sh}"
SA_LOGS="${SA_LOGS:-/tmp/log/httpfront.log /tmp/logs/https-server.log}"
SA_LOCK_S="${SA_LOCK_S:-300}"
SA_MAX_HOUR="${SA_MAX_HOUR:-6}"

# 0 = off (default), 1 = on; only the exact key, quotes allowed
sa_on() {
  _sa_v=0
  [ -r "$SA_CONF" ] || return 1
  while IFS= read -r _sa_l || [ -n "$_sa_l" ]; do
    case "$_sa_l" in NOTIFY_SECURITY=*) _sa_v="${_sa_l#*=}" ;; esac
  done < "$SA_CONF"
  case "$_sa_v" in 1|\"1\"|\'1\') return 0 ;; esac
  return 1
}

sa_now() {
  _sa_n=0
  [ -r "${SA_UPTIME:-/proc/uptime}" ] && read -r _sa_n _ < "${SA_UPTIME:-/proc/uptime}"
  _sa_n="${_sa_n%.*}"
  case "$_sa_n" in ''|*[!0-9]*) _sa_n=0 ;; esac
}

# sa_budget BUCKET: succeeds (and counts) while fewer than SA_MAX_HOUR alerts went out in the current hour
sa_budget() {
  sa_now
  _sa_ws=0; _sa_wc=0
  [ -r "$SA_STATE/hour.$1" ] && read -r _sa_ws _sa_wc < "$SA_STATE/hour.$1"
  case "$_sa_ws" in ''|*[!0-9]*) _sa_ws=0 ;; esac
  case "$_sa_wc" in ''|*[!0-9]*) _sa_wc=0 ;; esac
  if [ "$_sa_ws" -gt "$_sa_n" ] || [ $((_sa_n - _sa_ws)) -ge 3600 ]; then _sa_ws=$_sa_n; _sa_wc=0; fi
  [ "$_sa_wc" -lt "$SA_MAX_HOUR" ] || return 1
  echo "$_sa_ws $((_sa_wc + 1))" > "$SA_STATE/hour.$1" 2>/dev/null
  return 0
}

# sa_send KIND DETAIL MESSAGE: notify.sh + MQTT event; KIND and DETAIL are fixed words or an address (checked by the callers)
sa_send() {
  if [ -n "${SA_SYNC:-}" ]; then
    sh "$SA_NOTIFY" security "$3" </dev/null >/dev/null 2>&1
  else
    ( sh "$SA_NOTIFY" security "$3" ) </dev/null >/dev/null 2>&1 &
  fi
  sa_now
  if [ -x "$SA_MQTT" ] || [ -n "${SA_SYNC:-}" ]; then
    if [ -n "${SA_SYNC:-}" ]; then
      "$SA_MQTT" publish event "{\"type\":\"security\",\"reason\":\"$1\",\"detail\":\"$2\",\"ts\":$_sa_n}" 0 </dev/null >/dev/null 2>&1
    else
      ( "$SA_MQTT" publish event "{\"type\":\"security\",\"reason\":\"$1\",\"detail\":\"$2\",\"ts\":$_sa_n}" 0 ) </dev/null >/dev/null 2>&1 &
    fi
  fi
}

sa_lock_line() {
  # $1 = a log line; "...login failures, a.b.c.d locked out for ..." -> alert (rate limited)
  case "$1" in *"login failures, "*" locked out for "*) ;; *) return 0 ;; esac
  _sa_r="${1#*login failures, }"; _sa_ip="${_sa_r%% *}"
  case "$_sa_ip" in ''|*[!0-9.]*|*.*.*.*.*) return 0 ;; esac
  case "$_sa_ip" in *.*.*.*) ;; *) return 0 ;; esac
  sa_now
  _sa_last=0
  [ -r "$SA_STATE/ip.$_sa_ip" ] && read -r _sa_last < "$SA_STATE/ip.$_sa_ip"
  case "$_sa_last" in ''|*[!0-9]*) _sa_last=0 ;; esac
  if [ "$_sa_last" -gt 0 ] && [ "$_sa_n" -ge "$_sa_last" ] && [ $((_sa_n - _sa_last)) -lt "$SA_LOCK_S" ]; then return 0; fi
  sa_budget lock || return 0
  echo "$_sa_n" > "$SA_STATE/ip.$_sa_ip" 2>/dev/null
  sa_send lockout "$_sa_ip" "Login lockout: $_sa_ip was locked out for $((SA_LOCK_S / 60)) min after repeated wrong logins"
}

# sa_pass MODE: one pass over the logs. MODE watch: alert on the new lines; arm: only move the cursors
sa_pass() {
  _sa_on=0; [ "$1" = watch ] && sa_on && _sa_on=1
  mkdir -p "$SA_STATE" 2>/dev/null
  for _sa_f in $SA_LOGS; do
    _sa_k="${_sa_f##*/}"
    [ -r "$_sa_f" ] || { rm -f "$SA_STATE/cur.$_sa_k" 2>/dev/null; continue; }
    _sa_cur=-1
    [ -r "$SA_STATE/cur.$_sa_k" ] && read -r _sa_cur < "$SA_STATE/cur.$_sa_k"
    case "$_sa_cur" in ''|*[!0-9]*) _sa_cur=-1 ;; esac
    # no cursor: a log of this boot is read from its first line (watch), at the end for arm (old locks are not replayed)
    [ "$_sa_cur" -ge 0 ] || { [ "$1" = arm ] && _sa_cur=999999999 || _sa_cur=0; }
    _sa_i=0
    while IFS= read -r _sa_line || [ -n "$_sa_line" ]; do
      _sa_i=$((_sa_i + 1))
      [ "$_sa_i" -gt "$_sa_cur" ] || continue
      [ "$_sa_on" = 1 ] && sa_lock_line "$_sa_line"
    done < "$_sa_f"
    # a log that shrank (log-cap keeps its last lines): the cursor follows
    echo "$_sa_i" > "$SA_STATE/cur.$_sa_k" 2>/dev/null
  done
}

# sa_change KIND: the web password / the update signature policy / the API token changed (fixed texts, never a value)
sa_change() {
  sa_on || return 0
  case "$1" in
    password) _sa_m="The web password was changed" ;;
    update_policy) _sa_m="The firmware update signature policy was changed" ;;
    api_token_create) _sa_m="An API token was created" ;;
    api_token_revoke) _sa_m="The API token was revoked" ;;
    *) return 0 ;;
  esac
  mkdir -p "$SA_STATE" 2>/dev/null
  sa_budget change || return 0
  sa_send "$1" "" "$_sa_m"
}

case "${0##*/}" in
  security-alert.sh)
    case "$1" in
      watch) sa_pass watch ;;
      arm) sa_pass arm ;;
      change) sa_change "$2" ;;
      *) echo "usage: $0 watch | arm | change password|update_policy|api_token_create|api_token_revoke" >&2; exit 2 ;;
    esac ;;
esac
