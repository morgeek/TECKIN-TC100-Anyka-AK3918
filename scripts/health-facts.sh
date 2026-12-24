#!/bin/sh
# health-facts.sh: a few facts about the camera in one small file, for the Health page (www/cgi-bin/healthinfo.cgi) and
# the MQTT health message (scripts/mqtt-bridge.sh): housekeeper job, every 5 min; the page runs it once more when opened.
#
#   ssid=<name>            Wi-Fi network in use (printable, without " and \)
#   net=main|backup|only   its place among the saved networks
#   nets=<n>               saved networks
#   outage_s=<seconds>     length of the last network outage kept in the events (scripts/reboot-tracker.sh), empty = none
#   outage_at=<text>       when it ended, as the system log writes it (Dec 24 06:49:48)
#   cfg_pct=<0-100>        room taken in the flash slot of the settings, empty = not run from the flash
#   cfg_bytes=<bytes>
OUT="${HF_OUT:-/tmp/health-facts}"
CONF="${HF_WPA_CONF:-/etc/wpa_supplicant.conf}"
STATUS="${HF_CFG_STATUS:-/tmp/cfg-persist.status}"
EVENTS="${HF_EVENTS:-/tmp/log/events.log}"
LOGS="${HF_LOGS:-/var/log/messages.0 /var/log/messages}"
PATH="$PATH:/mnt/ext/bin"

ssid=; id=
st=$(${HF_WPA_CLI:-wpa_cli} -i wlan0 status 2>/dev/null)
while IFS= read -r l; do case "$l" in ssid=*) ssid=${l#ssid=} ;; id=*) id=${l#id=} ;; esac; done <<X
$st
X
case "$ssid" in *\\*|*\"*) ssid=$(printf '%b' "$ssid" | tr -d '\000-\037"\\\177') ;; esac

nets=0; best=-1; p=0; name=; main=
if [ -r "$CONF" ]; then
    while read -r l || [ -n "$l" ]; do
        case "$l" in
            network=\{*) p=0; name= ;;
            ssid=*) name=${l#ssid=}; name=${name#\"}; name=${name%\"} ;;
            priority=*) p=${l#priority=}; case "$p" in ''|*[!0-9]*) p=0 ;; esac ;;
            \}*) nets=$((nets + 1)); [ "$p" -gt "$best" ] && { best=$p; main=$name; } ;;
        esac
    done < "$CONF"
fi
net=only
if [ "$nets" -ge 2 ]; then net=backup; [ "$ssid" = "$main" ] && net=main; fi
[ -n "$ssid" ] || net=

# the newest line, from the system log, else from the events kept over the restart
# shellcheck disable=SC2086
o=$(cat "$EVENTS" $LOGS 2>/dev/null | sed -n 's/^\([A-Z][a-z][a-z] [ 0-9][0-9] [0-9:]*\) .*net-guard: network back after \([0-9]*\) s$/\2 \1/p' | tail -n 1)
outage_s=${o%% *}; outage_at=; [ -n "$o" ] && outage_at=${o#* }

pct=; bytes=
if [ -f "${HF_FLASHMODE:-/tmp/flashmode}" ]; then
    m=; [ -r "$STATUS" ] && while IFS= read -r l; do case "$l" in msg=*bytes*) m=$l ;; esac; done < "$STATUS"
    case "$m" in
        *' the settings take '*) bytes=${m#* the settings take } ;;	# almost full, too big
        *', '*' bytes)') bytes=${m##*, } ;;
    esac
    bytes=${bytes%% *}
    # no save since the start: measured once, then kept
    case "$bytes" in ''|*[!0-9]*)
        bytes=; [ -r "$OUT" ] && while IFS= read -r l; do case "$l" in cfg_bytes=*) bytes=${l#*=} ;; esac; done < "$OUT"
        [ -n "$bytes" ] || { bytes=$(sh "${HF_CFG_PERSIST:-/mnt/v3/linux66-sd/cfg-persist}" size 2>/dev/null); bytes=${bytes%% *}; } ;;
    esac
    case "$bytes" in ''|*[!0-9]*) bytes= ;; *) pct=$(((bytes * 100 + 18000) / 36000)) ;; esac
fi

printf 'ssid=%s\nnet=%s\nnets=%s\noutage_s=%s\noutage_at=%s\ncfg_pct=%s\ncfg_bytes=%s\n' \
    "$ssid" "$net" "$nets" "$outage_s" "$outage_at" "$pct" "$bytes" > "$OUT.$$" && mv -f "$OUT.$$" "$OUT"
