#!/bin/sh
# scripts/share-snap.sh — Signed temporary snapshot link helper (expiring SHA-256 token).
# Usage:
#   share-snap.sh make [MINUTES]        print "/cgi-bin/currentpic.cgi?exp=<ts>&sig=<hex>" (1..60 min, default 10)
#   share-snap.sh verify <EXP> <SIG>    exit 0 if valid and not expired, exit 1 otherwise
#   share-snap.sh revoke                delete the ephemeral key (invalidates all active links)
# The signing key lives only in RAM (/tmp/share_snap.key, mode 0600) and never touches flash.

KEY_FILE="${SHARE_SNAP_KEY:-/tmp/share_snap.key}"

ss_sha256() {
  if command -v sha256sum >/dev/null 2>&1; then
    printf '%s' "$1" | sha256sum | awk '{print $1}'
  elif command -v shasum >/dev/null 2>&1; then
    printf '%s' "$1" | shasum -a 256 | awk '{print $1}'
  else
    return 1
  fi
}

ss_ensure_key() {
  if [ ! -s "$KEY_FILE" ]; then
    umask 077
    if [ -r /dev/urandom ]; then
      dd if=/dev/urandom bs=32 count=1 2>/dev/null | od -An -tx1 | tr -d ' \n' > "$KEY_FILE"
    else
      ss_sha256 "$$-$(date +%s)-tc100" > "$KEY_FILE"
    fi
    chmod 600 "$KEY_FILE" 2>/dev/null || true
  fi
  [ -s "$KEY_FILE" ]
}

ss_now() {
  if [ -n "${SHARE_SNAP_NOW:-}" ]; then
    echo "$SHARE_SNAP_NOW"
  else
    date +%s
  fi
}

case "${1:-}" in
  make)
    ttl="${2:-10}"
    case "$ttl" in ''|*[!0-9]*) ttl=10 ;; esac
    [ "$ttl" -lt 1 ] && ttl=1
    [ "$ttl" -gt 60 ] && ttl=60
    ss_ensure_key || exit 1
    key=$(cat "$KEY_FILE")
    now=$(ss_now)
    exp=$((now + ttl * 60))
    sig=$(ss_sha256 "${key}:${exp}:currentpic") || exit 1
    printf '/cgi-bin/currentpic.cgi?exp=%s&sig=%s\n' "$exp" "$sig"
    ;;
  verify)
    exp="${2:-}"; sig="${3:-}"
    case "$exp" in ''|*[!0-9]*) exit 1 ;; esac
    case "$sig" in ''|*[!0-9a-f]*) exit 1 ;; esac
    [ "${#sig}" -eq 64 ] || exit 1
    [ -s "$KEY_FILE" ] || exit 1
    now=$(ss_now)
    [ "$now" -le "$exp" ] || exit 1
    key=$(cat "$KEY_FILE")
    want=$(ss_sha256 "${key}:${exp}:currentpic") || exit 1
    [ "$sig" = "$want" ]
    ;;
  revoke)
    rm -f "$KEY_FILE"
    ;;
  *)
    echo "usage: $0 make [MINUTES] | verify EXP SIG | revoke" >&2
    exit 2
    ;;
esac
