#!/bin/sh
# migrate-sd-busybox-crontab.sh (SD-BUSYBOX): the saved crontab of an older 3.x names the busybox of the time, which in SD
# mode is the uClibc busybox of the 2.x era (/mnt/bin/busybox on the card): it cannot run on 3.x, so the periodic jobs
# (run-parts) never ran. The lines are rewritten to /bin/busybox (the system busybox, which /mnt/bin/busybox is a link to
# in flash). Idempotent: it changes nothing, and logs nothing, when no line carries the old path. Flash and SD mode.
# MU_CONF_DIR changes /mnt/config (tests).
C=${MU_CONF_DIR:-/mnt/config}
T=$C/cron/crontabs/root
[ -f "$T" ] || exit 0
grep -q '/mnt/bin/busybox run-parts' "$T" 2>/dev/null || exit 0
sed 's#/mnt/bin/busybox run-parts#/bin/busybox run-parts#g' "$T" > "$T.tmp.$$" 2>/dev/null && [ -s "$T.tmp.$$" ] || { rm -f "$T.tmp.$$"; exit 0; }
n=$(grep -c '/mnt/bin/busybox run-parts' "$T")
mv -f "$T.tmp.$$" "$T" || { rm -f "$T.tmp.$$"; exit 0; }
printf '%s cron/crontabs/root: %s run-parts line(s) now use /bin/busybox (SD-BUSYBOX)\n' "$(date '+%Y-%m-%d %H:%M:%S' 2>/dev/null)" "$n" >> "$C/migrations.log"
exit 0
