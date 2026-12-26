# shellcheck shell=sh
# state.cgi handler: fullconfig (sourced by www/cgi-bin/state.cgi)

# This command returns ALL configurable values for the UI to populate its tabs.
# It avoids multiple requests and keeps everything in sync.
LOAD_CONF_FRIGATE_SKIP=1 load_conf_files /mnt/config/boot.conf /mnt/config/rtspserver.conf /mnt/config/mqtt.conf \
  /mnt/config/service_trim.conf /mnt/config/motion.conf /mnt/config/daynight.conf \
  /mnt/config/telnetd.conf /mnt/config/sound_detection.conf \
  /mnt/config/recording.conf /mnt/config/telegram.conf /mnt/config/frigate_live.conf /mnt/config/timelapse.conf
_iprofile="${C_INTEGRATION_PROFILE:-default}"
fullconfig_hostname="$(read_single_config /mnt/config/hostname.conf TC100-CAMERA)"
fullconfig_timezone="$(read_single_config /mnt/config/timezone.conf UTC+0)"
fullconfig_ntp="$(read_single_config /mnt/config/ntp_srv.conf pool.ntp.org)"

read_rtsp_stream_summary
detect_primary_ip

# Audio & boolean/int fields in shell (zero nested subshell forks)
cfg_int samplerate samplerate 8000
cfg_int audio_vol volume 8
cfg_int _fc_c2 2_codec 4
cfg_int _fc_c3 3_codec 4
cfg_int _fc_flip imageflip 0
cfg_int _fc_ln LUMA_NIGHT 40
cfg_int _fc_da daynightawb 100000
cfg_int _fc_ld LUMA_DAY 100
cfg_int _fc_na nightdayawb 50000
cfg_int _fc_oa osdalpha 128
cfg_int _fc_ofs 0_osdfontsize 24
cfg_int _fc_ofc osdfrontcolor 1
cfg_int _fc_obc osdbackcolor 0
cfg_int _fc_oec osdedgecolor 2
cfg_int _fc_ox 0_osdx 10
cfg_int _fc_oy 0_osdy 10
cfg_int _fc_mp MQTT_PORT 1883
cfg_int _fc_rpr rec_postrecord_sec 10
cfg_int _fc_rfd rec_file_duration_sec 60
cfg_int _fc_rmb rec_reserverd_disk_mb 1024
cfg_int _fc_rh REBOOT_SCHEDULE_HOUR 4
cfg_int _fc_rm REBOOT_SCHEDULE_MINUTE 0
cfg_int _fc_mgw MEM_GUARD_WARN_KB 6144
cfg_int _fc_mgc MEM_GUARD_CRITICAL_KB 3072
cfg_int _fc_mgi MEM_GUARD_INTERVAL_SECONDS 20
cfg_int _fc_mgwh MEM_GUARD_WARN_HITS 2
cfg_int _fc_mgch MEM_GUARD_CRITICAL_HITS 1
cfg_int _fc_mgcd MEM_GUARD_COOLDOWN_SECONDS 120
cfg_int _fc_tli TIMELAPSE_INTERVAL 10
cfg_int _fc_tld TIMELAPSE_KEEP_DAYS 7
cfg_int _fc_tp TELNET_PORT 23
cfg_int _fc_mds mdsens 50
cfg_int _fc_mfp MOTION_FILTER_GLOBAL_PCT 65
cfg_int _fc_mfm MOTION_FILTER_MIN_MS 500
cfg_int _fc_mfh MOTION_FILTER_IR_HOLD_S 5
cfg_int _fc_twp MOTION_TRIPWIRE_POS 50
cfg_int _fc_sp SYSLOG_PORT 514

for _fc_b in _fc_st:SERVICE_TRIM _fc_lm:LIGHTWEIGHT_MODE _fc_sh:SECURITY_HARDENING_MODE \
    _fc_rl:RTSPLOGENABLED osdenabled:osdenabled mqtt_enabled:MQTT_ENABLE mqtt_discovery:MQTT_HA_DISCOVERY_ENABLE:1 \
    _fc_rma:rec_motion_activated _fc_swd:SETUP_WIZARD_DONE _fc_rse:REBOOT_SCHEDULE_ENABLE \
    _fc_mge:MEM_GUARD_ENABLE _fc_sde:ENABLE _fc_mtl:motion_trigger_led _fc_mbs:motion_best_shot _fc_mf:MOTION_FILTER _fc_tw:MOTION_TRIPWIRE \
    telegram_enabled:TELEGRAM_ENABLE syslog_enabled:SYSLOG_ENABLE; do
  _fc_v="${_fc_b%%:*}"; _fc_rest="${_fc_b#*:}"; _fc_k="${_fc_rest%%:*}"
  _fc_def=0; [ "$_fc_k" != "$_fc_rest" ] && _fc_def="${_fc_rest#*:}"
  eval "_fc_raw=\"\${C_${_fc_k}:-\$_fc_def}\""
  case "$_fc_raw" in 1|true|on|yes|enabled) eval "$_fc_v=1" ;; *) eval "$_fc_v=0" ;; esac
done

case "${C_INTERVAL:-}" in
  '') _fc_sdi=2 ;;
  *[!0-9]*) _fc_sdi=5 ;;
  *) _fc_sdi="$C_INTERVAL" ;;
esac

_st_db="${C_THRESHOLD_DB:--24}"
case "$_st_db" in -[0-9]|-[0-9][0-9]|0) : ;; *) _st_db=-24 ;; esac

osdtext_json="$(json_escape "${C_osdtext:-}")"
[ -n "${C_apiToken:-}" ] && _fc_tg_set=true || _fc_tg_set=false

# Reboot epoch calculation (needed for uptime display)
read_reboot_epoch

# System info
if [ -r /proc/sys/kernel/hostname ]; then
  read -r health_hostname < /proc/sys/kernel/hostname
else
  health_hostname="$(hostname 2>/dev/null)"
fi

# Peripheral & Specialized status.
# LEDs are read from sysfs, NOT from boot.conf: the config records the last
# requested INTENT, while the LED can be changed by motion blink, an MQTT
# command or a controlscript without the config ever being rewritten. Worse,
# FRONT_LED/RED_LED were absent from boot.conf.dist, so get_cfg fell through
# to 0 and the dashboard reported "off" permanently while the LED was lit.
# mqtt-bridge.sh already reads sysfs — this makes the web UI agree with it
# and with `controlscripts/front-led status`. Any non-"1" brightness (the
# panel supports 0..255) is reported as off, matching led() in
# common_functions.sh.
front_led_state=0
if [ -r /sys/class/leds/blue_led/brightness ]; then
  read -r _led_raw < /sys/class/leds/blue_led/brightness 2>/dev/null
  [ "$_led_raw" = "1" ] && front_led_state=1
elif [ -r /sys/class/leds/blue/brightness ]; then
  read -r _led_raw < /sys/class/leds/blue/brightness 2>/dev/null
  [ "$_led_raw" = "1" ] && front_led_state=1
fi
red_led_state=0
if [ -r /sys/class/leds/red_led/brightness ]; then
  read -r _led_raw < /sys/class/leds/red_led/brightness 2>/dev/null
  [ "$_led_raw" = "1" ] && red_led_state=1
elif [ -r /sys/class/leds/red/brightness ]; then
  read -r _led_raw < /sys/class/leds/red/brightness 2>/dev/null
  [ "$_led_raw" = "1" ] && red_led_state=1
fi

# Feature blocks
printf '{"boot":{"perf_profile":"%s","service_trim":%s,"topology":"%s","lightweight_mode":%s,"security_hardening":%s},"video":{"rtsp_port":%s,"main_720":%s,"main":{"codec":%s,"profile":%s,"width":%s,"height":%s,"fps":%s,"bitrate":%s,"gop":%s,"format":"%s","minqp":%s,"maxqp":%s,"smartmode":%s,"smartgoplen":%s,"smartquality":%s,"smartstatic":%s,"maxkbps":%s,"targetkbps":%s,"vbr":%s,"smart":%s,"qp_skip":%s},"sub":{"codec":%s,"profile":%s,"width":%s,"height":%s,"fps":%s,"bitrate":%s,"gop":%s,"format":"%s","minqp":%s,"maxqp":%s,"smartmode":%s,"smartgoplen":%s,"smartquality":%s,"smartstatic":%s,"maxkbps":%s,"targetkbps":%s},"flip":%s,"rtsp_log":%s},"audio":{"samplerate":%s,"volume":%s,"codec_main":%s,"codec_sub":%s,"mic_sens":%s},"isp":{"daynight_lum":%s,"daynight_awb":%s,"nightday_lum":%s,"nightday_awb":%s},"osd":{"enabled":%s,"text":"%s","alpha":%s,"fontsize0":%s,"frontcolor":%s,"backcolor":%s,"edgecolor":%s,"x0":%s,"y0":%s},"mqtt":{"enabled":%s,"host":"%s","port":%s,"user":"%s","topic_root":"%s","discovery":%s,"discovery_prefix":"%s"},"recording":{"postrec":%s,"maxduration":%s,"reserved_mb":%s,"motion_activated":%s},"system":{"hostname":"%s","timezone":"%s","ntp_server":"%s","setup_wizard_done":%s,"gateway":"%s","reboot_schedule":{"enable":%s,"hour":%s,"min":%s,"dow":"%s"},"mem_guard":{"enable":%s,"warn_kb":%s,"crit_kb":%s,"interval":%s,"hits_warn":%s,"hits_crit":%s,"cooldown":%s}},"timelapse":{"interval":%s,"keep_days":%s},"services":{"telnet_port":%s,"sound_det_enable":%s,"sound_det_threshold":%s,"sound_det_interval":%s,"motion_sens":%s,"motion_led":%s,"motion_best_shot":%s,"motion_filter":%s,"motion_filter_global_pct":%s,"motion_filter_min_ms":%s,"motion_filter_ir_hold_s":%s,"motion_zone_1":"%s","motion_zone_2":"%s","motion_zone_3":"%s","motion_tripwire":%s,"motion_tripwire_axis":"%s","motion_tripwire_pos":%s},"telegram":{"enabled":%s,"token":"%s","token_set":%s,"chat_id":"%s"},"syslog":{"enabled":%s,"host":"%s","port":%s},"frigate":{"url":"%s","camera":"%s"},"peripherals":{"led_front":%s,"led_red":%s}}\n' \
  "$(get_perf_profile)" "$_fc_st" "$(json_escape "${C_STREAM_TOPOLOGY:-dual}")" "$_fc_lm" "$_fc_sh" \
  "$rtsp_port" "$main_720" \
  "$codec0" "$profile0" "$width0" "$height0" "$fps0" "$bps0" "$goplen0" "$brmode0" "$minqp0" "$maxqp0" "$smartmode0" "$smartgoplen0" "$smartquality0" "$smartstatic0" "$maxkbps0" "$targetkbps0" "$vbr0" "$smart0" "$qp_skip0" \
  "$codec1" "$profile1" "$width1" "$height1" "$fps1" "$bps1" "$goplen1" "$brmode1" "$minqp1" "$maxqp1" "$smartmode1" "$smartgoplen1" "$smartquality1" "$smartstatic1" "$maxkbps1" "$targetkbps1" \
  "$_fc_flip" "$_fc_rl" \
  "$samplerate" "$audio_vol" "$_fc_c2" "$_fc_c3" "$audio_vol" \
  "$_fc_ln" "$_fc_da" "$_fc_ld" "$_fc_na" \
  "$osdenabled" "$osdtext_json" "$_fc_oa" "$_fc_ofs" "$_fc_ofc" "$_fc_obc" "$_fc_oec" "$_fc_ox" "$_fc_oy" \
  "$mqtt_enabled" "$(json_escape "${C_MQTT_HOST:-127.0.0.1}")" "$_fc_mp" "$(json_escape "${C_MQTT_USER:-}")" "$(json_escape "${C_MQTT_TOPIC_ROOT:-tc100/camera}")" "$mqtt_discovery" "$(json_escape "${C_MQTT_HA_DISCOVERY_PREFIX:-homeassistant}")" \
  "$_fc_rpr" "$_fc_rfd" "$_fc_rmb" "$_fc_rma" \
  "$(json_escape "$fullconfig_hostname")" "$(json_escape "$fullconfig_timezone")" "$(json_escape "$fullconfig_ntp")" "$_fc_swd" "$(json_escape "$(get_live_gateway)")" "$_fc_rse" "$_fc_rh" "$_fc_rm" "$(json_escape "${C_REBOOT_SCHEDULE_WEEKDAY:-*}")" \
  "$_fc_mge" "$_fc_mgw" "$_fc_mgc" "$_fc_mgi" "$_fc_mgwh" "$_fc_mgch" "$_fc_mgcd" \
  "$_fc_tli" "$_fc_tld" \
  "$_fc_tp" "$_fc_sde" "$_st_db" "$_fc_sdi" "$_fc_mds" "$_fc_mtl" "$_fc_mbs" "$_fc_mf" "$_fc_mfp" "$_fc_mfm" "$_fc_mfh" "$(json_escape "${C_MOTION_ZONE_1:-}")" "$(json_escape "${C_MOTION_ZONE_2:-}")" "$(json_escape "${C_MOTION_ZONE_3:-}")" "$_fc_tw" "$(json_escape "${C_MOTION_TRIPWIRE_AXIS:-x}")" "$_fc_twp" \
  "$telegram_enabled" "" "$_fc_tg_set" "$(json_escape "${C_userChatId:-}")" \
  "$syslog_enabled" "$(json_escape "${C_SYSLOG_HOST:-}")" "$_fc_sp" \
  "$(json_escape "${C_FRIGATE_URL:-}")" "$(json_escape "${C_FRIGATE_CAMERA:-}")" \
  "$front_led_state" "$red_led_state"
