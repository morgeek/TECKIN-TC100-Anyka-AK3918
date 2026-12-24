#!/bin/sh
# healthinfo.cgi: the Health tab of Diagnostics, one screen: network, last outage, last restart, video, memory, room for
# the settings, last events. Plain facts read from small files; nothing is probed except the Wi-Fi status.

. /mnt/www/cgi-bin/func.cgi
rate_limit_check 30 60

echo "Content-type: text/html"
echo "Cache-Control: max-age=0, no-store, no-cache"
echo ""

T="${HI_TMP:-/tmp}"
sh "${HI_FACTS:-/mnt/scripts/health-facts.sh}" >/dev/null 2>&1
esc() { sed -e 's/&/\&amp;/g' -e 's/</\&lt;/g' -e 's/>/\&gt;/g'; }

ssid=; net=; nets=; outage_s=; outage_at=; cfg_pct=; cfg_bytes=
while IFS='=' read -r k v; do
  case "$k" in
    ssid) ssid=$(printf '%s' "$v" | esc) ;; net) net=$v ;; nets) nets=$v ;; outage_s) outage_s=$v ;; outage_at) outage_at=$v ;;
    cfg_pct) cfg_pct=$v ;; cfg_bytes) cfg_bytes=$v ;;
  esac
done 2>/dev/null < "$T/health-facts"

rssi=; loss=
while IFS='=' read -r k v; do
  case "$v" in ''|*[!0-9-]*) continue ;; esac
  case "$k" in rssi) rssi=$v ;; loss_pct_1h) loss=$v ;; esac
done 2>/dev/null < "$T/wifi-quality"

starts=; fails=
read -r line 2>/dev/null < "$T/tc100_rtsp.counters"
for w in $line; do case "$w" in starts=*) starts=${w#*=} ;; pic_fail=*) fails=${w#*=} ;; esac; done
case "$starts$fails" in *[!0-9]*) starts=; fails= ;; esac

avail=0; total=0
while read -r k v _; do case "$k" in MemTotal:) total=$v ;; MemAvailable:) avail=$v; break ;; esac; done < /proc/meminfo
read -r up _ < /proc/uptime; up=${up%.*}
why=; [ -r "$T/last-reboot-reason" ] && why=$(head -n 1 "$T/last-reboot-reason" | esc)

# good | warn | bad with its word: color is never alone
mark() { case "$1" in good) echo "<span class='tag is-success is-light'>Good</span>" ;; warn) echo "<span class='tag is-warning is-light'>Watch</span>" ;; *) echo "<span class='tag is-danger is-light'>Problem</span>" ;; esac; }
row() { echo "<dt>$1</dt><dd>$2</dd>"; }
dur() { if [ "$1" -ge 7200 ]; then echo "$(($1 / 3600)) h $(($1 % 3600 / 60)) min"; elif [ "$1" -ge 120 ]; then echo "$(($1 / 60)) min"; else echo "$1 s"; fi; }

echo "<div class='sysusage-grid'><div class='sysusage-side'>"
echo "<div class='card status_card sysusage-card'><header class='card-header'><p class='card-header-title'>Network</p></header><div class='card-content'><dl class='v2-facts'>"
if [ -n "$ssid" ]; then
  row "Wi-Fi network" "<span translate='no'>$ssid</span>"
  case "$net" in
    main) row "Role" "<span>Main network</span>" ;;
    backup) row "Role" "<span>Fallback network</span> $(mark warn)" ;;
    *) row "Role" "<span>Only saved network</span>" ;;
  esac
else row "Wi-Fi network" "<span>Not connected</span> $(mark bad)"; fi
if [ -n "$rssi" ]; then
  if [ "$rssi" -ge -67 ]; then s=good; elif [ "$rssi" -ge -75 ]; then s=warn; else s=bad; fi
  row "Signal" "$rssi dBm $(mark $s)"
fi
if [ -n "$loss" ]; then
  if [ "$loss" -le 2 ]; then s=good; elif [ "$loss" -le 10 ]; then s=warn; else s=bad; fi
  row "Packet loss (1 h)" "$loss % $(mark $s)"
fi
if [ -n "$outage_s" ]; then row "Last outage" "$(dur "$outage_s") ($outage_at)"; else row "Last outage" "<span>None recorded</span>"; fi
echo "</dl></div></div>"

echo "<div class='card status_card sysusage-card'><header class='card-header'><p class='card-header-title'>Camera</p></header><div class='card-content'><dl class='v2-facts'>"
row "Up for" "$(dur "$up")"
[ -n "$why" ] && row "Last restart" "$why"
if [ -n "$starts" ]; then
  s=good; [ "$fails" -gt 0 ] && s=warn
  row "Video server starts" "$starts"
  row "Failed pictures" "$fails $(mark $s)"
fi
if [ "$avail" -ge 8192 ]; then s=good; elif [ "$avail" -ge 5120 ]; then s=warn; else s=bad; fi
row "Memory available" "$((avail / 1024)).$((avail % 1024 * 10 / 1024)) / $((total / 1024)) MB $(mark $s)"
if [ -n "$cfg_pct" ]; then
  if [ "$cfg_pct" -le 85 ]; then s=good; elif [ "$cfg_pct" -le 100 ]; then s=warn; else s=bad; fi
  row "Settings memory" "$cfg_pct % ($((cfg_bytes / 1000)) / 36 KB) $(mark $s)"
fi
echo "</dl></div></div></div>"

echo "<div class='card status_card sysusage-card'><header class='card-header'><p class='card-header-title'>Last events</p></header><div class='card-content'>"
if [ -s "$T/log/events.log" ]; then
  echo "<pre translate='no'>$(tail -n 15 "$T/log/events.log" | awk '{ a[NR] = $0 } END { for (i = NR; i > 0; i--) print a[i] }' | esc)</pre>"
  echo "<p class='help'>Newest first, up to 15 minutes late.</p>"
else echo "<p>None recorded</p>"; fi
echo "</div></div></div>"
