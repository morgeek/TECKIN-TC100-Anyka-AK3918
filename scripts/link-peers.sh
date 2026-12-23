#!/bin/sh
# link-peers.sh: a second proof that the network works, for net-guard.sh and wifi-rescue.sh (sourced, no output).
#
# Both trusted the ping of the default gateway alone. Some routers answer only part of the pings: on 2026-12-22 the
# owner's box dropped 20-60 % of them for a day while the cameras reached each other (2 % lost) and the Internet (0 %):
# 120 false alarms, 23 needless Wi-Fi reassociations. So when the gateway is silent, other machines are pinged before
# the link is called down: the address NET_GUARD_PING of boot.conf, the machines that hold a TCP connection with the
# camera now (recorder, MQTT broker, browser: /proc/net/tcp), the DNS servers of /etc/resolv.conf. A ping and not the
# mere existence of the connection: it stays ESTABLISHED for minutes on a dead link. Nothing outside the user's own
# settings is contacted. No fork except the pings.
#
#   lp_alive GATEWAY [EXTRA]    0 = one of them answered ($LP_WHO: which). At most LP_MAX (4) pings of 2 s.

# candidate $1 into $_lp_l, once; never the gateway, loopback or an empty address
_lp_add()
{
    case "$1" in ''|*[!0-9.]*|0.*|127.*|"$_lp_gw") return 0 ;; esac
    case " $_lp_l " in *" $1 "*) return 0 ;; esac
    _lp_l="$_lp_l $1"
}

lp_alive()
{
    _lp_gw=$1; _lp_l=; LP_WHO=
    _lp_add "$2"
    if [ -r "${LP_TCP:-/proc/net/tcp}" ]; then
        while read -r _ _lpa _lpr _lps _; do
            [ "$_lps" = 01 ] || continue		# ESTABLISHED
            _lpa=${_lpa%:*}; _lpr=${_lpr%:*}
            [ "$_lpa" = "$_lpr" ] && continue	# the camera talking to its own address: proves nothing
            case "$_lpr" in [0-9A-F][0-9A-F][0-9A-F][0-9A-F][0-9A-F][0-9A-F][0-9A-F][0-9A-F]) ;; *) continue ;; esac
            _lp4=${_lpr%??????}; _lp3=${_lpr#??}; _lp3=${_lp3%????}; _lp2=${_lpr#????}; _lp2=${_lp2%??}
            _lp_add "$((0x${_lpr#??????})).$((0x$_lp2)).$((0x$_lp3)).$((0x$_lp4))"
        done < "${LP_TCP:-/proc/net/tcp}"
    fi
    if [ -r "${LP_RESOLV:-/etc/resolv.conf}" ]; then
        while read -r _lpk _lpv _; do
            [ "$_lpk" = nameserver ] && _lp_add "$_lpv"
        done < "${LP_RESOLV:-/etc/resolv.conf}"
    fi
    _lpn=0
    for _lpv in $_lp_l; do
        [ "$_lpn" -lt "${LP_MAX:-4}" ] || break
        _lpn=$((_lpn + 1))
        ${LP_PING:-ping} -c 1 -W 2 "$_lpv" >/dev/null 2>&1 && { LP_WHO=$_lpv; return 0; }
    done
    return 1
}
