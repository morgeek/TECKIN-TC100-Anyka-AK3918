#!/bin/sh
# wifi-rescue.sh — rescue Wi-Fi access point when the camera loses its Wi-Fi.
#
# When the station (wlan0) stays without a working link for WIFI_RESCUE_AFTER_MIN
# minutes, an access point starts and udhcpd hands out 10.42.0.10-50: the web
# interface is then at http://10.42.0.1 to fix the Wi-Fi settings.
#
#   wifi-rescue.sh run              the watcher (controlscripts/wifi-rescue)
#   wifi-rescue.sh start-ap [why]   start now (reset button held 3-7 s), for at
#                                   least WIFI_RESCUE_MANUAL_MIN minutes; any reason but
#                                   "manual" and "qr-*" also opens a 60 s QR window (scripts/qr-wifi.sh)
#   wifi-rescue.sh stop-ap          stop now
#   wifi-rescue.sh status           ap=0|1, ssid, password
#
# Linux 6.6 (/tmp/linux66): rtl8xxxu has one interface. The access point takes wlan0 itself
# (wpa_supplicant in access point mode, nl80211, + busybox udhcpd, web interface at http://10.42.0.1): the station is
# stopped meanwhile. Item F2: wpa_supplicant (mode=2, built with CONFIG_AP) replaces hostapd; hostapd is still used
# when WIFI_RESCUE_HOSTAPD=1, and when wpa_supplicant does not bring the access point up (a build without CONFIG_AP).
# The access point stays up WIFI_RESCUE_MANUAL_MIN minutes (and while a device uses it, up to the hard cap
# WIFI_RESCUE_MAX_MIN from its start), then the station tries again (v3/linux66-sd/wifi-apply) for
# WIFI_RESCUE_AFTER_MIN minutes before the next access point.
# Saving Wi-Fi settings in the web page (wifi-apply) also ends the access point.
#
# boot.conf: WIFI_RESCUE=1 (default; 0 = no access point, not even with the
# button), WIFI_RESCUE_AFTER_MIN=10, WIFI_RESCUE_MANUAL_MIN=15, WIFI_RESCUE_MAX_MIN=30,
# WIFI_RESCUE_SSID (default TC100-<last 4 hex of the MAC>), WIFI_RESCUE_PSK
# (default: the fixed, documented "tc100rescue", owner's decision 2026-11-03;
# changeable in Settings), WIFI_RESCUE_CHANNEL (used when the station is not
# associated, default 6), WIFI_COUNTRY (scripts/wifi-country.sh), WIFI_RESCUE_HOSTAPD=1 (hostapd instead of
# wpa_supplicant for the access point). WPA2-PSK only, never an open network.

CONF="${WR_BOOT_CONF:-/mnt/config/boot.conf}"
AP_IP=10.42.0.1
RUN="${WR_RUN:-/tmp/wifi-rescue}"
STA="${WR_STA:-wlan0}"
# 3.0 only (Linux 6.6): one interface, the access point takes wlan0 itself.
AP="${WR_AP:-wlan0}"
# The hostapd (nl80211) of the flash image, on PATH (/mnt/ext/bin).
HOSTAPD="${WR_HOSTAPD:-}"
if [ -z "$HOSTAPD" ]; then
    HOSTAPD="$(command -v hostapd 2>/dev/null)"
    [ -n "$HOSTAPD" ] || HOSTAPD=/mnt/ext/bin/hostapd
fi
# wpa_supplicant (initramfs) and wpa_cli (flash image) for the access point of item F2
WPAS="${WR_WPAS:-wpa_supplicant}"
WPA_CLI="${WR_WPA_CLI:-}"
if [ -z "$WPA_CLI" ]; then
    WPA_CLI="$(command -v wpa_cli 2>/dev/null)"
    [ -n "$WPA_CLI" ] || WPA_CLI=/mnt/ext/bin/wpa_cli	# not in the initramfs: the flash image has it
fi
WEB_URL="http://$AP_IP"
SYS_NET="${WR_SYS_NET:-/sys/class/net}"
PROC_ARP="${WR_PROC_ARP:-/proc/net/arp}"
STEP="${WR_STEP:-30}"

_wr_kv() { sed -n "s/^$1=\"\{0,1\}\([^\"]*\)\"\{0,1\}$/\1/p" "$CONF" 2>/dev/null | tail -n 1; }
_wr_log() { logger -t tc100-event -p user.warn "wifi-rescue: $*" 2>/dev/null; echo "$(date '+%F %T' 2>/dev/null) $*" >> "$RUN/log"; }

# Persistent password file: /mnt/config, kept in the flash settings slots (3.0) or on the card. (The /etc/jffs2 path
# of 2.x was taken only when /tmp/tc100-storage said "flash", which 3.0 never writes.)
_wr_pskfile()
{
    echo "${WR_PSK_FILE:-/mnt/config/wifi_rescue.psk}"
}

wr_psk()
{
    _p="$(_wr_kv WIFI_RESCUE_PSK)"
    # printf, not echo: a backslash in the password stays as typed with every shell
    if [ "${#_p}" -ge 8 ] && [ "${#_p}" -le 63 ]; then printf '%s\n' "$_p"; return; fi
    _f="$(_wr_pskfile)"
    read -r _p < "$_f" 2>/dev/null
    if [ "${#_p}" -ge 8 ] && [ "${#_p}" -le 63 ]; then printf '%s\n' "$_p"; return; fi

    # Default fixed and documented rescue password
    _p="tc100rescue"
    mkdir -p "${_f%/*}" 2>/dev/null
    ( umask 077; echo "$_p" > "$_f" )
    echo "$_p"
}

wr_ssid()
{
    _s="$(_wr_kv WIFI_RESCUE_SSID)"
    if [ -z "$_s" ]; then
        read -r _mac < "$SYS_NET/$STA/address" 2>/dev/null
        _m="${_mac#??:??:??:??:}"; _m="${_m%%:*}${_m#*:}"
        _s="TC100-$(echo "$_m" | awk '{ print toupper($0) }')"
    fi
    echo "$_s"
}

_wr_carrier() { _c=0; read -r _c < "$SYS_NET/$STA/carrier" 2>/dev/null; [ "$_c" = 1 ]; }

# Default gateway on the station interface. On Linux 6.6 the rescue AP shares wlan0 (AP == STA), so filtering
# "$NF != AP" excluded wlan0 itself and made wr_link_ok() fail on every check (2026-11-28, UP32-SD-ESSAI).
_wr_gw()
{
    if [ "$AP" = "$STA" ]; then
        wr_ap_up && return 0
        ${WR_ROUTE:-route} -n 2>/dev/null | awk '$1 == "0.0.0.0" && $NF == "'"$STA"'" { print $2; exit }'
    else
        ${WR_ROUTE:-route} -n 2>/dev/null | awk '$1 == "0.0.0.0" && $NF != "'"$AP"'" { print $2; exit }'
    fi
}

# Link usable: associated and the gateway answers, or another machine when it is silent (link-peers.sh, see net-guard.sh).
wr_link_ok()
{
    _wr_carrier || return 1
    _g="$(_wr_gw)"
    [ -n "$_g" ] || return 1
    ${WR_PING:-ping} -c 1 -W 3 "$_g" >/dev/null 2>&1 && return 0
    case "$(_wr_kv NET_GUARD_PEERS)" in 0|no|off|false) return 1 ;; esac
    wr_ap_up && return 1	# the clients of the rescue access point prove nothing
    _lib="${WR_PEERS_LIB:-/mnt/scripts/link-peers.sh}"
    [ -r "$_lib" ] && . "$_lib" || return 1
    LP_PING="${WR_PING:-ping}"
    lp_alive "$_g" "$(_wr_kv NET_GUARD_PING)"
}

_wr_channel()
{
    if _wr_carrier; then
        if command -v iw >/dev/null 2>&1; then
            _c="$(iw dev "$STA" info 2>/dev/null | awk '$1 == "channel" { print $2; exit }')"
            case "$_c" in [1-9]|1[0-3]) echo "$_c"; return ;; esac
        fi
        _f="$(iwconfig "$STA" 2>/dev/null | sed -n 's/.*Frequency[:=]\([0-9.]*\).*/\1/p')"
        case "$_f" in
            2.412) echo 1; return ;; 2.417) echo 2; return ;; 2.422) echo 3; return ;;
            2.427) echo 4; return ;; 2.432) echo 5; return ;; 2.437) echo 6; return ;;
            2.442) echo 7; return ;; 2.447) echo 8; return ;; 2.452) echo 9; return ;;
            2.457) echo 10; return ;; 2.462) echo 11; return ;; 2.467) echo 12; return ;;
            2.472) echo 13; return ;;
        esac
    fi
    _c="$(_wr_kv WIFI_RESCUE_CHANNEL)"
    case "$_c" in [1-9]|1[0-3]) echo "$_c" ;; *) echo 6 ;; esac
}

# The country of boot.conf (WIFI_COUNTRY, scripts/wifi-country.sh): the access point follows its rules too.
_wr_country() { _c="$(_wr_kv WIFI_COUNTRY)"; case "$_c" in [A-Z][A-Z]) printf 'country_code=%s\nieee80211d=1' "$_c" ;; esac; }

# The pid of the access point process, hostapd or wpa_supplicant, is in $RUN/hostapd.pid (the historical name, read
# by net-guard.sh, wifi-try.sh and wifi-apply); $RUN/ap.tool says which program it is.
wr_ap_up() { [ -f "$RUN/hostapd.pid" ] && kill -0 "$(cat "$RUN/hostapd.pid" 2>/dev/null)" 2>/dev/null; }

# _wr_wpas_ap <channel> <psk>: the access point with wpa_supplicant (mode=2). Returns 0 once wpa_cli reports the AP
# up, 1 otherwise (the process is then stopped and the pid file removed).
_wr_wpas_ap()
{
    command -v "$WPAS" >/dev/null 2>&1 || { _wr_log "no $WPAS"; return 1; }
    _cc="$(_wr_kv WIFI_COUNTRY)"
    ( umask 077; {
        echo "ctrl_interface=$RUN/ctrl"
        case "$_cc" in [A-Z][A-Z]) echo "country=$_cc" ;; esac
        echo "max_num_sta=4"
        echo "network={"
        printf '\tssid="%s"\n' "$(wr_ssid)"
        echo "	mode=2"
        echo "	frequency=$((2407 + 5 * $1))"
        echo "	key_mgmt=WPA-PSK"
        echo "	proto=RSN"
        echo "	pairwise=CCMP"
        echo "	group=CCMP"
        printf '\tpsk="%s"\n' "$2"
        echo "	beacon_int=100"
        echo "}"
      } > "$RUN/wpa-ap.conf" )
    "$WPAS" -B -D nl80211 -i "$AP" -P "$RUN/hostapd.pid" -c "$RUN/wpa-ap.conf" >> "$RUN/log" 2>&1
    _n=0
    while [ "$_n" -lt "${WR_AP_WAIT:-8}" ]; do
        _st="$("$WPA_CLI" -p "$RUN/ctrl" -i "$AP" status 2>/dev/null)"
        case "$_st" in *mode=AP*wpa_state=COMPLETED*|*wpa_state=COMPLETED*mode=AP*) echo wpa_supplicant > "$RUN/ap.tool"; return 0 ;; esac
        sleep 1; _n=$((_n + 1))
    done
    _wr_log "wpa_supplicant did not bring the access point up (state: $(echo "$_st" | sed -n 's/^wpa_state=//p'))"
    # stop it and wait for its exit (up to 3 s): hostapd cannot take wlan0 while it still holds it
    _p="$(cat "$RUN/hostapd.pid" 2>/dev/null)"
    rm -f "$RUN/hostapd.pid"
    if [ -n "$_p" ] && kill "$_p" 2>/dev/null; then
        _n=0
        while [ "$_n" -lt 6 ] && kill -0 "$_p" 2>/dev/null; do sleep 0.5 2>/dev/null || sleep 1; _n=$((_n + 1)); done
    fi
    return 1
}

# _wr_hostapd_ap <channel> <psk>: the access point with hostapd (before item F2, and its fallback)
_wr_hostapd_ap()
{
    [ -x "$HOSTAPD" ] || { _wr_log "no hostapd ($HOSTAPD)"; return 1; }
    ( umask 077; cat > "$RUN/hostapd.conf" <<EOF
interface=$AP
driver=nl80211
ctrl_interface=$RUN/ctrl
ssid=$(wr_ssid)
channel=$1
hw_mode=g
$(_wr_country)
ieee80211n=1
wmm_enabled=1
beacon_int=100
max_num_sta=4
ignore_broadcast_ssid=0
wpa=2
wpa_key_mgmt=WPA-PSK
rsn_pairwise=CCMP
wpa_passphrase=$2
EOF
    )
    "$HOSTAPD" -B -P "$RUN/hostapd.pid" "$RUN/hostapd.conf" >> "$RUN/log" 2>&1
    sleep 2
    wr_ap_up && echo hostapd > "$RUN/ap.tool"
}

# Devices on the access point: neighbours seen on wlan1 (ARP complete).
wr_ap_clients() { awk -v d="$AP" '$6 == d && $3 == "0x2" { n++ } END { print n + 0 }' "$PROC_ARP" 2>/dev/null; }

wr_start_ap()
{
    wr_ap_up && return 0
    [ -d "$SYS_NET/$AP" ] || { _wr_log "no $AP interface"; return 1; }
    _psk="$(wr_psk)" || { _wr_log "no password"; return 1; }
    mkdir -p "$RUN"; chmod 700 "$RUN"
    # one interface: the station gives wlan0 to the access point
    killall wpa_supplicant udhcpc 2>/dev/null
    sleep 1
    ip addr flush dev "$AP" 2>/dev/null
    ip link set "$AP" down 2>/dev/null
    _ch="$(_wr_channel)"
    rm -f "$RUN/ap.tool"
    cat > "$RUN/udhcpd.conf" <<EOF
start 10.42.0.10
end 10.42.0.50
interface $AP
max_leases 8
lease_file $RUN/udhcpd.leases
pidfile $RUN/udhcpd.pid
option subnet 255.255.255.0
option lease 3600
EOF
    : > "$RUN/udhcpd.leases"
    if [ "$(_wr_kv WIFI_RESCUE_HOSTAPD)" = 1 ] || ! _wr_wpas_ap "$_ch" "$_psk"; then
        _wr_hostapd_ap "$_ch" "$_psk"
    fi
    if ! wr_ap_up; then
        _wr_log "the access point did not start"
        ( sh "${WR_WIFI_APPLY:-/mnt/v3/linux66-sd/wifi-apply}" 0 ) </dev/null >/dev/null 2>&1 &
        return 1
    fi
    ifconfig "$AP" "$AP_IP" netmask 255.255.255.0 up
    # Foreground + $!: busybox udhcpd did not write its pidfile on a TC100,
    # so stop-ap left it running.
    udhcpd -f "$RUN/udhcpd.conf" >> "$RUN/log" 2>&1 &
    echo $! > "$RUN/udhcpd.pid"
    date +%s > "$RUN/since"
    _wr_log "access point $(wr_ssid) up on channel $_ch with $(cat "$RUN/ap.tool" 2>/dev/null) (${1:-manual}), web at $WEB_URL"
}

wr_stop_ap()
{
    [ -f "$RUN/udhcpd.pid" ] && kill "$(cat "$RUN/udhcpd.pid")" 2>/dev/null
    # hostapd / wpa_supplicant must exit cleanly (SIGTERM), or the driver keeps the AP half up.
    [ -f "$RUN/hostapd.pid" ] && kill "$(cat "$RUN/hostapd.pid")" 2>/dev/null
    sleep 2
    ifconfig "$AP" down 2>/dev/null
    rm -f "$RUN/hostapd.pid" "$RUN/udhcpd.pid" "$RUN/since" "$RUN/manual_until" "$RUN/hostapd.conf" "$RUN/wpa-ap.conf" "$RUN/ap.tool"
    _wr_log "access point down (${1:-manual})"
    # wlan0 back to the station (wpa_supplicant, DHCP)
    ip addr flush dev "$AP" 2>/dev/null
    ( sh "${WR_WIFI_APPLY:-/mnt/v3/linux66-sd/wifi-apply}" 0 ) </dev/null >/dev/null 2>&1 &
}

# _wr_wait <seconds>: sleep without a fork (read on a private FIFO times out).
_wr_wait()
{
    if [ -p "$RUN/tick" ] && read -t "$1" _x <> "$RUN/tick" 2>/dev/null; then :; else
        [ -p "$RUN/tick" ] || sleep "$1"
    fi
}

wr_run()
{
    mkdir -p "$RUN"; chmod 700 "$RUN"
    [ -p "$RUN/tick" ] || mkfifo "$RUN/tick" 2>/dev/null
    _bad=0; _good=0
    _after=$(( $(_wr_kv WIFI_RESCUE_AFTER_MIN | awk '{ v = $1 + 0; print (v >= 2 ? v : 10) }') * 60 ))
    while :; do
        if wr_link_ok; then _good=$((_good + STEP)); _bad=0; else _bad=$((_bad + STEP)); _good=0; fi
        if wr_ap_up; then
            _now=$(date +%s); _mu=0; read -r _mu < "$RUN/manual_until" 2>/dev/null
            # no station while the access point has wlan0: after its window, retry the station. Devices on the
            # access point keep it up, but never past the hard cap (WIFI_RESCUE_MAX_MIN from its start): a neighbour
            # with the rescue password must not keep the camera off its own Wi-Fi for ever.
            [ "${_mu:-0}" -gt 0 ] || { _mu=$(( _now + $(_wr_kv WIFI_RESCUE_MANUAL_MIN | awk '{ v = $1 + 0; print (v >= 1 ? v : 15) }') * 60 )); echo "$_mu" > "$RUN/manual_until"; }
            _since=0; read -r _since < "$RUN/since" 2>/dev/null
            case "$_since" in ''|*[!0-9]*) _since=$_now ;; esac
            # (a boot.conf from before the key: the default; an empty value would make the arithmetic fail)
            _mx=$(_wr_kv WIFI_RESCUE_MAX_MIN); case "$_mx" in ''|*[!0-9]*|0) _mx=30 ;; esac
            _hard=$(( _since + _mx * 60 ))
            if [ "${_now:-0}" -ge "$_mu" ]; then
                if [ "$(wr_ap_clients)" = 0 ]; then
                    wr_stop_ap "station retry"; _bad=0; _good=0
                elif [ "$_now" -ge "$_hard" ]; then
                    wr_stop_ap "station retry, hard cap with devices connected"; _bad=0; _good=0
                fi
            fi
        elif [ "$_bad" -ge "$_after" ]; then
            wr_start_ap "no wifi for $((_bad / 60)) min" || _bad=0
        fi
        echo "ap=$(wr_ap_up && echo 1 || echo 0) link_bad_s=$_bad link_good_s=$_good" > "$RUN/state"
        _wr_wait "$STEP"
    done
}

case "${0##*/}" in
    wifi-rescue.sh)
        case "$1" in
            run) wr_run ;;
            start-ap)
                # The button only works with the feature on; "manual" (shell) always.
                _wr_on=$(_wr_kv WIFI_RESCUE)
                if [ "${2:-manual}" != manual ] && [ "${_wr_on:-1}" != 1 ]; then exit 3; fi
                mkdir -p "$RUN"
                echo $(( $(date +%s) + $(_wr_kv WIFI_RESCUE_MANUAL_MIN | awk '{ v = $1 + 0; print (v >= 1 ? v : 15) }') * 60 )) > "$RUN/manual_until"
                # [qrwifi-3.5] the same press opens a 60 s QR window (scripts/qr-wifi.sh, roadmap 3.5.0 R3); the link is
                # checked before the access point takes wlan0: a QR code that replaces a working network is notified.
                # Not for "manual" (a shell) nor "qr-*" (qr-wifi.sh brings the access point back after a rollback)
                _wr_qr="${WR_QR:-/mnt/scripts/qr-wifi.sh}"
                case "${2:-manual}" in manual|qr-*) _wr_qr= ;; esac
                if [ -n "$_wr_qr" ] && [ -f "$_wr_qr" ]; then
                    _wr_up=0; wr_ap_up || { wr_link_ok && _wr_up=1; }
                    sh "$_wr_qr" open 60 button "$_wr_up" </dev/null >/dev/null 2>&1
                fi
                wr_start_ap "${2:-manual}" ;;
            stop-ap) wr_ap_up && wr_stop_ap "${2:-manual}" ;;
            status)
                echo "ap=$(wr_ap_up && echo 1 || echo 0)"
                echo "ssid=$(wr_ssid)"
                echo "psk=$(wr_psk)"
                echo "clients=$(wr_ap_clients)" ;;
            *) echo "usage: $0 run | start-ap [reason] | stop-ap | status" >&2; exit 2 ;;
        esac ;;
esac
