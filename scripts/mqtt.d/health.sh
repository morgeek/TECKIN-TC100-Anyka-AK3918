# shellcheck shell=sh
# MQTT diagnostic & health payload builders (lazy-loaded by scripts/mqtt-bridge.sh).

_mqtt_load telemetry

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
