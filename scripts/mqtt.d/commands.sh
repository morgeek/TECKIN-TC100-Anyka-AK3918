# shellcheck shell=sh
# MQTT command dispatcher & service/tuning handlers (lazy-loaded by scripts/mqtt-bridge.sh).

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

  _mqtt_load manifest; _mqtt_load discovery; _mqtt_load health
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
      _mqtt_load manifest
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
      _mqtt_load manifest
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
      _mqtt_load manifest; _mqtt_load discovery
      publish_integration_manifest force >/dev/null 2>&1 || true
      publish_homeassistant_discovery
      publish_event_simple "command.discovery" "published"
      publish_command_result "discovery" "published" "Published Home Assistant discovery payloads." 1 "$command_source" integration
      ;;
    health|health_now)
      _mqtt_load manifest; _mqtt_load health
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
    _mqtt_load manifest; _mqtt_load health
    rm -f "$HEALTH_SLOW_CACHE_FILE" >/dev/null 2>&1 || true
    publish_integration_manifest >/dev/null 2>&1 || true
    publish_health >/dev/null 2>&1 || true
  fi

  return "$command_rc"
}
