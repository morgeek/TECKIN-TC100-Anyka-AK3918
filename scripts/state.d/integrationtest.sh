# shellcheck shell=sh
# state.cgi handler: integrationtest (sourced by www/cgi-bin/state.cgi)

rtsp_describe_local_ok() {
  describe_path="$1"
  describe_port="$2"
  describe_timeout="$5"

  # The bundled curl cannot load libcurl from the CGI environment and its RTSP
  # build sends OPTIONS even when asked for DESCRIBE. Probe the endpoint with a
  # tiny raw request instead. A 401 challenge is a valid response when Digest
  # authentication is enabled; an unauthenticated endpoint must return SDP.
  describe_uri="rtsp://127.0.0.1:${describe_port}/${describe_path}"
  describe_reply="$(printf 'DESCRIBE %s RTSP/1.0\r\nCSeq: 1\r\nAccept: application/sdp\r\n\r\n' "$describe_uri" \
    | nc -w "$describe_timeout" 127.0.0.1 "$describe_port" 2>/dev/null)" || return 1
  case "$describe_reply" in
    *'RTSP/1.0 401 Unauthorized'*) return 0 ;;
    *'RTSP/1.0 200 OK'*'m=video'*) return 0 ;;
    *) return 1 ;;
  esac
}

detect_primary_ip
if [ -r /proc/sys/kernel/hostname ]; then
  read -r test_hostname < /proc/sys/kernel/hostname
else
  test_hostname="$(hostname 2>/dev/null)"
fi
[ -n "$test_hostname" ] || test_hostname="TC100 Camera"

load_conf_file /mnt/config/rtspserver.conf   # read_rtsp_stream_summary reads the C_* variables it sets
read_rtsp_stream_summary
rtsp_username_test="$(read_conf_value /mnt/config/rtspserver.conf USERNAME root)"
rtsp_password_test="$(read_conf_value /mnt/config/rtspserver.conf USERPASSWORD pass)"
rtsp_substream_enabled_test="$(truthy_flag "$(read_conf_value /mnt/config/boot.conf RTSP_SUBSTREAM 1)")"
rtsp_timeout_test=4
onvif_port_test="$(sanitize_int "$(read_conf_value /mnt/config/onvif.conf ONVIF_PORT 8081)" 8081)"
if [ "$onvif_port_test" -lt 1 ] || [ "$onvif_port_test" -gt 65535 ]; then
  onvif_port_test=8081
fi
mqtt_enabled_test="$(truthy_flag "$(read_conf_value /mnt/config/mqtt.conf MQTT_ENABLE 0)")"
mqtt_topic_root_test="$(read_conf_value /mnt/config/mqtt.conf MQTT_TOPIC_ROOT tc100/camera)"
mqtt_broker_host_test="$(read_conf_value /mnt/config/mqtt.conf MQTT_HOST 127.0.0.1)"
mqtt_broker_port_test="$(sanitize_int "$(read_conf_value /mnt/config/mqtt.conf MQTT_PORT 1883)" 1883)"
if [ "$mqtt_broker_port_test" -lt 1 ] || [ "$mqtt_broker_port_test" -gt 65535 ]; then
  mqtt_broker_port_test=1883
fi

rtsp_main_status="fail"
rtsp_main_detail="RTSP service is not running."
if [ -x /mnt/controlscripts/rtsp-h26x ] && /mnt/controlscripts/rtsp-h26x status >/dev/null 2>&1; then
  if rtsp_describe_local_ok "video0_unicast" "$rtsp_port" "$rtsp_username_test" "$rtsp_password_test" "$rtsp_timeout_test"; then
    rtsp_main_status="ok"
    rtsp_main_detail="RTSP endpoint responded for video0_unicast."
  else
    rtsp_main_status="fail"
    rtsp_main_detail="RTSP endpoint did not respond for video0_unicast."
  fi
fi

rtsp_sub_status="disabled"
rtsp_sub_detail="Substream disabled by RTSP_SUBSTREAM=0."
if [ "$rtsp_substream_enabled_test" = "1" ]; then
  rtsp_sub_status="fail"
  rtsp_sub_detail="RTSP substream check failed because RTSP service is not running."
  if [ -x /mnt/controlscripts/rtsp-h26x ] && /mnt/controlscripts/rtsp-h26x status >/dev/null 2>&1; then
    if rtsp_describe_local_ok "video1_unicast" "$rtsp_port" "$rtsp_username_test" "$rtsp_password_test" "$rtsp_timeout_test"; then
      rtsp_sub_status="ok"
      rtsp_sub_detail="RTSP endpoint responded for video1_unicast."
    else
      rtsp_sub_status="fail"
      rtsp_sub_detail="RTSP endpoint did not respond for video1_unicast."
    fi
  fi
fi

onvif_status="disabled"
onvif_detail="ONVIF service is not running."
if [ -x /mnt/controlscripts/onvif ] && /mnt/controlscripts/onvif status >/dev/null 2>&1; then
  if /mnt/controlscripts/onvif health >/dev/null 2>&1; then
    onvif_status="ok"
    onvif_detail="ONVIF service is healthy on port ${onvif_port_test}."
  else
    onvif_status="fail"
    onvif_detail="ONVIF health check failed on port ${onvif_port_test}."
  fi
fi

mqtt_status="disabled"
mqtt_detail="MQTT bridge disabled in config."
if [ "$mqtt_enabled_test" = "1" ]; then
  if [ -x /mnt/scripts/mqtt-bridge.sh ]; then
    _read_now_ts
    mqtt_selftest_payload="$(printf '{"ts":%s,"type":"integration_selftest","origin":"state.cgi"}' "$now_ts")"
    if /mnt/scripts/mqtt-bridge.sh publish selftest "$mqtt_selftest_payload" 0 >/dev/null 2>&1; then
      mqtt_status="ok"
      mqtt_detail="Published self-test payload to ${mqtt_topic_root_test}/selftest via ${mqtt_broker_host_test}:${mqtt_broker_port_test}."
    else
      mqtt_status="fail"
      mqtt_detail="MQTT publish failed to ${mqtt_broker_host_test}:${mqtt_broker_port_test}."
    fi
  else
    mqtt_status="fail"
    mqtt_detail="MQTT bridge helper script is missing."
  fi
fi

snapshot_status="fail"
snapshot_detail="Snapshot capture failed."
_read_now_ts
snapshot_tmp="/tmp/integration-selftest.$$.$now_ts.jpg"
# take_snapshot: the picture tc100_rtsp keeps
if ( . /mnt/scripts/common_functions.sh; take_snapshot "$snapshot_tmp" ); then
  snapshot_status="ok"
  snapshot_detail="Local snapshot capture succeeded."
else
  snapshot_status="fail"
  snapshot_detail="tc100_rtsp made no picture."
fi
rm -f "$snapshot_tmp" >/dev/null 2>&1 || true

overall_status="ok"
overall_ok=1
for integration_test_status in "$rtsp_main_status" "$rtsp_sub_status" "$onvif_status" "$mqtt_status" "$snapshot_status"; do
  if [ "$integration_test_status" = "fail" ]; then
    overall_status="fail"
    overall_ok=0
    break
  fi
  if [ "$integration_test_status" = "disabled" ] && [ "$overall_status" = "ok" ]; then
    overall_status="warn"
  fi
done

_read_now_ts
test_time_utc="$(_format_iso8601_utc "$now_ts")"
test_time_utc_json="$(json_escape "$test_time_utc")"
test_hostname_json="$(json_escape "$test_hostname")"
primary_ip_json="$(json_escape "$primary_ip")"
overall_status_json="$(json_escape "$overall_status")"
rtsp_main_status_json="$(json_escape "$rtsp_main_status")"
rtsp_main_detail_json="$(json_escape "$rtsp_main_detail")"
rtsp_sub_status_json="$(json_escape "$rtsp_sub_status")"
rtsp_sub_detail_json="$(json_escape "$rtsp_sub_detail")"
onvif_status_json="$(json_escape "$onvif_status")"
onvif_detail_json="$(json_escape "$onvif_detail")"
mqtt_status_json="$(json_escape "$mqtt_status")"
mqtt_detail_json="$(json_escape "$mqtt_detail")"
snapshot_status_json="$(json_escape "$snapshot_status")"
snapshot_detail_json="$(json_escape "$snapshot_detail")"

printf '{"timestamp_utc":"%s","hostname":"%s","primary_ip":"%s","overall_status":"%s","overall_ok":%s,"tests":{"rtsp_main":{"status":"%s","detail":"%s"},"rtsp_sub":{"status":"%s","detail":"%s"},"onvif":{"status":"%s","detail":"%s"},"mqtt_publish":{"status":"%s","detail":"%s"},"snapshot":{"status":"%s","detail":"%s"}}}\n' \
  "$test_time_utc_json" "$test_hostname_json" "$primary_ip_json" "$overall_status_json" "$overall_ok" \
  "$rtsp_main_status_json" "$rtsp_main_detail_json" \
  "$rtsp_sub_status_json" "$rtsp_sub_detail_json" \
  "$onvif_status_json" "$onvif_detail_json" \
  "$mqtt_status_json" "$mqtt_detail_json" \
  "$snapshot_status_json" "$snapshot_detail_json"
