# shellcheck shell=sh
# action.cgi commands: Network and Wi-Fi.
# Sourced by www/cgi-bin/action.cgi after its checks (rate limit, CSRF,
# audit log) and helpers; F_* are the request fields. Only the file of the
# requested command is read, so a request parses this file, not all of them.

  case "$F_cmd" in

    set_network)
      hostname=$(printf '%s' "${F_hostname}" | sed 's/[^a-zA-Z0-9-]//g')
      rtsp_port=$(sanitize_int_range "${F_rtsp_port}" 1 65535 554)
      telnet_port=$(sanitize_int_range "${F_telnet_port}" 1 65535 23)
      
      [ -n "$hostname" ] && hostname "$hostname" && echo "$hostname" > /mnt/config/hostname.conf
      
      _old_rtsp=$(LD_LIBRARY_PATH=/mnt/lib /mnt/bin/rwconf /mnt/config/rtspserver.conf r " " PORT 2>/dev/null)
      _old_telnet=$(LD_LIBRARY_PATH=/mnt/lib /mnt/bin/rwconf /mnt/config/telnetd.conf r " " TELNET_PORT 2>/dev/null)
      /mnt/bin/rwconf /mnt/config/rtspserver.conf w " " PORT "$rtsp_port" || config_write_failed
      /mnt/bin/rwconf /mnt/config/telnetd.conf w " " TELNET_PORT "$telnet_port" || config_write_failed

      # a service restarts only when its port changed (the host name applies at once)
      _net_msg="Network settings updated."
      if [ "$_old_rtsp" != "$rtsp_port" ]; then
        schedule_rtsp_restart
        _net_msg="$_net_msg RTSP restarts on port $rtsp_port."
      fi
      if [ "$_old_telnet" != "$telnet_port" ] && [ -n "$(/mnt/controlscripts/telnet-server status 2>/dev/null)" ]; then
        schedule_service_restart /mnt/controlscripts/telnet-server 2
        _net_msg="$_net_msg Telnet restarts on port $telnet_port."
      fi
      if wants_json_response; then
        json_body_ok "$_net_msg"
      else
        echo "$_net_msg<br/>"
      fi
    ;;

    conf_dns)
        # Validate: must be empty or a dotted-quad IPv4 address
        validate_ip_or_empty() {
            addr="$1"
            [ -z "$addr" ] && return 0
            case "$addr" in *[!0-9.]*|.*|*.|*..*) return 1 ;; esac
            _vio_oifs="$IFS"; IFS='.'; set -f; set -- $addr; set +f; IFS="$_vio_oifs"
            [ $# -eq 4 ] || return 1
            for _vio_o in "$1" "$2" "$3" "$4"; do
                case "$_vio_o" in ''|????*) return 1 ;; 0) ;; 0*) return 1 ;; esac
                [ "$_vio_o" -ge 0 ] && [ "$_vio_o" -le 255 ] || return 1
            done
        }
        dns_primary="$F_dns_primary"
        dns_secondary="$F_dns_secondary"
        if ! validate_ip_or_empty "$dns_primary"; then
            if wants_json_response; then
              json_body_err "INVALID_DNS" "Invalid primary DNS address: $dns_primary"
            else
              log_event "error" "network" "Invalid primary DNS address: $dns_primary"
              echo "ERROR: invalid primary DNS address '$dns_primary'"
            fi
        elif ! validate_ip_or_empty "$dns_secondary"; then
            if wants_json_response; then
              json_body_err "INVALID_DNS" "Invalid secondary DNS address: $dns_secondary"
            else
              log_event "error" "network" "Invalid secondary DNS address: $dns_secondary"
              echo "ERROR: invalid secondary DNS address '$dns_secondary'"
            fi
        else
            rewrite_config /mnt/config/dns.conf DNS_PRIMARY "$dns_primary"
            rewrite_config /mnt/config/dns.conf DNS_SECONDARY "$dns_secondary"
            # Apply at once (resolv.conf and the lease hook); net-apply does not touch the address or the routes
            if [ -f /mnt/v3/linux66-sd/net-apply ]; then
                sh /mnt/v3/linux66-sd/net-apply dnsonly </dev/null >/dev/null 2>&1
            else
                {
                    [ -n "$dns_primary" ] && echo "nameserver $dns_primary"
                    [ -n "$dns_secondary" ] && echo "nameserver $dns_secondary"
                } > /etc/resolv.conf
            fi
            if wants_json_response; then
              json_body_ok "DNS updated and applied. Primary: ${dns_primary:-none} Secondary: ${dns_secondary:-none}."
            else
              echo "DNS updated. Primary: ${dns_primary:-none} Secondary: ${dns_secondary:-none}. Reboot to make permanent."
            fi
        fi
    ;;

    conf_static_ip)
        validate_ip_or_empty() {
            addr="$1"
            [ -z "$addr" ] && return 0
            case "$addr" in *[!0-9.]*|.*|*.|*..*) return 1 ;; esac
            _vio_oifs="$IFS"; IFS='.'; set -f; set -- $addr; set +f; IFS="$_vio_oifs"
            [ $# -eq 4 ] || return 1
            for _vio_o in "$1" "$2" "$3" "$4"; do
                case "$_vio_o" in ''|????*) return 1 ;; 0) ;; 0*) return 1 ;; esac
                [ "$_vio_o" -ge 0 ] && [ "$_vio_o" -le 255 ] || return 1
            done
        }
        ip_mode="$F_ip_mode"
        static_ip="$F_static_ip"
        static_netmask="$F_static_netmask"
        static_gateway="$F_static_gateway"
        case "$ip_mode" in
            static|dhcp) ;;
            *) ip_mode="dhcp" ;;
        esac
        if [ "$ip_mode" = "static" ]; then
            if [ -z "$static_ip" ] || ! validate_ip_or_empty "$static_ip"; then
                log_event "error" "network" "Invalid static IP address: $static_ip"
                echo "ERROR: invalid static IP '$static_ip'"
            elif ! validate_ip_or_empty "$static_netmask"; then
                log_event "error" "network" "Invalid netmask: $static_netmask"
                echo "ERROR: invalid netmask '$static_netmask'"
            elif ! validate_ip_or_empty "$static_gateway"; then
                log_event "error" "network" "Invalid gateway: $static_gateway"
                echo "ERROR: invalid gateway '$static_gateway'"
            else
                install_config /mnt/config/network.conf
                rewrite_config /mnt/config/network.conf IP_MODE "static"
                rewrite_config /mnt/config/network.conf STATIC_IP "$static_ip"
                rewrite_config /mnt/config/network.conf STATIC_NETMASK "${static_netmask:-255.255.255.0}"
                rewrite_config /mnt/config/network.conf STATIC_GATEWAY "$static_gateway"
                echo "Static IP saved: $static_ip / ${static_netmask:-255.255.255.0} gateway ${static_gateway:-none}. Reboot to apply."
            fi
        else
            install_config /mnt/config/network.conf
            rewrite_config /mnt/config/network.conf IP_MODE "dhcp"
            echo "DHCP mode saved. Reboot to apply."
        fi
    ;;

    wifi_scan)
        if wants_json_response; then
          json_body_err "FORMAT_NOT_SUPPORTED" "wifi_scan command does not support JSON format"
        else
          scan_out=""
          command -v iwlist >/dev/null 2>&1 && scan_out="$(iwlist wlan0 scan 2>/dev/null)"
          # Linux 6.6 has no wireless-tools: same text shape from iw, or from wpa_supplicant's own scan
          if [ -z "$scan_out" ] && command -v iw >/dev/null 2>&1; then
              scan_out="$(iw dev wlan0 scan 2>/dev/null | awk '
                  /^BSS / { if (n++) print ""; print "Cell " n " - Address: " substr($2, 1, 17); print "Encryption key:off" }
                  /^[ \t]*signal:/ { print "Signal level=" $2 }
                  /^[ \t]*SSID:/ { s = $0; sub(/^[ \t]*SSID: ?/, "", s); print "ESSID:\"" s "\"" }
                  /^[ \t]*(RSN|WPA):|capability:.*Privacy/ { print "Encryption key:on" }')"
          fi
          if [ -z "$scan_out" ] && command -v wpa_cli >/dev/null 2>&1; then
              wpa_cli -i wlan0 scan >/dev/null 2>&1; sleep 4
              scan_out="$(wpa_cli -i wlan0 scan_results 2>/dev/null | awk -F'\t' 'NR > 1 && NF >= 4 {
                  print "Cell " NR " - Address: " $1; print "Signal level=" $3
                  print ($4 ~ /WPA|WEP|RSN|SAE/) ? "Encryption key:on" : "Encryption key:off"; print "ESSID:\"" $5 "\"" }')"
          fi
          if [ -z "$scan_out" ]; then
              echo "<p class='help'>Scan failed or no results. Ensure WiFi is up.</p>"
          else
              # SSIDs come from any neighbour: HTML-escaped before display.
              rows="$(printf '%s\n' "$scan_out" | awk '
                  function esc(t) { gsub(/&/, "\\&amp;", t); gsub(/</, "\\&lt;", t); gsub(/>/, "\\&gt;", t); gsub(/"/, "\\&quot;", t); gsub(/\047/, "\\&#39;", t); return t }
                  function row() {
                      sub(/\.[0-9]*$/, "", rssi)	# R20-U6: dBm without decimals (iw prints -54.00)
                      name = (ssid == "") ? "(hidden)" : esc(ssid)
                      printf "<tr class=\"wifi-pick\" data-ssid=\"%s\"><td>%s</td><td>%s</td><td>%s</td></tr>\n", (ssid == "" ? "" : esc(ssid)), name, (rssi != "" ? esc(rssi) : "n/a"), enc
                  }
                  /Cell [0-9]+ - Address:/ {
                      if (ssid != "" || rssi != "") row()
                      ssid = ""; rssi = ""; enc = "No"
                  }
                  /ESSID:/ {
                      n = split($0, a, "\""); ssid = (n >= 2) ? a[2] : ""
                  }
                  /Encryption key:on/  { enc = "Yes" }
                  /Encryption key:off/ { enc = "No"  }
                  /Signal level=/ {
                      sub(/.*Signal level=/, ""); sub(/[[:space:]].*/, ""); rssi = $0
                  }
                  /Extra:rssi=/ {
                      sub(/.*Extra:rssi=/, ""); sub(/[[:space:]].*/, ""); rssi = $0
                  }
                  END { if (rssi != "" || ssid != "") row() }
              ')"
              if [ -z "$rows" ]; then
                  echo "<p class='help'>No networks found.</p>"
              else
                  printf "<table class='table is-fullwidth is-hoverable is-size-7'><thead><tr><th>SSID</th><th>Signal (dBm)</th><th>Encrypted</th></tr></thead><tbody>%s</tbody></table>\n" "$rows"
              fi
          fi
        fi
    ;;

    nvr_latency)
      # item 43: is the camera or the Wi-Fi to blame? 10 pings to the recorder: the host given (host=), else the
      # Frigate address of Settings, else REC_CLIENT, else the router. Loss, RTT min / average / max and the jitter
      # (mean difference between successive RTTs, as RFC 3550)
      _nl_h="${F_host}"
      if [ -z "$_nl_h" ] && [ -r /mnt/config/frigate_live.conf ]; then
        while IFS= read -r _nl_l || [ -n "$_nl_l" ]; do
          case "$_nl_l" in FRIGATE_URL=*) _nl_u="${_nl_l#FRIGATE_URL=}"; _nl_h="${_nl_u#*://}"; _nl_h="${_nl_h%%[:/]*}"; break ;; esac
        done < /mnt/config/frigate_live.conf
      fi
      if [ -z "$_nl_h" ] && [ -r /mnt/config/boot.conf ]; then
        while IFS= read -r _nl_l || [ -n "$_nl_l" ]; do
          case "$_nl_l" in REC_CLIENT=*) _nl_h="${_nl_l#REC_CLIENT=}"; _nl_h="${_nl_h#\"}"; _nl_h="${_nl_h%\"}"; break ;; esac
        done < /mnt/config/boot.conf
      fi
      [ -n "$_nl_h" ] || _nl_h="$(ip route 2>/dev/null | sed -n 's/^default via \([0-9.]*\).*/\1/p' | head -n 1)"
      case "$_nl_h" in ''|*[!A-Za-z0-9.-]*|-*) json_body_err "INVALID_HOST" "No recorder address (set the Frigate address in Settings, or give host=)"; exit 0 ;; esac
      [ ${#_nl_h} -le 253 ] || { json_body_err "INVALID_HOST" "Host name too long"; exit 0; }
      _nl_out="$(ping -c 10 -i 0.2 -W 1 "$_nl_h" 2>/dev/null || ping -c 10 -W 1 "$_nl_h" 2>/dev/null)"
      printf '%s\n' "$_nl_out" | awk -v h="$_nl_h" '
        /bytes from/ { for (i = 1; i <= NF; i++) if ($i ~ /^time=/) { t = substr($i, 6) + 0; n++; s += t
                         if (n == 1 || t < mn) mn = t; if (t > mx) mx = t; if (n > 1) { d = t - p; if (d < 0) d = -d; j += d }; p = t } }
        END { loss = 100 - n * 10; if (loss < 0) loss = 0
              printf "{\"ok\":true,\"host\":\"%s\",\"sent\":10,\"received\":%d,\"loss_pct\":%d", h, n, loss
              jt = 0; if (n > 1) jt = j / (n - 1)	# (a ">" in printf arguments is an output redirection)
              if (n) printf ",\"min_ms\":%.1f,\"avg_ms\":%.1f,\"max_ms\":%.1f,\"jitter_ms\":%.1f", mn, s / n, mx, jt
              print "}" }'
    ;;

    wifi_rescue_info)
        # The rescue access point (scripts/wifi-rescue.sh): on (WIFI_RESCUE, its one switch), up now, its name and password.
        _wr="$(sh /mnt/scripts/wifi-rescue.sh status 2>/dev/null)"
        _wr_on=0; ( . /mnt/scripts/service-switch.sh && svc_on wifi-rescue ) 2>/dev/null && _wr_on=1
        _wr_ap=0; _wr_ssid=""; _wr_psk_val=""
        _wr_nl='
'
        _wr_oifs="$IFS"; IFS="$_wr_nl"; set -f
        for _wr_l in $_wr; do
          case "$_wr_l" in
            ap=*) _wr_ap="${_wr_l#ap=}" ;;
            ssid=*) [ -z "$_wr_ssid" ] && _wr_ssid="${_wr_l#ssid=}" ;;
            psk=*) [ -z "$_wr_psk_val" ] && _wr_psk_val="${_wr_l#psk=}" ;;
          esac
        done
        set +f; IFS="$_wr_oifs"
        case "$_wr_ap" in 1) ;; *) _wr_ap=0 ;; esac
        case "$_wr_ssid$_wr_psk_val" in
          *\"*|*\\*|*[[:cntrl:]]*)
            _wr_ssid="$(printf '%s' "$_wr_ssid" | awk '{ gsub(/[\\"]/, ""); gsub(/[\001-\037]/, ""); printf "%s", $0 }')"
            _wr_psk_val="$(printf '%s' "$_wr_psk_val" | awk '{ gsub(/[\\"]/, ""); gsub(/[\001-\037]/, ""); printf "%s", $0 }')" ;;
        esac
        # audit W6: the password only on request (reveal=1) with the page's CSRF token: a read-only GET any script of
        # the page could make no longer carries it
        _wr_psk=""; _wr_set=0; [ -n "$_wr_psk_val" ] && _wr_set=1
        if [ "${F_reveal}" = 1 ]; then csrf_check; _wr_psk="$_wr_psk_val"; fi
        printf '{"status":"success","enabled":%s,"ap":%s,"ssid":"%s","psk":"%s","psk_set":%s,"address":"10.42.0.1"}\n' \
            "$_wr_on" "$_wr_ap" "$_wr_ssid" "$_wr_psk" "$_wr_set"
    ;;

    wifi_country_info)
        # The country whose Wi-Fi rules the radio follows (boot.conf WIFI_COUNTRY, scripts/wifi-country.sh): the
        # setting, what the kernel applies now ("00" = world rules) and whether the rules database is there.
        _wc="$(sh /mnt/scripts/wifi-country.sh status 2>/dev/null)"
        _wc_cfg=""; _wc_eff=""; _wc_db=0
        _wc_nl='
'
        _wc_oifs="$IFS"; IFS="$_wc_nl"; set -f
        for _wc_l in $_wc; do
          case "$_wc_l" in
            configured=*) _wc_tmp="${_wc_l#configured=}"; case "$_wc_tmp" in *[!0-9A-Z]*) ;; *) [ -z "$_wc_cfg" ] && _wc_cfg="$_wc_tmp" ;; esac ;;
            effective=*) _wc_tmp="${_wc_l#effective=}"; case "$_wc_tmp" in *[!0-9A-Z]*) ;; *) [ -z "$_wc_eff" ] && _wc_eff="$_wc_tmp" ;; esac ;;
            regdb=1) _wc_db=1 ;;
          esac
        done
        set +f; IFS="$_wc_oifs"
        printf '{"status":"success","country":"%s","effective":"%s","regdb":%s}\n' \
            "$_wc_cfg" "$_wc_eff" "$_wc_db"
    ;;

    wifi_set_country)
        # Saved in boot.conf (its one source) and applied at once by scripts/wifi-country.sh, without reconnecting.
        _wc_new="$(printf '%s' "${F_country:-}" | tr 'a-z' 'A-Z')"
        case "$_wc_new" in
            ''|[A-Z][A-Z])
                install_config /mnt/config/boot.conf
                if rewrite_config /mnt/config/boot.conf WIFI_COUNTRY "$_wc_new"; then
                    ( sh /mnt/scripts/wifi-country.sh apply </dev/null >/dev/null 2>&1 & )
                    json_body_ok "Wi-Fi country: ${_wc_new:-world rules}"
                else
                    json_body_err "WRITE_ERROR" "Cannot write boot.conf"
                fi ;;
            *) json_body_err "INVALID_COUNTRY" "A two-letter country code (ISO 3166), or empty for the world rules" ;;
        esac
    ;;

    wifi_get_ssid)
        # Ask the interface, not a file. The camera often carries no
        # wpa_supplicant.conf at all (the firmware holds credentials in flash),
        # and after a wpa_cli reconfigure the file can disagree with the network
        # actually joined. Files are only a last resort.
        _ssid=""
        if command -v wpa_cli >/dev/null 2>&1; then
            # Take the ssid line only — `wpa_cli status` also prints `passphrase=`.
            _ssid="$(wpa_cli -i wlan0 status 2>/dev/null | awk '/^ssid=/ { print substr($0, 6); exit }')"
        fi
        if [ -z "$_ssid" ] && command -v iw >/dev/null 2>&1; then
            _ssid="$(iw dev wlan0 link 2>/dev/null | awk '/^[ \t]*SSID:/ { sub(/^[ \t]*SSID: ?/, ""); print; exit }')"
        fi
        if [ -z "$_ssid" ] && command -v iwconfig >/dev/null 2>&1; then
            _ssid="$(iwconfig wlan0 2>/dev/null | awk -F'"' '/ESSID:"/ { print $2; exit }')"
        fi
        if [ -z "$_ssid" ]; then
            for _wpa_conf in "$WIFI_CONFIG_PATH" /mnt/config/wpa_supplicant.conf /etc/wpa_supplicant.conf; do
                [ -r "$_wpa_conf" ] || continue
                while IFS= read -r _wl || [ -n "$_wl" ]; do
                    while :; do case "$_wl" in ' '*|'	'*) _wl="${_wl#?}" ;; *) break ;; esac; done
                    case "$_wl" in
                        ssid=\"*) _ssid="${_wl#ssid=\"}"; _ssid="${_ssid%%\"*}"; break ;;
                        ssid=*) _ssid="${_wl#ssid=}"; break ;;
                    esac
                done < "$_wpa_conf"
                [ -n "$_ssid" ] && break
            done
        fi
        case "$_ssid" in
            *\\*|*\"*) _ssid_safe="$(printf '%s' "$_ssid" | sed 's/\\/\\\\/g; s/"/\\"/g')" ;;
            *) _ssid_safe="$_ssid" ;;
        esac
        printf '{"status":"success","ssid":"%s"}\n' "$_ssid_safe"
    ;;

    wifi_networks_info)
        # The saved networks in order of preference, never their passwords (scripts/wifi-networks.sh). "connected" comes
        # from wpa_supplicant: the place of its current id in its own list (file order; the ids do not restart at 0).
        _wn_c=/mnt/config/wpa_supplicant.conf; [ -r "$_wn_c" ] || _wn_c=/etc/wpa_supplicant.conf
        _wn_id="$(wpa_cli -i wlan0 status 2>/dev/null | awk -F= '$1 == "id" { i = $2 } $0 == "wpa_state=COMPLETED" { ok = 1 } END { if (ok) print i }')"
        [ -n "$_wn_id" ] && _wn_id="$(wpa_cli -i wlan0 list_networks 2>/dev/null | awk -F'\t' -v id="$_wn_id" '$1 ~ /^[0-9]+$/ { if ($1 == id) { print n + 0; exit }; n++ }')"
        _wn_l="$(sh /mnt/scripts/wifi-networks.sh list "$_wn_c" "$_wn_id" 2>/dev/null)"
        printf '{"status":"success","max":4,"networks":%s}\n' "${_wn_l:-[]}"
    ;;

    wifi_network_add|wifi_network_first|wifi_network_up|wifi_network_del)
        _wn_c=/mnt/config/wpa_supplicant.conf; _wn_op="${F_cmd#wifi_network_}"
        case "${F_ssid:-}${F_psk:-}" in
            *\"*|*\\*|*[[:cntrl:]]*) json_body_err "INVALID_CHARS" "The network name and the password cannot contain a double quote or a backslash"; exit 0 ;;
        esac
        [ -n "${F_ssid:-}" ] && [ "$(printf '%s' "$F_ssid" | wc -c)" -le 32 ] || { json_body_err "INVALID_SSID" "SSID must be 1-32 characters"; exit 0; }
        if [ "$_wn_op" = add ]; then
            _wn_pl="$(printf '%s' "${F_psk:-}" | wc -c)"
            [ "$_wn_pl" -ge 8 ] && [ "$_wn_pl" -le 63 ] || { json_body_err "INVALID_PSK" "The password must be 8 to 63 characters."; exit 0; }
        fi
        [ -f "$_wn_c" ] || { [ -f /etc/wpa_supplicant.conf ] && ( umask 077; cp /etc/wpa_supplicant.conf "$_wn_c" ); }
        # the lock of the Wi-Fi save, the wizard and the QR code: see wifi_set_config
        if command -v cfg_lock >/dev/null 2>&1 && ! cfg_lock "$_wn_c"; then
            json_body_err "CONFIG_BUSY" "The Wi-Fi settings are being changed by another action (a QR code, for example). Nothing was written; try again in a few seconds."
            exit 0
        fi
        if [ "$_wn_op" = add ]; then
            _wn_t="/tmp/wifi-net.$$"
            ( umask 077; printf '%s\n%s\n' "$F_ssid" "$F_psk" > "$_wn_t" )
            sh /mnt/scripts/wifi-networks.sh add "$_wn_c" "$_wn_t"; _wn_rc=$?
            rm -f "$_wn_t"
        else
            sh /mnt/scripts/wifi-networks.sh "$_wn_op" "$_wn_c" "${F_n:-}" "$F_ssid"; _wn_rc=$?
        fi
        command -v cfg_unlock >/dev/null 2>&1 && cfg_unlock "$_wn_c"
        case "$_wn_rc" in
            0)  ( sh /mnt/v3/linux66-sd/wifi-apply 2 </dev/null >/dev/null 2>&1 & )
                json_body_ok "Wi-Fi networks saved. The camera is reconnecting…" ;;
            3) json_body_err "OUT_OF_DATE" "The list has changed. Nothing was written; reload the page." ;;
            4) json_body_err "TOO_MANY" "Four networks at most. Delete one first." ;;
            5) json_body_err "LAST_NETWORK" "The last network cannot be deleted." ;;
            *) json_body_err "WRITE_ERROR" "Failed to write WiFi configuration" ;;
        esac
    ;;

    wifi_set_config)
        # Must be the very path autorun.sh passes to `wpa_supplicant -c`, or
        # `wpa_cli reconfigure` below re-reads the old file and the change is
        # silently discarded — and the new one is never used at boot either.
        _wpa_conf="$WIFI_CONFIG_PATH"
        _wifi66=0
        if [ -f /mnt/v3/linux66-sd/wifi-apply ] && [ -x /usr/sbin/httpd ]; then
            # Linux 6.6: the boot reads config/wpa_supplicant.conf (kept in the flash settings or on the card)
            _wifi66=1
            _wpa_conf=/mnt/config/wpa_supplicant.conf
            [ -f "$_wpa_conf" ] || { [ -f /etc/wpa_supplicant.conf ] && cp /etc/wpa_supplicant.conf "$_wpa_conf"; }
        fi
        # A quote or a backslash cannot be written in wpa_supplicant.conf (or wifi.txt): refused, not stripped
        # (a stripped password would silently differ from the one typed).
        case "${F_ssid:-}${F_psk:-}" in
            *\"*|*\\*) json_body_err "INVALID_CHARS" "The network name and the password cannot contain a double quote or a backslash"; exit 0 ;;
        esac
        _ssid="$(printf '%s' "${F_ssid:-}" | cut -c1-32)"
        _psk="$(printf '%s' "${F_psk:-}" | cut -c1-63)"
        _ssid_len="$(printf '%s' "$_ssid" | wc -c)"
        _psk_len="$(printf '%s' "$_psk" | wc -c)"
        if [ "$_ssid_len" -lt 1 ]; then
            json_body_err "INVALID_SSID" "SSID must be 1-32 characters"
        elif [ "$_psk_len" -lt 8 ]; then
            json_body_err "INVALID_PSK" "PSK must be at least 8 characters"
        else
            # scripts/wifi-txt.sh writes the new network first and keeps the
            # ones already in the file as a fallback (priority 1): a wrong
            # password does not take the camera off the network it was on.
            # the credentials file is private (umask 077, in a subshell: the caller's umask is unchanged)
            _wd="/tmp/wifi-set.$$"
            ( umask 077; mkdir -p "$_wd" && printf 'SSID=%s\nPASSWORD=%s\n' "$_ssid" "$_psk" > "$_wd/wifi.txt" )
            # the same lock on wpa_supplicant.conf as the QR apply and its rollback (scripts/qr-wifi.sh) take: the two
            # never interleave. Busy after the bounded wait = nothing written, and the page is told (never a silent drop).
            _wlk=0
            if command -v cfg_lock >/dev/null 2>&1; then
                if ! cfg_lock "$_wpa_conf"; then
                    rm -rf "$_wd"
                    json_body_err "CONFIG_BUSY" "The Wi-Fi settings are being changed by another action (a QR code, for example). Nothing was written; try again in a few seconds."
                    exit 0
                fi
                _wlk=1
            fi
            if ! sh /mnt/scripts/wifi-txt.sh apply "$_wd/wifi.txt" "$_wpa_conf" /etc/jffs2/anyka_cfg.ini >/dev/null 2>&1; then
                [ "$_wlk" = 1 ] && cfg_unlock "$_wpa_conf"
                rm -rf "$_wd"
                json_body_err "WRITE_ERROR" "Failed to write WiFi configuration"
                exit 0
            fi
            [ "$_wlk" = 1 ] && cfg_unlock "$_wpa_conf"
            rm -rf "$_wd"
            if [ "$_wifi66" = 1 ]; then
                ( sh /mnt/v3/linux66-sd/wifi-apply 2 </dev/null >/dev/null 2>&1 & )
            else
                command -v wpa_cli >/dev/null 2>&1 && wpa_cli -i wlan0 reconfigure >/dev/null 2>&1 || true
            fi
            json_body_ok "WiFi configuration updated for SSID: $_ssid. Reconnecting..."
        fi
    ;;
  esac
