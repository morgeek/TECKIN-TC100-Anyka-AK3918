#!/bin/sh

. /mnt/www/cgi-bin/func.cgi
. /mnt/scripts/common_functions.sh
. /mnt/scripts/event-logger.sh

# Any POST may update values returned by state.cgi; drop the short-lived RAM
# snapshots before the next readback request.
if [ "${REQUEST_METHOD:-GET}" = POST ]; then
  rm -f /tmp/state-response-*.cache >/dev/null 2>&1 || true
  rm -f /tmp/action-response-*.cache >/dev/null 2>&1 || true
fi

export LD_LIBRARY_PATH='/mnt/lib/:/lib/:/usr/lib/'

# Must stay in sync with WIFI_CONFIG in autorun.sh — that is the file passed to
# `wpa_supplicant -c`, so anything written elsewhere is ignored at boot and by
# `wpa_cli reconfigure`.
WIFI_CONFIG_PATH="/mnt/wpa_supplicant.conf"

# Rate limit: commands that change something (POST). The pages poll read commands (sd_card_info, wifi_get_ssid,
# local_rec_status...) with GET; counting them made the settings and dashboard pages hit 429.
case "${REQUEST_METHOD:-GET}:$F_cmd" in
  *:reboot|*:shutdown|*:factory_reset) rate_limit_check 3 300 ;;
  POST:*) rate_limit_check 20 60 ;;
esac

# Only these commands answer a GET (the pages poll them; docs/api.md shows them with a plain curl). Every other command
# changes something and needs a POST with the CSRF token: a GET ?cmd=reboot from an image tag on another site, with
# the browser's saved login, used to pass (review 2026-11-11, C3). No REQUEST_METHOD = not a web request (scripts,
# tests): unchanged.
ACTION_GET_READS="backup_info events_info fleet_info get_ptt_status get_ptt_vol ha_discovery_info hw_state local_rec_status md_zones_info mem_budget motion_heatmap nvr_latency presence_info rtsp_server_info schedules_info sd_card_info security_status showlog timelapse_info wifi_country_info wifi_get_ssid wifi_networks_info wifi_rescue_info wifi_scan wireguard_info"
case "${REQUEST_METHOD:-}" in
  GET|HEAD)
    case " $ACTION_GET_READS " in
      *" ${F_cmd:-?} "*) ;;
      *)
        printf 'Status: 405 Method Not Allowed\nAllow: POST\nContent-Type: application/json\nCache-Control: no-store\n\n'
        printf '{"ok":false,"error":"POST required","code":"invalid_method"}\n'
        exit 0 ;;
    esac ;;
esac

# CSRF: enforce the per-boot token on state-changing (POST) requests, matching
# scripts.cgi / configeditor.cgi / config_exchange.cgi. Safe methods (GET/HEAD)
# pass through untouched, so read-style action.cgi calls still work. state.cgi
# guarantees the token is delivered to the client, so this cannot lock the UI
# out. Must run BEFORE any header output.
csrf_guard

# Set content type based on requested format
if wants_json_response; then
  echo "Content-type: application/json"
else
  echo "Content-type: text/html"
fi
echo "Pragma: no-cache"
echo "Cache-Control: max-age=0, no-store, no-cache"
echo ""

# Debounce expensive service restarts to avoid restart storms when multiple
# settings are applied in quick succession from the web UI.
schedule_service_restart() {
  service_script="$1"
  delay_seconds="${2:-2}"
  lock_dir="/tmp/$(basename "$service_script").restart.pending"

  if [ ! -x "$service_script" ]; then
    return 0
  fi
  if ! mkdir "$lock_dir" 2>/dev/null; then
    # Clear stale lock if older than 3× the expected delay (restart hung or crashed).
    _lock_stale_threshold=$(( delay_seconds * 3 ))
    if [ -n "$(find "$lock_dir" -maxdepth 0 -mmin +"$(( _lock_stale_threshold / 60 + 1 ))" 2>/dev/null)" ]; then
      rmdir "$lock_dir" 2>/dev/null || true
      mkdir "$lock_dir" 2>/dev/null || return 0
    else
      return 0
    fi
  fi

  (
    sleep "$delay_seconds"
    rmdir "$lock_dir" >/dev/null 2>&1 || true
    restart_service_if_need "$service_script"
  ) >/dev/null 2>&1 &
}

schedule_rtsp_restart() {
  schedule_service_restart /mnt/controlscripts/rtsp-h26x 2
}

normalize_bool() {
  case "$1" in
    1|true|on|yes|enabled)
      echo 1
      ;;
    *)
      echo 0
      ;;
  esac
}

# sound_threshold_db VALUE FALLBACK -> integer dBFS in -90..0
sound_threshold_db() {
  case "$1" in
    -[0-9]|-[0-9][0-9]|0) _std="$1" ;;
    *) _std="$2" ;;
  esac
  [ "$_std" -lt -90 ] && _std=-90
  echo "$_std"
}

# apply_sound_detection ENABLE THRESHOLD_DB [INTERVAL] — persist and (re)start the
# daemon. No RTSP restart: tc100_rtsp reads sound_detection.conf while it runs
# (the level meter follows ENABLE within 2 s).
apply_sound_detection() {
  install_config /mnt/config/sound_detection.conf
  rewrite_config /mnt/config/sound_detection.conf ENABLE "$1"
  rewrite_config /mnt/config/sound_detection.conf THRESHOLD_DB "$2"
  [ -n "$3" ] && rewrite_config /mnt/config/sound_detection.conf INTERVAL "$3"
  if [ "$1" = "1" ]; then
    /mnt/controlscripts/sound-detection start >/dev/null 2>&1
  else
    /mnt/controlscripts/sound-detection stop >/dev/null 2>&1
  fi
  return 0
}

sanitize_int_range() {
  value="$1"
  min="$2"
  max="$3"
  fallback="$4"

  case "$value" in
    ''|*[!0-9]*|??????????*)	# 10 digits or more: the shell's numeric test fails, the value would come out as is
      value="$fallback"
      ;;
  esac
  # 08 or 0012: a leading zero reads as octal in $(( )) further on
  while [ "${#value}" -gt 1 ] && [ "${value#0}" != "$value" ]; do value="${value#0}"; done

  if [ "$value" -lt "$min" ]; then
    value="$min"
  fi
  if [ "$value" -gt "$max" ]; then
    value="$max"
  fi
  echo "$value"
}

# Fork-free epoch — sets now_ts via /proc/stat btime + /proc/uptime.
# btime is cached after first call.
_AC_BTIME=0
_ac_now() {
  if [ "$_AC_BTIME" -le 0 ]; then
    while read -r _k _v _; do
      [ "$_k" = "btime" ] && _AC_BTIME="$_v" && break
    done < /proc/stat
  fi
  read -r _ac_up _ < /proc/uptime
  now_ts=$((_AC_BTIME + ${_ac_up%.*}))
  [ "$now_ts" -gt 0 ] || now_ts=0
}

read_kv_or_default() {
  file_path="$1"
  key="$2"
  default_value="$3"
  value="$(awk -F= -v k="$key" '$1 == k { print substr($0, index($0, "=") + 1); found=1; exit } END { if (!found) exit 1 }' "$file_path" 2>/dev/null)"
  if [ $? -eq 0 ]; then
    echo "$value"
  else
    echo "$default_value"
  fi
}

# sourced_value_ok VALUE: 0 when VALUE can be written as KEY=VALUE (unquoted, the rewrite_config format) into a file
# that a script later sources (mqtt.conf, telegram.conf). A space, a quote or $ ` \ ; & | < > ( ) would break the
# file or run as a command when sourced, so those are refused rather than written.
sourced_value_ok() {
  case "$1" in
    *[[:space:]]*|*\'*|*\"*|*\$*|*\`*|*\\*|*\;*|*\&*|*\|*|*\<*|*\>*|*\(*|*\)*) return 1 ;;
  esac
  return 0
}

# refuse_unsafe_value LABEL VALUE: answers an error and exits when VALUE fails sourced_value_ok
refuse_unsafe_value() {
  sourced_value_ok "$2" && return 0
  _ruv_msg="$1: spaces, quotes and the characters \$ \` \\ ; & | < > ( ) are not allowed."
  if wants_json_response; then json_body_err "INVALID_VALUE" "$_ruv_msg"; else echo "<p>Error: $_ruv_msg</p>"; fi
  exit 0
}

# csrf_check — called AFTER response headers have already been emitted (inside cmd handlers).
# Validates the X-CSRF-Token header against the per-boot token.
# Outputs an error body and exits on mismatch; silently passes on early boot.
csrf_check() {
  _csrf_stored=""
  if [ -r /tmp/csrf_token ]; then
    IFS= read -r _csrf_stored < /tmp/csrf_token
    case "$_csrf_stored" in *[!0-9a-fA-F]*) _csrf_stored="$(printf '%s' "$_csrf_stored" | tr -cd '0-9a-fA-F')" ;; esac
  fi
  [ -z "$_csrf_stored" ] && return 0  # no token yet, skip enforcement
  _csrf_header="${HTTP_X_CSRF_TOKEN:-}"
  case "$_csrf_header" in *[!0-9a-fA-F]*) _csrf_header="$(printf '%s' "$_csrf_header" | tr -cd '0-9a-fA-F')" ;; esac
  if [ "$_csrf_header" != "$_csrf_stored" ]; then
    # Headers already sent — output body only (HTTP status will be 200 but action won't run)
    if wants_json_response; then
      printf '{"ok":false,"error":"CSRF token missing or invalid. Reload the page.","code":"permission_denied"}\n'
    else
      echo "<p>Error: CSRF token missing or invalid. Please reload the page.</p>"
    fi
    exit 0
  fi
}

audit_log() {
  # only what a command name can hold: the log is shown by showlog, and a newline would forge lines
  case "$1" in
    *[!A-Za-z0-9_.-]*) _al_cmd="$(printf '%s' "$1" | tr -cd 'A-Za-z0-9_.-' | cut -c1-48)" ;;
    *) _al_cmd="$1"; [ "${#_al_cmd}" -gt 48 ] && _al_cmd="$(printf '%s' "$_al_cmd" | cut -c1-48)" ;;
  esac
  _al_dir="/tmp/log"
  _al_file="$_al_dir/audit.log"
  _al_max_bytes=65536
  [ -d "$_al_dir" ] || mkdir -p "$_al_dir" 2>/dev/null || return 0
  # Rotate if too large
  if [ -f "$_al_file" ]; then
    _al_sz="$(wc -c < "$_al_file" 2>/dev/null)"; case "$_al_sz" in ''|*[!0-9]*) _al_sz=0 ;; esac
    if [ "$_al_sz" -gt "$_al_max_bytes" ]; then
      tail -n 100 "$_al_file" > "${_al_file}.tmp" 2>/dev/null && mv "${_al_file}.tmp" "$_al_file" 2>/dev/null || true
    fi
  fi
  _al_btime=0
  if [ -f /proc/stat ]; then
    while read -r _k _v _; do [ "$_k" = "btime" ] && _al_btime="$_v" && break; done < /proc/stat
  fi
  _al_up=0
  if [ -f /proc/uptime ]; then
    read -r _al_up _ < /proc/uptime
  fi
  _al_ts=$((_al_btime + ${_al_up%.*}))
  _al_ip="${REMOTE_ADDR:-unknown}"
  printf '%s cmd=%s ip=%s\n' "$_al_ts" "$_al_cmd" "$_al_ip" >> "$_al_file" 2>/dev/null || true
}

if [ -n "$F_cmd" ]; then
  if [ -z "$F_val" ]; then
    F_val=100
  fi
  # read-only queries are not noted (W5, owner 2026-11-24): the Hardware page polls hw_state every 2 s and filled the
  # 64 KB log in about an hour, its 100-line rotation then erasing the real entries (reboot, password change, saves)
  case " $ACTION_GET_READS " in
    *" $F_cmd "*) ;;
    *) [ "${ACTION_AUDIT_SKIP:-0}" = 1 ] || audit_log "$F_cmd" ;;
  esac
  # Enforce CSRF for all state-changing commands. Read-only queries are whitelisted.
  case "$F_cmd" in
    showlog|wifi_networks_info|backup_info|get_ptt_vol|get_ptt_status|wifi_scan|wifi_get_ssid|wifi_rescue_info|wifi_country_info|local_rec_status|sd_card_info|md_zones_info|motion_heatmap|rtsp_server_info|events_info|hw_state|mem_budget|security_status|ha_discovery_info|presence_info|timelapse_info|schedules_info|wireguard_info|fleet_info) ;;
    *) csrf_check ;;
  esac
  # Polled read-only queries with no per-request arguments share a short-lived RAM
  # snapshot after the normal audit and CSRF checks above.
  _az_cacheable=0
  case "${REQUEST_METHOD:-GET}:$F_cmd:${ACTION_RESPONSE_CACHE_BYPASS:-0}" in
    GET:md_zones_info:0|GET:sd_card_info:0|GET:local_rec_status:0|GET:rtsp_server_info:0|GET:mem_budget:0|GET:presence_info:0|GET:ha_discovery_info:0|GET:wifi_country_info:0)
      _az_cacheable=1 ;;
  esac
  if [ "$_az_cacheable" = 1 ]; then
    _az_fmt=html; wants_json_response && _az_fmt=json
    _az_cache="/tmp/action-response-${F_cmd}.${_az_fmt}.cache"
    _az_now=0
    if [ -r /proc/stat ] && [ -r /proc/uptime ]; then
      _ac_now
      _az_now="$now_ts"
    fi
    if [ "$_az_now" -le 0 ] 2>/dev/null; then
      _az_now="$(date +%s 2>/dev/null)"
      case "$_az_now" in ''|*[!0-9]*) _az_now=0 ;; esac
    fi
    if [ -r "$_az_cache" ] && [ "$_az_now" -gt 0 ]; then
      _az_hit=0
      {
        IFS= read -r _az_header
        case "$_az_header" in
          ts=*)
            _az_ts="${_az_header#ts=}"
            case "$_az_ts" in ''|*[!0-9]*) _az_ts=0 ;; esac
            if [ "$_az_ts" -gt 0 ] && [ "$_az_ts" -le "$_az_now" ] && [ $((_az_now - _az_ts)) -le 2 ]; then
              _az_hit=1
              while IFS= read -r _az_line; do
                printf '%s\n' "$_az_line"
              done
              [ -n "$_az_line" ] && printf '%s' "$_az_line"
            fi ;;
        esac
      } < "$_az_cache"
      [ "$_az_hit" = 1 ] && exit 0
    fi
    _az_tmp="/tmp/action-response.$$.tmp"
    _az_body="/tmp/action-response-body.$$.tmp"
    _az_cache_tmp="${_az_cache}.tmp.$$"
    ACTION_RESPONSE_CACHE_BYPASS=1 ACTION_AUDIT_SKIP=1 sh /mnt/www/cgi-bin/action.cgi > "$_az_tmp" 2>/dev/null
    sed '1,/^$/d' "$_az_tmp" > "$_az_body"
    if [ -s "$_az_body" ] && grep -q '^Content-type:' "$_az_tmp"; then
      _az_now=0
      if [ -r /proc/stat ] && [ -r /proc/uptime ]; then
        _ac_now
        _az_now="$now_ts"
      fi
      if [ "$_az_now" -le 0 ] 2>/dev/null; then
        _az_now="$(date +%s 2>/dev/null)"
        case "$_az_now" in ''|*[!0-9]*) _az_now=0 ;; esac
      fi
      if [ "$_az_now" -gt 0 ] && {
        printf 'ts=%s\n' "$_az_now"
        cat "$_az_body"
      } > "$_az_cache_tmp"; then
        mv -f "$_az_cache_tmp" "$_az_cache" 2>/dev/null || true
      fi
    fi
    cat "$_az_body" 2>/dev/null
    rm -f "$_az_tmp" "$_az_body" "$_az_cache_tmp"
    exit 0
  fi
  # AU-18: a settings write that is refused (the file stayed locked by another writer for the 5 s wait of
  # scripts/cfg-lock.sh, or rwconf could not write) ends the request with an error, before anything restarts: the
  # same answer as conf_video / conf_audioin. rewrite_config calls it through CFG_REFUSED_HOOK; the rwconf writes of
  # action.d say "|| config_write_failed". What was written before the refusal stays written.
  config_write_failed() {
    if wants_json_response; then
      json_body_err "CONFIG_WRITE_FAILED" "Settings could not be written (busy or SD card error); nothing restarted, retry."
    else
      echo "Settings write failed (busy or SD card error); nothing restarted, retry.<br/>"
    fi
    exit 0
  }
  CFG_REFUSED_HOOK=config_write_failed
  # Each command lives in scripts/action.d/<group>.sh: only that file is
  # parsed (the whole list took ~0.3 s per request on the camera).
  case "$F_cmd" in
    showlog|clearlog)
      _action_group=logs ;;
    set_video_params|isp_pro|isp_tune|set_advanced_tuning|osd|image-flip|toggle-rtsp-nightvision-on|toggle-rtsp-nightvision-off|rtsp-log-on|rtsp-log-off|set_video_size)
      _action_group=video ;;
    rtsp_server_info|set_rtsp_server|set_stream_topology|set_onvif_stream_policy|set_rtsp_preset|set_rtsp_quality_profile|set_client_profile|save_known_good_profile|restore_known_good_profile|set_frigate_live)
      _action_group=stream ;;
    conf_audioin|audio_test|set_sound_detection|play_sound|get_ptt_vol|get_ptt_status|conf_ptt)
      _action_group=audio ;;
    set_local_recording|local_rec_status|sd_card_info|sd_card_mount|sd_card_check|sd_card_repair|sd_card_format|local_rec_eject|local_rec_resume)
      _action_group=storage ;;
    md_zones_info|motion_heatmap|motion_detection_on|motion_detection_off|conf_motiondetect)
      _action_group=detection ;;
    hw_state|front_led_on|front_led_off|red_led_on|red_led_off|ir_led_on|ir_led_off|ir_cut_on|ir_cut_off|auto_night_mode_start|auto_night_mode_stop|night-mode-on|night-mode-off|set_led_config)
      _action_group=hardware ;;
    mem_budget|reboot|shutdown|factory_reset|clear_mem|set_telnet|set_ftp|settz|set_http_password|set_all_password|service_trim_on|service_trim_off|set_performance_profile|set_reboot_schedule|set_telegram_config|set_syslog_config|save_preset|delete_preset|security_status|set_update_sig_policy|set_api_token)
      _action_group=system ;;
    set_network|conf_dns|conf_static_ip|wifi_scan|wifi_get_ssid|wifi_rescue_info|wifi_country_info|wifi_set_country|wifi_set_config|wifi_networks_info|wifi_network_add|wifi_network_first|wifi_network_up|wifi_network_del|nvr_latency)
      _action_group=network ;;
    refresh_ha_discovery|ha_discovery_info|set_mqtt_config|pair_home_assistant)
      _action_group=integrations ;;
    complete_setup_wizard|wizard_reset)
      _action_group=setup ;;
    events_info|set_notify_config|set_tamper_config|set_sound_options)
      _action_group=events ;;
    presence_info|presence_apply|presence_profiles_save)
      _action_group=presence ;;
    timelapse_info|set_timelapse_config)
      _action_group=timelapse ;;
    schedules_info|schedules_save)
      _action_group=schedules ;;
    wireguard_info|wireguard_save|wireguard_add_phone|wireguard_del_peer|wireguard_newkey)
      _action_group=wireguard ;;
    fleet_info|fleet_save|fleet_apply)
      _action_group=fleet ;;
    backup_info|backup_save|backup_run)
      _action_group=backup ;;
    *) _action_group= ;;
  esac
  if [ -n "$_action_group" ] && [ -f "/mnt/scripts/action.d/$_action_group.sh" ]; then
    case "$_action_group" in
      video|stream|integrations|setup) . /mnt/scripts/action-stream.sh ;;
      system) . /mnt/scripts/action-stream.sh; . /mnt/scripts/action-cron.sh ;;
    esac
    . "/mnt/scripts/action.d/$_action_group.sh"
  else
          if wants_json_response; then
            json_body_err "UNSUPPORTED_COMMAND" "Unsupported command '$F_cmd'"
          else
            echo "Unsupported command '$F_cmd'"
          fi
  fi
fi

if ! wants_json_response; then
  echo "<hr/>"
fi
