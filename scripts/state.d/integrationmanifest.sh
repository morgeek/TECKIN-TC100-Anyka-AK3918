# shellcheck shell=sh
# state.cgi handler: integrationmanifest (sourced by www/cgi-bin/state.cgi)

userinfo_safe() {
  case "$1" in
    ''|*[!A-Za-z0-9._~-]*)
      return 1
      ;;
    *)
      return 0
      ;;
  esac
}

prepare_rtsp_auth_template() {
  url_user="$1"
  url_password="$2"
  rtsp_url_auth_embedded=0
  rtsp_url_auth_warning=""
  rtsp_url_auth_prefix=""

  if [ -n "$url_user" ] || [ -n "$url_password" ]; then
    if userinfo_safe "$url_user" && userinfo_safe "$url_password"; then
      rtsp_url_auth_prefix="${url_user}:${url_password}@"
      rtsp_url_auth_embedded=1
    else
      rtsp_url_auth_prefix="USERNAME:PASSWORD@"
      rtsp_url_auth_warning="RTSP credentials contain URL-sensitive characters; replace USERNAME/PASSWORD or percent-encode them in client configs."
    fi
  fi
}

build_rtsp_url_template() {
  url_host="$1"
  url_port="$2"
  url_path="$3"
  printf 'rtsp://%s%s:%s/%s' "$rtsp_url_auth_prefix" "$url_host" "$url_port" "$url_path"
}

build_web_base_url() {
  web_host="$1"
  web_enabled=1
  web_base_url="http://${web_host}"
}

slugify_value() {
  printf '%s' "$1" | tr '[:upper:]' '[:lower:]' | sed 's/[^a-z0-9]/_/g; s/__*/_/g; s/^_//; s/_$//'
}

if [ -r /proc/sys/kernel/hostname ]; then
  read -r manifest_hostname < /proc/sys/kernel/hostname
else
  manifest_hostname="$(hostname 2>/dev/null)"
fi
[ -n "$manifest_hostname" ] || manifest_hostname="TC100 Camera"
case "$F_redact" in 1|true|on|yes|enabled|TRUE|YES|ON) manifest_redact=1 ;; *) manifest_redact=0 ;; esac

detect_primary_ip

manifest_web_mode="http"   # fixed: kept in the JSON for Home Assistant consumers
build_web_base_url "$primary_ip"

web_snapshot_url=""
web_healthsnapshot_url=""
web_manifest_url=""
web_motion_events_url=""
web_motion_thumbnail_url=""
if [ "$web_enabled" = "1" ]; then
  web_snapshot_url="${web_base_url}/cgi-bin/currentpic.cgi"
  web_healthsnapshot_url="${web_base_url}/cgi-bin/state.cgi?cmd=healthsnapshot"
  web_manifest_url="${web_base_url}/cgi-bin/state.cgi?cmd=integrationmanifest"
  web_motion_events_url="${web_base_url}/cgi-bin/motionevents.cgi?limit=20"
  web_motion_thumbnail_url="${web_base_url}/cgi-bin/motionthumb.cgi"
fi

load_conf_files /mnt/config/rtspserver.conf /mnt/config/boot.conf /mnt/config/onvif.conf /mnt/config/mqtt.conf
read_rtsp_stream_summary
manifest_camera_slug="$(slugify_value "$manifest_hostname")"
[ -n "$manifest_camera_slug" ] || manifest_camera_slug="$(slugify_value "${C_MQTT_CLIENT_ID:-tc100-camera}")"
[ -n "$manifest_camera_slug" ] || manifest_camera_slug="tc100_camera"
rtsp_username="${C_USERNAME:-root}"
rtsp_password="${C_USERPASSWORD:-pass}"
case "${C_RTSP_SUBSTREAM:-1}" in 1|true|on|yes|enabled) rtsp_substream_enabled=1 ;; *) rtsp_substream_enabled=0 ;; esac
case "${C_RTSP_AUDIO:-1}" in 1|true|on|yes|enabled) rtsp_audio_enabled=1 ;; *) rtsp_audio_enabled=0 ;; esac
onvif_stream_policy_value="${C_ONVIF_STREAM_POLICY:-main-primary}"
rtsp_manifest_username="$rtsp_username"
rtsp_manifest_password="$rtsp_password"
if [ "$manifest_redact" = "1" ]; then
  rtsp_auth_embedded=0
  if [ -n "$rtsp_username" ] || [ -n "$rtsp_password" ]; then
    rtsp_manifest_username="USERNAME"
    rtsp_manifest_password=""
    rtsp_url_auth_prefix="USERNAME:PASSWORD@"
    rtsp_auth_warning="Credentials omitted from redacted manifest; replace USERNAME/PASSWORD in client configs."
  else
    rtsp_manifest_username=""
    rtsp_manifest_password=""
    rtsp_url_auth_prefix=""
    rtsp_auth_warning=""
  fi
else
  prepare_rtsp_auth_template "$rtsp_username" "$rtsp_password"
  rtsp_auth_embedded="$rtsp_url_auth_embedded"
  rtsp_auth_warning="$rtsp_url_auth_warning"
fi
rtsp_main_url="$(build_rtsp_url_template "$primary_ip" "$rtsp_port" "video0_unicast")"
rtsp_sub_url=""
if [ "$rtsp_substream_enabled" = "1" ]; then
  rtsp_sub_url="$(build_rtsp_url_template "$primary_ip" "$rtsp_port" "video1_unicast")"
fi

frigate_record_url="$rtsp_main_url"
frigate_detect_url="$rtsp_main_url"
frigate_detect_source="main"
if [ "$rtsp_substream_enabled" = "1" ] && [ -n "$rtsp_sub_url" ]; then
  frigate_detect_url="$rtsp_sub_url"
  frigate_detect_source="sub"
fi

cfg_int onvif_port ONVIF_PORT 8081
if [ "$onvif_port" -lt 1 ] || [ "$onvif_port" -gt 65535 ]; then
  onvif_port=8081
fi
onvif_device_service_url="http://${primary_ip}:${onvif_port}/onvif/device_service"

case "${C_MQTT_ENABLE:-0}" in 1|true|on|yes|enabled) mqtt_enabled_flag=1 ;; *) mqtt_enabled_flag=0 ;; esac
mqtt_broker_host="${C_MQTT_HOST:-127.0.0.1}"
cfg_int mqtt_broker_port MQTT_PORT 1883
if [ "$mqtt_broker_port" -lt 1 ] || [ "$mqtt_broker_port" -gt 65535 ]; then
  mqtt_broker_port=1883
fi
mqtt_username="${C_MQTT_USER:-}"
mqtt_password="${C_MQTT_PASSWORD:-}"
mqtt_manifest_username="$mqtt_username"
mqtt_manifest_password="$mqtt_password"
if [ "$manifest_redact" = "1" ]; then
  mqtt_manifest_username=""
  mqtt_manifest_password=""
fi
mqtt_client_id="${C_MQTT_CLIENT_ID:-tc100-camera}"
mqtt_topic_root="${C_MQTT_TOPIC_ROOT:-tc100/camera}"
mqtt_command_topic="${C_MQTT_TOPIC_COMMAND:-}"
[ -n "$mqtt_command_topic" ] || mqtt_command_topic="${mqtt_topic_root}/command"
case "${C_MQTT_HA_DISCOVERY_ENABLE:-1}" in 1|true|on|yes|enabled) mqtt_discovery_enabled=1 ;; *) mqtt_discovery_enabled=0 ;; esac
mqtt_discovery_prefix="${C_MQTT_HA_DISCOVERY_PREFIX:-homeassistant}"
mqtt_availability_topic="${mqtt_topic_root}/availability"
mqtt_health_topic="${mqtt_topic_root}/health"
mqtt_motion_state_topic="${mqtt_topic_root}/motion/state"
mqtt_event_topic="${mqtt_topic_root}/event"
mqtt_snapshot_last_path_topic="${mqtt_topic_root}/snapshot/last_path"
mqtt_integration_manifest_topic="${mqtt_topic_root}/integration/manifest"
mqtt_integration_selftest_topic="${mqtt_topic_root}/integration/selftest"
mqtt_command_result_topic="${mqtt_topic_root}/command/result"
mqtt_command_last_result_topic="${mqtt_topic_root}/command/last_result"
mqtt_repair_last_result_topic="${mqtt_topic_root}/repair/last_result"

_read_now_ts
manifest_time_utc="$(_format_iso8601_utc "$now_ts")"
json_esc_to manifest_time_utc_json "$manifest_time_utc"
json_esc_to manifest_hostname_json "$manifest_hostname"
json_esc_to manifest_camera_slug_json "$manifest_camera_slug"
json_esc_to primary_ip_json "$primary_ip"
json_esc_to web_mode_json "$manifest_web_mode"
json_esc_to web_base_url_json "$web_base_url"
json_esc_to web_snapshot_url_json "$web_snapshot_url"
json_esc_to web_healthsnapshot_url_json "$web_healthsnapshot_url"
json_esc_to web_manifest_url_json "$web_manifest_url"
json_esc_to web_motion_events_url_json "$web_motion_events_url"
json_esc_to web_motion_thumbnail_url_json "$web_motion_thumbnail_url"
json_esc_to rtsp_username_json "$rtsp_manifest_username"
json_esc_to rtsp_password_json "$rtsp_manifest_password"
json_esc_to rtsp_auth_warning_json "$rtsp_auth_warning"
json_esc_to rtsp_main_url_json "$rtsp_main_url"
json_esc_to rtsp_sub_url_json "$rtsp_sub_url"
json_esc_to codec0_json "$codec0_name"
json_esc_to codec1_json "$codec1_name"
json_esc_to frigate_record_url_json "$frigate_record_url"
json_esc_to frigate_detect_url_json "$frigate_detect_url"
json_esc_to frigate_detect_source_json "$frigate_detect_source"
json_esc_to onvif_device_service_url_json "$onvif_device_service_url"
json_esc_to onvif_stream_policy_json "$onvif_stream_policy_value"
json_esc_to mqtt_broker_host_json "$mqtt_broker_host"
json_esc_to mqtt_username_json "$mqtt_manifest_username"
json_esc_to mqtt_password_json "$mqtt_manifest_password"
json_esc_to mqtt_client_id_json "$mqtt_client_id"
json_esc_to mqtt_topic_root_json "$mqtt_topic_root"
json_esc_to mqtt_command_topic_json "$mqtt_command_topic"
json_esc_to mqtt_discovery_prefix_json "$mqtt_discovery_prefix"
json_esc_to mqtt_availability_topic_json "$mqtt_availability_topic"
json_esc_to mqtt_health_topic_json "$mqtt_health_topic"
json_esc_to mqtt_motion_state_topic_json "$mqtt_motion_state_topic"
json_esc_to mqtt_event_topic_json "$mqtt_event_topic"
json_esc_to mqtt_snapshot_last_path_topic_json "$mqtt_snapshot_last_path_topic"
json_esc_to mqtt_integration_manifest_topic_json "$mqtt_integration_manifest_topic"
json_esc_to mqtt_integration_selftest_topic_json "$mqtt_integration_selftest_topic"
json_esc_to mqtt_command_result_topic_json "$mqtt_command_result_topic"
json_esc_to mqtt_command_last_result_topic_json "$mqtt_command_last_result_topic"
json_esc_to mqtt_repair_last_result_topic_json "$mqtt_repair_last_result_topic"

printf '{"generated_at_utc":"%s","hostname":"%s","camera_slug":"%s","primary_ip":"%s","web":{"mode":"%s","enabled":%s,"base_url":"%s","snapshot_url":"%s","healthsnapshot_url":"%s","integration_manifest_url":"%s","motion_events_url":"%s","motion_thumbnail_url":"%s"},"rtsp":{"username":"%s","password":"%s","port":%s,"auth_embedded":%s,"auth_warning":"%s","audio_enabled":%s,"substream_enabled":%s,"main":{"path":"video0_unicast","url":"%s","codec":"%s","width":%s,"height":%s,"fps":%s},"sub":{"path":"video1_unicast","url":"%s","codec":"%s","width":%s,"height":%s,"fps":%s},"frigate":{"record_url":"%s","detect_url":"%s","detect_source":"%s"}},"onvif":{"port":%s,"device_service_url":"%s","stream_policy":"%s"},"mqtt":{"enabled":%s,"broker_host":"%s","broker_port":%s,"username":"%s","password":"%s","client_id":"%s","discovery_enabled":%s,"discovery_prefix":"%s","topic_root":"%s","command_topic":"%s","availability_topic":"%s","health_topic":"%s","motion_state_topic":"%s","event_topic":"%s","snapshot_last_path_topic":"%s","integration_manifest_topic":"%s","integration_selftest_topic":"%s","command_result_topic":"%s","command_last_result_topic":"%s","repair_last_result_topic":"%s"}}\n' \
  "$manifest_time_utc_json" "$manifest_hostname_json" "$manifest_camera_slug_json" "$primary_ip_json" \
  "$web_mode_json" "$web_enabled" "$web_base_url_json" "$web_snapshot_url_json" "$web_healthsnapshot_url_json" "$web_manifest_url_json" "$web_motion_events_url_json" "$web_motion_thumbnail_url_json" \
  "$rtsp_username_json" "$rtsp_password_json" "$rtsp_port" "$rtsp_auth_embedded" "$rtsp_auth_warning_json" "$rtsp_audio_enabled" "$rtsp_substream_enabled" \
  "$rtsp_main_url_json" "$codec0_json" "$width0" "$height0" "$fps0" \
  "$rtsp_sub_url_json" "$codec1_json" "$width1" "$height1" "$fps1" \
  "$frigate_record_url_json" "$frigate_detect_url_json" "$frigate_detect_source_json" \
  "$onvif_port" "$onvif_device_service_url_json" "$onvif_stream_policy_json" \
  "$mqtt_enabled_flag" "$mqtt_broker_host_json" "$mqtt_broker_port" "$mqtt_username_json" "$mqtt_password_json" "$mqtt_client_id_json" "$mqtt_discovery_enabled" "$mqtt_discovery_prefix_json" "$mqtt_topic_root_json" "$mqtt_command_topic_json" "$mqtt_availability_topic_json" "$mqtt_health_topic_json" "$mqtt_motion_state_topic_json" "$mqtt_event_topic_json" "$mqtt_snapshot_last_path_topic_json" "$mqtt_integration_manifest_topic_json" "$mqtt_integration_selftest_topic_json" "$mqtt_command_result_topic_json" "$mqtt_command_last_result_topic_json" "$mqtt_repair_last_result_topic_json"
