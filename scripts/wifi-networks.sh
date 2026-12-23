#!/bin/sh
# wifi-networks.sh: the saved Wi-Fi networks of config/wpa_supplicant.conf, in order of preference (first = main).
#
# wpa_supplicant joins the enabled network of highest priority it can see and moves to the next one by itself when that
# one disappears. This script only edits the file (scripts/action.d/network.sh calls it under cfg_lock, then runs
# v3/linux66-sd/wifi-apply); scripts/wifi-failover.sh brings the camera back to the main network. Passwords are never printed.
#
#   wifi-networks.sh list CONF [LIVE]       JSON array: {"n":0,"ssid":"...","secured":true,"connected":false}
#                                           LIVE: place in the file of the network joined now
#   wifi-networks.sh add CONF CRED          CRED: file with the name on line 1, the password on line 2. A new network goes
#                                           last; one already saved keeps its place and gets the new password.
#   wifi-networks.sh first CONF N SSID      network N becomes the main one
#   wifi-networks.sh up CONF N SSID         one place up
#   wifi-networks.sh del CONF N SSID        removed
#   (N counts from 0 in the order of "list"; SSID must be its name: a page that is out of date changes nothing)
# Exit: 0 done, 2 usage or unreadable file, 3 N / SSID do not match, 4 already WN_MAX (4) networks, 5 the last one stays

WN_MAX=4	# what the settings export and import carry (config_exchange.cgi)

op=$1; conf=$2
case "$op" in list|add|first|up|del) ;; *) echo "usage: $0 list|add|first|up|del CONF ..." >&2; exit 2 ;; esac
[ -r "$conf" ] || exit 2

# Blocks sorted by priority (highest first, file order between equals), each kept as it is except its priority line.
# Values go through the environment: awk -v would interpret backslashes.
wn_awk()
{
    WN_OP="$op" WN_N="$1" WN_SSID="$2" WN_LIVE="$3" WN_CRED="$4" WN_MAX="$WN_MAX" awk '
    BEGIN { n = 0 }
    function name(b,   k, a, i, l) {
        k = split(b, a, "\n")
        for (i = 1; i <= k; i++) { l = a[i]; if (l ~ /^[ \t]*ssid=/) { sub(/^[ \t]*ssid=/, "", l); sub(/[ \t]*$/, "", l)
            if (l ~ /^".*"$/) l = substr(l, 2, length(l) - 2); return l } }
        return "" }
    function js(s) { gsub(/[\001-\037\177]/, "", s); gsub(/\\/, "\\\\", s); gsub(/"/, "\\\"", s); return s }
    function swap(i, j,   t) { t = o[i]; o[i] = o[j]; o[j] = t }
    { sub(/\r$/, "") }
    /^[ \t]*network=\{/ { inb = 1; b = ""; p = 0; next }
    inb && /^[ \t]*\}/ { inb = 0; if (name(b) != "") { blk[n] = b; pr[n] = p; o[n] = n; n++ } else dead++; next }
    inb && /^[ \t]*priority=/ { l = $0; sub(/^[ \t]*priority=/, "", l); p = l + 0; next }
    inb { b = b $0 "\n"; next }
    { head = head $0 "\n" }
    END {
        op = ENVIRON["WN_OP"]; N = ENVIRON["WN_N"]; want = ENVIRON["WN_SSID"]; max = ENVIRON["WN_MAX"] + 0
        for (i = 1; i < n; i++) for (j = i; j > 0 && pr[o[j]] > pr[o[j - 1]]; j--) swap(j, j - 1)
        if (op == "list") {
            printf "["
            for (i = 0; i < n; i++) printf "%s{\"n\":%d,\"ssid\":\"%s\",\"secured\":%s,\"connected\":%s}", (i ? "," : ""), i,
                js(name(blk[o[i]])), (blk[o[i]] ~ /(^|\n)[ \t]*(psk|sae_password)=/ ? "true" : "false"),
                (ENVIRON["WN_LIVE"] != "" && ENVIRON["WN_LIVE"] + 0 == o[i] && dead == 0 ? "true" : "false")
            print "]"; exit 0 }
        if (op == "add") {
            cred = ENVIRON["WN_CRED"]; if ((getline s < cred) <= 0) exit 2
            if ((getline k < cred) <= 0) k = ""
            nb = "\tssid=\"" s "\"\n\tscan_ssid=1\n" (k != "" ? "\tkey_mgmt=WPA-PSK\n\tpsk=\"" k "\"\n" : "\tkey_mgmt=NONE\n")
            at = -1
            for (i = 0; i < n; i++) if (name(blk[o[i]]) == s) { if (at < 0) { at = i; blk[o[i]] = nb } else gone[i] = 1 }
            if (at < 0) { if (n >= max) exit 4; blk[n] = nb; o[n] = n; n++ }
        } else {
            if (N !~ /^[0-9]+$/ || N + 0 >= n || name(blk[o[N + 0]]) != want) exit 3
            N += 0
            if (op == "del") { if (n < 2) exit 5; gone[N] = 1 }
            if (op == "up" && N > 0) swap(N, N - 1)
            if (op == "first") for (i = N; i > 0; i--) swap(i, i - 1)
        }
        printf "%s", head
        left = 0; for (i = 0; i < n; i++) if (!(i in gone)) left++
        for (i = 0; i < n; i++) if (!(i in gone)) printf "network={\n%s\tpriority=%d\n}\n", blk[o[i]], left--
    }' "$conf"
}

case "$op" in
    list) wn_awk "" "" "$3" ""; exit $? ;;
    add) [ -r "$3" ] || exit 2; set -- "" "" "" "$3" ;;
    *) set -- "$3" "$4" "" "" ;;
esac
tmp="$conf.tmp.$$"
( umask 077; wn_awk "$@" > "$tmp" ); rc=$?
if [ "$rc" = 0 ] && grep -q '^network={' "$tmp" && chmod 600 "$tmp" && mv -f "$tmp" "$conf"; then exit 0; fi
rm -f "$tmp"
[ "$rc" = 0 ] && rc=2
exit "$rc"
