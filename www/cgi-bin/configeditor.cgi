#!/bin/sh
# configeditor.cgi — Read and write allowed /mnt/config/* files as plain text.
# GET  ?file=<name>         → JSON {"ok":true,"content":"...","file":"...","rev":"<md5 of the file, or none>"}
# POST ?cmd=save&file=<name>[&rev=<rev of the read>] body: raw file content (text/plain)
# AU-18: the save holds the file's lock (scripts/cfg-lock.sh, the same as rewrite_config, rwconf and the wizard) and,
# when the page sends the rev it read, refuses ("code":"stale") a file changed since then; no rev (an old page) = no check.

FUNC_CGI_SKIP_BODY=1
if [ -r /mnt/www/cgi-bin/func.cgi ]; then
  . /mnt/www/cgi-bin/func.cgi
else
  . ./func.cgi
fi

CONFIG_ROOT="/mnt/config"
MAX_WRITE_BYTES=65536
# The checks of a settings import (tc_validate_candidate: shell syntax, ranges, required keys) and the modes of the secret
# files (secret_file_attrs: mqtt.conf, rtspserver.conf, telegram.conf, notify.conf stay 600 / 640), as every other writer.
CONFIG_TX_LIB="${CONFIG_TX_LIB:-/mnt/scripts/config-transaction.sh}"
SECRET_MODES_LIB="${TC100_SECRET_MODES:-/mnt/scripts/secret-modes.sh}"
CFG_LOCK_LIB="${TC100_CFG_LOCK_LIB:-/mnt/scripts/cfg-lock.sh}"

# rev of a settings file: its md5, "none" when it does not exist (the page shows the .dist template)
file_rev() {
  if [ -f "$1" ]; then
    _fr="$(md5sum < "$1" 2>/dev/null)"; _fr="${_fr%% *}"
    case "$_fr" in ''|*[!0-9a-f]*) echo "unknown" ;; *) echo "$_fr" ;; esac
  else
    echo "none"
  fi
}

# Whitelist of editable config files (base names only)
is_allowed_file() {
  case "$1" in
    boot.conf|mqtt.conf|rtspserver.conf|recording.conf|onvif.conf|\
    hostname.conf|ntp_srv.conf|timezone.conf|telegram.conf|\
    dns.conf|motion.conf|pttvolume.conf|\
    sound_detection.conf|notify.conf|tamper.conf|presence.conf|timelapse.conf|schedules.conf)
      return 0 ;;
    *) return 1 ;;
  esac
}

sanitize_filename() {
  # Allow only basename, alphanumeric + dot + underscore + hyphen
  _fn="${1##*/}"
  case "$_fn" in
    ''|*[!A-Za-z0-9._-]*|..*|.) echo ""; return 1 ;;
  esac
  echo "$_fn"
}

emit_headers() {
  echo "Content-type: application/json"
  echo "Pragma: no-cache"
  echo "Cache-Control: no-store, no-cache"
  echo ""
}

json_str() {
  # Escape a string for JSON embedding
  printf '%s' "$1" | sed 's/\\/\\\\/g; s/"/\\"/g' | awk '{printf "%s\\n", $0}' | sed '$ s/\\n$//'
}

if [ "$F_cmd" = "save" ]; then
  rate_limit_check 5 60
  mutation_guard
fi

emit_headers

_file="$(sanitize_filename "${F_file:-}")"
if [ -z "$_file" ] || ! is_allowed_file "$_file"; then
  printf '{"ok":false,"error":"File not allowed or invalid name"}\n'
  exit 0
fi

_path="$CONFIG_ROOT/$_file"

case "${F_cmd:-read}" in
  read)
    # the rev is taken before the content: a change in between makes the save refuse, never pass unseen
    _rev="$(file_rev "$_path")"
    if [ ! -f "$_path" ]; then
      # Try .dist template
      if [ -f "${_path}.dist" ]; then
        _content="$(cat "${_path}.dist" 2>/dev/null)"
        _source="dist"
      else
        printf '{"ok":false,"error":"File not found"}\n'
        exit 0
      fi
    else
      _content="$(cat "$_path" 2>/dev/null)"
      _source="config"
    fi
    # Emit JSON with content as escaped string
    # json_escape (func.cgi): tab, CR and the other control bytes too (\t, \r, \u00XX), lines joined with \n
    printf '{"ok":true,"file":"%s","source":"%s","rev":"%s","content":"%s"}\n' \
      "$_file" "$_source" "$_rev" "$(json_escape "$_content")"
    ;;

  save)
    _cl="${CONTENT_LENGTH:-0}"
    case "$_cl" in ''|*[!0-9]*) _cl=0 ;; esac
    if [ "$_cl" -le 0 ]; then
      printf '{"ok":false,"error":"No content received"}\n'
      exit 0
    fi
    if [ "$_cl" -gt "$MAX_WRITE_BYTES" ]; then
      printf '{"ok":false,"error":"Content too large (max 64 KB)"}\n'
      exit 0
    fi
    _tmp="${_path}.write.$$"
    # the file's lock (taken below, after the upload and the checks) is released on every exit path
    trap 'rm -f "$_tmp"; command -v cfg_unlock_all >/dev/null 2>&1 && cfg_unlock_all' EXIT
    trap 'exit 1' HUP INT TERM
    [ -r "$SECRET_MODES_LIB" ] && . "$SECRET_MODES_LIB"
    # a secret file is never readable by others, not even as the temporary file or the backup copy (secret_file_attrs
    # sets its policy before the rename)
    _secret=0; _umask=$(umask)
    case " ${SECRET_FILES:-} " in *" $_file "*) _secret=1; umask 077 ;; esac
    if ! head -c "$_cl" > "$_tmp" || [ "$(wc -c < "$_tmp")" -ne "$_cl" ]; then
      printf '{"ok":false,"error":"Incomplete upload; original configuration preserved"}\n'
      exit 0
    fi
    # The same checks as a settings import (scripts/config-transaction.sh): shell syntax of every sourced file (notify,
    # onvif, tamper, presence, sound_detection... too), value ranges, required keys, the structure of rtspserver.conf.
    # Without the validator nothing is saved.
    if ! [ -r "$CONFIG_TX_LIB" ] || ! . "$CONFIG_TX_LIB"; then
      printf '{"ok":false,"error":"Configuration validator missing; original preserved"}\n'
      exit 0
    fi
    TC_CONFIG_ERROR=""
    if ! tc_validate_candidate "$_file" "$_tmp"; then
      printf '{"ok":false,"error":"Invalid configuration syntax or value (%s); original preserved"}\n' "$(json_escape "${TC_CONFIG_ERROR:-$_file}")"
      exit 0
    fi
    # AU-18: from here to the rename the file's lock is held (the same as rewrite_config, rwconf, the wizard: MQTT or a
    # web setting cannot change the file in between); nothing is written without it
    if ! [ -r "$CFG_LOCK_LIB" ] || ! . "$CFG_LOCK_LIB"; then
      printf '{"ok":false,"error":"Configuration lock helper missing; original preserved"}\n'
      exit 0
    fi
    if ! cfg_lock "$_path" 2>/dev/null; then
      printf '{"ok":false,"error":"Configuration is busy; retry shortly","code":"busy"}\n'
      exit 0
    fi
    # the page sends back the rev of what it loaded: the whole file is replaced, so a change made since then (MQTT,
    # another page, a script) would be lost. No rev (a page of an older version) = no check, as before.
    if [ -n "${F_rev:-}" ] && [ "$F_rev" != "$(file_rev "$_path")" ]; then
      printf '{"ok":false,"error":"The file changed since it was loaded, reload it; nothing was saved","code":"stale"}\n'
      exit 0
    fi
    if [ -f "$_path" ] && cmp -s "$_tmp" "$_path"; then
      printf '{"ok":true,"file":"%s","message":"Unchanged","rev":"%s"}\n' "$_file" "$(file_rev "$_path")"
      exit 0
    fi
    [ "$_secret" = 1 ] && rm -f "/tmp/configeditor-backup-${_file}"	# an older copy may be 644: made again under umask 077
    if [ -f "$_path" ] && ! cp "$_path" "/tmp/configeditor-backup-${_file}"; then
      printf '{"ok":false,"error":"Cannot create backup; original preserved"}\n'
      exit 0
    fi
    umask "$_umask"	# what runs after the save (presence-mode.sh) creates its files as before
    # owner, group and mode before the rename: a secret file of scripts/secret-modes.sh gets its policy (600, or 640 with
    # the service group), any other file keeps those of the file it replaces
    command -v secret_file_attrs >/dev/null 2>&1 && secret_file_attrs "$_tmp" "$_path"
    if mv "$_tmp" "$_path"; then
      _rev="$(file_rev "$_path")"
      cfg_unlock "$_path"	# before the sync and presence-mode.sh (it rewrites presence.conf itself)
      sync
      case "$_file" in
        boot.conf|rtspserver.conf) sh /mnt/scripts/presence-mode.sh current >/dev/null 2>&1 || true ;;
        notify.conf|presence.conf) sh /mnt/scripts/presence-mode.sh manual >/dev/null 2>&1 || true ;;
        schedules.conf) sh /mnt/scripts/schedules.sh apply >/dev/null 2>&1 || true; ( sh /mnt/scripts/schedules.sh now </dev/null >/dev/null 2>&1 & ) ;;
      esac
      rm -f /tmp/state-response-*.cache >/dev/null 2>&1 || true
      audit_log_event "configeditor_save" "$_file"
      printf '{"ok":true,"file":"%s","message":"Saved successfully","rev":"%s"}\n' "$_file" "$_rev"
    else
      printf '{"ok":false,"error":"Write failed; check SD card"}\n'
    fi
    ;;

  *)
    printf '{"ok":false,"error":"Unknown command"}\n'
    ;;
esac
