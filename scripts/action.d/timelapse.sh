# shellcheck shell=sh
# action.cgi commands of the timelapse (Settings -> Detection; scripts/timelapse.sh does the work).
# Sourced by www/cgi-bin/action.cgi after its checks and helpers; F_* are the request fields.
#   timelapse_info        (read only) config/timelapse.conf and the state of the capture as JSON
#   set_timelapse_config  interval, window, days, days kept, size limit -> config/timelapse.conf (its one place);
#                         the service itself is switched on the Services page, and restarted here when it runs
#                         (the interval is the period of its housekeeper job); also the daily export address and
#                         login (export_url; export_auth is write-only: empty keeps it, "-" removes it)

  case "$F_cmd" in

    timelapse_info)
      _tl_c=/mnt/config/timelapse.conf
      _tl_i="$(read_kv_config_value "$_tl_c" TIMELAPSE_INTERVAL 10)"
      _tl_s="$(read_kv_config_value "$_tl_c" TIMELAPSE_START_HOUR 0)"
      _tl_e="$(read_kv_config_value "$_tl_c" TIMELAPSE_END_HOUR 24)"
      _tl_d="$(read_kv_config_value "$_tl_c" TIMELAPSE_DAYS 1234567)"
      _tl_k="$(read_kv_config_value "$_tl_c" TIMELAPSE_KEEP_DAYS 7)"
      _tl_m="$(read_kv_config_value "$_tl_c" TIMELAPSE_MAX_MB 2048)"
      _tl_i="$(sanitize_int_range "$_tl_i" 2 3600 10)"
      _tl_s="$(sanitize_int_range "$_tl_s" 0 23 0)"
      _tl_e="$(sanitize_int_range "$_tl_e" 0 24 24)"
      case "$_tl_d" in ''|*[!1-7]*) _tl_d=1234567 ;; esac
      _tl_k="$(sanitize_int_range "$_tl_k" 1 365 7)"
      _tl_m="$(sanitize_int_range "$_tl_m" 16 65535 2048)"
      _tl_xu="$(read_kv_config_value "$_tl_c" TIMELAPSE_EXPORT_URL "")"
      _tl_xa="$(read_kv_config_value "$_tl_c" TIMELAPSE_EXPORT_AUTH "")"
      _tl_xs="$(read_kv_config_value "$_tl_c" TIMELAPSE_EXPORT_SIGV4 "")"
      case "$_tl_xu" in http://?*|https://?*) ;; *) _tl_xu= ;; esac
      case "$_tl_xu" in *[!A-Za-z0-9._~:/?\&=%+@#,-]*) _tl_xu= ;; esac
      case "$_tl_xs" in ''|*[!A-Za-z0-9:._-]*) _tl_xs= ;; esac
      _tl_xas=0; [ -n "$_tl_xa" ] && _tl_xas=1
      _tl_run=0; _tl_pid=
      [ -r /var/run/timelapse.pid ] && read -r _tl_pid _ < /var/run/timelapse.pid
      case "$_tl_pid" in ''|*[!0-9]*) ;; *) kill -0 "$_tl_pid" 2>/dev/null && _tl_run=1 ;; esac
      _tl_st=idle; _tl_day=; _tl_fr=0
      [ -r /tmp/timelapse.status ] && read -r _tl_st _tl_day _tl_fr _ < /tmp/timelapse.status
      case "$_tl_st" in idle|ok|no_time|no_card|no_picture|disk_full|write_error) ;; *) _tl_st=idle ;; esac
      case "$_tl_day" in [0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]) ;; *) _tl_day= ;; esac
      case "$_tl_fr" in ''|*[!0-9]*) _tl_fr=0 ;; esac
      printf '{"ok":true,"timelapse":{"interval":%s,"start":%s,"end":%s,"days":"%s","keep":%s,"max_mb":%s,"export_url":"%s","export_auth_set":%s,"export_sigv4":"%s","running":%s,"state":"%s","day":"%s","frames":%s}}\n' \
        "$_tl_i" "$_tl_s" "$_tl_e" "$_tl_d" "$_tl_k" "$_tl_m" "$_tl_xu" "$_tl_xas" "$_tl_xs" "$_tl_run" "$_tl_st" "$_tl_day" "$_tl_fr"
    ;;

    set_timelapse_config)
      _tl_c=/mnt/config/timelapse.conf
      _tl_days=
      # one checkbox per ISO day (1 = Monday), read by name (no eval)
      for _tl_v in "1${F_tl_day_1:-}" "2${F_tl_day_2:-}" "3${F_tl_day_3:-}" "4${F_tl_day_4:-}" \
          "5${F_tl_day_5:-}" "6${F_tl_day_6:-}" "7${F_tl_day_7:-}"; do
        case "${_tl_v#?}" in 1|on|true|yes) _tl_days="$_tl_days${_tl_v%"${_tl_v#?}"}" ;; esac
      done
      _tl_xu="${F_tl_export_url:-}"; _tl_xa="${F_tl_export_auth:-}"; _tl_xs="${F_tl_export_sigv4:-}"
      _tl_xu="${_tl_xu%/}"
      _tl_bad=
      case "$_tl_xu" in ''|http://?*|https://?*) ;; *) _tl_bad="The export address must start with http:// or https://." ;; esac
      case "$_tl_xu" in *[!A-Za-z0-9._~:/?\&=%+@#,-]*) _tl_bad="The export address holds characters that are not allowed." ;; esac
      [ "${#_tl_xu}" -le 200 ] || _tl_bad="The export address is too long (200 characters at most)."
      case "$_tl_xa" in *[\\$\`\;\&\|\<\>\"\']*) _tl_bad="The export login holds characters that are not allowed." ;; esac
      [ "${#_tl_xa}" -le 200 ] || _tl_bad="The export login is too long (200 characters at most)."
      case "$_tl_xs" in
        '') ;;
        *:*:*:*)
          case "$_tl_xs" in *[!A-Za-z0-9:._-]*) _tl_bad="The S3 SigV4 setting holds characters that are not allowed." ;; esac
          [ "${#_tl_xs}" -le 64 ] || _tl_bad="The S3 SigV4 setting is too long." ;;
        *) _tl_bad="The S3 SigV4 setting must look like aws:amz:REGION:s3." ;;
      esac
      if [ -z "$_tl_days" ]; then
        json_body_err "INVALID_VALUE" "Pick at least one day."
      elif [ -n "$_tl_bad" ]; then
        json_body_err "INVALID_VALUE" "$_tl_bad"
      else
        install_config "$_tl_c"
        [ -f "$_tl_c" ] || : > "$_tl_c"
        rewrite_config "$_tl_c" TIMELAPSE_INTERVAL "$(sanitize_int_range "${F_tl_interval:-10}" 2 3600 10)"
        rewrite_config "$_tl_c" TIMELAPSE_START_HOUR "$(sanitize_int_range "${F_tl_start:-0}" 0 23 0)"
        rewrite_config "$_tl_c" TIMELAPSE_END_HOUR "$(sanitize_int_range "${F_tl_end:-24}" 0 24 24)"
        rewrite_config "$_tl_c" TIMELAPSE_DAYS "$_tl_days"
        rewrite_config "$_tl_c" TIMELAPSE_KEEP_DAYS "$(sanitize_int_range "${F_tl_keep:-7}" 1 365 7)"
        rewrite_config "$_tl_c" TIMELAPSE_MAX_MB "$(sanitize_int_range "${F_tl_max_mb:-2048}" 16 65535 2048)"
        rewrite_config "$_tl_c" TIMELAPSE_EXPORT_URL "\"$_tl_xu\""
        # the login is a secret: an empty field keeps the saved one, "-" removes it
        if [ "$_tl_xa" = "-" ]; then rewrite_config "$_tl_c" TIMELAPSE_EXPORT_AUTH '""'
        elif [ -n "$_tl_xa" ]; then rewrite_config "$_tl_c" TIMELAPSE_EXPORT_AUTH "\"$_tl_xa\""; fi
        rewrite_config "$_tl_c" TIMELAPSE_EXPORT_SIGV4 "\"$_tl_xs\""
        # the capture reads the window, days and limits at every picture; only the interval needs a restart
        if [ -r /var/run/timelapse.pid ]; then
          sh /mnt/controlscripts/timelapse restart </dev/null >/dev/null 2>&1 || true
        fi
        json_body_ok "Timelapse saved."
      fi
    ;;

  esac
