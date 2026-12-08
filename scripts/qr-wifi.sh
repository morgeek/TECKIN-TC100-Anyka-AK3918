#!/bin/sh
# qr-wifi.sh — Wi-Fi settings from a QR code shown to the lens (roadmap 3.5.0 R3, docs/linux-port/upgrade-3.5/qr-wifi.md).
#
#   qr-wifi.sh open [SECONDS] [WHY] [WAS_UP]   open a scan window (default 60 s) in the background
#   qr-wifi.sh close                            close it now (an apply in progress finishes first)
#   qr-wifi.sh boot                             the boot windows of an unconfigured camera (v3/autorun-linux66.sh)
#   qr-wifi.sh status                           window=0|1
#   qr-wifi.sh run SECONDS WHY WAS_UP           the window itself, in the foreground (open and boot use it)
#
# When a window opens (owner's decisions of 2026-12-07):
#   - the reset button held 3-7 s: the same press opens the rescue access point (scripts/wifi-rescue.sh start-ap calls
#     "open 60 button WAS_UP"; WAS_UP=1 when the station had a working link just before the access point took wlan0);
#   - at boot, only when no network is configured (no ssid= in config/wpa_supplicant.conf nor in the running copy
#     /etc/wpa_supplicant.conf): a window at boot, another after about 5 min and a last one after about 30 min, then never
#     again until the next boot. Never because the Wi-Fi is down: a router outage must not make the camera a QR listener.
#   - never in safe mode, never during an update (/tmp/update66.running), never with QR_WIFI=0 in boot.conf (the single
#     switch, default 1; the button route also needs WIFI_RESCUE=1, the rule of the rescue access point).
# During a window /tmp/qr_scan exists: tc100_rtsp then writes the 640x360 luma to /tmp/qr-luma.y once a second; this script
# moves each frame into /tmp/qr-scan (0700) and gives it as standard input to tc100-qrscan, which runs at nice 19 as the
# tc100net user (PRIVDROP) and writes the wifi.txt (0600) on its standard output. The password never goes into an argument,
# the environment, a log or a notification; /tmp/qr-scan is removed on every exit.
# A code read: two beeps, then the network is applied exactly as the web page does (scripts/wifi-txt.sh apply: the new
# network at priority 2, the previous ones kept as fallbacks; v3/linux66-sd/wifi-apply, which also ends the rescue access
# point), with a rollback the web page does not have: the previous config/wpa_supplicant.conf is kept byte for byte, and
# when there is no link with an address after 60 s it is put back (or removed again when there was none), with the copy
# /etc/wpa_supplicant.conf, and the station returns to it; a rescue access point that was up (the press) comes back for
# the rest of its period instead; low beep, and the window goes on until its end for a second try. The settings
# file is written under its lock (scripts/cfg-lock.sh) and not rolled back if another save changed it meanwhile; the
# settings saver (cfg-persist) keeps it in the flash as it keeps a web save. A refused code (open network,
# WPA3 only, WEP, a quote or backslash, sizes): low beep and the reason in the log. When the code replaced a network
# that worked (WAS_UP=1), an event goes out by MQTT and by notify.sh (ntfy / Telegram / webhook, when configured).
# Feedback: speaker (sounds/qr-listen, qr-ok, qr-fail) and the front LED (fast blink while listening, 3 s steady on
# success, 3 blinks on failure).

CONF="${QR_BOOT_CONF:-/mnt/config/boot.conf}"
WPA="${QR_WPA_CONF:-/mnt/config/wpa_supplicant.conf}"
ETC_WPA="${QR_ETC_WPA:-/etc/wpa_supplicant.conf}"
ANYKA_INI="${QR_ANYKA_INI:-/etc/jffs2/anyka_cfg.ini}"
DIR="${QR_DIR:-/tmp/qr-scan}"
FLAG="${QR_FLAG:-/tmp/qr_scan}"
LUMA="${QR_LUMA:-/tmp/qr-luma.y}"
WIFI_TXT="${QR_WIFI_TXT:-/mnt/scripts/wifi-txt.sh}"
WIFI_APPLY="${QR_WIFI_APPLY:-/mnt/v3/linux66-sd/wifi-apply}"
RESCUE="${QR_RESCUE:-/mnt/scripts/wifi-rescue.sh}"
WR_RUN="${QR_WR_RUN:-/tmp/wifi-rescue}"
CFG_LOCK_SH="${QR_CFG_LOCK:-/mnt/scripts/cfg-lock.sh}"
SECRET_MODES="${QR_SECRET_MODES:-/mnt/scripts/secret-modes.sh}"
SPEAKER="${QR_SPEAKER:-/mnt/scripts/speaker-play.sh}"
SOUNDS="${QR_SOUNDS:-/mnt/sounds}"
NOTIFY="${QR_NOTIFY:-/mnt/scripts/notify.sh}"
MQTT="${QR_MQTT:-/mnt/scripts/mqtt-bridge.sh}"
LEDS="${QR_LEDS:-/sys/class/leds}"
TRY_S="${QR_TRY_S:-60}"       # seconds to wait for a link with an address after the apply
POLL_S="${QR_POLL_S:-3}"
SCAN="${QR_SCAN_BIN:-}"
if [ -z "$SCAN" ]; then
    for SCAN in /tmp/tc100code/bin/tc100-qrscan /mnt/bin/tc100-qrscan; do [ -x "$SCAN" ] && break; done
fi

_qr_kv() { sed -n "s/^$1=[\"']\{0,1\}\([^\"' 	#]*\).*\$/\1/p" "$CONF" 2>/dev/null | tail -n 1; }
_qr_log() { ${QR_LOGGER:-logger} -t tc100-event -p user.warn "qr-wifi: $*" 2>/dev/null; }
_qr_now() { _u=0; read -r _u _x < /proc/uptime 2>/dev/null; echo "${_u%.*}"; }

# QR_WIFI=1 (default; boot.conf is the one source) and nothing that forbids a window right now
qr_allowed()
{
    case "$(_qr_kv QR_WIFI)" in 0|no|off|false) return 1 ;; esac
    [ -f "${QR_UPDATE_FLAG:-/tmp/update66.running}" ] && return 1
    [ -f "${QR_SAFEMODE:-/tmp/safemode}" ] && return 1
    return 0
}

# a network is configured: an ssid= line in the settings or in the copy wpa_supplicant runs with
qr_configured() { grep -qs '^[[:space:]]*ssid=' "$WPA" "$ETC_WPA"; }

qr_window_up() { [ -f "$DIR/pid" ] && kill -0 "$(cat "$DIR/pid" 2>/dev/null)" 2>/dev/null; }

# the private directory is someone's: a live window, or a directory without its pid yet that was made less than 5 s ago
# (another start between its mkdir and its pid write)
qr_dir_held()
{
    qr_window_up && return 0
    [ -d "$DIR" ] && [ ! -f "$DIR/pid" ] || return 1
    _m=$(stat -c %Y "$DIR" 2>/dev/null) || return 1
    [ $(( $(date +%s) - _m )) -lt 5 ]
}

# _qr_sh SCRIPT ARGS: a helper script with the default signal actions (qr_apply ignores TERM, INT and HUP for itself:
# the programs wifi-apply and net-apply start must not inherit that)
_qr_sh() { ( trap - TERM INT HUP; exec sh "$@" ) </dev/null >/dev/null 2>&1; }

# the lock of the settings file (scripts/cfg-lock.sh, the one rwconf, rewrite_config and set_conf take), held only around
# a write; without the helper (tests, an old image) the write goes on as the web page's does
_qr_lock() { [ -f "$CFG_LOCK_SH" ] || return 0; . "$CFG_LOCK_SH" 2>/dev/null && cfg_lock "$WPA"; }
_qr_unlock() { command -v cfg_unlock >/dev/null 2>&1 && cfg_unlock "$WPA"; return 0; }

# _qr_put SAVED TARGET: TARGET back byte for byte with its mode (cp -p), or removed when SAVED does not exist; its time
# is "now", so the settings saver (cfg-persist, mtime + checksum every 30 s) sees the change as it sees a web save
_qr_put()
{
    if [ -f "$1" ]; then
        cp -p "$1" "$2.qr.$$" && touch "$2.qr.$$" && mv -f "$2.qr.$$" "$2" || { rm -f "$2.qr.$$"; _qr_log "could not restore $2"; return 1; }
    else
        rm -f "$2"
    fi
}

# the rescue access point (scripts/wifi-rescue.sh) as it was before the apply: wifi-apply ends it
_qr_ap_save()
{
    _ap_mu=""; _ap_since=""
    [ -f "$WR_RUN/hostapd.pid" ] && kill -0 "$(cat "$WR_RUN/hostapd.pid" 2>/dev/null)" 2>/dev/null || return 0
    read -r _ap_mu < "$WR_RUN/manual_until" 2>/dev/null
    read -r _ap_since < "$WR_RUN/since" 2>/dev/null
    case "$_ap_mu" in ''|*[!0-9]*) _ap_mu=$(( $(date +%s) + 60 )) ;; esac
}

qr_link_ok()
{
    if [ -n "${QR_LINK_CMD:-}" ]; then $QR_LINK_CMD; return; fi
    ( . "$RESCUE" && wr_link_ok ) >/dev/null 2>&1
}

qr_sound()
{
    for _f in "$SOUNDS/qr-$1.alaw" "$SOUNDS/qr-$1.pcm"; do
        [ -s "$_f" ] || continue
        ( sh "$SPEAKER" "$_f" ) </dev/null >/dev/null 2>&1 &
        return 0
    done
}

# the front LED (hardware node blue_led, scripts/common_functions.sh led): its brightness is put back at the end
_qr_led_node() { for _n in blue_led blue; do [ -w "$LEDS/$_n/brightness" ] && { echo "$LEDS/$_n/brightness"; return 0; }; done; return 1; }
_qr_led() { _l=$(_qr_led_node) && echo "$1" > "$_l" 2>/dev/null; }
qr_led_blink_start()
{
    _qr_led_node >/dev/null || return 0
    : > "$DIR/blink"
    ( while [ -f "$DIR/blink" ]; do _qr_led 1; sleep 0.3; _qr_led 0; sleep 0.3; done ) </dev/null >/dev/null 2>&1 &
}
qr_led_blink_stop() { rm -f "$DIR/blink"; sleep 1; }
qr_led_show()
{
    _qr_led_node >/dev/null || return 0
    qr_led_blink_stop
    case "$1" in
        ok) _qr_led 1; sleep 3 ;;
        fail) for _i in 1 2 3; do _qr_led 1; sleep 0.3; _qr_led 0; sleep 0.3; done ;;
    esac
}

qr_notify()
{
    _msg="Wi-Fi changed by QR code: the camera now uses the network \"$1\" instead of the one that worked"
    ( sh "$NOTIFY" wifi_qr "$_msg" ) </dev/null >/dev/null 2>&1 &
    # the SSID has no quote, backslash or control byte (tc100-qrscan refuses them): it is a valid JSON string as it is
    [ -x "$MQTT" ] && ( "$MQTT" publish event "{\"type\":\"wifi_qr\",\"ssid\":\"$1\",\"ts\":$(date +%s)}" 0 ) </dev/null >/dev/null 2>&1 &
    return 0
}

# _qr_restore: the settings as they were before the apply, byte for byte: config/wpa_supplicant.conf and the copy
# wpa_supplicant runs with (/etc), each put back or removed again. Then the access point the press had opened comes back
# for the rest of its period, or the station returns to the previous networks, or (no network before) stops trying the
# network of the code. A settings file changed by someone else meanwhile (a web save) is left alone.
_qr_restore()
{
    if [ -f "$DIR/applied.conf" ] && ! cmp -s "$DIR/applied.conf" "$WPA"; then
        _qr_log "$WPA changed meanwhile (another save): not rolled back"
        return 0
    fi
    _qr_lock
    _qr_put "$DIR/prev.conf" "$WPA"
    _qr_unlock
    _qr_put "$DIR/prev-etc.conf" "$ETC_WPA"
    if [ -n "$_ap_mu" ] && [ "$_ap_mu" -gt "$(date +%s)" ]; then
        # reason qr-rollback: wifi-rescue.sh opens no QR window for it (no recursion)
        _qr_sh "$RESCUE" start-ap qr-rollback
        mkdir -p "$WR_RUN" && echo "$_ap_mu" > "$WR_RUN/manual_until"
        [ -n "$_ap_since" ] && echo "$_ap_since" > "$WR_RUN/since"
        _qr_log "rescue access point back until its end"
    elif [ -f "$DIR/prev.conf" ]; then
        _qr_sh "$WIFI_APPLY" 0
    else
        # nothing to go back to (the rescue access point watcher still opens its access point after
        # WIFI_RESCUE_AFTER_MIN, and the boot windows and the next boot listen for a QR code again)
        ${QR_STA_STOP_CMD:-killall wpa_supplicant udhcpc} </dev/null >/dev/null 2>&1
    fi
}

# qr_apply WAS_UP: $DIR/wifi.txt (written by tc100-qrscan) -> config, wait for the link, keep or roll back. 0 = kept.
qr_apply()
{
    trap '' TERM INT HUP	# a close or a button press now must not stop a half-done apply
    _ssid=$(sed -n 's/^SSID=//p' "$DIR/wifi.txt" | head -n 1)
    rm -f "$FLAG" "$LUMA"
    qr_sound ok
    _qr_log "QR code read: trying the network \"$_ssid\""
    rm -f "$DIR/prev.conf" "$DIR/prev-etc.conf" "$DIR/applied.conf"
    _bk=0
    ( umask 077; { [ ! -f "$WPA" ] || cp -p "$WPA" "$DIR/prev.conf"; } && { [ ! -f "$ETC_WPA" ] || cp -p "$ETC_WPA" "$DIR/prev-etc.conf"; } ) || _bk=1
    if [ "$_bk" = 1 ]; then
        _qr_log "could not back up the Wi-Fi settings: not applied"
        rm -f "$DIR/prev.conf" "$DIR/prev-etc.conf"; trap 'exit 0' TERM INT HUP; return 1
    fi
    _qr_ap_save
    # exactly the web page's path (scripts/action.d/network.sh wifi_set_config), the wifi.txt in the private directory,
    # under the lock of the settings file
    _ok=0
    if _qr_lock; then
        _qr_sh "$WIFI_TXT" apply "$DIR/wifi.txt" "$WPA" "$ANYKA_INI" && _ok=1
        [ "$_ok" = 1 ] && ( umask 077; cp "$WPA" "$DIR/applied.conf" )
        _qr_unlock
    fi
    if [ "$_ok" != 1 ]; then
        _qr_log "QR Wi-Fi not applied (settings busy or wifi-txt.sh refused it)"
        [ -f "$DIR/prev.conf" ] && ! cmp -s "$DIR/prev.conf" "$WPA" && { _qr_lock; _qr_put "$DIR/prev.conf" "$WPA"; _qr_unlock; }
        rm -f "$DIR/prev.conf" "$DIR/prev-etc.conf" "$DIR/applied.conf" "$DIR/wifi.txt" "$DIR/wifi-applied.txt" "$DIR/wifi-invalid.txt"
        qr_sound fail; qr_led_show fail; qr_led_blink_start
        trap 'exit 0' TERM INT HUP
        return 1
    fi
    rm -f "$DIR/wifi.txt" "$DIR/wifi-applied.txt"
    _qr_sh "$WIFI_APPLY" 2
    _t=0
    while [ "$_t" -lt "$TRY_S" ]; do
        if qr_link_ok; then
            _qr_log "QR Wi-Fi applied: network \"$_ssid\""
            rm -f "$DIR/prev.conf" "$DIR/prev-etc.conf" "$DIR/applied.conf"
            qr_sound ok; qr_led_show ok
            [ "$1" = 1 ] && qr_notify "$_ssid"
            trap 'exit 0' TERM INT HUP
            return 0
        fi
        sleep "$POLL_S"; _t=$((_t + POLL_S))
    done
    _qr_restore
    rm -f "$DIR/prev.conf" "$DIR/prev-etc.conf" "$DIR/applied.conf"
    _qr_log "QR Wi-Fi failed (no link in $TRY_S s with \"$_ssid\"): previous settings restored"
    qr_sound fail; qr_led_show fail; qr_led_blink_start
    trap 'exit 0' TERM INT HUP
    return 1
}

qr_cleanup()
{
    rm -f "$FLAG" "$LUMA" "$DIR/blink"
    [ -n "${_qr_led0:-}" ] && _qr_led "$_qr_led0"
    rm -rf "$DIR"
}

# qr_run SECONDS WHY WAS_UP: the window. 0 = a network was applied and kept, 1 = none.
qr_run()
{
    _secs=${1:-60}; case "$_secs" in ''|*[!0-9]*|0) _secs=60 ;; esac
    _why=${2:-manual}; _was=${3:-0}
    [ -x "$SCAN" ] || { _qr_log "no tc100-qrscan: no QR window"; return 1; }
    if ! mkdir -m 700 "$DIR" 2>/dev/null; then
        qr_dir_held && return 1
        rm -rf "$DIR"; mkdir -m 700 "$DIR" || return 1
    fi
    echo $$ > "$DIR/pid.new" && mv -f "$DIR/pid.new" "$DIR/pid"	# never an empty pid file
    trap 'qr_cleanup' EXIT
    trap 'exit 0' TERM INT HUP
    _pd=""
    if [ -f "$SECRET_MODES" ]; then _pd=$( . "$SECRET_MODES" && privdrop_opt net ); fi
    _l=$(_qr_led_node) && read -r _qr_led0 < "$_l" 2>/dev/null
    : > "$FLAG"
    _end=$(( $(_qr_now) + _secs ))
    _qr_log "QR window open for $_secs s ($_why)"
    qr_sound listen
    qr_led_blink_start
    _rc=1; _last=""
    while [ "$(_qr_now)" -lt "$_end" ]; do
        if [ -f "$LUMA" ] && mv -f "$LUMA" "$DIR/frame.y" 2>/dev/null; then
            _s=0
            # shellcheck disable=SC2086
            ( umask 077; exec nice -n 19 "$SCAN" $_pd < "$DIR/frame.y" > "$DIR/wifi.txt" 2> "$DIR/status" ) || _s=$?
            rm -f "$DIR/frame.y"
            case "$_s" in
                0) if qr_apply "$_was"; then _rc=0; break; fi
                   [ "$(_qr_now)" -lt "$_end" ] && : > "$FLAG" ;;
                4) _r=$(sed -n 's/^refused: //p' "$DIR/status" | head -c 120)
                   if [ "$_r" != "$_last" ]; then _qr_log "QR code refused: $_r"; qr_sound fail; _last=$_r; fi ;;
            esac
            rm -f "$DIR/wifi.txt" "$DIR/status"
        fi
        sleep "${QR_FRAME_S:-1}"
    done
    [ "$_rc" = 0 ] || _qr_log "QR window closed ($_why)"
    qr_led_blink_stop
    qr_cleanup
    trap - EXIT TERM INT HUP	# qr_boot runs several windows in one process
    return $_rc
}

# the boot windows: at boot, ~5 min and ~30 min after it (QR_BOOT_DELAYS: the waits before each), only while no
# network is configured
qr_boot()
{
    for _d in ${QR_BOOT_DELAYS:-0 240 1440}; do
        sleep "$_d"
        qr_configured && return 0
        qr_allowed || return 0
        qr_dir_held && continue
        qr_run "${QR_BOOT_WINDOW_S:-60}" boot 0 && return 0
    done
    return 0
}

case "${0##*/}" in
    qr-wifi.sh)
        case "$1" in
            open)
                qr_allowed || exit 3
                qr_dir_held && exit 0
                _w=${4:-}
                [ -n "$_w" ] || { qr_link_ok && _w=1 || _w=0; }
                ( sh "$0" run "${2:-60}" "${3:-manual}" "$_w" ) </dev/null >/dev/null 2>&1 &
                ;;
            run) qr_allowed || exit 3; qr_run "$2" "$3" "$4" ;;
            close) qr_window_up && kill "$(cat "$DIR/pid")" 2>/dev/null; exit 0 ;;
            boot) qr_boot ;;
            status) echo "window=$(qr_window_up && echo 1 || echo 0)" ;;
            *) echo "usage: $0 open [seconds] [why] [was_up] | close | boot | status" >&2; exit 2 ;;
        esac ;;
esac
