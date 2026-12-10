# shellcheck shell=sh
# action.cgi commands: Motion detection.
# Sourced by www/cgi-bin/action.cgi after its checks (rate limit, CSRF,
# audit log) and helpers; F_* are the request fields. Only the file of the
# requested command is read, so a request parses this file, not all of them.

  case "$F_cmd" in

    md_zones_info)
      # Motion zones (tc100_rtsp, src/tc100rtsp): the saved zones and what the
      # detector got at its last start (/var/run/md_zones).
      _mz_list=""
      _mz_names=""
      for _mz_k in 1 2 3 4; do
        _mz_v="$(sed -n "s/^MDZ${_mz_k}=\"\{0,1\}\([0-9,]*\)\"\{0,1\}$/\1/p" /mnt/config/motion_zones.conf 2>/dev/null | tail -n 1)"
        _mz_name="$(sed -n "s/^MDZ${_mz_k}_NAME=\"\{0,1\}\([^\"]*\)\"\{0,1\}$/\1/p" /mnt/config/motion_zones.conf 2>/dev/null | tail -n 1)"
        case "$_mz_v" in [0-9]*,[0-9]*,[0-9]*,[0-9]*) _mz_list="${_mz_list:+$_mz_list,}\"$_mz_v\""; _mz_names="${_mz_names:+$_mz_names,}\"$(json_escape "$_mz_name")\"" ;; esac
      done
      _mz_on=0; grep -q '^mdenabled=1' /mnt/config/rtspserver.conf 2>/dev/null && _mz_on=1
      _mz_st() { sed -n "s/.*$1=\([^ ]*\).*/\1/p" /var/run/md_zones 2>/dev/null | head -n 1; }
      _mz_ign="$(_mz_st ignored)"; case "$_mz_ign" in ''|*[!0-9]*) _mz_ign=null ;; esac
      printf '{"ok":true,"zones":[%s],"names":[%s],"enabled":%s,"detector":{"grid":"%s","ignored":%s,"result":"%s"}}\n' \
        "$_mz_list" "${_mz_names:-}" "$_mz_on" "$(json_escape "$(_mz_st grid)")" "$_mz_ign" "$(json_escape "$(_mz_st result)")"
    ;;

    motion_heatmap)
      if [ -x /mnt/scripts/motion-heatmap.sh ]; then
        /mnt/scripts/motion-heatmap.sh get
      else
        echo '{"ok":true,"current_hour":0,"total_24h":0,"hourly":[0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0]}'
      fi
    ;;

    motion_detection_on)
        mdsens=$(read_config rtspserver.conf mdsens)

        /mnt/bin/setconf -k m -v $mdsens
        /mnt/bin/setconf -k p -v 1
        rewrite_config /mnt/config/rtspserver.conf mdenabled 1
        sh /mnt/scripts/presence-mode.sh manual
    ;;

    motion_detection_off)
      /mnt/bin/setconf -k p -v 0
      rewrite_config /mnt/config/rtspserver.conf mdenabled 0
      sh /mnt/scripts/presence-mode.sh manual
    ;;

    conf_motiondetect)
      # Settings → Motion & Sound. The form posts motion_trigger_led (checkbox:
      # "on" or absent) and sound_det_*; older pages posted motionBlink.
      mdsens=$(sanitize_int_range "${F_mdsens}" 1 100 50)
      /mnt/bin/rwconf /mnt/config/rtspserver.conf w " " mdsens "$mdsens" || config_write_failed
      /mnt/bin/setconf -k m -v "$mdsens"
      motion_led="$(normalize_bool "${F_motion_trigger_led:-${F_motionBlink:-0}}")"
      rewrite_config /mnt/config/motion.conf motion_trigger_led "$motion_led"
      if [ -n "${F_motion_best_shot+x}" ] || [ -n "${F_motion_best_shot_present:-}" ]; then
        motion_bs="$(normalize_bool "${F_motion_best_shot:-0}")"
        rewrite_config /mnt/config/motion.conf motion_best_shot "$motion_bs"
      fi
      if [ -n "${F_motion_filter_present:-}" ]; then	# P36-03: motion.conf is the single source; tc100_rtsp rereads it
        rewrite_config /mnt/config/motion.conf MOTION_FILTER "$(normalize_bool "${F_motion_filter:-0}")"
        rewrite_config /mnt/config/motion.conf MOTION_FILTER_GLOBAL_PCT "$(sanitize_int_range "${F_motion_filter_global_pct:-65}" 30 100 65)"
        rewrite_config /mnt/config/motion.conf MOTION_FILTER_MIN_MS "$(sanitize_int_range "${F_motion_filter_min_ms:-500}" 0 5000 500)"
        rewrite_config /mnt/config/motion.conf MOTION_FILTER_IR_HOLD_S "$(sanitize_int_range "${F_motion_filter_ir_hold_s:-5}" 0 60 5)"
        _nz1="$(printf '%s' "${F_motion_zone_1:-}" | tr -cd 'A-Za-z0-9:,-_' | cut -c1-48)"
        _nz2="$(printf '%s' "${F_motion_zone_2:-}" | tr -cd 'A-Za-z0-9:,-_' | cut -c1-48)"
        _nz3="$(printf '%s' "${F_motion_zone_3:-}" | tr -cd 'A-Za-z0-9:,-_' | cut -c1-48)"
        rewrite_config /mnt/config/motion.conf MOTION_ZONE_1 "\"$_nz1\""
        rewrite_config /mnt/config/motion.conf MOTION_ZONE_2 "\"$_nz2\""
        rewrite_config /mnt/config/motion.conf MOTION_ZONE_3 "\"$_nz3\""
        rewrite_config /mnt/config/motion.conf MOTION_TRIPWIRE "$(normalize_bool "${F_motion_tripwire:-0}")"
        _tw_ax="${F_motion_tripwire_axis:-x}"; case "$_tw_ax" in y|Y) _tw_ax=y ;; *) _tw_ax=x ;; esac
        rewrite_config /mnt/config/motion.conf MOTION_TRIPWIRE_AXIS "$_tw_ax"
        rewrite_config /mnt/config/motion.conf MOTION_TRIPWIRE_POS "$(sanitize_int_range "${F_motion_tripwire_pos:-50}" 5 95 50)"
      fi
      sound_enable="$(normalize_bool "${F_sound_det_enable:-0}")"
      sound_threshold="$(sound_threshold_db "${F_sound_det_threshold}" -24)"
      apply_sound_detection "$sound_enable" "$sound_threshold"
      # Motion zones (pages from 2.1.9 send md_zone_form): areas the motion
      # detection ignores; tc100_rtsp reads motion_zones.conf while it runs.
      if [ -n "${F_md_zone_form:-}" ]; then
        _mz_new=""; _mz_n=0
        _mz_f1="${F_md_zone1:-}"; _mz_f2="${F_md_zone2:-}"; _mz_f3="${F_md_zone3:-}"; _mz_f4="${F_md_zone4:-}"
        for _mz_idx in 1 2 3 4; do
          eval "_mz_v=\"\${F_md_zone${_mz_idx}:-}\""
          eval "_mz_nm=\"\${F_md_zone${_mz_idx}_name:-}\""
          case "$_mz_v" in ''|*[!0-9,]*) continue ;; esac
          printf '%s' "$_mz_v" | grep -Eq '^[0-9]{1,3},[0-9]{1,3},[0-9]{1,3},[0-9]{1,3}$' || continue
          _mz_n=$((_mz_n + 1))
          _mz_new="${_mz_new}MDZ${_mz_n}=\"${_mz_v}\"
"
          if [ -n "$_mz_nm" ]; then
            _mz_clean_nm="$(printf '%s' "$_mz_nm" | sed 's/[^A-Za-z0-9 _-]//g')"
            _mz_new="${_mz_new}MDZ${_mz_n}_NAME=\"${_mz_clean_nm}\"
"
          fi
        done
        if [ "$(printf '%s' "$_mz_new")" != "$(cat /mnt/config/motion_zones.conf 2>/dev/null)" ]; then
          if [ -n "$_mz_new" ]; then printf '%s' "$_mz_new" > /mnt/config/motion_zones.conf.tmp && mv -f /mnt/config/motion_zones.conf.tmp /mnt/config/motion_zones.conf
          else rm -f /mnt/config/motion_zones.conf; fi
        fi
        _mz_saved="Motion zones: ${_mz_n}<BR>"
      fi
      # the settings page asks for JSON (Accept): an "ok" it can trust (owner 2026-11-06: "The camera replied, but
      # saving is not confirmed" after every save of this form); the old lines for other callers
      if wants_json_response; then
        json_body_ok "Detection settings saved."
      else
        [ -n "${_mz_saved:-}" ] && echo "$_mz_saved"
        echo "Motion red led blink set to ${motion_led}<BR>"
        echo "Motion sensitivity set to ${mdsens}<BR>"
        echo "Sound detection: enable=${sound_enable} threshold=${sound_threshold} dBFS<BR>"
      fi
    ;;

  esac
