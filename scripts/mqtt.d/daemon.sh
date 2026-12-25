# shellcheck shell=sh
# Shell MQTT daemon loop & command spool subscriber (lazy-loaded when MQTT_BRIDGE_IMPL=shell).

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
  _mqtt_load manifest; _mqtt_load discovery; _mqtt_load health; _mqtt_load commands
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
