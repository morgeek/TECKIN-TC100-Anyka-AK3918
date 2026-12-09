#!/bin/sh
# wireguard.sh — the WireGuard VPN of the camera (rc7, docs/linux-port/upgrade-3.5/wireguard.md). One settings file,
# config/wireguard.conf (0600, WG_ENABLE=0 by default: nothing runs). The link and the keys go through bin/wgctl
# (src/wgctl); the address, the MTU and "up" through busybox ip. Needs the 6.18 kernel (CONFIG_WIREGUARD=y).
#
#   check FILE        validate a settings file (config-transaction.sh, the web page): "ok" or the reason, exit 1
#   enabled           exit 0 when WG_ENABLE=1
#   start [boot]      bring wg0 up (key made on the first start); "boot": waits in the background for a set clock
#   stop              remove wg0
#   restart           stop, then start when enabled
#   status            exit 0 when wg0 is up
#   info              JSON for Settings -> Network -> VPN (never a private key)
#   pubkey            the camera's public key
#   newkey            a new camera key pair (every peer has to learn the new public key)
#   add_phone NAME    a new peer (2-8) that dials the camera: its keys are made here, its .conf is printed ONCE on standard
#                     output (the phone's private key is not kept), the settings file gets its public key and a /32
#   del_peer N        clear peer N (1-8)
#
# Environment for the tests: WG_CONF (settings), WGCTL (the helper), WG_IP (ip command), WG_CLOCK_MIN (epoch seconds
# a clock must pass, default 2025-01-01), WG_LANIP (the LAN address of the camera).

CONF=${WG_CONF:-/mnt/config/wireguard.conf}
DIST=${WG_DIST:-/mnt/config/wireguard.conf.dist}
IPCMD=${WG_IP:-ip}
CLOCK_MIN=${WG_CLOCK_MIN:-1735689600}
PIDFILE=${WG_PIDFILE:-/var/run/wireguard-wait.pid}

wgctl_bin() {
  if [ -n "${WGCTL:-}" ]; then printf '%s' "$WGCTL"; return 0; fi
  for _w in /tmp/tc100code/bin/wgctl /mnt/bin/wgctl; do [ -x "$_w" ] && { printf '%s' "$_w"; return 0; }; done
  return 1
}

log() { logger -t wireguard "$*" 2>/dev/null || true; }

# load FILE: WG_* variables (values never evaluated; one pair of quotes removed; unknown keys ignored)
load() {
  WG_ENABLE=0; WG_ADDRESS=10.99.0.2/24; WG_LISTEN_PORT=51820; WG_MTU=1380; WG_PRIVATE_KEY=; WG_PUBLIC_HOST=; WG_IFACE=wg0
  _i=1
  while [ $_i -le 8 ]; do
    eval "WG_PEER${_i}_NAME= WG_PEER${_i}_PUBKEY= WG_PEER${_i}_PSK= WG_PEER${_i}_ALLOWED= WG_PEER${_i}_ENDPOINT= WG_PEER${_i}_KEEPALIVE=0"
    _i=$((_i + 1))
  done
  [ -r "$1" ] || return 1
  while IFS= read -r _l || [ -n "$_l" ]; do
    case "$_l" in '#'*|'') continue ;; esac
    _k=${_l%%=*}; [ "$_k" != "$_l" ] || continue
    _v=${_l#*=}
    case "$_v" in \"*\") _v=${_v#\"}; _v=${_v%\"} ;; \'*\') _v=${_v#\'}; _v=${_v%\'} ;; esac
    case "$_k" in
      WG_ENABLE|WG_ADDRESS|WG_LISTEN_PORT|WG_MTU|WG_PRIVATE_KEY|WG_PUBLIC_HOST|WG_IFACE) eval "$_k=\$_v" ;;
      WG_PEER[1-8]_NAME|WG_PEER[1-8]_PUBKEY|WG_PEER[1-8]_PSK|WG_PEER[1-8]_ALLOWED|WG_PEER[1-8]_ENDPOINT|WG_PEER[1-8]_KEEPALIVE)
        eval "$_k=\$_v" ;;
    esac
  done < "$1"
  return 0
}

is_on() { case "$1" in 1|true|yes|on) return 0 ;; esac; return 1; }

# a.b.c.d/n with 0..255 parts and n in [$2, 32]
cidr_ok() {
  printf '%s\n' "$1" | awk -F'[./]' -v lo="${2:-0}" 'NF != 5 { exit 1 }
    { for (i = 1; i <= 4; i++) if ($i !~ /^[0-9]+$/ || $i > 255) exit 1
      if ($5 !~ /^[0-9]+$/ || $5 < lo || $5 > 32) exit 1 }'
}

# check FILE -> "ok" or the reason (exit 1)
check() {
  [ -r "$1" ] || { echo "unreadable"; return 1; }
  load "$1"
  case "$WG_ENABLE" in 0|1) ;; *) echo "WG_ENABLE"; return 1 ;; esac
  cidr_ok "$WG_ADDRESS" 8 || { echo "WG_ADDRESS"; return 1; }
  case "$WG_MTU" in ''|*[!0-9]*) echo "WG_MTU"; return 1 ;; esac
  [ "$WG_MTU" -ge 1280 ] && [ "$WG_MTU" -le 1420 ] || { echo "WG_MTU"; return 1; }
  case "$WG_PUBLIC_HOST" in *[!A-Za-z0-9.-]*) echo "WG_PUBLIC_HOST"; return 1 ;; esac
  _i=1
  while [ $_i -le 8 ]; do
    eval "_n=\$WG_PEER${_i}_NAME; _e=\$WG_PEER${_i}_ENDPOINT; _a=\$WG_PEER${_i}_ALLOWED"
    case "$_n" in *[!A-Za-z0-9\ ._-]*) echo "WG_PEER${_i}_NAME"; return 1 ;; esac
    [ ${#_n} -le 32 ] || { echo "WG_PEER${_i}_NAME"; return 1; }
    case "$_e" in *[!A-Za-z0-9.:-]*) echo "WG_PEER${_i}_ENDPOINT"; return 1 ;; esac
    for _c in $(printf '%s' "$_a" | tr ',' ' '); do cidr_ok "$_c" 0 || { echo "WG_PEER${_i}_ALLOWED"; return 1; }; done
    _i=$((_i + 1))
  done
  # keys, ports, keep-alives and the peer table: the helper's own parser, the one that will load it
  _w=$(wgctl_bin) || { echo "wgctl_missing"; return 1; }
  _r=$("$_w" --check "$1" 2>&1) || { echo "${_r#wgctl: }"; return 1; }
  echo ok
}

# set_keys FILE KEY=VALUE...: the lines replaced in place (appended when missing), written atomically, 0600
set_keys() {
  _f=$1; shift
  [ -f "$_f" ] || { cp "$DIST" "$_f" 2>/dev/null || : > "$_f"; }
  _t="$_f.tmp.$$"
  ( umask 077; WG_KV="$(printf '%s\n' "$@")" awk '
      BEGIN { n = split(ENVIRON["WG_KV"], a, "\n"); for (i = 1; i <= n; i++) if (a[i] != "") { p = index(a[i], "="); k = substr(a[i], 1, p - 1); val[k] = substr(a[i], p + 1); ord[++m] = k } }
      { line = $0; p = index(line, "="); k = (p > 1) ? substr(line, 1, p - 1) : ""
        if (k in val) { if (!(k in done)) print k "=" val[k]; done[k] = 1; next }
        print line }
      END { for (i = 1; i <= m; i++) if (!(ord[i] in done)) print ord[i] "=" val[ord[i]] }' "$_f" > "$_t" ) || { rm -f "$_t"; return 1; }
  chmod 600 "$_t" && mv -f "$_t" "$_f"
}

ensure_key() {
  load "$CONF"
  [ -n "$WG_PRIVATE_KEY" ] && return 0
  _w=$(wgctl_bin) || return 1
  _k=$("$_w" genkey) || return 1
  set_keys "$CONF" "WG_PRIVATE_KEY=$_k"; _rc=$?
  _k=; return $_rc
}

pubkey() {
  load "$CONF"
  [ -n "$WG_PRIVATE_KEY" ] || return 1
  _w=$(wgctl_bin) || return 1
  printf '%s\n' "$WG_PRIVATE_KEY" | "$_w" pubkey
}

kernel_has() {
  [ -d /sys/module/wireguard ] && return 0
  _w=$(wgctl_bin) || return 1
  "$_w" show "$WG_IFACE" >/dev/null 2>&1; [ $? != 4 ]
}

clock_set() { [ "$(date +%s 2>/dev/null || echo 0)" -ge "$CLOCK_MIN" ] 2>/dev/null; }

up() {
  load "$CONF"
  is_on "$WG_ENABLE" || { echo "WireGuard: off (WG_ENABLE=0)"; return 0; }
  _w=$(wgctl_bin) || { echo "WireGuard: wgctl missing"; return 1; }
  _why=$(check "$CONF") || { echo "WireGuard: settings refused ($_why)"; log "settings refused ($_why)"; return 1; }
  ensure_key || { echo "WireGuard: no key"; return 1; }
  "$_w" up "$CONF" >/dev/null 2>/tmp/wg.err; _rc=$?
  if [ $_rc = 4 ] && ! kernel_has; then echo "WireGuard: kernel has no WireGuard (6.18 kernel needed)"; log "kernel has no WireGuard"; return 1; fi
  [ $_rc = 0 ] || { echo "WireGuard: $(cat /tmp/wg.err 2>/dev/null)"; log "up failed: $(cat /tmp/wg.err 2>/dev/null)"; rm -f /tmp/wg.err; return 1; }
  rm -f /tmp/wg.err
  load "$CONF"
  $IPCMD addr flush dev "$WG_IFACE" 2>/dev/null
  $IPCMD addr add "$WG_ADDRESS" dev "$WG_IFACE" && $IPCMD link set "$WG_IFACE" mtu "$WG_MTU" up || { echo "WireGuard: ip failed"; return 1; }
  log "up: $WG_ADDRESS port $WG_LISTEN_PORT"
  echo "WireGuard: up ($WG_ADDRESS)"
}

start() {
  load "$CONF"
  is_on "$WG_ENABLE" || { echo "WireGuard: off (WG_ENABLE=0)"; return 0; }
  # the camera has no clock that survives a power cut: a handshake stamped 1970 is refused by the peer (WireGuard needs
  # its TAI64N time to grow), so wait for ntpd, at most 10 minutes, detached at boot
  if [ "${1:-}" = boot ] && ! clock_set; then
    (
      echo $$ > "$PIDFILE" 2>/dev/null
      _n=0
      while [ $_n -lt 15 ] && ! clock_set; do sleep 2; _n=$((_n + 1)); done
      if ! clock_set && [ -x /bin/busybox ]; then
        _ns=$(cat /mnt/config/ntp_srv.conf 2>/dev/null)
        [ -n "$_ns" ] || _ns=pool.ntp.org
        timeout 10 /bin/busybox ntpd -n -q -p "$_ns" >/dev/null 2>&1 || true
      fi
      _n=0
      while [ $_n -lt 114 ] && ! clock_set; do sleep 5; _n=$((_n + 1)); done
      rm -f "$PIDFILE"; up >/dev/null 2>&1
    ) </dev/null >/dev/null 2>&1 &
    echo "WireGuard: waiting for the clock"; return 0
  fi
  up
}

stop() {
  load "$CONF"
  [ -f "$PIDFILE" ] && { kill "$(cat "$PIDFILE")" 2>/dev/null; rm -f "$PIDFILE"; }
  _w=$(wgctl_bin) && "$_w" down "$WG_IFACE" >/dev/null 2>&1
  echo "WireGuard: stopped"; return 0
}

status() {
  load "$CONF"
  [ -e "/sys/class/net/$WG_IFACE" ] && { echo "running ($WG_IFACE)"; return 0; }
  echo "stopped" >&2; return 1
}

json_str() { printf '"%s"' "$(printf '%s' "$1" | sed 's/\\/\\\\/g; s/"/\\"/g')"; }

info() {
  load "$CONF"
  _w=$(wgctl_bin); _pub=$(pubkey 2>/dev/null)
  _kern=0; kernel_has && _kern=1
  _show=""; [ -n "$_w" ] && _show=$("$_w" show "$WG_IFACE" 2>/dev/null)
  _st=$(printf '%s\n' "$_show" | sed -n 's/^state=//p' | head -1)
  printf '{"ok":true,"enabled":%s,"kernel":%s,"state":%s,"address":%s,"port":%s,"mtu":%s,"public_host":%s,"public_key":%s,"peers":[' \
    "$(is_on "$WG_ENABLE" && echo true || echo false)" "$([ $_kern = 1 ] && echo true || echo false)" \
    "$(json_str "${_st:-down}")" "$(json_str "$WG_ADDRESS")" "$(json_str "$WG_LISTEN_PORT")" "$(json_str "$WG_MTU")" \
    "$(json_str "$WG_PUBLIC_HOST")" "$(json_str "$_pub")"
  _i=1; _sep=
  while [ $_i -le 8 ]; do
    eval "_n=\$WG_PEER${_i}_NAME _p=\$WG_PEER${_i}_PUBKEY _a=\$WG_PEER${_i}_ALLOWED _e=\$WG_PEER${_i}_ENDPOINT _k=\$WG_PEER${_i}_KEEPALIVE _s=\$WG_PEER${_i}_PSK"
    if [ -n "$_p" ] || [ $_i = 1 ]; then
      # the live counters of that public key in "wgctl show"
      _hs=$(printf '%s\n' "$_show" | awk -v k="peer=$_p" '$0 == k { f = 1; next } /^peer=/ { f = 0 } f && /^peer_handshake_ago=/ { sub(/^[^=]*=/, ""); print; exit }')
      _rx=$(printf '%s\n' "$_show" | awk -v k="peer=$_p" '$0 == k { f = 1; next } /^peer=/ { f = 0 } f && /^peer_rx=/ { sub(/^[^=]*=/, ""); print; exit }')
      _tx=$(printf '%s\n' "$_show" | awk -v k="peer=$_p" '$0 == k { f = 1; next } /^peer=/ { f = 0 } f && /^peer_tx=/ { sub(/^[^=]*=/, ""); print; exit }')
      printf '%s{"n":%s,"name":%s,"public_key":%s,"allowed":%s,"endpoint":%s,"keepalive":%s,"psk":%s,"handshake_ago":%s,"rx":%s,"tx":%s}' \
        "$_sep" "$_i" "$(json_str "$_n")" "$(json_str "$_p")" "$(json_str "$_a")" "$(json_str "$_e")" "$(json_str "$_k")" \
        "$([ -n "$_s" ] && echo true || echo false)" "${_hs:--1}" "${_rx:-0}" "${_tx:-0}"
      _sep=,
    fi
    _i=$((_i + 1))
  done
  printf ']}\n'
}

# a free address of the tunnel subnet for a new peer: not .1 (kept for the server), not the camera's, not a /32 of a peer
next_ip() {
  _used="${WG_ADDRESS%/*}"
  _i=1; while [ $_i -le 8 ]; do eval "_used=\"\$_used \$WG_PEER${_i}_ALLOWED\""; _i=$((_i + 1)); done
  printf '%s\n' "$_used" | tr ',' ' ' | awk -v net="$WG_ADDRESS" '
    function ip2n(s, a) { split(s, a, "."); return ((a[1] * 256 + a[2]) * 256 + a[3]) * 256 + a[4] }
    function n2ip(n) { return int(n / 16777216) "." int(n / 65536) % 256 "." int(n / 256) % 256 "." n % 256 }
    { for (i = 1; i <= NF; i++) { s = $i; sub(/\/32$/, "", s); if (s !~ /\//) used[ip2n(s)] = 1 } }
    END { split(net, p, "/"); bits = p[2]; size = 1; for (b = bits; b < 32; b++) size *= 2; base = ip2n(p[1]) - ip2n(p[1]) % size
          for (n = base + 2; n < base + size - 1; n++) if (!(n in used)) { print n2ip(n); exit 0 }
          exit 1 }'
}

add_phone() {
  _name=$(printf '%s' "${1:-phone}" | tr -cd 'A-Za-z0-9 ._-' | cut -c1-32); [ -n "$_name" ] || _name=phone
  ensure_key || { echo "no camera key" >&2; return 1; }
  load "$CONF"
  # peer 1 is the server the camera dials (Settings -> VPN): the phones take 2 to 8
  _slot=; _i=2
  while [ $_i -le 8 ]; do eval "_p=\$WG_PEER${_i}_PUBKEY"; [ -z "$_p" ] && { _slot=$_i; break; }; _i=$((_i + 1)); done
  [ -n "$_slot" ] || { echo "8 peers already" >&2; return 1; }
  _ip=$(next_ip) || { echo "no free address in $WG_ADDRESS" >&2; return 1; }
  _w=$(wgctl_bin) || return 1
  _ppriv=$("$_w" genkey) && _ppub=$(printf '%s\n' "$_ppriv" | "$_w" pubkey) && _psk=$("$_w" genkey) || return 1
  _cpub=$(pubkey) || return 1
  _host=$WG_PUBLIC_HOST
  [ -n "$_host" ] || _host=${WG_LANIP:-$($IPCMD -4 addr show wlan0 2>/dev/null | sed -n 's/.*inet \([0-9.]*\).*/\1/p' | head -1)}
  _port=$WG_LISTEN_PORT; [ "$_port" = 0 ] && _port=51820
  set_keys "$CONF" "WG_PEER${_slot}_NAME=$_name" "WG_PEER${_slot}_PUBKEY=$_ppub" "WG_PEER${_slot}_PSK=$_psk" \
    "WG_PEER${_slot}_ALLOWED=$_ip/32" "WG_PEER${_slot}_ENDPOINT=" "WG_PEER${_slot}_KEEPALIVE=0" || return 1
  printf '[Interface]\n# %s (TC100 camera VPN)\nPrivateKey = %s\nAddress = %s/32\n\n[Peer]\nPublicKey = %s\nPresharedKey = %s\nAllowedIPs = %s/32\nEndpoint = %s:%s\nPersistentKeepalive = 25\n' \
    "$_name" "$_ppriv" "$_ip" "$_cpub" "$_psk" "${WG_ADDRESS%/*}" "$_host" "$_port"
  _ppriv=; _psk=
  status >/dev/null 2>&1 && up >/dev/null 2>&1
  return 0
}

del_peer() {
  case "$1" in [1-8]) ;; *) echo "peer 1-8" >&2; return 1 ;; esac
  set_keys "$CONF" "WG_PEER$1_NAME=" "WG_PEER$1_PUBKEY=" "WG_PEER$1_PSK=" "WG_PEER$1_ALLOWED=" "WG_PEER$1_ENDPOINT=" "WG_PEER$1_KEEPALIVE=0" || return 1
  status >/dev/null 2>&1 && up >/dev/null 2>&1
  return 0
}

case "${1:-}" in
  check)    check "$2" ;;
  enabled)  load "$CONF"; is_on "$WG_ENABLE" ;;
  start)    start "${2:-}" ;;
  stop)     stop ;;
  restart)  stop >/dev/null; start ;;
  status)   status ;;
  info)     info ;;
  pubkey)   pubkey ;;
  newkey)   set_keys "$CONF" "WG_PRIVATE_KEY=" && ensure_key && { status >/dev/null 2>&1 && up >/dev/null 2>&1; pubkey; } ;;
  add_phone) add_phone "${2:-}" ;;
  del_peer) del_peer "${2:-}" ;;
  set)      shift; set_keys "$CONF" "$@" ;;
  *) echo "usage: wireguard.sh check FILE|enabled|start [boot]|stop|restart|status|info|pubkey|newkey|add_phone NAME|del_peer N" >&2; exit 2 ;;
esac
