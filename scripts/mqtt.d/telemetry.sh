# shellcheck shell=sh
# MQTT port/service/power/temperature/slow-health telemetry helpers (lazy-loaded by scripts/mqtt.d/health.sh).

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
