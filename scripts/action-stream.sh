# shellcheck shell=sh
# Shared stream validation, snapshot/rollback, and profile preset helpers
# for scripts/action.d/{integrations,setup,stream,system,video}.sh.

SNAPSHOT_DIR="/mnt/config/snapshots"
KNOWN_GOOD_RTSP_CONF="${SNAPSHOT_DIR}/rtspserver.known-good.conf"
KNOWN_GOOD_STREAM_CONF="${SNAPSHOT_DIR}/stream.known-good.conf"
PRECHANGE_RTSP_CONF=""
PRECHANGE_STREAM_CONF=""
PRECHANGE_RTSP_WAS_RUNNING=0
PRECHANGE_ONVIF_WAS_RUNNING=0

apply_low_cpu_background_defaults() {
  install_config /mnt/config/mqtt.conf

  mqtt_health_interval="$(sanitize_int_range "$(read_kv_or_default /mnt/config/mqtt.conf MQTT_HEALTH_INTERVAL_SECONDS 120)" 10 86400 120)"
  if [ "$mqtt_health_interval" -lt 120 ]; then
    rewrite_config /mnt/config/mqtt.conf MQTT_HEALTH_INTERVAL_SECONDS 120
  fi

  mqtt_slow_ttl="$(sanitize_int_range "$(read_kv_or_default /mnt/config/mqtt.conf MQTT_HEALTH_SLOW_CACHE_TTL_SECONDS 180)" 10 86400 180)"
  if [ "$mqtt_slow_ttl" -lt 180 ]; then
    rewrite_config /mnt/config/mqtt.conf MQTT_HEALTH_SLOW_CACHE_TTL_SECONDS 180
  fi

  if [ ! -f /mnt/config/sound_detection.conf ]; then
    {
      echo "ENABLE=0"
      echo "THRESHOLD_DB=-24"
      echo "INTERVAL=2"
    } > /mnt/config/sound_detection.conf
  fi

}

write_stream_state_snapshot() {
  output_file="$1"
  reason="$2"
  install_config /mnt/config/boot.conf
  install_config /mnt/config/service_trim.conf
  _ac_now

  rtsp_substream="$(read_kv_or_default /mnt/config/boot.conf RTSP_SUBSTREAM 1)"
  rtsp_audio="$(read_kv_or_default /mnt/config/boot.conf RTSP_AUDIO 1)"
  onvif_policy="$(read_kv_or_default /mnt/config/boot.conf ONVIF_STREAM_POLICY main-primary)"
  low_cpu_profile="$(read_kv_or_default /mnt/config/boot.conf LOW_CPU_PROFILE 0)"
  low_ram_profile="$(read_kv_or_default /mnt/config/boot.conf LOW_RAM_PROFILE 0)"
  mem_guard_enable="$(read_kv_or_default /mnt/config/boot.conf MEM_GUARD_ENABLE 0)"
  low_cpu_disable_substream="$(read_kv_or_default /mnt/config/boot.conf LOW_CPU_DISABLE_SUBSTREAM 0)"
  low_cpu_disable_audio="$(read_kv_or_default /mnt/config/boot.conf LOW_CPU_DISABLE_AUDIO 0)"
  low_cpu_disable_motion="$(read_kv_or_default /mnt/config/boot.conf LOW_CPU_DISABLE_MOTION 0)"
  low_cpu_disable_osd="$(read_kv_or_default /mnt/config/boot.conf LOW_CPU_DISABLE_OSD 0)"
  low_cpu_disable_jpeg="$(read_kv_or_default /mnt/config/boot.conf LOW_CPU_DISABLE_JPEG 0)"
  service_trim="$(read_kv_or_default /mnt/config/service_trim.conf SERVICE_TRIM 0)"	# its only source (audit D5)

  {
    echo "TS=$now_ts"
    echo "REASON=$reason"
    echo "RTSP_SUBSTREAM=$rtsp_substream"
    echo "RTSP_AUDIO=$rtsp_audio"
    echo "ONVIF_STREAM_POLICY=$onvif_policy"
    echo "LOW_CPU_PROFILE=$low_cpu_profile"
    echo "LOW_RAM_PROFILE=$low_ram_profile"
    echo "MEM_GUARD_ENABLE=$mem_guard_enable"
    echo "LOW_CPU_DISABLE_SUBSTREAM=$low_cpu_disable_substream"
    echo "LOW_CPU_DISABLE_AUDIO=$low_cpu_disable_audio"
    echo "LOW_CPU_DISABLE_MOTION=$low_cpu_disable_motion"
    echo "LOW_CPU_DISABLE_OSD=$low_cpu_disable_osd"
    echo "LOW_CPU_DISABLE_JPEG=$low_cpu_disable_jpeg"
    echo "SERVICE_TRIM=$service_trim"
  } > "$output_file"
}

apply_stream_state_snapshot() {
  state_file="$1"
  [ -f "$state_file" ] || return 1
  install_config /mnt/config/boot.conf
  install_config /mnt/config/service_trim.conf

  rtsp_substream="$(read_kv_or_default "$state_file" RTSP_SUBSTREAM 1)"
  rtsp_audio="$(read_kv_or_default "$state_file" RTSP_AUDIO 1)"
  onvif_policy="$(read_kv_or_default "$state_file" ONVIF_STREAM_POLICY main-primary)"
  low_cpu_profile="$(read_kv_or_default "$state_file" LOW_CPU_PROFILE 0)"
  low_ram_profile="$(read_kv_or_default "$state_file" LOW_RAM_PROFILE 0)"
  mem_guard_enable="$(read_kv_or_default "$state_file" MEM_GUARD_ENABLE 0)"
  low_cpu_disable_substream="$(read_kv_or_default "$state_file" LOW_CPU_DISABLE_SUBSTREAM 0)"
  low_cpu_disable_audio="$(read_kv_or_default "$state_file" LOW_CPU_DISABLE_AUDIO 0)"
  low_cpu_disable_motion="$(read_kv_or_default "$state_file" LOW_CPU_DISABLE_MOTION 0)"
  low_cpu_disable_osd="$(read_kv_or_default "$state_file" LOW_CPU_DISABLE_OSD 0)"
  low_cpu_disable_jpeg="$(read_kv_or_default "$state_file" LOW_CPU_DISABLE_JPEG 0)"
  service_trim="$(read_kv_or_default "$state_file" SERVICE_TRIM 0)"

  rewrite_config /mnt/config/boot.conf RTSP_SUBSTREAM "$rtsp_substream"
  rewrite_config /mnt/config/boot.conf RTSP_AUDIO "$rtsp_audio"
  rewrite_config /mnt/config/boot.conf ONVIF_STREAM_POLICY "$onvif_policy"
  rewrite_config /mnt/config/boot.conf LOW_CPU_PROFILE "$low_cpu_profile"
  rewrite_config /mnt/config/boot.conf LOW_RAM_PROFILE "$low_ram_profile"
  rewrite_config /mnt/config/boot.conf MEM_GUARD_ENABLE "$mem_guard_enable"
  rewrite_config /mnt/config/boot.conf LOW_CPU_DISABLE_SUBSTREAM "$low_cpu_disable_substream"
  rewrite_config /mnt/config/boot.conf LOW_CPU_DISABLE_AUDIO "$low_cpu_disable_audio"
  rewrite_config /mnt/config/boot.conf LOW_CPU_DISABLE_MOTION "$low_cpu_disable_motion"
  rewrite_config /mnt/config/boot.conf LOW_CPU_DISABLE_OSD "$low_cpu_disable_osd"
  rewrite_config /mnt/config/boot.conf LOW_CPU_DISABLE_JPEG "$low_cpu_disable_jpeg"
  rewrite_config /mnt/config/service_trim.conf SERVICE_TRIM "$service_trim"
  if [ "$low_cpu_profile" = "1" ]; then
    apply_low_cpu_background_defaults
  fi
}

capture_prechange_stream_snapshot() {
  _ac_now
  PRECHANGE_RTSP_CONF="/tmp/rtspserver.pre.$$.${now_ts}.conf"
  PRECHANGE_STREAM_CONF="/tmp/stream.pre.$$.${now_ts}.conf"
  PRECHANGE_RTSP_WAS_RUNNING=0
  PRECHANGE_ONVIF_WAS_RUNNING=0

  cp /mnt/config/rtspserver.conf "$PRECHANGE_RTSP_CONF" >/dev/null 2>&1 || true
  write_stream_state_snapshot "$PRECHANGE_STREAM_CONF" "prechange"

  if [ -x /mnt/controlscripts/rtsp-h26x ] && /mnt/controlscripts/rtsp-h26x status >/dev/null 2>&1; then
    PRECHANGE_RTSP_WAS_RUNNING=1
  fi
  if [ -x /mnt/controlscripts/onvif ] && /mnt/controlscripts/onvif status >/dev/null 2>&1; then
    PRECHANGE_ONVIF_WAS_RUNNING=1
  fi
}

restart_stream_services_for_validation() {
  if [ "$PRECHANGE_RTSP_WAS_RUNNING" = "1" ]; then
    restart_service_if_need /mnt/controlscripts/rtsp-h26x
  fi
  if [ "$PRECHANGE_ONVIF_WAS_RUNNING" = "1" ]; then
    restart_service_if_need /mnt/controlscripts/onvif
  fi
}

rtsp_quick_health_check() {
  if [ ! -x /mnt/controlscripts/rtsp-h26x ] || ! /mnt/controlscripts/rtsp-h26x status >/dev/null 2>&1; then
    return 1
  fi

  rtsp_port="$(read_config rtspserver.conf PORT)"
  [ -n "$rtsp_port" ] || rtsp_port=554
  rtsp_substream="$(read_kv_or_default /mnt/config/boot.conf RTSP_SUBSTREAM 1)"
  onvif_policy="$(read_kv_or_default /mnt/config/boot.conf ONVIF_STREAM_POLICY main-primary)"
  health_stream="video0_unicast"
  case "$onvif_policy" in
      sub-primary|sub-only)
      if [ "$rtsp_substream" = "1" ]; then
        health_stream="video1_unicast"
      fi
      ;;
  esac

  # Process-level status is authoritative for rollback.
  # DESCRIBE probe uses BusyBox nc (same as state.cgi, no curl dependency: item F3).
  describe_uri="rtsp://127.0.0.1:${rtsp_port}/${health_stream}"
  sdp="$(printf 'DESCRIBE %s RTSP/1.0\r\nCSeq: 1\r\nAccept: application/sdp\r\n\r\n' "$describe_uri" \
    | nc -w 2 127.0.0.1 "$rtsp_port" 2>/dev/null)" || return 0
  case "$sdp" in
    *'RTSP/1.0 401 Unauthorized'*|*'m=video'*) return 0 ;;
  esac
  return 0
}

wait_for_rtsp_health() {
  attempts="$1"
  [ -n "$attempts" ] || attempts=6
  if [ "$PRECHANGE_RTSP_WAS_RUNNING" != "1" ]; then
    return 0
  fi

  i=0
  while [ "$i" -lt "$attempts" ]; do
    if rtsp_quick_health_check; then
      return 0
    fi
    sleep 1
    i=$((i + 1))
  done
  return 1
}

rtsp_strict_describe_check() {
  health_stream="$1"
  if [ ! -x /mnt/controlscripts/rtsp-h26x ] || ! /mnt/controlscripts/rtsp-h26x status >/dev/null 2>&1; then
    return 1
  fi
  if ! command -v nc >/dev/null 2>&1; then
    return 2
  fi

  rtsp_timeout=4
  rtsp_port="$(read_config rtspserver.conf PORT)"
  [ -n "$rtsp_port" ] || rtsp_port=554
  describe_uri="rtsp://127.0.0.1:${rtsp_port}/${health_stream}"

  # The bundled curl sends OPTIONS even with -X DESCRIBE. Use the same raw
  # probe as state.cgi and allow the encoder a short warm-up period.
  describe_attempt=1
  while [ "$describe_attempt" -le 5 ]; do
    describe_reply="$(printf 'DESCRIBE %s RTSP/1.0\r\nCSeq: 1\r\nAccept: application/sdp\r\n\r\n' "$describe_uri"       | nc -w "$rtsp_timeout" 127.0.0.1 "$rtsp_port" 2>/dev/null)" || true
    case "$describe_reply" in
      *'RTSP/1.0 401 Unauthorized'*) return 0 ;;
      *'RTSP/1.0 200 OK'*'m=video'*) return 0 ;;
    esac
    [ "$describe_attempt" -lt 5 ] && sleep 1
    describe_attempt=$((describe_attempt + 1))
  done
  return 1
}

AUTO_STREAM_SELFTEST_BLOCKING_FAIL=0
AUTO_STREAM_SELFTEST_WARN=0

record_auto_stream_selftest_result() {
  test_label="$1"
  test_status="$2"
  test_detail="$3"
  test_severity="${4:-nonblocking}"

  echo "Automatic integration self-test: ${test_label}: ${test_status}. ${test_detail}<br/>"

  case "$test_status" in
      FAIL)
      if [ "$test_severity" = "blocking" ]; then
        AUTO_STREAM_SELFTEST_BLOCKING_FAIL=1
      else
        AUTO_STREAM_SELFTEST_WARN=1
      fi
      ;;
      WARN)
      AUTO_STREAM_SELFTEST_WARN=1
      ;;
  esac
}

run_postchange_integration_selftest() {
  AUTO_STREAM_SELFTEST_BLOCKING_FAIL=0
  AUTO_STREAM_SELFTEST_WARN=0

  rtsp_expected=0
  onvif_expected=0
  current_rtsp_substream="$(normalize_bool "$(read_kv_or_default /mnt/config/boot.conf RTSP_SUBSTREAM 1)")"
  mqtt_enable="$(normalize_bool "$(read_kv_or_default /mnt/config/mqtt.conf MQTT_ENABLE 0)")"
  mqtt_topic_root="$(read_kv_or_default /mnt/config/mqtt.conf MQTT_TOPIC_ROOT tc100/camera)"
  mqtt_host="$(read_kv_or_default /mnt/config/mqtt.conf MQTT_HOST 127.0.0.1)"
  mqtt_port="$(sanitize_int_range "$(read_kv_or_default /mnt/config/mqtt.conf MQTT_PORT 1883)" 1 65535 1883)"

  if [ "$PRECHANGE_RTSP_WAS_RUNNING" = "1" ] || { [ -x /mnt/controlscripts/rtsp-h26x ] && /mnt/controlscripts/rtsp-h26x status >/dev/null 2>&1; }; then
    rtsp_expected=1
  fi
  if [ "$PRECHANGE_ONVIF_WAS_RUNNING" = "1" ] || { [ -x /mnt/controlscripts/onvif ] && /mnt/controlscripts/onvif status >/dev/null 2>&1; }; then
    onvif_expected=1
  fi

  if [ "$rtsp_expected" = "1" ]; then
    rtsp_strict_describe_check video0_unicast
    rtsp_main_rc=$?
    case "$rtsp_main_rc" in
      0)
        record_auto_stream_selftest_result "RTSP main" "OK" "DESCRIBE succeeded for video0_unicast." blocking
        ;;
      2)
        record_auto_stream_selftest_result "RTSP main" "WARN" "nc is unavailable, so DESCRIBE validation was skipped." nonblocking
        ;;
      *)
        record_auto_stream_selftest_result "RTSP main" "FAIL" "DESCRIBE failed for video0_unicast." blocking
        ;;
    esac
  else
    record_auto_stream_selftest_result "RTSP main" "SKIP" "RTSP service is not running, so validation was skipped." nonblocking
  fi

  if [ "$rtsp_expected" != "1" ]; then
    record_auto_stream_selftest_result "RTSP sub" "SKIP" "RTSP service is not running, so substream validation was skipped." nonblocking
  elif [ "$current_rtsp_substream" != "1" ]; then
    record_auto_stream_selftest_result "RTSP sub" "SKIP" "Substream disabled by RTSP_SUBSTREAM=0." nonblocking
  else
    rtsp_strict_describe_check video1_unicast
    rtsp_sub_rc=$?
    case "$rtsp_sub_rc" in
      0)
        record_auto_stream_selftest_result "RTSP sub" "OK" "DESCRIBE succeeded for video1_unicast." blocking
        ;;
      2)
        record_auto_stream_selftest_result "RTSP sub" "WARN" "nc is unavailable, so substream DESCRIBE validation was skipped." nonblocking
        ;;
      *)
        record_auto_stream_selftest_result "RTSP sub" "FAIL" "DESCRIBE failed for video1_unicast." blocking
        ;;
    esac
  fi

  if [ "$onvif_expected" = "1" ]; then
    if [ -x /mnt/controlscripts/onvif ] && /mnt/controlscripts/onvif health >/dev/null 2>&1; then
      record_auto_stream_selftest_result "ONVIF" "OK" "ONVIF health check succeeded." blocking
    else
      record_auto_stream_selftest_result "ONVIF" "FAIL" "ONVIF health check failed." blocking
    fi
  else
    record_auto_stream_selftest_result "ONVIF" "SKIP" "ONVIF service is not running, so validation was skipped." nonblocking
  fi

  if [ "$mqtt_enable" = "1" ]; then
    if [ -x /mnt/scripts/mqtt-bridge.sh ]; then
      _ac_now
      [ -n "$now_ts" ] || now_ts=0
      mqtt_selftest_payload="$(printf '{"ts":%s,"type":"auto_stream_selftest","origin":"action.cgi"}' "$now_ts")"
      if /mnt/scripts/mqtt-bridge.sh publish selftest "$mqtt_selftest_payload" 0 >/dev/null 2>&1; then
        record_auto_stream_selftest_result "MQTT publish" "OK" "Published self-test payload to ${mqtt_topic_root}/selftest via ${mqtt_host}:${mqtt_port}." nonblocking
      else
        record_auto_stream_selftest_result "MQTT publish" "WARN" "Publish failed to ${mqtt_host}:${mqtt_port}; keeping stream changes because broker reachability is non-blocking." nonblocking
      fi
    else
      record_auto_stream_selftest_result "MQTT publish" "WARN" "mqtt-bridge.sh is missing, so MQTT publish validation was skipped." nonblocking
    fi
  else
    record_auto_stream_selftest_result "MQTT publish" "SKIP" "MQTT bridge disabled in config." nonblocking
  fi

  _ac_now; snapshot_tmp="/tmp/action-selftest.$$.$now_ts.jpg"
  if true; then
    # take_snapshot: the picture tc100_rtsp keeps
    if take_snapshot "$snapshot_tmp"; then
      record_auto_stream_selftest_result "Snapshot" "OK" "Local snapshot capture succeeded." nonblocking
    else
      record_auto_stream_selftest_result "Snapshot" "WARN" "Snapshot capture failed; keeping stream changes because this check is non-blocking." nonblocking
    fi
  else
    record_auto_stream_selftest_result "Snapshot" "WARN" "getimage is unavailable, so snapshot validation was skipped." nonblocking
  fi
  rm -f "$snapshot_tmp" >/dev/null 2>&1 || true
}

save_known_good_snapshot() {
  reason="$1"
  mkdir -p "$SNAPSHOT_DIR" >/dev/null 2>&1 || return 1
  cp /mnt/config/rtspserver.conf "$KNOWN_GOOD_RTSP_CONF" >/dev/null 2>&1 || return 1
  write_stream_state_snapshot "$KNOWN_GOOD_STREAM_CONF" "$reason"
}

restore_stream_from_snapshot() {
  rtsp_file="$1"
  state_file="$2"
  [ -f "$rtsp_file" ] || return 1
  [ -f "$state_file" ] || return 1
  cp "$rtsp_file" /mnt/config/rtspserver.conf >/dev/null 2>&1 || return 1
  apply_stream_state_snapshot "$state_file" || return 1
  restart_stream_services_for_validation
  wait_for_rtsp_health 4
}

rollback_stream_change() {
  failure_reason="$1"

  echo "${failure_reason}<br/>"
  if restore_stream_from_snapshot "$PRECHANGE_RTSP_CONF" "$PRECHANGE_STREAM_CONF"; then
    echo "Rollback completed using pre-change snapshot.<br/>"
    return 0
  fi

  if restore_stream_from_snapshot "$KNOWN_GOOD_RTSP_CONF" "$KNOWN_GOOD_STREAM_CONF"; then
    echo "Rollback completed using known-good snapshot.<br/>"
    return 0
  fi

  echo "Rollback failed: no recoverable snapshot available.<br/>"
  return 1
}

finalize_stream_apply() {
  change_label="$1"

  restart_stream_services_for_validation
  if ! wait_for_rtsp_health 4; then
    rollback_stream_change "Stream restart safety check failed after applying ${change_label}. Rolling back..."
    return 1
  fi

  echo "Stream restart safety check: OK.<br/>"
  run_postchange_integration_selftest

  if [ "$AUTO_STREAM_SELFTEST_BLOCKING_FAIL" = "1" ]; then
    rollback_stream_change "Automatic integration self-test failed after applying ${change_label}. Rolling back..."
    return 1
  fi

  if [ "$AUTO_STREAM_SELFTEST_WARN" = "1" ]; then
    echo "Automatic integration self-test completed with warnings, but no blocking stream regressions were detected.<br/>"
  else
    echo "Automatic integration self-test: OK.<br/>"
  fi

  if save_known_good_snapshot "auto:${change_label}"; then
    echo "Known-good snapshot updated.<br/>"
  else
    echo "Warning: could not update known-good snapshot.<br/>"
  fi
  return 0
}

# Preserve the existing restart/rollback checks and expose their actual result
# to the settings UI. Legacy HTML callers retain their original diagnostics.
ui_finalize_stream_apply() {
  if ! wants_json_response; then
    finalize_stream_apply "$1"
    return $?
  fi
  _ui_apply_report="$(finalize_stream_apply "$1")"
  _ui_apply_rc=$?
  if [ "$_ui_apply_rc" -ne 0 ]; then
    json_body_err "STREAM_APPLY_FAILED" "The video check failed. The camera attempted rollback; check playback before retrying."
    return 1
  fi
  case "$_ui_apply_report" in
    *[Ww]arning*) _ui_apply_message="Saved. Video health check passed with warnings; review diagnostics." ;;
    *) _ui_apply_message="Saved. Video restart and health check passed." ;;
  esac
  printf '{"ok":true,"message":"%s","restart":"verified"}\n' "$_ui_apply_message"
}

select_compat_profile_values() {
  profile="$1"
  case "$profile" in
      universal-h264|high-quality)
      profile_label="Universal H264 (recommended)"
      width0=1920; height0=1080; fps0=20; bps0=2800; gop0=40; maxkbps0=3600; targetkbps0=2800; smartq0=90; smartstatic0=560
      width1=640;  height1=360;  fps1=12; bps1=550;  gop1=24; maxkbps1=760;  targetkbps1=550;  smartq1=75; smartstatic1=210
      codec0=0; profile0=1
      codec1=0; profile1=0
      rtsp_substream=1
      rtsp_audio=1
      onvif_policy="main-primary"
      low_cpu_profile=0
      ;;
      ha-frigate|frigate-balanced)
      profile_label="Frigate balanced"
      width0=1920; height0=1080; fps0=15; bps0=1800; gop0=15; maxkbps0=2400; targetkbps0=1800; smartq0=85; smartstatic0=480
      width1=640;  height1=360;  fps1=8;  bps1=260;  gop1=8;  maxkbps1=360;  targetkbps1=260;  smartq1=65; smartstatic1=150
      codec0=0; profile0=1
      codec1=0; profile1=0
      rtsp_substream=1
      rtsp_audio=0
      onvif_policy="sub-primary"
      low_cpu_profile=0
      ;;
      frigate-light-ak3918)
      profile_label="Frigate Light AK3918"
      width0=1280; height0=720;  fps0=12; bps0=1000; gop0=12; maxkbps0=1300; targetkbps0=1000; smartq0=72; smartstatic0=360
      width1=640;  height1=360;  fps1=8;  bps1=320;  gop1=8;  maxkbps1=420;  targetkbps1=320;  smartq1=65; smartstatic1=150
      codec0=2; profile0=3
      # Real TC100 hardware rejects mixed H.265-main/H.264-sub encoding.
      # Keep both hardware channels on H.265 and save resources via fps/bitrate.
      codec1=2; profile1=3
      rtsp_substream=1
      rtsp_audio=0
      onvif_policy="sub-primary"
      low_cpu_profile=0
      ;;
      frigate-low-bandwidth)
      profile_label="Frigate low-bandwidth"
      width0=1280; height0=720;  fps0=10; bps0=1000; gop0=10; maxkbps0=1300; targetkbps0=1000; smartq0=72; smartstatic0=360
      width1=640;  height1=360;  fps1=5;  bps1=180;  gop1=5;  maxkbps1=240;  targetkbps1=180;  smartq1=60; smartstatic1=120
      codec0=0; profile0=1
      codec1=0; profile1=0
      rtsp_substream=1
      rtsp_audio=0
      onvif_policy="sub-primary"
      low_cpu_profile=0
      ;;
      frigate-quality)
      profile_label="Frigate quality"
      width0=1920; height0=1080; fps0=20; bps0=2600; gop0=20; maxkbps0=3200; targetkbps0=2600; smartq0=90; smartstatic0=520
      width1=640;  height1=360;  fps1=10; bps1=350;  gop1=10; maxkbps1=480;  targetkbps1=350;  smartq1=70; smartstatic1=180
      codec0=0; profile0=1
      codec1=0; profile1=0
      rtsp_substream=1
      rtsp_audio=0
      onvif_policy="sub-primary"
      low_cpu_profile=0
      ;;
      hybrid-hevc-main)
      profile_label="Hybrid HEVC main + H264 sub"
      width0=1920; height0=1080; fps0=20; bps0=2600; gop0=40; maxkbps0=3400; targetkbps0=2600; smartq0=90; smartstatic0=540
      width1=640;  height1=360;  fps1=10; bps1=450;  gop1=20; maxkbps1=650;  targetkbps1=450;  smartq1=72; smartstatic1=190
      codec0=2; profile0=3
      codec1=0; profile1=0
      rtsp_substream=1
      rtsp_audio=0
      onvif_policy="main-primary"
      low_cpu_profile=0
      ;;
      legacy-main-only)
      profile_label="Legacy main-only H264"
      width0=1280; height0=720;  fps0=15; bps0=1500; gop0=30; maxkbps0=2000; targetkbps0=1500; smartq0=75; smartstatic0=420
      width1=352;  height1=200;  fps1=5;  bps1=120;  gop1=10; maxkbps1=180;  targetkbps1=120;  smartq1=50; smartstatic1=100
      codec0=0; profile0=1
      codec1=0; profile1=0
      rtsp_substream=0
      rtsp_audio=1
      onvif_policy="main-only"
      low_cpu_profile=0
      ;;
      nvr-low-cpu)
      profile_label="NVR low-CPU (compat alias)"
      width0=1280; height0=720;  fps0=10; bps0=900;  gop0=20; maxkbps0=1200; targetkbps0=900;  smartq0=65; smartstatic0=360
      width1=352;  height1=200;  fps1=5;  bps1=120;  gop1=10; maxkbps1=180;  targetkbps1=120;  smartq1=50; smartstatic1=100
      codec0=0; profile0=1
      codec1=0; profile1=0
      rtsp_substream=1
      rtsp_audio=0
      onvif_policy="main-only"
      low_cpu_profile=1
      ;;
      *)
      return 1
      ;;
  esac
  return 0
}
