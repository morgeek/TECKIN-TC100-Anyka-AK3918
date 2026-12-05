#!/bin/sh
# f6-e2e.sh: end-to-end check of the flash layout F6 migration (docs/linux-port/test-queue.md FLASH-F6) with real squashfs
# images, real loop devices and the busybox applets the camera uses. Needs a privileged container:
#   docker run --rm --privileged -v "$PWD:/src:ro" debian:bookworm sh -c \
#     "apt-get update -qq && apt-get install -y -qq busybox-static squashfs-tools util-linux >/dev/null; sh /src/tests/docker/f6-e2e.sh"
# Prints "E2E ALL OK" or the first "E2E FAIL" line.
# The flash area 0x43b000-0x7ee000 (stack + vendor in both tables) is one file; each partition is a loop device on it
# with the offset and size of its table, and $W/mtdblockN links to that device, as /dev/mtdblockN on the camera.
# Steps: old layout; web update to F6 by the old update66.sh (old image read in place); vendor_move; N+1 stack over the
# old place; a half-written move then a retry.
set -u
BB=busybox
W=/tmp/e2e; rm -rf $W; mkdir -p $W/v $W/mnt
OLD_STACK=$((0x2b3000)); NEW_STACK=$((0x393000)); OLD_VENDOR=$((0x100000)); NEW_VENDOR=$((0x20000))
AREA=$((0x3b3000))
fail() { echo "E2E FAIL: $*"; cleanup; exit 1; }
# a container sees only the /dev/loopN nodes present when it started: make the missing ones
for i in $(seq 0 63); do [ -e /dev/loop$i ] || mknod /dev/loop$i b 7 $i 2>/dev/null; done
# unmount $W/mnt and detach the loop device vendor-mount set up for it (the old place), so that runs do not leak loops
umnt() {
	l=$(awk -v d="$W/mnt" '$2 == d { print $1 }' /proc/mounts)
	umount $W/mnt 2>/dev/null
	case " $LOOPS " in *" $l "*) ;; *) case "$l" in /dev/loop*) losetup -d "$l" 2>/dev/null ;; esac ;; esac
}
cleanup() { grep -q " $W/mnt " /proc/mounts && umnt; for l in $LOOPS; do losetup -d $l 2>/dev/null; done; LOOPS=; }
LOOPS=
ok() { echo "E2E ok: $*"; }

# the camera's sensor tuning, a vendor image as install66.sh makes it, and a stack image (random, incompressible)
head -c 69548 /dev/urandom > $W/v/isp.conf
mksquashfs $W/v $W/vendor.sqfs -comp xz -b 256K -noappend -all-root -quiet >/dev/null || fail mksquashfs
mkdir -p $W/s; head -c 1500000 /dev/urandom > $W/s/blob
mksquashfs $W/s $W/stack-small.sqfs -comp xz -noappend -all-root -quiet >/dev/null
head -c 3600000 /dev/urandom > $W/s/blob
mksquashfs $W/s $W/stack-big.sqfs -comp xz -noappend -all-root -quiet >/dev/null
ISP=$(md5sum < $W/v/isp.conf | cut -d' ' -f1)
echo "vendor.sqfs $(wc -c < $W/vendor.sqfs) bytes, stack small $(wc -c < $W/stack-small.sqfs), big $(wc -c < $W/stack-big.sqfs)"

dd if=/dev/zero bs=4096 count=$((AREA / 4096)) 2>/dev/null | tr '\000' '\377' > $W/area.img
put() { dd if="$2" of=$W/area.img bs=4096 seek=$(($1 / 4096)) conv=notrunc 2>/dev/null; }

LOOPS=
table() {	# $1 = old | new: (re)make the partitions of that table
	for l in $LOOPS; do losetup -d $l 2>/dev/null; done; LOOPS=
	rm -rf $W/sys; rm -f $W/mtdblock*
	if [ "$1" = old ]; then ss=$OLD_STACK; vs=$OLD_VENDOR; else ss=$NEW_STACK; vs=$NEW_VENDOR; fi
	ls_=$(losetup -f --show -o 0 --sizelimit $ss $W/area.img) || fail "losetup stack"
	lv=$(losetup -f --show -o $ss --sizelimit $vs $W/area.img) || fail "losetup vendor"
	LOOPS="$ls_ $lv"
	for p in 5:stack:$ss:$ls_ 6:vendor:$vs:$lv; do
		IFS=: read n name size dev <<EOF
$p
EOF
		mkdir -p $W/sys/mtd$n $W/sys/mtd${n}ro
		echo $name > $W/sys/mtd$n/name; echo $size > $W/sys/mtd$n/size
		echo $name > $W/sys/mtd${n}ro/name; echo $size > $W/sys/mtd${n}ro/size
		ln -s $dev $W/mtdblock$n
	done
}
vmount() {	# runs the real vendor-mount with busybox; prints what it mounted, checks isp.conf
	grep -q " $W/mnt " /proc/mounts && umnt
	for l in $(losetup -a | awk -F: '/area.img/ { next } { print $1 }'); do :; done
	r=$(VENDOR_MOUNT_SYS=$W/sys VENDOR_MOUNT_DEV=$W/mtdblock VENDOR_MOUNT_MOUNTS=/proc/mounts $BB sh /src/v3/linux66-sd/vendor-mount $W/mnt)
	rc=$?
	got=; [ -f $W/mnt/isp.conf ] && got=$(md5sum < $W/mnt/isp.conf | cut -d' ' -f1)
	echo "$rc $r $got"
}

# update66.sh f6 + write_part + vendor_move blocks, with a flashw stand-in that writes the file to the partition's loop
S=/src/v3/install/update66.sh
{
	echo 'say() { echo "say: $*"; }'; echo 'LOG=; BK='; echo "R=$W"
	grep '^part_size() {' $S
	sed -n '/^# BEGIN f6/,/^# END f6/p' $S
	sed -n '/^# BEGIN write_part/,/^# END write_part/p' $S
	sed -n '/^# BEGIN vendor_move/,/^# END vendor_move/p' $S
	echo 'case $1 in moved) vendor_moved; echo "rc=$?" ;; move) vendor_move; echo "rc=$?" ;; esac'
} | sed "s#/sys/class/mtd#$W/sys#g" > $W/move.sh
cat > $W/flashw <<EOF
#!/bin/sh
m=\$2; shift 2; [ "\$1" = -b ] && shift 2; p=\$1; f=\$2
case " \$FLASHW_ALLOW " in *" \$p "*) ;; *) exit 2 ;; esac
[ "\$(md5sum < "\$f" | cut -d' ' -f1)" = "\$m" ] || exit 3
n=\$(grep -l "^\$p\$" $W/sys/mtd[0-9]/name | head -n 1); n=\${n%/name}; n=\${n##*/mtd}
dd if="\$f" of=$W/mtdblock\$n bs=4096 conv=notrunc 2>/dev/null && sync
EOF
move() { UPDATE66_MTDBLOCK=$W/mtdblock FLASHW=$W/flashw FWLOG=$W/fw.log RETRY_SLEEP=0 SIMFAIL=$W/nosim $BB sh $W/move.sh "$1"; }

echo "== 1. old layout (3.2.x installed): vendor image at 0x6ee000"
put 0 $W/stack-small.sqfs; put $OLD_STACK $W/vendor.sqfs
table old
set -- $(vmount); [ "$1 $2 $3" = "0 vendor $ISP" ] || fail "old layout: $*"; ok "old layout mounts the vendor partition, isp.conf md5 ok"

echo "== 2. web update to F6 by the old update66.sh (stack, kernel, initrd): new table, vendor partition empty"
put 0 $W/stack-small.sqfs
table new
set -- $(vmount); [ "$1 $2 $3" = "0 legacy $ISP" ] || fail "F6 not moved: $*"; ok "F6 before the move: old place mounted read-only, isp.conf md5 ok"
umnt
r=$(move moved); [ "$r" = rc=1 ] || fail "not moved yet expected, got $r"

echo "== 3. the next web update (F6 update66.sh): vendor_move"
r=$(move move); echo "$r" | tail -n 1 | grep -q 'rc=0' || fail "vendor_move: $r"
r=$(move moved); [ "$r" = rc=0 ] || fail "moved expected, got $r"
set -- $(vmount); [ "$1 $2 $3" = "0 vendor $ISP" ] || fail "after the move: $*"; ok "moved: vendor partition mounted, isp.conf md5 ok"
umnt

echo "== 4. N+1: a stack image larger than 0x2b3000 overwrites the old place"
[ "$(wc -c < $W/stack-big.sqfs)" -gt $OLD_STACK ] || fail "big stack not big enough"
dd if=$W/stack-big.sqfs of=$W/mtdblock5 bs=4096 conv=notrunc 2>/dev/null; sync
set -- $(vmount); [ "$1 $2 $3" = "0 vendor $ISP" ] || fail "after N+1: $*"; ok "after N+1 the vendor partition still mounts, isp.conf md5 ok"
umnt
r=$(move moved); [ "$r" = rc=0 ] || fail "moved after N+1 expected, got $r"
mkdir -p $W/st; mount -t squashfs -o ro $W/mtdblock5 $W/st && cmp -s $W/st/blob $W/s/blob && ok "the big stack image mounts whole" && umount $W/st

echo "== 5. half-written move (power cut after the first block), then a retry"
put 0 $W/stack-small.sqfs
dd if=/dev/zero bs=4096 count=$((AREA / 4096)) 2>/dev/null | tr '\000' '\377' > $W/area.img
put 0 $W/stack-small.sqfs; put $OLD_STACK $W/vendor.sqfs
table new
dd if=$W/vendor.sqfs of=$W/mtdblock6 bs=4096 count=1 conv=notrunc 2>/dev/null; sync
r=$(move moved); [ "$r" = rc=1 ] || fail "a half copy counted as moved: $r"
set -- $(vmount); [ "$1 $2 $3" = "0 legacy $ISP" ] || fail "half copy: $*"; ok "half copy: not counted as moved, the old place is mounted"
umnt
r=$(move move); echo "$r" | tail -n 1 | grep -q 'rc=0' || fail "retry: $r"
set -- $(vmount); [ "$1 $2 $3" = "0 vendor $ISP" ] || fail "after retry: $*"; ok "retry moves it"
umnt

echo "== 6. od forms on this busybox"
printf 'hsqs\000\000\000\000\350\003\000\000' > $W/h
$BB od -d $W/h | head -n 1
cleanup
echo "E2E ALL OK"
