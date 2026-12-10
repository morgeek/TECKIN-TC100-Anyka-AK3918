# shellcheck shell=sh
# action.cgi commands of the Fleet card (Settings -> System, P36-05, off by default: FLEET_ENABLE=0 in boot.conf).
# Sourced by www/cgi-bin/action.cgi after its checks and helpers; F_* are the request fields.
#   fleet_info    (read only) the switch, and when on the TC100 cameras of the network: one DNS-SD browse
#                 (bin/tc100-mdnsbrowse, the TXT records of tc100-mdnsd: firmware, load, uptime, Wi-Fi level), kept
#                 15 s in /tmp/fleet.json; this camera is marked "self"
#   fleet_save    fleet_enable (0/1) -> boot.conf FLEET_ENABLE
#   fleet_apply   fleet_do = present | away | night | update_check, fleet_ips = addresses (space separated) among
#                 those of the last browse, fleet_password = the web password of the other cameras (used for this
#                 request only, in the environment of tc100-fetch, never written or logged); empty = this camera's own
#                 web password (/mnt/config/user.pwd: the owner's cameras share one password, 2026-12-10). Per camera: this one runs
#                 the command here; another one is asked over HTTP like its own page does (its statusline for the
#                 CSRF token, then action.cgi presence_apply or update.cgi check). Answer: one result per address.

  _fl_cache=/tmp/fleet.json
  _fl_on() { [ "$(read_kv_config_value /mnt/config/boot.conf FLEET_ENABLE 0)" = 1 ]; }
  _fl_self() { ip -4 addr show wlan0 2>/dev/null | sed -n 's/.*inet \([0-9.]*\).*/\1/p' | head -n 1; }
  _fl_browse() {
    _fl_b=""
    for _fl_x in /tmp/tc100code/bin/tc100-mdnsbrowse /mnt/bin/tc100-mdnsbrowse; do [ -x "$_fl_x" ] && { _fl_b=$_fl_x; break; }; done
    [ -n "$_fl_b" ] || return 1
    _fl_age=999
    [ -s "$_fl_cache" ] && _fl_age=$(( $(date +%s) - $(date -r "$_fl_cache" +%s 2>/dev/null || echo 0) ))
    if [ "$_fl_age" -lt 0 ] || [ "$_fl_age" -ge 15 ]; then
      "$_fl_b" -t 1500 > "$_fl_cache.$$" 2>/dev/null && mv -f "$_fl_cache.$$" "$_fl_cache" || rm -f "$_fl_cache.$$"
    fi
    [ -s "$_fl_cache" ]
  }
  # the value of "name" in a one-line JSON object, digits and hex only (the CSRF token, "ok")
  _fl_jv() { printf '%s' "$1" | sed -n "s/.*\"$2\":\"\{0,1\}\([0-9A-Za-z]*\).*/\1/p" | head -n 1; }

  case "$F_cmd" in

    fleet_info)
      if ! _fl_on; then
        printf '{"ok":true,"enabled":false,"self":"","cameras":[]}\n'
      elif _fl_browse; then
        printf '{"ok":true,"enabled":true,"self":"%s","cameras":%s}\n' "$(_fl_self)" "$(head -c 16384 "$_fl_cache")"
      else
        json_body_err "UNAVAILABLE" "tc100-mdnsbrowse is missing or the network could not be asked."
      fi
    ;;

    fleet_save)
      _fl_en=0
      case "${F_fleet_enable:-0}" in 1|on|true|yes) _fl_en=1 ;; esac
      rewrite_config /mnt/config/boot.conf FLEET_ENABLE "$_fl_en" || config_write_failed
      rm -f "$_fl_cache"
      json_body_ok "Fleet $( [ "$_fl_en" = 1 ] && echo on || echo off )."
    ;;

    fleet_apply)
      _fl_pw="${F_fleet_password:-}"
      F_fleet_password=
      # [rc11] empty field: this camera's own web password (same password on every camera of the owner); read here, as
      # root, never sent to the page nor logged; only to the cameras of the last browse, as a typed one
      [ -n "$_fl_pw" ] || { [ -r /mnt/config/user.pwd ] && IFS= read -r _fl_pw < /mnt/config/user.pwd; } 2>/dev/null
      case "${F_fleet_do:-}" in present|away|night|privacy_on|privacy_off|update_check) ;; *) _fl_bad=do ;; esac
      # no control byte in the password (it goes into one header of tc100-fetch)
      case "$_fl_pw" in *[[:cntrl:]]*) _fl_bad=password ;; esac
      [ "${#_fl_pw}" -le 64 ] || _fl_bad=password
      case "${F_fleet_ips:-}" in ''|*[!0-9.\ ]*) _fl_bad=ips ;; esac
      if ! _fl_on; then
        json_body_err "DISABLED" "The fleet is off (Settings -> System -> Fleet)."
      elif [ -n "${_fl_bad:-}" ]; then
        json_body_err "INVALID_VALUE" "Fleet request refused ($_fl_bad)."
      elif ! _fl_browse; then
        json_body_err "UNAVAILABLE" "No list of cameras: search the network first."
      else
        _fl_me="$(_fl_self)"
        _fl_fetch=/mnt/bin/curl; [ -x "$_fl_fetch" ] || _fl_fetch=curl
        printf '{"ok":true,"results":['
        _fl_sep=; _fl_n=0
        for _fl_ip in $F_fleet_ips; do
          _fl_n=$((_fl_n + 1)); [ "$_fl_n" -le 32 ] || break
          _fl_ok=false; _fl_why=""
          # only an address of the last browse: never a request to a host the page names (no SSRF through this form)
          if ! grep -qF "\"ip\":\"$_fl_ip\"" "$_fl_cache" 2>/dev/null; then
            _fl_why="not in the list"
          elif [ "$_fl_ip" = "$_fl_me" ]; then
            case "$F_fleet_do" in
              update_check) sh /mnt/scripts/update-check.sh --force >/dev/null 2>&1 && _fl_ok=true || _fl_why="check failed" ;;
              privacy_on) /mnt/controlscripts/privacy start >/dev/null 2>&1 && { sh /mnt/scripts/presence-mode.sh manual >/dev/null 2>&1 || true; _fl_ok=true; } || _fl_why="refused" ;;
              privacy_off) /mnt/controlscripts/privacy stop >/dev/null 2>&1 && { sh /mnt/scripts/presence-mode.sh manual >/dev/null 2>&1 || true; _fl_ok=true; } || _fl_why="refused" ;;
              *) _fl_r="$(sh /mnt/scripts/presence-mode.sh apply "$F_fleet_do" 2>/dev/null)"
                 case "$_fl_r" in *'"ok":true'*) _fl_ok=true ;; *) _fl_why="refused" ;; esac ;;
            esac
          elif [ -z "$_fl_pw" ]; then
            _fl_why="password needed"
          else
            _fl_tmp="/tmp/fleet-st.$$"
            _fl_hc="$(TC100_FETCH_USER="root:$_fl_pw" "$_fl_fetch" -s -m 6 -o "$_fl_tmp" -w '%{http_code}' \
              "http://$_fl_ip/cgi-bin/statusline.cgi" 2>/dev/null)"
            _fl_tok="$(_fl_jv "$(head -c 8192 "$_fl_tmp" 2>/dev/null)" csrf_token)"
            rm -f "$_fl_tmp"
            if [ "$_fl_hc" = 401 ] || [ "$_fl_hc" = 403 ]; then
              _fl_why="password refused"
            elif [ "$_fl_hc" != 200 ]; then
              _fl_why="no answer"
            else
              case "$F_fleet_do" in
                update_check)
                  _fl_r="$(TC100_FETCH_USER="root:$_fl_pw" "$_fl_fetch" -s -m 40 -X POST ${_fl_tok:+-H "X-CSRF-Token: $_fl_tok"} \
                    "http://$_fl_ip/cgi-bin/update.cgi?cmd=check" 2>/dev/null | head -c 8192)" ;;
                privacy_on)
                  _fl_r="$(TC100_FETCH_USER="root:$_fl_pw" "$_fl_fetch" -s -m 15 -X POST ${_fl_tok:+-H "X-CSRF-Token: $_fl_tok"} \
                    "http://$_fl_ip/cgi-bin/scripts.cgi?cmd=start&script=privacy" 2>/dev/null | head -c 8192)"
                  # [rc10] scripts.cgi answers "Running script 'privacy'..." (HTML) after the start; a refused request
                  # (password, CSRF) answers JSON with "ok":false. The old "*running*" match never saw the capital R.
                  case "$_fl_r" in *"Running script 'privacy'"*) case "$_fl_r" in *rror*|*fail*) ;; *) _fl_r='{"ok":true}' ;; esac ;; esac ;;
                privacy_off)
                  _fl_r="$(TC100_FETCH_USER="root:$_fl_pw" "$_fl_fetch" -s -m 15 -X POST ${_fl_tok:+-H "X-CSRF-Token: $_fl_tok"} \
                    "http://$_fl_ip/cgi-bin/scripts.cgi?cmd=stop&script=privacy" 2>/dev/null | head -c 8192)"
                  # [rc10] scripts.cgi prints "OK" in its <pre> block when the stop succeeded
                  case "$_fl_r" in *"Stopping script 'privacy'"*OK*) _fl_r='{"ok":true}' ;; esac ;;
                *)
                  _fl_r="$(TC100_FETCH_USER="root:$_fl_pw" "$_fl_fetch" -s -m 15 ${_fl_tok:+-H "X-CSRF-Token: $_fl_tok"} \
                    -d "mode=$F_fleet_do" "http://$_fl_ip/cgi-bin/action.cgi?cmd=presence_apply&format=json" 2>/dev/null | head -c 8192)" ;;
              esac
              # [rc11] a 3.4.0 camera has no update.cgi check (answers unknown_command): say so rather than "refused"
              case "$_fl_r" in *'"ok":true'*|*'"ok": true'*) _fl_ok=true ;; '') _fl_why="no answer" ;; *unknown_command*) _fl_why="not in its firmware" ;; *) _fl_why="refused" ;; esac
            fi
          fi
          printf '%s{"ip":"%s","ok":%s,"why":"%s"}' "$_fl_sep" "$_fl_ip" "$_fl_ok" "$_fl_why"
          _fl_sep=,
        done
        printf ']}\n'
      fi
      _fl_pw=
    ;;

  esac
