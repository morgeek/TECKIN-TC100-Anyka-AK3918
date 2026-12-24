#!/bin/sh

. /mnt/scripts/event-logger.sh

CONFIG_FILE="/mnt/config/mqtt.conf"
LOGPATH="/tmp/log/mqtt-bridge.log"
STATE_FILE="/tmp/mqtt-bridge.state"
HEALTH_SLOW_CACHE_FILE="/tmp/mqtt-bridge.health-slow.cache"
CURL_BIN="/mnt/bin/curl"
JSONFLAT="${JSONFLAT:-/mnt/scripts/jsonflat.awk}"
LOCAL_STATE_CGI="/mnt/www/cgi-bin/state.cgi"
INTEGRATION_MANIFEST_STATE_FILE="/tmp/mqtt-bridge.integration-manifest.state"
STREAM_FIFO="/tmp/mqtt-bridge-sub.fifo"
stream_pid=""

. /mnt/scripts/common_functions.sh
. /mnt/scripts/wifi-signal.sh
# Live image tuning helpers (isp_tune_* functions, ISP_TUNE_KEYS).
[ -r /mnt/scripts/isp-tune.sh ] && . /mnt/scripts/isp-tune.sh

# Cached boot-time epoch from /proc/stat — read once, zero forks on every subsequent call.
BTIME=0
_load_btime()
{
  if [ -r /proc/stat ]; then
    while read -r _key _val _; do
      [ "$_key" = "btime" ] && BTIME="$_val" && break
    done < /proc/stat
  fi
  case "$BTIME" in ''|*[!0-9]*) BTIME=0 ;; esac
}

# Timestamp helper using uptime + btime, safely handling test sandboxes or missing /proc
_get_now_ts()
{
  [ "$BTIME" -gt 0 ] || _load_btime
  _gts_up=0
  if [ -r /proc/uptime ]; then
    read -r _gts_up _ < /proc/uptime
  fi
  _gts_now=$((BTIME + ${_gts_up%.*}))
  [ "${1:-}" = var ] || printf '%s' "$_gts_now"
}

json_escape()
{
  # Fast path: most values (hostnames, paths, profile names) have no special chars.
  # Optional $2=var stores result in JSON_ESCAPE_VAL without printing.
  _je_nl='
'
  _je_tab='	'
  case "$1" in
    *\\*|*'"'*|*"$_je_nl"*|*"$_je_tab"*) ;;
    *)
      JSON_ESCAPE_VAL="$1"
      [ "${2:-}" = var ] || printf '%s' "$JSON_ESCAPE_VAL"
      return
      ;;
  esac
  # Slow path: escape backslash, double-quote, newline, tab (no forks).
  _je="$1"
  _je_out=""
  while [ -n "$_je" ]; do
    case "$_je" in
      *\\*)
        _je_out="${_je_out}${_je%%\\*}\\\\"
        _je="${_je#*\\}"
        ;;
      *'"'*)
        _je_out="${_je_out}${_je%%\"*}\\\""
        _je="${_je#*\"}"
        ;;
      *"$_je_nl"*)
        _je_out="${_je_out}${_je%%"$_je_nl"*}\\n"
        _je="${_je#*"$_je_nl"}"
        ;;
      *"$_je_tab"*)
        _je_out="${_je_out}${_je%%"$_je_tab"*}\\t"
        _je="${_je#*"$_je_tab"}"
        ;;
      *)
        _je_out="${_je_out}${_je}"
        _je=""
        ;;
    esac
  done
  JSON_ESCAPE_VAL="$_je_out"
  [ "${2:-}" = var ] || printf '%s' "$JSON_ESCAPE_VAL"
}

sanitize_int_range()
{
  value="$1"
  min="$2"
  max="$3"
  fallback="$4"

  case "$value" in
    ''|*[!0-9]*) value="$fallback" ;;
  esac
  if [ "$value" -lt "$min" ]; then
    value="$min"
  fi
  if [ "$value" -gt "$max" ]; then
    value="$max"
  fi
  SANITIZE_INT_VAL="$value"
  [ "${5:-}" = var ] || echo "$value"
}

is_truthy_local()
{
  case "$1" in
    1|true|on|yes|enabled) return 0 ;;
    *) return 1 ;;
  esac
}

log_msg()
{
  if [ ! -d /tmp/log ]; then
    mkdir -p /tmp/log >/dev/null 2>&1 || true
  fi
  # Rotate at 64 KB, keep last 100 lines. This log lives on tmpfs (RAM); without
  # rotation it grew unbounded — the only daemon log that wasn't capped.
  if [ -f "$LOGPATH" ]; then
    _lm_sz="$(wc -c < "$LOGPATH" 2>/dev/null)"
    case "$_lm_sz" in ''|*[!0-9]*) _lm_sz=0 ;; esac
    if [ "$_lm_sz" -gt 65536 ]; then
      tail -n 100 "$LOGPATH" > "${LOGPATH}.tmp" 2>/dev/null \
        && mv "${LOGPATH}.tmp" "$LOGPATH" 2>/dev/null || true
    fi
  fi
  [ "$BTIME" -gt 0 ] || _load_btime
  read -r _up _ < /proc/uptime
  printf '%s %s\n' "$((BTIME + ${_up%.*}))" "$1" >> "$LOGPATH"
}

load_config()
{
  install_config "$CONFIG_FILE"
  # shellcheck disable=SC1090
  if [ -f "$CONFIG_FILE" ]; then
    . "$CONFIG_FILE"
  fi

  MQTT_ENABLE="${MQTT_ENABLE:-0}"
  # "load_config enabled" (the modes that leave when MQTT is off: publish, snapshot-event, discovery, startup,
  # health-cycle, run): return 1 here when it is off, before the broker search below (up to four pings and their DNS
  # queries at every motion, sound or day / night event, AU-22). With MQTT on nothing changes.
  if [ "${1:-}" = enabled ] && ! is_truthy_local "$MQTT_ENABLE"; then
    return 1
  fi
  MQTT_HOST="${MQTT_HOST:-}"

  # Plug & Play: Auto-detect MQTT broker if not configured. tc100-mqttd detects once, then hands the result to the
  # jobs it starts (MQTT_HOST_RESOLVED): no ping at every command.
  if [ -n "$MQTT_HOST_RESOLVED" ]; then
    MQTT_HOST="$MQTT_HOST_RESOLVED"
  elif [ -z "$MQTT_HOST" ] || [ "$MQTT_HOST" = "127.0.0.1" ] || [ "$MQTT_HOST" = "192.168.1.10" ]; then
    # Try common Home Assistant broker names
    for host in "homeassistant" "hassio" "home-assistant"; do
      if ping -c 1 -W 2 "$host" >/dev/null 2>&1; then
        MQTT_HOST="$host"
        log_msg "Auto-detected MQTT broker at: $MQTT_HOST"
        break
      fi
    done
    # Fallback to Gateway if still not found
    if [ -z "$MQTT_HOST" ] || [ "$MQTT_HOST" = "127.0.0.1" ]; then
      gw_ip="$(get_default_gateway)"
      if [ "$gw_ip" != "n/a" ] && [ "$gw_ip" != "0.0.0.0" ]; then
        if ping -c 1 -W 1 "$gw_ip" >/dev/null 2>&1; then
          # We don't assume the gateway IS the broker, but it's a better default than loopback in many IoT networks
          # However, let's stick to the config default if auto-detect fails
          [ -n "$MQTT_HOST" ] || MQTT_HOST="$(read_kv_config_value "$CONFIG_FILE" MQTT_HOST "127.0.0.1")"
        fi
      fi
    fi
  fi
  [ -n "$MQTT_HOST" ] || MQTT_HOST="127.0.0.1"
  sanitize_int_range "${MQTT_PORT:-1883}" 1 65535 1883 var; MQTT_PORT="$SANITIZE_INT_VAL"
  MQTT_USER="${MQTT_USER:-}"
  MQTT_PASSWORD="${MQTT_PASSWORD:-}"
  MQTT_CLIENT_ID="${MQTT_CLIENT_ID:-tc100-camera}"
  MQTT_TOPIC_ROOT="${MQTT_TOPIC_ROOT:-tc100/camera}"
  # Derive a unique MQTT identity from the hostname when the config is still at
  # a shipped default. Two cameras seeded from the same .dist would otherwise
  # share client id + topic root and collide in Home Assistant (one device,
  # two publishers fighting over the same topics). Naming the camera —
  # CAMERA1 vs CAMERA2 — is then the single action that separates them.
  case "$MQTT_CLIENT_ID" in
    ''|tc100-camera|teckin-tc100)
      _mb_host=""
      read -r _mb_host < /proc/sys/kernel/hostname 2>/dev/null || _mb_host=""
      # slug: lowercase, non [a-z0-9] -> '-', trim repeats/edges
      _mb_slug="$(printf '%s' "$_mb_host" | awk '{ print tolower($0) }' \
        | sed 's/[^a-z0-9]\{1,\}/-/g; s/^-//; s/-$//')"
      if [ -n "$_mb_slug" ]; then
        MQTT_CLIENT_ID="$_mb_slug"
        case "$MQTT_TOPIC_ROOT" in
          ''|tc100/camera|teckin/tc100)
            # The command topic is usually written out explicitly in mqtt.conf
            # ("<old-root>/command"), so moving only the root would leave the
            # camera PUBLISHING under its new root while still LISTENING on the
            # shared old one — every camera receiving every camera's commands.
            # Re-derive it too whenever it still matches a shipped default.
            case "$MQTT_TOPIC_COMMAND" in
              ''|"${MQTT_TOPIC_ROOT}/command"|tc100/camera/command|teckin/tc100/command)
                MQTT_TOPIC_COMMAND="${_mb_slug}/command"
                ;;
            esac
            MQTT_TOPIC_ROOT="$_mb_slug"
            ;;
        esac
      fi
      ;;
  esac
  MQTT_TOPIC_COMMAND="${MQTT_TOPIC_COMMAND:-}"
  sanitize_int_range "${MQTT_QOS:-0}" 0 2 0 var; MQTT_QOS="$SANITIZE_INT_VAL"
  sanitize_int_range "${MQTT_HEALTH_INTERVAL_SECONDS:-300}" 10 86400 300 var; MQTT_HEALTH_INTERVAL_SECONDS="$SANITIZE_INT_VAL"
  sanitize_int_range "${MQTT_HEALTH_SLOW_CACHE_TTL_SECONDS:-180}" 10 86400 180 var; MQTT_HEALTH_SLOW_CACHE_TTL_SECONDS="$SANITIZE_INT_VAL"
  sanitize_int_range "${MQTT_COMMAND_WAIT_SECONDS:-12}" 3 120 12 var; MQTT_COMMAND_WAIT_SECONDS="$SANITIZE_INT_VAL"
  MQTT_STREAM_ENABLE="${MQTT_STREAM_ENABLE:-1}"
  sanitize_int_range "${MQTT_STREAM_MAX_SECONDS:-300}" 30 3600 300 var; MQTT_STREAM_MAX_SECONDS="$SANITIZE_INT_VAL"
  sanitize_int_range "${MQTT_COMMAND_REPEAT_WINDOW_SECONDS:-20}" 0 600 20 var; MQTT_COMMAND_REPEAT_WINDOW_SECONDS="$SANITIZE_INT_VAL"
  sanitize_int_range "${MQTT_SUBSCRIBE_BACKOFF_INITIAL_SECONDS:-2}" 1 60 2 var; MQTT_SUBSCRIBE_BACKOFF_INITIAL_SECONDS="$SANITIZE_INT_VAL"
  sanitize_int_range "${MQTT_SUBSCRIBE_BACKOFF_MAX_SECONDS:-20}" 1 600 20 var; MQTT_SUBSCRIBE_BACKOFF_MAX_SECONDS="$SANITIZE_INT_VAL"
  sanitize_int_range "${MQTT_SUBSCRIBE_BACKOFF_MULTIPLIER:-2}" 1 5 2 var; MQTT_SUBSCRIBE_BACKOFF_MULTIPLIER="$SANITIZE_INT_VAL"
  # 1 = forge SUBSCRIBE packets and pipe them to nc (works on this firmware).
  # 0 = fall back to the legacy curl path, which times out here — see
  # subscribe_once_command_curl().
  MQTT_FORGE_SUBSCRIBE="${MQTT_FORGE_SUBSCRIBE:-1}"
  # 1 = hold one connection open and decode commands as they arrive (instant
  # commands, no lost QoS 0). 0 = legacy windowed subscribe, which only listens
  # ~MQTT_COMMAND_WAIT_SECONDS per cycle and drops anything sent in between.
  MQTT_PERSISTENT_SUBSCRIBE="${MQTT_PERSISTENT_SUBSCRIBE:-1}"
  # PINGREQ cadence for the persistent listener; must stay below the 60 s
  # keepalive announced in CONNECT or the broker will disconnect us.
  sanitize_int_range "${MQTT_KEEPALIVE_PING_SECONDS:-30}" 5 55 30 var; MQTT_KEEPALIVE_PING_SECONDS="$SANITIZE_INT_VAL"
  # How often the main loop checks the spool. Bounds command latency; the check
  # is a file test, so this is cheap.
  sanitize_int_range "${MQTT_SPOOL_POLL_SECONDS:-3}" 1 30 3 var; MQTT_SPOOL_POLL_SECONDS="$SANITIZE_INT_VAL"
  # PINGREQs before the listener recycles its connection (30 s x 120 = 1 h).
  # Each PINGRESP appends 2 bytes to the raw capture, so recycling bounds that
  # file instead of letting it grow without limit.
  sanitize_int_range "${MQTT_LISTENER_MAX_PINGS:-120}" 2 10000 120 var; MQTT_LISTENER_MAX_PINGS="$SANITIZE_INT_VAL"
  # 0 disables the MQTT "Live" camera entity in HA discovery. It publishes a
  # file PATH on snapshot/last_path while HA's MQTT camera expects image BYTES,
  # so the entity can never render; point HA at the RTSP/go2rtc stream instead.
  # Kept opt-in rather than removed.
  MQTT_HA_CAMERA_ENTITY_ENABLE="${MQTT_HA_CAMERA_ENTITY_ENABLE:-0}"
  MQTT_SNAPSHOT_ON_EVENT="${MQTT_SNAPSHOT_ON_EVENT:-0}"
  MQTT_HA_DISCOVERY_ENABLE="${MQTT_HA_DISCOVERY_ENABLE:-1}"
  MQTT_HA_DISCOVERY_PREFIX="${MQTT_HA_DISCOVERY_PREFIX:-homeassistant}"
  # 0 refuses the telnet, ftp and reboot commands that come over MQTT (the broker is trusted over clear TCP only)
  MQTT_ADMIN_CMDS="${MQTT_ADMIN_CMDS:-1}"
  POWER_ESTIMATE_ENABLE="${POWER_ESTIMATE_ENABLE:-0}"
  sanitize_int_range "${POWER_ESTIMATE_BASE_MW:-1700}" 500 10000 1700 var; POWER_ESTIMATE_BASE_MW="$SANITIZE_INT_VAL"
  sanitize_int_range "${POWER_ESTIMATE_CPU_SCALE_MW:-500}" 0 5000 500 var; POWER_ESTIMATE_CPU_SCALE_MW="$SANITIZE_INT_VAL"
  sanitize_int_range "${POWER_ESTIMATE_IR_LED_MW:-700}" 0 5000 700 var; POWER_ESTIMATE_IR_LED_MW="$SANITIZE_INT_VAL"
  POWER_SENSOR_PATH="${POWER_SENSOR_PATH:-auto}"

  if [ -z "$MQTT_TOPIC_COMMAND" ]; then
    MQTT_TOPIC_COMMAND="${MQTT_TOPIC_ROOT}/command"
  fi

  MQTT_HA_DISCOVERY_PREFIX="$(printf '%s' "$MQTT_HA_DISCOVERY_PREFIX" | sed 's#[^A-Za-z0-9._/-]##g; s#^/*##; s#/*$##')"
  [ -n "$MQTT_HA_DISCOVERY_PREFIX" ] || MQTT_HA_DISCOVERY_PREFIX="homeassistant"

  case "$POWER_SENSOR_PATH" in
    ''|auto)
      POWER_SENSOR_PATH="auto"
      ;;
    /*)
      POWER_SENSOR_PATH="$(printf '%s' "$POWER_SENSOR_PATH" | sed 's#[^A-Za-z0-9._/-]##g')"
      [ -n "$POWER_SENSOR_PATH" ] || POWER_SENSOR_PATH="auto"
      ;;
    *)
      POWER_SENSOR_PATH="auto"
      ;;
  esac

  if [ "$MQTT_SUBSCRIBE_BACKOFF_MAX_SECONDS" -lt "$MQTT_SUBSCRIBE_BACKOFF_INITIAL_SECONDS" ]; then
    MQTT_SUBSCRIBE_BACKOFF_MAX_SECONDS="$MQTT_SUBSCRIBE_BACKOFF_INITIAL_SECONDS"
  fi
}

mqtt_enabled()
{
  is_truthy_local "$MQTT_ENABLE"
}

ha_discovery_enabled()
{
  is_truthy_local "$MQTT_HA_DISCOVERY_ENABLE"
}

mqtt_admin_cmds_enabled()
{
  case "$MQTT_ADMIN_CMDS" in 0|false|no|off) return 1 ;; esac
  return 0
}

power_estimate_enabled()
{
  is_truthy_local "$POWER_ESTIMATE_ENABLE"
}

# read_kv_config_value now lives in common_functions.sh (sourced above) so
# sound-detection and other callers share the same implementation.

security_hardening_enabled_runtime()
{
  value="$(read_kv_config_value /mnt/config/boot.conf SECURITY_HARDENING_MODE 0)"
  is_truthy_local "$value"
}

detect_primary_ip_current()
{
  primary_ip=""
  if [ -r /tmp/camera_ip.txt ]; then
    read -r primary_ip < /tmp/camera_ip.txt
  fi
  if [ -z "$primary_ip" ]; then
    primary_ip="$(ifconfig 2>/dev/null | awk '
      /inet addr:[0-9]/ {
        split($2, a, ":")
        if (a[2] !~ /^127\./) {
          print a[2]
          exit
        }
      }
      /inet [0-9]/ {
        if ($2 !~ /^127\./) {
          print $2
          exit
        }
      }
    ')"
  fi
  [ -n "$primary_ip" ] || primary_ip="CAMERA-IP"
  printf '%s\n' "$primary_ip"
}

integration_manifest_fingerprint()
{
  current_primary_ip="$(detect_primary_ip_current)"
  current_hostname=""
  read -r current_hostname < /proc/sys/kernel/hostname 2>/dev/null || current_hostname=""

  _imf_out="$({
    printf 'hostname=%s\n' "$current_hostname"
    printf 'primary_ip=%s\n' "$current_primary_ip"
    for cfg_path in /mnt/config/boot.conf /mnt/config/rtspserver.conf /mnt/config/onvif.conf /mnt/config/mqtt.conf; do
      printf '[%s]\n' "$cfg_path"
      [ -r "$cfg_path" ] && cat "$cfg_path"
    done
  } | md5sum 2>/dev/null)"
  printf '%s' "${_imf_out%% *}"
}

run_local_state_cgi_query()
{
  state_query="$1"
  [ -n "$state_query" ] || return 1
  [ -x "$LOCAL_STATE_CGI" ] || return 1

  (
    cd "${LOCAL_STATE_CGI%/*}" || exit 1
    REQUEST_METHOD=GET QUERY_STRING="$state_query" ./state.cgi 2>/dev/null
  ) | awk 'BEGIN{body=0} body{print} /^$/{body=1}'
}

_MANIFEST_LAST_HOST=""

publish_integration_manifest()
{
  publish_mode="${1:-}"
  _pim_host=""
  read -r _pim_host < /proc/sys/kernel/hostname 2>/dev/null || _pim_host=""
  if [ "$publish_mode" != "force" ] && [ -s "$INTEGRATION_MANIFEST_STATE_FILE" ] && [ "$_pim_host" = "${_MANIFEST_LAST_HOST:-}" ]; then
    _pim_changed=0
    for _pim_f in /tmp/camera_ip.txt /mnt/config/boot.conf /mnt/config/rtspserver.conf /mnt/config/onvif.conf /mnt/config/mqtt.conf; do
      if [ -e "$_pim_f" ] && [ "$_pim_f" -nt "$INTEGRATION_MANIFEST_STATE_FILE" ]; then
        _pim_changed=1
        break
      fi
    done
    [ "$_pim_changed" -eq 0 ] && return 0
  fi

  manifest_fp="$(integration_manifest_fingerprint)"
  [ -n "$manifest_fp" ] || return 1

  last_manifest_fp=""
  if [ -r "$INTEGRATION_MANIFEST_STATE_FILE" ]; then
    read -r last_manifest_fp < "$INTEGRATION_MANIFEST_STATE_FILE"
  fi
  if [ "$publish_mode" != "force" ] && [ "$manifest_fp" = "$last_manifest_fp" ]; then
    _MANIFEST_LAST_HOST="$_pim_host"
    printf '%s\n' "$manifest_fp" > "$INTEGRATION_MANIFEST_STATE_FILE" 2>/dev/null || true
    return 0
  fi

  manifest_payload="$(run_local_state_cgi_query 'cmd=integrationmanifest&redact=1')" || return 1
  [ -n "$manifest_payload" ] || return 1
  mqtt_publish_topic_suffix "integration/manifest" "$manifest_payload" 1 >/dev/null 2>&1 || return 1
  _MANIFEST_LAST_HOST="$_pim_host"
  printf '%s\n' "$manifest_fp" > "$INTEGRATION_MANIFEST_STATE_FILE" 2>/dev/null || true
}

publish_integration_selftest()
{
  selftest_payload="$(run_local_state_cgi_query 'cmd=integrationtest')" || return 1
  [ -n "$selftest_payload" ] || return 1
  mqtt_publish_topic_suffix "integration/selftest" "$selftest_payload" 1 >/dev/null 2>&1 || return 1
}

service_script_running_int()
{
  script_path="$1"
  pidfile_path="$2"
  _ssri_q="${3:-}"
  _ssri_val=0

  if [ -n "$pidfile_path" ]; then
    if [ -r "$pidfile_path" ]; then
      read -r pid < "$pidfile_path"
      case "$pid" in
        ''|*[!0-9]*) pid=0 ;;
      esac
      if [ "$pid" -gt 0 ] && kill -0 "$pid" >/dev/null 2>&1; then
        _ssri_val=1
        [ "$_ssri_q" = var ] || echo "1"
        return
      fi
    fi
    case "$script_path" in
      */motion-detection)
        if [ ! -e /tmp/tc100_md ]; then
          _ssri_val=0
          [ "$_ssri_q" = var ] || echo "0"
          return
        fi
        ;;
      */ftp-server|*/telnet-server|*/rtsp-h26x|*/onvif)
        _ssri_val=0
        [ "$_ssri_q" = var ] || echo "0"
        return
        ;;
    esac
  fi

  if [ ! -x "$script_path" ]; then
    _ssri_val=0
    [ "$_ssri_q" = var ] || echo "0"
    return
  fi
  script_status="$("$script_path" status 2>/dev/null)"
  if [ -n "$script_status" ]; then
    _ssri_val=1
  else
    _ssri_val=0
  fi
  [ "$_ssri_q" = var ] || echo "$_ssri_val"
}

normalize_toggle_value()
{
  # Pure-shell case-insensitive match — avoids tr/sed forks.
  case "$1" in
    [Oo][Nn]|1|[Tt][Rr][Uu][Ee]|[Ss][Tt][Aa][Rr][Tt]|[Ee][Nn][Aa][Bb][Ll][Ee]|[Ee][Nn][Aa][Bb][Ll][Ee][Dd])
      printf 'on\n' ;;
    [Oo][Ff][Ff]|0|[Ff][Aa][Ll][Ss][Ee]|[Ss][Tt][Oo][Pp]|[Dd][Ii][Ss][Aa][Bb][Ll][Ee]|[Dd][Ii][Ss][Aa][Bb][Ll][Ee][Dd])
      printf 'off\n' ;;
    [Tt][Oo][Gg][Gg][Ll][Ee])
      printf 'toggle\n' ;;
    *)
      ;;
  esac
}

read_int_file_value()
{
  file_path="$1"
  default_value="$2"
  result="$default_value"
  if [ -r "$file_path" ]; then
    read -r raw_value < "$file_path"
    case "$raw_value" in
      ''|*[!0-9]*) raw_value="$default_value" ;;
    esac
    result="$raw_value"
  fi
  READ_INT_VAL="$result"
  [ "${3:-}" = var ] || printf '%s' "$result"
}

# Single-pass variant: checks all 6 ports in one awk+printf instead of 6 separate calls.
# Sets slow_port_* variables directly in the caller's scope.
# Args: listen_data http_port rtsp_port onvif_port ftp_port telnet_port
collect_port_states_from_netstat()
{
  eval "$(printf '%s\n' "$1" | awk \
    -v p_http="$2" \
    -v p_rtsp="$3" \
    -v p_onvif="$4" \
    -v p_ftp="$5" \
    -v p_telnet="$6" \
    '$1 ~ /^tcp/ {
      n = split($4, a, ":")
      p = a[n]
      if (p == p_http)   http   = 1
      if (p == p_rtsp)   rtsp   = 1
      if (p == p_onvif)  onvif  = 1
      if (p == p_ftp)    ftp    = 1
      if (p == p_telnet) telnet = 1
    }
    END {
      print "slow_port_http_open="   (http   + 0)
      print "slow_port_rtsp_open="   (rtsp   + 0)
      print "slow_port_onvif_open="  (onvif  + 0)
      print "slow_port_ftp_open="    (ftp    + 0)
      print "slow_port_telnet_open=" (telnet + 0)
    }')"
}

# ── forged-packet publisher ──────────────────────────────────────────────────
# curl 8.1.2 on this device NEVER publishes: with --upload-file it sends
# CONNECT then SUBSCRIBE (verified against an instrumented broker, stdin and
# real file alike). So the MQTT 3.1.1 packets are forged here in pure ash —
# printf is a builtin and emits \xNN bytes including NUL — and piped to nc.
# QoS is forced to 0 (no packet-id/PUBACK handling in shell); the retain flag
# is preserved, which is what HA discovery and availability actually need.
# Success = the broker's CONNACK 0x20 0x02 0x00 0x00 seen in nc's output.

# Emit an MQTT length-prefixed string (2-byte big-endian length + bytes).
_mqtt_str()
{
  _ms_l=${#1}
  printf "\\x$(printf '%02x' $((_ms_l / 256)))\\x$(printf '%02x' $((_ms_l % 256)))"
  printf '%s' "$1"
}

# Emit an MQTT remaining-length varint.
_mqtt_varint()
{
  _mv_n=$1
  while :; do
    _mv_d=$((_mv_n % 128)); _mv_n=$((_mv_n / 128))
    [ "$_mv_n" -gt 0 ] && _mv_d=$((_mv_d | 128))
    printf "\\x$(printf '%02x' "$_mv_d")"
    [ "$_mv_n" -gt 0 ] || break
  done
}

# PUBLISH (QoS 0): header 0x30 (+1 if retained), topic, raw payload.
_mqtt_publish_packet()
{
  _pp_hdr=48
  [ "$3" = "1" ] && _pp_hdr=49
  printf "\\x$(printf '%02x' "$_pp_hdr")"
  _mqtt_varint $((2 + ${#1} + ${#2}))
  _mqtt_str "$1"
  printf '%s' "$2"
}

# Fast path: publish over the persistent listener's connection instead of a
# new TCP connection + CONNECT + 1 s wait + DISCONNECT per message (measured
# on a TC100: ~1,100 outgoing connections in 4 h, mostly sound events).
# Used only when that session exists, its handshake is fully written (.ready,
# set by the listener writer) and the broker accepted it (CONNACK at the start
# of its capture). The packet goes into the connection's FIFO in a
# single write: pipe writes up to 4096 bytes are atomic, so it cannot
# interleave with the listener's keepalive pings. Larger packets, or no live
# session, return 1 and the caller falls back to a one-shot connection.
MQTT_FASTPATH_MAX_BYTES=4000
_mqtt_publish_session()
{
  _ps_fifo="${MQTT_STREAM_RAW}.input"
  [ -p "$_ps_fifo" ] || return 1
  _ps_seq=""
  read -r _ps_seq < "${MQTT_STREAM_RAW}.session" 2>/dev/null || return 1
  case "$_ps_seq" in ''|*[!0-9]*) return 1 ;; esac
  # The listener finished writing its CONNECT/SUBSCRIBE for this session...
  _ps_ready=""
  read -r _ps_ready < "${MQTT_STREAM_RAW}.ready" 2>/dev/null || return 1
  [ "$_ps_ready" = "$_ps_seq" ] || return 1
  # ...and the broker accepted it.
  _ps_ok=""
  read -r _ps_ok < "${MQTT_STREAM_RAW}.connack" 2>/dev/null || true
  if [ "$_ps_ok" != "$_ps_seq" ]; then
    case "$(head -c 4 "${MQTT_STREAM_RAW}.${_ps_seq}" 2>/dev/null | od -An -tx1)" in
      *'20 02 00 00'*) printf '%s\n' "$_ps_seq" > "${MQTT_STREAM_RAW}.connack" ;;
      *) return 1 ;;
    esac
  fi
  _ps_tmp="/tmp/.mqtt_pkt.$$"
  _mqtt_publish_packet "$1" "$2" "$3" > "$_ps_tmp" 2>/dev/null || { rm -f "$_ps_tmp"; return 1; }
  _ps_size="$(wc -c < "$_ps_tmp" 2>/dev/null)"
  case "$_ps_size" in ''|*[!0-9]*) _ps_size=99999 ;; esac
  if [ "$_ps_size" -gt "$MQTT_FASTPATH_MAX_BYTES" ] || [ ! -p "$_ps_fifo" ]; then
    rm -f "$_ps_tmp"; return 1
  fi
  # One read + one write() of the whole packet (dd, not cat: cat may use
  # sendfile/splice). O_RDWR: never blocks, even if the reader just left.
  dd if="$_ps_tmp" bs=4096 count=1 1<>"$_ps_fifo" 2>/dev/null
  _ps_rc=$?
  rm -f "$_ps_tmp"
  return "$_ps_rc"
}

# CONNECT + PUBLISH(QoS0) + DISCONNECT on one TCP connection.
_mqtt_send_packets()
{
  _sp_topic="$1"; _sp_payload="$2"; _sp_retain="$3"; _sp_cid="$4"

  # CONNECT: proto "MQTT" v4, clean session, keepalive 60, optional user/pass.
  _sp_flags=2; _sp_rem=$((10 + 2 + ${#_sp_cid}))
  if [ -n "$MQTT_USER" ]; then
    _sp_flags=$((0x80 | 0x40 | 2))
    _sp_rem=$((_sp_rem + 2 + ${#MQTT_USER} + 2 + ${#MQTT_PASSWORD}))
  fi
  printf '\x10'; _mqtt_varint "$_sp_rem"
  printf '\x00\x04MQTT\x04'
  printf "\\x$(printf '%02x' "$_sp_flags")"
  printf '\x00\x3c'
  _mqtt_str "$_sp_cid"
  if [ -n "$MQTT_USER" ]; then
    _mqtt_str "$MQTT_USER"
    _mqtt_str "$MQTT_PASSWORD"
  fi

  _mqtt_publish_packet "$_sp_topic" "$_sp_payload" "$_sp_retain"

  # Give the broker time to answer CONNACK and ingest before the close.
  sleep 1
  printf '\xe0\x00'
}

# ── tc100-mqttd (src/mqttd) as the transport ────────────────────────────────
# MQTT_BRIDGE_IMPL=c in mqtt.conf: the C daemon owns the broker connection. It runs this script as a worker with
# MQTT_SINK=1 and file descriptor 3 open: instead of connecting, every publish is written there as a record
#   P<retain><topic> NUL <payload> NUL      F<retain><topic> NUL <file to publish> NUL
# which it publishes over its own connection. Scripts called from elsewhere (publish, discovery, command) hand their
# records to the daemon through its FIFO when it is alive (a record under PIPE_BUF is written atomically); with no
# daemon they use the one-shot connection below, as before.
MQTT_DAEMON_FIFO="${MQTT_DAEMON_FIFO:-/tmp/mqtt-bridge.pub}"
MQTT_DAEMON_PIDFILE="${MQTT_DAEMON_PIDFILE:-/var/run/tc100-mqttd.pid}"

_mqtt_daemon_alive()
{
  [ -p "$MQTT_DAEMON_FIFO" ] || return 1
  _da_pid=""
  read -r _da_pid < "$MQTT_DAEMON_PIDFILE" 2>/dev/null || return 1
  case "$_da_pid" in ''|*[!0-9]*) return 1 ;; esac
  kill -0 "$_da_pid" 2>/dev/null
}

# _mqtt_sink_send <P|F> <retain> <topic> <payload or file>: 0 = handed over
_mqtt_sink_send()
{
  if [ -n "$MQTT_SINK" ]; then
    printf '%s%s%s\000%s\000' "$1" "$2" "$3" "$4" 2>/dev/null >&3
    return
  fi
  [ $((${#3} + ${#4})) -lt 3000 ] || return 1
  _mqtt_daemon_alive || return 1
  # One write() of the whole record (BusyBox printf may split 1-3 KB into several; two publishers would interleave and
  # mqttd drops the buffer): built in a file, handed over by one dd read and one write, <= PIPE_BUF (atomic).
  # The file is unique (mktemp: subshells of one shell share $$), and it is sent only when it holds the whole record
  # (review of R5): a full /tmp could leave it cut, and a cut record without its final NUL would merge with the next
  # one in mqttd; a multibyte payload longer than its character count may not exceed one dd block either.
  _ss_tmp=$(mktemp /tmp/.mqtt_rec.XXXXXX 2>/dev/null) || return 1
  _ss_len=$((${#1} + ${#2} + ${#3} + ${#4} + 2))
  printf '%s%s%s\000%s\000' "$1" "$2" "$3" "$4" > "$_ss_tmp" 2>/dev/null || { rm -f "$_ss_tmp"; return 1; }
  _ss_got=$(wc -c < "$_ss_tmp" 2>/dev/null)
  { [ "${_ss_got:-x}" -eq "$_ss_len" ] 2>/dev/null && [ "$_ss_len" -le 4096 ]; } || { rm -f "$_ss_tmp"; return 1; }	# fails closed
  dd if="$_ss_tmp" bs=4096 count=1 > "$MQTT_DAEMON_FIFO" 2>/dev/null
  _ss_rc=$?
  rm -f "$_ss_tmp"
  return "$_ss_rc"
}

mqtt_publish_raw()
{
  topic="$1"
  payload="$2"
  retain="${3:-0}"
  [ -n "$topic" ] || return 1

  # The daemon keeps the web UI status file itself.
  if [ -n "$MQTT_SINK" ]; then
    _mqtt_sink_send P "$retain" "$topic" "$payload"
    return
  fi
  if _mqtt_sink_send P "$retain" "$topic" "$payload"; then
    return 0
  fi

  _pub_refused=""
  if _mqtt_publish_session "$topic" "$payload" "$retain"; then
    _pub_rc=0
  else
    _mqtt_resp="/tmp/.mqtt_pub_resp.$$"
    _mqtt_send_packets "$topic" "$payload" "$retain" "${MQTT_CLIENT_ID}-pub" \
      | nc -w 4 "$MQTT_HOST" "$MQTT_PORT" > "$_mqtt_resp" 2>/dev/null
    # The CONNACK is the first packet of the answer; codes 1-5 = the broker
    # refused the connection (4 bad user name or password, 5 not authorized)
    case "$(head -c 4 "$_mqtt_resp" 2>/dev/null | od -An -tx1)" in
      *'20 02 00 00'*) _pub_rc=0 ;;
      *'20 02 00 01'*) _pub_rc=1; _pub_refused=1 ;;
      *'20 02 00 02'*) _pub_rc=1; _pub_refused=2 ;;
      *'20 02 00 03'*) _pub_rc=1; _pub_refused=3 ;;
      *'20 02 00 04'*) _pub_rc=1; _pub_refused=4 ;;
      *'20 02 00 05'*) _pub_rc=1; _pub_refused=5 ;;
      *) _pub_rc=1 ;;
    esac
    rm -f "$_mqtt_resp" 2>/dev/null
  fi
  # Record result for MQTT health indicator in web UI (/tmp/mqtt_last_pub.status):
  # "<time> ok", "<time> fail" or "<time> fail <CONNACK code>" when refused.
  [ "$BTIME" -gt 0 ] || _load_btime
  _pub_up=0
  [ -r /proc/uptime ] && read -r _pub_up _ < /proc/uptime
  _pub_ts=$(( BTIME + ${_pub_up%.*} ))
  if [ "$_pub_rc" -eq 0 ]; then
    printf '%s ok\n' "$_pub_ts" > /tmp/mqtt_last_pub.status 2>/dev/null || true
  else
    printf '%s fail%s\n' "$_pub_ts" "${_pub_refused:+ $_pub_refused}" > /tmp/mqtt_last_pub.status 2>/dev/null || true
  fi
  return "$_pub_rc"
}

mqtt_publish_topic_suffix()
{
  suffix="$1"
  payload="$2"
  retain="${3:-0}"
  if ! mqtt_enabled; then
    return 0
  fi
  mqtt_publish_raw "${MQTT_TOPIC_ROOT}/${suffix}" "$payload" "$retain"
}

# The recording-failover state as the recorder says it now (/var/run/tc100rec: failover=, failover_since=), published at
# bridge start / reconnect so that HA is right after a restart and an "on" lost while the broker was away is repeated.
# OFF only when the file is absent or says so.
publish_failover_current()
{
  _pf_f="${REC_STATUS_FILE:-/var/run/tc100rec}"
  _pf_on=0; _pf_since=0
  if [ -r "$_pf_f" ]; then
    while IFS='=' read -r _pf_k _pf_v; do
      case "$_pf_k" in
        failover) [ "$_pf_v" = 1 ] && _pf_on=1 ;;
        failover_since) case "$_pf_v" in ''|*[!0-9]*) ;; *) _pf_since="$_pf_v" ;; esac ;;
      esac
    done < "$_pf_f"
  fi
  if [ "$_pf_on" = 1 ]; then
    mqtt_publish_topic_suffix "rec_failover/state" "ON" 1 >/dev/null 2>&1 || true
  else
    mqtt_publish_topic_suffix "rec_failover/state" "OFF" 1 >/dev/null 2>&1 || true
  fi
  if [ "$_pf_since" -gt 1000000000 ] 2>/dev/null; then
    _pf_t="$(date -u -d "@$_pf_since" +%Y-%m-%dT%H:%M:%S+00:00 2>/dev/null)"
    [ -z "$_pf_t" ] || mqtt_publish_topic_suffix "rec_failover/last" "$_pf_t" 1 >/dev/null 2>&1 || true
  fi
}

# Publish a binary file (e.g. JPEG image) over a dedicated one-shot connection.
mqtt_publish_file()
{
  _pf_topic="$1"
  _pf_file="$2"
  _pf_retain="${3:-0}"
  [ -n "$_pf_topic" ] && [ -r "$_pf_file" ] || return 1
  if ! mqtt_enabled; then return 0; fi

  _pf_size=$(wc -c < "$_pf_file" 2>/dev/null)
  case "$_pf_size" in ''|*[!0-9]*) return 1 ;; esac
  [ "$_pf_size" -gt 0 ] || return 1

  # The daemon reads the file itself.
  if [ -n "$MQTT_SINK" ]; then
    _mqtt_sink_send F "$_pf_retain" "$_pf_topic" "$_pf_file"
    return
  fi
  _mqtt_sink_send F "$_pf_retain" "$_pf_topic" "$_pf_file" && return 0

  _pf_cid="${MQTT_CLIENT_ID}-pubf"
  _pf_resp="/tmp/.mqtt_pubf_resp.$$"

  {
    # CONNECT packet
    _sp_flags=2; _sp_rem=$((10 + 2 + ${#_pf_cid}))
    if [ -n "$MQTT_USER" ]; then
      _sp_flags=$((0x80 | 0x40 | 2))
      _sp_rem=$((_sp_rem + 2 + ${#MQTT_USER} + 2 + ${#MQTT_PASSWORD}))
    fi
    printf '\x10'; _mqtt_varint "$_sp_rem"
    printf '\x00\x04MQTT\x04'
    printf "\\x$(printf '%02x' "$_sp_flags")"
    printf '\x00\x3c'
    _mqtt_str "$_pf_cid"
    if [ -n "$MQTT_USER" ]; then
      _mqtt_str "$MQTT_USER"
      _mqtt_str "$MQTT_PASSWORD"
    fi

    # PUBLISH header + topic + file contents
    _pp_hdr=48
    [ "$_pf_retain" = "1" ] && _pp_hdr=49
    printf "\\x$(printf '%02x' "$_pp_hdr")"
    _mqtt_varint $((2 + ${#_pf_topic} + _pf_size))
    _mqtt_str "$_pf_topic"
    cat "$_pf_file"

    # Give broker time to ingest then disconnect
    sleep 1
    printf '\xe0\x00'
  } | nc -w 6 "$MQTT_HOST" "$MQTT_PORT" > "$_pf_resp" 2>/dev/null

  _pf_rc=1
  case "$(head -c 4 "$_pf_resp" 2>/dev/null | od -An -tx1)" in
    *'20 02 00 00'*) _pf_rc=0 ;;
  esac
  rm -f "$_pf_resp" 2>/dev/null
  return "$_pf_rc"
}

read_power_telemetry()
{
  power_sensor_candidates=""
  case "$POWER_SENSOR_PATH" in
    ''|auto)
      power_sensor_candidates="/sys/kernel/ain/bat /sys/kernel/ain/ain0 /sys/kernel/ain/ain1"
      ;;
    *)
      power_sensor_candidates="$POWER_SENSOR_PATH"
      ;;
  esac

  power_sensor_raw=0
  power_sensor_path=""
  power_voltage_mv=0

  for candidate in $power_sensor_candidates; do
    [ -r "$candidate" ] || continue
    read -r raw_value < "$candidate"
    case "$raw_value" in
      ''|*[!0-9]*) raw_value=0 ;;
    esac
    if [ "$raw_value" -le 0 ]; then
      continue
    fi
    power_sensor_raw="$raw_value"
    power_sensor_path="$candidate"
    break
  done

  if [ "$power_sensor_raw" -ge 2500 ] && [ "$power_sensor_raw" -le 20000 ]; then
    power_voltage_mv="$power_sensor_raw"
  elif [ "$power_sensor_raw" -ge 2500000 ] && [ "$power_sensor_raw" -le 20000000 ]; then
    power_voltage_mv=$((power_sensor_raw / 1000))
  fi

  power_estimated_mw=$((POWER_ESTIMATE_BASE_MW + (cpu * POWER_ESTIMATE_CPU_SCALE_MW / 100)))
  ir_led_state=0
  if [ -r /sys/class/leds/ir/brightness ]; then
    read -r ir_led_raw < /sys/class/leds/ir/brightness
    case "$ir_led_raw" in ''|*[!0-9]*) ir_led_raw=0 ;; esac
    ir_led_state="$ir_led_raw"
  elif [ -r /sys/user-gpio/ir-led ]; then
    read -r ir_led_raw < /sys/user-gpio/ir-led
    case "$ir_led_raw" in ''|*[!0-9]*) ir_led_raw=0 ;; esac
    ir_led_state="$ir_led_raw"
  fi
  if [ "$ir_led_state" -eq 1 ]; then
    power_estimated_mw=$((power_estimated_mw + POWER_ESTIMATE_IR_LED_MW))
  fi
  if [ "$power_estimated_mw" -lt 0 ]; then
    power_estimated_mw=0
  fi
  power_estimated_current_ma=0
  if [ "$power_voltage_mv" -gt 0 ]; then
    power_estimated_current_ma=$((power_estimated_mw * 1000 / power_voltage_mv))
  fi
  power_estimated_enabled_json=0
  if power_estimate_enabled; then
    power_estimated_enabled_json=1
  fi
}

read_chip_temperature()
{
  chip_temp_c=""
  temp_candidates="/sys/class/thermal/thermal_zone0/temp /sys/class/thermal/thermal_zone1/temp /sys/devices/virtual/thermal/thermal_zone0/temp /proc/temperature /tmp/chip_temp"
  for candidate in $temp_candidates; do
    [ -r "$candidate" ] || continue
    read -r raw_value < "$candidate"
    case "$raw_value" in
      ''|*[!0-9]*) raw_value=0 ;;
    esac
    if [ "$raw_value" -le 0 ]; then
      continue
    fi
    if [ "$raw_value" -ge 10000 ]; then
      chip_temp_c=$((raw_value / 1000))
    elif [ "$raw_value" -le 125 ]; then
      chip_temp_c="$raw_value"
    else
      chip_temp_c=""
    fi
    if [ -n "$chip_temp_c" ]; then
      break
    fi
  done
}

publish_availability()
{
  state="$1"
  [ -n "$state" ] || state="online"
  mqtt_publish_topic_suffix "availability" "$state" 1 >/dev/null 2>&1 || true
}

publish_discovery_config()
{
  cfg_topic="$1"
  cfg_payload="$2"
  mqtt_publish_raw "$cfg_topic" "$cfg_payload" 1 >/dev/null 2>&1 || true
  # Smear the discovery load to prevent CPU spikes from 20+ concurrent curls (nothing to smear into the daemon's sink)
  [ -n "$MQTT_SINK" ] || sleep 0.1
}

# The identity of the Home Assistant device (node id, device name, firmware version): one source for the discovery
# below and for `print-config`, which hands it to tc100-mqttd when MQTT_DISCOVERY_IMPL=c.
ha_identity()
{
  node_id="$(printf '%s' "$MQTT_CLIENT_ID" | tr -c 'A-Za-z0-9_-' '_' | sed 's/^_//; s/_$//')"
  [ -n "$node_id" ] || node_id="tc100_camera"

  read -r hostname_value < /proc/sys/kernel/hostname 2>/dev/null || hostname_value=""
  [ -n "$hostname_value" ] || hostname_value="TC100 Camera"

  _mb_ver=""
  [ -r /mnt/VERSION ] && read -r _mb_ver < /mnt/VERSION 2>/dev/null
  [ -n "$_mb_ver" ] || _mb_ver="unknown"
}

publish_homeassistant_discovery()
{
  if ! ha_discovery_enabled; then
    return 0
  fi

  ha_identity

  discovery_prefix="$MQTT_HA_DISCOVERY_PREFIX"
  root_json="$(json_escape "$MQTT_TOPIC_ROOT")"
  cmd_json="$(json_escape "$MQTT_TOPIC_COMMAND")"
  health_topic_json="$(json_escape "${MQTT_TOPIC_ROOT}/health")"
  motion_state_topic_json="$(json_escape "${MQTT_TOPIC_ROOT}/motion/state")"
  integration_manifest_topic_json="$(json_escape "${MQTT_TOPIC_ROOT}/integration/manifest")"
  avail_topic_json="$(json_escape "${MQTT_TOPIC_ROOT}/availability")"
  device_name_json="$(json_escape "$hostname_value")"
  device_id_json="$(json_escape "$node_id")"
  # Firmware/project version for the HA device page ("sw" in the device dict).
  # HA merges device info across a device's entities, so setting it on the CPU
  # sensor below is enough — the whole device inherits it.
  sw_json="$(json_escape "$_mb_ver")"

  # Command templates for interactive entities
  cmd_profile_tpl_json="$(json_escape "{\"cmd\":\"profile\",\"value\":\"{{ value }}\"}")"
  cmd_presence_tpl_json="$(json_escape "{\"cmd\":\"presence\",\"value\":\"{{ value }}\"}")"
  cmd_motion_on_json="$(json_escape "{\"cmd\":\"motion\",\"value\":\"on\"}")"
  cmd_motion_off_json="$(json_escape "{\"cmd\":\"motion\",\"value\":\"off\"}")"
  cmd_ir_on_json="$(json_escape "{\"cmd\":\"ir_led\",\"value\":\"on\"}")"
  cmd_ir_off_json="$(json_escape "{\"cmd\":\"ir_led\",\"value\":\"off\"}")"
  cmd_front_on_json="$(json_escape "{\"cmd\":\"front_led\",\"value\":\"on\"}")"
  cmd_front_off_json="$(json_escape "{\"cmd\":\"front_led\",\"value\":\"off\"}")"
  cmd_red_on_json="$(json_escape "{\"cmd\":\"red_led\",\"value\":\"on\"}")"
  cmd_red_off_json="$(json_escape "{\"cmd\":\"red_led\",\"value\":\"off\"}")"
  cmd_ftp_on_json="$(json_escape "{\"cmd\":\"ftp\",\"value\":\"on\"}")"
  cmd_ftp_off_json="$(json_escape "{\"cmd\":\"ftp\",\"value\":\"off\"}")"
  cmd_telnet_on_json="$(json_escape "{\"cmd\":\"telnet\",\"value\":\"on\"}")"
  cmd_telnet_off_json="$(json_escape "{\"cmd\":\"telnet\",\"value\":\"off\"}")"

  # --- Sensors (CPU, RAM, Temp, Power) ---
  
  cpu_cfg_topic="${discovery_prefix}/sensor/${node_id}/cpu/config"
  cpu_cfg_payload="$(printf '{"name":"%s CPU","uniq_id":"%s_cpu","stat_t":"%s","unit_of_meas":"%%","stat_cla":"measurement","val_tpl":"{{ value_json.cpu }}","avty_t":"%s","pl_avail":"online","pl_not_avail":"offline","ic":"mdi:chip","dev":{"ids":["%s"],"name":"%s","mf":"Morgeek","mdl":"TC100/AK3918","sw":"%s"}}' "$device_name_json" "$device_id_json" "$health_topic_json" "$avail_topic_json" "$device_id_json" "$device_name_json" "$sw_json")"
  publish_discovery_config "$cpu_cfg_topic" "$cpu_cfg_payload"

  ram_cfg_topic="${discovery_prefix}/sensor/${node_id}/ram/config"
  ram_cfg_payload="$(printf '{"name":"%s RAM","uniq_id":"%s_ram","stat_t":"%s","unit_of_meas":"%%","stat_cla":"measurement","val_tpl":"{{ value_json.ram_percent }}","avty_t":"%s","pl_avail":"online","pl_not_avail":"offline","ic":"mdi:memory","dev":{"ids":["%s"],"name":"%s","mf":"Morgeek","mdl":"TC100/AK3918"}}' "$device_name_json" "$device_id_json" "$health_topic_json" "$avail_topic_json" "$device_id_json" "$device_name_json")"
  publish_discovery_config "$ram_cfg_topic" "$ram_cfg_payload"

  temp_cfg_topic="${discovery_prefix}/sensor/${node_id}/chip_temp/config"
  temp_cfg_payload="$(printf '{"name":"%s Chip Temp","uniq_id":"%s_chip_temp","stat_t":"%s","unit_of_meas":"°C","dev_cla":"temperature","stat_cla":"measurement","val_tpl":"{{ value_json.chip_temp_c if value_json.chip_temp_c is number else none }}","avty_t":"%s","pl_avail":"online","pl_not_avail":"offline","ic":"mdi:thermometer","dev":{"ids":["%s"],"name":"%s","mf":"Morgeek","mdl":"TC100/AK3918"}}' "$device_name_json" "$device_id_json" "$health_topic_json" "$avail_topic_json" "$device_id_json" "$device_name_json")"
  publish_discovery_config "$temp_cfg_topic" "$temp_cfg_payload"

  power_cfg_topic="${discovery_prefix}/sensor/${node_id}/power_draw/config"
  power_cfg_payload="$(printf '{"name":"%s Power Draw","uniq_id":"%s_power","stat_t":"%s","unit_of_meas":"W","dev_cla":"power","stat_cla":"measurement","val_tpl":"{{ (value_json.power_estimated_mw | float(0) / 1000) | round(2) if value_json.power_estimated_mw is number else none }}","avty_t":"%s","pl_avail":"online","pl_not_avail":"offline","ic":"mdi:flash","dev":{"ids":["%s"],"name":"%s","mf":"Morgeek","mdl":"TC100/AK3918"}}' "$device_name_json" "$device_id_json" "$health_topic_json" "$avail_topic_json" "$device_id_json" "$device_name_json")"
  publish_discovery_config "$power_cfg_topic" "$power_cfg_payload"

  uptime_cfg_topic="${discovery_prefix}/sensor/${node_id}/uptime/config"
  uptime_cfg_payload="$(printf '{"name":"%s Uptime","uniq_id":"%s_uptime","stat_t":"%s","unit_of_meas":"s","dev_cla":"duration","stat_cla":"measurement","val_tpl":"{{ value_json.uptime_seconds }}","avty_t":"%s","pl_avail":"online","pl_not_avail":"offline","ic":"mdi:clock-outline","dev":{"ids":["%s"],"name":"%s","mf":"Morgeek","mdl":"TC100/AK3918"}}' "$device_name_json" "$device_id_json" "$health_topic_json" "$avail_topic_json" "$device_id_json" "$device_name_json")"
  publish_discovery_config "$uptime_cfg_topic" "$uptime_cfg_payload"

  # --- Diagnostics (value_json.diag, see build_diag_payload) ---
  _dev_json="$(printf '"dev":{"ids":["%s"],"name":"%s","mf":"Morgeek","mdl":"TC100/AK3918"}' "$device_id_json" "$device_name_json")"
  _avty_json="$(printf '"avty_t":"%s","pl_avail":"online","pl_not_avail":"offline"' "$avail_topic_json")"
  # id | name | template | extra JSON members (unit, classes, icon)
  while IFS='|' read -r _d_id _d_name _d_tpl _d_extra; do
    [ -n "$_d_id" ] || continue
    publish_discovery_config "${discovery_prefix}/sensor/${node_id}/${_d_id}/config" \
      "$(printf '{"name":"%s %s","uniq_id":"%s_%s","stat_t":"%s","val_tpl":"%s",%s,%s,%s}' \
        "$device_name_json" "$_d_name" "$device_id_json" "$_d_id" "$health_topic_json" "$_d_tpl" "$_d_extra" "$_avty_json" "$_dev_json")"
  done <<'DIAG'
wifi_signal|Wi-Fi Signal|{{ value_json.diag.wifi_rssi_dbm }}|"unit_of_meas":"dBm","dev_cla":"signal_strength","stat_cla":"measurement","ent_cat":"diagnostic","ic":"mdi:wifi"
mem_available|Memory Available|{{ value_json.diag.mem_available_kb }}|"unit_of_meas":"kB","dev_cla":"data_size","stat_cla":"measurement","ent_cat":"diagnostic","ic":"mdi:memory"
wifi_rx_drop|Wi-Fi Dropped Packets|{{ value_json.diag.wifi_rx_drop }}|"stat_cla":"total_increasing","ent_cat":"diagnostic","ic":"mdi:wifi-alert"
tcp_paws_drop|Refused Connections|{{ value_json.diag.tcp_paws_drop }}|"stat_cla":"total_increasing","ent_cat":"diagnostic","ic":"mdi:lan-disconnect"
sound_level|Sound Level|{{ value_json.diag.sound_db }}|"unit_of_meas":"dBFS","stat_cla":"measurement","ic":"mdi:volume-high"
light_level|Light Level|{{ value_json.diag.light_level }}|"stat_cla":"measurement","ic":"mdi:brightness-5"
sd_state|SD Card State|{{ value_json.diag.sd_state }}|"ent_cat":"diagnostic","ic":"mdi:sd"
rtsp_clients|RTSP Clients|{{ value_json.diag.rtsp_clients }}|"stat_cla":"measurement","ent_cat":"diagnostic","ic":"mdi:cctv"
rtsp_drops|RTSP Skipped Frames|{{ value_json.diag.rtsp_drops }}|"stat_cla":"measurement","ent_cat":"diagnostic","ic":"mdi:video-off"
last_boot|Last Restart Cause|{{ value_json.diag.last_boot }}|"ent_cat":"diagnostic","ic":"mdi:restart"
unexpected_restarts|Unexpected Restarts (history)|{{ value_json.diag.unexpected_restarts }}|"stat_cla":"measurement","ent_cat":"diagnostic","ic":"mdi:restart-alert"
wifi_loss|Wi-Fi Packet Loss (1 h)|{{ value_json.diag.wifi_loss_pct }}|"unit_of_meas":"%","stat_cla":"measurement","ent_cat":"diagnostic","ic":"mdi:wifi-alert"
wifi_retries|Wi-Fi Transmit Retries (1 h)|{{ value_json.diag.wifi_tx_retries }}|"stat_cla":"measurement","ent_cat":"diagnostic","ic":"mdi:wifi-sync"
wifi_signal_min|Wi-Fi Weakest Signal (1 h)|{{ value_json.diag.wifi_rssi_min }}|"unit_of_meas":"dBm","dev_cla":"signal_strength","stat_cla":"measurement","ent_cat":"diagnostic","ic":"mdi:wifi-strength-1"
wifi_network|Wi-Fi Network|{{ value_json.diag.wifi_ssid }}|"ent_cat":"diagnostic","ic":"mdi:wifi-settings"
last_outage|Last Network Outage|{{ value_json.diag.last_outage_s }}|"unit_of_meas":"s","dev_cla":"duration","ent_cat":"diagnostic","ic":"mdi:lan-disconnect"
settings_used|Settings Memory Used|{{ value_json.diag.settings_used_pct }}|"unit_of_meas":"%","stat_cla":"measurement","ent_cat":"diagnostic","ic":"mdi:content-save-cog"
DIAG
  publish_discovery_config "${discovery_prefix}/binary_sensor/${node_id}/sd_problem/config" \
    "$(printf '{"name":"%s SD Card Problem","uniq_id":"%s_sd_problem","stat_t":"%s","val_tpl":"{{ \\"ON\\" if value_json.diag.sd_problem == 1 else \\"OFF\\" }}","dev_cla":"problem","ent_cat":"diagnostic","ic":"mdi:sd",%s,%s}' \
      "$device_name_json" "$device_id_json" "$health_topic_json" "$_avty_json" "$_dev_json")"
  publish_discovery_config "${discovery_prefix}/binary_sensor/${node_id}/unexpected_restart/config" \
    "$(printf '{"name":"%s Unexpected Restart","uniq_id":"%s_unexpected_restart","stat_t":"%s","val_tpl":"{{ \\"ON\\" if value_json.diag.last_boot == \\"unexpected\\" else \\"OFF\\" }}","dev_cla":"problem","ent_cat":"diagnostic","ic":"mdi:restart-alert",%s,%s}' \
      "$device_name_json" "$device_id_json" "$health_topic_json" "$_avty_json" "$_dev_json")"
  publish_discovery_config "${discovery_prefix}/binary_sensor/${node_id}/night_mode/config" \
    "$(printf '{"name":"%s Night Mode","uniq_id":"%s_night_mode","stat_t":"%s","val_tpl":"{{ \\"ON\\" if value_json.diag.day_mode == 0 else \\"OFF\\" }}","ic":"mdi:weather-night",%s,%s}' \
      "$device_name_json" "$device_id_json" "$health_topic_json" "$_avty_json" "$_dev_json")"

  # --- Elite Integration Entities ---

  # Camera (RTSP Stream)
  rtsp_port="$(read_kv_config_value /mnt/config/rtspserver.conf PORT 554)"
  rtsp_user="$(read_kv_config_value /mnt/config/rtspserver.conf USERNAME "")"
  rtsp_pass="$(read_kv_config_value /mnt/config/rtspserver.conf USERPASSWORD "")"
  rtsp_url_json="$(json_escape "rtsp://${rtsp_user:+$rtsp_user:$rtsp_pass@}$(detect_primary_ip_current):$rtsp_port/video0_unicast")"
  
  camera_cfg_topic="${discovery_prefix}/camera/${node_id}/live/config"
  camera_cfg_payload="$(printf '{"name":"%s Live","uniq_id":"%s_camera","topic":"%s","avty_t":"%s","pl_avail":"online","pl_not_avail":"offline","dev":{"ids":["%s"],"name":"%s","mf":"Morgeek","mdl":"TC100/AK3918"}}' "$device_name_json" "$device_id_json" "${MQTT_TOPIC_ROOT}/snapshot/image" "$avail_topic_json" "$device_id_json" "$device_name_json")"
  # Off by default: when MQTT_HA_CAMERA_ENTITY_ENABLE=1 is set, registers the camera
  # entity subscribed to <MQTT_TOPIC_ROOT>/snapshot/image (real JPEG bytes). The pictures of events
  # (MQTT_SNAPSHOT_ON_EVENT=1, snapshot_event_mode) go to the same topic and need the entity too.
  if is_truthy_local "$MQTT_HA_CAMERA_ENTITY_ENABLE" || is_truthy_local "$MQTT_SNAPSHOT_ON_EVENT"; then
    publish_discovery_config "$camera_cfg_topic" "$camera_cfg_payload"
  fi

  # Motion binary_sensor. motion-event.sh already publishes ON/OFF (retained) to
  # <root>/motion/state and publish_health republishes it every cycle, but no
  # discovery config was ever emitted — so HA users had to hand-configure the
  # entity. dev_cla:motion + the default ON/OFF payloads match what we publish.
  motion_state_topic_json="$(json_escape "${MQTT_TOPIC_ROOT}/motion/state")"
  motion_cfg_topic="${discovery_prefix}/binary_sensor/${node_id}/motion/config"
  motion_cfg_payload="$(printf '{"name":"%s Motion","uniq_id":"%s_motion","stat_t":"%s","dev_cla":"motion","pl_on":"ON","pl_off":"OFF","avty_t":"%s","pl_avail":"online","pl_not_avail":"offline","ic":"mdi:motion-sensor","dev":{"ids":["%s"],"name":"%s","mf":"Morgeek","mdl":"TC100/AK3918"}}' "$device_name_json" "$device_id_json" "$motion_state_topic_json" "$avail_topic_json" "$device_id_json" "$device_name_json")"
  publish_discovery_config "$motion_cfg_topic" "$motion_cfg_payload"

  # Babyphone / Vox binary_sensor (<root>/babyphone/state)
  vox_state_topic_json="$(json_escape "${MQTT_TOPIC_ROOT}/babyphone/state")"
  vox_cfg_topic="${discovery_prefix}/binary_sensor/${node_id}/babyphone/config"
  vox_cfg_payload="$(printf '{"name":"%s Babyphone","uniq_id":"%s_babyphone","stat_t":"%s","dev_cla":"sound","pl_on":"ON","pl_off":"OFF","avty_t":"%s","pl_avail":"online","pl_not_avail":"offline","ic":"mdi:baby","dev":{"ids":["%s"],"name":"%s","mf":"Morgeek","mdl":"TC100/AK3918"}}' "$device_name_json" "$device_id_json" "$vox_state_topic_json" "$avail_topic_json" "$device_id_json" "$device_name_json")"
  publish_discovery_config "$vox_cfg_topic" "$vox_cfg_payload"

  # Tamper / Occlusion binary_sensor (<root>/tamper/state)
  tamper_state_topic_json="$(json_escape "${MQTT_TOPIC_ROOT}/tamper/state")"
  tamper_cfg_topic="${discovery_prefix}/binary_sensor/${node_id}/tamper/config"
  tamper_cfg_payload="$(printf '{"name":"%s Tamper","uniq_id":"%s_tamper","stat_t":"%s","dev_cla":"problem","pl_on":"ON","pl_off":"OFF","avty_t":"%s","pl_avail":"online","pl_not_avail":"offline","ic":"mdi:shield-alert","dev":{"ids":["%s"],"name":"%s","mf":"Morgeek","mdl":"TC100/AK3918"}}' "$device_name_json" "$device_id_json" "$tamper_state_topic_json" "$avail_topic_json" "$device_id_json" "$device_name_json")"
  publish_discovery_config "$tamper_cfg_topic" "$tamper_cfg_payload"

  # Smoke / Siren Alarm binary_sensor (<root>/alarm/state)
  alarm_state_topic_json="$(json_escape "${MQTT_TOPIC_ROOT}/alarm/state")"
  alarm_cfg_topic="${discovery_prefix}/binary_sensor/${node_id}/alarm/config"
  alarm_cfg_payload="$(printf '{"name":"%s Smoke/Siren Alarm","uniq_id":"%s_alarm","stat_t":"%s","dev_cla":"safety","pl_on":"ON","pl_off":"OFF","avty_t":"%s","pl_avail":"online","pl_not_avail":"offline","ic":"mdi:fire-alert","dev":{"ids":["%s"],"name":"%s","mf":"Morgeek","mdl":"TC100/AK3918"}}' "$device_name_json" "$device_id_json" "$alarm_state_topic_json" "$avail_topic_json" "$device_id_json" "$device_name_json")"
  publish_discovery_config "$alarm_cfg_topic" "$alarm_cfg_payload"

  # Recording failover (<root>/rec_failover/state, <root>/rec_failover/last: scripts/rec-failover-event.sh, called by tc100_rtsp):
  # ON while the camera records to its card because the recorder (Frigate / NVR) is not receiving the stream.
  # device_class "problem": ON means something is wrong somewhere (the recorder is away), not that the camera is running.
  fo_state_topic_json="$(json_escape "${MQTT_TOPIC_ROOT}/rec_failover/state")"
  fo_last_topic_json="$(json_escape "${MQTT_TOPIC_ROOT}/rec_failover/last")"
  publish_discovery_config "${discovery_prefix}/binary_sensor/${node_id}/rec_failover/config" \
    "$(printf '{"name":"%s Recording Failover","uniq_id":"%s_rec_failover","stat_t":"%s","dev_cla":"problem","pl_on":"ON","pl_off":"OFF","ent_cat":"diagnostic","ic":"mdi:sd",%s,%s}' \
      "$device_name_json" "$device_id_json" "$fo_state_topic_json" "$_avty_json" "$_dev_json")"
  publish_discovery_config "${discovery_prefix}/sensor/${node_id}/rec_failover_last/config" \
    "$(printf '{"name":"%s Recording Failover Last Change","uniq_id":"%s_rec_failover_last","stat_t":"%s","dev_cla":"timestamp","ent_cat":"diagnostic","ic":"mdi:sd",%s,%s}' \
      "$device_name_json" "$device_id_json" "$fo_last_topic_json" "$_avty_json" "$_dev_json")"

  # Switches (Interactive Toggles)
  for cmd in ir_led front_led red_led motion_detection night_mode auto_night_mode privacy; do
    uniq_id="${node_id}_${cmd}"
    # Fixed friendly names. The previous `sed 's/\b./\u&/g'` used GNU-only \b and
    # \u, which busybox sed does not implement — it produced mangled names like
    # "uir uLED" in Home Assistant. A case over the known set is fork-free and
    # renders correctly on-device.
    case "$cmd" in
      ir_led)           name_suffix="IR LED" ;;
      front_led)        name_suffix="Front LED" ;;
      red_led)          name_suffix="Red LED" ;;
      motion_detection) name_suffix="Motion Detection" ;;
      night_mode)       name_suffix="Night Vision" ;;
      auto_night_mode)  name_suffix="Auto Night Mode" ;;
      privacy)          name_suffix="Privacy Mode" ;;
      *)                name_suffix="$cmd" ;;
    esac
    ic="mdi:toggle-switch"
    [ "$cmd" = "ir_led" ] && ic="mdi:eye-outline"
    [ "$cmd" = "front_led" ] && ic="mdi:led-on"
    [ "$cmd" = "red_led" ] && ic="mdi:led-variant-on"
    [ "$cmd" = "motion_detection" ] && ic="mdi:motion-sensor"
    [ "$cmd" = "night_mode" ] && ic="mdi:weather-night"
    [ "$cmd" = "auto_night_mode" ] && ic="mdi:theme-light-dark"
    [ "$cmd" = "privacy" ] && ic="mdi:eye-off"

    stat_field="${cmd}_on"
    [ "$cmd" = "motion_detection" ] && stat_field="motion_enabled"
    [ "$cmd" = "auto_night_mode" ] && stat_field="auto_night_enabled"

    switch_cfg_topic="${discovery_prefix}/switch/${node_id}/${cmd}/config"
    switch_cfg_payload="$(printf '{"name":"%s %s","uniq_id":"%s","stat_t":"%s","val_tpl":"{{ \"ON\" if value_json.%s == 1 else \"OFF\" }}","cmd_t":"%s","pl_on":"{\"cmd\":\"%s\",\"value\":\"on\"}","pl_off":"{\"cmd\":\"%s\",\"value\":\"off\"}","stat_on":"ON","stat_off":"OFF","avty_t":"%s","ic":"%s","dev":{"ids":["%s"],"name":"%s","mf":"Morgeek","mdl":"TC100/AK3918"}}' "$device_name_json" "$name_suffix" "$uniq_id" "$health_topic_json" "$stat_field" "$cmd_json" "$cmd" "$cmd" "$avail_topic_json" "$ic" "$device_id_json" "$device_name_json")"
    publish_discovery_config "$switch_cfg_topic" "$switch_cfg_payload"
  done

  # Privacy Shield was removed on 3.0 (it only stopped services until the reboot): drop the entity older versions announced
  publish_discovery_config "${discovery_prefix}/switch/${node_id}/privacy_shield/config" ""

  for cmd in local_recording flip mirror; do
    uniq_id="${node_id}_${cmd}"
    case "$cmd" in
      local_recording) name_suffix="Local Recording"; ic="mdi:record-rec"; stat_field="rec_local_on" ;;
      flip)            name_suffix="Flip Vertical"; ic="mdi:flip-vertical"; stat_field="flip_on" ;;
      mirror)          name_suffix="Mirror Horizontal"; ic="mdi:flip-horizontal"; stat_field="mirror_on" ;;
    esac
    switch_cfg_topic="${discovery_prefix}/switch/${node_id}/${cmd}/config"
    switch_cfg_payload="$(printf '{"name":"%s %s","uniq_id":"%s","stat_t":"%s","val_tpl":"{{ \"ON\" if value_json.%s == 1 else \"OFF\" }}","cmd_t":"%s","pl_on":"{\"cmd\":\"%s\",\"value\":\"on\"}","pl_off":"{\"cmd\":\"%s\",\"value\":\"off\"}","stat_on":"ON","stat_off":"OFF","avty_t":"%s","ic":"%s","dev":{"ids":["%s"],"name":"%s","mf":"Morgeek","mdl":"TC100/AK3918"}}' "$device_name_json" "$name_suffix" "$uniq_id" "$health_topic_json" "$stat_field" "$cmd_json" "$cmd" "$cmd" "$avail_topic_json" "$ic" "$device_id_json" "$device_name_json")"
    publish_discovery_config "$switch_cfg_topic" "$switch_cfg_payload"
  done

  # Additional V3 Telemetry Sensors (Wi-Fi Quality, Storage Used, IP Address)
  publish_discovery_config "${discovery_prefix}/sensor/${node_id}/wifi_quality/config" \
    "$(printf '{"name":"%s Wi-Fi Quality","uniq_id":"%s_wifi_quality","stat_t":"%s","val_tpl":"{{ value_json.diag.wifi_quality }}","unit_of_meas":"%%","stat_cla":"measurement","ent_cat":"diagnostic","ic":"mdi:wifi-check",%s,%s}' \
      "$device_name_json" "$device_id_json" "$health_topic_json" "$_avty_json" "$_dev_json")"
  publish_discovery_config "${discovery_prefix}/sensor/${node_id}/storage_used/config" \
    "$(printf '{"name":"%s Storage Used","uniq_id":"%s_storage_used","stat_t":"%s","val_tpl":"{{ value_json.storage_used_percent }}","unit_of_meas":"%%","stat_cla":"measurement","ent_cat":"diagnostic","ic":"mdi:harddisk",%s,%s}' \
      "$device_name_json" "$device_id_json" "$health_topic_json" "$_avty_json" "$_dev_json")"
  publish_discovery_config "${discovery_prefix}/sensor/${node_id}/ip_address/config" \
    "$(printf '{"name":"%s IP Address","uniq_id":"%s_ip_address","stat_t":"%s","val_tpl":"{{ value_json.primary_ip }}","ent_cat":"diagnostic","ic":"mdi:ip-network",%s,%s}' \
      "$device_name_json" "$device_id_json" "$health_topic_json" "$_avty_json" "$_dev_json")"

  # Live image tuning (number/select/switch). State: retained <root>/isp/state.
  if command -v isp_tune_json >/dev/null 2>&1; then
    isp_state_json="$(json_escape "${MQTT_TOPIC_ROOT}/isp/state")"
    for isp_key in brightness contrast saturation sharpness denoise hue exposure_max_pct; do
      case "$isp_key" in
        brightness) isp_name="Brightness"; isp_ic="mdi:brightness-6"; isp_min=-50; isp_max=50; isp_step=1; isp_tpl="{{ value_json.conf.BRIGHTNESS }}" ;;
        contrast) isp_name="Contrast"; isp_ic="mdi:contrast-box"; isp_min=-50; isp_max=50; isp_step=1; isp_tpl="{{ value_json.conf.CONTRAST }}" ;;
        saturation) isp_name="Saturation"; isp_ic="mdi:palette"; isp_min=-50; isp_max=50; isp_step=1; isp_tpl="{{ value_json.conf.SATURATION }}" ;;
        sharpness) isp_name="Sharpness"; isp_ic="mdi:image-filter-center-focus"; isp_min=-50; isp_max=50; isp_step=1; isp_tpl="{{ value_json.conf.SHARPNESS }}" ;;
        denoise) isp_name="Noise Reduction"; isp_ic="mdi:blur"; isp_min=-50; isp_max=50; isp_step=1; isp_tpl="{{ value_json.conf.DENOISE or 0 }}" ;;
        hue) isp_name="Hue"; isp_ic="mdi:palette-swatch"; isp_min=-50; isp_max=50; isp_step=1; isp_tpl="{{ value_json.conf.HUE }}" ;;
        exposure_max_pct) isp_name="Exposure Cap"; isp_ic="mdi:camera-timer"; isp_min=0; isp_max=100; isp_step=5; isp_tpl="{{ value_json.conf.EXPOSURE_MAX_PCT or 0 }}" ;;
      esac
      isp_cmd_tpl_json="$(json_escape "{\"cmd\":\"isp_${isp_key}\",\"value\":\"{{ value | int }}\"}")"
      isp_tpl_json="$(json_escape "$isp_tpl")"
      isp_unit=""
      [ "$isp_key" = "exposure_max_pct" ] && isp_unit=',"unit_of_meas":"%"'
      publish_discovery_config "${discovery_prefix}/number/${node_id}/isp_${isp_key}/config" \
        "$(printf '{"name":"%s %s","uniq_id":"%s_isp_%s","stat_t":"%s","val_tpl":"%s","cmd_t":"%s","cmd_tpl":"%s","min":%s,"max":%s,"step":%s,"mode":"slider","ent_cat":"config"%s,"avty_t":"%s","ic":"%s","dev":{"ids":["%s"],"name":"%s","mf":"Morgeek","mdl":"TC100/AK3918"}}' \
          "$device_name_json" "$isp_name" "$device_id_json" "$isp_key" "$isp_state_json" "$isp_tpl_json" "$cmd_json" "$isp_cmd_tpl_json" "$isp_min" "$isp_max" "$isp_step" "$isp_unit" "$avail_topic_json" "$isp_ic" "$device_id_json" "$device_name_json")"
    done
    # Anti-flicker (POWER_HZ: unchanged, 50, 60, auto — applied live by tc100_rtsp whatever ISP_TUNE is).
    isp_hz_tpl_json="$(json_escape "{{ value_json.conf.POWER_HZ | string if value_json.conf.POWER_HZ else 'unchanged' }}")"
    isp_hz_cmd_json="$(json_escape "{\"cmd\":\"isp_power_hz\",\"value\":\"{{ value }}\"}")"
    publish_discovery_config "${discovery_prefix}/select/${node_id}/isp_power_hz/config" \
      "$(printf '{"name":"%s Anti-flicker","uniq_id":"%s_isp_power_hz","stat_t":"%s","val_tpl":"%s","cmd_t":"%s","cmd_tpl":"%s","options":["unchanged","50","60","auto"],"ent_cat":"config","avty_t":"%s","ic":"mdi:sine-wave","dev":{"ids":["%s"],"name":"%s","mf":"Morgeek","mdl":"TC100/AK3918"}}' \
        "$device_name_json" "$device_id_json" "$isp_state_json" "$isp_hz_tpl_json" "$cmd_json" "$isp_hz_cmd_json" "$avail_topic_json" "$device_id_json" "$device_name_json")"
    isp_en_tpl_json="$(json_escape "{{ 'ON' if value_json.enabled == 1 else 'OFF' }}")"
    isp_pl_on_json="$(json_escape '{"cmd":"isp_tune","value":"on"}')"
    isp_pl_off_json="$(json_escape '{"cmd":"isp_tune","value":"off"}')"
    publish_discovery_config "${discovery_prefix}/switch/${node_id}/isp_tune/config" \
      "$(printf '{"name":"%s Image Tuning","uniq_id":"%s_isp_tune","stat_t":"%s","val_tpl":"%s","cmd_t":"%s","pl_on":"%s","pl_off":"%s","stat_on":"ON","stat_off":"OFF","ent_cat":"config","avty_t":"%s","ic":"mdi:tune","dev":{"ids":["%s"],"name":"%s","mf":"Morgeek","mdl":"TC100/AK3918"}}' \
        "$device_name_json" "$device_id_json" "$isp_state_json" "$isp_en_tpl_json" "$cmd_json" "$isp_pl_on_json" "$isp_pl_off_json" "$avail_topic_json" "$device_id_json" "$device_name_json")"
  fi

  # Maintenance Entities (Buttons/Select)
  reboot_btn_topic="${discovery_prefix}/button/${node_id}/reboot/config"
  reboot_btn_payload="$(printf '{"name":"%s Reboot","uniq_id":"%s_reboot","cmd_t":"%s","payload_press":"{\"cmd\":\"reboot\"}","avty_t":"%s","ic":"mdi:restart","dev":{"ids":["%s"],"name":"%s","mf":"Morgeek","mdl":"TC100/AK3918"}}' "$device_name_json" "$device_id_json" "$cmd_json" "$avail_topic_json" "$device_id_json" "$device_name_json")"
  # MQTT_ADMIN_CMDS=0: the button would only be refused, so it is withdrawn (empty retained payload)
  mqtt_admin_cmds_enabled || reboot_btn_payload=""
  publish_discovery_config "$reboot_btn_topic" "$reboot_btn_payload"

  snapshot_btn_topic="${discovery_prefix}/button/${node_id}/snapshot/config"
  snapshot_btn_payload="$(printf '{"name":"%s Take Snapshot","uniq_id":"%s_snapshot","cmd_t":"%s","payload_press":"{\"cmd\":\"snapshot\"}","avty_t":"%s","ic":"mdi:camera","dev":{"ids":["%s"],"name":"%s","mf":"Morgeek","mdl":"TC100/AK3918"}}' "$device_name_json" "$device_id_json" "$cmd_json" "$avail_topic_json" "$device_id_json" "$device_name_json")"
  publish_discovery_config "$snapshot_btn_topic" "$snapshot_btn_payload"

  # the Play Chime button is gone (chime removed on 2026-11-06): an empty config drops what older versions announced
  publish_discovery_config "${discovery_prefix}/button/${node_id}/chime/config" ""

  siren_btn_topic="${discovery_prefix}/button/${node_id}/siren/config"
  siren_btn_payload="$(printf '{"name":"%s Sound Siren","uniq_id":"%s_siren","cmd_t":"%s","payload_press":"{\"cmd\":\"play_sound\",\"value\":\"siren\"}","avty_t":"%s","ic":"mdi:bullhorn","dev":{"ids":["%s"],"name":"%s","mf":"Morgeek","mdl":"TC100/AK3918"}}' "$device_name_json" "$device_id_json" "$cmd_json" "$avail_topic_json" "$device_id_json" "$device_name_json")"
  publish_discovery_config "$siren_btn_topic" "$siren_btn_payload"

  update_cfg_topic="${discovery_prefix}/update/${node_id}/firmware/config"
  update_cfg_payload="$(printf '{"name":"%s Firmware","uniq_id":"%s_update","stat_t":"%s","val_tpl":"{{ value_json.update_status if value_json.update_status is defined else \"none\" }}","cmd_t":"%s","pl_inst":"{\"cmd\":\"update_install\"}","avty_t":"%s","dev":{"ids":["%s"],"name":"%s","mf":"Morgeek","mdl":"TC100/AK3918"}}' "$device_name_json" "$device_id_json" "${MQTT_TOPIC_ROOT}/update/state" "$cmd_json" "$avail_topic_json" "$device_id_json" "$device_name_json")"
  publish_discovery_config "$update_cfg_topic" "$update_cfg_payload"

  profile_select_cfg_topic="${discovery_prefix}/select/${node_id}/profile/config"
  profile_select_cfg_payload="$(printf '{"name":"%s Profile Preset","uniq_id":"%s_profile_select","cmd_t":"%s","stat_t":"%s","options":["balanced","low-cpu","rtsp-only"],"val_tpl":"{{ value_json.perfprofile }}","cmd_tpl":"%s","avty_t":"%s","pl_avail":"online","pl_not_avail":"offline","ic":"mdi:tune-variant","dev":{"ids":["%s"],"name":"%s","mf":"Morgeek","mdl":"TC100/AK3918"}}' "$device_name_json" "$device_id_json" "$cmd_json" "$health_topic_json" "$cmd_profile_tpl_json" "$avail_topic_json" "$device_id_json" "$device_name_json")"
  publish_discovery_config "$profile_select_cfg_topic" "$profile_select_cfg_payload"

  presence_select_cfg_topic="${discovery_prefix}/select/${node_id}/presence_mode/config"
  presence_select_cfg_payload="$(printf '{"name":"%s Presence Mode","uniq_id":"%s_presence_mode","cmd_t":"%s","stat_t":"%s","options":["present","away","night","custom"],"val_tpl":"{{ value_json.presence_mode }}","cmd_tpl":"%s","avty_t":"%s","pl_avail":"online","pl_not_avail":"offline","ic":"mdi:home-account","dev":{"ids":["%s"],"name":"%s","mf":"Morgeek","mdl":"TC100/AK3918"}}' "$device_name_json" "$device_id_json" "$cmd_json" "$health_topic_json" "$cmd_presence_tpl_json" "$avail_topic_json" "$device_id_json" "$device_name_json")"
  publish_discovery_config "$presence_select_cfg_topic" "$presence_select_cfg_payload"
}

init_slow_health_defaults()
{
  slow_web_mode="http"   # plain HTTP only; the key stays in the JSON for HA consumers
  slow_profile="balanced"
  slow_security_hardening_mode=0
  slow_motion_enabled=0
  slow_ftp_enabled=0
  slow_telnet_enabled=0
  slow_rtsp_enabled=0
  slow_onvif_enabled=0
  slow_storage_total_mb=0
  slow_storage_used_mb=0
  slow_storage_avail_mb=0
  slow_storage_used_percent=0
  slow_primary_ip="n/a"
  slow_dns_server_count=0
  slow_port_https_open=0
  slow_port_http_open=0
  slow_port_rtsp_open=0
  slow_port_onvif_open=0
  slow_port_ftp_open=0
  slow_port_telnet_open=0
}

collect_slow_health_metrics()
{
  init_slow_health_defaults

  slow_web_mode="http"
  slow_profile="balanced"
  slow_security_hardening_mode=0
  if [ -f /mnt/config/boot.conf ]; then
    # shellcheck disable=SC1090
    . /mnt/config/boot.conf
    if [ "${LOW_CPU_PROFILE:-0}" = "1" ]; then
      slow_profile="low-cpu"
    fi
    if is_truthy_local "${SECURITY_HARDENING_MODE:-0}"; then
      slow_security_hardening_mode=1
    fi
  fi
  if [ -f /mnt/config/service_trim.conf ]; then
    # shellcheck disable=SC1090
    . /mnt/config/service_trim.conf
    if [ "${SERVICE_TRIM:-0}" = "1" ]; then
      slow_profile="rtsp-only"
    fi
  fi

  read_kv_config_value /mnt/config/ftp.conf PORT 21 var
  sanitize_int_range "$READ_KV_VAL" 1 65535 21 var; ftp_port="$SANITIZE_INT_VAL"
  read_kv_config_value /mnt/config/telnetd.conf TELNET_PORT 23 var
  sanitize_int_range "$READ_KV_VAL" 1 65535 23 var; telnet_port="$SANITIZE_INT_VAL"
  read_kv_config_value /mnt/config/rtspserver.conf PORT 554 var
  sanitize_int_range "$READ_KV_VAL" 1 65535 554 var; rtsp_port="$SANITIZE_INT_VAL"
  read_kv_config_value /mnt/config/onvif.conf ONVIF_PORT 8081 var
  sanitize_int_range "$READ_KV_VAL" 1 65535 8081 var; onvif_port="$SANITIZE_INT_VAL"

  http_port=80

  service_script_running_int /mnt/controlscripts/motion-detection /var/run/detection-monitor.pid var
  slow_motion_enabled="$_ssri_val"
  service_script_running_int /mnt/controlscripts/ftp-server /var/run/ftp-server.pid var
  slow_ftp_enabled="$_ssri_val"
  service_script_running_int /mnt/controlscripts/telnet-server /var/run/telnet-server.pid var
  slow_telnet_enabled="$_ssri_val"
  service_script_running_int /mnt/controlscripts/rtsp-h26x /var/run/v4l2rtspserver.pid var
  slow_rtsp_enabled="$_ssri_val"
  service_script_running_int /mnt/controlscripts/onvif /var/run/onvif.pid var
  slow_onvif_enabled="$_ssri_val"

  slow_primary_ip=""
  [ -r /tmp/camera_ip.txt ] && read -r slow_primary_ip < /tmp/camera_ip.txt
  if [ -z "$slow_primary_ip" ]; then
    slow_primary_ip="$(ifconfig 2>/dev/null | awk '
      /inet addr:[0-9]/{split($2,a,":");if(a[2]!~/^127\./){print a[2];exit}}
      /inet [0-9]/{if($2!~/^127\./){print $2;exit}}')"
  fi
  [ -n "$slow_primary_ip" ] || slow_primary_ip="n/a"
  slow_dns_server_count=0
  if [ -r /etc/resolv.conf ]; then
    while read -r _dk _dv _; do
      [ "$_dk" = "nameserver" ] && [ -n "$_dv" ] && slow_dns_server_count=$((slow_dns_server_count + 1))
    done < /etc/resolv.conf
  fi

  storage_total_kb=0
  storage_used_kb=0
  storage_avail_kb=0
  storage_used_percent=0
  _df_out="$(df -k /mnt 2>/dev/null)"
  [ -n "$_df_out" ] || _df_out="$(df -k / 2>/dev/null)"
  storage_total_kb=""; storage_used_kb=""; storage_avail_kb=""; storage_used_text=""
  if [ -n "$_df_out" ]; then
    _df_rest="${_df_out#*
}"
    [ "$_df_rest" = "$_df_out" ] && _df_rest=""
    # shellcheck disable=SC2086
    set -- $_df_rest
    if [ $# -ge 5 ]; then
      storage_total_kb="$2"
      storage_used_kb="$3"
      storage_avail_kb="$4"
      storage_used_text="$5"
    fi
  fi
  case "$storage_total_kb" in ''|*[!0-9]*) storage_total_kb=0 ;; esac
  case "$storage_used_kb" in ''|*[!0-9]*) storage_used_kb=0 ;; esac
  case "$storage_avail_kb" in ''|*[!0-9]*) storage_avail_kb=0 ;; esac
  storage_used_percent="${storage_used_text%\%}"
  case "$storage_used_percent" in ''|*[!0-9]*) storage_used_percent=0 ;; esac
  if [ "$storage_used_percent" -le 0 ] && [ "$storage_total_kb" -gt 0 ]; then
    storage_used_percent=$((100 * storage_used_kb / storage_total_kb))
  fi
  slow_storage_total_mb=$((storage_total_kb / 1024))
  slow_storage_used_mb=$((storage_used_kb / 1024))
  slow_storage_avail_mb=$((storage_avail_kb / 1024))
  slow_storage_used_percent="$storage_used_percent"

  if [ -r /proc/net/tcp ] || [ -r /proc/net/tcp6 ]; then
    slow_port_http_open=0
    slow_port_rtsp_open=0
    slow_port_onvif_open=0
    slow_port_ftp_open=0
    slow_port_telnet_open=0
    for _pn_f in /proc/net/tcp /proc/net/tcp6; do
      [ -r "$_pn_f" ] || continue
      while read -r _pn_sl _pn_loc _pn_rem _pn_st _pn_rest; do
        [ "$_pn_st" = "0A" ] || continue
        _pn_p="${_pn_loc##*:}"
        case "$_pn_p" in ''|*[!0-9A-Fa-f]*) continue ;; esac
        _pn_d=$((0x$_pn_p))
        [ "$_pn_d" -eq "$http_port" ] && slow_port_http_open=1
        [ "$_pn_d" -eq "$rtsp_port" ] && slow_port_rtsp_open=1
        [ "$_pn_d" -eq "$onvif_port" ] && slow_port_onvif_open=1
        [ "$_pn_d" -eq "$ftp_port" ] && slow_port_ftp_open=1
        [ "$_pn_d" -eq "$telnet_port" ] && slow_port_telnet_open=1
      done < "$_pn_f"
    done
  else
    listen_tcp="$(netstat -lnt 2>/dev/null)"
    if [ -z "$listen_tcp" ]; then
      listen_tcp="$(netstat -ln 2>/dev/null)"
    fi
    collect_port_states_from_netstat "$listen_tcp" "$http_port" "$rtsp_port" "$onvif_port" "$ftp_port" "$telnet_port"
  fi
}

save_slow_health_cache()
{
  _get_now_ts var
  now_ts="$_gts_now"
  [ "$now_ts" -gt 0 ] || return 0
  {
    printf 'ts=%s\n' "$now_ts"
    printf 'web_mode=%s\n' "$slow_web_mode"
    printf 'profile=%s\n' "$slow_profile"
    printf 'security_hardening_mode=%s\n' "$slow_security_hardening_mode"
    printf 'motion_enabled=%s\n' "$slow_motion_enabled"
    printf 'ftp_enabled=%s\n' "$slow_ftp_enabled"
    printf 'telnet_enabled=%s\n' "$slow_telnet_enabled"
    printf 'rtsp_enabled=%s\n' "$slow_rtsp_enabled"
    printf 'onvif_enabled=%s\n' "$slow_onvif_enabled"
    printf 'storage_total_mb=%s\n' "$slow_storage_total_mb"
    printf 'storage_used_mb=%s\n' "$slow_storage_used_mb"
    printf 'storage_avail_mb=%s\n' "$slow_storage_avail_mb"
    printf 'storage_used_percent=%s\n' "$slow_storage_used_percent"
    printf 'primary_ip=%s\n' "$slow_primary_ip"
    printf 'dns_server_count=%s\n' "$slow_dns_server_count"
    printf 'port_https_open=%s\n' "$slow_port_https_open"
    printf 'port_http_open=%s\n' "$slow_port_http_open"
    printf 'port_rtsp_open=%s\n' "$slow_port_rtsp_open"
    printf 'port_onvif_open=%s\n' "$slow_port_onvif_open"
    printf 'port_ftp_open=%s\n' "$slow_port_ftp_open"
    printf 'port_telnet_open=%s\n' "$slow_port_telnet_open"
  } > "$HEALTH_SLOW_CACHE_FILE"
}

load_slow_health_cache()
{
  [ -f "$HEALTH_SLOW_CACHE_FILE" ] || return 1
  init_slow_health_defaults
  cache_ts=0

  while IFS='=' read -r key value; do
    case "$key" in
      ts) cache_ts="$value" ;;
      web_mode) slow_web_mode="$value" ;;
      profile) slow_profile="$value" ;;
      security_hardening_mode) slow_security_hardening_mode="$value" ;;
      motion_enabled) slow_motion_enabled="$value" ;;
      ftp_enabled) slow_ftp_enabled="$value" ;;
      telnet_enabled) slow_telnet_enabled="$value" ;;
      rtsp_enabled) slow_rtsp_enabled="$value" ;;
      onvif_enabled) slow_onvif_enabled="$value" ;;
      storage_total_mb) slow_storage_total_mb="$value" ;;
      storage_used_mb) slow_storage_used_mb="$value" ;;
      storage_avail_mb) slow_storage_avail_mb="$value" ;;
      storage_used_percent) slow_storage_used_percent="$value" ;;
      primary_ip) slow_primary_ip="$value" ;;
      dns_server_count) slow_dns_server_count="$value" ;;
      port_https_open) slow_port_https_open="$value" ;;
      port_http_open) slow_port_http_open="$value" ;;
      port_rtsp_open) slow_port_rtsp_open="$value" ;;
      port_onvif_open) slow_port_onvif_open="$value" ;;
      port_ftp_open) slow_port_ftp_open="$value" ;;
      port_telnet_open) slow_port_telnet_open="$value" ;;
    esac
  done < "$HEALTH_SLOW_CACHE_FILE"

  case "$cache_ts" in
    ''|*[!0-9]*) return 1 ;;
  esac

  _get_now_ts var
  now_ts="$_gts_now"
  [ "$cache_ts" -le "$now_ts" ] || return 1
  age=$((now_ts - cache_ts))
  [ "$age" -le "$MQTT_HEALTH_SLOW_CACHE_TTL_SECONDS" ] || return 1

  case "$slow_security_hardening_mode" in ''|*[!0-9]*) slow_security_hardening_mode=0 ;; esac
  case "$slow_motion_enabled" in ''|*[!0-9]*) slow_motion_enabled=0 ;; esac
  case "$slow_ftp_enabled" in ''|*[!0-9]*) slow_ftp_enabled=0 ;; esac
  case "$slow_telnet_enabled" in ''|*[!0-9]*) slow_telnet_enabled=0 ;; esac
  case "$slow_rtsp_enabled" in ''|*[!0-9]*) slow_rtsp_enabled=0 ;; esac
  case "$slow_onvif_enabled" in ''|*[!0-9]*) slow_onvif_enabled=0 ;; esac
  case "$slow_storage_total_mb" in ''|*[!0-9]*) slow_storage_total_mb=0 ;; esac
  case "$slow_storage_used_mb" in ''|*[!0-9]*) slow_storage_used_mb=0 ;; esac
  case "$slow_storage_avail_mb" in ''|*[!0-9]*) slow_storage_avail_mb=0 ;; esac
  case "$slow_storage_used_percent" in ''|*[!0-9]*) slow_storage_used_percent=0 ;; esac
  case "$slow_dns_server_count" in ''|*[!0-9]*) slow_dns_server_count=0 ;; esac
  case "$slow_port_https_open" in ''|*[!0-9]*) slow_port_https_open=0 ;; esac
  case "$slow_port_http_open" in ''|*[!0-9]*) slow_port_http_open=0 ;; esac
  case "$slow_port_rtsp_open" in ''|*[!0-9]*) slow_port_rtsp_open=0 ;; esac
  case "$slow_port_onvif_open" in ''|*[!0-9]*) slow_port_onvif_open=0 ;; esac
  case "$slow_port_ftp_open" in ''|*[!0-9]*) slow_port_ftp_open=0 ;; esac
  case "$slow_port_telnet_open" in ''|*[!0-9]*) slow_port_telnet_open=0 ;; esac
  [ -n "$slow_primary_ip" ] || slow_primary_ip="n/a"
  slow_web_mode="http"
  case "$slow_profile" in balanced|low-cpu|rtsp-only) ;; *) slow_profile="balanced" ;; esac

  return 0
}

load_or_collect_slow_health_metrics()
{
  if load_slow_health_cache; then
    return 0
  fi
  collect_slow_health_metrics
  save_slow_health_cache
}

# Diagnostics for Home Assistant, read from /proc and tmpfs without forks
# except one dmesg|grep for SD card errors. Sets diag_payload (JSON object).
build_diag_payload()
{
  wifi_signal_read   # scripts/wifi-signal.sh: the one reader of the signal
  _dg_rssi="${WIFI_DBM:-null}"; _dg_qual="${WIFI_QUAL:-null}"
  _dg_rxdrop=null
  while read -r _dg_if _dg_rest; do
    case "$_dg_if" in
      # "wlan0: 123 ..." or "wlan0:123 ..." (no space once the counter is
      # large): rx_bytes rx_packets rx_errs rx_drop ...
      wlan0:*) set -- ${_dg_if#wlan0:} $_dg_rest; _dg_rxdrop="$4"; break ;;
    esac
  done < /proc/net/dev
  _dg_paws=0; _dg_retrans=null; _dg_h=""
  while read -r _dg_k _dg_rest; do
    case "$_dg_k" in
      TcpExt:)
        if [ -z "$_dg_h" ]; then _dg_h="$_dg_rest"; else
          set -- $_dg_h; _dg_i=0
          for _dg_v in $_dg_rest; do _dg_i=$((_dg_i + 1)); eval "_dg_n=\${$_dg_i}"
            [ "$_dg_n" = PAWSPassive ] && { _dg_paws="$_dg_v"; break; }; done
          _dg_h=""; fi ;;
    esac
  done < /proc/net/netstat
  _dg_h=""
  while read -r _dg_k _dg_rest; do
    case "$_dg_k" in
      Tcp:)
        if [ -z "$_dg_h" ]; then _dg_h="$_dg_rest"; else
          set -- $_dg_h; _dg_i=0
          for _dg_v in $_dg_rest; do _dg_i=$((_dg_i + 1)); eval "_dg_n=\${$_dg_i}"
            [ "$_dg_n" = RetransSegs ] && { _dg_retrans="$_dg_v"; break; }; done
          _dg_h=""; fi ;;
    esac
  done < /proc/net/snmp
  _dg_avail=null; _dg_free=0; _dg_buf=0; _dg_cache=0
  while read -r _dg_k _dg_v _dg_u; do
    case "$_dg_k" in
      MemAvailable:) _dg_avail="$_dg_v"; break ;;
      MemFree:) _dg_free="$_dg_v" ;; Buffers:) _dg_buf="$_dg_v" ;; Cached:) _dg_cache="$_dg_v" ;;
    esac
  done < /proc/meminfo
  [ "$_dg_avail" = null ] && [ "$_dg_free" -gt 0 ] 2>/dev/null && _dg_avail=$((_dg_free + _dg_buf + _dg_cache))
  _dg_sound=null
  if [ -r /var/run/sound_level ]; then
    read -r _dg_sts _dg_rms _dg_rest < /var/run/sound_level
    case "$_dg_sts" in ''|*[!0-9]*) ;; *)
      [ $((now_ts - _dg_sts)) -le 15 ] && case "$_dg_rms" in -[0-9]*|0) _dg_sound="$_dg_rms" ;; esac ;;
    esac
  fi
  _dg_lum=null; _dg_day=null
  # These files have no trailing newline: read sets the value but returns 1.
  _dg_v=""; read -r _dg_v < /var/run/lum 2>/dev/null
  [ -z "$_dg_v" ] && read -r _dg_v < /tmp/cam_luma 2>/dev/null
  case "$_dg_v" in ''|*[!0-9]*) ;; *) _dg_lum="$_dg_v" ;; esac
  _dg_v=""; read -r _dg_v < /var/run/vday 2>/dev/null
  case "$_dg_v" in
    0|1) _dg_day="$_dg_v" ;;
    *) [ -f /tmp/tc100_bw ] && _dg_day=0 || _dg_day=1 ;;
  esac
  _dg_ro=0; _dg_sdmount=0
  while read -r _dg_dev _dg_mp _dg_fs _dg_opt _dg_rest; do
    if [ "$_dg_mp" = /mnt ] || [ "$_dg_mp" = /mnt/sd ]; then
      [ "$_dg_fs" = vfat ] && _dg_sdmount=1
    fi
    [ "$_dg_mp" = /mnt ] || continue
    case "$_dg_dev" in /dev/mmc*) case "$_dg_opt" in ro,*|ro) _dg_ro=1 ;; esac ;; esac
  done < /proc/mounts
  # v3/linux66-sd/sdinfo-sd.sh (web-guard.sh, every minute) is the single scanner
  # of the kernel log for card errors; fall back to dmesg only when /tmp/sd-health is absent.
  _dg_fat=0
  _dg_sdst=""
  _dg_sdprob=0
  if [ -r /tmp/sd-health ]; then
    while IFS='=' read -r _dg_k _dg_v; do
      case "$_dg_k" in
        state) _dg_sdst="$_dg_v" ;;
        errors) case "$_dg_v" in ''|*[!0-9]*) ;; *) [ "$_dg_v" -gt "$_dg_fat" ] && _dg_fat="$_dg_v" ;; esac ;;
        readonly) [ "$_dg_v" = 1 ] && _dg_ro=1 ;;
      esac
    done < /tmp/sd-health
    case "$_dg_sdst" in failing|readonly|errors) _dg_sdprob=1 ;; esac
  else
    _dg_fat="$(dmesg 2>/dev/null | grep -c -E 'FAT-fs .*error|exFAT.*error|I/O error.*mmcblk|get_card_status wait too long')"
    case "$_dg_fat" in ''|*[!0-9]*) _dg_fat=0 ;; esac
  fi
  { [ "$_dg_ro" = 1 ] || [ "$_dg_fat" -gt 0 ]; } && _dg_sdprob=1
  case "$_dg_sdst" in *[!a-z]*) _dg_sdst="" ;; esac
  if [ -z "$_dg_sdst" ]; then
    if [ "$_dg_sdmount" = 1 ]; then
      _dg_sdst="mounted"
    elif [ -f /tmp/flashmode ]; then
      _dg_sdst="flash_only"
    fi
  fi
  # Playing clients and skipped frames of tc100_rtsp: /var/run/tc100_rtsp.stat ("key value" lines, rewritten every 5 s
  # with its STAT line: clients = RTSP clients over TCP and UDP, dropped = frames skipped for slow clients); ignored when
  # older than 60 s. Without it (tc100_rtsp stopped or an old build): the established TCP connections on port 554, no
  # drop count. (The 2.x lite server's /var/run/tc100rtsp, read here up to the rc31, does not exist on 3.0.)
  _dg_rc=null; _dg_rd=null
  if [ -n "$(find /var/run/tc100_rtsp.stat -mmin -1 2>/dev/null)" ]; then
    while read -r _dg_k _dg_v _dg_rest; do
      case "$_dg_k" in
        clients) case "$_dg_v" in ''|*[!0-9]*) ;; *) _dg_rc="$_dg_v" ;; esac ;;
        dropped) case "$_dg_v" in ''|*[!0-9]*) ;; *) _dg_rd="$_dg_v" ;; esac ;;
      esac
    done < /var/run/tc100_rtsp.stat
  elif [ -r /proc/net/tcp ]; then
    _dg_rc=0; _dg_rd=0
    while read -r _dg_sl _dg_loc _dg_rem _dg_st _dg_rest; do
      [ "$_dg_st" = "01" ] || continue
      case "$_dg_loc" in *:022A) _dg_rc=$((_dg_rc + 1)) ;; esac
    done < /proc/net/tcp
  fi
  # Why the camera last started (scripts/reboot-tracker.sh, written at boot)
  # and how many unexpected restarts the kept history holds.
  _dg_boot=unknown
  _dg_lrr=""
  [ -r /tmp/last-reboot-reason ] && IFS= read -r _dg_lrr < /tmp/last-reboot-reason
  case "$_dg_lrr" in
    requested*) _dg_boot=requested ;; UNEXPECTED*) _dg_boot=unexpected ;;
    *) [ -f /tmp/flashmode ] && _dg_boot=flash_boot ;;
  esac
  _dg_unexp=0
  for _dg_h in /mnt/config/log/reboot-history.log /mnt/log/reboot-history.log; do
    [ -r "$_dg_h" ] || continue
    while IFS= read -r _dg_hl || [ -n "$_dg_hl" ]; do
      case "$_dg_hl" in *UNEXPECTED*) _dg_unexp=$((_dg_unexp + 1)) ;; esac
    done < "$_dg_h"
    break
  done
  # Wi-Fi quality over the last hour (scripts/wifi-quality.sh, boot.conf WIFI_QUALITY=1): null when it is off.
  _dg_wloss=null; _dg_wretry=null; _dg_wmin=null
  if [ -r /tmp/wifi-quality ]; then
    while IFS='=' read -r _dg_k _dg_v; do
      case "$_dg_v" in ''|*[!0-9-]*) continue ;; esac
      case "$_dg_k" in
        loss_pct_1h) _dg_wloss="$_dg_v" ;; retries_1h) _dg_wretry="$_dg_v" ;; rssi_min_1h) _dg_wmin="$_dg_v" ;;
      esac
    done < /tmp/wifi-quality
  fi
  # scripts/health-facts.sh (housekeeper job, 5 min): Wi-Fi network, length of the last outage, room taken by the settings
  _dg_ssid=; _dg_out=null; _dg_cfg=null
  if [ -r /tmp/health-facts ]; then
    while IFS='=' read -r _dg_k _dg_v; do
      case "$_dg_k" in
        ssid) case "$_dg_v" in *\\*|*\"*) ;; *) _dg_ssid="$_dg_v" ;; esac ;;
        outage_s) case "$_dg_v" in ''|*[!0-9]*) ;; *) _dg_out="$_dg_v" ;; esac ;;
        cfg_pct) case "$_dg_v" in ''|*[!0-9]*) ;; *) _dg_cfg="$_dg_v" ;; esac ;;
      esac
    done < /tmp/health-facts
  fi
  diag_payload="{\"wifi_rssi_dbm\":${_dg_rssi},\"wifi_quality\":${_dg_qual},\"wifi_rx_drop\":${_dg_rxdrop},\"tcp_paws_drop\":${_dg_paws},\"tcp_retrans\":${_dg_retrans},\"mem_available_kb\":${_dg_avail},\"sound_db\":${_dg_sound},\"light_level\":${_dg_lum},\"day_mode\":${_dg_day},\"sd_readonly\":${_dg_ro},\"sd_errors\":${_dg_fat},\"sd_problem\":${_dg_sdprob},\"sd_state\":\"${_dg_sdst:-unknown}\",\"rtsp_clients\":${_dg_rc},\"rtsp_drops\":${_dg_rd},\"last_boot\":\"${_dg_boot}\",\"unexpected_restarts\":${_dg_unexp},\"wifi_loss_pct\":${_dg_wloss},\"wifi_tx_retries\":${_dg_wretry},\"wifi_rssi_min\":${_dg_wmin},\"wifi_ssid\":\"${_dg_ssid}\",\"last_outage_s\":${_dg_out},\"settings_used_pct\":${_dg_cfg}}"
}

build_health_payload()
{
  [ "$BTIME" -gt 0 ] || _load_btime
  read -r uptime_raw _ < /proc/uptime
  uptime_seconds="${uptime_raw%.*}"
  case "$uptime_seconds" in
    ''|*[!0-9]*) uptime_seconds=0 ;;
  esac
  now_ts=$((BTIME + uptime_seconds))
  [ "$now_ts" -gt 0 ] || now_ts=0
  reboot_epoch="$BTIME"

  get_current_cpu_usage var 2>/dev/null
  cpu="$CPU_USAGE_VAL"
  case "$cpu" in
    ''|*[!0-9]*) cpu=0 ;;
  esac

  mem_total=0; _hp_free=0; _hp_buf=0; _hp_cache=0; _hp_srec=0; _hp_shmem=0; _hp_avail=0
  if [ -r /proc/meminfo ]; then
    while IFS=' :' read -r _hp_k _hp_v _; do
      case "$_hp_k" in
        MemTotal) mem_total="$_hp_v" ;;
        MemAvailable) _hp_avail="$_hp_v" ;;
        MemFree) _hp_free="$_hp_v" ;;
        Buffers) _hp_buf="$_hp_v" ;;
        Cached) _hp_cache="$_hp_v" ;;
        SReclaimable) _hp_srec="$_hp_v" ;;
        Shmem) _hp_shmem="$_hp_v" ;;
      esac
    done < /proc/meminfo
  fi
  case "$mem_total" in ''|*[!0-9]*) mem_total=0 ;; esac
  [ "$_hp_avail" -gt 0 ] 2>/dev/null || _hp_avail=$((_hp_free + _hp_buf + _hp_cache + _hp_srec - _hp_shmem))
  mem_used=$((mem_total - _hp_avail))
  [ "$mem_used" -ge 0 ] 2>/dev/null || mem_used=0

  if [ "$mem_total" -gt 0 ]; then
    ram_percent=$((100 * mem_used / mem_total))
  else
    ram_percent=0
  fi

  read_chip_temperature
  read_power_telemetry

  chip_temp_json="null"
  if [ -n "$chip_temp_c" ]; then
    chip_temp_json="$chip_temp_c"
  fi

  power_voltage_mv_json="null"
  if [ "$power_voltage_mv" -gt 0 ]; then
    power_voltage_mv_json="$power_voltage_mv"
  fi
  power_estimated_mw_json="null"
  if [ "$power_estimated_mw" -gt 0 ] || [ "$power_estimated_enabled_json" -eq 1 ]; then
    power_estimated_mw_json="$power_estimated_mw"
  fi
  power_estimated_current_ma_json="null"
  if [ "$power_estimated_current_ma" -gt 0 ] && [ "$power_estimated_enabled_json" -eq 1 ]; then
    power_estimated_current_ma_json="$power_estimated_current_ma"
  fi

  load_or_collect_slow_health_metrics
  web_mode="$slow_web_mode"
  profile="$slow_profile"
  security_hardening_mode="$slow_security_hardening_mode"
  motion_enabled="$slow_motion_enabled"
  ftp_enabled="$slow_ftp_enabled"
  telnet_enabled="$slow_telnet_enabled"
  rtsp_enabled="$slow_rtsp_enabled"
  onvif_enabled="$slow_onvif_enabled"

  if [ -r /sys/class/leds/blue_led/brightness ]; then
    read_int_file_value /sys/class/leds/blue_led/brightness 0 var
  else
    read_int_file_value /sys/class/leds/blue/brightness 0 var
  fi
  front_led_on="$READ_INT_VAL"
  privacy_on=0; [ -f /tmp/tc100_privacy ] && privacy_on=1
  if [ -r /sys/class/leds/red_led/brightness ]; then
    read_int_file_value /sys/class/leds/red_led/brightness 0 var
  else
    read_int_file_value /sys/class/leds/red/brightness 0 var
  fi
  red_led_on="$READ_INT_VAL"
  if [ -r /sys/class/leds/ir/brightness ]; then
    read_int_file_value /sys/class/leds/ir/brightness 0 var
  else
    read_int_file_value /sys/user-gpio/ir-led 0 var
  fi
  ir_led_on="$READ_INT_VAL"

  night_mode_on=0
  read_int_file_value /var/run/vday 1 var
  if [ "$READ_INT_VAL" -eq 0 ] || [ -f /tmp/tc100_bw ]; then
    night_mode_on=1
  fi
  auto_night_enabled=0
  _and_pid=""
  [ -r /var/run/auto-night-detection.pid ] && read -r _and_pid < /var/run/auto-night-detection.pid
  if [ -n "$_and_pid" ] && kill -0 "$_and_pid" 2>/dev/null; then
    auto_night_enabled=1
  elif [ "$(/mnt/bin/setconf -g n 2>/dev/null)" = "2" ]; then
    auto_night_enabled=1
  fi
  rec_local_on=0
  if [ -r /mnt/config/boot.conf ]; then
    read_kv_config_value /mnt/config/boot.conf REC_LOCAL 0 var
    is_truthy_local "$READ_KV_VAL" && rec_local_on=1
  fi
  flip_on=0; mirror_on=0
  if [ -r /mnt/config/rtspserver.conf ]; then
    read_kv_config_value /mnt/config/rtspserver.conf imageflip 0 var
    case "$READ_KV_VAL" in
      1) flip_on=1 ;;
      2) mirror_on=1 ;;
      3) flip_on=1; mirror_on=1 ;;
    esac
  fi

  motion_active=0
  if [ -r /tmp/rec_control ]; then
    read -r motion_active < /tmp/rec_control 2>/dev/null
  fi
  case "$motion_active" in
    0|1) ;;
    *) motion_active=0 ;;	# tc100_rtsp writes 0 or 1 into the file (the 2.x shared memory is gone)
  esac
  case "$motion_active" in
    1) motion_state_payload="ON" ;;
    *) motion_state_payload="OFF" ;;
  esac

  primary_ip="$slow_primary_ip"
  dns_server_count="$slow_dns_server_count"
  storage_total_mb="$slow_storage_total_mb"
  storage_used_mb="$slow_storage_used_mb"
  storage_avail_mb="$slow_storage_avail_mb"
  storage_used_percent="$slow_storage_used_percent"
  port_https_open="$slow_port_https_open"
  port_http_open="$slow_port_http_open"
  port_rtsp_open="$slow_port_rtsp_open"
  port_onvif_open="$slow_port_onvif_open"
  port_ftp_open="$slow_port_ftp_open"
  port_telnet_open="$slow_port_telnet_open"

  read -r hostname_value < /proc/sys/kernel/hostname 2>/dev/null || hostname_value=""
  [ -n "$hostname_value" ] || hostname_value="TC100 Camera"
  json_escape "$hostname_value" var; hostname_json="$JSON_ESCAPE_VAL"
  json_escape "$web_mode" var; web_mode_json="$JSON_ESCAPE_VAL"
  json_escape "$profile" var; profile_json="$JSON_ESCAPE_VAL"
  presence_mode=""
  if [ -r /mnt/config/presence.conf ]; then
    while IFS='=' read -r _pm_k _pm_v; do
      [ "$_pm_k" = "PRESENCE_MODE" ] && presence_mode="$_pm_v"
    done < /mnt/config/presence.conf
    presence_mode="${presence_mode#[\"\']}"; presence_mode="${presence_mode%[\"\']}"
  fi
  if ! type presence_current >/dev/null 2>&1 && [ -r /mnt/scripts/presence-mode.sh ]; then
    PRESENCE_LIB_ONLY=1 . /mnt/scripts/presence-mode.sh
  fi
  case "$presence_mode" in
    present|away|night)
      if type presence_current >/dev/null 2>&1; then
        presence_current var 2>/dev/null
        _pm_chk="$PRESENCE_CURRENT_VAL"
      else
        _pm_chk="$(sh /mnt/scripts/presence-mode.sh current 2>/dev/null)"
      fi
      [ -n "$_pm_chk" ] && presence_mode="$_pm_chk"
      ;;
    *) presence_mode=custom ;;
  esac
  case "$presence_mode" in present|away|night|custom) ;; *) presence_mode=custom ;; esac
  json_escape "$presence_mode" var; presence_mode_json="$JSON_ESCAPE_VAL"
  json_escape "$power_sensor_path" var; power_sensor_path_json="$JSON_ESCAPE_VAL"
  json_escape "$primary_ip" var; primary_ip_json="$JSON_ESCAPE_VAL"
  build_diag_payload

  HEALTH_PAYLOAD="{\"ts\":${now_ts},\"hostname\":\"${hostname_json}\",\"uptime_seconds\":${uptime_seconds},\"reboot_epoch\":${reboot_epoch},\"cpu\":${cpu},\"ram_used_kb\":${mem_used},\"ram_total_kb\":${mem_total},\"ram_percent\":${ram_percent},\"chip_temp_c\":${chip_temp_json},\"power_estimate_enabled\":${power_estimated_enabled_json},\"power_estimated_mw\":${power_estimated_mw_json},\"power_estimated_current_ma\":${power_estimated_current_ma_json},\"power_voltage_mv\":${power_voltage_mv_json},\"power_sensor_path\":\"${power_sensor_path_json}\",\"web_mode\":\"${web_mode_json}\",\"perfprofile\":\"${profile_json}\",\"presence_mode\":\"${presence_mode_json}\",\"security_hardening_mode\":${security_hardening_mode},\"motion_active\":${motion_active},\"motion_enabled\":${motion_enabled},\"ftp_enabled\":${ftp_enabled},\"telnet_enabled\":${telnet_enabled},\"rtsp_enabled\":${rtsp_enabled},\"onvif_enabled\":${onvif_enabled},\"front_led_on\":${front_led_on},\"red_led_on\":${red_led_on},\"privacy_on\":${privacy_on},\"ir_led_on\":${ir_led_on},\"night_mode_on\":${night_mode_on},\"auto_night_enabled\":${auto_night_enabled},\"rec_local_on\":${rec_local_on},\"flip_on\":${flip_on},\"mirror_on\":${mirror_on},\"storage_total_mb\":${storage_total_mb},\"storage_used_mb\":${storage_used_mb},\"storage_avail_mb\":${storage_avail_mb},\"storage_used_percent\":${storage_used_percent},\"primary_ip\":\"${primary_ip_json}\",\"dns_server_count\":${dns_server_count},\"port_https_open\":${port_https_open},\"port_http_open\":${port_http_open},\"port_rtsp_open\":${port_rtsp_open},\"port_onvif_open\":${port_onvif_open},\"port_ftp_open\":${port_ftp_open},\"port_telnet_open\":${port_telnet_open},\"diag\":${diag_payload}}"
  [ "${1:-}" = var ] || printf '%s' "$HEALTH_PAYLOAD"
}

publish_health()
{
  build_health_payload var
  payload="$HEALTH_PAYLOAD"
  mqtt_publish_topic_suffix "health" "$payload" 1
  mqtt_publish_topic_suffix "motion/state" "$motion_state_payload" 1 >/dev/null 2>&1 || true
  publish_isp_state
}

# Retained <root>/isp/state: configured tuning values, ISP_TUNE flag and the
# values tc100_rtsp reports as applied (scripts/isp-tune.sh).
publish_isp_state()
{
  command -v isp_tune_json >/dev/null 2>&1 || return 0
  mqtt_publish_topic_suffix "isp/state" "$(isp_tune_json)" 1 >/dev/null 2>&1 || true
}

publish_event_simple()
{
  event_type="$1"
  detail="$2"
  _get_now_ts var
  now_ts="$_gts_now"
  json_escape "$event_type" var; event_json="$JSON_ESCAPE_VAL"
  json_escape "$detail" var; detail_json="$JSON_ESCAPE_VAL"
  payload="{\"ts\":${now_ts},\"type\":\"${event_json}\",\"detail\":\"${detail_json}\"}"
  mqtt_publish_topic_suffix "event" "$payload" 0
}

publish_command_result()
{
  result_command="$1"
  result_status="$2"
  result_detail="$3"
  result_ok="${4:-0}"
  result_source="${5:-mqtt}"
  result_class="${6:-command}"
  # AU-18: a settings write of this command was refused (file locked by another writer after the 5 s wait, or rwconf
  # failed): never report it as applied
  if [ "$result_status" = applied ] && [ "${CFG_WRITE_REFUSED:-}" = 1 ]; then
    result_status=failed
    result_detail="Not saved: a settings file was busy or could not be written (${result_command}); retry."
    result_ok=0
    command_rc=1
  fi

  _get_now_ts var
  now_ts="$_gts_now"

  json_escape "$result_command" var; result_command_json="$JSON_ESCAPE_VAL"
  json_escape "$result_status" var; result_status_json="$JSON_ESCAPE_VAL"
  json_escape "$result_detail" var; result_detail_json="$JSON_ESCAPE_VAL"
  json_escape "$result_source" var; result_source_json="$JSON_ESCAPE_VAL"
  json_escape "$result_class" var; result_class_json="$JSON_ESCAPE_VAL"
  payload="{\"ts\":${now_ts},\"command\":\"${result_command_json}\",\"status\":\"${result_status_json}\",\"detail\":\"${result_detail_json}\",\"ok\":${result_ok},\"source\":\"${result_source_json}\",\"class\":\"${result_class_json}\"}"

  mqtt_publish_topic_suffix "command/result" "$payload" 0 >/dev/null 2>&1 || true
  mqtt_publish_topic_suffix "command/last_result" "$payload" 1 >/dev/null 2>&1 || true
  case "$result_class" in
    repair|recovery)
      mqtt_publish_topic_suffix "repair/last_result" "$payload" 1 >/dev/null 2>&1 || true
      ;;
  esac
}

dedupe_command()
{
  cmd_payload="$1"
  _get_now_ts var
  now_ts="$_gts_now"
  _raw_hash="$(printf '%s' "$cmd_payload" | md5sum)"
  cmd_hash="${_raw_hash%% *}"

  last_hash=""
  last_ts=0
  if [ -f "$STATE_FILE" ]; then
    read -r last_hash last_ts < "$STATE_FILE"
    case "$last_ts" in
      ''|*[!0-9]*) last_ts=0 ;;
    esac
  fi

  if [ "$cmd_hash" = "$last_hash" ] && [ "$MQTT_COMMAND_REPEAT_WINDOW_SECONDS" -gt 0 ]; then
    age=$((now_ts - last_ts))
    if [ "$age" -ge 0 ] && [ "$age" -lt "$MQTT_COMMAND_REPEAT_WINDOW_SECONDS" ]; then
      return 1
    fi
  fi

  printf '%s %s\n' "$cmd_hash" "$now_ts" > "$STATE_FILE"
  return 0
}

ensure_low_cpu_runtime_tuning()
{
  install_config /mnt/config/mqtt.conf

  mqtt_health_interval_current="$(sanitize_int_range "$(read_kv_config_value /mnt/config/mqtt.conf MQTT_HEALTH_INTERVAL_SECONDS 120)" 10 86400 120)"
  if [ "$mqtt_health_interval_current" -lt 120 ]; then
    rewrite_config /mnt/config/mqtt.conf MQTT_HEALTH_INTERVAL_SECONDS 120
    MQTT_HEALTH_INTERVAL_SECONDS=120
  fi

  mqtt_slow_ttl_current="$(sanitize_int_range "$(read_kv_config_value /mnt/config/mqtt.conf MQTT_HEALTH_SLOW_CACHE_TTL_SECONDS 180)" 10 86400 180)"
  if [ "$mqtt_slow_ttl_current" -lt 180 ]; then
    rewrite_config /mnt/config/mqtt.conf MQTT_HEALTH_SLOW_CACHE_TTL_SECONDS 180
    MQTT_HEALTH_SLOW_CACHE_TTL_SECONDS=180
  fi

  if [ ! -f /mnt/config/sound_detection.conf ]; then
    {
      echo "ENABLE=0"
      echo "THRESHOLD_DB=-24"
      echo "INTERVAL=2"
    } > /mnt/config/sound_detection.conf
  fi
}

apply_profile_command()
{
  profile_raw="$1"
  profile="$(printf '%s' "$profile_raw" | tr '[:upper:]' '[:lower:]')"

  install_config /mnt/config/boot.conf
  install_config /mnt/config/service_trim.conf

  case "$profile" in
    balanced)
      rewrite_config /mnt/config/boot.conf LOW_CPU_PROFILE 0
      rewrite_config /mnt/config/boot.conf LOW_RAM_PROFILE 0
      rewrite_config /mnt/config/boot.conf MEM_GUARD_ENABLE 0
      rewrite_config /mnt/config/boot.conf RTSP_SUBSTREAM 1
      rewrite_config /mnt/config/boot.conf RTSP_AUDIO 1
      rewrite_config /mnt/config/boot.conf ONVIF_STREAM_POLICY main-primary
      rewrite_config /mnt/config/service_trim.conf SERVICE_TRIM 0
      if [ -x /mnt/controlscripts/memory-guard ]; then
        /mnt/controlscripts/memory-guard stop >/dev/null 2>&1 || true
      fi
      ;;
    low-cpu)
      rewrite_config /mnt/config/boot.conf LOW_CPU_PROFILE 1
      rewrite_config /mnt/config/boot.conf LOW_RAM_PROFILE 1
      rewrite_config /mnt/config/boot.conf MEM_GUARD_ENABLE 1
      rewrite_config /mnt/config/boot.conf LOW_CPU_DISABLE_SUBSTREAM 0
      rewrite_config /mnt/config/boot.conf LOW_CPU_DISABLE_AUDIO 1
      rewrite_config /mnt/config/boot.conf LOW_CPU_DISABLE_MOTION 1
      rewrite_config /mnt/config/boot.conf LOW_CPU_DISABLE_OSD 1
      rewrite_config /mnt/config/boot.conf LOW_CPU_DISABLE_JPEG 1
      rewrite_config /mnt/config/boot.conf RTSP_SUBSTREAM 1
      rewrite_config /mnt/config/boot.conf RTSP_AUDIO 0
      rewrite_config /mnt/config/boot.conf ONVIF_STREAM_POLICY main-only
      rewrite_config /mnt/config/service_trim.conf SERVICE_TRIM 0
      ensure_low_cpu_runtime_tuning
      if [ -x /mnt/controlscripts/memory-guard ]; then
        /mnt/controlscripts/memory-guard start >/dev/null 2>&1 || true
      fi
      ;;
    rtsp-only)
      rewrite_config /mnt/config/boot.conf LOW_CPU_PROFILE 1
      rewrite_config /mnt/config/boot.conf LOW_RAM_PROFILE 1
      rewrite_config /mnt/config/boot.conf MEM_GUARD_ENABLE 1
      rewrite_config /mnt/config/boot.conf LOW_CPU_DISABLE_SUBSTREAM 1
      rewrite_config /mnt/config/boot.conf LOW_CPU_DISABLE_AUDIO 1
      rewrite_config /mnt/config/boot.conf LOW_CPU_DISABLE_MOTION 1
      rewrite_config /mnt/config/boot.conf LOW_CPU_DISABLE_OSD 1
      rewrite_config /mnt/config/boot.conf LOW_CPU_DISABLE_JPEG 1
      rewrite_config /mnt/config/boot.conf RTSP_SUBSTREAM 0
      rewrite_config /mnt/config/boot.conf RTSP_AUDIO 0
      rewrite_config /mnt/config/boot.conf ONVIF_STREAM_POLICY main-only
      rewrite_config /mnt/config/service_trim.conf SERVICE_TRIM 1
      ensure_low_cpu_runtime_tuning
      # the user chose this profile: stop (not halt) on purpose, motion detection and automatic day/night stay off for
      # good until switched on again (R19, rc30)
      for svc in ftp-server telnet-server motion-detection auto-night-detection front-led night-mode; do
        if [ -x "/mnt/controlscripts/$svc" ]; then
          /mnt/controlscripts/$svc stop >/dev/null 2>&1 || true
        fi
      done
      if [ -x /mnt/controlscripts/memory-guard ]; then
        /mnt/controlscripts/memory-guard start >/dev/null 2>&1 || true
      fi
      ;;
    *)
      return 1
      ;;
  esac

  rm -f "$HEALTH_SLOW_CACHE_FILE" >/dev/null 2>&1 || true
  restart_service_if_need /mnt/controlscripts/rtsp-h26x
  restart_service_if_need /mnt/controlscripts/onvif
  return 0
}

apply_toggle_command()
{
  cmd="$1"
  requested_value="$(normalize_toggle_value "$2")"
  if [ -z "$requested_value" ]; then
    return 2
  fi

  case "$cmd" in
    motion|motion_detection)
      script="/mnt/controlscripts/motion-detection"
      ;;
    ir_led)
      script="/mnt/controlscripts/ir-led"
      ;;
    front_led)
      script="/mnt/controlscripts/front-led"
      ;;
    red_led)
      script="/mnt/controlscripts/red-led"
      ;;
    night_mode)
      script="/mnt/controlscripts/night-mode"
      ;;
    auto_night_mode)
      script="/mnt/controlscripts/auto-night-detection"
      ;;
    privacy)
      script="/mnt/controlscripts/privacy"
      ;;
    ftp)
      if security_hardening_enabled_runtime; then
        return 3
      fi
      script="/mnt/controlscripts/ftp-server"
      ;;
    telnet)
      if security_hardening_enabled_runtime; then
        return 3
      fi
      script="/mnt/controlscripts/telnet-server"
      ;;
    rtsp)
      script="/mnt/controlscripts/rtsp-h26x"
      ;;
    onvif)
      script="/mnt/controlscripts/onvif"
      ;;
    *)
      return 1
      ;;
  esac

  [ -x "$script" ] || return 1

  action="$requested_value"
  if [ "$requested_value" = "toggle" ]; then
    if [ "$(service_script_running_int "$script")" = "1" ]; then
      action="off"
    else
      action="on"
    fi
  fi

  case "$action" in
    on)
      "$script" start >/dev/null 2>&1 || return 1
      ;;
    off)
      "$script" stop >/dev/null 2>&1 || return 1
      ;;
    *)
      return 2
      ;;
  esac

  case "$cmd" in motion|motion_detection|privacy) sh /mnt/scripts/presence-mode.sh manual >/dev/null 2>&1 || true ;; esac
  return 0
}

restart_service_script()
{
  script_path="$1"
  [ -x "$script_path" ] || return 1

  if "$script_path" restart >/dev/null 2>&1; then
    return 0
  fi

  "$script_path" stop >/dev/null 2>&1 || true
  sleep 1
  "$script_path" start >/dev/null 2>&1 || return 1
  return 0
}

queue_mqtt_bridge_restart()
{
  [ -x /mnt/controlscripts/mqtt-bridge ] || return 1
  (
    sleep 1
    /mnt/controlscripts/mqtt-bridge stop >/dev/null 2>&1 || true
    sleep 1
    /mnt/controlscripts/mqtt-bridge start >/dev/null 2>&1 || true
  ) >/dev/null 2>&1 &
  return 0
}

restart_named_service()
{
  service_name="$1"
  case "$service_name" in
    rtsp|rtsp_h26x|rtsp_server)
      service_script="/mnt/controlscripts/rtsp-h26x"
      ;;
    onvif)
      service_script="/mnt/controlscripts/onvif"
      ;;
    mqtt_bridge|mqtt)
      queue_mqtt_bridge_restart
      return $?
      ;;
    *)
      return 1
      ;;
  esac

  restart_service_script "$service_script"
}

REPAIR_INTEGRATION_SUMMARY=""

repair_integration_services()
{
  rtsp_ok=0
  onvif_expected=0
  onvif_ok=1
  manifest_ok=1
  selftest_ok=1

  if [ -x /mnt/controlscripts/rtsp-h26x ]; then
    if ! /mnt/controlscripts/rtsp-h26x health >/dev/null 2>&1; then
      restart_service_script /mnt/controlscripts/rtsp-h26x >/dev/null 2>&1 || true
      sleep 2
    fi
    if /mnt/controlscripts/rtsp-h26x health >/dev/null 2>&1; then
      rtsp_ok=1
    fi
  fi

  if [ -x /mnt/controlscripts/onvif ] && { [ -f /mnt/config/autostart/onvif ] || /mnt/controlscripts/onvif status >/dev/null 2>&1; }; then
    onvif_expected=1
    onvif_ok=0
    if ! /mnt/controlscripts/onvif health >/dev/null 2>&1; then
      restart_service_script /mnt/controlscripts/onvif >/dev/null 2>&1 || true
      sleep 2
    fi
    if /mnt/controlscripts/onvif health >/dev/null 2>&1; then
      onvif_ok=1
    fi
  fi

  publish_integration_manifest force >/dev/null 2>&1 || manifest_ok=0
  publish_integration_selftest >/dev/null 2>&1 || selftest_ok=0
  publish_homeassistant_discovery >/dev/null 2>&1 || true
  rm -f "$HEALTH_SLOW_CACHE_FILE" >/dev/null 2>&1 || true
  publish_health >/dev/null 2>&1 || true

  rtsp_result="fail"
  onvif_result="skipped"
  manifest_result="fail"
  selftest_result="fail"
  [ "$rtsp_ok" = "1" ] && rtsp_result="ok"
  [ "$manifest_ok" = "1" ] && manifest_result="ok"
  [ "$selftest_ok" = "1" ] && selftest_result="ok"
  if [ "$onvif_expected" = "1" ]; then
    [ "$onvif_ok" = "1" ] && onvif_result="ok" || onvif_result="fail"
  fi

  REPAIR_INTEGRATION_SUMMARY="rtsp=${rtsp_result},onvif=${onvif_result},manifest=${manifest_result},selftest=${selftest_result}"

  if [ "$rtsp_ok" = "1" ] && [ "$manifest_ok" = "1" ] && { [ "$onvif_expected" != "1" ] || [ "$onvif_ok" = "1" ]; }; then
    return 0
  fi
  return 1
}

handle_command_payload()
{
  command_source="${2:-mqtt}"
  payload_raw="$(printf '%s' "$1" | tr -d '\r')"
  payload_trimmed="$(printf '%s' "$payload_raw" | sed 's/^[[:space:]]*//; s/[[:space:]]*$//')"
  [ -n "$payload_trimmed" ] || return 0

  if [ "$command_source" = "mqtt" ]; then
    if ! dedupe_command "$payload_trimmed"; then
      return 0
    fi
  fi

  cmd=""
  value=""
  if printf '%s' "$payload_trimmed" | grep -q '^{'; then
    # jq's `.cmd // .command` and `.value // .profile` (null and false are
    # absent), from the flattened payload (scripts/jsonflat.awk, no jq).
    _mb_pick="$(printf '%s' "$payload_trimmed" | LC_ALL=C awk -v require=object -f "$JSONFLAT" 2>/dev/null |
      awk -F '\t' '$2 != "z" && !($2 == "b" && $3 == "false") { v[$1] = $3 }
        END { c = (".cmd" in v) ? v[".cmd"] : v[".command"]; x = (".value" in v) ? v[".value"] : v[".profile"]
              printf "%s\t%s\n", c, x }')"
    cmd="${_mb_pick%%	*}"
    value="${_mb_pick#*	}"
  fi

  if [ -z "$cmd" ]; then
    case "$payload_trimmed" in
      profile:*|profile=*|profile\ *)
        cmd="profile"
        value="${payload_trimmed#profile}"
        value="${value#:}"
        value="${value#=}"
        value="${value# }"
        ;;
      *:*)
        cmd="${payload_trimmed%%:*}"
        value="${payload_trimmed#*:}"
        ;;
      *=*)
        cmd="${payload_trimmed%%=*}"
        value="${payload_trimmed#*=}"
        ;;
      *_on)
        cmd="${payload_trimmed%_on}"
        value="on"
        ;;
      *_off)
        cmd="${payload_trimmed%_off}"
        value="off"
        ;;
      *)
        cmd="$payload_trimmed"
        ;;
    esac
  fi

  cmd="$(printf '%s' "$cmd" | tr '[:upper:]' '[:lower:]' | tr '-' '_' | sed 's/[[:space:]]\+/_/g')"
  value_text="$value"	# [rc12] as sent: the free text of osd_note keeps its case ("Cuisine 21.5°C", not "cuisine 21.5°c")
  value="$(printf '%s' "$value" | tr '[:upper:]' '[:lower:]')"
  refresh_state=0
  command_rc=0
  CFG_WRITE_REFUSED=	# AU-18: set by a settings write refused during this command (publish_command_result)

  # MQTT_ADMIN_CMDS=0: telnet, ftp and reboot are refused when they come over MQTT (local sources are not)
  if [ "$command_source" = "mqtt" ] && ! mqtt_admin_cmds_enabled; then
    case "$cmd" in
      reboot|telnet|ftp)
        log_msg "MQTT admin command refused: MQTT_ADMIN_CMDS=0 (${cmd})"
        publish_event_simple "command.${cmd}" "refused:admin_cmds"
        publish_command_result "$cmd" "refused" "admin command refused: MQTT_ADMIN_CMDS=0" 0 "$command_source" command
        return 1
        ;;
    esac
  fi

  case "$cmd" in
    reboot)
      publish_event_simple "command.reboot" "accepted"
      publish_command_result "reboot" "accepted" "Reboot requested." 1 "$command_source" command
      /bin/sh /mnt/scripts/reboot-tracker.sh intent "MQTT reboot command ($command_source)" >/dev/null 2>&1
      /sbin/reboot
      ;;
    snapshot)
      # Use a fixed path instead of timestamped to prevent /tmp RAM exhaustion
      shot_path="/tmp/mqtt-last-snapshot.jpg"
      if take_snapshot "$shot_path"; then
        shot_json="$(json_escape "$shot_path")"
        read -r _up _ < /proc/uptime
        now_ts=$((BTIME + ${_up%.*}))
        payload=$(printf '{"ts":%s,"type":"snapshot.manual","snapshot":"%s"}' "$now_ts" "$shot_json")
        mqtt_publish_topic_suffix "event" "$payload" 0
        mqtt_publish_topic_suffix "snapshot/last_path" "$shot_path" 1 >/dev/null 2>&1 || true
        if is_truthy_local "$MQTT_HA_CAMERA_ENTITY_ENABLE"; then
          mqtt_publish_file "${MQTT_TOPIC_ROOT}/snapshot/image" "$shot_path" 1 >/dev/null 2>&1 || true
        fi
        publish_command_result "snapshot" "captured" "Captured a fresh snapshot to /tmp/mqtt-last-snapshot.jpg." 1 "$command_source" command
      else
        publish_event_simple "command.snapshot" "failed"
        publish_command_result "snapshot" "failed" "Snapshot capture failed." 0 "$command_source" command
        command_rc=1
      fi
      refresh_state=1
      ;;
    profile)
      if apply_profile_command "$value"; then
        publish_event_simple "command.profile" "$value"
        publish_command_result "profile" "applied" "Applied profile ${value}." 1 "$command_source" command
        refresh_state=1
      else
        publish_event_simple "command.profile" "invalid:$value"
        publish_command_result "profile" "invalid" "Unknown profile ${value}." 0 "$command_source" command
        command_rc=1
      fi
      ;;
    presence|presence_mode)
      if presence_result="$(sh /mnt/scripts/presence-mode.sh apply "$value" 2>/dev/null)"; then
        publish_event_simple "command.presence" "$value"
        publish_command_result "presence" "applied" "Applied presence mode ${value}." 1 "$command_source" command
        refresh_state=1
      else
        publish_event_simple "command.presence" "failed:$value"
        case "$presence_result" in
          *profile_not_configured*) presence_error="Presence profile ${value} is not saved. Save it in camera Settings first." ;;
          *) presence_error="Presence mode ${value} could not be applied; check the camera service state." ;;
        esac
        publish_command_result "presence" "rejected" "$presence_error" 0 "$command_source" command
        command_rc=1
      fi
      ;;
    osd_note|set_osd_note)
      # [rc10] "+-°" was a byte range ('+' to 0xC2): it let ` ; < > \ through; '-' last, the degree sign as its two bytes
      _on_txt="$(printf '%s' "${value_text:-}" | tr -cd 'A-Za-z0-9 ._:/+%\302\260-' | cut -c1-48)"
      if [ -n "$_on_txt" ]; then
        printf '%s\n' "$_on_txt" > "${MQTT_OSD_NOTE_FILE:-/tmp/osd_note}" 2>/dev/null
        publish_command_result "osd_note" "ok" "OSD note updated." 1 "$command_source" command
      else
        rm -f "${MQTT_OSD_NOTE_FILE:-/tmp/osd_note}" 2>/dev/null
        publish_command_result "osd_note" "cleared" "OSD note cleared." 1 "$command_source" command
      fi
      ;;
    play_sound|chime|siren|alarm)
      _snd_to_play="${value:-$cmd}"
      case "$_snd_to_play" in
        play_sound) _snd_to_play="startup" ;;
        alarm)      _snd_to_play="siren" ;;
      esac
      _snd_to_play="$(printf '%s' "$_snd_to_play" | tr -cd 'a-zA-Z0-9_-')"
      _snd_path="$(sound_path "$_snd_to_play")" || _snd_path=""	# a custom clip of that name first (item 48)
      # chime and alert were removed on 2026-11-06 (an older Home Assistant button): the startup sound
      case "$_snd_to_play" in chime|alert) [ -n "$_snd_path" ] || { _snd_to_play=startup; _snd_path="$(sound_path startup)" || _snd_path=""; } ;; esac
      if [ -n "$_snd_path" ] && [ -x /mnt/scripts/speaker-play.sh ]; then
        /mnt/scripts/speaker-play.sh "$_snd_path" 90 >/dev/null 2>&1 &
        publish_event_simple "command.play_sound" "$_snd_to_play"
        publish_command_result "play_sound" "played" "Playing ${_snd_to_play}." 1 "$command_source" command
      else
        publish_event_simple "command.play_sound" "not_found:$_snd_to_play"
        publish_command_result "play_sound" "not_found" "Sound ${_snd_to_play} not found." 0 "$command_source" command
        command_rc=1
      fi
      ;;
    motion|motion_detection|ir_led|front_led|red_led|night_mode|auto_night_mode|privacy|ftp|telnet|rtsp|onvif)
      if apply_toggle_command "$cmd" "$value"; then
        publish_event_simple "command.${cmd}" "${value:-toggle}"
        publish_command_result "$cmd" "applied" "Applied ${cmd}=${value:-toggle}." 1 "$command_source" command
        refresh_state=1
      else
        toggle_rc=$?
        case "$toggle_rc" in
          3)
            publish_event_simple "command.${cmd}" "blocked:security_hardening"
            publish_command_result "$cmd" "blocked" "Blocked by security hardening." 0 "$command_source" command
            ;;
          2)
            publish_event_simple "command.${cmd}" "invalid-value:${value}"
            publish_command_result "$cmd" "invalid_value" "Invalid value ${value}." 0 "$command_source" command
            ;;
          *)
            publish_event_simple "command.${cmd}" "failed:${value}"
            publish_command_result "$cmd" "failed" "Failed to apply ${cmd}=${value}." 0 "$command_source" command
            ;;
        esac
        command_rc=1
      fi
      ;;
    local_recording|rec_local)
      _lr_want="$(normalize_toggle_value "$value")"
      if [ "$_lr_want" = "toggle" ]; then
        read_kv_config_value /mnt/config/boot.conf REC_LOCAL 0 var
        if is_truthy_local "$READ_KV_VAL"; then _lr_want="off"; else _lr_want="on"; fi
      fi
      case "$_lr_want" in
        on)  _lr_num=1 ;;
        off) _lr_num=0 ;;
        *)   _lr_num="" ;;
      esac
      if [ -n "$_lr_num" ]; then
        install_config /mnt/config/boot.conf >/dev/null 2>&1 || [ -f /mnt/config/boot.conf ] || : > /mnt/config/boot.conf
        rewrite_config /mnt/config/boot.conf REC_LOCAL "$_lr_num"
        sh /mnt/scripts/presence-mode.sh manual >/dev/null 2>&1 || true
        publish_event_simple "command.${cmd}" "$_lr_want"
        publish_command_result "$cmd" "applied" "Applied ${cmd}=${_lr_want}." 1 "$command_source" command
        refresh_state=1
      else
        publish_event_simple "command.${cmd}" "invalid-value:${value}"
        publish_command_result "$cmd" "invalid_value" "Invalid value ${value}." 0 "$command_source" command
        command_rc=1
      fi
      ;;
    flip|mirror)
      _fm_want="$(normalize_toggle_value "$value")"
      read_kv_config_value /mnt/config/rtspserver.conf imageflip 0 var
      case "$READ_KV_VAL" in 1|2|3) _fm_cur="$READ_KV_VAL" ;; *) _fm_cur=0 ;; esac
      [ "$cmd" = "flip" ] && _fm_bit=1 || _fm_bit=2
      if [ "$_fm_want" = "toggle" ]; then
        if [ $((_fm_cur & _fm_bit)) -ne 0 ]; then _fm_want="off"; else _fm_want="on"; fi
      fi
      case "$_fm_want" in
        on)  _fm_new=$((_fm_cur | _fm_bit)) ;;
        off) _fm_new=$((_fm_cur & (3 ^ _fm_bit))) ;;
        *)   _fm_new="" ;;
      esac
      if [ -n "$_fm_new" ]; then
        install_config /mnt/config/rtspserver.conf >/dev/null 2>&1 || [ -f /mnt/config/rtspserver.conf ] || : > /mnt/config/rtspserver.conf
        if [ -x /mnt/bin/rwconf ]; then
          /mnt/bin/rwconf /mnt/config/rtspserver.conf w " " imageflip "$_fm_new" || CFG_WRITE_REFUSED=1
        else
          rewrite_config /mnt/config/rtspserver.conf imageflip "$_fm_new"
        fi
        [ -x /mnt/bin/setconf ] && /mnt/bin/setconf -k f -v "$_fm_new" >/dev/null 2>&1 || true
        publish_event_simple "command.${cmd}" "$_fm_want"
        publish_command_result "$cmd" "applied" "Applied ${cmd}=${_fm_want} (imageflip=${_fm_new})." 1 "$command_source" command
        refresh_state=1
      else
        publish_event_simple "command.${cmd}" "invalid-value:${value}"
        publish_command_result "$cmd" "invalid_value" "Invalid value ${value}." 0 "$command_source" command
        command_rc=1
      fi
      ;;
    isp_brightness|isp_contrast|isp_saturation|isp_sharpness|isp_denoise|isp_hue|isp_power_hz|isp_exposure_max_pct)
      isp_key="$(printf '%s' "${cmd#isp_}" | tr '[:lower:]' '[:upper:]')"
      isp_val="${value%.0}"
      case "$isp_key:$isp_val" in
        POWER_HZ:unchanged) isp_val="" ;;
        EXPOSURE_MAX_PCT:0) isp_val="" ;;
      esac
      if command -v isp_tune_set >/dev/null 2>&1 && isp_tune_set "$isp_key" "$isp_val"; then
        publish_event_simple "command.${cmd}" "${isp_val:-default}"
        publish_command_result "$cmd" "applied" "Set ${isp_key}=${isp_val:-default}; applied within a few seconds." 1 "$command_source" command
        publish_isp_state
      else
        publish_event_simple "command.${cmd}" "invalid-value:${value}"
        publish_command_result "$cmd" "invalid_value" "Invalid value ${value} for ${isp_key}." 0 "$command_source" command
        command_rc=1
      fi
      ;;
    isp_tune)
      isp_want=""
      case "$value" in on|1|true) isp_want=1 ;; off|0|false) isp_want=0 ;; esac
      if [ -n "$isp_want" ] && command -v isp_tune_enabled >/dev/null 2>&1; then
        if [ "$isp_want" != "$(isp_tune_enabled)" ]; then
          rewrite_config /mnt/config/boot.conf ISP_TUNE "$isp_want"
          /mnt/controlscripts/rtsp-h26x stop >/dev/null 2>&1
          /mnt/controlscripts/rtsp-h26x start >/dev/null 2>&1
        fi
        publish_command_result "$cmd" "applied" "Image tuning ${value}; the video stream restarted if it changed." 1 "$command_source" command
        publish_isp_state
      else
        publish_command_result "$cmd" "invalid_value" "Invalid value ${value}." 0 "$command_source" command
        command_rc=1
      fi
      ;;
    restart_rtsp|restart_onvif|restart_mqtt_bridge)
      restart_target="${cmd#restart_}"
      if restart_named_service "$restart_target"; then
        case "$restart_target" in
          mqtt_bridge)
            publish_event_simple "command.${cmd}" "scheduled"
            publish_command_result "$cmd" "scheduled" "Scheduled MQTT bridge restart." 1 "$command_source" repair
            ;;
          *)
            publish_event_simple "command.${cmd}" "restarted"
            publish_command_result "$cmd" "restarted" "Restarted ${restart_target}." 1 "$command_source" repair
            refresh_state=1
            ;;
        esac
      else
        publish_event_simple "command.${cmd}" "failed"
        publish_command_result "$cmd" "failed" "Failed to restart ${restart_target}." 0 "$command_source" repair
        command_rc=1
      fi
      ;;
    repair_integration|integration_repair)
      if repair_integration_services; then
        publish_event_simple "command.repair_integration" "$REPAIR_INTEGRATION_SUMMARY"
        publish_command_result "repair_integration" "ok" "$REPAIR_INTEGRATION_SUMMARY" 1 "$command_source" repair
        refresh_state=1
      else
        publish_event_simple "command.repair_integration" "failed:${REPAIR_INTEGRATION_SUMMARY}"
        publish_command_result "repair_integration" "failed" "$REPAIR_INTEGRATION_SUMMARY" 0 "$command_source" repair
        command_rc=1
      fi
      ;;
    integration_selftest|selftest|integrationtest)
      if publish_integration_selftest; then
        publish_event_simple "command.integration_selftest" "published"
        publish_command_result "integration_selftest" "published" "Published the live integration self-test payload." 1 "$command_source" integration
      else
        publish_event_simple "command.integration_selftest" "failed"
        publish_command_result "integration_selftest" "failed" "Failed to publish the integration self-test payload." 0 "$command_source" integration
        command_rc=1
      fi
      ;;
    integration_manifest|manifest|manifest_refresh)
      if publish_integration_manifest force; then
        publish_event_simple "command.integration_manifest" "published"
        publish_command_result "integration_manifest" "published" "Published the redacted integration manifest." 1 "$command_source" integration
      else
        publish_event_simple "command.integration_manifest" "failed"
        publish_command_result "integration_manifest" "failed" "Failed to publish the integration manifest." 0 "$command_source" integration
        command_rc=1
      fi
      ;;
    discovery|ha_discovery|discovery_refresh)
      publish_integration_manifest force >/dev/null 2>&1 || true
      publish_homeassistant_discovery
      publish_event_simple "command.discovery" "published"
      publish_command_result "discovery" "published" "Published Home Assistant discovery payloads." 1 "$command_source" integration
      ;;
    health|health_now)
      publish_health >/dev/null 2>&1 || true
      publish_integration_manifest >/dev/null 2>&1 || true
      publish_event_simple "command.health" "published"
      publish_command_result "health" "published" "Published health and integration state." 1 "$command_source" integration
      ;;
    *)
      publish_event_simple "command.unknown" "$payload_trimmed"
      publish_command_result "unknown" "rejected" "Unsupported command payload: ${payload_trimmed}" 0 "$command_source" command
      command_rc=1
      ;;
  esac

  if [ "$refresh_state" -eq 1 ]; then
    rm -f "$HEALTH_SLOW_CACHE_FILE" >/dev/null 2>&1 || true
    publish_integration_manifest >/dev/null 2>&1 || true
    publish_health >/dev/null 2>&1 || true
  fi

  return "$command_rc"
}

subscribe_once_command_curl()
{
  return 1
}

# Forged SUBSCRIBE, same approach as mqtt_publish_raw: build the MQTT 3.1.1
# frames in shell and pipe them to nc, then decode the reply stream.
#
# The reply is read as DECIMAL bytes (od -An -tu1) rather than hex on purpose:
# busybox awk has no strtonum(), so decimal keeps the parser pure POSIX awk.
# The parser walks the frame chain (type + remaining-length varint) and prints
# the payload of the first PUBLISH it meets, which matches the "once" contract
# the caller expects (stdout = payload, rc 0 = a command was received).
subscribe_once_command_forged()
{
  _sub_resp="/tmp/.mqtt_sub_resp.$$"
  _sub_cid="${MQTT_CLIENT_ID}-sub"

  {
    # CONNECT (clean session, keepalive 60, optional credentials)
    _sc_flags=2
    _sc_rem=$((10 + 2 + ${#_sub_cid}))
    if [ -n "$MQTT_USER" ]; then
      _sc_flags=$((0x80 | 0x40 | 2))
      _sc_rem=$((_sc_rem + 2 + ${#MQTT_USER} + 2 + ${#MQTT_PASSWORD}))
    fi
    printf '\x10'; _mqtt_varint "$_sc_rem"
    printf '\x00\x04MQTT\x04'
    printf "\\x$(printf '%02x' "$_sc_flags")"
    printf '\x00\x3c'
    _mqtt_str "$_sub_cid"
    if [ -n "$MQTT_USER" ]; then
      _mqtt_str "$MQTT_USER"
      _mqtt_str "$MQTT_PASSWORD"
    fi

    # SUBSCRIBE (0x82 = type 8 + required flags 0x02), packet id 1, QoS 0
    printf '\x82'; _mqtt_varint $((2 + 2 + ${#MQTT_TOPIC_COMMAND} + 1))
    printf '\x00\x01'
    _mqtt_str "$MQTT_TOPIC_COMMAND"
    printf '\x00'

    # Hold the connection open so the broker can deliver a command.
    sleep "$MQTT_COMMAND_WAIT_SECONDS"
  } | nc -w $((MQTT_COMMAND_WAIT_SECONDS + 3)) "$MQTT_HOST" "$MQTT_PORT" 2>/dev/null \
    | od -An -tu1 > "$_sub_resp" 2>/dev/null

  _sub_payload="$(awk '
    { for (i = 1; i <= NF; i++) { b[n] = $i + 0; n++ } }
    END {
      i = 0
      while (i < n) {
        type = int(b[i] / 16)
        mult = 1; rem = 0; j = i + 1
        do {
          if (j >= n) exit
          d = b[j]; rem += (d % 128) * mult; mult *= 128; j++
        } while (d >= 128)
        if (j + rem > n) exit
        if (type == 3 && b[i] % 2 == 0) {     # PUBLISH, not retained (audit R3)
          tl = b[j] * 256 + b[j + 1]
          start = j + 2 + tl
          if (int(b[i] / 2) % 4 > 0) start += 2   # QoS > 0 carries a packet id
          out = ""
          for (k = start; k < j + rem; k++) out = out sprintf("%c", b[k])
          print out
          exit
        }
        i = j + rem
      }
    }
  ' "$_sub_resp" 2>/dev/null)"

  rm -f "$_sub_resp" 2>/dev/null
  [ -n "$_sub_payload" ] || return 1
  printf '%s' "$_sub_payload"
  return 0
}

subscribe_once_command()
{
  # is_truthy_local, not is_truthy: the latter lives in autorun.sh and is NOT
  # in scope here, so calling it would fail and silently take the curl branch.
  if is_truthy_local "$MQTT_FORGE_SUBSCRIBE"; then
    subscribe_once_command_forged
  else
    subscribe_once_command_curl
  fi
}

# ── persistent listener ──────────────────────────────────────────────────────
# The windowed subscribe above listens ~12 s per cycle, so a QoS 0 command
# published while the camera is between windows is lost, and latency is 0-30 s.
# This holds ONE connection open instead: CONNECT + SUBSCRIBE once, then PINGREQ
# to keep it, decoding PUBLISH frames as they arrive.
#
# It runs in the background because the main loop must also publish health on a
# timer — a blocking read there would freeze telemetry. Decoded payloads are
# appended to a spool file (one JSON per line) that the main loop drains.
#
# Cost: fewer forks than windowed mode (no connect/teardown every ~13 s), traded
# for a few small resident busybox processes.
MQTT_STREAM_RAW="/tmp/mqtt_stream.bin"
MQTT_STREAM_OFFSET=0

# Only decode new bytes, in batches of at most 16 KiB. A command frame is
# limited to 4 KiB; the capture is capped by RLIMIT_FSIZE in the nc subprocess.
# A distinct filename per TCP session prevents offset reuse after reconnect.
MQTT_STREAM_SESSION=""
MQTT_STREAM_SEQUENCE=0
MQTT_DECODE_MAX_BYTES=16384
MQTT_COMMAND_MAX_BYTES=4096
_mqtt_frame_decoder='
BEGIN { n = 0 }
{ for (i = 1; i <= NF; i++) { b[n] = $i + 0; n++ } }
END {
  p = 0
  while (p < n) {
    if (n - p < 2) break
    type = int(b[p] / 16)
    mult = 1; rem = 0; j = p + 1; ok = 0; digits = 0
    while (j < n && digits < 4) {
      d = b[j]; rem += (d % 128) * mult; mult *= 128; j++; digits++
      if (d < 128) { ok = 1; break }
    }
    if ((!ok && digits == 4) || rem > max_frame) {
      print "#INVALID"; p = n; break
    }
    if (!ok || n - j < rem) break
    if (type == 3) {
      if (rem < 2) { print "#INVALID"; p = n; break }
      tl = b[j] * 256 + b[j + 1]
      start = j + 2 + tl
      qos = int(b[p] / 2) % 4
      if (qos > 0) start += 2
      if (tl < 1 || start > j + rem || qos != 0) {
        print "#INVALID"; p = n; break
      }
      # RETAIN set: from the retained store at subscribe time, never a live
      # command (MQTT 3.1.1 3.3.1.3); a retained reboot looped (audit R3).
      if (b[p] % 2 == 1) { print "#RETAINED"; p = j + rem; continue }
      out = ""
      for (k = start; k < j + rem; k++) {
        # One output record per packet, also for pretty-printed JSON.
        c = b[k]; if (c == 10 || c == 13) c = 32
        if (c == 0) { print "#INVALID"; p = n; exit }
        out = out sprintf("%c", c)
      }
      print "#PAYLOAD " out
    }
    p = j + rem
  }
  print "#CONSUMED " p
}'

# Writer runs in its own subshell. Kill only its own pending sleep on shutdown.
mqtt_listener_packets()
{
  _ml_sleep=""
  trap 'if [ -n "$_ml_sleep" ]; then kill "$_ml_sleep" 2>/dev/null; wait "$_ml_sleep" 2>/dev/null; fi; exit 0' TERM INT
  _ml_cid="${MQTT_CLIENT_ID}-sub"
  _ml_will_topic="${MQTT_TOPIC_ROOT}/availability"
  # Clean session + Will flag + retained Will, QoS 0.
  _ml_flags=38
  _ml_rem=$((10 + 2 + ${#_ml_cid} + 2 + ${#_ml_will_topic} + 2 + 7))
  if [ -n "$MQTT_USER" ]; then
    _ml_flags=$((_ml_flags | 0x80 | 0x40))
    _ml_rem=$((_ml_rem + 2 + ${#MQTT_USER} + 2 + ${#MQTT_PASSWORD}))
  fi
  printf '\x10'; _mqtt_varint "$_ml_rem"
  printf '\x00\x04MQTT\x04'
  printf "\\x$(printf '%02x' "$_ml_flags")"
  printf '\x00\x3c'
  _mqtt_str "$_ml_cid"
  _mqtt_str "$_ml_will_topic"
  _mqtt_str offline
  if [ -n "$MQTT_USER" ]; then
    _mqtt_str "$MQTT_USER"
    _mqtt_str "$MQTT_PASSWORD"
  fi
  printf '\x82'; _mqtt_varint $((2 + 2 + ${#MQTT_TOPIC_COMMAND} + 1))
  printf '\x00\x01'; _mqtt_str "$MQTT_TOPIC_COMMAND"; printf '\x00'
  # Refresh availability on every reconnect, paired with this session's Will.
  printf '\x31'; _mqtt_varint $((2 + ${#_ml_will_topic} + 6))
  _mqtt_str "$_ml_will_topic"; printf '%s' online
  # Handshake fully written: from now on other processes may append whole
  # packets to this connection (see _mqtt_publish_session).
  printf '%s\n' "$MQTT_STREAM_SEQUENCE" > "${MQTT_STREAM_RAW}.ready" 2>/dev/null

  _ml_pings=0
  while [ "$_ml_pings" -lt "$MQTT_LISTENER_MAX_PINGS" ]; do
    sleep "$MQTT_KEEPALIVE_PING_SECONDS" &
    _ml_sleep=$!; wait "$_ml_sleep"; _ml_sleep=""
    [ ! -f "${MQTT_STREAM_RAW}.reset" ] || break
    printf '\xc0\x00' || break
    _ml_pings=$((_ml_pings + 1))
  done
  # No more publishes on this connection, then end normally on planned
  # recycling; no false offline Will at this point.
  rm -f "${MQTT_STREAM_RAW}.ready" 2>/dev/null
  printf '\xe0\x00'
}

mqtt_listener_cleanup()
{
  [ -z "${_ml_writer:-}" ] || kill "$_ml_writer" 2>/dev/null || true
  [ -z "${_ml_socket:-}" ] || kill "$_ml_socket" 2>/dev/null || true
  [ -z "${_ml_writer:-}" ] || wait "$_ml_writer" 2>/dev/null || true
  [ -z "${_ml_socket:-}" ] || wait "$_ml_socket" 2>/dev/null || true
  _ml_writer=""; _ml_socket=""
  rm -f "${MQTT_STREAM_RAW}.input"
}

mqtt_listener_once()
{
  MQTT_STREAM_SEQUENCE=$((MQTT_STREAM_SEQUENCE + 1))
  _ml_file="${MQTT_STREAM_RAW}.${MQTT_STREAM_SEQUENCE}"
  _ml_fifo="${MQTT_STREAM_RAW}.input"
  rm -f "$_ml_fifo" "${MQTT_STREAM_RAW}.reset"
  mkfifo "$_ml_fifo" || return 1
  : > "$_ml_file" || { rm -f "$_ml_fifo"; return 1; }
  printf '%s\n' "$MQTT_STREAM_SEQUENCE" > "${MQTT_STREAM_RAW}.session.tmp"
  mv "${MQTT_STREAM_RAW}.session.tmp" "${MQTT_STREAM_RAW}.session"
  # Keep one preceding capture so an in-flight reader can finish safely.
  if [ "$MQTT_STREAM_SEQUENCE" -gt 2 ]; then
    rm -f "${MQTT_STREAM_RAW}.$((MQTT_STREAM_SEQUENCE - 2))"
  fi
  mqtt_listener_packets > "$_ml_fifo" &
  _ml_writer=$!
  (
    # ash variants express -f in 512-byte or 1-KiB blocks: <=128 KiB either way.
    ulimit -c 0 2>/dev/null || true
    ulimit -f 128 || exit 1
    exec nc -w 70 "$MQTT_HOST" "$MQTT_PORT"
  ) < "$_ml_fifo" > "$_ml_file" 2>/dev/null &
  _ml_socket=$!
  wait "$_ml_socket"
  _ml_rc=$?
  _ml_socket=""
  mqtt_listener_cleanup
  return "$_ml_rc"
}

mqtt_listener_loop()
{
  _ml_writer=""; _ml_socket=""; _ll_sleep=""
  trap 'mqtt_listener_cleanup; [ -z "$_ll_sleep" ] || kill "$_ll_sleep" 2>/dev/null; exit 0' TERM INT
  _ll_backoff="$MQTT_SUBSCRIBE_BACKOFF_INITIAL_SECONDS"
  while :; do
    mqtt_listener_once
    sleep "$_ll_backoff" &
    _ll_sleep=$!; wait "$_ll_sleep"; _ll_sleep=""
    if [ "$_ll_backoff" -lt "$MQTT_SUBSCRIBE_BACKOFF_MAX_SECONDS" ]; then
      _ll_backoff=$((_ll_backoff * MQTT_SUBSCRIBE_BACKOFF_MULTIPLIER))
      [ "$_ll_backoff" -gt "$MQTT_SUBSCRIBE_BACKOFF_MAX_SECONDS" ] \
        && _ll_backoff="$MQTT_SUBSCRIBE_BACKOFF_MAX_SECONDS"
    fi
  done
}

# mqtt_wait <seconds>: sleep without starting a process (read with a timeout
# on a FIFO nobody writes to; BusyBox ash returns 1 on the timeout), sleep(1)
# otherwise. The spool poll runs every few seconds all day.
MQTT_WAIT_FIFO="${MQTT_WAIT_FIFO:-/tmp/mqtt-bridge.wait.fifo}"
mqtt_wait()
{
  [ -p "$MQTT_WAIT_FIFO" ] || mkfifo "$MQTT_WAIT_FIFO" 2>/dev/null
  if [ -p "$MQTT_WAIT_FIFO" ]; then
    read -t "$1" _mw_nothing <> "$MQTT_WAIT_FIFO" 2>/dev/null
    [ $? -eq 1 ] || sleep "$1"
  else
    sleep "$1"
  fi
}

drain_command_spool()
{
  _dc_session=""
  [ -r "${MQTT_STREAM_RAW}.session" ] || return 0
  read -r _dc_session < "${MQTT_STREAM_RAW}.session"
  case "$_dc_session" in ''|*[!0-9]*) return 0 ;; esac
  _dc_file="${MQTT_STREAM_RAW}.${_dc_session}"
  if [ "$MQTT_STREAM_SESSION" != "$_dc_session" ]; then
    [ -z "$MQTT_STREAM_SESSION" ] || rm -f "${MQTT_STREAM_RAW}.${MQTT_STREAM_SESSION}.checked"
    MQTT_STREAM_SESSION="$_dc_session"
    MQTT_STREAM_OFFSET=0
  fi
  [ ! -f "${MQTT_STREAM_RAW}.reset" ] || return 0
  [ -f "$_dc_file" ] || return 0
  # Nothing appended since the last look (this session's mark strictly newer
  # than its spool, shell test, no process): skip the wc. Same-second appends
  # are re-read; a new session has no mark yet.
  _dc_mark="${_dc_file}.checked"
  [ "$_dc_mark" -nt "$_dc_file" ] && return 0
  : > "$_dc_mark"
  _dc_size="$(wc -c < "$_dc_file" 2>/dev/null)"
  read -r _dc_size <<EOF
$_dc_size
EOF
  case "$_dc_size" in ''|*[!0-9]*) return 0 ;; esac
  [ "$_dc_size" -gt "$MQTT_STREAM_OFFSET" ] || return 0
  _dc_out="$(tail -c +$((MQTT_STREAM_OFFSET + 1)) "$_dc_file" 2>/dev/null \
    | head -c "$MQTT_DECODE_MAX_BYTES" | od -An -v -tu1 \
    | LC_ALL=C awk -v max_frame="$MQTT_COMMAND_MAX_BYTES" "$_mqtt_frame_decoder")"
  _dc_consumed=0
  while IFS= read -r _dc_line; do
    case "$_dc_line" in
      '#CONSUMED '*) _dc_consumed="${_dc_line#\#CONSUMED }" ;;
      '#PAYLOAD '*) handle_command_payload "${_dc_line#\#PAYLOAD }" mqtt ;;
      '#RETAINED')
        log_msg "MQTT retained command ignored: clear it with an empty retained message on ${MQTT_TOPIC_COMMAND}" ;;
      '#INVALID')
        : > "${MQTT_STREAM_RAW}.reset"
        log_msg "MQTT command frame rejected (invalid or over 4 KiB)" ;;
    esac
  done <<EOF
$_dc_out
EOF
  case "$_dc_consumed" in ''|*[!0-9]*) return 1 ;; esac
  MQTT_STREAM_OFFSET=$((MQTT_STREAM_OFFSET + _dc_consumed))
}

stream_mode_enabled()
{
  # The FIFO stream mode subscribed with curl (mqtt:// URL); curl left the image in 3.5.0 (roadmap R2) and
  # tc100-fetch has no MQTT: MQTT_STREAM_ENABLE=1 now falls back to the forged one-shot polling below. The default
  # listener (MQTT_PERSISTENT_SUBSCRIBE=1, nc) never used curl.
  if is_truthy_local "$MQTT_STREAM_ENABLE"; then
    log_msg "MQTT_STREAM_ENABLE=1 needs curl, removed in 3.5.0: using one-shot polling"
  fi
  return 1
}

stream_read_supported()
{
  # Stream mode needs a `read -t` that returns partial input on timeout, so a
  # payload published without a trailing newline is still delivered promptly.
  # Probe at runtime: the writer holds the pipe open past the timeout so the
  # read genuinely times out instead of seeing EOF. Costs ~2s once at startup.
  _srs_out="$( { printf 'PROBE'; sleep 2; } | { _srs_p=""; read -r -t 1 _srs_p 2>/dev/null; printf '%s' "$_srs_p"; } )"
  [ "$_srs_out" = "PROBE" ]
}

subscribe_stream_start()
{
  # Long-lived subscription: one connection per MQTT_STREAM_MAX_SECONDS instead
  # of one per MQTT_COMMAND_WAIT_SECONDS. --no-buffer makes curl flush each
  # PUBLISH payload to the FIFO as it arrives; --connect-timeout keeps failure
  # detection fast now that --max-time no longer bounds the connect phase.
  # curl prints no RETAIN flag: a retained command is not filtered in this
  # legacy mode (MQTT_PERSISTENT_SUBSCRIBE=0 only); the default listener
  # above drops it (audit R3).
  _ss_url="mqtt://${MQTT_HOST}:${MQTT_PORT}/${MQTT_TOPIC_COMMAND}?clientid=${MQTT_CLIENT_ID}-sub&qos=${MQTT_QOS}"
  if [ -n "$MQTT_USER" ]; then
    "$CURL_BIN" --silent --no-buffer --connect-timeout 10 \
      --max-time "$MQTT_STREAM_MAX_SECONDS" \
      -u "${MQTT_USER}:${MQTT_PASSWORD}" "$_ss_url" >"$STREAM_FIFO" 2>/dev/null &
  else
    "$CURL_BIN" --silent --no-buffer --connect-timeout 10 \
      --max-time "$MQTT_STREAM_MAX_SECONDS" "$_ss_url" >"$STREAM_FIFO" 2>/dev/null &
  fi
  stream_pid=$!
}

run_stream_loop()
{
  rm -f "$STREAM_FIFO" 2>/dev/null
  if ! mkfifo "$STREAM_FIFO" 2>/dev/null; then
    log_msg "mkfifo failed; staying on one-shot polling"
    return 1
  fi
  # Open read-write so the open never blocks and the fd never reports EOF;
  # curl death is detected with kill -0 on an idle tick instead.
  exec 3<>"$STREAM_FIFO"

  stream_failures=0
  stream_backoff_seconds="$MQTT_SUBSCRIBE_BACKOFF_INITIAL_SECONDS"
  last_health_ts=0

  while :; do
    read -r _up _ < /proc/uptime
    _sl_session_start_ts=$((BTIME + ${_up%.*}))

    subscribe_stream_start

    _sl_pending=""
    _sl_pending_ts=0
    while :; do
      read -r _up _ < /proc/uptime
      now_ts=$((BTIME + ${_up%.*}))

      if [ "$last_health_ts" -le 0 ] || [ $((now_ts - last_health_ts)) -ge "$MQTT_HEALTH_INTERVAL_SECONDS" ]; then
        publish_health >/dev/null 2>&1 || true
        publish_integration_manifest >/dev/null 2>&1 || true
        last_health_ts="$now_ts"
      fi

      _sl_line=""
      if read -r -t 1 _sl_line <&3; then
        _sl_got_eol=1
      else
        _sl_got_eol=0
      fi

      if [ -n "$_sl_line" ]; then
        if [ -n "$_sl_pending" ]; then
          _sl_pending="${_sl_pending} ${_sl_line}"
        else
          _sl_pending="$_sl_line"
          _sl_pending_ts="$now_ts"
        fi
      fi

      if [ -n "$_sl_pending" ]; then
        case "$_sl_pending" in
          '{'*'}'*)
            handle_command_payload "$_sl_pending" mqtt
            _sl_pending=""
            ;;
          '{'*)
            # JSON payload still open (pretty-printed, multi-line) — keep
            # accumulating, but never hold a torn payload longer than 5s.
            if [ $((now_ts - _sl_pending_ts)) -ge 5 ]; then
              handle_command_payload "$_sl_pending" mqtt
              _sl_pending=""
            fi
            ;;
          *)
            handle_command_payload "$_sl_pending" mqtt
            _sl_pending=""
            ;;
        esac
      fi

      if [ "$_sl_got_eol" -eq 0 ] && [ -z "$_sl_line" ]; then
        if ! kill -0 "$stream_pid" 2>/dev/null; then
          if [ -n "$_sl_pending" ]; then
            handle_command_payload "$_sl_pending" mqtt
            _sl_pending=""
          fi
          break
        fi
      fi
    done

    wait "$stream_pid" 2>/dev/null
    stream_pid=""

    read -r _up _ < /proc/uptime
    now_ts=$((BTIME + ${_up%.*}))
    _sl_lifetime=$((now_ts - _sl_session_start_ts))

    # A session that survived past the one-shot wait window counts as a healthy
    # connection (max-time expiry is the normal end of life); reconnect at once.
    if [ "$_sl_lifetime" -ge "$MQTT_COMMAND_WAIT_SECONDS" ]; then
      if [ "$stream_failures" -gt 0 ]; then
        log_msg "MQTT stream recovered after ${stream_failures} error(s)"
      fi
      stream_failures=0
      stream_backoff_seconds="$MQTT_SUBSCRIBE_BACKOFF_INITIAL_SECONDS"
      continue
    fi

    stream_failures=$((stream_failures + 1))
    if [ "$stream_failures" -eq 1 ] || [ $((stream_failures % 5)) -eq 0 ]; then
      log_msg "MQTT stream died after ${_sl_lifetime}s failures=${stream_failures} backoff=${stream_backoff_seconds}s"
      log_event "error" "mqtt" "MQTT stream failed (attempt ${stream_failures}, backoff ${stream_backoff_seconds}s)"
    fi

    _cb_thresh="${MQTT_CIRCUIT_BREAKER_THRESHOLD:-50}"
    case "$_cb_thresh" in ''|*[!0-9]*) _cb_thresh=50 ;; esac
    if [ "$stream_failures" -ge "$_cb_thresh" ]; then
      _cb_cooldown="${MQTT_CIRCUIT_BREAKER_COOLDOWN_SECONDS:-300}"
      case "$_cb_cooldown" in ''|*[!0-9]*) _cb_cooldown=300 ;; esac
      log_msg "MQTT circuit breaker tripped (${stream_failures} consecutive failures) — pausing ${_cb_cooldown}s"
      log_event "critical" "mqtt" "MQTT circuit breaker tripped after ${stream_failures} failures; cooling down ${_cb_cooldown}s"
      sleep "$_cb_cooldown"
      stream_failures=0
      stream_backoff_seconds="$MQTT_SUBSCRIBE_BACKOFF_INITIAL_SECONDS"
      continue
    fi

    sleep "$stream_backoff_seconds"
    if [ "$stream_backoff_seconds" -lt "$MQTT_SUBSCRIBE_BACKOFF_MAX_SECONDS" ]; then
      stream_backoff_seconds=$((stream_backoff_seconds * MQTT_SUBSCRIBE_BACKOFF_MULTIPLIER))
      if [ "$stream_backoff_seconds" -gt "$MQTT_SUBSCRIBE_BACKOFF_MAX_SECONDS" ]; then
        stream_backoff_seconds="$MQTT_SUBSCRIBE_BACKOFF_MAX_SECONDS"
      fi
    fi
  done
}

shutdown_bridge()
{
  # a settings file lock taken by a rewrite_config cut short by the signal (AU-18, scripts/cfg-lock.sh)
  command -v cfg_unlock_all >/dev/null 2>&1 && cfg_unlock_all
  if [ -n "$stream_pid" ] && kill -0 "$stream_pid" 2>/dev/null; then
    kill "$stream_pid" 2>/dev/null
  fi
  rm -f "$STREAM_FIFO" 2>/dev/null
  # The listener owns and cleans up its nc/writer PIDs. Never signal an
  # assumed process group: non-interactive ash does not create one per job.
  if [ -n "$MQTT_LISTENER_PID" ] && kill -0 "$MQTT_LISTENER_PID" 2>/dev/null; then
    kill -TERM "$MQTT_LISTENER_PID" 2>/dev/null
    wait "$MQTT_LISTENER_PID" 2>/dev/null || true
  fi
  rm -f "$MQTT_STREAM_RAW" "${MQTT_STREAM_RAW}."* 2>/dev/null
  publish_availability offline
  log_msg "MQTT bridge stopping"
}

run_loop()
{
  if ! load_config enabled || ! mqtt_enabled; then
    log_msg "MQTT bridge disabled in config"
    exit 0
  fi

  trap 'shutdown_bridge; trap - INT TERM EXIT; exit 0' INT TERM
  trap 'shutdown_bridge' EXIT
  log_msg "MQTT bridge started host=${MQTT_HOST}:${MQTT_PORT} root=${MQTT_TOPIC_ROOT}"
  log_event "info" "mqtt" "MQTT bridge started"
  # Start the background listener first: commands are captured from the first
  # second, and the discovery burst below (~40 messages) can go over its
  # connection once the broker has accepted it, instead of one TCP connection
  # each (~45 s at boot, measured). Until then publishes fall back.
  if is_truthy_local "$MQTT_PERSISTENT_SUBSCRIBE"; then
    rm -f "$MQTT_STREAM_RAW" "${MQTT_STREAM_RAW}."* 2>/dev/null
    mqtt_listener_loop &
    MQTT_LISTENER_PID=$!
    log_msg "Persistent MQTT listener started (pid ${MQTT_LISTENER_PID}, topic ${MQTT_TOPIC_COMMAND})"
  fi
  # Give the listener a moment to get its CONNACK.
  _st_i=0
  while [ "$_st_i" -lt 5 ] && is_truthy_local "$MQTT_PERSISTENT_SUBSCRIBE" && [ ! -s "${MQTT_STREAM_RAW}.1" ]; do
    sleep 1; _st_i=$((_st_i + 1))
  done
  publish_availability online
  publish_integration_manifest force >/dev/null 2>&1 || true
  publish_homeassistant_discovery
  publish_event_simple "bridge.start" "online"
  # Seed event-driven binary_sensor and update topics with initial retained states so HA does not show "Unknown"
  mqtt_publish_topic_suffix "babyphone/state" "OFF" 1 >/dev/null 2>&1 || true
  mqtt_publish_topic_suffix "tamper/state" "OFF" 1 >/dev/null 2>&1 || true
  mqtt_publish_topic_suffix "alarm/state" "OFF" 1 >/dev/null 2>&1 || true
  publish_failover_current
  mqtt_publish_topic_suffix "update/state" '{"update_status":"none"}' 1 >/dev/null 2>&1 || true


  if is_truthy_local "$MQTT_PERSISTENT_SUBSCRIBE"; then
    # The background listener above owns the broker connection; the older FIFO
    # stream mode would open a competing one, and its "legacy one-shot polling"
    # log line was plain wrong in this mode — it cost real debugging time.
    log_msg "Command path: persistent listener (spool drained every ${MQTT_SPOOL_POLL_SECONDS}s)"
  elif stream_mode_enabled; then
    if stream_read_supported; then
      log_msg "Persistent subscription enabled (one connection per ${MQTT_STREAM_MAX_SECONDS}s instead of per ${MQTT_COMMAND_WAIT_SECONDS}s poll)"
      run_stream_loop
      # run_stream_loop only returns if the FIFO could not be created —
      # fall through to the legacy one-shot polling loop.
    else
      log_msg "Shell read -t does not preserve partial input; using legacy one-shot polling"
    fi
  fi

  last_health_ts=0
  subscribe_failures=0
  subscribe_backoff_seconds="$MQTT_SUBSCRIBE_BACKOFF_INITIAL_SECONDS"
  while :; do
    read -r _up _ < /proc/uptime
    now_ts=$((BTIME + ${_up%.*}))

    if [ "$last_health_ts" -le 0 ] || [ $((now_ts - last_health_ts)) -ge "$MQTT_HEALTH_INTERVAL_SECONDS" ]; then
      publish_health >/dev/null 2>&1 || true
      publish_integration_manifest >/dev/null 2>&1 || true
      last_health_ts="$now_ts"
    fi

    # Persistent mode: the background listener owns the connection, so here we
    # only drain what it spooled and idle briefly. Health publishing above keeps
    # running on its own timer, which a blocking read would have starved.
    if is_truthy_local "$MQTT_PERSISTENT_SUBSCRIBE"; then
      drain_command_spool
      mqtt_wait "$MQTT_SPOOL_POLL_SECONDS"
      continue
    fi

    cmd_payload="$(subscribe_once_command)"
    subscribe_rc=$?
    if [ "$subscribe_rc" -eq 0 ]; then
      if [ "$subscribe_failures" -gt 0 ]; then
        log_msg "MQTT subscribe recovered after ${subscribe_failures} error(s)"
      fi
      subscribe_failures=0
      subscribe_backoff_seconds="$MQTT_SUBSCRIBE_BACKOFF_INITIAL_SECONDS"
      if [ -n "$cmd_payload" ]; then
        handle_command_payload "$cmd_payload" mqtt
      fi
      sleep 1
      continue
    fi

    subscribe_failures=$((subscribe_failures + 1))
    if [ "$subscribe_failures" -eq 1 ] || [ $((subscribe_failures % 5)) -eq 0 ]; then
      log_msg "MQTT subscribe failed rc=${subscribe_rc} failures=${subscribe_failures} backoff=${subscribe_backoff_seconds}s"
      log_event "error" "mqtt" "MQTT subscribe failed (attempt ${subscribe_failures}, backoff ${subscribe_backoff_seconds}s)"
    fi

    # Circuit breaker: after too many consecutive failures, pause for an extended
    # cooldown before retrying.  This prevents hot-looping against a permanently
    # dead broker and gives the network/broker time to recover.
    _cb_thresh="${MQTT_CIRCUIT_BREAKER_THRESHOLD:-50}"
    case "$_cb_thresh" in ''|*[!0-9]*) _cb_thresh=50 ;; esac
    if [ "$subscribe_failures" -ge "$_cb_thresh" ]; then
      _cb_cooldown="${MQTT_CIRCUIT_BREAKER_COOLDOWN_SECONDS:-300}"
      case "$_cb_cooldown" in ''|*[!0-9]*) _cb_cooldown=300 ;; esac
      log_msg "MQTT circuit breaker tripped (${subscribe_failures} consecutive failures) — pausing ${_cb_cooldown}s"
      log_event "critical" "mqtt" "MQTT circuit breaker tripped after ${subscribe_failures} failures; cooling down ${_cb_cooldown}s"
      sleep "$_cb_cooldown"
      subscribe_failures=0
      subscribe_backoff_seconds="$MQTT_SUBSCRIBE_BACKOFF_INITIAL_SECONDS"
      continue
    fi

    sleep "$subscribe_backoff_seconds"
    if [ "$subscribe_backoff_seconds" -lt "$MQTT_SUBSCRIBE_BACKOFF_MAX_SECONDS" ]; then
      subscribe_backoff_seconds=$((subscribe_backoff_seconds * MQTT_SUBSCRIBE_BACKOFF_MULTIPLIER))
      if [ "$subscribe_backoff_seconds" -gt "$MQTT_SUBSCRIBE_BACKOFF_MAX_SECONDS" ]; then
        subscribe_backoff_seconds="$MQTT_SUBSCRIBE_BACKOFF_MAX_SECONDS"
      fi
    fi
  done
}

publish_mode()
{
  load_config enabled || exit 0
  if ! mqtt_enabled; then exit 0; fi
  while [ $# -ge 2 ]; do
    _pm_suffix="$1"; _pm_payload="$2"; _pm_retain="${3:-0}"
    mqtt_publish_topic_suffix "$_pm_suffix" "$_pm_payload" "$_pm_retain"
    shift 3 2>/dev/null || break
  done
}

command_mode()
{
  load_config
  [ "$BTIME" -gt 0 ] || _load_btime
  cmd_payload="$1"
  cmd_source="${2:-local}"
  [ -n "$cmd_payload" ] || exit 1
  handle_command_payload "$cmd_payload" "$cmd_source"
}

discovery_mode()
{
  load_config enabled || exit 0
  if ! mqtt_enabled; then exit 0; fi
  publish_availability online
  publish_integration_manifest force >/dev/null 2>&1 || true
  publish_homeassistant_discovery
  publish_health >/dev/null 2>&1 || true
}

# A fresh picture when something happens (motion, sound, tamper: motion-event.sh, sound-detection, tamper-detect.sh),
# published as the camera entity's image (<root>/snapshot/image, retained, the JPEG bytes) and announced on
# <root>/snapshot/event, for Home Assistant notifications. mqtt.conf MQTT_SNAPSHOT_ON_EVENT=1 (off by default: about
# 40 KB per event), at most one picture every MQTT_SNAPSHOT_COOLDOWN_SECONDS (10).
snapshot_event_mode()
{
  # $1 = event type, $2 = picture file (optional)
  load_config enabled || exit 0
  mqtt_enabled || exit 0
  is_truthy_local "$MQTT_SNAPSHOT_ON_EVENT" || exit 0
  _se_type="$(printf '%s' "${1:-event}" | tr -cd 'a-z_' | cut -c1-24)"
  read -r _se_up _ < /proc/uptime
  _se_now=$((BTIME + ${_se_up%.*}))
  _se_cd="${MQTT_SNAPSHOT_COOLDOWN_SECONDS:-10}"
  case "$_se_cd" in ''|*[!0-9]*) _se_cd=10 ;; esac
  _se_last=0
  [ -r /tmp/mqtt-snapshot-event.last ] && read -r _se_last < /tmp/mqtt-snapshot-event.last
  case "$_se_last" in ''|*[!0-9]*) _se_last=0 ;; esac
  [ $((_se_now - _se_last)) -ge "$_se_cd" ] || exit 0
  echo "$_se_now" > /tmp/mqtt-snapshot-event.last
  # a fixed path (no RAM build-up); the next one comes after the cooldown, once this one is sent
  _se_path=/tmp/mqtt-event-snapshot.jpg
  # $2 = the picture of the event when there is one (the best shot of motion_best_shot=1): sent as it is
  if [ -n "$2" ] && [ -s "$2" ]; then cp "$2" "$_se_path" 2>/dev/null || take_snapshot "$_se_path" || exit 0
  else take_snapshot "$_se_path" || exit 0; fi
  mqtt_publish_file "${MQTT_TOPIC_ROOT}/snapshot/image" "$_se_path" 1 >/dev/null 2>&1 || true
  mqtt_publish_topic_suffix "snapshot/event" "$(printf '{"ts":%s,"type":"%s"}' "$_se_now" "${_se_type:-event}")" 0 >/dev/null 2>&1 || true
}

# Worker modes of tc100-mqttd (src/mqttd): it runs these with MQTT_SINK=1.
print_config_mode()
{
  load_config
  _pc_en=0
  mqtt_enabled && _pc_en=1
  printf 'MQTT_ENABLE=%s\n' "$_pc_en"
  for _pc_k in MQTT_HOST MQTT_PORT MQTT_USER MQTT_PASSWORD MQTT_CLIENT_ID MQTT_TOPIC_ROOT MQTT_TOPIC_COMMAND \
    MQTT_HEALTH_INTERVAL_SECONDS MQTT_KEEPALIVE_PING_SECONDS MQTT_SUBSCRIBE_BACKOFF_INITIAL_SECONDS \
    MQTT_SUBSCRIBE_BACKOFF_MAX_SECONDS MQTT_SUBSCRIBE_BACKOFF_MULTIPLIER; do
    eval "_pc_v=\"\${$_pc_k}\""
    printf '%s=%s\n' "$_pc_k" "$_pc_v"
  done
  _pc_cb="${MQTT_CIRCUIT_BREAKER_THRESHOLD:-50}"
  case "$_pc_cb" in ''|*[!0-9]*) _pc_cb=50 ;; esac
  printf 'MQTT_CIRCUIT_BREAKER_THRESHOLD=%s\n' "$_pc_cb"
  _pc_cb="${MQTT_CIRCUIT_BREAKER_COOLDOWN_SECONDS:-300}"
  case "$_pc_cb" in ''|*[!0-9]*) _pc_cb=300 ;; esac
  printf 'MQTT_CIRCUIT_BREAKER_COOLDOWN_SECONDS=%s\n' "$_pc_cb"
  # MQTT_PROTOCOL: auto (MQTT 5, else 3.1.1), 5, 3.1.1; anything else is auto. Only tc100-mqttd reads it: the shell
  # bridge and the one-shot publish of this script (no daemon running) speak 3.1.1.
  case "${MQTT_PROTOCOL:-auto}" in 5|3.1.1) _pc_v="$MQTT_PROTOCOL" ;; *) _pc_v=auto ;; esac
  printf 'MQTT_PROTOCOL=%s\n' "$_pc_v"
  # MQTT_DISCOVERY_IMPL=c: tc100-mqttd builds the Home Assistant discovery itself from these values (single source:
  # this script resolves them, the daemon only formats)
  _pc_di=sh
  [ "$MQTT_DISCOVERY_IMPL" = c ] && _pc_di=c
  printf 'MQTT_DISCOVERY_IMPL=%s\n' "$_pc_di"
  if [ "$_pc_di" = c ]; then
    _pc_v=0; ha_discovery_enabled && _pc_v=1
    printf 'HA_DISCOVERY=%s\n' "$_pc_v"
    printf 'HA_DISCOVERY_PREFIX=%s\n' "$MQTT_HA_DISCOVERY_PREFIX"
    ha_identity
    printf 'HA_NODE_ID=%s\nHA_DEVICE_NAME=%s\nHA_SW=%s\n' "$node_id" "$hostname_value" "$_mb_ver"
    _pc_v=0
    { is_truthy_local "$MQTT_HA_CAMERA_ENTITY_ENABLE" || is_truthy_local "$MQTT_SNAPSHOT_ON_EVENT"; } && _pc_v=1
    printf 'HA_CAMERA=%s\n' "$_pc_v"
    _pc_v=0
    command -v isp_tune_json >/dev/null 2>&1 && _pc_v=1
    printf 'HA_ISP=%s\n' "$_pc_v"
    _pc_v=1; mqtt_admin_cmds_enabled || _pc_v=0
    printf 'HA_ADMIN_CMDS=%s\n' "$_pc_v"
  fi
}

# what run_loop does once the broker has accepted the connection (availability is the daemon's own)
# "nodisc" (MQTT_DISCOVERY_IMPL=c): the daemon has published the discovery itself
startup_mode()
{
  load_config enabled || exit 0
  mqtt_enabled || exit 0
  publish_integration_manifest force >/dev/null 2>&1 || true
  [ "$1" = nodisc ] || publish_homeassistant_discovery
  publish_event_simple "bridge.start" "online"
  # Seed event-driven binary_sensor and update topics with initial retained states so HA does not show "Unknown"
  mqtt_publish_topic_suffix "babyphone/state" "OFF" 1 >/dev/null 2>&1 || true
  mqtt_publish_topic_suffix "tamper/state" "OFF" 1 >/dev/null 2>&1 || true
  mqtt_publish_topic_suffix "alarm/state" "OFF" 1 >/dev/null 2>&1 || true
  publish_failover_current
  mqtt_publish_topic_suffix "update/state" '{"update_status":"none"}' 1 >/dev/null 2>&1 || true
}

# one health cycle of run_loop
health_cycle_mode()
{
  load_config enabled || exit 0
  mqtt_enabled || exit 0
  publish_health >/dev/null 2>&1 || true
  publish_integration_manifest >/dev/null 2>&1 || true
}

case "$1" in
  run|daemon|"")
    run_loop
    ;;
  print-config)
    print_config_mode
    ;;
  startup)
    startup_mode "$2"
    ;;
  health-cycle)
    health_cycle_mode
    ;;
  log-event)
    log_event "$2" "mqtt" "$3"
    ;;
  snapshot-event)
    snapshot_event_mode "$2" "$3"
    ;;
  discovery)
    discovery_mode
    ;;
  publish)
    shift
    publish_mode "$@"
    ;;
  command)
    command_mode "$2" "$3"
    ;;
  *)
    echo "Usage: $0 [run|discovery|publish <topic_suffix> <payload> [retain]|command <payload> [source]|print-config|startup|health-cycle|log-event <level> <message>|snapshot-event <type>]"
    exit 1
    ;;
esac
