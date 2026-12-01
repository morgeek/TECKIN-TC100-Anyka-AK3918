#!/bin/sh
# flashmode-prep.sh: user space from the SPI flash. Called by the initramfs boot script (S39tc100) when the system runs in
# "flash mode" (kernel command line flashroot=1, or the file tc100test/flashmode on the card for tests).
# Before: the squashfs of the user space is mounted read-only at /rom; the SD card, if any, is mounted at /mnt/sd.
# After:  /mnt is a small RAM disk holding links to /rom (bin lib scripts controlscripts www v3 tc100test) and the
#         writable settings (/mnt/config, restored from the flash slots cfga/cfgb and saved back when they change);
#         the card (optional, video storage only) is back at /mnt/sd, and /mnt/DCIM points to it.
R=/rom
log() { echo "[flashmode] $*" > /dev/console; }
mkdir -p /tmp/cardmnt
CARD=0; if grep -q ' /mnt/sd vfat ' /proc/mounts; then mount --move /mnt/sd /tmp/cardmnt && CARD=1; fi
mount -t tmpfs -o size=6m,mode=755 tmpfs /mnt || { log "cannot create /mnt"; exit 1; }
for d in bin scripts controlscripts www v3 tc100test ext sounds; do [ -e $R/$d ] && ln -s $R/$d /mnt/$d; done
# Libraries: the free ones of the image only. The "vendor" partition (a squashfs made at install from the camera
# itself, v3/install) is mounted for the camera's sensor tuning (/vendor/isp.conf); its libraries (uClibc runtime,
# encoder control) are no longer used since 3.0.1-rc34 (tc100_rtsp is a musl program with the free encoder), so they
# are not linked into /mnt/lib any more.
mkdir -p /mnt/lib /vendor
# the vendor partition, or, on a camera of the F6 layout whose image was not moved yet, its old place inside the grown
# stack partition (read-only loop): v3/linux66-sd/vendor-mount
_vm=$(sh $R/v3/linux66-sd/vendor-mount /vendor 2>/dev/null) && log "vendor image mounted ($_vm)" || log "vendor partition not mounted"
for f in $R/lib/*; do [ -e "$f" ] && [ ! -e "/mnt/lib/${f##*/}" ] && ln -s "$f" "/mnt/lib/${f##*/}"; done
cp $R/VERSION /mnt/VERSION 2>/dev/null
mkdir -p /mnt/config; cp -a $R/config/. /mnt/config/ 2>/dev/null
# defaults: every shipped *.dist becomes the live file until the user changes it
for f in /mnt/config/*.dist; do
  b=${f%.dist}
  [ -e "$b" ] || cp "$f" "$b"
done
mkdir -p /mnt/config/autostart /mnt/config/presets
CFG=/mnt/config sh $R/v3/linux66-sd/cfg-persist restore
( CFG=/mnt/config exec sh $R/v3/linux66-sd/cfg-persist daemon ) </dev/null >/dev/null 2>&1 &
mkdir -p /mnt/sd
# R25: a boot / install card (files that make the vendor boot use it, same list as scripts/rec-storage.sh) is not video
# storage: the initramfs mounted it read-write for the SD mode, and kept here it was written to (ADRESSE.txt, logs) and
# offered to the recorder and to the update (IPCAM1, rc31 and rc32, the owner's old 3.0 SD card with wifitest/).
SD_BOOT_FILES="wifitest uImage uimage root.sqsh4 usr.sqsh4 usr.jffs2"
if [ $CARD = 1 ]; then
  for b in $SD_BOOT_FILES; do
    [ -e /tmp/cardmnt/$b ] || continue
    if umount /tmp/cardmnt 2>/dev/null; then CARD=0; log "SD card refused for video storage: it carries $b (boot files)"
    else mount -o remount,ro /tmp/cardmnt 2>/dev/null; log "SD card carries $b (boot files): kept read-only"; fi
    break
  done
fi
if [ $CARD = 1 ]; then
  mount --move /tmp/cardmnt /mnt/sd
  mkdir -p /mnt/sd/DCIM /mnt/sd/records 2>/dev/null
  log "SD card kept for video storage (/mnt/sd)"
else
  mount -t tmpfs -o size=16k tmpfs /mnt/sd    # no card: nothing can be recorded into RAM
  log "no SD card: no video storage"
fi
ln -s /mnt/sd/DCIM /mnt/DCIM
touch /tmp/flashmode
log "user space from flash ($(cat /mnt/VERSION 2>/dev/null))"
