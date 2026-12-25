# shellcheck shell=sh
# state.cgi handler: daynight (sourced by www/cgi-bin/state.cgi)

# Settings -> Day/night: the automatic switching settings and the live reading (picture luminance, ISP exposure
# state of /tmp/cam_ae and the exposure index the ae source compares; the formula is that of
# scripts/auto-night-daemon.sh dn_index) so that the thresholds can be set from what the camera sees.
load_conf_file /mnt/config/daynight.conf
_dn_src="$C_DAYNIGHT_SOURCE"; case "$_dn_src" in ae|isp|vendor) ;; *) _dn_src=luma ;; esac
_dn_luma=""; [ -r /tmp/cam_luma ] && read -r _dn_luma < /tmp/cam_luma
_dn_ae=0; _dn_idx=null; _dn_lum=null; _dn_l=null; _dn_e=null; _dn_a=null; _dn_d=null; _dn_i=null; _dn_k=null
if [ -r /tmp/cam_ae ]; then
  read -r _l _e _a _d _i _k _m < /tmp/cam_ae
  case "$_l $_e $_a $_d $_i $_k" in
    *[!0-9\ ]*|*"  "*|" "*|*" ") ;;
    *)
      if [ -n "$_k" ] && [ "${#_e}" -le 9 ] && [ "${#_a}" -le 9 ] && [ "${#_d}" -le 9 ] && [ "${#_i}" -le 9 ]; then
        _dn_ae=1; _dn_l=$_l; _dn_e=$_e; _dn_a=$_a; _dn_d=$_d; _dn_i=$_i; _dn_k=$_k
        _dn_idx=$(( _e * _a / 256 )); _dn_idx=$(( _dn_idx * _d / 256 )); _dn_idx=$(( _dn_idx * _i / 256 ))
        # the stock firmware's metric (vendor source): exp_time * gain / exp_max * 40 / lumi
        case "$_m" in ''|*[!0-9]*|0) _m=1125 ;; esac
        _dn_g=$(( _a * _d / 256 )); _dn_g=$(( _dn_g * _i / 256 ))
        _dn_lum=$(( _e * _dn_g / _m * 40 / ( _l > 0 ? _l : 40 ) ))
      fi ;;
  esac
fi
_dn_cut=1; [ -r /var/run/ircut ] && { read -r _dn_c < /var/run/ircut; [ "$_dn_c" = 0 ] && _dn_cut=0; }
# first "daynight=" line of rtspserver.conf (3 = manual night): read in the shell, no sed|head
_dn_auto=1
if [ -r /mnt/config/rtspserver.conf ]; then
  while IFS='=' read -r _dn_k0 _dn_m; do
    [ "$_dn_k0" = daynight ] || continue
    [ "$_dn_m" = 3 ] && _dn_auto=0
    break
  done < /mnt/config/rtspserver.conf
fi
cfg_int _dn_ln LUMA_NIGHT 40; cfg_int _dn_ld LUMA_DAY 100
cfg_int _dn_an AE_NIGHT_ABOVE 15000; cfg_int _dn_ad AE_DAY_BELOW 3000
cfg_int _dn_nh NIGHT_HOLD 10; cfg_int _dn_dh DAY_HOLD 60
cfg_int _dn_vn VENDOR_NIGHT_LUM 3584; cfg_int _dn_vd VENDOR_DAY_LUM 1536; cfg_int _dn_ir IR_LED_MAX_ON 50400
cfg_int _dn_ns NIGHT_STYLE 1; cfg_int _dn_lf LOWLIGHT_FPS 1
cfg_int _dn_n720 NIGHT_720P 0
cfg_int _dn_lv LOWLIGHT_FPS_VALUE 10; case "$_dn_lv" in 15|20) ;; *) _dn_lv=10 ;; esac
_dn_irm="$C_IR_LED_MODE"; case "$_dn_irm" in off|force) ;; *) _dn_irm=auto ;; esac
case "$_dn_luma" in ''|*[!0-9]*) _dn_luma=null ;; esac
printf '{"source":"%s","luma_night":%s,"luma_day":%s,"ae_night_above":%s,"ae_day_below":%s,"night_hold":%s,"day_hold":%s,"auto":%s,"night":%s,"luma":%s,"ae_available":%s,"lumi":%s,"exp_time":%s,"a_gain":%s,"d_gain":%s,"isp_d_gain":%s,"dark_flag":%s,"index":%s,"vendor_lum":%s,"vendor_night":%s,"vendor_day":%s,"ir_max_on":%s,"night_style":%s,"lowlight_fps":%s,"lowlight_fps_value":%s,"ir_led_mode":"%s","night_720p":%s}\n' \
  "$_dn_src" "$_dn_ln" "$_dn_ld" "$_dn_an" "$_dn_ad" "$_dn_nh" "$_dn_dh" \
  "$_dn_auto" "$((1 - _dn_cut))" "$_dn_luma" "$_dn_ae" "$_dn_l" "$_dn_e" "$_dn_a" "$_dn_d" "$_dn_i" "$_dn_k" "$_dn_idx" "$_dn_lum" "$_dn_vn" "$_dn_vd" "$_dn_ir" "$_dn_ns" "$_dn_lf" "$_dn_lv" "$_dn_irm" "$_dn_n720"
