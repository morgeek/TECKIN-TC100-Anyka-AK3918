#!/bin/sh
# sd-format.sh — Safe in-camera formatting of microSD cards to FAT32 (audit 2026-11-06, F4).
# Usage: sd-format.sh [format]
# Formats the microSD card partition as FAT32 (32 KB cluster size, label TC100_SD).
# Safety rules (AGENTS.md):
#   - Refuses if the camera is currently running from the SD card.
#   - Refuses if the card carries boot/install files (wifitest, uImage, tc100test...) or the backup of the original
#     (stock) firmware that the stock-firmware hook saves (v3/install/stock-hook.sh): tc100-3/backup/flash-stock.bin
#     (the whole flash, the only way back to the stock firmware: v3/install/restore-stock.sh) and
#     tc100-3/backup/env-stock.bin (its U-Boot environment), or a flash-stock.bin at the root or in tc100-3/ (AU-11).
#     The partition backups of the installs and updates (tc100-3/backup/<partition>-<date>.bin) do not block when they
#     hold 3.x data: they are erased with the rest (the page warns that everything on the card is deleted). One that
#     holds anything else (the stock partitions saved by the first install, AU-19 c) blocks like flash-stock.bin.
#   - The card is checked where it is mounted (vfat or exfat on /mnt/sd). When it is not (ejected, never mounted, a
#     file system the camera does not mount there), its partition (else the whole device) is mounted read-only on a
#     private directory under /tmp for the check, then unmounted (trap: never left behind). A card that does not mount
#     at all (new, corrupt, no file system) cannot hold a readable backup: it is formatted.
#   - Pauses local recording and unmounts cleanly before writing.
#   - Remounts and recreates /mnt/sd/DCIM on success.

# test hooks: SD_FORMAT_MNT, SD_FORMAT_REC_STORAGE, SD_FORMAT_DEV, SD_FORMAT_PROC_MOUNTS, SD_FORMAT_TMP,
# SD_FORMAT_MOUNT / SD_FORMAT_UMOUNT (the mount and umount commands), TC100_STORAGE_FILE
MNT_SD="${SD_FORMAT_MNT:-/mnt/sd}"
REC_STORAGE="${SD_FORMAT_REC_STORAGE:-/mnt/scripts/rec-storage.sh}"
PROC_MOUNTS="${SD_FORMAT_PROC_MOUNTS:-/proc/mounts}"
MOUNT="${SD_FORMAT_MOUNT:-mount}"
UMOUNT="${SD_FORMAT_UMOUNT:-umount}"

find_card_dev() {
  if [ -n "$SD_FORMAT_DEV" ]; then
    echo "$SD_FORMAT_DEV"
  elif [ -b /dev/mmcblk0p1 ]; then
    echo "/dev/mmcblk0p1"
  elif [ -b /dev/mmcblk0 ]; then
    echo "/dev/mmcblk0"
  else
    return 1
  fi
}

card_runs_firmware() {
  grep -qE ' /mnt (vfat|exfat) ' "$PROC_MOUNTS" 2>/dev/null && return 0
  grep -qE ' / (vfat|exfat) ' "$PROC_MOUNTS" 2>/dev/null && return 0
  [ ! -f /tmp/flashmode ] && [ "$(cat "${TC100_STORAGE_FILE:-/tmp/tc100-storage}" 2>/dev/null)" != flash ]
}

# the card itself is mounted on MNT_SD (rec-storage.sh puts a small tmpfs there when the card is out or ejected)
card_mounted() {
  grep -qE "^[^ ]+ $MNT_SD (vfat|exfat) " "$PROC_MOUNTS" 2>/dev/null
}

# the read-only check mount of a card that is not mounted on MNT_SD; tmp_cleanup unmounts and removes it (EXIT trap)
TMP_MNT=
tmp_cleanup() {
  [ -n "$TMP_MNT" ] || return 0
  $UMOUNT "$TMP_MNT" 2>/dev/null || $UMOUNT -l "$TMP_MNT" 2>/dev/null
  rmdir "$TMP_MNT" 2>/dev/null
  TMP_MNT=
  return 0
}
trap tmp_cleanup EXIT
# tmp_mount DEV: 0 = mounted read-only on TMP_MNT; 1 = it does not mount (no file system the kernel reads);
# 2 = no private directory could be made (nothing checked: refuse)
tmp_mount() {
  TMP_MNT=$(mktemp -d "${SD_FORMAT_TMP:-/tmp}/sd-format.XXXXXX" 2>/dev/null) || { TMP_MNT=; return 2; }
  [ -d "$TMP_MNT" ] || { TMP_MNT=; return 2; }
  $MOUNT -o ro "$1" "$TMP_MNT" 2>/dev/null && return 0
  tmp_cleanup
  return 1
}

# card_stock_backup DIR: the backup of the original firmware on the card mounted at DIR (relative path), if any
card_stock_backup() {
  for f in tc100-3/backup/flash-stock.bin tc100-3/backup/env-stock.bin flash-stock.bin tc100-3/flash-stock.bin; do
    if [ -e "$1/$f" ]; then
      echo "$f"
      return 0
    fi
  done
  # AU-19 (c): the partition backups of the first installation (flashw -b, when flash-stock.bin was deleted) are the
  # only copy of the stock firmware left. They are named like our own update backups, so the content decides: a
  # backup is ours only when it carries what 3.x writes there. The stock flash holds a squashfs at the start of initrd,
  # stack and vendor (its partitions A, B, C), so a squashfs magic alone proves nothing (see backup_is_ours). Anything
  # else (stock data, blank, unreadable, too short) counts as stock: err on the safe side.
  for f in "$1"/tc100-3/backup/vendor-*.bin "$1"/tc100-3/backup/stack-*.bin "$1"/tc100-3/backup/kernel-*.bin \
    "$1"/tc100-3/backup/initrd-*.bin; do
    [ -e "$f" ] || continue
    bn=${f##*/}
    if ! backup_is_ours "${bn%%-*}" "$f"; then
      echo "tc100-3/backup/$bn"
      return 0
    fi
  done
  return 1
}

# backup_is_ours PARTITION FILE: 0 when the partition backup carries 3.x data. What 3.x writes: kernel = a uImage named
# Linux-6.x (stock: Linux-3.4); initrd = an xz stream, fd377a585a00 (stock: a squashfs, which flashcheck relies on);
# stack and vendor = a squashfs built with -comp xz (compression id 4 at offset 20) whose mkfs_time (offset 8, LE32) is
# after 2026-01-01 (1767225600): our images carry the build or commit time (build-stack.sh -mkfs-time, install66.sh
# builds vendor now); the stock images are older and may be squashfs too.
backup_is_ours() {
  _hex=$(dd if="$2" bs=1 count=22 2>/dev/null | od -An -tx1 | tr -d ' \n')
  case "$1" in
    kernel)
      case "$_hex" in 27051956*) ;; *) return 1 ;; esac
      case "$(dd if="$2" bs=1 skip=32 count=8 2>/dev/null | tr -d '\000')" in Linux-6*) return 0 ;; esac
      return 1 ;;
    initrd) case "$_hex" in fd377a585a00*) return 0 ;; esac; return 1 ;;
    stack|vendor)
      [ ${#_hex} -eq 44 ] || return 1
      case "$_hex" in 68737173*) ;; *) return 1 ;; esac
      [ "${_hex#????????????????????????????????????????}" = 0400 ] || return 1    # compression id at offset 20: xz
      _t=${_hex#????????????????}; _t=${_t%????????????????????}                     # bytes 8-11, little-endian
      _b0=${_t%??????}; _b1=${_t#??}; _b1=${_b1%????}; _b2=${_t#????}; _b2=${_b2%??}; _b3=${_t#??????}
      [ "$((0x$_b3$_b2$_b1$_b0))" -ge 1767225600 ] ;;
    *) return 1 ;;
  esac
}

# card_boot_file DIR: a boot or install file of the card mounted at DIR, if any
card_boot_file() {
  for f in wifitest uImage uimage root.sqsh4 usr.sqsh4 usr.jffs2 tc100test; do
    if [ -e "$1/$f" ]; then
      echo "$f"
      return 0
    fi
  done
  return 1
}

# check_card DIR: prints the refusal (JSON) and returns 1 when the card mounted at DIR must not be formatted
check_card() {
  if _bf="$(card_stock_backup "$1")"; then
    printf '{"ok":false,"error":"MicroSD card holds the backup of the original firmware (%s): formatting is refused, it is the only way back to the stock firmware. Copy it to a computer and remove it first."}\n' "$_bf"
    return 1
  fi
  if _bf="$(card_boot_file "$1")"; then
    printf '{"ok":false,"error":"MicroSD card contains boot or firmware files (%s): formatting is refused to prevent data loss."}\n' "$_bf"
    return 1
  fi
  return 0
}

format_card() {
  if card_runs_firmware; then
    printf '{"ok":false,"error":"The camera is currently running from this SD card: formatting is refused."}\n'
    return 1
  fi

  DEV=$(find_card_dev)
  if [ -z "$DEV" ]; then
    printf '{"ok":false,"error":"No microSD card block device detected."}\n'
    return 1
  fi

  # Check for boot/stock files before touching anything: where the card is mounted, else on a read-only check mount
  if card_mounted; then
    check_card "$MNT_SD" || return 1
  else
    tmp_mount "$DEV"; _tm=$?
    case $_tm in
      0)
        # INT / TERM / HUP (the web server gives up) still unmount it
        trap 'exit 1' INT TERM HUP
        check_card "$TMP_MNT" || return 1
        tmp_cleanup
        trap - INT TERM HUP ;;
      1) ;;	# no file system the camera can read: nothing on it is a backup
      *)
        printf '{"ok":false,"error":"The microSD card is not mounted and could not be checked (no temporary directory): formatting is refused."}\n'
        return 1 ;;
    esac
  fi

  # Check if mkfs tool is available
  MKFS_BIN=""
  for cmd in mkfs.fat mkdosfs /mnt/ext/bin/mkfs.fat /mnt/ext/bin/mkdosfs; do
    if command -v "$cmd" >/dev/null 2>&1; then
      MKFS_BIN="$cmd"
      break
    elif [ -x "$cmd" ]; then
      MKFS_BIN="$cmd"
      break
    fi
  done

  if [ -z "$MKFS_BIN" ]; then
    printf '{"ok":false,"error":"Formatting utility (mkfs.fat) is not installed in user space."}\n'
    return 1
  fi

  # Pause recording and unmount
  [ -x "$REC_STORAGE" ] && "$REC_STORAGE" eject >/dev/null 2>&1
  sleep 1
  $UMOUNT "$MNT_SD" 2>/dev/null || true
  sleep 1

  # Format with 32 KB clusters (-s 64 for 512B sectors) and label
  _out=$("$MKFS_BIN" -F 32 -s 64 -n "TC100_SD" "$DEV" 2>&1)
  _rc=$?

  # Remount
  if [ -x "$REC_STORAGE" ]; then
    "$REC_STORAGE" mount >/dev/null 2>&1 || "$REC_STORAGE" resume >/dev/null 2>&1
  else
    $MOUNT -t vfat -o noatime,nodiratime,utf8 "$DEV" "$MNT_SD" 2>/dev/null || true
  fi

  # Recreate DCIM directory
  [ -d "$MNT_SD" ] && mkdir -p "$MNT_SD/DCIM" 2>/dev/null || true

  if [ $_rc -eq 0 ]; then
    printf '{"ok":true,"message":"MicroSD card successfully formatted as FAT32."}\n'
    return 0
  else
    printf '{"ok":false,"error":"Formatting failed (code %d): %s"}\n' "$_rc" "$_out"
    return 1
  fi
}

case "$1" in
  format|'')
    format_card
    ;;
  *)
    echo "Usage: $0 format" >&2
    exit 1
    ;;
esac
