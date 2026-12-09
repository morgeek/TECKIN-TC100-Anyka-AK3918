#!/bin/sh

# This file is supposed to bundle some frequently used functions
# so they can be easily improved in one place and be reused all over the place

# [up-privdrop] the service user of the daemons that give up root (privdrop_opt gives their "-D uid:gid" option, nothing when
# PRIVDROP=0 in boot.conf) and the modes of the secret files (secret_modes_fix): one file for both, scripts/secret-modes.sh.
# Without the file (a partial copy) privdrop_opt is not defined and the callers (they say privdrop_opt 2>/dev/null) start
# the daemon as root, as before.
if [ -r /mnt/scripts/secret-modes.sh ]; then . /mnt/scripts/secret-modes.sh; fi
# cfg_lock / cfg_unlock (AU-18): one lock per settings file, taken by rewrite_config and every other writer of /mnt/config
if [ -r "${TC100_CFG_LOCK_LIB:-/mnt/scripts/cfg-lock.sh}" ]; then . "${TC100_CFG_LOCK_LIB:-/mnt/scripts/cfg-lock.sh}"; fi

# tr(1) shim — same as func.cgi's. The camera's busybox carries the tr applet
# but ships no symlink for it, so a bare `tr` exits 127 and yields "" inside
# $(...): silent data corruption, not an error. Daemons sourcing this file get
# working tr calls; standalone scripts must define their own or avoid tr.
if ! command -v tr >/dev/null 2>&1; then
    tr() { busybox tr "$@"; }
fi

# timeout(1) shim — see func.cgi for the full story. /bin/timeout is the old
# busybox variant expecting `-t SECS`, so `timeout SECS CMD` silently fails to
# run CMD at all. Route through busybox, whose applet takes the modern form.
_to_ok=""
[ -r /tmp/.tc100-timeout-ok ] && read -r _to_ok < /tmp/.tc100-timeout-ok
case "$_to_ok" in
  0|1) ;;
  *) if timeout 1 true >/dev/null 2>&1; then _to_ok=1; else _to_ok=0; fi
     echo "$_to_ok" > /tmp/.tc100-timeout-ok 2>/dev/null ;;
esac
if [ "$_to_ok" = 0 ]; then
    # The busybox applet only finds CMD when it is given as a path ("timeout 5
    # ifconfig" failed with "can't execute 'ifconfig'", which is why the
    # Network page showed no IP and no gateway), so resolve bare names first.
    timeout() {
        _to_secs="$1"; shift
        case "$1" in
            */*|'') ;;
            *) _to_cmd="$(command -v "$1" 2>/dev/null)"
               case "$_to_cmd" in /*) shift; set -- "$_to_cmd" "$@" ;; esac ;;
        esac
        busybox timeout "$_to_secs" "$@"
    }
fi

BUSYBOX_BIN=""

get_busybox_bin()
{
  if [ -n "$BUSYBOX_BIN" ] && [ -x "$BUSYBOX_BIN" ]; then
    echo "$BUSYBOX_BIN"
    return 0
  fi

  # /bin/busybox first. In SD mode /mnt/bin/busybox is the uClibc busybox of the 2.x era (the stock firmware's helper):
  # it is executable but cannot run on 3.x (no uClibc loader), so a candidate is kept only if it runs (SD-BUSYBOX).
  BUSYBOX_BIN="busybox"
  for _bb in /bin/busybox /mnt/bin/busybox "$(command -v busybox 2>/dev/null)"; do
    [ -n "$_bb" ] && [ -x "$_bb" ] && "$_bb" true >/dev/null 2>&1 && { BUSYBOX_BIN="$_bb"; break; }
  done

  echo "$BUSYBOX_BIN"
}

run_busybox()
{
  # Use the cached global directly to avoid a subshell fork on every call.
  [ -n "$BUSYBOX_BIN" ] && [ -x "$BUSYBOX_BIN" ] || BUSYBOX_BIN="$(get_busybox_bin)"
  "$BUSYBOX_BIN" "$@"
}

# run_with_timeout <seconds> <cmd> [args...] — runs cmd under a timeout.
# Tries system timeout first, then busybox timeout, then runs directly.
run_with_timeout()
{
  _rwt_secs="$1"; shift
  if command -v timeout >/dev/null 2>&1; then
    timeout "$_rwt_secs" "$@"
    return
  fi
  [ -n "$BUSYBOX_BIN" ] && [ -x "$BUSYBOX_BIN" ] || BUSYBOX_BIN="$(get_busybox_bin)"
  if "$BUSYBOX_BIN" timeout --help >/dev/null 2>&1; then
    "$BUSYBOX_BIN" timeout "$_rwt_secs" "$@"
    return
  fi
  "$@"
}

get_default_gateway()
{
  # Use /proc/net/route instead of route -n (saves 1 fork).
  # Gateway is column 3 (index 2 in hex).
  _gdg_hex_gw="00000000"
  while read -r _iface _dest _gw _flags _rest; do
      if [ "$_dest" = "00000000" ]; then
          _gdg_hex_gw="$_gw"
          break
      fi
  done < /proc/net/route

  if [ "$_gdg_hex_gw" = "00000000" ]; then
      printf 'n/a\n'
      return
  fi

  # Convert hex IP (little endian) to dotted decimal using POSIX parameter expansion (zero forks).
  # Hex: DDCBBAAA -> AAA.BBB.CCC.DDD
  _h_v1="${_gdg_hex_gw#??????}"
  _h_t="${_gdg_hex_gw%??}"; _h_v2="${_h_t#????}"
  _h_t="${_gdg_hex_gw%????}"; _h_v3="${_h_t#??}"
  _h_v4="${_gdg_hex_gw%??????}"
  printf '%d.%d.%d.%d\n' "0x$_h_v1" "0x$_h_v2" "0x$_h_v3" "0x$_h_v4"
}

# Replace the old value of a config_key at the cfg_path with new_value
# Don't rewrite commented lines
rewrite_config(){
  cfg_path="$1"
  cfg_key="$2"
  new_value="$3"

  # Keep key syntax strict to avoid malformed sed patterns.
  case "$cfg_key" in
    ''|*[!A-Za-z0-9_]*)
      return 1
      ;;
  esac

  if [ ! -f "$cfg_path" ]; then
    return 1
  fi

  _rc_found=0; _rc_changed=0
  while IFS= read -r _rc_line || [ -n "$_rc_line" ]; do
    # Match the same leading whitespace accepted by the replacement below.
    while :; do
      case "$_rc_line" in ' '*|"	"*) _rc_line="${_rc_line#?}" ;; *) break ;; esac
    done
    case "$_rc_line" in
      "$cfg_key"=*)
        _rc_found=1
        [ "${_rc_line#*=}" = "$new_value" ] || _rc_changed=1 ;;
    esac
  done < "$cfg_path"
  [ "$_rc_found" -eq 1 ] && [ "$_rc_changed" -eq 0 ] && return 0

  # AU-18: the read-modify-write below holds the file's lock (scripts/cfg-lock.sh) so that a writer at the same moment
  # (the web page, MQTT, rwconf, the editor) cannot lose this change or have its own lost; busy after the bounded wait =
  # nothing written, status 1, CFG_WRITE_REFUSED=1, and CFG_REFUSED_HOOK (action.cgi: answers the error and ends the
  # request) is called. Released before the sync. Without the helper (a partial copy) the write goes on as before.
  _rc_lk=0
  if command -v cfg_lock >/dev/null 2>&1; then
    if ! cfg_lock "$cfg_path"; then
      [ -n "${CFG_REFUSED_HOOK:-}" ] && "$CFG_REFUSED_HOOK" "$cfg_path"
      return 1
    fi
    _rc_lk=1
  fi
  if grep -q "^[[:space:]]*${cfg_key}=" "$cfg_path"; then
    # Escape replacement-sensitive characters for sed.
    esc_value=$(printf '%s' "$new_value" | sed 's/[\\&|]/\\&/g')
    # Write to a temp file and rename so a power cut mid-write can never leave
    # a truncated config behind (FAT32 has no journal to recover from that).
    _rc_tmp="${cfg_path}.tmp.$$"
    if sed -e "/^[[:space:]]*#/! s|^[[:space:]]*${cfg_key}=.*|${cfg_key}=${esc_value}|" "$cfg_path" > "$_rc_tmp"; then
      # same owner, group and mode as the file it replaces (rtspserver.conf is read by dropped daemons)
      command -v secret_file_attrs >/dev/null 2>&1 && secret_file_attrs "$_rc_tmp" "$cfg_path"
      mv "$_rc_tmp" "$cfg_path"
    else
      rm -f "$_rc_tmp" 2>/dev/null
      [ "$_rc_lk" = 1 ] && cfg_unlock "$cfg_path"
      return 1
    fi
  else
    printf '%s=%s\n' "$cfg_key" "$new_value" >> "$cfg_path"
  fi
  [ "$_rc_lk" = 1 ] && cfg_unlock "$cfg_path"
  # Flush FAT metadata promptly; config writes are rare so this is cheap. Not while the caller holds a settings lock
  # itself (CFG_NO_SYNC=1, presence-mode.sh: a sync can take seconds with a recording on the card); it syncs after.
  [ "${CFG_NO_SYNC:-0}" = 1 ] || sync
}

install_config()
{
  cfg_path=$1
  if [ ! -f "$cfg_path" ]; then
    cp "$cfg_path.dist" "$cfg_path" > /dev/null 2>&1
  fi
}

# install_config_cached — use a builtin file check; no hash or per-boot marker.
# Used extensively in performance-critical CGI scripts.
install_config_cached()
{
  [ -f "$1" ] && return 0
  install_config "$1"
}


# read_config — reads a single key from an INI-style config file via the rwconf binary.
# Most scripts source config files directly; this helper is for rwconf INI-section format only.
read_config()
{
  cfg_path=/mnt/config/$1

  if [ -z "$3" ]; then
    section=" "
  else
    section=$3
  fi

  value=$(/mnt/bin/rwconf $cfg_path r "$section" $2)
  echo $value
}

# read_kv_config_value — reads a single KEY=VALUE line from a plain shell-style
# config file (an absolute path, NOT rwconf's INI format). Promoted here from
# mqtt-bridge.sh so every caller shares one implementation; do not reintroduce
# a copy in mqtt-bridge.sh.
read_kv_config_value()
{
  conf_path="$1"
  conf_key="$2"
  conf_default="$3"
  conf_value=""

  if [ -r "$conf_path" ]; then
    while IFS= read -r _rk_line || [ -n "$_rk_line" ]; do
      while :; do
        case "$_rk_line" in
          ' '*|'	'*) _rk_line="${_rk_line#?}" ;;
          *) break ;;
        esac
      done
      case "$_rk_line" in
        ''|'#'*) continue ;;
        "${conf_key}="*)
          conf_value="${_rk_line#*=}"
          break
          ;;
      esac
    done < "$conf_path"
  fi
  while :; do
    case "$conf_value" in
      [[:space:]]*) conf_value="${conf_value#?}" ;;
      *[[:space:]]) conf_value="${conf_value%?}" ;;
      *) break ;;
    esac
  done
  case "$conf_value" in
    \"*\") conf_value="${conf_value#\"}"; conf_value="${conf_value%\"}" ;;
    \'*\') conf_value="${conf_value#\'}"; conf_value="${conf_value%\'}" ;;
  esac
  [ -n "$conf_value" ] || conf_value="$conf_default"
  if [ "${4:-}" = "var" ]; then
    READ_KV_VAL="$conf_value"
  else
    printf '%s' "$conf_value"
  fi
}

publish_mqtt_event() {
  payload="$1"
  if [ -x /mnt/scripts/mqtt-bridge.sh ] && [ -n "$payload" ]; then
    /mnt/scripts/mqtt-bridge.sh publish event "$payload" 0 >/dev/null 2>&1 || true
  fi
}

# take_snapshot FILE -> a current JPEG of the camera in FILE (status 0 when FILE is not empty).
# tc100_rtsp keeps /tmp/currentpic.cache.jpg (+ .ts) and makes a new one at once when /tmp/snapshot_request
# exists; it is used as it is after 3 s.
take_snapshot() {
  _tsn_old=""; [ -r /tmp/currentpic.cache.ts ] && read -r _tsn_old < /tmp/currentpic.cache.ts
  : > /tmp/snapshot_request 2>/dev/null
  _tsn_i=0
  while [ "$_tsn_i" -lt 15 ]; do
    _tsn_new=""; [ -r /tmp/currentpic.cache.ts ] && read -r _tsn_new < /tmp/currentpic.cache.ts
    [ -n "$_tsn_new" ] && [ "$_tsn_new" != "$_tsn_old" ] && break
    sleep 0.2 2>/dev/null || sleep 1
    _tsn_i=$((_tsn_i + 1))
  done
  [ -s /tmp/currentpic.cache.jpg ] && cp /tmp/currentpic.cache.jpg "$1" 2>/dev/null && [ -s "$1" ]
}

# Control the led
led(){
  _led_node="$2"
  if [ ! -e "/sys/class/leds/$_led_node/brightness" ] && [ -e "/sys/class/leds/${_led_node%_led}/brightness" ]; then
    _led_node="${_led_node%_led}"
  fi
  case "$1" in
  on)
    if [ -w "/sys/class/leds/$_led_node/brightness" ]; then
      echo 1 > "/sys/class/leds/$_led_node/brightness"
    else
      echo 1 > /sys/class/leds/$2/brightness
    fi
    ;;
  off)
    if [ -w "/sys/class/leds/$_led_node/brightness" ]; then
      echo 0 > "/sys/class/leds/$_led_node/brightness"
    else
      echo 0 > /sys/class/leds/$2/brightness
    fi
    ;;
  status)
    if [ -r "/sys/class/leds/$_led_node/brightness" ]; then
      status=$(cat "/sys/class/leds/$_led_node/brightness")
    else
      status=$(cat /sys/class/leds/$2/brightness)
    fi
    case $status in
      1)
        echo "ON"
        ;;
      0)
        echo "OFF"
      ;;
    esac
  esac
}

# Control the front LED (hardware node is still `blue_led`)
front_led(){
  led "$1" blue_led
}

# Control the red led
red_led(){
  led "$1" red_led
}

# Control the infrared led
ir_led(){
  case "$1" in
  on)
    /mnt/bin/setconf -k g -v 1
    ;;
  off)
    /mnt/bin/setconf -k g -v 0
    ;;
  status)
    if [ -r /sys/class/leds/ir/brightness ]; then
      status=$(cat /sys/class/leds/ir/brightness)
    else
      status=$(cat /sys/user-gpio/ir-led)
    fi
    case $status in
      0)
        echo "OFF"
        ;;
      1)
        echo "ON"
      ;;
    esac
  esac
}

# Control the infrared filter
ir_cut(){
  case "$1" in
  on)
    /mnt/bin/setconf -k e -v 1
    ;;
  off)
    /mnt/bin/setconf -k e -v 0
    ;;
  status)
    if [ -r /var/run/ircut ]; then
      status=$(cat /var/run/ircut)
    else
      status=1
    fi
    case $status in
      1)
        echo "ON"
        ;;
      0)
        echo "OFF"
      ;;
    esac
  esac
}


# Control the web server: httpfront (src/httpfront) in front of busybox httpd, port 80, document root /tmp/www
# (v3/autorun-linux66.sh step 6).
http_server(){
  case "$1" in
  on)
    pidof httpfront >/dev/null 2>&1 && return 0
    if [ -x /mnt/tc100test/httpfront ]; then
      ( TC100_NET_ALLOW="$(netacl_allow_list)"; export TC100_NET_ALLOW   # NET_LAN_ONLY (src/httpfront)
        TC100_WEB_LOCKOUT="$(read_kv_config_value /mnt/config/boot.conf WEB_LOCKOUT 0)"; export TC100_WEB_LOCKOUT
        TC100_NATIVE_STATUS="$(read_kv_config_value /mnt/config/boot.conf HTTPFRONT_NATIVE 0)"; export TC100_NATIVE_STATUS
        HTTPSD_HOST_CHECK="$(read_kv_config_value /mnt/config/boot.conf HTTPSD_HOST_CHECK 1)"; export HTTPSD_HOST_CHECK
        HTTPSD_ALLOWED_HOSTS="$(read_kv_config_value /mnt/config/boot.conf HTTPSD_ALLOWED_HOSTS "")"; export HTTPSD_ALLOWED_HOSTS
        exec /mnt/tc100test/httpfront -p 80 -h /tmp/www ) </dev/null >/dev/null 2>&1 &
    else
      /usr/sbin/httpd -p 80 -h /tmp/www
    fi
    sleep 1
    for _hs_pid in $(pidof httpfront 2>/dev/null); do echo -900 > /proc/$_hs_pid/oom_score_adj 2>/dev/null; done ;;
  off) killall httpfront httpd 2>/dev/null ;;
  restart) killall httpfront httpd 2>/dev/null; sleep 1; http_server on ;;
  status) if pidof httpfront >/dev/null 2>&1 || pidof httpd >/dev/null 2>&1; then echo "ON"; else echo "OFF"; fi ;;
  esac
}

# Set a new http password
# (busybox httpd: the login lives in /etc/httpd.conf, written by web-auth)
http_password(){
  [ -f /mnt/v3/linux66-sd/web-auth ] && sh /mnt/v3/linux66-sd/web-auth "$1" || return $?
  # audit 2026-11-04 W4: a password exists now, so the first-install window (wizard.cgi open to anyone while
  # /tmp/.first_boot exists) is closed, and the boot does not open it again (v3/autorun-linux66.sh looks at this marker)
  rm -f /tmp/.first_boot 2>/dev/null
  : > "${TC100_PWSET_MARK:-/mnt/config/.password_set}" 2>/dev/null
  return 0
}

deactivate_motion_recording()
{
  # Reset recording flag (single write is atomic for small data; native readers do not use flock)
  printf '0\n' > /tmp/rec_control
}


# Control the motion detection function
motion_detection(){
  case "$1" in
  on)
    deactivate_motion_recording
    /mnt/bin/setconf -k p -v 1
    rewrite_config /mnt/config/rtspserver.conf mdenabled 1
    ;;
  off)
    /mnt/bin/setconf -k p -v -0
    rewrite_config /mnt/config/rtspserver.conf mdenabled 0
    deactivate_motion_recording
    ;;
  status)
    status=$(/mnt/bin/setconf -g p 2>/dev/null)
    case $status in
      0)
        echo "OFF"
        ;;
      *)
        echo "ON"
        ;;
    esac
  esac
}

black_white()
{
  case "$1" in
  on)
    /mnt/bin/setconf -k v -v 0
    ;;
  off)
    /mnt/bin/setconf -k v -v 1
    ;;
  status)
    if [ -r /var/run/vday ]; then
      status=$(cat /var/run/vday)
    else
      status=1
    fi
    case $status in
      0)
        echo "ON"
        ;;
      1)
        echo "OFF"
      ;;
    esac
  esac
}

# Control the night mode
night_mode(){
  case "$1" in
    on)
      /mnt/controlscripts/night-mode start
      ;;
    off)
      /mnt/controlscripts/night-mode stop
      ;;
    status)
      status=$(/mnt/controlscripts/night-mode status 2>/dev/null)
      if [ -n "$status" ]
      then
          echo "ON"
      else
          echo "OFF"
      fi
      ;;
    esac
}

# Control the auto night mode
auto_night_mode(){
  case "$1" in
    on)
      /mnt/controlscripts/auto-night-detection start
      ;;
    off)
      /mnt/controlscripts/auto-night-detection stop
      ;;
    status)
      status=$(/mnt/controlscripts/auto-night-detection status 2>/dev/null)
      if [ -n "$status" ]
      then
          echo "ON"
      else
          echo "OFF"
      fi
      ;;
    esac
}


# port_listening PORT -> 0 if a TCP socket is in LISTEN state on PORT
# (/proc/net/tcp, no fork). A pid that is alive is not enough: a recycled PID
# or a half-dead tcpsvd showed services as running with their port closed.
port_listening() {
  case "$1" in ''|*[!0-9]*) return 1 ;; esac
  for _pl_f in /proc/net/tcp /proc/net/tcp6; do
    [ -r "$_pl_f" ] || continue
    while read -r _pl_sl _pl_local _pl_rem _pl_st _pl_rest; do
      [ "$_pl_st" = 0A ] || continue
      _pl_p="${_pl_local##*:}"
      case "$_pl_p" in ''|*[!0-9A-Fa-f]*) continue ;; esac
      [ "$((0x$_pl_p))" -eq "$1" ] 2>/dev/null && return 0
    done < "$_pl_f"
  done
  return 1
}

# LAN-only access: the kernel has no packet filter, so the programs close a
# connection from outside the allowed networks themselves: httpfront and
# tc100_rtsp (TC100_NET_ALLOW in their environment), telnetd and the FTP
# server (src/netacl, lib/libnetacl.so, uClibc busybox) and ssh (dropbear, musl: libnetacl-musl.so, since 2026-11-16).
#   boot.conf NET_LAN_ONLY=1 (default)  private networks only: 10/8, 172.16/12,
#             192.168/16, link-local and 100.64/10 (Tailscale, CGNAT)
#             NET_LAN_ONLY=0            no filter
#             NET_ALLOW_EXTRA="a.b.c.d/n ..."  more networks (a VPN, an office)
# Nothing in the list, a missing library or an unreadable entry: no filter,
# never a camera its owner cannot reach.
NETACL_PRIVATE="10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 169.254.0.0/16 100.64.0.0/10"
netacl_allow_list() {
  # NETACL_CONF / NETACL_LIBDIR: where boot.conf and the library are when /mnt is not the stack yet (S50dropbear, SD mode)
  _na_on="$(read_kv_config_value "${NETACL_CONF:-/mnt/config/boot.conf}" NET_LAN_ONLY 1)"
  case "$_na_on" in 0|false|no|off|disabled|'"0"') return 0 ;; esac
  _na_extra="$(read_kv_config_value "${NETACL_CONF:-/mnt/config/boot.conf}" NET_ALLOW_EXTRA "")"
  _na_extra="${_na_extra#\"}"; _na_extra="${_na_extra%\"}"
  # [wireguard] the tunnel subnet (config/wireguard.conf WG_ADDRESS) when the VPN is on: its clients are let in by the
  # programs' own filter, never typed again in NET_ALLOW_EXTRA. Only a well-formed a.b.c.d/n, as its network address.
  _na_wgc="${NETACL_WGCONF:-/mnt/config/wireguard.conf}"
  if [ -r "$_na_wgc" ]; then
    case "$(read_kv_config_value "$_na_wgc" WG_ENABLE 0)" in
      1|true|yes|on)
        _na_wg="$(read_kv_config_value "$_na_wgc" WG_ADDRESS "" | awk -F'[./]' 'NF == 5 && $1 ~ /^[0-9]+$/ && $2 ~ /^[0-9]+$/ && $3 ~ /^[0-9]+$/ && $4 ~ /^[0-9]+$/ && $5 ~ /^[0-9]+$/ && $1 < 256 && $2 < 256 && $3 < 256 && $4 < 256 && $5 >= 8 && $5 <= 32 {
            n = (($1 * 256 + $2) * 256 + $3) * 256 + $4; s = 1; for (b = $5; b < 32; b++) s *= 2; n -= n % s
            printf "%d.%d.%d.%d/%d", int(n / 16777216), int(n / 65536) % 256, int(n / 256) % 256, n % 256, $5 }')"
        [ -n "$_na_wg" ] && _na_extra="${_na_extra:+$_na_extra }$_na_wg" ;;
    esac
  fi
  printf '%s' "$NETACL_PRIVATE${_na_extra:+ $_na_extra}"
}
# netacl_lib [musl]: the filter library for a uClibc program, or with "musl" for a musl one (the 3.0 base system)
netacl_lib() {
  _nl_n=libnetacl.so; [ "$1" = musl ] && _nl_n=libnetacl-musl.so
  for _nl in /tmp/tc100code/lib/$_nl_n /mnt/lib/$_nl_n ${NETACL_LIBDIR:+"$NETACL_LIBDIR/$_nl_n"}; do
    [ -f "$_nl" ] && { printf '%s' "$_nl"; return 0; }
  done
  return 1
}
# netacl_exec NAME CMD...: exec CMD with the filter (status in
# /var/run/netacl.NAME). It REPLACES the calling shell: run it in a subshell
# or in the background ( netacl_exec web lighttpd ... ) / netacl_exec ftp ... &
# The filter is built twice: for the uClibc runtime (libnetacl.so) and for musl (libnetacl-musl.so, since 2026-11-07:
# the busybox telnetd/ftpd of the 3.0 base system are musl programs, and until then ran unfiltered). The library of
# the program's own loader is preloaded, never the other one (a second C library in the process).
netacl_exec() {
  _ne_name="$1"; shift
  _ne_allow="$(netacl_allow_list)"
  _ne_bin="$(command -v "$1" 2>/dev/null)"
  _ne_lib=""
  if [ -n "$_ne_allow" ] && [ -n "$_ne_bin" ]; then
    _ne_bin="$(readlink -f "$_ne_bin" 2>/dev/null || echo "$_ne_bin")"
    if grep -q 'ld-uClibc' "$_ne_bin" 2>/dev/null; then _ne_lib="$(netacl_lib)"
    elif grep -q 'ld-musl-arm' "$_ne_bin" 2>/dev/null; then _ne_lib="$(netacl_lib musl)"
    fi
  fi
  # fail open, but not silently: an allow-list is set, so the owner believes the service is LAN only
  if [ -n "$_ne_allow" ] && [ -z "$_ne_lib" ]; then
    tc100_log_event "netacl: $_ne_name starts WITHOUT the LAN filter (library missing or loader of '$1' not recognised)"
  fi
  if [ -n "$_ne_lib" ]; then
    LD_PRELOAD="$_ne_lib" TC100_NET_ALLOW="$_ne_allow" TC100_NET_STATUS="/var/run/netacl.$_ne_name" exec "$@"
  fi
  exec "$@"
}

# service_autoclose NAME: stop /mnt/controlscripts/NAME after
# REMOTE_SHELL_TIMEOUT_MIN minutes (boot.conf, default 15, 0 = never). For
# telnet and FTP, which send passwords in clear: open for a repair, not forever.
service_autoclose() {
  _sa_min="$(read_kv_config_value /mnt/config/boot.conf REMOTE_SHELL_TIMEOUT_MIN 15)"
  _sa_pf="/var/run/$1.autoclose"
  [ -s "$_sa_pf" ] && kill "$(cat "$_sa_pf")" 2>/dev/null
  rm -f "$_sa_pf"
  case "$_sa_min" in ''|0|*[!0-9]*) return 0 ;; esac
  ( ( sleep $((_sa_min * 60)); rm -f "$_sa_pf"; /mnt/controlscripts/"$1" stop ) </dev/null >/dev/null 2>&1 &
    echo $! > "$_sa_pf" )
}

# Reboot the System

get_current_cpu_usage()
{
    cpu_state_file="${CPU_USAGE_STATE_FILE:-/tmp/cpu_usage_common.state}"
    cpu_min_delta_ticks="${CPU_USAGE_MIN_DELTA_TICKS:-20}"
    case "$cpu_min_delta_ticks" in
        ''|*[!0-9]*) cpu_min_delta_ticks=20 ;;
    esac
    [ "$cpu_min_delta_ticks" -lt 1 ] && cpu_min_delta_ticks=1

    cpu_active_prev=0
    cpu_total_prev=0
    cpu_util_prev=0
    if [ -f "$cpu_state_file" ]; then
        read -r cpu_active_prev cpu_total_prev cpu_util_prev < "$cpu_state_file"
        case "$cpu_active_prev" in ''|*[!0-9]*) cpu_active_prev=0 ;; esac
        case "$cpu_total_prev" in ''|*[!0-9]*) cpu_total_prev=0 ;; esac
        case "$cpu_util_prev" in ''|*[!0-9]*) cpu_util_prev=0 ;; esac
    fi

    read -r _ user nice system idle iowait irq softirq steal _ _ < /proc/stat

    cpu_active_cur=$((user + nice + system + irq + softirq + steal))
    cpu_total_cur=$((cpu_active_cur + idle + iowait))

    delta_total=$((cpu_total_cur - cpu_total_prev))
    delta_active=$((cpu_active_cur - cpu_active_prev))

    if [ "$cpu_total_prev" -le 0 ] || [ "$delta_total" -lt 0 ]; then
        printf '%s %s %s\n' "$cpu_active_cur" "$cpu_total_cur" 0 > "$cpu_state_file"
        CPU_USAGE_VAL=0
        [ "${1:-}" = var ] || echo "0"
        return
    fi

    if [ "$delta_total" -lt "$cpu_min_delta_ticks" ]; then
        # Reuse previous stable value when calls are too close together.
        CPU_USAGE_VAL="$cpu_util_prev"
        [ "${1:-}" = var ] || echo "$cpu_util_prev"
        return
    fi

    if [ "$delta_active" -lt 0 ]; then
        delta_active=0
    fi
    cpu_util=$((100 * delta_active / delta_total))
    if [ "$cpu_util" -lt 0 ]; then
        cpu_util=0
    elif [ "$cpu_util" -gt 100 ]; then
        cpu_util=100
    fi

    printf '%s %s %s\n' "$cpu_active_cur" "$cpu_total_cur" "$cpu_util" > "$cpu_state_file"
    CPU_USAGE_VAL="$cpu_util"
    [ "${1:-}" = var ] || echo "$cpu_util"
}

get_current_memory_usage()
{
    # The one definition of "used": MemTotal - MemAvailable, in KB (no fork)
    total=0
    _mem_avail=$(get_mem_available_kb)
    read -r _ total _ < /proc/meminfo
    echo $((total - _mem_avail))
}

get_mem_available_kb()
{
    # Return available memory in KB by reading /proc/meminfo directly.
    # Uses MemAvailable if present, otherwise fallbacks to MemFree + Buffers + Cached + SReclaimable.
    total=0; free=0; buffers=0; cached=0; srec=0; shmem=0; avail=0
    while IFS=' :' read -r key val _; do
        case "$key" in
            MemTotal) total=$val ;;
            MemAvailable) avail=$val ;;
            MemFree) free=$val ;;
            Buffers) buffers=$val ;;
            Cached) cached=$val ;;
            SReclaimable) srec=$val ;;
            Shmem) shmem=$val ;;
        esac
    done < /proc/meminfo

    if [ "$avail" -gt 0 ]; then
        echo "$avail"
    else
        echo $((free + buffers + cached + srec - shmem))
    fi
}

restart_service_if_need()
{
    service_path="$1"
    service_status="$("$service_path" status 2>/dev/null)"
    if [ -n "$service_status" ]; then
        "$service_path" stop > /dev/null 2>&1
        "$service_path" start > /dev/null 2>&1
    fi
}

start_service_if_need()
{
    service_path="$1"
    status=$("$service_path" status 2>/dev/null)
    if [ $? -ne 0 ] || [ -z "$status" ]; then
        "$service_path" start > /dev/null 2>&1
    fi
}

all_password()
{
    DEFAULT_LOGIN="root"
    printf '%s\n%s\n' "$1" "$1" | passwd > /dev/null 2>&1
    http_password "$1"
    rewrite_config /mnt/config/rtspserver.conf USERNAME "$DEFAULT_LOGIN"
    rewrite_config /mnt/config/rtspserver.conf USERPASSWORD "$1"
    # written beside and renamed (audit 2026-11-24 B1): tc100-onvifd re-reads user.pwd when it changes and must never
    # see it truncated (an empty file means "no password: open"). No in-place fallback: on a full file system it would
    # leave the file empty; the old password then stays in force and the failure is reported.
    if ( umask 077; printf '%s\n' "$1" > /mnt/config/user.pwd.$$.tmp ) && [ -s /mnt/config/user.pwd.$$.tmp ] \
        && { command -v secret_file_attrs >/dev/null 2>&1 && secret_file_attrs /mnt/config/user.pwd.$$.tmp /mnt/config/user.pwd; true; } \
        && mv -f /mnt/config/user.pwd.$$.tmp /mnt/config/user.pwd; then
        # the group and the mode (640 with the service group: tc100-onvifd and tc100-whep, dropped to tc100svc, read the
        # file again) were set on the temporary file BEFORE the rename: no moment with a file they cannot read
        return 0
    fi
    rm -f /mnt/config/user.pwd.$$.tmp
    echo "all_password: user.pwd could not be written (file system full?): the old password stays for ONVIF" >&2
    logger -t all_password "user.pwd could not be written: the old password stays" 2>/dev/null
    return 1
}

# Input arg - file with PID

# killpid_graceful — send SIGTERM, wait up to N seconds, then SIGKILL if still alive.
# Usage: killpid_graceful <pidfile> [timeout_seconds]
killpid_graceful()
{
  _kpg_file="$1"
  _kpg_timeout="${2:-5}"
  _kpg_pid="$(cat "$_kpg_file" 2>/dev/null)"
  if [ -z "$_kpg_pid" ]; then
    rm -f "$_kpg_file" 2>/dev/null || true
    return 0
  fi
  # Send SIGTERM
  kill "$_kpg_pid" 2>/dev/null || true
  # Wait up to timeout for process to exit
  _kpg_waited=0
  while [ "$_kpg_waited" -lt "$_kpg_timeout" ]; do
    kill -0 "$_kpg_pid" 2>/dev/null || break
    sleep 1
    _kpg_waited=$((_kpg_waited + 1))
  done
  # Force kill if still running
  if kill -0 "$_kpg_pid" 2>/dev/null; then
    kill -9 "$_kpg_pid" 2>/dev/null || true
  fi
  rm -f "$_kpg_file" 2>/dev/null || true
}

# Input arg - file with PID
checkpid()
{
  pid="$(cat "$1" 2>/dev/null)"
  if ([ "$pid" ] && kill -0 "$pid" >/dev/null); then
    return 0
  else
    return 1
  fi
}

led_blink()
{
    blink_count=$1
    led_type=$2
    off_led_type=$3
    
    led_status=$(led status $led_type)
    off_led_status=$(led status $off_led_type)

    led off $off_led_type

    i=1
    while [ "$i" -le $blink_count ]; do
       led on $led_type
       sleep 0.25
       led off $led_type
       sleep 0.25
       i=$(( i + 1 ))
    done

    if [ "$led_status" = "ON" ]; then
      led on "$led_type"
    fi

    if [ "$off_led_status" = "ON" ]; then
      led on "$off_led_type"
    fi
}

red_led_blink()
{
  led_blink $1 red_led blue_led
}

run_strings() {
  target="$1"
  # Device files (e.g. /dev/mtd*) can block indefinitely — apply a timeout.
  case "$target" in
    /dev/*)
      if command -v strings >/dev/null 2>&1; then
        run_with_timeout 8 strings "$target" 2>/dev/null
        return
      fi
      if [ -x /bin/busybox ]; then
        run_with_timeout 8 /bin/busybox strings "$target" 2>/dev/null
        return
      fi
      if [ -x /bin/busybox ]; then
        run_with_timeout 8 /bin/busybox strings "$target" 2>/dev/null
      fi
      return
      ;;
  esac
  if command -v strings >/dev/null 2>&1; then
    strings "$target" 2>/dev/null
    return
  fi
  if [ -x /bin/busybox ]; then
    /bin/busybox strings "$target" 2>/dev/null
    return
  fi
  if [ -x /bin/busybox ]; then
    /bin/busybox strings "$target" 2>/dev/null
  fi
}

binary_version() {
  name="$1"
  path="/mnt/bin/$name"

  if [ ! -e "$path" ]; then
    echo "missing"
    return
  fi

  case "$name" in
    busybox)
      v="$("$path" 2>/dev/null | head -n 1)"
      [ -z "$v" ] && v="$(run_strings "$path" | grep -m1 'BusyBox v')"
      ;;
    curl)
      v="tc100-fetch wrapper"   # 3.5.0: curl itself is gone, /mnt/bin/curl runs tc100-fetch
      ;;
    rwconf)
      v="$(run_strings "$path" | grep -m1 'Read/Write ini-file utility')"
      ;;
    telegram)
      v="shell wrapper"
      ;;
    *)
      v=""
      ;;
  esac
  # strings(1) returns printf formats verbatim ("curl 8.1.2 (...) %s",
  # "%s version 2.1.3"): drop the placeholders.
  case "$v" in *%s*) v="$(printf '%s' "$v" | sed -e 's/ *%s *\([^ ]\)/ \1/g' -e 's/ *%s *$//' -e 's/^ *//')" ;; esac

  if [ -z "$v" ]; then
    if command -v cksum >/dev/null 2>&1; then
      v="checksum $(cksum "$path" 2>/dev/null | awk '{print $1}')"
    else
      v="version n/a"
    fi
  fi
  echo "$v"
}

build_binary_versions_block() {
  for n in busybox curl rwconf setconf telegram; do
    ver="$(binary_version "$n")"
    printf '%-20s %s\n' "$n" "$ver"
  done
}

# ---------------------------------------------------------------------------
# System log. The vendor rc.local starts "syslogd -O /var/log/messages -s 200
# -b 3" (up to 800 KB of RAM) logging every priority; three quarters of it was
# a USB host controller kern.info line every ~15 s and crond's "USER root pid
# ... cmd" for each job. Keep notice and above, plus logins (auth.info), in
# RAM only; tc100_log_event / reboot-tracker.sh copy the few critical lines to
# the SD card. A remote host, when set, gets the same filtered stream.
# BusyBox writes a message no rule matched to the default file when its
# priority passes -l, hence "-l 6" as well (notice and above).
#   syslogd_start [HOST:PORT]   -> prints the new syslogd PID
# ---------------------------------------------------------------------------
SYSLOG_CONF_RUNTIME="/tmp/syslog.conf"
syslogd_start() {
  _sl_remote="$1"
  printf '%s\n' '# Generated by syslogd_start (scripts/common_functions.sh). RAM only.' \
    '*.notice;auth.*;authpriv.*	/var/log/messages' > "$SYSLOG_CONF_RUNTIME" 2>/dev/null || return 1
  # Stop every syslogd, whatever its argv[0] ("syslogd" for the vendor one,
  # "/bin/busybox syslogd" for one started by an older version of this code:
  # killall/pidof only match the first).
  _sl_list() { ps 2>/dev/null | awk '/[s]yslogd( |$)/ { print $1 }'; }
  # shellcheck disable=SC2046
  kill $(_sl_list) >/dev/null 2>&1
  _sl_i=0
  while [ -n "$(_sl_list)" ] && [ "$_sl_i" -lt 10 ]; do sleep 1; _sl_i=$((_sl_i + 1)); done
  # Run as "syslogd" so ps, pidof and killall name it properly.
  _sl_bin=/tmp/bin/syslogd
  mkdir -p /tmp/bin 2>/dev/null
  [ -x "$_sl_bin" ] || ln -sf /bin/busybox "$_sl_bin" 2>/dev/null || _sl_bin="/bin/busybox syslogd"
  # Remote host: busybox "syslogd -R" sends EVERY message (its -l and -f
  # filters only apply to the local file), so the remote server also got the
  # kernel/daemon info and debug lines. tc100-logfwd follows the filtered
  # local file instead and limits repeats and bursts (src/logfwd). Without
  # the binary (older /usr), -R as before.
  _sl_fwd=""
  for _f in /tmp/tc100code/bin/tc100-logfwd /mnt/bin/tc100-logfwd; do
    [ -x "$_f" ] && { _sl_fwd="$_f"; break; }
  done
  _fwd_list() { ps 2>/dev/null | awk '/[t]c100-logfwd( |$)/ { print $1 }'; }
  # shellcheck disable=SC2046
  kill $(_fwd_list) >/dev/null 2>&1
  # -D (drop repeats) and -f (the filter file) need FEATURE_SYSLOGD_DUP / FEATURE_SYSLOGD_CFG: the 3.0 base BusyBox
  # was built without them until 2026-11-06 and its syslogd exited at once ("unrecognized option: D"): with syslog
  # forwarding on, the camera kept no log at all after this point and sent nothing (rc29, both cameras). Without
  # them, -l 6 keeps notice and above (the same level as the filter file, without its auth lines).
  _sl_opts="-D -f $SYSLOG_CONF_RUNTIME"
  $_sl_bin -D -f /dev/null --help 2>&1 | grep -Eq "unrecognized option: [Df]|invalid option -- '?[Df]" && _sl_opts=""
  if [ -n "$_sl_remote" ] && [ -z "$_sl_fwd" ]; then
    ( trap '' HUP; exec $_sl_bin -n $_sl_opts -l 6 -s 128 -b 1 -R "$_sl_remote" -L ) </dev/null >/dev/null 2>&1 &
  else
    ( trap '' HUP; exec $_sl_bin -n $_sl_opts -l 6 -s 128 -b 1 ) </dev/null >/dev/null 2>&1 &
  fi
  _sl_pid=$!
  if [ -n "$_sl_remote" ] && [ -n "$_sl_fwd" ]; then
    # -b: from the start of the log, so the boot messages also reach the
    # remote host (the file is new at each boot: tmpfs). Later restarts
    # would resend it: only when the log is young (first 10 min).
    _fwd_b=""; [ "$(cut -d. -f1 /proc/uptime 2>/dev/null)" -lt 600 ] 2>/dev/null && _fwd_b=-b
    ( trap '' HUP; exec "$_sl_fwd" -r "$_sl_remote" -f /var/log/messages $_fwd_b $(privdrop_opt net 2>/dev/null) ) </dev/null >/dev/null 2>&1 &
    _sl_pid=$!
  fi
  # klogd stamps the kernel lines itself: the vendor one starts before the
  # time zone is known, so kernel lines were hours apart from the others.
  # Restart it with the current TZ (only when one is set).
  if [ -n "${TZ:-}" ]; then
    _kl_list() { ps 2>/dev/null | awk '/[k]logd( |$)/ { print $1 }'; }
    # shellcheck disable=SC2046
    kill $(_kl_list) >/dev/null 2>&1
    ( trap '' HUP; exec /bin/busybox klogd -n ) </dev/null >/dev/null 2>&1 &
  fi
  echo "$_sl_pid"
}

# Critical event worth keeping across reboots: goes to syslog with a tag that
# reboot-tracker.sh copies to /mnt/log/important.log (every 5 min, only when
# something new matched). Use for failures, not for routine activity.
tc100_log_event() {
  logger -t tc100-event -p user.err "$*" 2>/dev/null || true
}

# sound_path NAME: the speaker clip NAME: a custom one on the SD card first (NAME.pcm, raw 8 kHz mono S16LE; item 48,
# Settings -> Sounds, www/cgi-bin/sounds.cgi), else the built-in one of the flash (NAME.alaw, G.711 A-law since rc31,
# audit 2026-11-06 S7; NAME.pcm in an older tree). NAME: A-Z a-z 0-9 _ -
SOUNDS_SD=/mnt/sd/tc100-3/sounds
sound_path() {
  case "$1" in ''|*[!A-Za-z0-9_-]*) return 1 ;; esac
  for _sp in "$SOUNDS_SD/$1.pcm" "/mnt/sounds/$1.alaw" "/mnt/sounds/$1.pcm"; do
    [ -s "$_sp" ] && { echo "$_sp"; return 0; }
  done
  return 1
}
