# shellcheck shell=sh
# MQTT Home Assistant auto-discovery publishers (lazy-loaded by scripts/mqtt-bridge.sh).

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
