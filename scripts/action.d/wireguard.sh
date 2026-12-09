# shellcheck shell=sh
# action.cgi commands of the VPN (WireGuard) card (Settings -> Network; scripts/wireguard.sh does the work, rc7).
# Sourced by www/cgi-bin/action.cgi after its checks and helpers; F_* are the request fields.
#   wireguard_info       (read only) switch, address, port, the camera's PUBLIC key, the peers and their live counters
#   wireguard_save       wg_enable wg_address wg_port wg_mtu wg_public_host and peer 1 (the server the camera dials):
#                        wg_peer_name wg_peer_pubkey wg_peer_psk (empty: kept, "-": removed) wg_peer_allowed
#                        wg_peer_endpoint wg_peer_keepalive -> config/wireguard.conf (0600) after the full check, then
#                        the link is made again (on) or removed (off). A refused value writes nothing.
#   wireguard_add_phone  wg_name: a peer that dials the camera; the answer carries its .conf ONCE (keys made here, the
#                        phone's private key not kept)
#   wireguard_del_peer   wg_peer (2-8; peer 1 is edited by wireguard_save)
#   wireguard_newkey     a new camera key pair; the answer carries the new public key

  _wg_sh=/mnt/scripts/wireguard.sh
  _wg_c=/mnt/config/wireguard.conf

  case "$F_cmd" in

    wireguard_info)
      sh "$_wg_sh" info
    ;;

    wireguard_save)
      _wg_bad=
      # only the characters these settings can hold: a newline or a quote would add a key of its own
      for _wg_v in "${F_wg_enable:-}" "${F_wg_address:-}" "${F_wg_port:-}" "${F_wg_mtu:-}" "${F_wg_public_host:-}" \
                   "${F_wg_peer_name:-}" "${F_wg_peer_pubkey:-}" "${F_wg_peer_psk:-}" "${F_wg_peer_allowed:-}" \
                   "${F_wg_peer_endpoint:-}" "${F_wg_peer_keepalive:-}"; do
        case "$_wg_v" in *[!A-Za-z0-9+/=.:,\ _-]*) _wg_bad=1 ;; esac
      done
      _wg_en=0
      case "${F_wg_enable:-0}" in 1|on|true|yes) _wg_en=1 ;; esac
      _wg_t="$_wg_c.new.$$"
      if [ -n "$_wg_bad" ]; then
        json_body_err "INVALID_VALUE" "A VPN setting holds characters that are not allowed."
      else
        if [ -f "$_wg_c" ]; then cp -p "$_wg_c" "$_wg_t"; else ( umask 077; cp /mnt/config/wireguard.conf.dist "$_wg_t" ); fi
        chmod 600 "$_wg_t" 2>/dev/null
        set -- "WG_ENABLE=$_wg_en" "WG_ADDRESS=${F_wg_address:-10.99.0.2/24}" "WG_LISTEN_PORT=${F_wg_port:-51820}" \
          "WG_MTU=${F_wg_mtu:-1380}" "WG_PUBLIC_HOST=${F_wg_public_host:-}" "WG_PEER1_NAME=${F_wg_peer_name:-}" \
          "WG_PEER1_PUBKEY=${F_wg_peer_pubkey:-}" "WG_PEER1_ALLOWED=${F_wg_peer_allowed:-}" \
          "WG_PEER1_ENDPOINT=${F_wg_peer_endpoint:-}" "WG_PEER1_KEEPALIVE=${F_wg_peer_keepalive:-0}"
        case "${F_wg_peer_psk:-}" in
          '') ;;
          -) set -- "$@" "WG_PEER1_PSK=" ;;
          *) set -- "$@" "WG_PEER1_PSK=$F_wg_peer_psk" ;;
        esac
        if ! WG_CONF="$_wg_t" sh "$_wg_sh" set "$@" >/dev/null 2>&1; then
          rm -f "$_wg_t"
          json_body_err "WRITE_FAILED" "Cannot write config/wireguard.conf."
        elif ! _wg_why="$(sh "$_wg_sh" check "$_wg_t" 2>/dev/null)"; then
          rm -f "$_wg_t"
          json_body_err "INVALID_VALUE" "VPN settings refused (${_wg_why:-invalid})."
        elif mv -f "$_wg_t" "$_wg_c"; then
          sync
          if [ "$_wg_en" = 1 ]; then
            _wg_r="$(sh "$_wg_sh" restart 2>&1 | tail -n 1)"
          else
            _wg_r="$(sh "$_wg_sh" stop 2>&1 | tail -n 1)"
          fi
          json_body_ok "VPN settings saved. ${_wg_r}"
        else
          rm -f "$_wg_t"
          json_body_err "WRITE_FAILED" "Cannot write config/wireguard.conf (SD card?)."
        fi
      fi
    ;;

    wireguard_add_phone)
      if _wg_out="$(sh "$_wg_sh" add_phone "${F_wg_name:-phone}" 2>/tmp/wg-add.err)"; then
        printf '{"ok":true,"conf":"%s"}\n' "$(json_escape "$_wg_out")"
      else
        json_body_err "REFUSED" "No phone added: $(head -n 1 /tmp/wg-add.err 2>/dev/null)"
      fi
      _wg_out=; rm -f /tmp/wg-add.err
    ;;

    wireguard_del_peer)
      case "${F_wg_peer:-}" in
        [2-8]) if sh "$_wg_sh" del_peer "$F_wg_peer" >/dev/null 2>&1; then json_body_ok "Peer removed."
               else json_body_err "WRITE_FAILED" "Cannot write config/wireguard.conf."; fi ;;
        *) json_body_err "INVALID_VALUE" "Peer 2 to 8." ;;
      esac
    ;;

    wireguard_newkey)
      if _wg_out="$(sh "$_wg_sh" newkey 2>/dev/null)" && [ -n "$_wg_out" ]; then
        printf '{"ok":true,"public_key":"%s"}\n' "$(json_escape "$_wg_out")"
      else
        json_body_err "REFUSED" "No new key (wgctl missing?)."
      fi
    ;;

  esac
