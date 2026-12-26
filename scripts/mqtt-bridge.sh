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

# Lazy loader for split modules under scripts/mqtt.d/ (avoids parsing discovery/health/commands/daemon
# on one-shot publish and event calls).
_MQTT_D="${MQTT_D:-/mnt/scripts/mqtt.d}"
_mqtt_load() {
  [ -f "$_MQTT_D/$1.sh" ] && . "$_MQTT_D/$1.sh"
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
  _mqtt_load commands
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
  _mqtt_load manifest; _mqtt_load discovery; _mqtt_load health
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
  _mqtt_load manifest
  [ "$1" = nodisc ] || _mqtt_load discovery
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
  _mqtt_load health; _mqtt_load manifest
  mqtt_enabled || exit 0
  publish_health >/dev/null 2>&1 || true
  publish_integration_manifest >/dev/null 2>&1 || true
}

case "$1" in
  run|daemon|"")
    _mqtt_load daemon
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
