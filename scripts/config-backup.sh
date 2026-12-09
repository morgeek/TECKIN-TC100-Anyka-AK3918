#!/bin/sh
# scripts/config-backup.sh — Scheduled off-site configuration backup (WebDAV or S3/MinIO SigV4).
# Usage: config-backup.sh run | status
# Off by default (BACKUP_ENABLE=0 in /mnt/config/backup.conf).
# Never logs credentials; passes BACKUP_AUTH via TC100_FETCH_USER environment variable only.

CONF="${BACKUP_CONF:-/mnt/config/backup.conf}"
CFG_DIR="${BACKUP_CFG_DIR:-/mnt/config}"
STATUS_FILE="${BACKUP_STATUS_FILE:-/tmp/config-backup.status}"
FETCH_BIN="${BACKUP_FETCH:-/mnt/bin/curl}"
TMP_DIR="${BACKUP_TMP_DIR:-/tmp}"

bk_log() { logger -t config-backup "$1" 2>/dev/null; }

bk_load() {
  BACKUP_ENABLE=0
  BACKUP_URL=""
  BACKUP_AUTH=""
  BACKUP_SIGV4=""
  BACKUP_INCLUDE_SECRETS=0
  # shellcheck disable=SC1090
  [ -r "$CONF" ] && . "$CONF" 2>/dev/null
  case "$BACKUP_URL" in http://?*|https://?*) ;; *) BACKUP_URL="" ;; esac
  case "$BACKUP_SIGV4" in ''|*[!A-Za-z0-9:._-]*) BACKUP_SIGV4="" ;; esac
}

bk_run() {
  bk_load
  [ "${BACKUP_ENABLE:-0}" = "1" ] || return 0
  [ -n "$BACKUP_URL" ] || { bk_log "skipped: BACKUP_URL is empty"; return 0; }
  [ -d "$CFG_DIR" ] || { bk_log "skipped: $CFG_DIR missing"; return 1; }

  _argv_auth=0
  if [ ! -x "$FETCH_BIN" ]; then
    _cf=$(command -v curl 2>/dev/null)
    [ -n "$_cf" ] || { bk_log "failed: no fetch binary"; return 1; }
    FETCH_BIN="$_cf"
    _argv_auth=1
  fi

  _cam="${BACKUP_HOSTNAME:-$(cat /proc/sys/kernel/hostname 2>/dev/null)}"
  case "$_cam" in ''|*[!A-Za-z0-9._-]*) _cam=tc100 ;; esac
  _day="${BACKUP_DATE:-$(date +%Y%m%d 2>/dev/null || echo 19700101)}"
  _stage="$TMP_DIR/.cfg-backup-$$"
  _tar="$TMP_DIR/.cfg-backup-$$.tar.gz"
  rm -rf "$_stage" "$_tar"
  mkdir -p "$_stage" || return 1

  for _f in "$CFG_DIR"/*; do
    [ -f "$_f" ] || continue
    _b="${_f##*/}"
    # Never include backup.conf itself or update keys
    case "$_b" in backup.conf|backup.conf.*|*.key|*.pem) continue ;; esac
    if [ "${BACKUP_INCLUDE_SECRETS:-0}" != "1" ]; then
      case "$_b" in
        user.pwd|wpa_supplicant.conf|wireguard.conf|mqtt.conf|telegram.conf|notify.conf|timelapse.conf|api_token|https-*)
          continue ;;
      esac
    fi
    cp "$_f" "$_stage/$_b" 2>/dev/null || true
  done

  if ! tar -czf "$_tar" -C "$_stage" . 2>/dev/null || [ ! -s "$_tar" ]; then
    rm -rf "$_stage" "$_tar"
    echo "fail tar" > "$STATUS_FILE" 2>/dev/null
    bk_log "failed: could not build archive"
    return 1
  fi
  rm -rf "$_stage"

  _u=""
  [ "$_argv_auth" = 1 ] && _u="$BACKUP_AUTH"
  _dest="${BACKUP_URL%/}/${_cam}_config_${_day}.tar.gz"
  _hc=$(TC100_FETCH_USER="$BACKUP_AUTH" "$FETCH_BIN" -s -m 45 -o /dev/null -w '%{http_code}' \
    ${_u:+-u "$_u"} ${BACKUP_SIGV4:+--aws-sigv4 "$BACKUP_SIGV4"} -T "$_tar" "$_dest" 2>/dev/null)
  rm -f "$_tar"
  case "$_hc" in
    2??)
      echo "ok $_day" > "$STATUS_FILE" 2>/dev/null
      bk_log "uploaded ${_cam}_config_${_day}.tar.gz (HTTP $_hc)"
      return 0
      ;;
    *)
      echo "fail ${_hc:-000}" > "$STATUS_FILE" 2>/dev/null
      bk_log "upload failed (HTTP ${_hc:-000})"
      return 1
      ;;
  esac
}

case "${1:-}" in
  run) bk_run ;;
  status) [ -r "$STATUS_FILE" ] && cat "$STATUS_FILE" || echo "never" ;;
  *) echo "usage: $0 run|status" >&2; exit 2 ;;
esac
