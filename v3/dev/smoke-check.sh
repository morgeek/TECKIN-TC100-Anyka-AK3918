#!/bin/sh
# Read-only on-camera smoke check after deploying a build (no writes to flash, SD, or config).
# Run directly on the camera: sh /path/to/smoke-check.sh [--full]
# Or via SSH: ssh root@<camera> 'sh -s -- --full' < v3/dev/smoke-check.sh
set -u

full=0
for arg in "$@"; do
  [ "$arg" = "--full" ] && full=1
done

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

if [ "$full" -eq 1 ]; then
  # 1. Web UI & CGI (REF-03, REF-05)
  if command -v busybox >/dev/null 2>&1; then
    http=$(printf 'GET / HTTP/1.0\r\nHost: localhost\r\n\r\n' | busybox nc -w 3 127.0.0.1 80 2>/dev/null | head -n 1 || true)
    case "$http" in
      *" 200 "*|*" 301 "*|*" 302 "*|*" 401 "*) ok "http front responds ($http)" ;;
      *) bad "http front no valid status (port 80: ${http:-empty})" ;;
    esac
  fi
  if [ -r /tmp/www/settings.html ] || [ -r /mnt/www/settings.html ]; then
    ok "web settings.html present"
  else
    bad "settings.html missing"
  fi
  for d in /mnt/scripts/state.d /mnt/scripts/action.d /mnt/scripts/mqtt.d; do
    if [ -d "$d" ]; then
      n=$(ls "$d"/*.sh 2>/dev/null | wc -l)
      ok "module dir present: $d ($n scripts)"
    else
      info "module dir absent (expected on pre-3.6.0): $d"
    fi
  done
  for s in /mnt/www/cgi-bin/state.cgi /mnt/www/cgi-bin/action.cgi /mnt/scripts/mqtt-bridge.sh; do
    if [ -r "$s" ]; then
      if sh -n "$s" 2>/dev/null; then
        ok "shell syntax ok: $s"
      else
        bad "shell syntax failed: $s"
      fi
    fi
  done

  # 2. MQTT status (REF-02)
  if [ -r /tmp/mqtt_last_pub.status ]; then
    info "mqtt_last_pub: $(head -n 1 /tmp/mqtt_last_pub.status)"
  else
    info "mqtt_last_pub: none (MQTT disabled or no publish yet)"
  fi

  # 3. boot.conf migration readiness (bootconf-3.6)
  if [ -r /mnt/scripts/migrate-360-unused-keys.sh ]; then
    ok "migrate-360-unused-keys.sh present"
  else
    info "migrate-360-unused-keys.sh absent (expected on pre-3.6.0)"
  fi

  # 4. RTSP DESCRIBE + deep encoder counters (REF-01)
  if command -v busybox >/dev/null 2>&1; then
    desc=$(printf 'DESCRIBE rtsp://127.0.0.1:554/video0 RTSP/1.0\r\nCSeq: 2\r\nAccept: application/sdp\r\n\r\n' | busybox nc -w 3 127.0.0.1 554 2>/dev/null | head -n 1 || true)
    case "$desc" in
      *"200 OK"*|*"401 Unauthorized"*) ok "rtsp DESCRIBE alive ($desc)" ;;
      *) bad "rtsp DESCRIBE failed (${desc:-empty})" ;;
    esac
  fi
  if [ -r /tmp/logs/tc100_rtsp.log ]; then
    last_stat=$(grep '^STAT ' /tmp/logs/tc100_rtsp.log | tail -n 1 || true)
    if [ -n "$last_stat" ]; then
      info "rtsp last: $last_stat"
      case "$last_stat" in
        *"pic_fail 0"*"dq_err 0"*"qbuf_err 0"*) ok "rtsp error counters at 0 (pic_fail/dq_err/qbuf_err)" ;;
        *) bad "rtsp non-zero error counter in STAT" ;;
      esac
    fi
  fi

  # 5. ONVIF DeviceInfo probe (REF-04)
  if [ -x /mnt/bin/curl ]; then
    soap_di='<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope"><s:Body><tds:GetDeviceInformation xmlns:tds="http://www.onvif.org/ver10/device/wsdl"/></s:Body></s:Envelope>'
    di=$(/mnt/bin/curl -s -m 3 -H 'Content-Type: application/soap+xml' -d "$soap_di" http://127.0.0.1:8081/onvif/device_service 2>/dev/null || true)
    case "$di" in
      *"GetDeviceInformationResponse"*|*"NotAuthorized"*|*"Sender"*) ok "onvif GetDeviceInformation alive (port 8081)" ;;
      *) bad "onvif GetDeviceInformation failed (port 8081)" ;;
    esac
  fi
fi

if [ "$fail" -eq 0 ]; then
  printf 'RESULT: OK\n'
else
  printf 'RESULT: FAIL\n'
fi
exit "$fail"
