#!/bin/sh
# TC100 V3 Startup Script for Linux 6.6 LTS
# The user space (web pages, scripts, status checks, settings) expects its files under /mnt. SD mode: the card is
# mounted there and /mnt/sd is an alias (the card has an empty "sd" folder for that second mount). Flash mode
# (/tmp/flashmode, set by flashmode-prep.sh): /mnt already holds the user space from the SPI flash and the card, if any,
# is the video storage at /mnt/sd: nothing to mount. First of all (HOSTNAME-SD, 2026-12-08): this script starts from
# /mnt/sd/v3 in SD mode, and when the mount came at step 0b everything before it read an empty /mnt: the host name of
# config/hostname.conf fell back to "tc100" (and the DHCP request was sent again with it), and the boot milestones,
# the Wi-Fi country, WIFI_AMPDU_TX, VM_TUNE and the privilege hardening below were skipped on the card.
if [ ! -f /tmp/flashmode ] && ! grep -q ' /mnt vfat ' /proc/mounts && [ -b /dev/mmcblk0p1 ]; then
  mkdir -p /mnt/sd/sd
  mount -t vfat -o rw,noatime /dev/mmcblk0p1 /mnt && mount -t vfat -o rw,noatime /dev/mmcblk0p1 /mnt/sd
fi
[ -f /mnt/scripts/boot-milestones.sh ] && sh /mnt/scripts/boot-milestones.sh autorun_start
echo "[tc100-v3] Starting V3 services..." > /dev/console
# Host name: config/hostname.conf (Settings -> Network), as on 2.x; "tc100" while it is the shipped placeholder, so that
# http://tc100/ finds a new camera on most home routers (the name goes to the router with the DHCP request).
H=$(grep -v '^#' /mnt/config/hostname.conf 2>/dev/null | grep -v '^[[:space:]]*$' | head -n 1 | tr -cd 'A-Za-z0-9-')
case "$H" in ''|TC100-CAMERA) H=tc100 ;; esac
hostname "$H"; echo "$H" > /etc/hostname
# the boot script asked for a lease with the name it read from the same file (/tmp/dhcp-hostname; an older boot script
# asked as "tc100"): only when that differs, ask again with this name (net-apply, step 1c, starts udhcpc). A new udhcpc
# drops the address until its lease, so it is not restarted for nothing.
[ "$H" = "$(cat /tmp/dhcp-hostname 2>/dev/null || echo tc100)" ] || killall udhcpc 2>/dev/null

mkdir -p /tmp/logs /var/run
# Scripts and CGIs shared with 2.x test this marker to take the Linux 6.6 path
: > /tmp/linux66
# Free tools from the Buildroot base that the initramfs leaves out (curl, jq, iw, wpa_cli, hostapd), in the user space
export PATH=/mnt/ext/bin:$PATH CURL_CA_BUNDLE=/mnt/ext/etc/ssl/certs/ca-certificates.crt
for l in /lib/ld-musl-*.so.1; do	# their libraries: /mnt/ext/lib on the musl search path
  [ -e "$l" ] || continue; n=${l##*/ld-musl-}; echo /lib /usr/lib /mnt/ext/lib | tr ' ' '\n' > /etc/ld-musl-${n%.so.1}.path
done
# Wi-Fi rules of the country of boot.conf (WIFI_COUNTRY): the boot script gave it to wpa_supplicant; the regulatory
# database is read again if the kernel missed it at boot, and the kernel is told the country if it does not apply it yet
[ -f /mnt/scripts/wifi-country.sh ] && timeout 10 sh /mnt/scripts/wifi-country.sh boot </dev/null >/dev/null 2>&1
# Wi-Fi TX aggregation (rtl8xxxu.ampdu_tx, kernel patches 0023 and 0029): OFF by default (owner's decision 2026-11-14),
# boot.conf WIFI_AMPDU_TX=1 turns it on. Measured on the .11 (2026-11-14): with TX BlockAck sessions the link stalled 1-2
# times a minute for up to 5 s; with ampdu_tx=0 none in 8 min; the stream does not need the extra throughput. Since patch
# 0029 the kernel starts with it off (from the first association, initramfs rescue mode included), so the parameter is
# written only when boot.conf asks for something else than the kernel has:
# - WIFI_AMPDU_TX=1: 1 is written; no session was open, so sessions start at the next QoS data frame (no reassociation).
# - a kernel without patch 0029 (default Y, its way back): 0 is written as before; only new sessions follow the switch,
#   so when one is already open (association before this point) the station reassociates once, in the background (a
#   few seconds without network, before the video).
_ap=/sys/module/rtl8xxxu/parameters
case "$(sed -n 's/^WIFI_AMPDU_TX="\{0,1\}\([^"]*\)"\{0,1\}$/\1/p' /mnt/config/boot.conf 2>/dev/null | tail -n 1)" in
  1|yes|on|true) _aw=Y ;;
  *) _aw=N ;;
esac
_ac=$(cat $_ap/ampdu_tx 2>/dev/null)
if [ -w $_ap/ampdu_tx ] && [ -n "$_ac" ] && [ "$_ac" != "$_aw" ]; then
  if [ "$_aw" = Y ]; then
    echo 1 > $_ap/ampdu_tx 2>/dev/null
    echo "[tc100-v3] Wi-Fi TX aggregation on (WIFI_AMPDU_TX=1)" > /dev/console
  else
    echo 0 > $_ap/ampdu_tx 2>/dev/null
    _bo=$(cat $_ap/ba_tx_oper 2>/dev/null); _bs=$(cat $_ap/ba_tx_stop 2>/dev/null)
    if [ "${_bo:-0}" -gt "${_bs:-0}" ] 2>/dev/null; then
      ( wpa_cli -i wlan0 reassociate </dev/null >/dev/null 2>&1 & )
    fi
    echo "[tc100-v3] Wi-Fi TX aggregation off (WIFI_AMPDU_TX=0, kernel without patch 0029)" > /dev/console
  fi
fi
[ -f /var/run/vday ] || echo 1 > /var/run/vday
[ -f /var/run/ircut ] || echo 1 > /var/run/ircut

# boot trace (2026-11-14, boot-time work): one line "step uptime" per step below, no fork (a shell builtin and a
# redirection), in /tmp/boot-trace.txt; the Information page / support bundle may read it. BOOT_TRACE=0 is not needed:
# it costs ~30 appends of a few bytes.
bt() { read -r _bt_u _bt_r < /proc/uptime 2>/dev/null; echo "$1 $_bt_u" >> /tmp/boot-trace.txt; }
: > /tmp/boot-trace.txt; bt autorun
bt step_0a
# 0a. Memory watermarks. With 45 MB of usable RAM the kernel's default "watermark boost" (4 MB) and the 4 MB
#     high-order atomic reserve made the OOM killer fire with ~6 MB still free, killing small daemons (mqtt bridge,
#     auto day/night) when the web UI started several CGI processes at once.
echo 0 > /proc/sys/vm/watermark_boost_factor 2>/dev/null
echo 1024 > /proc/sys/vm/min_free_kbytes 2>/dev/null

bt step_0b
# 0b. item 56.4: VM tuning for a 64 MB camera (dentries and inodes are given back sooner and the card's writes start
#     earlier in the background, so that they do not block the video allocations; always on since 3.6.0)
echo 150 > /proc/sys/vm/vfs_cache_pressure 2>/dev/null
echo 5 > /proc/sys/vm/dirty_background_ratio 2>/dev/null
echo 10 > /proc/sys/vm/dirty_ratio 2>/dev/null

bt step_0c
# 0c. [audit 3.2] with PRIVDROP=1 the network daemons no longer run as root: /tmp and /dev/shm become root-only and the
#     kernel's link protections are turned on, before any service starts (privdrop_harden, scripts/secret-modes.sh; the
#     daemon start does it again when PRIVDROP is set to 1 without a reboot). PRIVDROP=0: unchanged, as before 3.2.
sh -c '. /mnt/scripts/secret-modes.sh && privdrop_enabled /mnt/config && privdrop_harden' </dev/null >/dev/null 2>&1 || :

bt step_0
# 0. Start Hardware Watchdog keeper (feed every 15s, 60s timeout)
killall watchdog 2>/dev/null
watchdog -t 15 -T 60 /dev/watchdog >/dev/null 2>&1 &
# never the out-of-memory victim: without its keeper the hardware watchdog restarts the camera 60 s later, even in
# the middle of a flash write
echo -1000 > /proc/$!/oom_score_adj 2>/dev/null

bt step_0b
# 0b. The card at /mnt in SD mode: done at the very top of this script (HOSTNAME-SD, 2026-12-08).

bt step_1
# 1. Setup /mnt symlinks (only when the card is not mounted at /mnt itself)
for d in bin config controlscripts lib scripts www; do
  [ -d /mnt/sd/$d ] && [ ! -d /mnt/$d ] && ln -sfn /mnt/sd/$d /mnt/$d
done

# 1-hw. Which board is this? A read-only inventory (now, while the kernel log still holds the sensor id) chooses the
#     board profile (v3/board/*.conf: IR-cut GPIOs, LEDs, sensor tuning); /tmp/board.conf links to it. An unknown
#     camera gets the first profile, and the flash install refuses it (install66.sh).
sh /mnt/v3/install/inventory.sh --quick > /tmp/inventory.txt 2>/dev/null
BOARD=$(sh /mnt/v3/install/hwcheck.sh /tmp/inventory.txt /mnt/v3/board 2>/dev/null) && BOARD=${BOARD#board=} || BOARD=
echo "${BOARD:-unknown}" > /tmp/board
for f in /mnt/v3/board/${BOARD:-*}.conf; do [ -f "$f" ] && { ln -sf "$f" /tmp/board.conf; break; }; done
echo "[tc100-v3] board profile: ${BOARD:-not known yet (the sensor id comes once the video runs, checked again then), defaults of $(readlink /tmp/board.conf 2>/dev/null)}" > /dev/console

bt step_1a
# 1a. SD mode on a new card: every shipped *.dist becomes the live setting until the user changes it (flash mode:
#     flashmode-prep.sh does the same).
if [ ! -f /tmp/flashmode ]; then
  for f in /mnt/config/*.dist; do
    b=${f%.dist}
    [ -e "$b" ] || cp "$f" "$b"
  done
fi
bt step_1a2
# 1a2. Once per camera (config/.migrated-3.0.1): the picture tint and saturation of an older version are not kept
#      (owner, 2026-10-31: a 2.x camera came with HUE=-10 SATURATION=-13 and a green picture); they go back to 0 and
#      the live image tuning switch off, as on a new camera (Settings -> Picture switches it on again; the other
#      values of the file stay).
if [ ! -f /mnt/config/.migrated-3.0.1 ] && [ -f /mnt/config/isp_tune.conf ]; then
  sh -c '. /mnt/scripts/common_functions.sh
    rewrite_config /mnt/config/isp_tune.conf HUE 0; rewrite_config /mnt/config/isp_tune.conf SATURATION 0
    rewrite_config /mnt/config/boot.conf ISP_TUNE 0' </dev/null >/dev/null 2>&1
  echo "[tc100-v3] picture tint and saturation of the previous version reset to 0 (once)" > /dev/console
fi
: > /mnt/config/.migrated-3.0.1 2>/dev/null
# Single source of truth for MQTT_ENABLE is config/mqtt.conf (remove any stale duplicate from boot.conf)
if grep -q '^MQTT_ENABLE=' /mnt/config/boot.conf 2>/dev/null; then
  sed -i '/^MQTT_ENABLE=/d' /mnt/config/boot.conf 2>/dev/null
fi
# One switch per service (scripts/service-switch.sh: the key of a settings file, not config/autostart): once per camera,
# the older double switches become that key, set to what the camera did at its last start
sh /mnt/scripts/migrate-switches.sh </dev/null >/dev/null 2>&1
# the features of 2026-11-05 on by default, once per camera (scripts/migrate-rc28-defaults.sh: keys still at the old
# default or missing; a choice made later stands); before boot.conf is read below
[ -f /mnt/scripts/migrate-rc28-defaults.sh ] && sh /mnt/scripts/migrate-rc28-defaults.sh </dev/null >/dev/null 2>&1
# keys of boot.conf that nothing reads on 3.0 (2.x leftovers, web UI audit R20-U4): commented out once, never deleted, logged in
# config/migrations.log (scripts/migrate-rc32-unused-keys.sh); before boot.conf is read below
[ -f /mnt/scripts/migrate-rc32-unused-keys.sh ] && sh /mnt/scripts/migrate-rc32-unused-keys.sh </dev/null >/dev/null 2>&1
# keys of boot.conf retired in 3.6.0 (plan-3.6.0.md Lists A+B) and leftover 2.x keys: commented out once, logged
[ -f /mnt/scripts/migrate-360-unused-keys.sh ] && sh /mnt/scripts/migrate-360-unused-keys.sh </dev/null >/dev/null 2>&1
# saved crontab naming the card's uClibc busybox (cannot run on 3.x): run-parts lines rewritten to /bin/busybox, idempotent,
# logged in config/migrations.log (SD-BUSYBOX; scripts/migrate-sd-busybox-crontab.sh); flash and SD mode
[ -f /mnt/scripts/migrate-sd-busybox-crontab.sh ] && sh /mnt/scripts/migrate-sd-busybox-crontab.sh </dev/null >/dev/null 2>&1
. /mnt/scripts/service-switch.sh
# first start of 3.0 (even with settings brought over from 2.x): the web pages open the setup wizard
# (W4: not when a password was set elsewhere: config/.password_set, written by http_password in common_functions.sh)
[ -f /mnt/config/.wizard3_done ] || [ -f /mnt/config/.password_set ] || : > /tmp/.first_boot

bt step_1b
# 1b. wifi.txt at the root of the card (SSID=, PASSWORD=), like 2.x: the new network goes first in
#     config/wpa_supplicant.conf, the previous ones stay as fallbacks, and it is used at once.
if [ -f /mnt/sd/wifi.txt ] && [ -f /mnt/scripts/wifi-txt.sh ]; then
  W=/mnt/config/wpa_supplicant.conf
  [ -f $W ] || cp /etc/wpa_supplicant.conf $W 2>/dev/null
  sh /mnt/scripts/wifi-txt.sh apply /mnt/sd/wifi.txt $W && ( sh /mnt/v3/linux66-sd/wifi-apply 0 </dev/null >/dev/null 2>&1 & )
fi

bt step_1b2
# 1b2. Time zone for every process started from here on (date, logs, ntpd, scripts): config/timezone.conf, POSIX TZ string
[ -f /mnt/scripts/update_timezone.sh ] && . /mnt/scripts/update_timezone.sh

bt step_1c
# 1c. Network settings (static address, custom DNS servers) over what the boot script's DHCP gave, as 2.x did
sh /mnt/v3/linux66-sd/net-apply </dev/null >/dev/null 2>&1
[ -f /mnt/scripts/boot-milestones.sh ] && sh /mnt/scripts/boot-milestones.sh network_ready

bt step_1d
# 1d. Choices of boot.conf that 2.x autorun.sh applied at each start (read here, no sourcing of the whole file)
# boot.conf is parsed once into BC_<KEY> variables (last line of a key wins, one pair of double quotes removed, a value
# holding another quote is ignored: what the former sed|tail per key gave, without ten forks at boot).
if [ -r /mnt/config/boot.conf ]; then
  while IFS= read -r _l || [ -n "$_l" ]; do
    case "$_l" in [A-Za-z_]*=*) ;; *) continue ;; esac
    _k=${_l%%=*}; case "$_k" in *[!A-Za-z0-9_]*) continue ;; esac
    _v=${_l#*=}; _v=${_v#\"}; _v=${_v%\"}
    case "$_v" in *\"*) continue ;; esac
    eval "BC_$_k=\$_v"
  done < /mnt/config/boot.conf
fi
# svc_on (scripts/service-switch.sh) takes the boot.conf keys from these variables from here on, instead of reading
# the file again for each service (ash reads it one byte per system call)
SW_BC=1
on() { case "$1" in 1|true|yes|on|enabled) return 0 ;; esac; return 1; }
# F3: /mnt/bin/curl runs tc100-fetch only since 3.5.0 (curl and boot.conf FETCH_CURL removed, roadmap R2); the flag
# file of the old switch is cleared so nothing reads a stale one
rm -f /tmp/fetch_curl
# [flash-f4] aplay / arecord / amixer run tc100-pcm (PCM_ALSA_UTILS removed in 3.6.0); clear any stale flag file
rm -f /tmp/pcm-alsa-utils
# item 42: BOOT_STEALTH=1 (a baby's room, a bedroom): no startup chime, no LED aiming blinks, LEDs off while booting;
# FRONT_LED / RED_LED apply at the end of the boot as usual
if on "$BC_BOOT_STEALTH"; then
  BC_BOOT_SOUND=0; BC_WIFI_AIM=0
  for _l in blue_led blue red_led red; do echo 0 > /sys/class/leds/$_l/brightness 2>/dev/null; done
fi
PROFILE=$BC_INTEGRATION_PROFILE
# (Frigate + Home Assistant profile: motion detection and the clock overlay are switched off once, by the setup wizard,
#  so that later Settings changes stay; the profile still keeps some services off at boot, step 12b)

bt step_1e
# 1e. Remote shells (Services page): ssh (dropbear) on, telnet off by default. Boot toggles are the files of
#     config/autostart. A camera that has not chosen yet (no config/.services_ssh_done: first start of this version, or an
#     SD card upgraded in place) gets the ssh entry now, so that an upgrade never locks the owner out; from then on a
#     missing entry means "off" (S50dropbear reads the same marker). Telnet is never added here: only what the owner
#     switched on in Services stays (the old always-on telnetd of the base image is gone, v3/S50telnet-linux66).
if [ ! -e /mnt/config/.services_ssh_done ] && [ -d /mnt/config ]; then
  mkdir -p /mnt/config/autostart
  [ -e /mnt/config/autostart/ssh-server ] ||
    { printf '#!/bin/sh\n/mnt/controlscripts/ssh-server start\n' > /mnt/config/autostart/ssh-server && chmod +x /mnt/config/autostart/ssh-server; }
  : > /mnt/config/.services_ssh_done
fi

bt step_1f
# 1f. Why the previous run ended (scripts/reboot-tracker.sh: /tmp/last-reboot-reason, the Information page and MQTT;
#     the history is in /mnt/config/log from the flash, kept in the settings slots), then the safe mode check
#     (v3/linux66-sd/boot-guard, flash mode only, BOOT_GUARD=0 turns it off): after 3 runs in a row that ended within
#     5 minutes, this start brings up the network, web interface and ssh only (/tmp/safemode). boot-guard saves the
#     count to the flash before anything that could crash starts when the previous run ended unexpectedly or the count
#     is already >= 1 (synchronous, ~10 s); after a clean restart the save runs in the background (a crash within
#     those ~10 s of a normal boot is not counted, the price of a fast boot).
sh /mnt/scripts/reboot-tracker.sh boot </dev/null >/dev/null 2>&1
sh /mnt/v3/linux66-sd/boot-guard start </dev/null >/dev/null 2>&1
SAFE=0; if [ -f /tmp/safemode ]; then SAFE=1; fi
# item 56.3: the serial console's 5 minute timer (the getty loop is S39tc100-linux66): off after 5 minutes without a
# session, kept in safe mode, with boot.conf SERIAL_CONSOLE=on or /tmp/console-keep
if [ -f /mnt/v3/linux66-sd/console-timer ]; then ( sh /mnt/v3/linux66-sd/console-timer </dev/null >/dev/null 2>&1 & ); fi

bt step_2
# 2. Populate shared uClibc libraries into /lib: symlinks, except on the card (SD mode) for the small uClibc runtime,
#    copied to RAM so that the programs keep their loader if the card has trouble. Everything else of lib/ stays a
#    link: a card used by older firmwares holds ~15 MB of libraries (libcrypto, libliveMedia, 3 x libstdc++...)
#    whose copy into RAM left the 6.6 trial mode without memory.
# (the links are collected and made by one ln: the link has the name of its target, so "ln -sf f1 f2 ... /lib/" does it)
LIBLINKS=
for f in /mnt/lib/*.so*; do
  [ -e "$f" ] || continue
  b="${f##*/}"
  [ -e "/lib/$b" ] && continue
  case "$b" in
    ld-uClibc*|libc.so.0|libuClibc-*|libdl*|libm.so*|libm-*|libpthread*|librt*|libgcc_s*|libcrypt*)
      if [ -f /tmp/flashmode ]; then LIBLINKS="$LIBLINKS $f"; else cp "$f" "/lib/$b" && chmod +x "/lib/$b" 2>/dev/null || true; fi ;;
    *) LIBLINKS="$LIBLINKS $f" ;;
  esac
done
[ -n "$LIBLINKS" ] && ln -sf $LIBLINKS /lib/

bt step_4
# 4. Wait for /dev/video0 and start Hardware V4L2 Optical Streamer
_vwait=0
while [ "$_vwait" -lt 25 ]; do
  [ -c /dev/video0 ] && break
  _vwait=$((_vwait + 1))
  sleep 0.2
done

bt step_4a
# 4a. Free hardware encoder stack (tc100_rtsp): H.265/H.264 over RTSP and the web UI pictures (stream.jpg, currentpic,
#     cam_luma) from the hardware JPEG engine, one process. Since 3.0.1-rc34 a musl program with the free encoder
#     (src/h265enc/freeenc.h) and libakuio linked in: no vendor library and no uClibc runtime is loaded (the camera's
#     vendor partition is only read for isp.conf). Needs /dev/uio0 (ak39_venc driver); without it there is no video
#     (the web UI still starts).
NEWRTSP=0
TB=/mnt/tc100test
if [ "$SAFE" = 1 ]; then
  echo "[tc100-v3] SAFE MODE ($(cat /tmp/safemode 2>/dev/null)): the video server is not started" > /dev/console
elif [ -x $TB/tc100_rtsp ] && [ -c /dev/uio0 ]; then
  # the sensor tuning of this camera (the flash vendor partition, SD_FLASH_VENDOR, else the card) is chosen and copied
  # to /lib/firmware/anyka/isp.conf by rtsp-launch.sh below, before it starts tc100_rtsp, the file's only reader (AU-44:
  # this step did the same a second time, in another order)
  if [ -f /tmp/flashmode ]; then
    ln -sf $TB/tc100_rtsp /tmp/tc100_rtsp
  else
    cp $TB/tc100_rtsp /tmp/tc100_rtsp; chmod +x /tmp/tc100_rtsp
  fi
  PWD_FILE=/mnt/config/user.pwd
  [ -s "$PWD_FILE" ] || { [ -s "$PWD_FILE.dist" ] && cp "$PWD_FILE.dist" "$PWD_FILE"; }
  # The vendor services (recording, ONVIF...) and the web UI read codec, bit rate and credentials from rtspserver.conf.
  # config/rtsp.codec (h264|h265), if present, seeds the codec there; otherwise what the web UI saved is kept
  # (default H.265 like the original firmware). rtsp-launch.sh then starts tc100_rtsp from that file.
  if [ -x /mnt/bin/rwconf ] && [ -d /mnt/config ]; then
    RC=/mnt/config/rtspserver.conf
    if [ -f /mnt/config/rtsp.codec ]; then
      IFS= read -r _rc_c < /mnt/config/rtsp.codec 2>/dev/null || _rc_c=
      [ "$_rc_c" = h264 ] && CODEC_NUM=1 || CODEC_NUM=2
      export LD_LIBRARY_PATH=/mnt/lib
      /mnt/bin/rwconf $RC w 0 codec $CODEC_NUM
      unset LD_LIBRARY_PATH
    fi
    if [ -s "$PWD_FILE" ]; then
      IFS= read -r _pwd < "$PWD_FILE" 2>/dev/null || _pwd=
      # AU-10: single source for the RTSP username is RTSP_USER in /mnt/config/rtsp.env (default root)
      _env_u=
      [ -r /mnt/config/rtsp.env ] && _env_u=$(sed -n 's/^[[:space:]]*RTSP_USER=\([A-Za-z0-9_.-]*\).*/\1/p' /mnt/config/rtsp.env 2>/dev/null | tail -n 1)
      _want_u="${_env_u:-${RTSP_USER:-root}}"
      _rc_u=; _rc_p=
      if [ -r "$RC" ]; then
        while IFS= read -r _rl || [ -n "$_rl" ]; do
          case "$_rl" in
            '['*) break ;;
            USERNAME=*) _rc_u="${_rl#USERNAME=}" ;;
            USERPASSWORD=*) _rc_p="${_rl#USERPASSWORD=}" ;;
          esac
        done < "$RC"
      fi
      if [ "$_rc_u" != "$_want_u" ] || [ "$_rc_p" != "$_pwd" ]; then
        export LD_LIBRARY_PATH=/mnt/lib
        [ "$_rc_u" != "$_want_u" ] && /mnt/bin/rwconf $RC w " " USERNAME "$_want_u"
        [ "$_rc_p" != "$_pwd" ] && /mnt/bin/rwconf $RC w " " USERPASSWORD "$_pwd"
        unset LD_LIBRARY_PATH
      fi
    fi
  fi
  # privacy mode kept over the restart (controlscripts/privacy): the flag exists before the first picture
  [ "$BC_PRIVACY_SCREEN" = 1 ] && : > /tmp/tc100_privacy
  # 3D noise reduction (boot.conf NR3D=1, its one switch): ak39_vi.nr3d (0644) takes the 6 MB reference frame from CMA
  # while nothing streams yet (tc100_rtsp, the first user of the video device, starts just below) and turns 3D-NR on.
  # A refusal (-ENOMEM: no room, -EBUSY: already streaming) leaves 3D-NR off. If the 6 MB taken first leaves no room
  # for the capture buffers (1080p: no video), set NR3D=0 in boot.conf, write 0 to the parameter (frees the memory
  # while nothing streams) and restart the video service (controlscripts/rtsp-h26x restart): no reboot.
  # NR3D=0: nothing is written; absent = 1, the default since 2026-11-14 (a kernel started with ak39_vi.nr3d=1 keeps it). Test queue NR3D-01.
  case "${BC_NR3D:-1}" in
    1|auto)
      if [ ! -e /sys/module/ak39_vi/parameters/nr3d ]; then
        echo "[tc100-v3] 3D-NR requested (NR3D=${BC_NR3D:-1}) but this kernel has no ak39_vi.nr3d: left off" > /dev/console
      elif echo 1 > /sys/module/ak39_vi/parameters/nr3d 2>/dev/null; then
        echo "[tc100-v3] 3D-NR ready (NR3D=${BC_NR3D:-1}, ak39_vi.nr3d=$(cat /sys/module/ak39_vi/parameters/nr3d 2>/dev/null), overflows $(cat /sys/module/ak39_vi/parameters/nr3d_overflow 2>/dev/null))" > /dev/console
      else
        echo "[tc100-v3] 3D-NR requested (NR3D=${BC_NR3D:-1}) but the kernel refused the reference frame (no CMA room or already streaming): left off" > /dev/console
      fi
      ;;
  esac
  sh $TB/rtsp-launch.sh
  [ -f /mnt/scripts/boot-milestones.sh ] && sh /mnt/scripts/boot-milestones.sh rtsp_launched
  # the 6.6 kernel logs the sensor id only once the video is open: choose the board profile again then
  ( sleep 20; sh /mnt/v3/install/inventory.sh --quick > /tmp/inventory.txt.new 2>/dev/null && mv /tmp/inventory.txt.new /tmp/inventory.txt
    B=$(sh /mnt/v3/install/hwcheck.sh /tmp/inventory.txt /mnt/v3/board 2>/dev/null) && { echo "${B#board=}" > /tmp/board; ln -sf "/mnt/v3/board/${B#board=}.conf" /tmp/board.conf; } ) </dev/null >/dev/null 2>&1 &
  NEWRTSP=1
  echo "[tc100-v3] free RTSP server + hardware JPEG pictures active (rtsp://<ip>:554/)" > /dev/console
else
  echo "[tc100-v3] no video: tc100_rtsp or /dev/uio0 missing" > /dev/console
fi

bt step_5
# 5. (the picture cache is written by tc100_rtsp)

bt step_3
# 3. Setup WebUI document root in RAM (after video start so RTSP comes up first)
mkdir -p /tmp/www
# (one ln for every entry: the links have the names of their targets)
set -- /mnt/www/*
[ -e "$1" ] && ln -sfn "$@" /tmp/www/
ln -sfn /tmp/currentpic.cache.jpg /tmp/www/ch0.jpg

bt step_6
# 6. Start Web Server on port 80, with the camera password (root + config/user.pwd, like 2.x)
killall httpd httpfront 2>/dev/null
# the shipped password when none is set yet, also when step 4a did not run (safe mode, no video): web-auth leaves the
# web interface open without one
[ -s /mnt/config/user.pwd ] || { [ -s /mnt/config/user.pwd.dist ] && ( umask 077; cp /mnt/config/user.pwd.dist /mnt/config/user.pwd ); }
# the secret files of the settings folder at mode 600 at every boot (a restore or an old write kept 644 or 755) [secmode]
[ -r /mnt/scripts/secret-modes.sh ] && . /mnt/scripts/secret-modes.sh && secret_modes_fix /mnt/config && secret_modes_fix /mnt/sd/config
sh /mnt/v3/linux66-sd/web-auth
# the busybox httpd of the base image answers 404 for "/" (no directory index): httpfront redirects it to /index.html
# boot.conf NET_LAN_ONLY: httpfront closes connections from outside the allowed networks itself (no packet filter)
if [ -x /mnt/tc100test/httpfront ]; then
  TC100_NET_ALLOW="$(sh -c '. /mnt/scripts/common_functions.sh; netacl_allow_list' 2>/dev/null)" TC100_WEB_LOCKOUT="$BC_WEB_LOCKOUT" TC100_NATIVE_STATUS=1 \
    HTTPSD_HOST_CHECK="${BC_HTTPSD_HOST_CHECK:-1}" HTTPSD_ALLOWED_HOSTS="$BC_HTTPSD_ALLOWED_HOSTS" \
    /mnt/tc100test/httpfront -p 80 -h /tmp/www &
else
  /usr/sbin/httpd -p 80 -h /tmp/www
fi
echo "[tc100-v3] WebUI active on port 80" > /dev/console
[ -f /mnt/scripts/boot-milestones.sh ] && sh /mnt/scripts/boot-milestones.sh web_ready

bt step_7
# 7. (RTSP: tc100_rtsp, step 4a)

bt step_8
# 8. Steps 8 onwards run the control scripts (/tmp/linux66, created at the top of this script, tells shared scripts
#    they run on 3.0). Files from the repository may lack the execute bit: always run
#    them with sh.
CS=/mnt/controlscripts
# One resident loop for the slow periodic jobs (scripts/housekeeper.sh: web guard, network guard, SD panel, and the jobs
# the control scripts register: RTSP/MQTT watchdogs, health snapshot, log persistence; always on since 3.6.0).
if [ -f /mnt/scripts/housekeeper.sh ]; then
  sh /mnt/scripts/housekeeper.sh start </dev/null >/dev/null 2>&1
  # its restarter: a service-watchdog.sh process that checks the pid file every 60 s and runs "housekeeper.sh start" when
  # the loop is gone (never a reboot).
  sh /mnt/scripts/housekeeper.sh supervise </dev/null >/dev/null 2>&1
fi
# RTSP restarter (scripts/service-watchdog.sh through the rtsp-h26x shim): tc100_rtsp was started above
[ "$NEWRTSP" = 1 ] && [ -f $CS/rtsp-h26x ] && sh $CS/rtsp-h26x watchdog </dev/null >/dev/null 2>&1
# ONVIF (tc100-onvifd): off by default as on 2.x, on when switched on in Services (config/autostart/onvif)
if [ "$SAFE" = 0 ] && [ -f $CS/onvif ] && [ -e /mnt/config/autostart/onvif ]; then
  sh $CS/onvif restart </dev/null >/dev/null 2>&1
  echo "[tc100-v3] ONVIF service active on port 8081 & WS-Discovery UDP 3702" > /dev/console
fi

bt step_9
# 9. Day/night. The IR-cut coil is pulsed once to the position the state file says (day after boot), then the
#    automatic switching starts unless it was switched off (Services, or "Day" / "Night" under the picture:
#    no config/autostart/auto-night-detection, or daynight=3 in rtspserver.conf).
_ic=""
[ -r /var/run/ircut ] && read -r _ic < /var/run/ircut 2>/dev/null
sh /mnt/bin/setconf -k e -v "${_ic:-1}" </dev/null >/dev/null 2>&1
bt step_9_ircut_done
DN=
if [ -r /mnt/config/rtspserver.conf ]; then
  while IFS='=' read -r _k _v; do [ "$_k" = daynight ] && { DN=$_v; break; }; done < /mnt/config/rtspserver.conf
fi
if [ "$SAFE" = 1 ]; then
  :	# safe mode: no video, nothing to switch
elif [ -f $CS/auto-night-detection ] && [ "$DN" != 3 ]; then	# daynight=3 (manual) is the only off switch
  sh $CS/auto-night-detection start </dev/null >/dev/null 2>&1
  echo "[tc100-v3] Auto Day/Night detection active" > /dev/console
elif [ "$DN" = 3 ]; then
  # R9-02: a manual Day / Night choice (daynight=3) left from earlier kept the automatic switching off without a word
  echo "[tc100-v3] Auto Day/Night detection not started: manual day/night mode (daynight=3); Auto under the picture or Services turns it on" > /dev/console
  logger -t tc100-v3 "auto day/night not started: manual mode (daynight=3)" 2>/dev/null
fi

bt step_9b
# 9b. W-NET: the Wi-Fi chip may fail to power on after a warm reboot (no wlan0): probe it again, then power-cycle it
#     (scripts/wifi-recover.sh), in the background; the Wi-Fi settings are applied again when wlan0 comes back
[ -e /sys/class/net/wlan0 ] || { sh /mnt/scripts/wifi-recover.sh run </dev/null >/dev/null 2>&1 & }

bt step_10
# 10. MQTT Bridge: only when MQTT_ENABLE=1 in config/mqtt.conf (its one switch, scripts/service-switch.sh). Switched off
#     (the default) the daemon exits at once; starting it anyway cost ~3 s here (AU-21). Settings -> MQTT starts it.
if [ "$SAFE" = 0 ] && [ -f $CS/mqtt-bridge ] && svc_on mqtt-bridge; then
  sh $CS/mqtt-bridge start </dev/null >/dev/null 2>&1
  echo "[tc100-v3] MQTT bridge service launched" > /dev/console
fi

bt step_11
# 11. Motion detection (in tc100_rtsp): only when the web UI left it on (rtspserver.conf mdenabled=1, its one switch);
#     otherwise it stays off, as on 2.x.
if [ "$SAFE" = 0 ] && [ -f $CS/motion-detection ] && svc_on motion-detection; then
  sh $CS/motion-detection start </dev/null >/dev/null 2>&1
  echo "[tc100-v3] Motion detection service active" > /dev/console
else
  rm -f /tmp/tc100_md
fi

bt step_12
# 12. Recording: the recorder is inside tc100_rtsp and follows REC_LOCAL of boot.conf by itself (it waits for a card).
#     REC_LOCAL is its one switch (Settings -> Recording, and the Services page "Boot" toggle write it): nothing to
#     start here.

bt step_12a
# 12a. Clock: the SoC has no battery-backed time (it starts in 1970), so recordings, logs and MQTT stamps would be
#      wrong. Set it with ntpd once the Wi-Fi is up (server: first line of config/ntp_srv.conf, else pool.ntp.org),
#      then every hour. The time zone comes from config/timezone.conf (Services/Système page).
#      ENABLE_NTP=0 in boot.conf turns it off.
if [ "$BC_ENABLE_NTP" != 0 ]; then
  S=""
  [ -r /mnt/config/ntp_srv.conf ] && read -r S < /mnt/config/ntp_srv.conf 2>/dev/null
  [ -n "$S" ] || S=pool.ntp.org
  ntpd -p "$S" </dev/null >/dev/null 2>&1 &
  # NTP blocked (UDP 123): the Date header of the router's web page after 2 minutes (scripts/time-fallback.sh,
  # TIME_HTTP_FALLBACK=0 turns it off)
  ( sleep 120; exec sh /mnt/scripts/time-fallback.sh run ) </dev/null >/dev/null 2>&1 &
fi
# Scheduled reboot (Settings -> System): the managed entry of config/cron/crontabs/root, run by crond
# crond only when there is something to run (a non-comment line in the crontab): without an entry the resident daemon
# woke up every minute for nothing. The Settings schedule starts it itself when it saves one (action.cgi
# restart_crond_if_enabled).
# Schedules (P36-02, config/schedules.conf, SCHEDULES_ENABLE=0 by default): the generated block of that crontab is made
# again before crond starts (a restored or edited file), and crond is needed when the table is on.
SCHED_ON=0
if [ "$SAFE" != 1 ] && [ -f /mnt/scripts/schedules.sh ]; then
  sh /mnt/scripts/schedules.sh apply </dev/null >/dev/null 2>&1
  sh /mnt/scripts/schedules.sh enabled </dev/null >/dev/null 2>&1 && SCHED_ON=1
fi
if on "$BC_ENABLE_CROND" || on "$BC_REBOOT_SCHEDULE_ENABLE" || [ "$SCHED_ON" = 1 ]; then
  mkdir -p /mnt/config/cron/crontabs
  _cron=0
  if [ -r /mnt/config/cron/crontabs/root ]; then
    while IFS= read -r _l || [ -n "$_l" ]; do
      case "$_l" in ''|'#'*) continue ;; esac
      case "$_l" in *[!\ \	]*) _cron=1; break ;; esac
    done < /mnt/config/cron/crontabs/root
  fi
  # [crond-dup] schedules.sh apply above may have started it already: never a second one (each job would run twice)
  if [ "$_cron" = 1 ] && ! ps 2>/dev/null | awk '/crond -c \/mnt\/config\/cron/ && !/awk/ { f = 1 } END { exit !f }'; then
    crond -c /mnt/config/cron/crontabs </dev/null >/dev/null 2>&1
  fi
fi
# the profile of the current period once the clock is set (waits for ntpd, at most 10 minutes, detached)
[ "$SCHED_ON" = 1 ] && ( sh /mnt/scripts/schedules.sh boot </dev/null >/dev/null 2>&1 & )
# LEDs as set in Settings (FRONT_LED / RED_LED), not left as the boot found them
sh -c '. /mnt/scripts/common_functions.sh
  case "$1" in 1|true|yes|on) front_led on ;; *) front_led off ;; esac
  case "$2" in 1|true|yes|on) red_led on ;; *) red_led off ;; esac' _ "$BC_FRONT_LED" "$BC_RED_LED" </dev/null >/dev/null 2>&1

bt step_12b
# 12b. Services switched on in the web UI, one switch each, what the page shows is what starts:
#      - the services with a settings key (scripts/service-switch.sh: sound detection ENABLE, SYSLOG_ENABLE,
#        MEM_GUARD_ENABLE, WIFI_RESCUE, TELEGRAM_ENABLE), whatever config/autostart holds for them;
#      - the others from the Services page "Boot" toggle (a file in config/autostart): button-actions, health-snapshot,
#        ftp/telnet, mdns... Started detached, one after the other.
#      Left out: the ones started above (MQTT, motion, recording, day/night, ONVIF), the LEDs (FRONT_LED / RED_LED,
#      just applied), the numbered system entries of 2.x and web-server (httpfront, step 6). The Frigate + Home
#      Assistant profile switches some of them off once, when it is chosen (wizard.cgi), not at every start.
# Note: whep (tc100-whep) starts on demand in www/cgi-bin/whep.cgi when WHEP!=0 (saves 1-4 MB RAM at boot when idle).
for n in sound-detection syslog-forward memory-guard wifi-rescue telegram-bot; do
  svc_on $n || continue
  [ "$SAFE" = 1 ] && [ "$n" != wifi-rescue ] && continue
  [ -f $CS/$n ] || continue
  sh $CS/$n start </dev/null >/dev/null 2>&1 &
  sleep 0.2 2>/dev/null || usleep 200000 2>/dev/null || true   # light spacing between backgrounded starts
done
# 12b (cont.) [wireguard] the VPN (rc7): only when WG_ENABLE=1 in config/wireguard.conf (its one switch, off by default),
#       never in safe mode. Detached: it waits for the clock (a handshake stamped 1970 is refused by the peer), at most
#       10 minutes, then makes wg0. On the 6.6 kernel (no WireGuard) it logs that and stops.
if [ "$SAFE" != 1 ] && [ -f /mnt/scripts/wireguard.sh ] && svc_on wireguard; then
  ( sh /mnt/scripts/wireguard.sh start boot </dev/null >/dev/null 2>&1 & )
fi
# 12b (cont.) [qrwifi-3.5] Wi-Fi by QR code (roadmap 3.5.0 R3): a camera with no network configured listens for a Wi-Fi QR code
#       60 s now, after ~5 min and after ~30 min (scripts/qr-wifi.sh boot; never when a network is configured, never with
#       QR_WIFI=0 in boot.conf). The reset button held 3-7 s opens a window too (scripts/wifi-rescue.sh start-ap).
if [ "$SAFE" != 1 ] && [ -f /mnt/scripts/qr-wifi.sh ]; then
  ( sh /mnt/scripts/qr-wifi.sh boot </dev/null >/dev/null 2>&1 & )
fi
if [ "$SAFE" != 1 ] && svc_on https-server && [ -f $CS/https-server ]; then
  sh $CS/https-server start </dev/null >/dev/null 2>&1 &
fi
for f in /mnt/config/autostart/*; do
  n=${f##*/}
  case "$n" in [0-9]*|\*|cpu-scaler|web-server|rtsp-h26x|onvif|auto-night-detection|mqtt-bridge|motion-detection|recording|front-led|red-led|sound-detection|syslog-forward|memory-guard|wifi-rescue|telegram-bot|https-server) continue ;; esac
  svc_switch $n && continue	# its settings key decides (loop above)
  # safe mode: only what keeps the camera reachable
  [ "$SAFE" = 1 ] && case "$n" in ssh-server|telnet-server|button-actions) ;; *) continue ;; esac
  [ -f $CS/$n ] || continue
  sh $CS/$n start </dev/null >/dev/null 2>&1 &
  sleep 0.2 2>/dev/null || usleep 200000 2>/dev/null || true
done

bt step_12b2
# 12b2. Logs kept across reboots: the RAM logs (dmesg, syslog, tc100_rtsp and the other services) are copied to the card
#       (/mnt/sd/logs/boot-NNNN, last 5 boots) every 10 minutes and before a deliberate reboot (reboot-tracker.sh intent
#       calls it). The Logs page lists them. LOG_PERSIST=0 in boot.conf turns it off.
if [ -f /mnt/scripts/log-persist.sh ] && [ "$BC_LOG_PERSIST" != 0 ]; then
  # a job of the housekeeper (first save after 120 s, then every LOG_PERSIST_MIN minutes), else a loop of its own
  sh /mnt/scripts/housekeeper.sh job add log-persist bg 600 120 /var/run/log-persist.pid \
    sh /mnt/scripts/log-persist.sh hk </dev/null >/dev/null 2>&1 ||
    ( exec sh /mnt/scripts/log-persist.sh run ) </dev/null >/dev/null 2>&1 &
fi

bt step_12b2b
# 12b2b. Reboot tracker every 15 minutes: the critical log lines to important.log and the "last seen alive" heartbeat
#        that dates an unexpected restart (SD card when there is one, else RAM: never the flash)
sh /mnt/scripts/housekeeper.sh job add reboot-tracker bg 900 300 - sh /mnt/scripts/reboot-tracker.sh hk </dev/null >/dev/null 2>&1
# item 32: WIFI_AIM=1: the front LED blinks with the Wi-Fi signal for 5 minutes, to aim the camera without a screen
on "$BC_WIFI_AIM" && ( exec sh /mnt/scripts/wifi-aim.sh run ) </dev/null >/dev/null 2>&1 &
# item 40: WIFI_ROAM=1: leave a weak access point for a much better one of the same SSID (repeaters, mesh)
on "$BC_WIFI_ROAM" && sh /mnt/scripts/housekeeper.sh job add wifi-roam bg 60 120 - sh /mnt/scripts/wifi-roam.sh once </dev/null >/dev/null 2>&1
# several saved Wi-Fi networks: back to the main one, address after a change (does nothing with one network)
sh /mnt/scripts/housekeeper.sh job add health-facts bg 300 100 - sh /mnt/scripts/health-facts.sh </dev/null >/dev/null 2>&1	# Health page, MQTT
sh /mnt/scripts/housekeeper.sh job add wifi-failover bg 60 150 - sh /mnt/scripts/wifi-failover.sh once </dev/null >/dev/null 2>&1
# IR-cut re-assert (2026-11-14): the latching filter coil gets its current position pulsed again every IRCUT_REASSERT_MIN
# minutes (boot.conf, default 30, 0 = off): the .11's filter was found out of the day position with the state file at day
_ira=$BC_IRCUT_REASSERT_MIN
case "${_ira:=30}" in ''|*[!0-9]*) _ira=30 ;; esac
[ "$_ira" -gt 0 ] && sh /mnt/scripts/housekeeper.sh job add ircut-reassert bg $((_ira * 60)) $((_ira * 60)) - sh /mnt/scripts/ircut-reassert.sh </dev/null >/dev/null 2>&1
# item 28: the logs in RAM that do not cap themselves, every 10 minutes (scripts/log-cap.sh, LOG_CAP_KB)
sh /mnt/scripts/housekeeper.sh job add log-cap bg 600 600 - sh /mnt/scripts/log-cap.sh </dev/null >/dev/null 2>&1

# P36-06: NOTIFY_SECURITY=1 (notify.conf, off by default): the lockouts of the web fronts are read from their logs every minute
[ -f /mnt/scripts/security-alert.sh ] && on "$(svc_kv /mnt/config/notify.conf NOTIFY_SECURITY 0)" &&
  sh /mnt/scripts/housekeeper.sh job add security-alert bg 60 90 - sh /mnt/scripts/security-alert.sh watch </dev/null >/dev/null 2>&1
# [rc10] off-site configuration backup (backup.conf BACKUP_ENABLE=1 and an address): once a day, the first 15 min after boot
[ -f /mnt/scripts/config-backup.sh ] && [ "$SAFE" != 1 ] && sh /mnt/scripts/config-backup.sh job </dev/null >/dev/null 2>&1

bt step_12b3
# 12b3. Wi-Fi quality over time (boot.conf WIFI_QUALITY=1, off by default): one sample a minute in RAM
#       (scripts/wifi-quality.sh), a housekeeper job, else a loop of its own.
#       Seed /tmp/wifi-signal.avg immediately via nl80211 (`iw dev wlan0 link`) so WEXT-free readers have a fresh value from boot.
if [ -d /sys/class/net/wlan0 ]; then
  _wiw=/mnt/ext/bin/iw; [ -x "$_wiw" ] || _wiw=$(command -v iw 2>/dev/null || true)
  if [ -n "$_wiw" ]; then
    _ws=$("$_wiw" dev wlan0 link 2>/dev/null | sed -n 's/^[[:space:]]*signal:[[:space:]]*\(-[0-9]*\).*/\1/p' | head -n 1)
    case "$_ws" in -[0-9]|-[0-9][0-9]|-10[0-9]|-110)
      read -r _wu _ < /proc/uptime 2>/dev/null
      echo "${_wu%.*} $_ws" > /tmp/wifi-signal.avg.tmp && mv -f /tmp/wifi-signal.avg.tmp /tmp/wifi-signal.avg ;; esac
  fi
fi
if [ -f /mnt/scripts/wifi-quality.sh ] && on "$BC_WIFI_QUALITY"; then
  sh /mnt/scripts/housekeeper.sh job add wifi-quality bg 60 30 /var/run/wifi-quality.pid \
    sh /mnt/scripts/wifi-quality.sh hk </dev/null >/dev/null 2>&1 ||
    ( exec sh /mnt/scripts/wifi-quality.sh run ) </dev/null >/dev/null 2>&1 &
fi

bt step_12b4
# 12b4. Tamper / occlusion detection (config/tamper.conf ENABLE=1, its one switch, off by default):
if [ "$SAFE" = 0 ] && [ -f /mnt/scripts/tamper-detect.sh ] && on "$(svc_kv /mnt/config/tamper.conf ENABLE 0)"; then
  sh /mnt/scripts/housekeeper.sh job add tamper-detect bg 2 5 /var/run/tamper-detect.pid \
    sh /mnt/scripts/tamper-detect.sh hk </dev/null >/dev/null 2>&1 ||
    ( exec sh /mnt/scripts/tamper-detect.sh run ) </dev/null >/dev/null 2>&1 &
fi

bt step_12c
# 12c. Every minute (scripts/web-guard.sh): the web server answers (else restart httpfront, then a rescue telnet),
#      the network (net-guard.sh: reboot after NET_GUARD_MIN minutes without the gateway) and the SD card panel
#      (sdinfo-sd.sh, also run once now).
sh /mnt/v3/linux66-sd/sdinfo-sd.sh </dev/null >/dev/null 2>&1
# item 41: a card the kernel found "not properly unmounted" (a power cut) is checked and repaired once the camera runs
# from its flash (SD_AUTO_REPAIR=1; sd-diag.sh pauses the recorder, unmounts, fsck.fat -a, mounts again)
if [ -f /tmp/flashmode ] && on "$BC_SD_AUTO_REPAIR" && dmesg 2>/dev/null | grep -q 'FAT-fs (mmcblk0[p1]*): Volume was not properly unmounted'; then
  ( sleep 60; exec sh /mnt/scripts/sd-diag.sh repair ) </dev/null >/dev/null 2>&1 &
fi
# the Recordings page plays and downloads /DCIM/<clip>.mp4 and shows /DCIM/<clip>.jpg
[ -e /tmp/www/DCIM ] || ln -sfn /mnt/DCIM /tmp/www/DCIM
# the timelapse player (Recordings page) reads /timelapse/<day>/<HHMMSS>.jpg from the card (a link that may dangle)
[ -L /tmp/www/timelapse ] || ln -sfn /mnt/sd/timelapse /tmp/www/timelapse
# (the housekeeper does these three checks itself; web-guard.sh run is the loop of HOUSEKEEPER=0)
sh /mnt/scripts/housekeeper.sh active </dev/null >/dev/null 2>&1 || ( exec sh /mnt/scripts/web-guard.sh run ) </dev/null >/dev/null 2>&1 &

bt step_12d
# 12d. Update notice (boot.conf UPDATE_CHECK=1): asks GitHub once the clock is set (curl + jq of the flash image)
case "$BC_UPDATE_CHECK" in
  1|true|yes|on) ( sleep 120; exec sh /mnt/scripts/update-check.sh ) </dev/null >/dev/null 2>&1 & ;;
esac

bt step_12e
# 12e. Tell the user the camera is ready: the startup chime of 2.x on the speaker (BOOT_SOUND=0 in boot.conf: silent),
#      and how to reach it, on the card (tc100-3/ADRESSE.txt, Windows line ends): its address once the network gave
#      one; without a network after 12 minutes, the name and password of its rescue access point (scripts/wifi-rescue.sh
#      starts it after 10 minutes without Wi-Fi), so that a camera with a wrong or missing wifi.txt can still be set up.
# (a first start that installs itself to the flash, step 12f, plays the chime only once it runs from the flash)
AUTO_INSTALL=0
[ -f /tmp/flashmode ] || ! sh /mnt/v3/install/auto-install.sh pending </dev/null >/dev/null 2>&1 || AUTO_INSTALL=1
# BOOT_SOUND_NAME (item 48, Settings -> Sounds): the clip, a custom one on the card first (sound_path in
# common_functions.sh); the built-in startup sound when it is missing (an older BOOT_SOUND_NAME=startup_complete or
# chime, clips removed on 2026-11-06, lands here)
_bs=/mnt/sounds/startup.alaw	# built-in clips are A-law since rc31 (converted at build time)
[ -s "$_bs" ] || _bs=/mnt/sounds/startup.pcm
case "$BC_BOOT_SOUND_NAME" in ''|*[!A-Za-z0-9_-]*) ;; *)
  for _f in "/mnt/sd/tc100-3/sounds/$BC_BOOT_SOUND_NAME.pcm" "/mnt/sounds/$BC_BOOT_SOUND_NAME.alaw" "/mnt/sounds/$BC_BOOT_SOUND_NAME.pcm"; do
    [ -s "$_f" ] && { _bs=$_f; break; }
  done ;;
esac
[ "$BC_BOOT_SOUND" = 0 ] || [ "$SAFE" = 1 ] || [ $AUTO_INSTALL = 1 ] || ( sleep 3; sh /mnt/scripts/speaker-play.sh "$_bs" 60 ) </dev/null >/dev/null 2>&1 &
( i=0; IP=
  while [ $i -lt 144 ]; do
    IP=$(ip -4 addr show wlan0 2>/dev/null | sed -n 's/.*inet \([0-9.]*\).*/\1/p' | head -n 1)
    [ -n "$IP" ] && [ "$IP" != 10.42.0.1 ] && break
    IP=; sleep 5; i=$((i + 1))
  done
  _sd_on=0
  while read -r _m_dev _m_mp _m_fs _; do
    [ "$_m_mp $_m_fs" = "/mnt/sd vfat" ] && { _sd_on=1; break; }
  done < /proc/mounts
  [ "$_sd_on" = 1 ] || exit 0
  mkdir -p /mnt/sd/tc100-3
  _ver=""; [ -r /mnt/VERSION ] && read -r _ver < /mnt/VERSION 2>/dev/null
  if [ -n "$IP" ]; then
    [ -r /proc/sys/kernel/hostname ] && read -r _ahost < /proc/sys/kernel/hostname 2>/dev/null || _ahost="$(hostname)"
    printf 'TC100 %s\r\nWeb page: http://%s/  (or http://%s/)\r\nRTSP: rtsp://%s:554/video0_unicast\r\nWritten %s\r\n' \
      "$_ver" "$IP" "${_ahost:-$(hostname)}" "$IP" "$(date '+%Y-%m-%d %H:%M')"
  else
    S=$(sh /mnt/scripts/wifi-rescue.sh status 2>/dev/null)
    _wr_ssid=""; _wr_psk=""
    _wr_nl='
'
    _wr_oifs="$IFS"; IFS="$_wr_nl"; set -f
    for _wr_l in $S; do
      case "$_wr_l" in
        ssid=*) _wr_ssid="${_wr_l#ssid=}" ;;
        psk=*) _wr_psk="${_wr_l#psk=}" ;;
      esac
    done
    set +f; IFS="$_wr_oifs"
    printf 'TC100 %s: no Wi-Fi network after 12 minutes (wrong or missing wifi.txt?).\r\n' "$_ver"
    printf 'Connect a phone or computer to the camera'"'"'s own Wi-Fi:\r\n  name: %s\r\n  password: %s\r\n' \
      "$_wr_ssid" "$_wr_psk"
    printf 'then open http://10.42.0.1/ and set the Wi-Fi in Settings -> Network.\r\n'
    printf 'Or: power off, put a wifi.txt (SSID=..., PASSWORD=...) at the root of this card, power on.\r\n'
  fi > /mnt/sd/tc100-3/ADRESSE.txt
  sync ) </dev/null >/dev/null 2>&1 &

bt step_12f
# 12f. First start from a card fresh from the stock-firmware hook: checks the camera and the copy of its original flash,
#      then installs to the flash by itself (v3/install/auto-install.sh; ESSAI.txt on the card keeps the trial mode,
#      RESTAURER.txt puts the original system back). Trial mode only; the video server needs 20 s to deliver frames.
[ $AUTO_INSTALL = 1 ] && ( sleep 20; exec sh /mnt/v3/install/auto-install.sh ) </dev/null >/dev/null 2>&1 &

bt step_12g
# 12g. In SD trial mode, collect a privacy-safe Linux 6.6 hardware & streaming report onto the card (never in flash mode)
if [ ! -f /tmp/flashmode ]; then
  ( sleep 35
    _sd_on=0
    while read -r _m_dev _m_mp _m_fs _; do
      [ "$_m_mp $_m_fs" = "/mnt/sd vfat" ] && { _sd_on=1; break; }
    done < /proc/mounts
    [ "$_sd_on" = 1 ] || exit 0
    mkdir -p /mnt/sd/tc100-3
    _rpt=/mnt/sd/tc100-3/tc100-trial-report.txt
    sh /mnt/v3/install/inventory.sh --quick > /tmp/inventory.txt 2>/dev/null || :
    {
      echo "# TC100 Linux 6.6 SD trial report ($(date '+%Y-%m-%d %H:%M:%S' 2>/dev/null))"
      echo "uname=$(uname -a 2>/dev/null)"
      echo "cmdline=$(cat /proc/cmdline 2>/dev/null)"
      echo "board_profile=$(cat /tmp/board 2>/dev/null)"
      echo "hwcheck=$(sh /mnt/v3/install/hwcheck.sh /tmp/inventory.txt /mnt/v3/board 2>&1 || true)"
      echo "hwcheck_strict=$(HWCHECK_FLASH_ID=1 sh /mnt/v3/install/hwcheck.sh /tmp/inventory.txt /mnt/v3/board 2>&1 || true)"
      echo
      echo "## Linux 6.6 inventory (--quick)"
      cat /tmp/inventory.txt 2>/dev/null
      echo
      echo "## Kernel hardware messages (dmesg)"
      dmesg 2>/dev/null | grep -iE 'spi|nor|mtd|ak39|sensor|isp|rtl8|usb 1-|ak_pcm|asoc|gpio|mmc' | tail -n 80
      echo
      echo "## Video & WebRTC live status"
      cat /tmp/tc100_live/status 2>/dev/null || echo "(no live status)"
      head -n 20 /tmp/logs/tc100_rtsp.log 2>/dev/null || :
      grep 'STAT ' /tmp/logs/tc100_rtsp.log 2>/dev/null | tail -n 5 || :
      echo
      echo "## Wi-Fi link summary (privacy-safe)"
      ip -4 addr show wlan0 2>/dev/null | grep 'inet ' | head -n 1 || echo "no wlan0 IPv4"
      iw dev wlan0 link 2>/dev/null | grep -E 'freq:|RX:|TX:|signal:|tx bitrate:' || :
    } > "$_rpt.tmp" 2>/dev/null && mv -f "$_rpt.tmp" "$_rpt" && sync
    # compatibility report of the TC100 family (one verdict per function, tc100-3/compat-report.txt), once the video
    # has run a minute; also added to the end of the trial report (Hardware -> Compatibility check runs it again)
    sleep 60
    if sh /mnt/v3/install/compat-check.sh --quiet && [ -s /mnt/sd/tc100-3/compat-report.txt ]; then
      { echo; echo "## Compatibility report (tc100-3/compat-report.txt)"; cat /mnt/sd/tc100-3/compat-report.txt; } >> "$_rpt" 2>/dev/null
      sync
    fi
  ) </dev/null >/dev/null 2>&1 &
fi

bt step_13
# 13. Low memory (45 MB, no swap): when the web pages start many CGI processes at once the kernel OOM killer may
#     run. The streaming server, the web server and ONVIF must never be its victims (shells and CGIs may be).
for p in tc100_rtsp httpfront tc100-httpsd tc100-onvifd tc100-supervisord dropbear; do
  for pid in $(pidof $p 2>/dev/null); do echo -900 > /proc/$pid/oom_score_adj 2>/dev/null; done
done

[ -f /mnt/scripts/boot-milestones.sh ] && sh /mnt/scripts/boot-milestones.sh boot_complete
echo "[tc100-v3] All services initialized successfully." > /dev/console
