#!/bin/sh
# ab-slot.sh: F7 A/B stack slot helper (docs/linux-port/plan-f7-partitions.md).
# Strictly backward-compatible with F6: when stack_a/stack_b are absent from /sys/class/mtd,
# ab_present returns 1 and callers keep using the single "stack" partition unchanged.
#
# State file format (one line): "<slot> <tries_left> <good>"
#   slot:       a | b
#   tries_left: integer >= 0 (pending trial boots left before automatic rollback)
#   good:       1 = confirmed healthy, 0 = pending trial
#
# Test hooks: AB_SYS (default /sys/class/mtd), AB_STATE (default /mnt/config/ab-slot.state),
#             AB_ACTIVE_FILE (default /tmp/ab-slot).

AB_SYS="${AB_SYS:-/sys/class/mtd}"
AB_STATE="${AB_STATE:-/mnt/config/ab-slot.state}"
AB_ACTIVE_FILE="${AB_ACTIVE_FILE:-/tmp/ab-slot}"

ab_mtd() {
	for _d in "$AB_SYS"/mtd[0-9]*; do
		case "$_d" in *ro) continue ;; esac
		[ -r "$_d/name" ] || continue
		[ "$(cat "$_d/name" 2>/dev/null)" = "$1" ] && { echo "${_d##*/}"; return 0; }
	done
	return 1
}

ab_present() {
	ab_mtd stack_a >/dev/null 2>&1 && ab_mtd stack_b >/dev/null 2>&1
}

ab_other() {
	case "$1" in
		a|stack_a) echo b ;;
		b|stack_b) echo a ;;
		*) return 1 ;;
	esac
}

ab_norm_slot() {
	case "$1" in
		a|stack_a) echo a ;;
		b|stack_b) echo b ;;
		*) return 1 ;;
	esac
}

ab_read_state() {
	_f="${1:-$AB_STATE}"
	_s=a; _t=0; _g=1
	if [ -r "$_f" ]; then
		read -r _rs _rt _rg _ < "$_f" 2>/dev/null
		case "$_rs" in a|b) _s=$_rs ;; esac
		case "$_rt" in ''|*[!0-9]*) _t=0 ;; *) _t=$_rt ;; esac
		case "$_rg" in 0|1) _g=$_rg ;; esac
	fi
	echo "$_s $_t $_g"
}

ab_write_state() {
	_s=$(ab_norm_slot "$1") || return 1
	_t="$2"; _g="$3"; _f="${4:-$AB_STATE}"
	case "$_t" in ''|*[!0-9]*) _t=0 ;; esac
	case "$_g" in 0|1) ;; *) _g=0 ;; esac
	_dir=$(dirname "$_f")
	[ -d "$_dir" ] || mkdir -p "$_dir" 2>/dev/null || return 1
	printf '%s %s %s\n' "$_s" "$_t" "$_g" > "$_f.tmp" && mv -f "$_f.tmp" "$_f"
}

ab_active() {
	if [ -r "$AB_ACTIVE_FILE" ]; then
		_a=$(cat "$AB_ACTIVE_FILE" 2>/dev/null)
		ab_norm_slot "$_a" && return 0
	fi
	set -- $(ab_read_state "${1:-$AB_STATE}")
	echo "$1"
}

ab_target() {
	_cur=$(ab_active "${1:-$AB_STATE}") || _cur=a
	if ab_present; then
		echo "stack_$(ab_other "$_cur")"
	else
		echo stack
	fi
}

# Print the slot (a or b) to try on this boot.
# If the pending slot has 0 tries left, rolls back to the other slot.
ab_pick_boot() {
	_f="${1:-$AB_STATE}"
	set -- $(ab_read_state "$_f")
	_s=$1; _t=$2; _g=$3
	if [ "$_g" = 1 ]; then
		echo "$_s"
		return 0
	fi
	if [ "$_t" -gt 0 ]; then
		echo "$_s"
		return 0
	fi
	ab_other "$_s"
}

ab_set_pending() {
	_slot=$(ab_norm_slot "$1") || return 1
	_tries="${2:-2}"
	ab_write_state "$_slot" "$_tries" 0 "${3:-$AB_STATE}"
}

ab_mark_good() {
	_slot="${1:-$(ab_active "${2:-$AB_STATE}")}"
	ab_write_state "$_slot" 0 1 "${2:-$AB_STATE}"
}

case "${1:-}" in
	present) ab_present ;;
	active) ab_active "$2" ;;
	target) ab_target "$2" ;;
	other) ab_other "$2" ;;
	pick-boot) ab_pick_boot "$2" ;;
	set-pending) ab_set_pending "$2" "$3" "$4" ;;
	mark-good) ab_mark_good "$2" "$3" ;;
	read-state) ab_read_state "$2" ;;
	"") ;; # sourced as a library
	*) echo "usage: ab-slot.sh present|active|target|other SLOT|pick-boot [FILE]|set-pending SLOT [TRIES] [FILE]|mark-good [SLOT] [FILE]|read-state [FILE]" >&2; exit 2 ;;
esac
