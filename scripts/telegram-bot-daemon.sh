#!/bin/sh

CURL="/mnt/bin/curl"
LASTUPDATEFILE="/tmp/last_update_id"
TELEGRAM="/mnt/bin/telegram"
# the JSON answers are read with scripts/jsonflat.awk (audit 2026-11-06 S1: no jq in the flash image any more)
JSONFLAT="${JSONFLAT:-/mnt/scripts/jsonflat.awk}"

. /mnt/config/telegram.conf
[ -z "$apiToken" ] && echo "api token not configured yet" && exit 1
[ -z "$userChatId" ] && echo "chat id not configured yet" && exit 1

# Performance tuning:
# - Use Telegram long polling to avoid tight request loops.
# - Add configurable sleep/backoff to keep CPU usage predictable.
TELEGRAM_LONG_POLL_TIMEOUT_SECONDS="${TELEGRAM_LONG_POLL_TIMEOUT_SECONDS:-25}"
TELEGRAM_IDLE_SLEEP_SECONDS="${TELEGRAM_IDLE_SLEEP_SECONDS:-5}"
TELEGRAM_ERROR_BACKOFF_SECONDS="${TELEGRAM_ERROR_BACKOFF_SECONDS:-5}"

sendShot() {
  # getimage (2.x) or the picture tc100_rtsp keeps (Linux 6.6)
  . /mnt/scripts/common_functions.sh
  take_snapshot "/tmp/telegram_image.jpg" &&\
  "$TELEGRAM" p "/tmp/telegram_image.jpg"
  rm -f "/tmp/telegram_image.jpg"
}

sendMem() {
  "$TELEGRAM" m "$(free -k | awk '/^Mem/ {print "Mem: used "$3" free "$4} /^Swap/ {print "Swap: used "$3}')"
}

detectionOn() {
  . /mnt/scripts/common_functions.sh
  motion_detection on && "$TELEGRAM" m "Motion detection started"
}

detectionOff() {
  . /mnt/scripts/common_functions.sh
  motion_detection off && "$TELEGRAM" m "Motion detection stopped"
}

# [rc10-predeploy] /privacy30 leaves a token in PRIV_TIMER; its timer ends the privacy only while the token is still its own: a later
# /privacy, /privacy_off or /privacy30 takes the token away (an earlier timer no longer ends a privacy asked after it)
PRIV_TIMER=/tmp/.tg_privacy_timer
privacyOn() {
  rm -f "$PRIV_TIMER" 2>/dev/null
  /mnt/controlscripts/privacy start >/dev/null 2>&1 && {
    sh /mnt/scripts/presence-mode.sh manual >/dev/null 2>&1 || true
    if [ "${1:-0}" -gt 0 ] 2>/dev/null; then
      _pt="$$-$(date +%s 2>/dev/null)-$1"
      echo "$_pt" > "$PRIV_TIMER" 2>/dev/null
      ( sleep $(($1 * 60)); _c=; read -r _c < "$PRIV_TIMER" 2>/dev/null
        [ "$_c" = "$_pt" ] || exit 0
        rm -f "$PRIV_TIMER"; /mnt/controlscripts/privacy stop >/dev/null 2>&1; sh /mnt/scripts/presence-mode.sh manual >/dev/null 2>&1 || true ) </dev/null >/dev/null 2>&1 &
      "$TELEGRAM" m "Privacy mode enabled for $1 min"
    else
      "$TELEGRAM" m "Privacy mode enabled"
    fi
  }
}

privacyOff() {
  rm -f "$PRIV_TIMER" 2>/dev/null
  /mnt/controlscripts/privacy stop >/dev/null 2>&1 && {
    sh /mnt/scripts/presence-mode.sh manual >/dev/null 2>&1 || true
    "$TELEGRAM" m "Privacy mode disabled"
  }
}

snoozeAlerts() {
  _m="${1:-10}"
  _up=0; [ -r /proc/uptime ] && read -r _up _ < /proc/uptime
  _now="${_up%.*}"; case "$_now" in ''|*[!0-9]*) _now=0 ;; esac
  echo "$((_now + _m * 60))" > /tmp/.notify_snooze_until 2>/dev/null
  "$TELEGRAM" m "Alerts snoozed for ${_m} min"
}

soundSiren() {
  # [rc10-predeploy] the custom siren of Settings -> Sounds first, as the Siren button and MQTT (sound_path)
  _sf="$( . /mnt/scripts/common_functions.sh >/dev/null 2>&1; sound_path siren )"
  if [ -n "$_sf" ] && [ -s "$_sf" ] && [ -x /mnt/scripts/speaker-play.sh ]; then
    /mnt/scripts/speaker-play.sh "$_sf" 90 >/dev/null 2>&1 &
    "$TELEGRAM" m "Siren triggered"
  else
    "$TELEGRAM" m "Siren unavailable"
  fi
}

applyPresence() {
  if sh /mnt/scripts/presence-mode.sh apply "$1" >/dev/null 2>&1; then
    "$TELEGRAM" m "Presence mode: $1"
  else
    "$TELEGRAM" m "Presence mode $1 failed"
  fi
}

respond() {
  case $1 in
    /mem) sendMem;;
    /shot) sendShot;;
    /on) detectionOn;;
    /off) detectionOff;;
    /privacy) privacyOn 0;;
    /privacy30) privacyOn 30;;
    /privacy_off) privacyOff;;
    /snooze|/snooze10) snoozeAlerts 10;;
    /siren) soundSiren;;
    /present) applyPresence present;;
    /away) applyPresence away;;
    /night) applyPresence night;;
    /help|/start) "$TELEGRAM" m "Commands: /shot /mem /on /off /privacy /privacy30 /privacy_off /snooze10 /siren /present /away /night";;
    *) "$TELEGRAM" m "Unknown command '$1'. Send /help for commands."
  esac
}

readNext() {
  lastUpdateId="$(cat "$LASTUPDATEFILE" 2>/dev/null || echo "0")"
  maxTime=$((TELEGRAM_LONG_POLL_TIMEOUT_SECONDS + 10))
  "$CURL" -s --connect-timeout 5 --max-time "$maxTime" -X GET \
    "https://api.telegram.org/bot$apiToken/getUpdates?offset=$lastUpdateId&limit=1&timeout=$TELEGRAM_LONG_POLL_TIMEOUT_SECONDS&allowed_updates=message"
}

markAsRead() {
  nextId=$(($1 + 1))
  echo "$nextId" > "$LASTUPDATEFILE"
}

# tg_parse JSON: ok, chatId, cmd, updateId, username, firstName of the first update of a getUpdates answer, read from
# the lines of jsonflat.awk ("path TAB type TAB value"); no eval of anything from the network. 1 = not ok / not JSON.
tg_parse() {
  _tab=$(printf '\t')
  ok=; chatId=; cmd=; updateId=; username=; firstName=
  while IFS="$_tab" read -r _p _t _v; do
    case "$_p" in
      .ok) ok=$_v ;;
      '.result[0].update_id') updateId=$_v ;;
      '.result[0].message.chat.id') chatId=$_v ;;
      '.result[0].message.text') cmd=$_v ;;
      '.result[0].message.from.username') username=$_v ;;
      '.result[0].message.from.first_name') firstName=$_v ;;
    esac
  done <<EOF
$(printf '%s' "$1" | LC_ALL=C awk -f "$JSONFLAT" 2>/dev/null)
EOF
  [ "$ok" = true ]
}

main() {
  json="$(readNext)" || return 2

  tg_parse "$json" || return 1
  [ -z "$chatId" ] && return 0 # no new updates

  if [ "$chatId" != "$userChatId" ]; then
    "$TELEGRAM" m "Unauthorized chat: $chatId\nUser: $username($firstName)\nMsg: $cmd"
  else
    respond "$cmd"
  fi

  markAsRead "$updateId"
}

while true; do
  main >/dev/null 2>&1
  rc=$?
  if [ "$rc" -eq 0 ]; then
    sleep "$TELEGRAM_IDLE_SLEEP_SECONDS"
  else
    sleep "$TELEGRAM_ERROR_BACKOFF_SECONDS"
  fi
done;
