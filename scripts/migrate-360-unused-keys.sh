#!/bin/sh
# migrate-360-unused-keys.sh: once per camera (config/.migrated-360-unused-keys), the 27 keys of /mnt/config/boot.conf
# removed in 3.6.0 (docs/linux-port/plan-3.6.0.md Lists A and B) plus leftover 2.x keys that nothing reads any more are
# COMMENTED OUT, never deleted:
#   KEY=value   ->   #[3.6.0: unused] KEY=value
# Each commented key is logged to config/migrations.log (with its previous value so any non-default choice is visible).
# M360_CONF_DIR changes /mnt/config (tests).
C=${M360_CONF_DIR:-/mnt/config}
[ -d "$C" ] || exit 0
[ -f "$C/.migrated-360-unused-keys" ] && exit 0
B=$C/boot.conf
n=0
if [ -f "$B" ]; then
  : > "$B.tmp.$$" || exit 0
  while IFS= read -r l || [ -n "$l" ]; do
    case "$l" in
      HOUSEKEEPER=*|SUPERVISOR_IMPL=*|HTTPFRONT_NATIVE=*|HTTPS_TLS13=*|PCM_ALSA_UTILS=*|WIFI_RESCUE_HOSTAPD=*|SD_FLASH_VENDOR=*|SD_FLASH_WIFI=*|\
      CHECK_TIMEOUT_SECONDS=*|WATCHDOG_LOG_MAX_BYTES=*|WATCHDOG_LOG_BACKUPS=*|WATCHDOG_NO_REBOOT_BASE_DELAY_SECONDS=*|WATCHDOG_NO_REBOOT_BACKOFF_STEP_SECONDS=*|WATCHDOG_NO_REBOOT_MAX_DELAY_SECONDS=*|\
      ONVIF_HEALTHCHECK_TIMEOUT_SECONDS=*|ONVIF_HEALTHCHECK_RETRIES=*|ONVIF_STARTUP_GRACE_SECONDS=*|ONVIF_RTSP_DEPENDENCY_MODE=*|ONVIF_WATCHDOG_MODE=*|RTSP_HEALTHCHECK_TIMEOUT_SECONDS=*|\
      CHIP_TEMP_SOURCE_PATH=*|CHIP_TEMP_RAW_DIVISOR=*|HEALTH_SNAPSHOT_INTERVAL_SECONDS=*|LOG_CAP_KB=*|MEMWATCH_DROP_HOUR=*|MEM_GUARD_DROP_CACHES=*|VM_TUNE=*|\
      LOW_CPU_MAIN_*=*|LOW_CPU_SUB_*=*|MOTION_ARM_*=*|MOTION_SCHEDULE_*=*|AUTOSTART_*=*|RTSP_DAYNIGHT_*=*|OVERCLOCK_*=*|NTP_ONE_SHOT=*|WIFI_CLIENT=*|AK_PRINT_LEVEL=*|FETCH_CURL=*)
        printf '#[3.6.0: unused] %s\n' "$l"
        printf '%s boot.conf: commented out %s\n' "$(date '+%Y-%m-%d %H:%M:%S' 2>/dev/null)" "$l" >> "$C/migrations.log"
        n=$((n + 1)) ;;
      *) printf '%s\n' "$l" ;;
    esac
  done < "$B" > "$B.tmp.$$"
  if [ "$n" -gt 0 ]; then mv -f "$B.tmp.$$" "$B"; else rm -f "$B.tmp.$$"; fi
fi
[ "$n" -gt 0 ] && echo "[tc100-v3] boot.conf: $n 3.6.0-retired/2.x key(s) commented out (config/migrations.log)" > /dev/console 2>/dev/null
: > "$C/.migrated-360-unused-keys"
exit 0
