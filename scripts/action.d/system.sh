# shellcheck shell=sh
# action.cgi commands: System: power, services, accounts, time, profiles, presets.
# Sourced by www/cgi-bin/action.cgi after its checks (rate limit, CSRF,
# audit log) and helpers; F_* are the request fields. Only the file of the
# requested command is read, so a request parses this file, not all of them.

  case "$F_cmd" in

    mem_budget)
      # item 45: where the memory goes, measured: PSS (smaps_rollup, KB) of each program, grouped by name (a shell
      # script by its script name), with MemTotal / MemAvailable and the settings the page's forecast needs
      # (Settings -> System -> Memory). One ps and one awk.
      ps 2>/dev/null | awk -v conf=/mnt/config/boot.conf -v rtsp=/mnt/config/rtspserver.conf '
        BEGIN {
          while ((getline l < "/proc/meminfo") > 0) {
            split(l, w, " ")
            if (w[1] == "MemTotal:") total = w[2]; else if (w[1] == "MemAvailable:") avail = w[2]
          }
          close("/proc/meminfo")
          ring = 1024; reclocal = 0; alsa = 0
          while ((getline l < conf) > 0) {
            gsub(/"/, "", l); split(l, w, "=")
            if (w[1] == "REC_RING_KB" && w[2] ~ /^[0-9]+$/) ring = w[2] + 0
            else if (w[1] == "REC_LOCAL") reclocal = (w[2] ~ /^(1|true|yes|on)$/)
            else if (w[1] == "RTSP_ALSA_DIRECT") alsa = (w[2] ~ /^(1|true|yes|on)$/)
          }
          close(conf)
          mainres = 1080; sec = ""
          while ((getline l < rtsp) > 0) {
            if (l ~ /^\[/) { sec = l; continue }
            if (sec == "[0]" && l ~ /^mainres[ \t]*=/) { sub(/^[^=]*=[ \t]*/, "", l); if (l ~ /^[0-9]+/) mainres = l + 0 }
          }
          close(rtsp)
        }
        NR > 1 && $1 ~ /^[0-9]+$/ {
          pid = $1; name = ""
          for (i = 5; i <= NF; i++) {
            t = $i
            if (i == 5 && t ~ /^\[/) break			# a kernel thread
            if (i == 5 && t ~ /^\{.+\}$/) { name = substr(t, 2, length(t) - 2); break }	# busybox ps: {comm} when argv[0] differs (a script)
            if (i == 5 && t ~ /(^|\/)(sh|ash|busybox)$/) continue	# a shell: named after its script
            if (t ~ /^-/) continue
            sub(/.*\//, "", t); name = t; break
          }
          if (name == "") next
          f = "/proc/" pid "/smaps_rollup"; pss = -1
          while ((getline l < f) > 0) if (l ~ /^Pss:/) { split(l, w, " "); pss = w[2] + 0; break }
          close(f)
          if (pss < 0) next
          if (!(name in kb)) order[++n] = name
          kb[name] += pss; cnt[name]++
        }
        END {
          printf "{\"status\":\"success\",\"total_kb\":%d,\"avail_kb\":%d,\"ring_kb\":%d,\"rec_local\":%d,\"alsa_direct\":%d,\"mainres\":%d,\"procs\":[", total, avail, ring, reclocal, alsa, mainres
          for (i = 1; i <= n; i++) printf "%s{\"name\":\"%s\",\"pss_kb\":%d,\"n\":%d}", (i > 1 ? "," : ""), order[i], kb[order[i]], cnt[order[i]]
          printf "]}\n"
        }'
    ;;

    reboot)
      csrf_check
      # a flash write under way (web update, SD install, restore to stock: /tmp/update66.running) must never be cut by a
      # restart: refused. A stale lock (dead pid, older than 30 min: scripts/update-locked.sh) does not count, so a hung
      # update never blocks for ever.
      if [ -e /tmp/update66.running ] && { [ ! -f /mnt/scripts/update-locked.sh ] || sh /mnt/scripts/update-locked.sh; }; then
        if wants_json_response; then
          json_body_err "UPDATE_RUNNING" "A firmware update is being written to the flash: wait until it has finished."
        else
          echo "A firmware update is being written to the flash: wait until it has finished."
        fi
        exit 0
      fi
      if wants_json_response; then
        json_body_ok "Rebooting device..."
      else
        echo "Rebooting device..."
      fi
      _ac_now
      [ -n "$now_ts" ] || now_ts=0
      publish_mqtt_event "$(printf '{"ts":%s,"type":"reboot","source":"action.cgi"}' "$now_ts")"
      /bin/sh /mnt/scripts/reboot-tracker.sh intent "web UI reboot (${REMOTE_ADDR:-?})" >/dev/null 2>&1
      /sbin/reboot
    ;;

    shutdown)
      csrf_check
      # same guard as above
      if [ -e /tmp/update66.running ] && { [ ! -f /mnt/scripts/update-locked.sh ] || sh /mnt/scripts/update-locked.sh; }; then
        if wants_json_response; then
          json_body_err "UPDATE_RUNNING" "A firmware update is being written to the flash: wait until it has finished."
        else
          echo "A firmware update is being written to the flash: wait until it has finished."
        fi
        exit 0
      fi
      if wants_json_response; then
        json_body_ok "Shutting down device.."
      else
        echo "Shutting down device.."
      fi
      /bin/sh /mnt/scripts/reboot-tracker.sh intent "web UI shutdown (${REMOTE_ADDR:-?})" >/dev/null 2>&1
      /sbin/halt
    ;;

    clear_mem)
      sync
      echo 3 > /proc/sys/vm/drop_caches
      if wants_json_response; then
        json_body_ok "System caches cleared. Memory freed."
      else
        echo "System caches cleared. Memory freed.<br/>"
      fi
    ;;


    set_telnet)
      if security_hardening_enabled; then
        if wants_json_response; then
          json_body_err "SECURITY_HARDENING_ENABLED" "Telnet changes are blocked."
        else
          echo "<p>Security hardening is enabled. Telnet changes are blocked.</p>"
        fi
        exit 0
      fi
      telnetport=$(printf '%s' "${F_telnetport}")
      case "$telnetport" in
        ''|*[!0-9]*)
          if wants_json_response; then
            json_body_err "INVALID_PORT" "Invalid telnet port. Allowed range is 1-65535."
          else
            echo "<p>Invalid telnet port. Allowed range is 1-65535.</p>"
          fi
          ;;
        *)
          if [ "$telnetport" -lt 1 ] || [ "$telnetport" -gt 65535 ]; then
            if wants_json_response; then
              json_body_err "INVALID_PORT" "Invalid telnet port. Allowed range is 1-65535."
            else
              echo "<p>Invalid telnet port. Allowed range is 1-65535.</p>"
            fi
          else
            echo "TELNET_PORT=$telnetport" > /mnt/config/telnetd.conf
            restart_service_if_need /mnt/controlscripts/telnet-server
            if wants_json_response; then
              json_body_ok "Setting telnet service port to: $telnetport"
            else
              echo "<p>Setting telnet service port to : $telnetport</p>"
            fi
          fi
          ;;
      esac
    ;;

    set_ftp)
      if security_hardening_enabled; then
        if wants_json_response; then
          json_body_err "SECURITY_HARDENING_ENABLED" "FTP changes are blocked."
        else
          echo "<p>Security hardening is enabled. FTP changes are blocked.</p>"
        fi
        exit 0
      fi
      ftpport=$(printf '%s' "${F_ftpport}")
      case "$ftpport" in
        ''|*[!0-9]*)
          if wants_json_response; then
            json_body_err "INVALID_PORT" "Invalid ftp port. Allowed range is 1-65535."
          else
            echo "<p>Invalid ftp port. Allowed range is 1-65535.</p>"
          fi
          ;;
        *)
          if [ "$ftpport" -lt 1 ] || [ "$ftpport" -gt 65535 ]; then
            if wants_json_response; then
              json_body_err "INVALID_PORT" "Invalid ftp port. Allowed range is 1-65535."
            else
              echo "<p>Invalid ftp port. Allowed range is 1-65535.</p>"
            fi
          else
            if wants_json_response; then
              json_body_ok "Setting ftp service port to: $ftpport"
            else
              echo "<p>Setting ftp service port to: $ftpport</p>"
            fi
            echo "PORT=$ftpport" > /mnt/config/ftp.conf
            start_service_if_need /mnt/controlscripts/ftp-server
          fi
          ;;
      esac
    ;;

    settz)
       ntp_srv=$(printf '%s' "${F_ntp_srv}")

      #read ntp_serv.conf
      conf_ntp_srv=$(cat /mnt/config/ntp_srv.conf)

      if [ "$conf_ntp_srv" != "$ntp_srv" ]; then
        echo "<p>Setting NTP Server to '$ntp_srv'...</p>"
        echo "$ntp_srv" > /mnt/config/ntp_srv.conf
        echo "<p>Syncing time on '$ntp_srv'...</p>"
        if /bin/busybox ntpd -q -n -p "$ntp_srv" > /dev/null 2>&1; then
          echo "<p>Success</p>"
        else
          echo "<p>Failed</p>"
        fi
      fi

      tz=$(printf '%b' "${F_tz//%/\\x}")
      # a POSIX TZ string only (the same check as www/cgi-bin/wizard.cgi tz_valid; tests/test_tz_lowlight.py keeps them equal)
      if ! printf '%s\n' "$tz" | awk 'BEGIN {
          n = "([A-Za-z][A-Za-z][A-Za-z]+|<[A-Za-z0-9+-]+>)"
          o = "[+-]?[0-9]+(:[0-9][0-9](:[0-9][0-9])?)?"
          r = "[MJ]?[0-9.]+(/[+-]?[0-9]+(:[0-9][0-9](:[0-9][0-9])?)?)?"
          re = "^" n o "(" n "(" o ")?(," r "," r ")?)?$"
      }
      NR == 1 && length($0) <= 60 && $0 ~ re { ok = 1 }
      END { exit ok ? 0 : 1 }'; then
        echo "<p>Invalid time zone '$(printf '%s' "$tz" | sed 's/[^A-Za-z0-9,.:+\/-]//g')': not saved (POSIX format, e.g. UTC0 or CET-1CEST,M3.5.0,M10.5.0/3).</p>"
        tz=$(cat /mnt/config/timezone.conf 2>/dev/null)
      fi
      if [ "$(cat /mnt/config/timezone.conf)" != "$tz" ]; then
        echo "<p>Setting TZ to '$tz'...</p>"
        echo "$tz" > /mnt/config/timezone.conf
        echo "<p>Syncing time...</p>"
        if /bin/busybox ntpd -q -n -p "$ntp_srv" > /dev/null 2>&1; then
          echo "<p>Success</p>"
        else echo "<p>Failed</p>"
        fi
        schedule_rtsp_restart
      fi
      hst=$(printf '%s' "${F_hostname}")
      if [ "$(cat /mnt/config/hostname.conf)" != "$hst" ]; then
        echo "<p>Setting hostname to '$hst'...</p>"
        echo "$hst" > /mnt/config/hostname.conf
        if hostname "$hst"; then
          echo "<p>Success</p>"
        else echo "<p>Failed</p>"
        fi
      fi
    ;;

    # set_http_password is the same command (audit 2026-12-03): the web login alone, written to /etc/httpd.conf only, was
    # undone at the next boot (web-auth reloads config/user.pwd) and the reply printed the password back in the page.
    set_http_password|set_all_password)
      # F_* are decoded once by func.cgi: no second decode (a typed "%41" became "A" and passed the % check)
      password="${F_password}"
      [ -n "$password" ] || password="${F_allpassword}"
      [ -n "$password" ] || password="${F_httppassword}"
      # Characters that the passwd/htdigest/rtspserver.conf writers cannot
      # carry safely are refused (the form says so too).
      case "$password" in
        ''|'*****') _pw_err="Refusing an empty password." ;;
        *[\"\'\$\`\\\ %]*|*"$(printf '\t')"*) _pw_err="Refused: no spaces, quotes, %, \$, \` or \\ in the password." ;;
        *) _pw_err="" ;;
      esac
      [ ${#password} -lt 4 ] && [ -z "$_pw_err" ] && _pw_err="The password needs at least 4 characters."
      if [ -n "$_pw_err" ]; then
        if wants_json_response; then json_body_err "INVALID_VALUE" "$_pw_err"; else echo "<p>$_pw_err</p>"; fi
        exit 0
      fi
      if wants_json_response; then json_body_ok "Password changed for the web interface, RTSP, FTP and telnet."
      else echo "<p>Password changed for the web interface, RTSP, FTP and telnet.</p>"; fi
      all_password "$password"
      env -i PATH="$PATH" sh "${TC100_SECURITY_ALERT:-/mnt/scripts/security-alert.sh}" change password </dev/null >/dev/null 2>&1 &	# P36-06: the fact only (NOTIFY_SECURITY=1), never the value
      password=""
      restart_service_if_need /mnt/controlscripts/ftp-server
      restart_service_if_need /mnt/controlscripts/telnet-server
      schedule_rtsp_restart
    ;;

    service_trim_on)
      install_config /mnt/config/service_trim.conf
      rewrite_config /mnt/config/service_trim.conf SERVICE_TRIM 1
      echo "Service trimming enabled. Non-essential services will stop, motion detection and automatic day/night too (switched off for good: turn them on again in Settings); reboot for full effect.<br/>"

      for svc in ftp-server telnet-server motion-detection auto-night-detection front-led night-mode; do
        if [ -x "/mnt/controlscripts/$svc" ]; then
          /mnt/controlscripts/$svc stop >/dev/null 2>&1 || true
        fi
      done
      rm -f /tmp/health_snapshot.cache 2>/dev/null || true
    ;;

    service_trim_off)
      install_config /mnt/config/service_trim.conf
      rewrite_config /mnt/config/service_trim.conf SERVICE_TRIM 0
      echo "Service trimming disabled. Reboot to restore autostart services.<br/>"
      rm -f /tmp/health_snapshot.cache 2>/dev/null || true
    ;;

    set_performance_profile)
      install_config /mnt/config/boot.conf
      install_config /mnt/config/service_trim.conf
      capture_prechange_stream_snapshot
      profile=$(printf '%s' "${F_performance_profile}")
      profile_summary_line=""
      profile_detail_line=""
      profile_detail_line2=""
      apply_low_cpu_defaults_after_finalize=0
      stop_trimmed_services_after_finalize=0

      case "$profile" in
        balanced)
          rewrite_config /mnt/config/boot.conf LOW_CPU_PROFILE 0
          rewrite_config /mnt/config/boot.conf LOW_RAM_PROFILE 0
          rewrite_config /mnt/config/boot.conf MEM_GUARD_ENABLE 0
          rewrite_config /mnt/config/boot.conf RTSP_SUBSTREAM 1
          rewrite_config /mnt/config/boot.conf RTSP_AUDIO 1
          rewrite_config /mnt/config/boot.conf ONVIF_STREAM_POLICY main-primary
          rewrite_config /mnt/config/service_trim.conf SERVICE_TRIM 0

          profile_summary_line="Performance profile set to Balanced."
          profile_detail_line="Dual stream + audio defaults enabled; reboot to restore all background services if they were trimmed."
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

          # Apply conservative stream settings immediately.
          /mnt/bin/rwconf /mnt/config/rtspserver.conf w \
              0 width 640 0 height 360 0 fps 10 0 bps 600 0 goplen 20 0 codec 0 0 profile 1 \
              0 smartgoplen 20 0 smartquality 60 0 smartstatic 350 0 maxkbps 800 0 targetkbps 600 \
              1 width 352 1 height 200 1 fps 5 1 bps 120 1 goplen 10 1 codec 0 1 profile 0 \
              1 smartgoplen 10 1 smartquality 50 1 smartstatic 100 1 maxkbps 160 1 targetkbps 120 || config_write_failed
          apply_low_cpu_defaults_after_finalize=1
          profile_summary_line="Performance profile set to Low CPU."
          profile_detail_line="Applied conservative dual-stream RTSP settings now (safe geometry, H264) and enabled memory guard."
          profile_detail_line2="Reboot recommended for full low-CPU service profile."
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

          apply_low_cpu_defaults_after_finalize=1
          stop_trimmed_services_after_finalize=1
          profile_summary_line="Performance profile set to RTSP + ONVIF only."
          profile_detail_line="Stopped non-essential services now, motion detection and automatic day/night too (switched off for good: turn them on again in Settings); reboot to enforce trimmed autostart persistently."
          ;;
        *)
          echo "Unknown performance profile '$profile'<br/>"
          exit 0
          ;;
      esac

      if finalize_stream_apply "performance-profile:${profile}"; then
        if [ "$apply_low_cpu_defaults_after_finalize" = "1" ]; then
          apply_low_cpu_background_defaults
        fi
        if [ "$stop_trimmed_services_after_finalize" = "1" ]; then
          stop_trimmed_runtime_services
        fi
        sync_memory_guard_service_with_config
        echo "${profile_summary_line}<br/>"
        [ -n "$profile_detail_line" ] && echo "${profile_detail_line}<br/>"
        [ -n "$profile_detail_line2" ] && echo "${profile_detail_line2}<br/>"
        _ac_now
        publish_mqtt_event "$(printf '{"ts":%s,"type":"profile","value":"%s"}' "$now_ts" "$profile")"
      fi
      rm -f /tmp/health_snapshot.cache 2>/dev/null || true
    ;;

    set_reboot_schedule)
      install_config /mnt/config/boot.conf

      reboot_schedule_enable="$(normalize_bool "${F_reboot_enable}")"
      reboot_schedule_minute="$(sanitize_int_range "${F_reboot_min}" 0 59 0)"
      reboot_schedule_hour="$(sanitize_int_range "${F_reboot_hour}" 0 23 4)"
      reboot_schedule_weekday="$(sanitize_weekday_expr "${F_reboot_dow}")"

      # shellcheck disable=SC1090
      if [ -f /mnt/config/boot.conf ]; then
        . /mnt/config/boot.conf
      fi
      current_enable_crond="$(normalize_bool "${ENABLE_CROND}")"

      if [ "$reboot_schedule_enable" = "1" ] && [ "$current_enable_crond" != "1" ]; then
        current_enable_crond=1
        rewrite_config /mnt/config/boot.conf ENABLE_CROND 1
      fi

      rewrite_config /mnt/config/boot.conf REBOOT_SCHEDULE_ENABLE "$reboot_schedule_enable"
      rewrite_config /mnt/config/boot.conf REBOOT_SCHEDULE_MINUTE "$reboot_schedule_minute"
      rewrite_config /mnt/config/boot.conf REBOOT_SCHEDULE_HOUR "$reboot_schedule_hour"
      rewrite_config /mnt/config/boot.conf REBOOT_SCHEDULE_WEEKDAY "$reboot_schedule_weekday"

      sync_managed_reboot_cron "$reboot_schedule_enable" "$reboot_schedule_minute" "$reboot_schedule_hour" "$reboot_schedule_weekday"
      restart_crond_if_enabled "$current_enable_crond"

      if [ "$reboot_schedule_enable" = "1" ]; then
        echo "Scheduled reboot enabled via cron: ${reboot_schedule_minute} ${reboot_schedule_hour} * * ${reboot_schedule_weekday}<br/>"
        if [ "$reboot_schedule_weekday" = "*" ]; then
          echo "Reboot will run daily at $(printf '%02d:%02d' "$reboot_schedule_hour" "$reboot_schedule_minute").<br/>"
        else
          echo "Reboot will run weekly pattern '$reboot_schedule_weekday' at $(printf '%02d:%02d' "$reboot_schedule_hour" "$reboot_schedule_minute").<br/>"
        fi
      else
        echo "Scheduled reboot disabled. Managed cron entry removed.<br/>"
      fi

      if [ "$current_enable_crond" = "1" ]; then
        echo "Crond is enabled and cron schedule has been reloaded.<br/>"
      else
        echo "Warning: crond is disabled in boot config. Enable ENABLE_CROND=1 for schedules to run.<br/>"
      fi

      _ac_now
      [ -n "$now_ts" ] || now_ts=0
      publish_mqtt_event "$(printf '{"ts":%s,"type":"reboot_schedule","enabled":%s,"minute":%s,"hour":%s,"weekday":"%s"}' "$now_ts" "$reboot_schedule_enable" "$reboot_schedule_minute" "$reboot_schedule_hour" "$reboot_schedule_weekday")"
    ;;

    set_telegram_config)
      install_config /mnt/config/telegram.conf
      telegram_enable=$(normalize_bool "${F_telegram_enable}")
      telegram_token=$(printf '%s' "${F_telegram_token}")
      telegram_chat_id=$(printf '%s' "${F_telegram_chat_id}")
      # telegram.conf is sourced by the bot
      refuse_unsafe_value "Telegram token" "$telegram_token"
      refuse_unsafe_value "Telegram chat id" "$telegram_chat_id"

      rewrite_config /mnt/config/telegram.conf TELEGRAM_ENABLE "$telegram_enable"
      # the page no longer receives the token (audit W6): an empty field keeps the one saved; "-" removes it
      case "$telegram_token" in
        '') ;;
        -) rewrite_config /mnt/config/telegram.conf apiToken "" ;;
        *) rewrite_config /mnt/config/telegram.conf apiToken "$telegram_token" ;;
      esac
      rewrite_config /mnt/config/telegram.conf userChatId "$telegram_chat_id"
      
      if [ -x /mnt/controlscripts/telegram-bot ]; then
        # TELEGRAM_ENABLE is the bot's one switch: the boot starts it from that key (scripts/service-switch.sh)
        rm -f /mnt/config/autostart/telegram-bot
        if [ "$telegram_enable" = "1" ]; then
          /mnt/controlscripts/telegram-bot restart >/dev/null 2>&1 || true
        else
          /mnt/controlscripts/telegram-bot stop >/dev/null 2>&1 || true
        fi
      fi
      echo "Telegram configuration updated.<br/>"
    ;;

    set_syslog_config)
      install_config /mnt/config/boot.conf
      syslog_enable=$(normalize_bool "${F_syslog_enable}")
      syslog_host=$(printf '%s' "${F_syslog_host}")
      syslog_port=$(sanitize_int_range "${F_syslog_port}" 1 65535 514)
      # boot.conf is sourced by the shell: only a host name or an IP address
      # (v4 or v6) may go in it.
      syslog_err=""
      case "$syslog_host" in
        *[!A-Za-z0-9.:-]*) syslog_err="The syslog server must be a host name or an IP address (e.g. 192.168.1.10)." ;;
      esac
      [ "${#syslog_host}" -le 253 ] || syslog_err="The syslog server name is too long."
      if [ -z "$syslog_err" ] && [ "$syslog_enable" = "1" ] && [ -z "$syslog_host" ]; then
        syslog_err="Enter the syslog server address (e.g. your NAS: 192.168.1.10) to enable remote logging."
      fi
      if [ -n "$syslog_err" ]; then
        if wants_json_response; then json_body_err "INVALID_VALUE" "$syslog_err"; else echo "<p>$syslog_err</p>"; fi
      else
        rewrite_config /mnt/config/boot.conf SYSLOG_ENABLE "$syslog_enable"
        rewrite_config /mnt/config/boot.conf SYSLOG_HOST "$syslog_host"
        rewrite_config /mnt/config/boot.conf SYSLOG_PORT "$syslog_port"

        if [ -x /mnt/controlscripts/syslog-forward ]; then
          if [ "$syslog_enable" = "1" ]; then
            /mnt/controlscripts/syslog-forward restart >/dev/null 2>&1 || true
          else
            /mnt/controlscripts/syslog-forward stop >/dev/null 2>&1 || true
          fi
        fi
        if [ "$syslog_enable" = "1" ]; then
          echo "Syslog configuration updated: sending to ${syslog_host}:${syslog_port} (UDP).<br/>"
        else
          echo "Syslog configuration updated: remote logging off.<br/>"
        fi
      fi
    ;;

    save_preset)
        preset_name="${F_name:-}"
        preset_data="${F_data:-}"
        presets_dir="/mnt/config/presets"

        mkdir -p "$presets_dir"

        if [ -z "$preset_name" ] || [ -z "$preset_data" ]; then
            if wants_json_response; then
              json_body_err "INVALID_PRESET" "Preset name and data required"
            else
              echo "ERROR: Preset name and data required"
            fi
        else
            # Validate preset name (alphanumeric, underscore, hyphen only).
            # Fork-free case idiom — busybox grep may lack -E (CLAUDE.md), in
            # which case `grep -qE` errored and rejected EVERY name.
            case "$preset_name" in ''|*[!a-zA-Z0-9_-]*) _preset_name_bad=1 ;; *) _preset_name_bad=0 ;; esac
            if [ "$_preset_name_bad" = "1" ]; then
                if wants_json_response; then
                  json_body_err "INVALID_NAME" "Preset name must be alphanumeric with underscore/hyphen only"
                else
                  echo "ERROR: Invalid preset name"
                fi
            else
                # Limit to 10 presets
                preset_count=0
                for _pf in "$presets_dir"/*.json; do
                  [ -f "$_pf" ] && preset_count=$((preset_count + 1))
                done
                preset_file="$presets_dir/$preset_name.json"

                if [ -f "$preset_file" ]; then
                    # Update existing preset
                    printf '%s' "$preset_data" > "$preset_file"
                    if wants_json_response; then
                      json_body_ok "Preset '$preset_name' updated"
                    else
                      echo "Preset '$preset_name' updated"
                    fi
                elif [ "$preset_count" -lt 10 ]; then
                    # Create new preset
                    printf '%s' "$preset_data" > "$preset_file"
                    if wants_json_response; then
                      json_body_ok "Preset '$preset_name' created"
                    else
                      echo "Preset '$preset_name' created"
                    fi
                else
                    if wants_json_response; then
                      json_body_err "PRESET_LIMIT" "Maximum 10 presets allowed"
                    else
                      echo "ERROR: Maximum 10 presets allowed"
                    fi
                fi
            fi
        fi
    ;;

    delete_preset)
        preset_name="${F_name:-}"
        presets_dir="/mnt/config/presets"

        if [ -z "$preset_name" ]; then
            if wants_json_response; then
              json_body_err "INVALID_PRESET" "Preset name required"
            else
              echo "ERROR: Preset name required"
            fi
        else
            # Validate preset name (busybox-safe, no grep -E — see save_preset)
            case "$preset_name" in ''|*[!a-zA-Z0-9_-]*) _preset_name_bad=1 ;; *) _preset_name_bad=0 ;; esac
            if [ "$_preset_name_bad" = "1" ]; then
                if wants_json_response; then
                  json_body_err "INVALID_NAME" "Invalid preset name"
                else
                  echo "ERROR: Invalid preset name"
                fi
            else
                preset_file="$presets_dir/$preset_name.json"
                if [ -f "$preset_file" ]; then
                    rm -f "$preset_file"
                    if wants_json_response; then
                      json_body_ok "Preset '$preset_name' deleted"
                    else
                      echo "Preset '$preset_name' deleted"
                    fi
                else
                    if wants_json_response; then
                      json_body_err "PRESET_NOT_FOUND" "Preset '$preset_name' not found"
                    else
                      echo "ERROR: Preset '$preset_name' not found"
                    fi
                fi
            fi
        fi
    ;;

    security_status)
      _sec_cfg="${TC100_BOOT_CONF:-/mnt/config/boot.conf}"
      _sec_vkeys="${TC100_VENDOR_KEYS:-/mnt/v3/install/update-keys}"
      _sec_ckeys="${TC100_USER_KEYS:-/mnt/config/update-keys}"
      _sec_cert="${HTTPS_CERT_FILE:-/mnt/config/https-cert.pem}"
      _sec_flash="${TC100_FLASHMODE_FILE:-/tmp/flashmode}"
      _sec_pd=1; _sec_req=0; _sec_https=1; _sec_hport=443; _sec_hchk=1; _sec_ahosts=""
      if [ -r "$_sec_cfg" ]; then
        # the privilege-drop switch has one reader, privdrop_enabled of scripts/secret-modes.sh (tests/test_privdrop.py)
        _sec_sm="${TC100_SECRET_MODES:-/mnt/scripts/secret-modes.sh}"
        if [ -r "$_sec_sm" ]; then ( . "$_sec_sm" && privdrop_enabled "${_sec_cfg%/*}" ) || _sec_pd=0; fi
        _sv=$(sed -n "s/^[[:space:]]*UPDATE_REQUIRE_SIG=[\"']\{0,1\}\([^\"' 	#]*\).*\$/\1/p" "$_sec_cfg" 2>/dev/null | tail -n 1)
        case "$_sv" in ''|0|no|off|false) _sec_req=0 ;; *) _sec_req=1 ;; esac
        _sv=$(sed -n "s/^[[:space:]]*HTTPS=[\"']\{0,1\}\([^\"' 	#]*\).*\$/\1/p" "$_sec_cfg" 2>/dev/null | tail -n 1)
        case "$_sv" in 0|no|off|false) _sec_https=0 ;; esac
        _sv=$(sed -n "s/^[[:space:]]*HTTPS_PORT=[\"']\{0,1\}\([^\"' 	#]*\).*\$/\1/p" "$_sec_cfg" 2>/dev/null | tail -n 1)
        case "$_sv" in ''|*[!0-9]*) ;; *) [ "$_sv" -ge 1 ] && [ "$_sv" -le 65535 ] && _sec_hport="$_sv" ;; esac
        _sv=$(sed -n "s/^[[:space:]]*HTTPSD_HOST_CHECK=[\"']\{0,1\}\([^\"' 	#]*\).*\$/\1/p" "$_sec_cfg" 2>/dev/null | tail -n 1)
        case "$_sv" in 0|no|off|false) _sec_hchk=0 ;; esac
        _sv=$(sed -n "s/^[[:space:]]*HTTPSD_ALLOWED_HOSTS=[\"']\{0,1\}\([^\"'#]*\)[\"']\{0,1\}.*\$/\1/p" "$_sec_cfg" 2>/dev/null | tail -n 1)
        _sec_ahosts=$(printf '%s' "$_sv" | tr -cd 'A-Za-z0-9._,:-')
      fi
      _sec_kcnt=0; _sec_kids=""
      for _sec_kd in "$_sec_vkeys" "$_sec_ckeys"; do
        [ -d "$_sec_kd" ] || continue
        for _sec_kf in "$_sec_kd"/*.pub; do
          [ -s "$_sec_kf" ] || continue
          _sec_kcnt=$((_sec_kcnt + 1))
          _sec_kn="${_sec_kf##*/}"; _sec_kn="${_sec_kn%.pub}"
          case "$_sec_kn" in *[!A-Za-z0-9_.-]*) _sec_kn="key" ;; esac
          _sec_kids="${_sec_kids:+${_sec_kids},}${_sec_kn}"
        done
      done
      _sec_hr=0; command -v pidof >/dev/null 2>&1 && pidof tc100-httpsd >/dev/null 2>&1 && _sec_hr=1
      _sec_hc=0; [ -s "$_sec_cert" ] && _sec_hc=1
      _sec_fm=0; [ -f "$_sec_flash" ] && _sec_fm=1
      _sec_eff=0; [ "$_sec_req" = 1 ] && [ "$_sec_kcnt" -gt 0 ] && _sec_eff=1
      # R3: whether a read-only API token exists (never the token nor its hash)
      _sec_at=0; ( . "${TC100_API_TOKEN_LIB:-/mnt/scripts/api-token.sh}" && api_token_enabled ) 2>/dev/null && _sec_at=1
      if wants_json_response; then
        printf '{"ok":true,"status":"success","privdrop":%s,"update_require_sig":%s,"effective":%s,"sig_keys":%s,"sig_key_ids":"%s","https_enabled":%s,"https_port":%s,"https_running":%s,"https_cert":%s,"flashmode":%s,"host_check":%s,"allowed_hosts":"%s","api_token":%s}\n' \
          "$_sec_pd" "$_sec_req" "$_sec_eff" "$_sec_kcnt" "$_sec_kids" "$_sec_https" "$_sec_hport" "$_sec_hr" "$_sec_hc" "$_sec_fm" "$_sec_hchk" "$_sec_ahosts" "$_sec_at"
      else
        # the names of the JSON answer (a settings key spelled out here would be a second reader of that switch)
        echo "privdrop=$_sec_pd update_require_sig=$_sec_req sig_keys=$_sec_kcnt https_enabled=$_sec_https https_port=$_sec_hport host_check=$_sec_hchk api_token=$_sec_at"
      fi
    ;;

    set_update_sig_policy)
      _sec_cfg="${TC100_BOOT_CONF:-/mnt/config/boot.conf}"
      _sec_vkeys="${TC100_VENDOR_KEYS:-/mnt/v3/install/update-keys}"
      _sec_ckeys="${TC100_USER_KEYS:-/mnt/config/update-keys}"
      _sec_req="${F_require_sig:-}"
      case "$_sec_req" in
        0|1) ;;
        *)
          if wants_json_response; then
            json_body_err "INVALID_VALUE" "require_sig must be 0 or 1"
          else
            echo "ERROR: require_sig must be 0 or 1"
          fi
          exit 0 ;;
      esac
      _sec_hc_set=0; _sec_hchk=""
      if [ -n "${F_host_check+x}" ] && [ -n "$F_host_check" ]; then
        case "$F_host_check" in
          0|1) _sec_hc_set=1; _sec_hchk="$F_host_check" ;;
          *)
            if wants_json_response; then
              json_body_err "INVALID_VALUE" "host_check must be 0 or 1"
            else
              echo "ERROR: host_check must be 0 or 1"
            fi
            exit 0 ;;
        esac
      fi
      _sec_ah_set=0; _sec_ahosts=""
      if [ -n "${F_allowed_hosts+x}" ]; then
        _sec_ah_set=1
        _sec_ahosts=$(printf '%s' "$F_allowed_hosts" | tr -cd 'A-Za-z0-9._,:-' | cut -c1-256)
      fi
      [ -f "$_sec_cfg" ] || install_config "$_sec_cfg" 2>/dev/null || true
      if [ ! -f "$_sec_cfg" ]; then
        if ! : > "$_sec_cfg" 2>/dev/null; then
          if wants_json_response; then json_body_err "WRITE_ERROR" "Cannot create boot.conf"; else echo "ERROR: Cannot create boot.conf"; fi
          exit 0
        fi
      fi
      # P36-06: the alert only when the policy really changes (a save of the form without a change, or of the host
      # check alone, is not a change); no key = the default 1
      _sec_old=$(sed -n "s/^[[:space:]]*UPDATE_REQUIRE_SIG=[\"']\{0,1\}\([^\"' 	#]*\).*\$/\1/p" "$_sec_cfg" 2>/dev/null | tail -n 1)
      case "$_sec_old" in 0|no|off|false) _sec_old=0 ;; *) _sec_old=1 ;; esac
      if ! rewrite_config "$_sec_cfg" UPDATE_REQUIRE_SIG "$_sec_req"; then
        if wants_json_response; then json_body_err "WRITE_ERROR" "Cannot write boot.conf"; else echo "ERROR: Cannot write boot.conf"; fi
        exit 0
      fi
      if [ "$_sec_hc_set" = 1 ]; then
        rewrite_config "$_sec_cfg" HTTPSD_HOST_CHECK "$_sec_hchk" || true
      fi
      if [ "$_sec_ah_set" = 1 ]; then
        rewrite_config "$_sec_cfg" HTTPSD_ALLOWED_HOSTS "\"$_sec_ahosts\"" || true
      fi
      if [ "$_sec_hc_set" = 1 ] || [ "$_sec_ah_set" = 1 ]; then
        command -v schedule_service_restart >/dev/null 2>&1 && schedule_service_restart /mnt/controlscripts/https-server 2
      fi
      _sec_kcnt=0
      for _sec_kd in "$_sec_vkeys" "$_sec_ckeys"; do
        [ -d "$_sec_kd" ] || continue
        for _sec_kf in "$_sec_kd"/*.pub; do
          [ -s "$_sec_kf" ] && _sec_kcnt=$((_sec_kcnt + 1))
        done
      done
      _sec_eff=0; [ "$_sec_req" = 1 ] && [ "$_sec_kcnt" -gt 0 ] && _sec_eff=1
      [ "$_sec_old" = "$_sec_req" ] || env -i PATH="$PATH" sh "${TC100_SECURITY_ALERT:-/mnt/scripts/security-alert.sh}" change update_policy </dev/null >/dev/null 2>&1 &	# P36-06
      if wants_json_response; then
        printf '{"ok":true,"status":"success","update_require_sig":%s,"sig_keys":%s,"effective":%s,"host_check":%s,"allowed_hosts":"%s"}\n' \
          "$_sec_req" "$_sec_kcnt" "$_sec_eff" "${_sec_hchk:-1}" "$_sec_ahosts"
      else
        echo "UPDATE_REQUIRE_SIG=$_sec_req (keys=$_sec_kcnt, effective=$_sec_eff)"
      fi
    ;;

    set_api_token)
      # R3: create (or replace) / revoke the read-only API token (scripts/api-token.sh). POST with the CSRF token only
      # (not in ACTION_GET_READS). The new token is in this answer once and nowhere else: not logged (the audit log
      # notes the command name only), not stored (only its SHA-256).
      . "${TC100_API_TOKEN_LIB:-/mnt/scripts/api-token.sh}"
      case "${F_op:-}" in
        create)
          if _at_new=$(api_token_create) && [ -n "$_at_new" ]; then
            if wants_json_response; then
              printf '{"ok":true,"status":"success","api_token":1,"token":"%s"}\n' "$_at_new"
            else
              echo "API token (shown once): $_at_new"
            fi
          else
            if wants_json_response; then json_body_err "WRITE_ERROR" "Cannot create the API token"; else echo "ERROR: Cannot create the API token"; fi
          fi
          [ -n "$_at_new" ] && env -i PATH="$PATH" sh "${TC100_SECURITY_ALERT:-/mnt/scripts/security-alert.sh}" change api_token_create </dev/null >/dev/null 2>&1 &	# P36-06
          _at_new="" ;;
        revoke)
          if api_token_revoke; then
            env -i PATH="$PATH" sh "${TC100_SECURITY_ALERT:-/mnt/scripts/security-alert.sh}" change api_token_revoke </dev/null >/dev/null 2>&1 &	# P36-06
            if wants_json_response; then printf '{"ok":true,"status":"success","api_token":0}\n'; else echo "API token revoked."; fi
          else
            if wants_json_response; then json_body_err "WRITE_ERROR" "Cannot revoke the API token"; else echo "ERROR: Cannot revoke the API token"; fi
          fi ;;
        *)
          if wants_json_response; then json_body_err "INVALID_VALUE" "op must be create or revoke"; else echo "ERROR: op must be create or revoke"; fi ;;
      esac
    ;;

    factory_reset)
      _fr_cfg="${TC100_CONFIG_DIR:-/mnt/config}"
      _fr_dist="${TC100_DIST_DIR:-$_fr_cfg}"
      _fr_no_reboot="${TC100_NO_REBOOT:-0}"
      _fr_confirm="${F_confirm:-}"
      case "$_fr_confirm" in
        RESET) ;;
        *)
          if wants_json_response; then
            json_body_err "CONFIRM_REQUIRED" "Type RESET to confirm factory reset."
          else
            echo "ERROR: Type RESET to confirm factory reset."
          fi
          exit 0 ;;
      esac
      case "${F_keep_wifi:-1}" in
        0|no|off|false) _fr_keep_wifi=0 ;;
        *) _fr_keep_wifi=1 ;;
      esac
      _fr_req_sig=0
      if [ -r "$_fr_cfg/boot.conf" ]; then
        _fr_sv=$(sed -n "s/^[[:space:]]*UPDATE_REQUIRE_SIG=[\"']\{0,1\}\([^\"' 	#]*\).*\$/\1/p" "$_fr_cfg/boot.conf" 2>/dev/null | tail -n 1)
        case "$_fr_sv" in ''|0|no|off|false) _fr_req_sig=0 ;; *) _fr_req_sig=1 ;; esac
      fi
      # Wipe user settings, credentials, TLS keys, and logs while keeping update-keys/ untouched
      for _fr_f in boot.conf mqtt.conf telegram.conf notify.conf ftp.conf rtspserver.conf rtsp.env \
                   daynight.conf isp_tune.conf motion.conf sound_detection.conf tamper.conf \
                   presence.conf recording.conf hostname.conf timezone.conf dns.conf network.conf \
                   pttvolume.conf webcontrols.conf ntp_srv.conf onvif.conf service_trim.conf \
                   frigate_live.conf awb.state user.pwd https-cert.pem https-key.pem https-cert-custom.pem https-key-custom.pem \
                   whep-cert.pem whep-key.pem api-token.hash .wizard3_done .wizard_done .boot-guard; do
        rm -f "$_fr_cfg/$_fr_f" 2>/dev/null || true
      done
      for _fr_d in presets restore-point autostart log; do
        rm -rf "$_fr_cfg/$_fr_d" 2>/dev/null || true
      done
      if [ "$_fr_keep_wifi" != 1 ]; then
        rm -f "$_fr_cfg/wpa_supplicant.conf" 2>/dev/null || true
        [ "$_fr_cfg" = "/mnt/config" ] && rm -f /mnt/wpa_supplicant.conf 2>/dev/null || true
      fi
      if [ -r "$_fr_dist/boot.conf.dist" ]; then
        cp "$_fr_dist/boot.conf.dist" "$_fr_cfg/boot.conf" 2>/dev/null || true
      fi
      if [ "$_fr_req_sig" = 1 ]; then
        [ -f "$_fr_cfg/boot.conf" ] || : > "$_fr_cfg/boot.conf"
        # the factory reset is half done here: a refused write must not end the request (no CFG_REFUSED_HOOK); the
        # boot.conf was just copied from the template, nobody else holds its lock in practice
        _fr_hook=$CFG_REFUSED_HOOK; CFG_REFUSED_HOOK=
        rewrite_config "$_fr_cfg/boot.conf" UPDATE_REQUIRE_SIG 1 2>/dev/null || true
        CFG_REFUSED_HOOK=$_fr_hook
      fi
      if command -v audit_log_event >/dev/null 2>&1; then
        audit_log_event "factory_reset" "keep_wifi=$_fr_keep_wifi"
      fi
      if [ "$_fr_no_reboot" != 1 ]; then
        ( sleep 2 && reboot ) >/dev/null 2>&1 &
      fi
      if wants_json_response; then
        printf '{"ok":true,"status":"success","keep_wifi":%s,"rebooting":%s,"message":"Factory reset applied."}\n' \
          "$_fr_keep_wifi" "$([ "$_fr_no_reboot" = 1 ] && echo 0 || echo 1)"
      else
        echo "Factory reset applied (keep_wifi=$_fr_keep_wifi)."
      fi
    ;;
  esac
