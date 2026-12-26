# shellcheck shell=sh
# System reboot-cron and trim helpers for scripts/action.d/system.sh (sourced by action.cgi).

sanitize_weekday_expr() {
  case "$1" in
      '*'|0|1|2|3|4|5|6|1-5|0,6)
      echo "$1"
      ;;
      *)
      echo "*"
      ;;
  esac
}

security_hardening_enabled() {
  hardening=0
  if [ -f /mnt/config/boot.conf ]; then
    hardening="$(awk -F= '/^SECURITY_HARDENING_MODE=/{print $2; exit}' /mnt/config/boot.conf 2>/dev/null)"
  fi
  case "$hardening" in
    1|true|on|yes|enabled) return 0 ;;
    *) return 1 ;;
  esac
}

cron_busybox_bin() {
  # a candidate is kept only if it runs: on the SD card /mnt/bin/busybox is the uClibc busybox of 2.x (SD-BUSYBOX)
  for _cb in /bin/busybox /mnt/bin/busybox; do
    if [ -x "$_cb" ] && "$_cb" true >/dev/null 2>&1; then
      echo "$_cb"
      return 0
    fi
  done
  echo busybox
}

ensure_cron_root_template() {
  cron_root="/mnt/config/cron/crontabs/root"
  cron_periodic="/mnt/config/cron/periodic"
  cron_bb="$(cron_busybox_bin)"

  mkdir -p /mnt/config/cron/crontabs >/dev/null 2>&1 || true
  mkdir -p "${cron_periodic}/15min" \
           "${cron_periodic}/hourly" \
           "${cron_periodic}/daily" \
           "${cron_periodic}/weekly" \
           "${cron_periodic}/monthly" >/dev/null 2>&1 || true

  if [ ! -f "$cron_root" ]; then
    cat > "$cron_root" <<EOF
# min   hour    day     month   weekday command
*/15    *       *       *       *       ${cron_bb} run-parts ${cron_periodic}/15min
0       *       *       *       *       ${cron_bb} run-parts ${cron_periodic}/hourly
0       2       *       *       *       ${cron_bb} run-parts ${cron_periodic}/daily
0       3       *       *       6       ${cron_bb} run-parts ${cron_periodic}/weekly
0       5       1       *       *       ${cron_bb} run-parts ${cron_periodic}/monthly
EOF
  fi
}

sync_managed_reboot_cron() {
  schedule_enable="$1"
  schedule_minute="$2"
  schedule_hour="$3"
  schedule_weekday="$4"
  cron_root="/mnt/config/cron/crontabs/root"
  _ac_now; tmp_file="/tmp/root.crontab.$$.$now_ts"

  ensure_cron_root_template

  awk '
    BEGIN { skip=0 }
    /^# BEGIN TC100 MANAGED REBOOT$/ { skip=1; next }
    /^# END TC100 MANAGED REBOOT$/ { skip=0; next }
    skip==0 { print }
  ' "$cron_root" > "$tmp_file" 2>/dev/null || cp "$cron_root" "$tmp_file"

  {
    echo "# BEGIN TC100 MANAGED REBOOT"
    if [ "$schedule_enable" = "1" ]; then
      echo "${schedule_minute} ${schedule_hour} * * ${schedule_weekday} { [ -e /tmp/update66.running ] && { [ ! -f /mnt/scripts/update-locked.sh ] || sh /mnt/scripts/update-locked.sh; }; } || { /bin/sh /mnt/scripts/reboot-tracker.sh intent 'scheduled reboot (REBOOT_SCHEDULE)'; /sbin/reboot; } >/dev/null 2>&1"
    else
      echo "# disabled"
    fi
    echo "# END TC100 MANAGED REBOOT"
  } >> "$tmp_file"

  mv "$tmp_file" "$cron_root"
}

restart_crond_if_enabled() {
  crond_enable="$1"
  cron_bb="$(cron_busybox_bin)"

  if [ "$crond_enable" = "1" ]; then
    # [crond-dup] every crond of our crontab folder stops first: one started as "busybox crond" is not seen by
    # killall/pidof crond (its process name is busybox), and each save added one more crond, every job then running
    # twice (rc7 trial 2026-12-09). The applet name is used to start it, so that the next killall finds it.
    killall crond >/dev/null 2>&1 || true
    for _cp in $(ps 2>/dev/null | awk '/crond -c \/mnt\/config\/cron/ && !/awk/ { print $1 }'); do kill "$_cp" 2>/dev/null; done
    if command -v crond >/dev/null 2>&1; then
      crond -c /mnt/config/cron/crontabs >/dev/null 2>&1 || true
    else
      "$cron_bb" crond -c /mnt/config/cron/crontabs >/dev/null 2>&1 || true
    fi
  fi
}

sync_memory_guard_service_with_config() {
  if [ ! -x /mnt/controlscripts/memory-guard ]; then
    return 0
  fi

  mem_guard_enable="$(read_kv_or_default /mnt/config/boot.conf MEM_GUARD_ENABLE 0)"
  if [ "$mem_guard_enable" = "1" ]; then
    /mnt/controlscripts/memory-guard start >/dev/null 2>&1 || true
  else
    /mnt/controlscripts/memory-guard stop >/dev/null 2>&1 || true
  fi
}

stop_trimmed_runtime_services() {
  # a profile the user chose: stop (not halt) on purpose, motion detection and automatic day/night stay off for good
  # until switched on again (R19, rc30)
  for svc in ftp-server telnet-server motion-detection auto-night-detection front-led night-mode; do
    if [ -x "/mnt/controlscripts/$svc" ]; then
      /mnt/controlscripts/$svc stop >/dev/null 2>&1 || true
    fi
  done
}
