#!/bin/sh
# Source: http://isquared.nl/blog/2008/11/01/Bourne-Bash-Shell-CGI-Scripts/

# tr(1) shim. Busybox on this camera carries the applet but ships no symlink for
# it, and /mnt/bin is not on the CGI PATH (/sbin:/usr/sbin:/bin:/usr/bin). A bare
# `tr` therefore fails with exit 127 and — inside $(...) — expands to an empty
# string instead of raising an error, so callers silently get blank data. That is
# what emptied both sides of the CSRF token comparison and made every mutating
# request 403. Defined here because 19 CGIs source this file.
if ! command -v tr >/dev/null 2>&1; then
    tr() { busybox tr "$@"; }
fi

# timeout(1) shim. /bin/timeout EXISTS here but is the pre-2014 busybox variant
# that wants `timeout -t SECS CMD`; given the modern `timeout SECS CMD` it tries
# to exec the duration as the command and fails:
#     timeout 5 getimage  ->  timeout: can't execute '5': No such file...
# The failure is silent in a redirect, which is how currentpic.cgi ended up
# serving a 0-byte JPEG (HTTP 200, right MIME type, no image) on every camera.
# /mnt/bin/busybox's applet accepts the modern form, so route through it.
# The probe (an exec of /bin/timeout) is done once per boot: its answer is
# kept in /tmp/.tc100-timeout-ok (1 = the system timeout takes "SECS CMD").
_to_ok=""
[ -r /tmp/.tc100-timeout-ok ] && read -r _to_ok < /tmp/.tc100-timeout-ok
case "$_to_ok" in
  0|1) ;;
  *) if timeout 1 true >/dev/null 2>&1; then _to_ok=1; else _to_ok=0; fi
     echo "$_to_ok" > /tmp/.tc100-timeout-ok 2>/dev/null ;;
esac
if [ "$_to_ok" = 0 ]; then
    # The busybox applet only finds CMD when it is given as a path ("timeout 5
    # ifconfig" failed with "can't execute 'ifconfig'", which is why the
    # Network page showed no IP and no gateway), so resolve bare names first.
    timeout() {
        _to_secs="$1"; shift
        case "$1" in
            */*|'') ;;
            *) _to_cmd="$(command -v "$1" 2>/dev/null)"
               case "$_to_cmd" in /*) shift; set -- "$_to_cmd" "$@" ;; esac ;;
        esac
        busybox timeout "$_to_secs" "$@"
    }
fi

# Client address over HTTPS (AU-04). tc100-httpsd forwards every HTTPS request from 127.0.0.1 (through httpfront to
# busybox httpd, whose REMOTE_ADDR is the TCP peer), so the per-address limits below (rate_limit_check) and the audit
# log saw one client. httpsd drops any X-Forwarded-For of the client (every spelling busybox maps to this variable) and
# adds its own, the real peer; busybox httpd passes every request header to the CGIs as HTTP_<NAME> (1.37 httpd.c). It
# is used only when the TCP peer is 127.0.0.1 and it is a plain dotted quad: from any other peer it is the client's own
# claim and is ignored.
_tc100_dotted_quad() {
  case "$1" in ''|*[!0-9.]*|.*|*.|*..*) return 1 ;; esac
  _dq_r="$1."; _dq_n=0
  while [ -n "$_dq_r" ]; do
    _dq_o=${_dq_r%%.*}; _dq_r=${_dq_r#*.}
    case "$_dq_o" in ''|????*) return 1 ;; esac
    [ "$_dq_o" -le 255 ] || return 1
    _dq_n=$((_dq_n + 1))
  done
  [ "$_dq_n" -eq 4 ]
}
if [ "${REMOTE_ADDR:-}" = 127.0.0.1 ] && _tc100_dotted_quad "${HTTP_X_FORWARDED_FOR:-}"; then
  REMOTE_ADDR=$HTTP_X_FORWARDED_FOR
  export REMOTE_ADDR
fi

# Time zone of the camera (config/timezone.conf, POSIX TZ string): CGIs that run date or format times use it.
[ -f /mnt/scripts/update_timezone.sh ] && . /mnt/scripts/update_timezone.sh

# Callers that stream a BINARY body (raw PCM for PTT) must set
# FUNC_CGI_SKIP_BODY=1 before sourcing this file: the form-parsing slurp below
# would otherwise drain stdin, leaving the real reader an empty stream — that is
# exactly how upload_audio.cgi came to answer EMPTY_INPUT to every PTT upload
# after a hygiene pass sourced func.cgi into it for the shims.
if [ "${REQUEST_METHOD}" = "POST" ] && [ -z "${FUNC_CGI_SKIP_BODY:-}" ]
then
  # Validate CONTENT_LENGTH before reading; cap at 64 KB to prevent RAM exhaustion.
  _cl="${CONTENT_LENGTH:-0}"
  case "$_cl" in ''|*[!0-9]*) _cl=0 ;; ??????*) _cl=65536 ;; esac	# 6 digits or more: no numeric test (out of range)
  [ "$_cl" -gt 65536 ] && _cl=65536
  # a client that announces more than it sends must not hold this shell forever (review 2026-11-11, C5)
  POST_QUERY_STRING="$(timeout 10 head -c "$_cl" 2>/dev/null)"
  if [ "${QUERY_STRING}" != "" ]
  then
      QUERY_STRING=${POST_QUERY_STRING}"&"${QUERY_STRING}
  else
      QUERY_STRING=${POST_QUERY_STRING}"&"
  fi
fi

#echo "Content-type: text/plain"; echo

# Safe parsing of QUERY_STRING -> sets vars named F_<param>
# Rules:
#  - only allow parameter names matching [A-Za-z0-9_]
#  - url-decode values
#  - escape dangerous characters before assignment to avoid command substitution
urldecode() {
    url_encoded="${1//+/ }"
    decoded=""
    while [ -n "$url_encoded" ]
    do
      case "$url_encoded" in
        %[0-9A-Fa-f][0-9A-Fa-f]*)
          hex="${url_encoded#%}"
          hex="${hex%"${hex#??}"}"
          decoded="${decoded}$(printf '%b' "\\x${hex}")"
          url_encoded="${url_encoded#???}"
          ;;
        %*)
          decoded="${decoded}%"
          url_encoded="${url_encoded#?}"
          ;;
        *)
          c="${url_encoded%"${url_encoded#?}"}"
          decoded="${decoded}${c}"
          url_encoded="${url_encoded#?}"
          ;;
      esac
    done
    printf '%s' "$decoded"
}

# read_conf_value <conf_file> <key> <default>
# Efficiently reads a single key from a simple key=value config file.
# conf_get VAR FILE KEY DEFAULT: read_conf_value into a variable, without the
# subshell of VAR="$(read_conf_value ...)" (a fork per call on hot paths).
conf_get() {
  _cg_val="$4"
  if [ -r "$2" ]; then
    while IFS= read -r _cg_line; do
      case "$_cg_line" in
        ''|'#'*) continue ;;
        "$3"=*) _cg_val="${_cg_line#*=}"; break ;;
      esac
    done < "$2"
  fi
  eval "$1=\$_cg_val"
}

read_conf_value() {
  _rcv_file="$1"
  _rcv_key="$2"
  _rcv_default="$3"
  _rcv_val="$_rcv_default"

  if [ -r "$_rcv_file" ]; then
    while IFS= read -r _rcv_line; do
      case "$_rcv_line" in
        ''|'#'*) continue ;;
        "$_rcv_key"=*)
          _rcv_val="${_rcv_line#*=}"
          break
          ;;
      esac
    done < "$_rcv_file"
  fi
  printf '%s\n' "$_rcv_val"
}

# set -f: the words are split on & only, never expanded as file names (?/proc/*/*/* walked /proc, review C1)
_IFS=${IFS}; IFS='&'; set -f
for _VAR in ${QUERY_STRING}
do
  [ -z "${_VAR}" ] && continue

  name="${_VAR%%=*}"
  raw_value="${_VAR#*=}"

  # validate name (allow only alnum and underscore)
  case "${name}" in
    ''|*[!A-Za-z0-9_]* )
      # ignore suspicious parameter name
      continue
      ;;
  esac

  # Plain values (no %XX, no +) are taken as they are: urldecode runs in a
  # subshell, a fork per parameter on every request (cmd=…&_=…).
  case "${raw_value}" in
    *%*|*+*) value="$(urldecode "${raw_value}")" ;;
    *) value="${raw_value}" ;;
  esac

  # Escape only the four characters that can break out of the double-quoted
  # eval string below: backslash, double-quote, backtick, dollar. With those
  # neutralized the eval is safe, so ; | & ( ) < > need NO escaping — they are
  # literal inside double quotes. The former "surgical hardening" block escaped
  # those seven too, which (since a backslash before them is not a valid escape
  # inside double quotes) inserted LITERAL backslashes into the value: a
  # password like "MyP@ss(2026)" was stored as "MyP@ss\(2026\)", locking the
  # user out of FTP/Telnet/RTSP and corrupting OSD text, hostnames and MQTT
  # credentials. Removed.
  # The value is never part of the eval string: the shell assigns it as it is (no escaping to get right).
  # assign to F_<name> variable (name already validated)
  eval "F_${name}=\$value"
done
set +f; IFS=${_IFS}
unset _IFS _VAR name raw_value value

# JSON API Response Helpers
# Unified JSON response envelope for CGI endpoints
# Usage: json_response <data> [status_code]
# Or: json_error <error_message> [error_code] [status_code]

# Response status codes
JSON_OK="ok"
JSON_ERROR_INVALID_REQUEST="invalid_request"
JSON_ERROR_NOT_FOUND="not_found"
JSON_ERROR_SERVER_ERROR="server_error"
JSON_ERROR_PERMISSION_DENIED="permission_denied"
JSON_ERROR_RATE_LIMITED="rate_limited"
JSON_ERROR_SERVICE_UNAVAILABLE="service_unavailable"

# Escape JSON string values (fast pure-shell path for plain strings avoids spawning awk)
json_escape() {
  case "$1" in
    # '-' last in the class: a literal, not a range
    *[!A-Za-z0-9._:/@=?\&+*,~\ -]*)
      # One character at a time, no gsub: busybox 1.37 awk (Ubuntu 26.04, the CI runner) reads a backslash in a gsub
      # replacement differently from 1.36 (the camera), gsub(/"/, "\\\"") gave a"b there. awk is line by line: NR > 1
      # puts \n between the lines of a value with newlines. The other control bytes (below 0x20) are \u00XX: raw, they
      # made the JSON invalid (audit 2026-12-03).
      printf '%s' "$1" | awk '
        BEGIN { for (k = 1; k < 32; k++) ctl[sprintf("%c", k)] = sprintf("\\u%04x", k) }
        NR > 1 { printf "\\n" }
        { o = ""; n = length($0)
          for (i = 1; i <= n; i++) {
            c = substr($0, i, 1)
            if (c == "\\") o = o "\\\\"; else if (c == "\"") o = o "\\\""
            else if (c == "\t") o = o "\\t"; else if (c == "\r") o = o "\\r"
            else if (c in ctl) o = o ctl[c]; else o = o c
          }
          printf "%s", o }
      '
      ;;
    *)
      printf '%s' "$1"
      ;;
  esac
}

# Generate JSON response
json_response() {
  local data="$1"
  local status_code="${2:-200}"
  local _jr_btime=0 _jr_up="" _jr_ts=0
  while read -r _k _v _; do [ "$_k" = "btime" ] && _jr_btime="$_v" && break; done < /proc/stat
  read -r _jr_up _ < /proc/uptime 2>/dev/null || true
  local timestamp=$((_jr_btime + ${_jr_up%.*}))

  echo "Status: $status_code"
  echo "Content-type: application/json"
  echo "Cache-Control: no-cache, no-store"
  echo "Pragma: no-cache"
  echo ""

  printf '{"ok":true,"data":%s,"error":null,"code":"%s","timestamp":%d}\n' \
    "$data" "$JSON_OK" "$timestamp"
}

# Generate JSON error response
json_error() {
  local error_message="$1"
  local error_code="${2:-$JSON_ERROR_SERVER_ERROR}"
  local status_code="${3:-500}"
  local _je_btime=0 _je_up="" _je_ts=0
  while read -r _k _v _; do [ "$_k" = "btime" ] && _je_btime="$_v" && break; done < /proc/stat
  read -r _je_up _ < /proc/uptime 2>/dev/null || true
  local timestamp=$((_je_btime + ${_je_up%.*}))

  echo "Status: $status_code"
  echo "Content-type: application/json"
  echo "Cache-Control: no-cache, no-store"
  echo "Pragma: no-cache"
  echo ""

  printf '{"ok":false,"data":null,"error":"%s","code":"%s","timestamp":%d}\n' \
    "$(json_escape "$error_message")" "$error_code" "$timestamp"
}

# Body-only JSON helpers — emit ONLY the JSON object, no HTTP headers.
# Use these in CGIs that have ALREADY emitted their own Content-type/blank-line
# header block (e.g. action.cgi lines 20-27). Calling json_response/json_error
# there emits a SECOND header block that lands inside the response body and, for
# json_response, also produced invalid JSON (bareword data + the human message
# in the Status line). These helpers fix both by writing a well-formed body only.
#
# json_body_ok   <message>
# json_body_err  <code> <message>
json_body_ok() {
  _jbo_btime=0 _jbo_up=""
  while read -r _k _v _; do [ "$_k" = "btime" ] && _jbo_btime="$_v" && break; done < /proc/stat
  read -r _jbo_up _ < /proc/uptime 2>/dev/null || true
  printf '{"ok":true,"data":null,"message":"%s","error":null,"code":"%s","timestamp":%d}\n' \
    "$(json_escape "$1")" "$JSON_OK" "$((_jbo_btime + ${_jbo_up%.*}))"
}

json_body_err() {
  _jbe_btime=0 _jbe_up=""
  while read -r _k _v _; do [ "$_k" = "btime" ] && _jbe_btime="$_v" && break; done < /proc/stat
  read -r _jbe_up _ < /proc/uptime 2>/dev/null || true
  printf '{"ok":false,"data":null,"message":null,"error":"%s","code":"%s","timestamp":%d}\n' \
    "$(json_escape "$2")" "${1:-$JSON_ERROR_SERVER_ERROR}" "$((_jbe_btime + ${_jbe_up%.*}))"
}

# Check if client requested JSON format
wants_json_response() {
  [ "${F_format}" = "json" ] || [ "${HTTP_ACCEPT:-}" = "application/json" ]
}

# Config install cache: skip expensive install_config() when configs unchanged
# Checks mtime of .dist vs .conf to decide if install_config is needed
# Usage: install_config_cached <config_file>
install_config_cached() {
  _icc_conf="$1"
  _icc_dist="${_icc_conf}.dist"
  [ -f "$_icc_dist" ] || return 0
  [ -f "$_icc_conf" ] || { install_config "$_icc_conf"; return 0; }
  _icc_dist_mtime="$(stat -c %Y "$_icc_dist" 2>/dev/null || stat -f %m "$_icc_dist" 2>/dev/null)"
  _icc_conf_mtime="$(stat -c %Y "$_icc_conf" 2>/dev/null || stat -f %m "$_icc_conf" 2>/dev/null)"
  case "$_icc_dist_mtime:$_icc_conf_mtime" in
    ''|*[!0-9:]*)
      install_config "$_icc_conf"
      ;;
    *)
      [ "$_icc_dist_mtime" -le "$_icc_conf_mtime" ] || install_config "$_icc_conf"
      ;;
  esac
}

# rate_limit_check — call BEFORE any output headers have been emitted.
# Limits a single REMOTE_ADDR to at most RL_MAX_REQUESTS per RL_WINDOW_SECONDS.
# Defaults: 10 requests per 60 seconds.
# On limit exceeded: emits 429 JSON response and exits.
# Usage: rate_limit_check [max_requests] [window_seconds]
rate_limit_check() {
  _rl_max="${1:-10}"
  _rl_win="${2:-60}"
  _rl_dir="/tmp/ratelimit"
  _rl_ip="${REMOTE_ADDR:-unknown}"
  # Sanitize IP to safe filename characters (alnum, dot, colon, underscore)
  _rl_ip="$(printf '%s' "$_rl_ip" | tr -cd 'A-Za-z0-9._:-' | cut -c1-64)"
  [ -z "$_rl_ip" ] && _rl_ip="unknown"

  # Ensure directory exists
  [ -d "$_rl_dir" ] || mkdir -p "$_rl_dir" 2>/dev/null || return 0

  # Compute fork-free epoch FIRST so it is available for the purge loop below.
  _rl_btime=0
  while read -r _k _v _; do
    [ "$_k" = "btime" ] && _rl_btime="$_v" && break
  done < /proc/stat
  read -r _rl_up _ < /proc/uptime
  _rl_now=$((_rl_btime + ${_rl_up%.*}))

  # Purge stale files older than 2× the window.
  # Use a for-glob loop (not find|while) so _rl_now is visible without a subshell.
  for _rl_stale in "$_rl_dir"/*; do
    [ -f "$_rl_stale" ] || continue
    _st_ws=0
    read -r _st_ws _ < "$_rl_stale" 2>/dev/null || true
    case "$_st_ws" in ''|*[!0-9]*) _st_ws=0 ;; esac
    if [ $((_rl_now - _st_ws)) -gt $((_rl_win * 2)) ] 2>/dev/null; then
      rm -f "$_rl_stale" 2>/dev/null || true
    fi
  done

  # One count per client AND per CGI: each CGI has its own limit, and one shared count made a page that polls
  # several CGIs run into another CGI's (lower) limit within a minute.
  _rl_cgi="${SCRIPT_NAME##*/}"; _rl_cgi="${_rl_cgi%.cgi}"
  case "$_rl_cgi" in ''|*[!A-Za-z0-9_-]*) _rl_cgi=cgi ;; esac
  _rl_file="$_rl_dir/${_rl_ip}_${_rl_cgi}"

  _rl_window_start=0
  _rl_count=0
  if [ -f "$_rl_file" ]; then
    read -r _rl_window_start _rl_count < "$_rl_file" 2>/dev/null || true
    case "$_rl_window_start" in ''|*[!0-9]*) _rl_window_start=0 ;; esac
    case "$_rl_count" in ''|*[!0-9]*) _rl_count=0 ;; esac
  fi

  # If outside window, reset
  _rl_elapsed=$((_rl_now - _rl_window_start))
  if [ "$_rl_elapsed" -ge "$_rl_win" ] || [ "$_rl_elapsed" -lt 0 ]; then
    _rl_window_start="$_rl_now"
    _rl_count=0
  fi

  _rl_count=$((_rl_count + 1))
  printf '%s %s\n' "$_rl_window_start" "$_rl_count" > "$_rl_file" 2>/dev/null || true

  if [ "$_rl_count" -gt "$_rl_max" ]; then
    echo "Status: 429 Too Many Requests"
    echo "Content-Type: application/json"
    echo "Cache-Control: no-store, no-cache"
    echo "Pragma: no-cache"
    echo "Retry-After: $_rl_win"
    echo ""
    printf '{"ok":false,"error":"Rate limit exceeded. Try again later.","code":"rate_limited"}\n'
    exit 0
  fi
}

# csrf_guard — call BEFORE any output headers have been emitted.
# If the per-boot CSRF token in /tmp/csrf_token doesn't match the
# X-CSRF-Token request header, emits a 403 JSON response and exits.
# When no token exists yet (very early boot), silently passes through.
csrf_guard() {
  _cg_stored=""
  if [ -r /tmp/csrf_token ]; then
    read -r _cg_stored < /tmp/csrf_token
    # Safe methods (GET/HEAD) only need the token to exist: a clean token returns at once, without the tr fork.
    case "$_cg_stored" in
      ''|*[!0-9a-fA-F]*) ;;
      *) if [ "${REQUEST_METHOD}" = "GET" ] || [ "${REQUEST_METHOD}" = "HEAD" ]; then return 0; fi ;;
    esac
    _cg_stored="$(printf '%s' "$_cg_stored" | tr -cd '0-9a-fA-F')"
  fi

  if [ -z "$_cg_stored" ]; then
    # Token not yet written. Auto-generate it now to prevent lock-outs.
    # We use a mix of random data if available, or just a timestamp hash.
    if [ -r /dev/urandom ]; then
      _cg_stored="$(head -c 16 /dev/urandom | hexdump -e '16/1 "%02x"')"
    fi
    # no hexdump applet (or no urandom): the kernel's random UUID, 32 hex digits, without a fork (review C2)
    if [ -z "$_cg_stored" ] && read -r _cg_stored < /proc/sys/kernel/random/uuid 2>/dev/null; then
      _cg_stored="${_cg_stored//-/}"
    fi
    [ -n "$_cg_stored" ] || _cg_stored="$(date +%s%N | md5sum | cut -c1-32)"
    printf '%s' "$_cg_stored" > /tmp/csrf_token 2>/dev/null || true
    logger -t cgi-hardened "CSRF token auto-initialized for session"
  fi

  # Skip token check for safe methods (GET/HEAD) to allow UI to load and receive the token via state.cgi
  if [ "${REQUEST_METHOD}" = "GET" ] || [ "${REQUEST_METHOD}" = "HEAD" ]; then
    return 0
  fi

  _cg_header="$(printf '%s' "${HTTP_X_CSRF_TOKEN:-}" | tr -cd '0-9a-fA-F')"
  # a token that could not be made (empty) must not match an empty header (review 2026-11-11, C2)
  if [ -z "$_cg_stored" ] || [ "$_cg_header" != "$_cg_stored" ]; then
    echo "Status: 403 Forbidden"
    echo "Content-Type: application/json"
    echo "Cache-Control: no-store, no-cache"
    echo "Pragma: no-cache"
    echo ""
    printf '{"ok":false,"error":"CSRF token missing or invalid. Reload the page.","code":"permission_denied"}\n'
    exit 0
  fi
}

# Mutation routes must reject safe methods before changing any state.
mutation_guard() {
  if [ "${REQUEST_METHOD:-GET}" != "POST" ]; then
    printf 'Status: 405 Method Not Allowed\nAllow: POST\nContent-Type: application/json\nCache-Control: no-store\n\n'
    printf '{"ok":false,"error":"POST required","code":"invalid_method"}\n'
    exit 0
  fi
  csrf_guard
}

# audit_log_event — append a timestamped entry to /tmp/log/audit.log (fork-free).
# Usage: audit_log_event <action> [detail]
# Safe to call before or after response headers — writes only to the log file.
audit_log_event() {
  _ale_action="${1:-?}"
  _ale_detail="${2:-}"
  _ale_dir="/tmp/log"
  _ale_file="$_ale_dir/audit.log"
  _ale_max=65536
  [ -d "$_ale_dir" ] || mkdir -p "$_ale_dir" 2>/dev/null || return 0
  if [ -f "$_ale_file" ]; then
    _ale_sz="$(wc -c < "$_ale_file" 2>/dev/null)"; case "$_ale_sz" in ''|*[!0-9]*) _ale_sz=0 ;; esac
    if [ "$_ale_sz" -gt "$_ale_max" ]; then
      tail -n 100 "$_ale_file" > "${_ale_file}.tmp" 2>/dev/null && mv "${_ale_file}.tmp" "$_ale_file" 2>/dev/null || true
    fi
  fi
  _ale_btime=0
  while read -r _k _v _; do [ "$_k" = "btime" ] && _ale_btime="$_v" && break; done < /proc/stat
  read -r _ale_up _ < /proc/uptime
  _ale_ts=$((_ale_btime + ${_ale_up%.*}))
  _ale_ip="${REMOTE_ADDR:-unknown}"
  if [ -n "$_ale_detail" ]; then
    printf '%s action=%s ip=%s detail=%s\n' "$_ale_ts" "$_ale_action" "$_ale_ip" "$_ale_detail" >> "$_ale_file" 2>/dev/null || true
  else
    printf '%s action=%s ip=%s\n' "$_ale_ts" "$_ale_action" "$_ale_ip" >> "$_ale_file" 2>/dev/null || true
  fi
}
