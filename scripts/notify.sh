#!/bin/sh
# scripts/notify.sh — Multi-channel notification dispatcher (Webhook, Ntfy, Telegram)
# Usage: notify.sh <event_type> <message> [snapshot_path] [detail] [cooldown_key]
#
# Item 34 of the implementer list (pictures out of the camera on a serious alert, so that they survive a camera torn
# down or a card taken out):
#   - an event that brings no picture (tamper) gets a fresh one when NOTIFY_ATTACH_SNAPSHOT=1;
#   - NOTIFY_BURST=N (0-5, default 0): for the events of NOTIFY_BURST_EVENTS (default "tamper"), N more fresh pictures,
#     one a second, to the picture channels (Ntfy, Telegram);
#   - NOTIFY_UPLOAD_URL (http(s)://, a WebDAV folder or a pre-signed upload address; empty = off): every picture of
#     the alert is also sent there with an HTTP PUT, as <host>_<date>_<n>.jpg (NOTIFY_UPLOAD_AUTH = "user:password"
#     for curl -u, optional). NOTIFY_UPLOAD_SIGV4="aws:amz:REGION:s3" (P36-07): an S3 / MinIO bucket instead, the PUT
#     signed with AWS Signature Version 4 (tc100-fetch --aws-sigv4, NOTIFY_UPLOAD_AUTH = "ACCESS_KEY:SECRET_KEY").
#   - WEBHOOK_ATTACH_IMAGE=1 (default 0): the webhook is sent as multipart/form-data (fields hostname, event, message,
#     timestamp + the part "image", the picture of the alert = the best shot when motion_best_shot=1) instead of JSON,
#     for Node-RED, n8n or a small receiver feeding a local vision model. Without a picture it stays the JSON POST.
#   - NOTIFY_CLIP=1 (default 0, roadmap 3.5.0 R3): after a motion alert, a 3-5 s MP4 of the H.264 sub stream (640x360,
#     no re-encoding: tc100_rtsp cuts it from its GOP cache and the live frames, src/tc100rtsp/clip.c) follows as a second
#     message, about 5 s later, to Telegram (sendVideo) and to the webhook when it takes pictures (WEBHOOK_ATTACH_IMAGE=1:
#     multipart part "clip", video/mp4). Not to Ntfy (owner's decision of 2026-12-07). At most one clip every
#     NOTIFY_CLIP_MIN_S seconds (60-3600, default 60); the clip lives in /tmp/clips (RAM) and is removed after the send.

NOTIFY_CONF="${NOTIFY_CONF:-/mnt/config/notify.conf}"
[ -f "$NOTIFY_CONF" ] || exit 0

# Defaults
WEBHOOK_ENABLE=0
WEBHOOK_URL=""
WEBHOOK_METHOD="POST"
WEBHOOK_ATTACH_IMAGE=0
NTFY_ENABLE=0
NTFY_URL="https://ntfy.sh"
NTFY_TOPIC=""
NTFY_PRIORITY="default"
NTFY_AUTH=""
TELEGRAM_NOTIFY_ENABLE=0
NOTIFY_ATTACH_SNAPSHOT=1
NOTIFY_COOLDOWN_SECONDS=15
NOTIFY_EVENTS="motion sound tamper"
NOTIFY_BURST=0
NOTIFY_BURST_EVENTS="tamper"
NOTIFY_UPLOAD_URL=""
NOTIFY_UPLOAD_AUTH=""
NOTIFY_UPLOAD_SIGV4=""
NOTIFY_CLIP=0
NOTIFY_CLIP_MIN_S=60
NOTIFY_SECURITY=0
NOTIFY_SIREN_AWAY=0

# shellcheck disable=SC1090
. "$NOTIFY_CONF" 2>/dev/null || exit 0

# [rc10-predeploy] Away siren (NOTIFY_SIREN_AWAY=1, off by default): it only needs the speaker, so it runs before the channel, event
# filter and presence-notification gates below (in rc9 and the first rc10 build it sat after them: no channel on, motion not in NOTIFY_EVENTS
# or an Away profile without notifications = no siren, silently). Motion + PRESENCE_MODE=away; at most one every
# NOTIFY_SIREN_COOLDOWN s (default 60); held by a snooze (Telegram /snooze10). Sound: a custom siren of Settings -> Sounds
# first, as sound_path (scripts/common_functions.sh), then the built-in one.
if [ "$1" = motion ] && [ "${NOTIFY_SIREN_AWAY:-0}" = 1 ]; then
  _sr_pc="${NOTIFY_PRESENCE_CONF:-/mnt/config/presence.conf}"
  _sr_mode=""
  [ -r "$_sr_pc" ] && _sr_mode="$(sed -n 's/^PRESENCE_MODE=//p' "$_sr_pc" 2>/dev/null | head -n 1 | tr -d '"'\'' ')"
  if [ "$_sr_mode" = away ]; then
    _sr_up=0; _sr_upf="${NOTIFY_UPTIME:-/proc/uptime}"
    [ -r "$_sr_upf" ] && read -r _sr_up _ < "$_sr_upf"
    _sr_now="${_sr_up%.*}"; case "$_sr_now" in ''|*[!0-9]*) _sr_now=0 ;; esac
    _sr_dir="${NOTIFY_STATE_DIR:-/tmp}"
    _sr_ok=1
    _sr_v=0; [ -r "$_sr_dir/.notify_snooze_until" ] && read -r _sr_v < "$_sr_dir/.notify_snooze_until" 2>/dev/null
    case "$_sr_v" in ''|*[!0-9]*) _sr_v=0 ;; esac
    [ "$_sr_v" -gt "$_sr_now" ] && _sr_ok=0
    _sr_cd="${NOTIFY_SIREN_COOLDOWN:-60}"; case "$_sr_cd" in ''|*[!0-9]*) _sr_cd=60 ;; esac
    _sr_v=; [ -r "$_sr_dir/.notify_siren.last" ] && read -r _sr_v < "$_sr_dir/.notify_siren.last" 2>/dev/null
    case "$_sr_v" in ''|*[!0-9]*) ;; *) [ $((_sr_now - _sr_v)) -lt "$_sr_cd" ] && [ "$_sr_now" -ge "$_sr_v" ] && _sr_ok=0 ;; esac
    if [ "$_sr_ok" = 1 ]; then
      _sr_f=
      for _sr_c in "${NOTIFY_SOUNDS_SD:-/mnt/sd/tc100-3/sounds}/siren.pcm" /mnt/sounds/siren.alaw /mnt/sounds/siren.pcm; do
        [ -s "$_sr_c" ] && { _sr_f=$_sr_c; break; }
      done
      _sr_play="${NOTIFY_SPEAKER:-/mnt/scripts/speaker-play.sh}"
      if [ -n "$_sr_f" ] && [ -x "$_sr_play" ]; then
        echo "$_sr_now" > "$_sr_dir/.notify_siren.last" 2>/dev/null
        "$_sr_play" "$_sr_f" 90 </dev/null >/dev/null 2>&1 &
        logger -t notify "away siren: motion while Away" 2>/dev/null
      else
        logger -t notify "away siren: no siren sound or no speaker player" 2>/dev/null
      fi
    fi
  fi
fi

# Presence profiles can suppress outbound notifications without rewriting
# their channel settings or event filters. MQTT telemetry and event topics stay
# available to Home Assistant.
_presence_script="$PRESENCE_MODE_SCRIPT"
[ -n "$_presence_script" ] || _presence_script=/mnt/scripts/presence-mode.sh
# [p36-06] a security alert does not depend on the presence profile (wifi_qr still does: left as it was)
if [ "$1" != security ] && [ -r "$_presence_script" ]; then
  _presence_allowed="$(sh "$_presence_script" notifications 2>/dev/null)"
  [ "$_presence_allowed" = 0 ] && exit 0
fi

# Fast check: any channel enabled?
if [ "${WEBHOOK_ENABLE:-0}" != "1" ] && [ "${NTFY_ENABLE:-0}" != "1" ] && [ "${TELEGRAM_NOTIFY_ENABLE:-0}" != "1" ] && \
   [ -z "$NOTIFY_UPLOAD_URL" ]; then
  exit 0
fi

event_type="${1:-alert}"
message="${2:-TC100 Camera Alert}"
snapshot_path="$3"
detail="$4"

# Enrich motion alert message with active named zones and recent directional tripwire crossing (if enabled)
if [ "$event_type" = motion ]; then
  if [ -r /tmp/md_active_zones ]; then
    _az=""
    read -r _az < /tmp/md_active_zones 2>/dev/null
    _az="$(printf '%s' "$_az" | tr -cd 'A-Za-z0-9,_-')"
    [ -n "$_az" ] && message="$message [$_az]"
  fi
  if [ -r /tmp/md_tripwire ]; then
    _tw_d=""; _tw_t=0
    read -r _tw_d _tw_t _ < /tmp/md_tripwire 2>/dev/null
    _tw_now=$(date +%s 2>/dev/null || echo 0)
    case "$_tw_t" in ''|*[!0-9]*) _tw_t=0 ;; esac
    case "$_tw_d" in
      in|out) [ "$_tw_now" -gt 0 ] && [ $((_tw_now - _tw_t)) -le 10 ] && message="$message [tripwire:$_tw_d]" ;;
    esac
  fi
fi

# Check event filter. [qrwifi-3.5] wifi_qr (a QR code replaced a working Wi-Fi network, scripts/qr-wifi.sh) is a security
# event: it is always sent when a channel is on, and never with a picture (the picture would show the code, the password).
# [p36-06] security (lockout of an address, password / policy / token change, scripts/security-alert.sh) goes out only with
# NOTIFY_SECURITY=1 (off by default), whatever NOTIFY_EVENTS says; its sender already rate limits it.
case " $NOTIFY_EVENTS wifi_qr " in
  *" $event_type "*) ;;
  *) if [ "$event_type" = security ] && [ "$NOTIFY_SECURITY" = 1 ]; then :; else exit 0; fi ;;
esac
[ "$event_type" = security ] && [ "$NOTIFY_SECURITY" != 1 ] && exit 0

# Read current uptime for cooldown check
_up=0
_upf="${NOTIFY_UPTIME:-/proc/uptime}"	# NOTIFY_UPTIME: tests only (a fresh CI runner has a small uptime)
[ -r "$_upf" ] && read -r _up _ < "$_upf"
now_s="${_up%.*}"
case "$now_s" in ''|*[!0-9]*) now_s=0 ;; esac

# Optional snooze window (e.g. Telegram /snooze10): suppresses non-security alerts until the uptime deadline
_snooze_file="${NOTIFY_STATE_DIR:-/tmp}/.notify_snooze_until"
if [ "$event_type" != security ] && [ -r "$_snooze_file" ]; then
  _sn_until=0; read -r _sn_until < "$_snooze_file" 2>/dev/null
  case "$_sn_until" in ''|*[!0-9]*) _sn_until=0 ;; esac
  if [ "$_sn_until" -gt "$now_s" ]; then
    exit 0
  else
    rm -f "$_snooze_file" 2>/dev/null
  fi
fi

# Cooldown per event type; $5 (optional, lower-case letters) gives one of its own inside the type: the alarm tone of
# the sound detection (sound ... alarm) is not hidden by the sound notification sent 2 s before it (AU-14). The event
# filter, the titles and the payloads still use the type.
cooldown_key="$event_type"
case "$5" in ''|*[!a-z]*) ;; *) cooldown_key="${event_type}_$5" ;; esac
cooldown_file="${NOTIFY_STATE_DIR:-/tmp}/.notify_${cooldown_key}.last"
if [ "$NOTIFY_COOLDOWN_SECONDS" -gt 0 ] 2>/dev/null && [ -r "$cooldown_file" ] && [ "$event_type" != security ]; then
  read -r last_s < "$cooldown_file" 2>/dev/null
  case "$last_s" in ''|*[!0-9]*) last_s=0 ;; esac
  if [ $((now_s - last_s)) -lt "$NOTIFY_COOLDOWN_SECONDS" ]; then
    exit 0
  fi
fi
echo "$now_s" > "$cooldown_file" 2>/dev/null || true

# Determine curl binary
CURL_BIN="${NOTIFY_CURL:-/mnt/bin/curl}"
_argv_auth=0	# DA-11: tc100-fetch (/mnt/bin/curl) takes a credential from TC100_FETCH_USER; a system curl only from -u
[ -x "$CURL_BIN" ] || { CURL_BIN="$(command -v curl 2>/dev/null)"; _argv_auth=1; }
TELEGRAM_BIN="${NOTIFY_TELEGRAM:-/mnt/bin/telegram}"
TMPD="${NOTIFY_STATE_DIR:-/tmp}"

# a fresh picture (tc100_rtsp's snapshot cache): $1 = file; NOTIFY_SNAPSHOT_CMD replaces it in the tests
_snap() {
  if [ -n "$NOTIFY_SNAPSHOT_CMD" ]; then $NOTIFY_SNAPSHOT_CMD "$1"; return; fi
  [ -r /mnt/scripts/common_functions.sh ] || return 1
  ( . /mnt/scripts/common_functions.sh && take_snapshot "$1" ) >/dev/null 2>&1
}

# Check snapshot availability; an event without one (tamper) gets a fresh one
has_snap=0
[ "$event_type" = wifi_qr ] && NOTIFY_ATTACH_SNAPSHOT=0 && snapshot_path=""
[ "$event_type" = security ] && NOTIFY_ATTACH_SNAPSHOT=0 && snapshot_path=""	# [p36-06] never a picture
if [ "${NOTIFY_ATTACH_SNAPSHOT:-1}" = "1" ]; then
  if [ -n "$snapshot_path" ] && [ -f "$snapshot_path" ]; then
    has_snap=1
  elif _snap "$TMPD/.notify-$event_type.jpg" && [ -s "$TMPD/.notify-$event_type.jpg" ]; then
    snapshot_path="$TMPD/.notify-$event_type.jpg"; has_snap=1
  fi
fi

# Hostname for messages
cam_name="tc100"
[ -r /proc/sys/kernel/hostname ] && read -r cam_name < /proc/sys/kernel/hostname
[ -n "$cam_name" ] || cam_name="tc100"

_ntfy_tags="camera"
case "$event_type" in
  motion) _ntfy_tags="camera,warning" ;;
  tamper) _ntfy_tags="camera,rotating_light" ;;
  sound)  _ntfy_tags="camera,loudspeaker" ;;
  security) _ntfy_tags="camera,lock" ;;
esac

# _cut N TEXT: TEXT cut to at most N bytes, never inside a UTF-8 character. tc100-fetch refuses (exit 2) a header line
# over 2 KB and a -u user:password over 250 bytes, and the output goes to /dev/null: a long message must be shortened here.
_cut() {
  _CUT_S="$2" LC_ALL=C awk -v n="$1" 'BEGIN {
    s = ENVIRON["_CUT_S"]; l = length(s)
    if (l > n) {
      c = ""; for (i = 128; i < 192; i++) c = c sprintf("%c", i)
      l = n; while (l > 0 && index(c, substr(s, l + 1, 1))) l--
      s = substr(s, 1, l)
    }
    printf "%s", s }'
}

# a credential tc100-fetch cannot take is refused once (a marker in the state dir), never sent
_long_cred() {
  _lc=$(printf '%s' "$2" | LC_ALL=C awk '{ print length($0) }')
  [ "${_lc:-0}" -gt "$1" ] 2>/dev/null || return 1
  if [ ! -e "$TMPD/.notify_credlong" ]; then
    : > "$TMPD/.notify_credlong" 2>/dev/null
    echo "notify: $3 is longer than $1 bytes, not used" >&2
    logger -t notify "$3 is longer than $1 bytes, not used" 2>/dev/null
  fi
  return 0
}

# Ntfy: $1 = picture file or "", $2 = message (no eval: the message is passed as one argument)
_ntfy() {
  [ "${NTFY_ENABLE:-0}" = "1" ] && [ -n "$NTFY_TOPIC" ] && [ -n "$CURL_BIN" ] || return 0
  _nu="${NTFY_URL%/}/${NTFY_TOPIC}"
  _ntitle=$(_cut 200 "[${cam_name}] ${event_type}")
  _nmsg=$(_cut 1500 "$2")
  _nauth="$NTFY_AUTH"
  if [ -n "$_nauth" ] && [ "$(printf '%s' "$_nauth" | LC_ALL=C awk '{ print length($0) }')" -gt 1800 ]; then
    _long_cred 1800 "$_nauth" NTFY_AUTH; return 0
  fi
  if [ -n "$1" ]; then
    "$CURL_BIN" -s -m 10 ${_nauth:+-H "Authorization: $_nauth"} -H "Title: $_ntitle" \
      -H "Priority: ${NTFY_PRIORITY:-default}" -H "Tags: $_ntfy_tags" -H "Filename: snapshot.jpg" -H "X-Message: $_nmsg" \
      -T "$1" "$_nu" >/dev/null 2>&1
  else
    "$CURL_BIN" -s -m 10 ${_nauth:+-H "Authorization: $_nauth"} -H "Title: $_ntitle" \
      -H "Priority: ${NTFY_PRIORITY:-default}" -H "Tags: $_ntfy_tags" -d "$_nmsg" "$_nu" >/dev/null 2>&1
  fi
}

# Telegram: $1 = picture file or "", $2 = message
_telegram() {
  [ "${TELEGRAM_NOTIFY_ENABLE:-0}" = "1" ] && [ -x "$TELEGRAM_BIN" ] || return 0
  if [ -n "$1" ]; then "$TELEGRAM_BIN" p "$1" >/dev/null 2>&1
  else "$TELEGRAM_BIN" m "[$cam_name] $event_type: $2" >/dev/null 2>&1; fi
}

# off-site copy (item 34): $1 = picture, $2 = its number in the alert
_stamp="$(date +%Y%m%d-%H%M%S 2>/dev/null || echo "$now_s")"
_upload() {
  case "$NOTIFY_UPLOAD_URL" in http://*|https://*) ;; *) return 0 ;; esac
  [ -n "$CURL_BIN" ] && [ -s "$1" ] || return 0
  _long_cred 250 "$NOTIFY_UPLOAD_AUTH" NOTIFY_UPLOAD_AUTH && return 0
  _up_u=; [ "$_argv_auth" = 1 ] && _up_u=$NOTIFY_UPLOAD_AUTH	# out of the process list (DA-11)
  TC100_FETCH_USER="$NOTIFY_UPLOAD_AUTH" "$CURL_BIN" -s -m 30 ${_up_u:+-u "$_up_u"} \
    ${NOTIFY_UPLOAD_SIGV4:+--aws-sigv4 "$NOTIFY_UPLOAD_SIGV4"} -T "$1" \
    "${NOTIFY_UPLOAD_URL%/}/${cam_name}_${_stamp}_${event_type}_$2.jpg" >/dev/null 2>&1
}

_upload_clip() {
  case "$NOTIFY_UPLOAD_URL" in http://*|https://*) ;; *) return 0 ;; esac
  [ -n "$CURL_BIN" ] && [ -s "$1" ] || return 0
  _long_cred 250 "$NOTIFY_UPLOAD_AUTH" NOTIFY_UPLOAD_AUTH && return 0
  _up_u=; [ "$_argv_auth" = 1 ] && _up_u=$NOTIFY_UPLOAD_AUTH	# out of the process list (DA-11)
  TC100_FETCH_USER="$NOTIFY_UPLOAD_AUTH" "$CURL_BIN" -s -m 45 ${_up_u:+-u "$_up_u"} \
    ${NOTIFY_UPLOAD_SIGV4:+--aws-sigv4 "$NOTIFY_UPLOAD_SIGV4"} -T "$1" \
    "${NOTIFY_UPLOAD_URL%/}/${cam_name}_${_stamp}_${event_type}.mp4" >/dev/null 2>&1
}

# webhook as multipart/form-data: $1 = file, $2 = part name, $3 = file name extension, $4 = its type, $5 = time limit (s).
# The body is built by hand (tc100-fetch has no -F): single-line values, CRLF, the file bytes as they are
_webhook_multipart() {
  _wb="tc100$(tr -d '-' < /proc/sys/kernel/random/uuid 2>/dev/null)$now_s$$"
  _wf="$TMPD/.notify-webhook-$$-$2.body"
  _wm="$(printf '%s' "$message" | tr '\r\n' '  ')"
  _wok=0
  # every step checked: a file gone meanwhile, a read error or a full /tmp leaves a broken body, which is not sent
  [ -s "$1" ] && {
    for _kv in "hostname=$cam_name" "event=$event_type" "message=$_wm" "timestamp=$now_s"; do
      printf -- '--%s\r\nContent-Disposition: form-data; name="%s"\r\n\r\n%s\r\n' "$_wb" "${_kv%%=*}" "${_kv#*=}"
    done &&
    printf -- '--%s\r\nContent-Disposition: form-data; name="%s"; filename="%s_%s.%s"\r\nContent-Type: %s\r\n\r\n' \
      "$_wb" "$2" "$cam_name" "$event_type" "$3" "$4" &&
    cat "$1" &&
    printf '\r\n--%s--\r\n' "$_wb"
  } > "$_wf" 2>/dev/null && _wok=1
  [ "$_wok" = 1 ] && "$CURL_BIN" -s -m "$5" -X POST -H "Content-Type: multipart/form-data; boundary=$_wb" \
    --data-binary "@$_wf" "$WEBHOOK_URL" >/dev/null 2>&1
  [ "$_wok" = 1 ] || logger -t notify "webhook $2 not sent: the request body could not be built" 2>/dev/null
  rm -f "$_wf"
}

# _mem_ok BYTES: MemAvailable leaves 8 MB once a request body of BYTES is built (NOTIFY_MEMINFO replaces /proc/meminfo
# in the tests); no MemAvailable line = yes
_mem_ok() {
  _ma=$(awk '/^MemAvailable:/ { print $2; exit }' "${NOTIFY_MEMINFO:-/proc/meminfo}" 2>/dev/null)
  case "$_ma" in ''|*[!0-9]*) return 0 ;; esac
  [ "$_ma" -ge $((8192 + $1 / 1024 + 1)) ]
}

# 1. Ntfy, 2. Telegram (the picture when there is one)
if [ "$has_snap" -eq 1 ]; then
  _ntfy "$snapshot_path" "$message" &
  _telegram "$snapshot_path" "$message" &
  _upload "$snapshot_path" 0 &
else
  _ntfy "" "$message" &
  _telegram "" "$message" &
fi

# 3. Webhook Dispatch (Generic HTTP POST JSON)
if [ "${WEBHOOK_ENABLE:-0}" = "1" ] && [ -n "$WEBHOOK_URL" ] && [ -n "$CURL_BIN" ]; then
  if [ "${WEBHOOK_ATTACH_IMAGE:-0}" = "1" ] && [ "$has_snap" -eq 1 ] && [ -s "$snapshot_path" ]; then
    _webhook_multipart "$snapshot_path" image jpg image/jpeg 20 &
  else
    # DA-09: JSON strings cannot hold a raw control byte: a tab or CR is a space, a newline "\n", the rest dropped
    _json_msg="$(printf '%s' "$message" | tr '\t\r' '  ' | tr -d '\000-\010\013-\037' | sed 's/\\/\\\\/g; s/"/\\"/g' | sed ':a;N;$!ba;s/\n/\\n/g')"
    _json_payload="{\"hostname\":\"$cam_name\",\"event\":\"$event_type\",\"message\":\"$_json_msg\",\"timestamp\":$now_s}"
    "$CURL_BIN" -s -m 10 -X "${WEBHOOK_METHOD:-POST}" -H "Content-Type: application/json" \
      -d "$_json_payload" "$WEBHOOK_URL" >/dev/null 2>&1 &
  fi
fi

# 4. Clip (roadmap 3.5.0 R3): asked from tc100_rtsp (/tmp/clip_request = seconds), answered in /tmp/clips (last.done:
#    "ok <bytes> <ms> <width> <height> <frames>" or "fail <reason>", then last.mp4). Telegram first, then the webhook, one
#    after the other (one copy of the clip in a request body at a time); a refused or late clip only leaves a log line.
#    The picture above never waits for it.
_clip_tg=0; _clip_wh=0; _clip_up=0
[ "${TELEGRAM_NOTIFY_ENABLE:-0}" = "1" ] && [ -x "$TELEGRAM_BIN" ] && _clip_tg=1
[ "${WEBHOOK_ENABLE:-0}" = "1" ] && [ -n "$WEBHOOK_URL" ] && [ "${WEBHOOK_ATTACH_IMAGE:-0}" = "1" ] && [ -n "$CURL_BIN" ] && _clip_wh=1
case "$NOTIFY_UPLOAD_URL" in http://?*|https://?*) [ -n "$CURL_BIN" ] && _clip_up=1 ;; esac
_clip_lock="$TMPD/.notify_clip.lock"
_clip_tok="$$-$now_s"
# the job owns the lock while its token is in it: a job whose lock was taken over (stale) touches nothing shared
_clip_owner() { _co=""; [ -r "$_clip_lock/owner" ] && read -r _co < "$_clip_lock/owner"; [ "$_co" = "$_clip_tok" ]; }
_clip_job() {
  _cd="${NOTIFY_CLIP_DIR:-/tmp/clips}"; _cr="${NOTIFY_CLIP_REQ:-/tmp/clip_request}"
  _cmine="$_cd/send-$$.mp4"	# claimed copy: tc100_rtsp's cleanup only removes last.mp4 (unclaimed, 120 s) and send-*.mp4 older than 10 min
  rm -f "$_cd/last.mp4" "$_cd/last.done"
  printf '4\n' > "$_cr.tmp" 2>/dev/null && mv -f "$_cr.tmp" "$_cr"
  _cw=0; _cst=""
  while [ "$_cw" -lt "${NOTIFY_CLIP_WAIT:-15}" ]; do
    sleep 1; _cw=$((_cw + 1))
    if [ -r "$_cd/last.done" ]; then
      read -r _cst _cb _cms _cvw _cvh _ < "$_cd/last.done"
      if _clip_owner; then
        [ "$_cst" = ok ] && mv -f "$_cd/last.mp4" "$_cmine" 2>/dev/null
        rm -f "$_cd/last.done"
      else _cst="lock-lost"; fi
      break
    fi
  done
  _cwhy="$_cb"	# [rc11] "fail <reason>": the reason was replaced by 0 below and the log said "fail 0"
  case "$_cwhy" in *[!a-z0-9-]*) _cwhy="" ;; esac
  case "$_cb" in ''|*[!0-9]*) _cb=0 ;; esac
  case "$_cms" in ''|*[!0-9]*) _cms=0 ;; esac
  if [ "$_cst" = ok ] && [ -s "$_cmine" ] && [ "$_cb" -le 2097152 ]; then
    # each request body is one more copy of the clip in RAM: built only while 8 MB stay free
    if [ "$_clip_tg" = 1 ]; then
      if _mem_ok "$_cb"; then "$TELEGRAM_BIN" v "$_cmine" "$(( (_cms + 500) / 1000 ))" "$_cvw" "$_cvh" >/dev/null 2>&1
      else logger -t notify "clip not sent to Telegram: less than 8 MB free" 2>/dev/null; fi
    fi
    if [ "$_clip_wh" = 1 ]; then
      if _mem_ok "$_cb"; then _webhook_multipart "$_cmine" clip mp4 video/mp4 30
      else logger -t notify "clip not sent to the webhook: less than 8 MB free" 2>/dev/null; fi
    fi
    if [ "$_clip_up" = 1 ]; then
      _upload_clip "$_cmine"
    fi
  else
    logger -t notify "clip not sent: ${_cst:-no answer from tc100_rtsp} ${_cwhy}" 2>/dev/null
  fi
  rm -f "$_cmine"
  if _clip_owner; then
    rm -f "$_cr" "$_cr.tmp" "$_clip_lock/owner"
    rmdir "$_clip_lock" 2>/dev/null
  fi
}
if [ "${NOTIFY_CLIP:-0}" = "1" ] && [ "$event_type" = motion ] && [ $((_clip_tg + _clip_wh + _clip_up)) -gt 0 ]; then
  _clip_min="${NOTIFY_CLIP_MIN_S:-60}"
  case "$_clip_min" in ''|*[!0-9]*) _clip_min=60 ;; esac
  [ "$_clip_min" -lt 60 ] && _clip_min=60
  _clip_last=0
  [ -r "$TMPD/.notify_clip.last" ] && read -r _clip_last < "$TMPD/.notify_clip.last"
  case "$_clip_last" in ''|*[!0-9]*) _clip_last=0 ;; esac
  # a lock left by a killed job (older than the interval + 5 min) does not block the clips for ever
  if [ -d "$_clip_lock" ] && [ $((now_s - _clip_last)) -ge $((_clip_min + 300)) ]; then
    rm -f "$_clip_lock/owner"; rmdir "$_clip_lock" 2>/dev/null
  fi
  if { [ "$_clip_last" -eq 0 ] || [ $((now_s - _clip_last)) -ge "$_clip_min" ]; } && mkdir "$_clip_lock" 2>/dev/null; then
    echo "$_clip_tok" > "$_clip_lock/owner"
    echo "$now_s" > "$TMPD/.notify_clip.last"
    _clip_job &
  fi
fi

# 5. Burst (item 34): more fresh pictures, one a second, for the serious events
_burst=0
case " $NOTIFY_BURST_EVENTS " in *" $event_type "*) _burst="${NOTIFY_BURST:-0}" ;; esac
case "$_burst" in ''|*[!0-9]*) _burst=0 ;; esac
[ "$event_type" = wifi_qr ] && _burst=0	# never a picture of the code
[ "$_burst" -gt 5 ] && _burst=5
_i=1
while [ "$_i" -le "$_burst" ]; do
  sleep 1
  _f="$TMPD/.notify-burst-$event_type-$_i.jpg"
  if _snap "$_f" && [ -s "$_f" ]; then
    _ntfy "$_f" "$message ($_i/$_burst)"
    _telegram "$_f" "$message ($_i/$_burst)"
    _upload "$_f" "$_i"
  fi
  rm -f "$_f"
  _i=$((_i + 1))
done
wait
exit 0
