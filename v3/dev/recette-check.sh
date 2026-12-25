#!/bin/sh
# Read-only on-camera smoke check after deploying a build (no writes to flash, SD, or config).
# Run directly on the camera: sh /path/to/recette-check.sh
# Or via SSH: ssh root@<camera> 'sh -s' < v3/dev/recette-check.sh
set -u

fail=0
ok()   { printf 'PASS  %s\n' "$1"; }
bad()  { printf 'FAIL  %s\n' "$1"; fail=1; }
info() { printf 'INFO  %s\n' "$1"; }

ver=$(cat /mnt/VERSION 2>/dev/null || cat /etc/tc100/VERSION 2>/dev/null || echo unknown)
kern=$(uname -r 2>/dev/null || echo unknown)
info "host=$(hostname 2>/dev/null || echo ?) version=$ver kernel=$kern"

if [ -r /proc/meminfo ]; then
  avail=$(awk '/^MemAvailable:/ {print $2}' /proc/meminfo)
  info "MemAvailable=${avail:-?} kB"
  if [ -n "${avail:-}" ] && [ "$avail" -ge 6144 ] 2>/dev/null; then
    ok "memory headroom >= 6 MiB (${avail} kB)"
  else
    bad "low memory (${avail:-?} kB)"
  fi
fi

for p in tc100_rtsp tc100-onvifd httpfront tc100-supervisord tc100-mqttd; do
  if pidof "$p" >/dev/null 2>&1; then
    ok "daemon running: $p ($(pidof "$p"))"
  else
    bad "daemon missing: $p"
  fi
done

if [ -r /var/run/tc100_rtsp.stat ]; then
  cap=$(awk '$1=="captured"{print $2}' /var/run/tc100_rtsp.stat)
  drop=$(awk '$1=="dropped"{print $2}' /var/run/tc100_rtsp.stat)
  if [ -n "${cap:-}" ] && [ "$cap" -gt 0 ] 2>/dev/null; then
    ok "rtsp stat active (captured=$cap dropped=${drop:-?})"
  else
    bad "rtsp stat idle (captured=${cap:-0})"
  fi
else
  bad "missing /var/run/tc100_rtsp.stat"
fi

if command -v busybox >/dev/null 2>&1; then
  out=$(printf 'OPTIONS rtsp://127.0.0.1:554/video0 RTSP/1.0\r\nCSeq: 1\r\n\r\n' | busybox nc -w 3 127.0.0.1 554 2>/dev/null || true)
  case "$out" in
    *"RTSP/1.0 200 OK"*) ok "rtsp OPTIONS 200 OK (port 554)" ;;
    *) bad "rtsp OPTIONS failed (port 554)" ;;
  esac
fi

if [ -x /mnt/bin/curl ]; then
  soap='<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope"><s:Body><tds:GetSystemDateAndTime xmlns:tds="http://www.onvif.org/ver10/device/wsdl"/></s:Body></s:Envelope>'
  onvif=$(/mnt/bin/curl -s -m 3 -H 'Content-Type: application/soap+xml' -d "$soap" http://127.0.0.1:8081/onvif/device_service 2>/dev/null || true)
  case "$onvif" in
    *"GetSystemDateAndTimeResponse"*) ok "onvif GetSystemDateAndTime OK (port 8081)" ;;
    *) bad "onvif GetSystemDateAndTime failed (port 8081)" ;;
  esac
fi

if command -v dmesg >/dev/null 2>&1; then
  errs=$(dmesg | grep -v '^Kernel command line:' | grep -iE 'Kernel panic|Oops:|BUG:|segfault|SLAB.*corrupt|Call Trace' || true)
  if [ -z "$errs" ]; then
    ok "dmesg clean (no panic/oops/segfault)"
  else
    bad "dmesg contains kernel errors"
    printf '%s\n' "$errs" | head -n 10
  fi
fi

if [ "$fail" -eq 0 ]; then
  printf 'RESULT: OK\n'
else
  printf 'RESULT: FAIL\n'
fi
exit "$fail"
