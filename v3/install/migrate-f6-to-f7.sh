#!/bin/sh
# migrate-f6-to-f7.sh --check DIR
# Pre-flight validator for migrating a TC100 camera from F6 to F7 A/B layout
# (docs/linux-port/plan-f7-partitions.md).
#
# Works identically with OR without an SD card (reads /proc/mtd and /dev/mtd*ro only).
# Strictly read-only in --check mode: verifies the running F6 layout, the F7 package
# images (c66.img DTB, c66rd.gz size/xz, stack.sqfs size/hsqs), the camera's vendor
# squashfs size (<= 28 KiB), and the newest valid TC1CFG settings slot (<= 64 KiB).
#
# Test hooks: M_SYS (default /sys/class/mtd), M_DEV (default /dev).

set -u
SYS="${M_SYS:-/sys/class/mtd}"
DEV="${M_DEV:-/dev}"

F6_STACK_SZ=3747840   # 0x393000
F6_VENDOR_SZ=131072   # 0x020000
F6_CFG_SZ=36864       # 0x009000
F7_STACK_SZ=1896448   # 0x1cf000 (1,852 KiB per slot)
F7_VENDOR_SZ=28672    # 0x007000 (28 KiB)
F7_CFG_SZ=65536       # 0x010000 (64 KiB per slot)
KERNEL_LOAD_MAX=1892352  # 0x1ce000 (U-Boot flashload cap)
INITRD_SZ=2012654

mtd_of() {
	for _d in "$SYS"/mtd[0-9]*; do
		case "$_d" in *ro) continue ;; esac
		[ -r "$_d/name" ] || continue
		[ "$(cat "$_d/name" 2>/dev/null)" = "$1" ] && { echo "${_d##*/}"; return 0; }
	done
	return 1
}

part_sz() {
	_m=$(mtd_of "$1") || return 1
	cat "$SYS/$_m/size" 2>/dev/null
}

fail() { echo "FAIL  $*"; exit 1; }
pass() { echo "PASS  $*"; }

# Read little-endian uint64 bytes_used at offset 40 of a squashfs image
sqfs_bytes_used() {
	dd if="$1" bs=1 skip=40 count=8 2>/dev/null | od -An -tu1 | awk '
		BEGIN { v=0; m=1 }
		{ for (i=1; i<=NF; i++) { v += $i * m; m *= 256 } }
		END { print v }
	'
}

# Print "<seq> <len>" for a TC1CFG slot if header looks valid
cfg_hdr() {
	_h=$(dd if="$1" bs=1 count=64 2>/dev/null | head -n 1)
	case "$_h" in
		TC1CFG\ *) set -- $_h; echo "$2 $3"; return 0 ;;
		*) return 1 ;;
	esac
}

cmd="${1:-}"
D="${2:-}"
[ "$cmd" = "--check" ] && [ -n "$D" ] && [ -d "$D" ] || {
	echo "usage: migrate-f6-to-f7.sh --check <f7-package-dir>" >&2
	exit 2
}

# 1. Running flash layout must be F6 (never touch an already-F7 or unknown layout)
ms=$(mtd_of stack) || fail "no F6 'stack' partition in $SYS"
mv=$(mtd_of vendor) || fail "no 'vendor' partition in $SYS"
ma=$(mtd_of cfga) || fail "no 'cfga' partition in $SYS"
mb=$(mtd_of cfgb) || fail "no 'cfgb' partition in $SYS"
[ "$(part_sz stack)" = "$F6_STACK_SZ" ] || fail "stack size $(part_sz stack) != F6 $F6_STACK_SZ"
[ "$(part_sz vendor)" = "$F6_VENDOR_SZ" ] || fail "vendor size $(part_sz vendor) != F6 $F6_VENDOR_SZ"
[ "$(part_sz cfga)" = "$F6_CFG_SZ" ] || fail "cfga size $(part_sz cfga) != F6 $F6_CFG_SZ"
[ "$(part_sz cfgb)" = "$F6_CFG_SZ" ] || fail "cfgb size $(part_sz cfgb) != F6 $F6_CFG_SZ"
pass "running layout is F6 (stack=$ms vendor=$mv cfga=$ma cfgb=$mb)"

# 2. Check package files exist and fit F7
for f in c66.img c66rd.gz stack.sqfs; do
	[ -f "$D/$f" ] || fail "missing $D/$f"
done

ks=$(wc -c < "$D/c66.img")
[ "$ks" -le "$KERNEL_LOAD_MAX" ] || fail "c66.img $ks B > U-Boot flashload cap $KERNEL_LOAD_MAX B"
for pat in partition@43b000 partition@60a000 partition@7d9000 partition@7e0000 partition@7f0000 stack_a stack_b; do
	grep -qa "$pat" "$D/c66.img" || fail "c66.img DTB missing $pat"
done
for old in partition@7ce000 partition@7ee000 partition@7f7000; do
	grep -qa "$old" "$D/c66.img" && fail "c66.img DTB still contains F6 $old"
done
pass "c66.img verified F7 ($ks B <= $KERNEL_LOAD_MAX B)"

rs=$(wc -c < "$D/c66rd.gz")
[ "$rs" -eq "$INITRD_SZ" ] || fail "c66rd.gz $rs B != INITRD_SZ $INITRD_SZ"
dd if="$D/c66rd.gz" bs=1 count=6 2>/dev/null | od -An -tx1 | tr -s ' ' | grep -q 'fd 37 7a 58 5a 00' ||
	fail "c66rd.gz is not an xz image"
pass "c66rd.gz verified ($rs B, xz)"

ss=$(wc -c < "$D/stack.sqfs")
[ "$ss" -le "$F7_STACK_SZ" ] || fail "stack.sqfs $ss B > F7 slot $F7_STACK_SZ B"
[ "$(dd if="$D/stack.sqfs" bs=1 count=4 2>/dev/null)" = "hsqs" ] || fail "stack.sqfs is not squashfs"
pass "stack.sqfs fits F7 A/B slot ($ss / $F7_STACK_SZ B, free $((F7_STACK_SZ - ss)) B)"

# 3. Check live vendor fits F7 28 KiB (valid squashfs OR empty/non-hsqs)
vmagic=$(dd if="$DEV/${mv}ro" bs=1 count=4 2>/dev/null)
if [ "$vmagic" = "hsqs" ]; then
	vused=$(sqfs_bytes_used "$DEV/${mv}ro")
	[ -n "$vused" ] && [ "$vused" -le "$F7_VENDOR_SZ" ] ||
		fail "vendor squashfs ($vused B) exceeds F7 limit ($F7_VENDOR_SZ B)"
	pass "vendor squashfs fits F7 ($vused / $F7_VENDOR_SZ B)"
else
	pass "vendor partition has no squashfs header (non-hsqs; will fit F7)"
fi

# 4. Check live cfga/cfgb TC1CFG headers fit F7 64 KiB
cfg_ok=0
for slot in "$ma:cfga" "$mb:cfgb"; do
	m="${slot%%:*}"; n="${slot#*:}"
	if info=$(cfg_hdr "$DEV/${m}ro"); then
		set -- $info
		[ "$2" -le "$F7_CFG_SZ" ] || fail "$n payload $2 B > F7 $F7_CFG_SZ B"
		pass "$n TC1CFG valid (seq=$1 len=$2 B / $F7_CFG_SZ B)"
		cfg_ok=1
	fi
done
[ "$cfg_ok" = 1 ] || fail "neither cfga nor cfgb has a valid TC1CFG header"

echo "RESULT: READY FOR F7 (no SD card required)"
