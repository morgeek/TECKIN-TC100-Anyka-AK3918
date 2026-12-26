#!/bin/sh
# update66.sh check DIR | apply DIR   update the 3.0 firmware in the flash from an update package.
#
# Package (tc100-<version>-update.tar, made by v3/build-release.sh): VERSION, stack.sqfs, c66.img, c66rd.gz, MD5SUMS
# and SHA256SUMS; the owner adds SHA256SUMS.sig (Ed25519, scripts/sign_update.py; docs/linux-port/upgrade-3.2/sign.md).
# "check" verifies it: the signature (policy UPDATE_REQUIRE_SIG of /mnt/config/boot.conf), then SHA256SUMS, then md5, sizes,
# partitions. The result of the signature check is the line of /tmp/update66.sig ("signed ID", "unsigned WHY", "refused WHY").
# "apply" runs from a copy in RAM (the user space it replaces
# is the squashfs being rewritten): it stops the services, writes stack, kernel and initrd with flashw (md5 checked
# before and after each write), and restarts. The settings (cfga/cfgb) and the vendor libraries (vendor) are kept.
# If something goes wrong half way, the flash system may not start: an SD card with the 3.0 package
# (tc100test/c66.img) starts the camera, and Settings -> Install to flash writes everything again.
# Status: /tmp/update66.status (one line) and, with a card, tc100-3/update66.log (tc100-3/backup/update66.log on an
# install card, see icard_mount).
ST=/tmp/update66.status
part_size() { for d in /sys/class/mtd/mtd[0-9]*; do case $d in *ro) continue;; esac; [ "$(cat $d/name)" = "$1" ] && { cat $d/size; return 0; }; done; return 1; }
# BEGIN f6 (tests extract this block)
mtd_of() { for d in /sys/class/mtd/mtd[0-9]*; do case $d in *ro) continue;; esac; [ "$(cat $d/name)" = "$1" ] && { echo "${d##*/mtd}"; return 0; }; done; return 1; }
# F7 A/B support: when stack_a and stack_b exist, write the inactive slot; on F6 cameras return "stack" unchanged.
target_stack() {
	if mtd_of stack_a >/dev/null 2>&1 && mtd_of stack_b >/dev/null 2>&1; then
		_cur=$(cat /tmp/ab-slot 2>/dev/null)
		case "$_cur" in b|stack_b) echo stack_a ;; *) echo stack_b ;; esac
	else
		echo stack
	fi
}
# Flash layout F6 (docs/linux-port/a-faire-implementeur.md): stack 0x2b3000 -> 0x393000 bytes, vendor 1 MiB at 0x6ee000
# -> 128 KiB at 0x7ce000. The update to F6 is run by the previous update66.sh, which does not move the vendor image: on
# a camera of the F6 layout it may still be at its old place, offset 0x2b3000 of the grown stack partition, read from
# there by v3/linux66-sd/vendor-mount until vendor_move below copies it to the vendor partition (first web update run
# from F6, before anything else is written). UPDATE66_MTDBLOCK is a test hook.
OLD_STACK=2830336; NEW_STACK=3747840
MTDBLK=${UPDATE66_MTDBLOCK:-/dev/mtdblock}
f6_layout() { [ "$(part_size stack)" = $NEW_STACK ]; }
# sq_u32 DEV BLOCK OFFSET: the little-endian word at OFFSET of the squashfs superblock at BLOCK (mkfs_time 8, bytes_used
# 40, its high word 44). od -d (two 16-bit decimal words): the form busybox od accepts with and without CONFIG_DESKTOP.
sq_u32() { dd if="$1" bs=4096 skip="$2" count=1 2>/dev/null | dd bs=1 skip="$3" count=4 2>/dev/null | od -d | awk 'NR == 1 && NF == 3 { print $2 + $3 * 65536 }'; }
# legacy_blocks: the 4 KiB blocks of the vendor squashfs at the old place (bytes_used), or fails
legacy_blocks() {
	s=$(mtd_of stack) || return 1
	[ "$(dd if=$MTDBLK$s bs=4096 skip=$((OLD_STACK / 4096)) count=1 2>/dev/null | head -c 4)" = hsqs ] || return 1
	u=$(sq_u32 $MTDBLK$s $((OLD_STACK / 4096)) 40); h=$(sq_u32 $MTDBLK$s $((OLD_STACK / 4096)) 44)
	case "$u" in ''|*[!0-9]*) return 1 ;; esac
	[ "$h" = 0 ] && [ "$u" -gt 0 ] && [ "$u" -le 1048576 ] || return 1
	echo $(( (u + 4095) / 4096 ))
}
# vendor_moved: the vendor partition holds the image. When the old place still has one: a newer image in the partition
# (mkfs_time: an SD install on F6) counts; an older one (stale, left by an SD downgrade) does not; the same time is a
# copy, which must be the same bytes (md5), so that a half-written copy does not count as moved
vendor_moved() {
	v=$(mtd_of vendor) || return 1
	[ "$(dd if=$MTDBLK$v bs=4096 count=1 2>/dev/null | head -c 4)" = hsqs ] || return 1
	n=$(legacy_blocks) || return 0
	s=$(mtd_of stack)
	vt=$(sq_u32 $MTDBLK$v 0 8); lt=$(sq_u32 $MTDBLK$s $((OLD_STACK / 4096)) 8)
	# different times: the newer image wins, but only when both come from a set clock (after 2025-01-01, as
	# vendor-mount); an image made before the clock was set (1970) leaves the vendor partition as it is (DEV audit 01/12)
	case "$vt$lt" in ''|*[!0-9]*) ;; *)
		if [ "$vt" -ne "$lt" ]; then
			[ "$vt" -lt 1735689600 ] || [ "$lt" -lt 1735689600 ] && return 0
			[ "$vt" -gt "$lt" ] && return 0
			return 1
		fi ;;
	esac
	[ "$(dd if=$MTDBLK$v bs=4096 count=$n 2>/dev/null | md5sum | cut -d' ' -f1)" = 	  "$(dd if=$MTDBLK$s bs=4096 skip=$((OLD_STACK / 4096)) count=$n 2>/dev/null | md5sum | cut -d' ' -f1)" ]
}
# END f6
# kernel_load_max, kernel_img_check, initrd_img_check: shared with the SD install (install66.sh), so that both refuse the
# same bad images before anything is erased
. "${UPDATE66_LIB:-/mnt/v3/install}/imgcheck.sh"
say() { echo "$*" > $ST; echo "update66: $*" > /dev/console; [ -n "$LOG" ] && echo "$(date '+%Y-%m-%d %H:%M:%S') $*" >> "$LOG"; }
# the md5 published in the package for a file (B3: flashw compares the file with THIS sum, not with itself)
sum_of() { awk -v f="$2" '$2 == f || $2 == "*" f { print $1; exit }' "$1/MD5SUMS" | grep -E '^[0-9a-fA-F]{32}$'; }
# signature check (test hooks: the UPDATE66_* variables). Keys: the public keys of the running image, then the owner's own folder.
SIGCHECK=${UPDATE66_SIGCHECK:-/mnt/bin/tc100-sigcheck}
KEYDIRS=${UPDATE66_KEYDIRS:-/mnt/v3/install/update-keys /mnt/config/update-keys}
SIGST=${UPDATE66_SIGST:-/tmp/update66.sig}
SHA256SUM=${UPDATE66_SHA256SUM:-sha256sum}
BOOTCONF=${UPDATE66_BOOTCONF:-/mnt/config/boot.conf}
# CARD: the root of the card that receives the backups of the flash (flashw -b into $CARD/tc100-3/backup); empty = none
CARD=; LOG=; grep -q ' /mnt/sd vfat ' /proc/mounts && mkdir -p /mnt/sd/tc100-3 2>/dev/null && CARD=/mnt/sd && LOG=$CARD/tc100-3/update66.log

# BEGIN installcard (tests extract this block)
# UPDATE-INSTALLCARD (tester, 2026-12-08): in flash mode a boot / install card (wifitest/ or the vendor boot files at its
# root: the list of scripts/rec-storage.sh) is not mounted at /mnt/sd (flashmode-prep.sh, rec-storage.sh: never video
# storage), so the user who kept it in the camera was asked to update without a backup. The update mounts such a card on
# a folder of its own (never /mnt/sd: the recorder and the pages never see it), read-only first and read-write only once
# a boot file is found on it, for the backups of the flash only (tc100-3/backup, the log of the run in it too), and
# unmounts it on every exit of the run. Nothing else on the card is written, nothing is formatted or checked. Any failure
# = no card: the existing "install without a backup" confirmation. A card without boot files that is not mounted at
# /mnt/sd (ejected by the user) and a card mounted anywhere already are left alone. UPDATE66_ICARD_* are test hooks.
ICARD_MNT=${UPDATE66_ICARD_MNT:-/tmp/update66.card}
ICARD_DEVS=${UPDATE66_ICARD_DEVS:-/dev/mmcblk0p1 /dev/mmcblk0}
ICARD_FILES="wifitest uImage uimage root.sqsh4 usr.sqsh4 usr.jffs2"
ICARD=
icard_mounted() { grep -qF " $ICARD_MNT vfat " /proc/mounts; }
icard_bootfile() { for f in $ICARD_FILES; do [ -e "$ICARD_MNT/$f" ] && return 0; done; return 1; }
# icard_umount: 0 = the folder is not a mount any more (removed), 1 = it could not be unmounted (left read-only)
icard_umount() {
	if icard_mounted; then
		sync
		umount "$ICARD_MNT" 2>/dev/null || { mount -o remount,ro "$ICARD_MNT" 2>/dev/null; sleep 1; umount "$ICARD_MNT" 2>/dev/null; }
		icard_mounted && { mount -o remount,ro "$ICARD_MNT" 2>/dev/null; return 1; }
	fi
	rmdir "$ICARD_MNT" 2>/dev/null
	return 0
}
# one prober / mounter at a time (update.cgi upload and install, apply): an atomic mkdir with the holder's pid; a lock
# whose holder is dead (or that has no pid after 2 s) is taken over; 1 = not obtained within 15 s
ICARD_LOCK=$ICARD_MNT.lock
icard_lock() {
	n=0
	while ! mkdir "$ICARD_LOCK" 2>/dev/null; do
		p=$(cat "$ICARD_LOCK/pid" 2>/dev/null)
		if { [ -n "$p" ] && ! kill -0 "$p" 2>/dev/null; } || { [ -z "$p" ] && [ $n -ge 2 ]; }; then
			rm -rf "$ICARD_LOCK"; continue
		fi
		n=$((n + 1)); [ $n -ge 15 ] && return 1
		sleep 1
	done
	echo $$ > "$ICARD_LOCK/pid"
}
icard_unlock() { [ "$(cat "$ICARD_LOCK/pid" 2>/dev/null)" = "$$" ] && rm -rf "$ICARD_LOCK"; return 0; }
# room for the backups (each whole partition, ~7 MB, margin 1 MiB). Nothing on the install card is ever pruned: its
# tc100-3/backup may hold the per-partition backups of the SD install (install66.sh), the stock firmware when there is
# no verified flash-stock.bin. UPDATE66_SD_FREE_KB is a test hook.
icard_room() {
	need=1024; for p in stack kernel initrd vendor; do need=$((need + $(part_size $p) / 1024)); done
	free=${UPDATE66_SD_FREE_KB:-$(df -k "$ICARD_MNT" 2>/dev/null | tail -n 1 | awk '{ print $(NF - 2) }')}
	case "$free" in ''|*[!0-9]*) return 1 ;; esac
	[ "$need" -le "$free" ]
}
# icard_mount ro|rw: 0 = an install card is mounted on ICARD_MNT (rw: read-write, with tc100-3/backup and room for the
# backups), 1 = none (nothing left mounted). Flash mode only, and only when no card is mounted at /mnt/sd and the card
# is mounted nowhere else. Under the lock.
icard_mount() {
	icard_lock || return 1
	icard_mount_locked "$1"; _imr=$?
	icard_unlock
	return $_imr
}
icard_mount_locked() {
	[ -f /tmp/flashmode ] || return 1
	grep -qE ' /mnt/sd (vfat|exfat) ' /proc/mounts && return 1
	# the folder or the card mounted already (a run under way, a probe at the same time): never touched, no card
	icard_mounted && return 1
	for d in $ICARD_DEVS; do
		awk -v d="$d" '$1 == d { f = 1 } END { exit !f }' /proc/mounts && return 1
	done
	# the folder: made here (mode 700); one that exists must be an empty directory of this user (root), not a link
	if [ -L "$ICARD_MNT" ]; then return 1
	elif [ -e "$ICARD_MNT" ]; then
		[ -d "$ICARD_MNT" ] && [ -z "$(ls -A "$ICARD_MNT" 2>/dev/null)" ] &&
		[ "$(ls -ldn "$ICARD_MNT" 2>/dev/null | awk '{ print $3 }')" = "$(id -u)" ] || return 1
	else
		mkdir -m 700 "$ICARD_MNT" 2>/dev/null || return 1
	fi
	for d in $ICARD_DEVS; do
		mount -t vfat -o ro,noatime,nodiratime,shortname=mixed "$d" "$ICARD_MNT" 2>/dev/null && break
	done
	icard_mounted || { rmdir "$ICARD_MNT" 2>/dev/null; return 1; }
	icard_bootfile || { icard_umount; return 1; }
	[ "$1" = rw ] || return 0
	if mount -o remount,rw "$ICARD_MNT" 2>/dev/null && grep -qF " $ICARD_MNT vfat rw" /proc/mounts &&
	   mkdir -p "$ICARD_MNT/tc100-3/backup" 2>/dev/null && icard_room; then
		return 0
	fi
	icard_umount; return 1
}
icard_end() {
	[ -n "$ICARD" ] || return 0
	icard_lock; icard_umount; icard_unlock
	return 0
}
# END installcard
# apply-ram of a run that mounted the install card ("apply" below): the same folder, which must still be mounted read-write
if [ "$1" = apply-ram ] && [ "${UPDATE66_ICARD:-}" = 1 ]; then
	ICARD=1
	grep -qF " $ICARD_MNT vfat rw" /proc/mounts && [ -d "$ICARD_MNT/tc100-3/backup" ] && CARD=$ICARD_MNT && LOG=$CARD/tc100-3/backup/update66.log
fi

# UPDATE_REQUIRE_SIG (boot.conf, single source; the environment wins, for tests): 0 or unset = 0, anything else = 1
require_sig() {
	v=${UPDATE_REQUIRE_SIG:-}
	[ -z "$v" ] && [ -f "$BOOTCONF" ] && v=$(grep -E '^[[:space:]]*UPDATE_REQUIRE_SIG=' "$BOOTCONF" | tail -n 1 | sed -e 's/^[^=]*=//' -e 's/[[:space:]#].*$//' -e "s/[\"']//g")
	case "$v" in ''|0) echo 0 ;; *) echo 1 ;; esac
}
sig_set() { echo "$*" > "$SIGST"; [ -n "$LOG" ] && echo "$(date '+%Y-%m-%d %H:%M:%S') update signature: $*" >> "$LOG"; return 0; }
# verify_sig DIR: 0 = go on, 1 = refuse (the reason on stdout). Reads only. A signature that is present and BAD is always
# refused; unsigned or unknown-key packages are accepted with a warning unless UPDATE_REQUIRE_SIG=1 and a key is installed
# (with no key installed the switch cannot lock the owner out: warning, behaves as 0).
# key_count: the usable public keys, as the verifier itself counts them (a .pub that does not parse is no key); the number
# of .pub files when the verifier cannot run (then a present signature cannot be checked either, see below)
key_count() {
	nk=$("$SIGCHECK" keys $KEYDIRS 2>/dev/null)
	case "$nk" in ''|*[!0-9]*) nk=0; for kd in $KEYDIRS; do for kf in "$kd"/*.pub; do [ -f "$kf" ] && nk=$((nk + 1)); done; done ;; esac
	echo "$nk"
}
verify_sig() {
	verify_sig_core "$1" || return 1
	# no sha256sum applet: the files cannot be checked against SHA256SUMS. Policy 0 falls back to the md5 checks with a warning
	# (it must not block every package); policy 1 with a key installed refuses
	if ! command -v "$SHA256SUM" >/dev/null 2>&1 && [ -f "$1/SHA256SUMS" ]; then
		if [ "$(require_sig)" = 1 ] && [ "$(key_count)" != 0 ]; then
			sig_set "refused sha256sum is not available"; echo "sha256sum is not available: the package cannot be checked (UPDATE_REQUIRE_SIG=1)"; return 1
		fi
		sig_set "unsigned sha256sum is not available on this camera: SHA256SUMS not checked, md5 only"
	fi
	return 0
}
verify_sig_core() {
	d=$1; req=$(require_sig); rm -f "$SIGST"; note=; nk=$(key_count)
	if [ "$req" = 1 ] && [ "$nk" = 0 ]; then req=0; note=" (UPDATE_REQUIRE_SIG=1 but no public key is installed on this camera: treated as 0)"; fi
	if [ ! -f "$d/SHA256SUMS.sig" ]; then
		if [ "$req" = 1 ]; then sig_set "refused the package is not signed and UPDATE_REQUIRE_SIG=1"; echo "the package is not signed and this camera accepts only signed packages (UPDATE_REQUIRE_SIG=1)"; return 1; fi
		sig_set "unsigned no signature (SHA256SUMS.sig) in the package$note"; return 0
	fi
	[ -f "$d/SHA256SUMS" ] || { sig_set "refused the package has a signature but no SHA256SUMS"; echo "the package has a signature but no SHA256SUMS"; return 1; }
	r=$("$SIGCHECK" verify "$d/SHA256SUMS" "$d/SHA256SUMS.sig" $KEYDIRS 2>/dev/null); rc=$?
	case $rc in
	0) sig_set "signed ${r#signed }"; return 0 ;;
	1) sig_set "refused the signature of the package is not valid"; echo "the signature of the package is not valid (changed or damaged after signing): refused"; return 1 ;;
	3) if [ "$req" = 1 ]; then sig_set "refused signed by a key not installed on this camera (${r#unknown })"; echo "the package is signed by key ${r#unknown }, which is not installed on this camera (UPDATE_REQUIRE_SIG=1)"; return 1; fi
	   sig_set "unsigned signed by an unknown key (${r#unknown }), accepted because UPDATE_REQUIRE_SIG=0"; return 0 ;;
	4) sig_set "unsigned no usable public key on this camera$note"; return 0 ;;
	*) if [ "$req" = 1 ]; then sig_set "refused the signature could not be checked"; echo "the signature could not be checked (tc100-sigcheck missing or failing): refused (UPDATE_REQUIRE_SIG=1)"; return 1; fi
	   sig_set "unsigned the signature could not be checked (tc100-sigcheck missing or failing)"; return 0 ;;
	esac
}

# pkg_auth DIR: the read-only authenticity checks of "check" (links, signature, SHA256SUMS); also "update66.sh sigcheck DIR"
# for a test on a camera started from the SD card (no flash mode needed): prints ok or the reason
pkg_auth() {
	D=$1
	for f in VERSION stack.sqfs c66.img c66rd.gz MD5SUMS SHA256SUMS SHA256SUMS.sig; do [ -L "$D/$f" ] && { echo "$f is a link: not a valid firmware update package"; return 1; }; done
	# authenticity first, then the sums it covers, then the md5 of flashw; nothing is written to the flash by any of them
	r=$(verify_sig "$D") || { echo "$r"; return 1; }
	if [ -f "$D/SHA256SUMS" ]; then
		# whole lines as sha256sum writes them, each package file exactly once, MD5SUMS included (it must not be swappable)
		awk 'BEGIN { nf = split("VERSION stack.sqfs c66.img c66rd.gz MD5SUMS", f, " ") } NF == 0 { next }
			{ ok = 0; for (i = 1; i <= 5; i++) if ($0 == $1 "  " f[i] || $0 == $1 " *" f[i]) { ok = 1; n[f[i]]++ }
			  if (!ok || length($1) != 64 || $1 !~ /^[0-9a-fA-F]+$/) bad = 1 }
			END { for (i = 1; i <= 5; i++) if (n[f[i]] != 1) bad = 1; exit bad }' "$D/SHA256SUMS" ||
			{ sig_set "refused SHA256SUMS does not list the files of the package"; echo "SHA256SUMS does not list exactly the files of a valid firmware update package"; return 1; }
		# (without the applet verify_sig has already decided: warning at policy 0, refused at policy 1)
		if command -v "$SHA256SUM" >/dev/null 2>&1; then
		( cd "$D" && "$SHA256SUM" -c SHA256SUMS >/dev/null 2>&1 ) || { sig_set "refused the package is damaged or changed (sha256)"; echo "the package is damaged or changed (sha256)"; return 1; }
		fi
	fi
	echo ok
}

check() {
	D=$1
	[ -f /tmp/flashmode ] || { echo "the camera is not running from its flash (trial mode: copy the new package to the card instead)"; return 1; }
	# the first, hand-made flash layout (2026-10-24) has the vendor libraries inside a 3.7 MiB "stack" and no "vendor"
	# partition: the packaged stack.sqfs has no vendor files, so writing it there would leave the camera without video
	part_size vendor >/dev/null || { echo "this camera has the first flash layout (no vendor partition): a web update would remove its vendor libraries. Copy the new SD package to the card (keep its lib/ folder), start the camera from it, then Settings -> Update & backup -> Install to flash"; return 1; }
	for f in VERSION stack.sqfs c66.img c66rd.gz MD5SUMS; do [ -f "$D/$f" ] || { echo "$f is missing from the package"; return 1; }; done
	# plain files only, and MD5SUMS names only these files: a link (VERSION -> any file, shown by the web page) or an
	# entry such as /dev/zero (md5sum -c would never end) is refused (review 2026-11-12)
	r=$(pkg_auth "$D") || { echo "$r"; return 1; }
	# whole lines as md5sum writes them ("md5  name" or "md5 *name"): awk's own field split would let "x<TAB>VERSION  /dev/zero" by
	awk 'BEGIN { split("VERSION stack.sqfs c66.img c66rd.gz", f, " ") } NF == 0 { next }
		{ ok = 0; for (i = 1; i <= 4; i++) if ($0 == $1 "  " f[i] || $0 == $1 " *" f[i]) ok = 1 }
		!ok || length($1) != 32 { bad = 1 } END { exit bad }' "$D/MD5SUMS" ||
		{ echo "MD5SUMS names other files: not a valid firmware update package"; return 1; }
	( cd "$D" && md5sum -c MD5SUMS >/dev/null 2>&1 ) || { echo "the package is damaged (md5)"; return 1; }
	for f in stack.sqfs c66.img c66rd.gz; do sum_of "$D" $f >/dev/null || { echo "MD5SUMS has no sum for $f"; return 1; }; done
	_tstack=$(target_stack)
	for p in "$_tstack:stack.sqfs" kernel:c66.img initrd:c66rd.gz; do
		s=$(part_size ${p%%:*}) || { echo "no ${p%%:*} partition"; return 1; }
		[ "$(wc -c < "$D/${p#*:}")" -le "$s" ] || { echo "${p#*:} does not fit the ${p%%:*} partition"; return 1; }
	done
	r=$(initrd_img_check "$D/c66rd.gz") || { echo "$r"; return 1; }
	r=$(kernel_img_check "$D/c66.img") || { echo "$r (install it from the SD card instead)"; return 1; }
	[ "$(head -c 4 "$D/stack.sqfs")" = hsqs ] || { echo "stack.sqfs is not a squashfs image"; return 1; }
	if f6_layout; then
		# its kernel's table (the DTB appended to c66.img): an older one looks for the vendor image at 0x6ee000, which the
		# grown stack partition may have overwritten (no sensor tuning = no picture); the SD install rewrites everything
		grep -q -a 'partition@7ce000' "$D/c66.img" || { echo "this package has the flash layout of before F6 (older than this camera's): install it from the SD card instead"; return 1; }
		# a stack image that reaches the old vendor place needs the image moved first: refused now if it cannot be
		if [ "$(wc -c < "$D/stack.sqfs")" -gt $OLD_STACK ] && ! vendor_moved && n=$(legacy_blocks) &&
		   [ $((n * 4096)) -gt "$(part_size vendor)" ]; then
			echo "the sensor tuning image of this camera ($((n * 4)) KiB, made by an install before 3.0.1-rc35) does not fit the new vendor partition: install this package from the SD card (Settings -> Install to flash) instead"; return 1
		fi
	fi
	echo ok
}

case "$1" in
check) check "$2"; exit $? ;;
sigcheck) pkg_auth "$2"; exit $? ;;
# "REQUIRE KEYS": the signature policy (0|1) and the number of usable public keys, read only. update.cgi cmd=fetch (the
# one-click update) refuses unless both are set: a download from the internet is never accepted unsigned
sigpolicy) echo "$(require_sig) $(key_count)"; exit 0 ;;
# cardprobe [rw]: "installcard" (0) when the backups of an update would go to an install card (icard_mount, then
# unmounted again: rw also checks that it mounts read-write and creates tc100-3/backup), else "none" (1). For update.cgi.
cardprobe)
	icard_lock || { echo none; exit 1; }
	trap icard_unlock EXIT
	if icard_mount_locked "${2:-ro}" && icard_umount; then echo installcard; exit 0; fi
	echo none; exit 1 ;;
apply) ;;
apply-ram) ;;
*) echo "usage: update66.sh check|sigcheck|cardprobe [rw]|apply DIR | sigpolicy"; exit 2 ;;
esac
D=$2
if [ "$1" = apply ]; then
	r=$(check "$D") || { say "FAILED: $r"; exit 1; }
	# UPDATE-INSTALLCARD: no card at /mnt/sd: an install card in the slot receives the backups. It stays mounted on its
	# own folder until the end of the run; every exit unmounts it (icard_end: here, then restore_guards in apply-ram).
	if [ -z "$CARD" ] && icard_mount rw; then
		ICARD=1; trap icard_end EXIT
		CARD=$ICARD_MNT; LOG=$CARD/tc100-3/backup/update66.log
		say "the firmware now in the flash is saved to the install card (tc100-3/backup) first; the card is unmounted afterwards"
	fi
	case "$(cat "$SIGST" 2>/dev/null)" in unsigned*) [ -n "$LOG" ] && echo "$(date '+%Y-%m-%d %H:%M:%S') WARNING: installing a package that is not authenticated: $(cat "$SIGST")" >> "$LOG" ;; esac
	# no SD card = no backup of what the flash holds now (flashw -b): only with an explicit confirmation (the web page
	# asks for it, update.cgi then sets UPDATE66_NOBACKUP=1), checked before anything is stopped (review 2026-11-06)
	if [ -z "$LOG" ] && [ "${UPDATE66_NOBACKUP:-0}" != 1 ]; then
		say "FAILED: no SD card for the backup of the flash; confirm the install without a backup (web page) or put a FAT32 card in the camera"
		exit 1
	fi
	# room for the backups on the card (flashw -b writes each whole partition, ~7 MB in all, and refuses without room, but
	# only after the services are stopped): checked now, before anything is stopped. Margin 1 MiB. UPDATE66_SD_FREE_KB
	# is a test hook.
	if [ -n "$LOG" ]; then
		need=1024; for p in stack kernel initrd vendor; do need=$((need + $(part_size $p) / 1024)); done
		free=${UPDATE66_SD_FREE_KB:-$(df -k "$CARD" 2>/dev/null | tail -n 1 | awk '{ print $(NF - 2) }')}
		# the prune below deletes the older backups (all but the newest of each partition) before this run writes its own:
		# what it will free counts as free; the newest of each stay, so the set a failed run may need is never touched.
		# The install card is never pruned (icard_room checked its room without counting its files).
		[ -z "$ICARD" ] && case "$free" in ''|*[!0-9]*) ;; *)
			for p in stack kernel initrd; do
				for f in $(ls -1 "$CARD"/tc100-3/backup/$p-*.bin 2>/dev/null | sort -r | sed 1d); do
					free=$((free + $(wc -c < "$f") / 1024))
				done
			done ;;
		esac
		case "$free" in ''|*[!0-9]*) ;; *)
			[ "$free" -ge "$need" ] || { say "FAILED: the SD card has $((free / 1024)) MiB free, the backup of the flash needs $((need / 1024)) MiB: free some space on the card (tc100-3/backup holds the old backups) and try again"; exit 1; } ;;
		esac
	fi
	# run from RAM: the squashfs under /mnt is about to be rewritten
	R=/tmp/upd66; rm -rf $R; mkdir -p $R
	cp "$0" $R/update66.sh && cp /mnt/v3/linux66-sd/flashw $R/flashw || { say "FAILED: copy to RAM"; exit 1; }
	# the install card stays mounted for apply-ram, which takes over its unmount
	[ -n "$ICARD" ] && { trap - EXIT; export UPDATE66_ICARD=1; }
	exec /bin/sh $R/update66.sh apply-ram "$D"
fi

export PATH=/bin:/sbin:/usr/bin:/usr/sbin
trap icard_end EXIT		# until restore_guards (below) takes over
# the same rule as "apply", again before anything is stopped: no card (the install card unmounted since, a card pulled
# out) and no confirmation = nothing written
if [ -z "$LOG" ] && [ "${UPDATE66_NOBACKUP:-0}" != 1 ]; then
	icard_end
	say "FAILED: the card for the backup of the flash is gone; confirm the install without a backup (web page) or put a FAT32 card in the camera"
	exit 1
fi
say "installing $(cat "$D/VERSION"): stopping the services"
# the same list as install66.sh, and what restarts services (audit 2026-11-04 B4: the housekeeper brought tc100_rtsp
# back from the stack partition being erased, 2026-10-29; net-guard, one of its jobs, may reboot in the middle)
sh /mnt/scripts/housekeeper.sh stop >/dev/null 2>&1
for p in $(ps 2>/dev/null | awk '/web-guard\.sh run/ && !/awk/ { print $1 }'); do kill "$p" 2>/dev/null; done
# halt, not stop, for the services whose stop is a setting (REC_LOCAL=0, mdenabled=0, daynight=3, kept for good: after the
# rc29 update both cameras came back without automatic day / night and the .24 without its recording)
for s in recording motion-detection auto-night-detection; do sh /mnt/controlscripts/$s halt >/dev/null 2>&1; done
for s in rtsp-h26x mqtt-bridge onvif; do sh /mnt/controlscripts/$s stop >/dev/null 2>&1; done
killall tc100_rtsp tc100-onvifd 2>/dev/null
# the scheduled-reboot entry of crond and the reset button (hold 8 s = reboot) would restart the camera in the middle of
# a flash write: both stop with the services (the camera restarts at the end of the run; a failed run puts them back
# (restore_guards, EXIT trap); /tmp/update66.running also refuses a restart from the web page while the run lives)
# [crond-dup] also a crond started as "busybox crond" (process name busybox: pidof and killall crond miss it)
CROND_WAS=$(ps 2>/dev/null | awk '/crond -c \/mnt\/config\/cron/ && !/awk/ { print $1 }')
# the reset button is put back only if it ran (the user can turn it off: no config/autostart entry)
BUTTON_WAS=$(sh /mnt/controlscripts/button-actions status 2>/dev/null)
[ -n "$BUTTON_WAS" ] || BUTTON_WAS=$(ps 2>/dev/null | awk '/button-watch\.sh/ && !/awk/ { print $1 }')
GUARDS_OFF=1
# a failed run (any exit but the final restart) puts them back, best effort: the reset button (rescue Wi-Fi, 8 s restart)
# is then the way out without a power cut
restore_guards() {
	icard_end 2>/dev/null	# the install card, on every exit (the final restart included)
	[ -n "$GUARDS_OFF" ] && [ -z "$UPDATE_DONE" ] || return 0
	[ -n "$CROND_WAS" ] && crond -c /mnt/config/cron/crontabs </dev/null >/dev/null 2>&1
	[ -z "$BUTTON_WAS" ] || sh /mnt/controlscripts/button-actions start >/dev/null 2>&1
}
trap restore_guards EXIT
killall crond 2>/dev/null
for _cp in $CROND_WAS; do kill "$_cp" 2>/dev/null; done
sh /mnt/controlscripts/button-actions stop >/dev/null 2>&1
for p in $(ps 2>/dev/null | awk '/button-watch\.sh/ && !/awk/ { print $1 }'); do kill "$p" 2>/dev/null; done
# R18: the reboot at the end is deliberate: the intent goes to /mnt/config/log before the flush below writes it to the
# flash slots (rc29: the next boot said "unknown (no heartbeat recorded yet)"). KEEP_CARD: the backups below still go
# to the card, which is remounted read-only right before the reboot.
REBOOT_TRACKER_KEEP_CARD=1 sh /mnt/scripts/reboot-tracker.sh intent "web update to $(cat "$D/VERSION")" >/dev/null 2>&1
# B6: the settings of the last 30 s and a zero boot counter to the flash slots (cfga/cfgb, not rewritten here), then the
# settings daemon stops: the lock (cfg-persist save) is taken and kept, so a save under way ends first
sh /mnt/v3/linux66-sd/cfg-persist flush >/dev/null 2>&1
sh /mnt/v3/linux66-sd/boot-guard clear >/dev/null 2>&1
n=0; while ! mkdir /tmp/cfg-persist.lock 2>/dev/null && [ $n -lt 60 ]; do sleep 1; n=$((n + 1)); done
for p in $(ps 2>/dev/null | awk '/cfg-persist daemon/ && !/awk/ { print $1 }'); do kill "$p" 2>/dev/null; done
sleep 2; sync; echo 3 > /proc/sys/vm/drop_caches 2>/dev/null
for p in $(pidof watchdog); do echo -1000 > /proc/$p/oom_score_adj 2>/dev/null; done	# its keeper must outlive a memory shortage
BK=; [ -n "$CARD" ] && BK="-b $CARD/tc100-3/backup"
if [ -n "$BK" ]; then
	# B6: the backups of the previous update stay (with this one: two), older ones go (about 7 MB each)
	# vendor-*.bin (128 KiB, the camera's own sensor tuning) are never pruned, nor anything on the install card (its
	# backups of the SD install may be the only copy of the stock firmware)
	[ -z "$ICARD" ] && for p in stack kernel initrd; do
		ls -1 "$CARD"/tc100-3/backup/$p-*.bin 2>/dev/null | sort -r | sed 1d | while read -r f; do rm -f "$f"; done
	done
else
	say "no SD card: the firmware now in the flash is not saved before writing (confirmed by the user)"
fi
# BEGIN write_part (tests extract this block)
# write_part PARTITION FILE MD5: up to 3 attempts (flashw erases, writes and reads back each time); 0 = written and
# verified, 1 = failed three times. Test switch (audit B1): a file /tmp/update66.simfail holding "PARTITION [N]" makes the
# first N attempts (default all) on that partition fail by passing flashw a wrong md5, which it refuses before touching the flash.
write_part() {
	wp=$1; wf=$2; wm=$3; try=1; wtouched=0; wbk=$BK	# wtouched: flashw got as far as flashcp (exit 0, 5, 6) at least once
	FLASHW=${FLASHW:-/tmp/upd66/flashw}; FWLOG=${FWLOG:-/tmp/upd66/flashw.log}; RETRY_SLEEP=${RETRY_SLEEP:-3}; SIMFAIL=${SIMFAIL:-/tmp/update66.simfail}
	while [ $try -le 3 ]; do
		am=$wm
		if [ -f "$SIMFAIL" ]; then
			set -- $(cat "$SIMFAIL")
			[ "$1" = "$wp" ] && [ "$try" -le "${2:-99}" ] && am=00000000000000000000000000000000
		fi
		[ $try -gt 1 ] && say "retrying $wp (attempt $try of 3)"
		FLASHW_ALLOW="stack stack_a stack_b kernel initrd vendor" sh $FLASHW -m "$am" $wbk $wp "$wf" > $FWLOG 2>&1 && rc=0 || rc=$?
		[ -n "$LOG" ] && { echo "attempt $try on $wp: flashw exit $rc" >> "$LOG"; cat $FWLOG >> "$LOG"; }
		case $rc in 0|5|6) wtouched=1 ;; esac	# 1-4, 7: refused or backup failed before any erase
		# the backup is made once, by the first attempt that got as far as flashcp: a later attempt would "back up" the
		# half-written partition, and the prune above (newest kept) would then keep that copy instead of the good one.
		# An attempt refused or failed before the erase (rc 1-4, 7) made no good backup: it keeps -b.
		[ $wtouched = 1 ] && wbk=
		[ $rc -eq 0 ] && return 0
		try=$((try + 1)); [ $try -le 3 ] && sleep $RETRY_SLEEP
	done
	return 1
}
# END write_part
# BEGIN vendor_move
# vendor_move: F6, the image still at its old place: copy it (RAM, read back whole) to the vendor partition with
# write_part (backup on the card, erase, write, read-back compare). 0 = moved, 2 = nothing at the old place, 3 = too
# large for the vendor partition, 1 = failed. A loop mount of the RAM copy checks that it is a squashfs that mounts.
vendor_move() {
	n=$(legacy_blocks) || return 2
	vs=$(part_size vendor) || return 1
	[ $((n * 4096)) -le "$vs" ] || return 3
	s=$(mtd_of stack) || return 1
	VM=${R:-/tmp/upd66}/vendor-move.sqfs
	dd if=$MTDBLK$s of=$VM bs=4096 skip=$((OLD_STACK / 4096)) count=$n 2>/dev/null
	[ "$(wc -c < $VM)" -eq $((n * 4096)) ] && [ "$(head -c 4 $VM)" = hsqs ] || return 1
	if L=$(losetup -f 2>/dev/null) && losetup -r "$L" $VM 2>/dev/null; then
		mkdir -p $VM.mnt; vok=0
		mount -t squashfs -o ro "$L" $VM.mnt 2>/dev/null && { vok=1; umount $VM.mnt; }
		losetup -d "$L" 2>/dev/null; rmdir $VM.mnt 2>/dev/null
		[ $vok = 1 ] || return 1
	fi
	# a copy of the image itself on the card (the flashw backup of the vendor partition is of an empty one)
	[ -n "$CARD" ] && cp $VM "$CARD"/tc100-3/backup/vendor-image-$(date +%Y%m%d-%H%M%S).sqfs 2>/dev/null
	write_part vendor $VM "$(md5sum < $VM | cut -d' ' -f1)" || return 1
	vendor_moved || return 1
	rm -f $VM
	return 0
}
# END vendor_move
if f6_layout && ! vendor_moved; then
	say "moving the sensor tuning (vendor) to its new place, do not unplug the camera"
	vendor_move && vm=0 || vm=$?
	case $vm in
	0) say "sensor tuning moved to the vendor partition" ;;
	2) say "no sensor tuning image at the old place: nothing to move" ;;
	*)	# the old place is still intact: fine as long as this stack image ends before it, refused otherwise (check
		# already refuses a too large image; this covers a failed write)
		if [ "$(wc -c < "$D/stack.sqfs")" -le $OLD_STACK ]; then
			say "WARNING: the sensor tuning could not be moved (code $vm, see the log): it stays at its old place, which this update does not overwrite"
		else
			: > /tmp/update66.failed
			say "FAILED: the sensor tuning could not be moved (code $vm, see the log) and this update would overwrite its old place: nothing else was written. Restart the camera: it starts the firmware it had"
			exit 1
		fi ;;
	esac
fi
# AU-13: back up all three target partitions (stack, kernel, initrd) with read-back md5 verification BEFORE erasing
# the first one, so a card error while saving kernel or initrd leaves the flash untouched (never mixed versions).
if [ -n "$BK" ]; then
	_bkdir=${BK#-b }
	for bp in stack kernel initrd; do
		say "backing up $bp to $_bkdir"
		sh "${FLASHW:-/tmp/upd66/flashw}" -B "$_bkdir" "$bp" > "${FWLOG:-/tmp/upd66/flashw.log}" 2>&1 && rc=0 || rc=$?
		[ -n "$LOG" ] && { echo "backup $bp: flashw exit $rc" >> "$LOG"; cat "${FWLOG:-/tmp/upd66/flashw.log}" >> "$LOG"; }
		if [ "$rc" -ne 0 ]; then
			: > /tmp/update66.failed
			say "FAILED before writing (backup of $bp failed, flashw exit $rc, see the log): the flash is unchanged. Restart the camera: it starts the firmware it had"
			exit 1
		fi
	done
	BK=
	# the install card is not written any more in this run: flushed and read-only before the first erase, so that a power
	# cut or a kill during the writes leaves its FAT clean (the log of the run stops here; the status line goes on)
	if [ -n "$ICARD" ]; then
		say "backups verified on the install card; it is read-only from now on"
		sync
		mount -o remount,ro "$ICARD_MNT" 2>/dev/null && LOG=
	fi
fi
_tstack=$(target_stack)
for p in "$_tstack:stack.sqfs" kernel:c66.img initrd:c66rd.gz; do
	f=$D/${p#*:}
	# B1: no automatic reboot after a failure. The web pages live in the stack partition, written first: once it is
	# touched they are not usable any more, so the way back is the SD card. /tmp/update66.failed makes update.cgi refuse
	# any other upload / discard / install until a restart (review 2026-11-12: a discard deleted the package, a new
	# install recopied the tools from the rewritten /mnt)
	m=$(sum_of "$D" "${p#*:}") || { : > /tmp/update66.failed; say "FAILED: no md5 for ${p#*:} in MD5SUMS. Do not cut the power. Start the camera from the 3.0 SD card (tc100test/c66.img), then Settings -> Install to flash"; exit 1; }
	say "writing ${p%%:*} ($(wc -c < "$f") bytes), do not unplug the camera"
	write_part ${p%%:*} "$f" "$m" || {
		: > /tmp/update66.failed
		# the first partition refused before any erase (no room for the backup on the card, md5 or size): nothing changed
		[ "${p%%:*}" = stack ] && [ "$wtouched" = 0 ] && {
			say "FAILED before writing (flashw exit $rc: backup on the card, md5 or size, see the log): the flash is unchanged. Restart the camera: it starts the firmware it had"
			exit 1; }
		say "FAILED writing ${p%%:*} after 3 attempts. Do not cut the power. The web page is no longer usable (it lives in the stack partition being rewritten): start the camera from the 3.0 SD card (tc100test/c66.img), then Settings -> Install to flash. The camera services stay stopped until then"
		exit 1; }
done
UPDATE_DONE=1
say "DONE: $(cat "$D/VERSION") written, restarting"
sync; sleep 2
# the card (video storage, the recorder is stopped above) leaves clean: no "not properly unmounted" at the next boot
grep -qE ' /mnt/sd (vfat|exfat) rw' /proc/mounts && mount -o remount,ro /mnt/sd 2>/dev/null
# the install card (UPDATE-INSTALLCARD) is unmounted: as before the update, it is not mounted after it
icard_end
reboot
