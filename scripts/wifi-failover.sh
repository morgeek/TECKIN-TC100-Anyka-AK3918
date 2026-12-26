#!/bin/sh
# wifi-failover.sh: several saved Wi-Fi networks (scripts/wifi-networks.sh), one main and its backups.
#
# wpa_supplicant changes network by itself when the current one disappears. Missing without this script:
#   - an access point still there with nothing behind it: scripts/net-guard.sh calls "next" after 2 min without network;
#   - the way back: on a backup for WIFI_FAILBACK_MIN (10) minutes, the main network is looked for every 5 min and joined
#     again when seen twice in a row at WF_MIN_DBM (-75) or better. When it does not hold (back on a backup within the
#     hour) the wait doubles, up to 2 h, so that a sick access point does not cut the video every 10 minutes;
#   - the address: after a change of network the gateway must answer, else a new lease is asked for.
# While the camera is on a backup the main network is set aside (disable_network): any scan, ours or that of
# wifi-roam.sh, would otherwise join it at once, whatever its signal and however often it just failed (IPCAM1 2026-12-24).
# It is allowed again to go back, and as soon as the backup is lost.
# One saved network: nothing is done, nothing is forked.
#
#   wifi-failover.sh once     the check (housekeeper job, every minute)
#   wifi-failover.sh multi    0 = at least two saved networks
#   wifi-failover.sh next     leave the current network for another one now (0 = joined, 1 = none could be joined)
# boot.conf: WIFI_FAILBACK=1 (0 = stay on the backup until it fails), WIFI_FAILBACK_MIN=10 (2-120)

CONF="${WF_CONF:-/etc/wpa_supplicant.conf}"	# the copy wpa_supplicant runs on
BOOT="${WF_BOOT:-/mnt/config/boot.conf}"
ST="${WF_STATE:-/tmp/wifi-failover}"
MIN_DBM="${WF_MIN_DBM:--75}"
PATH="$PATH:/mnt/ext/bin"
W() { ${WF_WPA_CLI:-wpa_cli} -i wlan0 "$@" 2>/dev/null; }
log() { logger -t tc100-event -p user.notice "wifi-failover: $*" 2>/dev/null; }

# number of networks into $NETS, place in the file of the main one (highest priority, first of the file between equals) into $MAIN
nets()
{
    NETS=0; MAIN=0; _best=-1; _p=0
    [ -r "$CONF" ] || return 0
    while read -r _l || [ -n "$_l" ]; do
        case "$_l" in
            network=\{*) _p=0 ;;
            priority=*) _p=${_l#priority=}; case "$_p" in ''|*[!0-9]*) _p=0 ;; esac ;;
            \}*) [ "$_p" -gt "$_best" ] && { _best=$_p; MAIN=$NETS; }; NETS=$((NETS + 1)) ;;
        esac
    done < "$CONF"
}
kv() { _v=; while IFS= read -r _l || [ -n "$_l" ]; do case "$_l" in "$1="*) _v=${_l#*=}; _v=${_v#\"}; _v=${_v%\"} ;; esac; done < "$BOOT" 2>/dev/null; }
num() { _f=; [ -r "$ST/$1" ] && read -r _f < "$ST/$1"; case "$_f" in ''|*[!0-9]*) _f=$2 ;; esac; }
# state of the station into $STATE, $ID and $SSID (text as wpa_cli prints it)
status()
{
    STATE=; ID=; SSID=
    _s=$(W status) || return 1
    while IFS= read -r _l; do
        case "$_l" in wpa_state=*) STATE=${_l#*=} ;; id=*) ID=${_l#*=} ;; ssid=*) SSID=${_l#*=} ;; esac
    done <<X
$_s
X
    [ "$STATE" = COMPLETED ] && [ -n "$ID" ]
}
# id and name of the main network into $MID and $MNAME. wpa_supplicant numbers the networks in file order but goes on
# counting at each reconfigure (2, 3 then 4, 5: seen on IPCAM1 2026-12-24), so the place is looked up in its own list.
main_id()
{
    _s=$(W list_networks | awk -F'\t' -v at="$MAIN" '$1 ~ /^[0-9]+$/ { if (n++ == at) { print $1 "\t" $2; exit } }')
    MID=${_s%%	*}; MNAME=${_s#*	}
    [ -n "$MID" ]
}
# set the main network aside, once per numbering of the networks (a reconfigure allows them all again)
park() { _f=; [ -r "$ST/parked" ] && read -r _f < "$ST/parked"; [ "$_f" = "$MID" ] || { W disable_network "$MID" >/dev/null; echo "$MID" > "$ST/parked"; }; }
unpark() { [ -f "$ST/parked" ] || return 0; rm -f "$ST/parked"; W enable_network all >/dev/null; }
rescue_ap() { _f=; [ -r "${WF_WR_RUN:-/tmp/wifi-rescue}/hostapd.pid" ] && read -r _f < "${WF_WR_RUN:-/tmp/wifi-rescue}/hostapd.pid"; [ -n "$_f" ] && kill -0 "$_f" 2>/dev/null; }

next()
{
    status || return 1
    _old=$ID; _oname=$SSID
    log "no network behind \"$_oname\": trying another saved network"
    W enable_network all >/dev/null; W disable_network "$_old" >/dev/null; rm -f "$ST/parked"
    _i=0; _ok=1
    while [ "$_i" -lt "${WF_WAIT:-40}" ]; do
        sleep "${WF_STEP:-2}"; _i=$((_i + 2))
        status && [ "$ID" != "$_old" ] && { _ok=0; break; }
    done
    if [ "$_ok" = 0 ] && main_id && [ "$_old" = "$MID" ]; then	# the main one stays aside until "once" goes back to it
        mkdir -p "$ST"; echo "$MID" > "$ST/parked"
    else W enable_network "$_old" >/dev/null; fi
    [ "$_ok" = 0 ] || { log "no other saved network could be joined"; W reassociate >/dev/null; return 1; }
    return 0
}

once()
{
    nets; [ "$NETS" -ge 2 ] || return 0
    rescue_ap && return 0
    status && main_id || { unpark; return 0; }
    mkdir -p "$ST"
    if [ -n "$WF_NOW" ]; then t=$WF_NOW; else read -r t _ < /proc/uptime; t=${t%%.*}; fi
    # by name and rank, not by id (it changes at each reconfigure)
    _cur="$SSID"; [ "$ID" = "$MID" ] && _cur="$_cur (main)"
    was=; [ -r "$ST/net" ] && IFS= read -r was < "$ST/net"
    if [ "$was" != "$_cur" ]; then
        printf '%s\n' "$_cur" > "$ST/net"; echo "$t" > "$ST/since"; rm -f "$ST/seen" "$ST/scan"
        if [ -n "$was" ]; then
            log "network changed: now on \"$SSID\""
            # same local network behind both access points: the address stays good and nothing is cut
            ${WF_GW_OK:-sh "$0" gw} || { log "the gateway does not answer: new address"
                ${WF_LEASE:-sh "$0" lease} </dev/null >/dev/null 2>&1; }
        fi
        if [ "$ID" = "$MID" ]; then echo "$t" > "$ST/main_since"
        elif [ -f "$ST/back" ]; then	# it was brought back to the main network and left it again
            num hold 1; _h=$_f; num main_since 0
            if [ $((t - _f)) -lt 3600 ]; then [ "$_h" -lt 12 ] && _h=$((_h * 2)); else _h=1; fi
            echo "$_h" > "$ST/hold"; rm -f "$ST/back"
        fi
    fi
    [ "$ID" = "$MID" ] && { unpark; return 0; }
    park
    kv WIFI_FAILBACK; case "$_v" in 0|no|off|false) return 0 ;; esac
    kv WIFI_FAILBACK_MIN; _m=$_v; case "$_m" in ''|*[!0-9]*) _m=10 ;; esac
    [ "$_m" -lt 2 ] && _m=2; [ "$_m" -gt 120 ] && _m=120
    num hold 1; _m=$((_m * _f)); [ "$_m" -gt 120 ] && _m=120
    num since "$t"; [ $((t - _f)) -ge $((_m * 60)) ] || return 0
    num seen 0; _seen=$_f
    # first look, then every 5 min; the second look follows at the next check
    num scan 0; [ "$_f" -gt 0 ] && [ "$_seen" = 0 ] && [ $((t - _f)) -lt 300 ] && return 0
    echo "$t" > "$ST/scan"
    # up to three scans: one alone often misses an access point that is there (both cameras, 2026-12-24)
    _sig=; for _i in 1 2 3; do
        W scan >/dev/null; sleep "${WF_SCAN_WAIT:-5}"
        _sig=$(W scan_results | WF_NAME="$MNAME" awk -F'\t' 'NR > 1 && $5 == ENVIRON["WF_NAME"] && (b == "" || $3 + 0 > b) { b = $3 + 0 } END { print b }')
        [ -n "$_sig" ] && break
    done
    case "$_sig" in ''|*[!0-9-]*)
        # not seen: gone, or a hidden network, which only answers when it is called by its name (an allowed network with
        # scan_ssid=1). One look in six (30 min) allows it for one scan; nothing is cut when it is not there.
        echo 0 > "$ST/seen"; num miss 0; _f=$((_f + 1)); echo "$_f" > "$ST/miss"
        [ $((_f % 6)) = 0 ] && { unpark; W scan >/dev/null; sleep "${WF_SCAN_WAIT:-5}"; status && [ "$ID" != "$MID" ] && park; }
        return 0 ;;
    esac
    [ "$_sig" -ge "$MIN_DBM" ] || { echo 0 > "$ST/seen"; return 0; }
    [ "$_seen" -ge 1 ] || { echo 1 > "$ST/seen"; return 0; }
    echo 0 > "$ST/seen"; : > "$ST/back"
    log "main network \"$MNAME\" is back ($_sig dBm): joining it again"
    unpark; W reassociate >/dev/null	# a new choice among all the networks: the highest priority wins
}

case "$1" in
    once) once ;;
    multi) nets; [ "$NETS" -ge 2 ] ;;
    next) nets; [ "$NETS" -ge 2 ] || exit 1; next ;;
    gw)
        _gw=$(route -n 2>/dev/null | awk '$1 == "0.0.0.0" { print $2; exit }')
        [ -n "$_gw" ] || exit 1
        ping -c 1 -W 2 "$_gw" >/dev/null 2>&1 || ping -c 2 -W 2 "$_gw" >/dev/null 2>&1 && exit 0
        [ -r /mnt/scripts/link-peers.sh ] && . /mnt/scripts/link-peers.sh && lp_alive "$_gw" ;;
    lease) killall udhcpc 2>/dev/null; sleep 1; sh /mnt/v3/linux66-sd/net-apply ;;
    *) echo "usage: $0 once | multi | next" >&2; exit 2 ;;
esac
