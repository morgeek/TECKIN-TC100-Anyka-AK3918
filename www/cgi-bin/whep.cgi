#!/bin/sh
# whep.cgi: the WHEP endpoint of the WebRTC live view (item 35), behind the same login as the web page (the web server
# authenticates every /cgi-bin/ request). It only forwards to tc100-whep, which listens on 127.0.0.1:8889 (the browser
# never reaches the daemon directly).
#   GET    /cgi-bin/whep.cgi                answers {"viewers":N,"max":M,...} when the daemon runs, 503 {"enabled":0} when
#                                            it does not (boot.conf WHEP=0): the page asks this before trying WebRTC
#   POST   /cgi-bin/whep.cgi                body = SDP offer, answer 201 + SDP answer + Location (WHEP, RFC 9725)
#   POST   /cgi-bin/whep.cgi?stop=ID      ends that viewer (the busybox web server answers no DELETE, the page uses this)
#   DELETE /cgi-bin/whep.cgi?stop=ID      the same, for WHEP clients that can send it
# The Location header is /cgi-bin/whep.cgi?stop=ID, so a client that sends DELETE to it works whichever way it is reached.
PORT=8889
BASE="http://127.0.0.1:$PORT"
# the wrapper of the stack: tc100-fetch, or the real curl when boot.conf FETCH_CURL=1 (flash item F3)
CURL=/mnt/bin/curl
[ -x "$CURL" ] || CURL=/mnt/ext/bin/curl
[ -x "$CURL" ] || CURL=curl
T=/tmp/whep-cgi.$$
trap 'rm -f "$T".*' EXIT

reply()	# status reason content-type body
{
  printf 'Status: %s %s\r\nContent-Type: %s\r\nCache-Control: no-store\r\n\r\n%s\n' "$1" "$2" "$3" "$4"
  exit 0
}

# On-demand check: WHEP=0 in boot.conf disables WebRTC; otherwise tc100-whep starts on the first POST offer.
whep_enabled()
{
  [ -x /mnt/ext/bin/tc100-whep ] && [ -f /mnt/controlscripts/whep ] || return 1
  _we=$(sed -n 's/^WHEP="\?\([^"]*\)"\?$/\1/p' /mnt/config/boot.conf 2>/dev/null | tail -n 1)
  case "$_we" in 0|no|off|false) return 1 ;; esac
  return 0
}

# the daemon runs: its pid file names a live process that really is tc100-whep (a pid reused after the daemon's idle exit
# does not count; the stale file is removed). Shell built-ins only, this is polled.
whep_alive()
{
  _pid=""
  [ -r /var/run/whep.pid ] && read -r _pid < /var/run/whep.pid 2>/dev/null
  case "$_pid" in ''|*[!0-9]*) return 1 ;; esac
  if kill -0 "$_pid" 2>/dev/null; then
    _comm=""
    read -r _comm < "/proc/$_pid/comm" 2>/dev/null
    [ "$_comm" = tc100-whep ] && return 0
  fi
  rm -f /var/run/whep.pid
  return 1
}

# An offer is Content-Type: application/sdp (WHEP, RFC 9725; the live view sends it). A page of another site cannot send
# that type without a CORS preflight, which this endpoint never answers, and a plain HTML form cannot send it at all:
# this stands for the CSRF token here (the stop POST carries no body and only ends a viewer whose 16-hex id it knows).
# Checked before the daemon is started on demand.
if [ "$REQUEST_METHOD" = POST ]; then
  case "$QUERY_STRING" in
    stop=*) ;;
    *)
      case "${CONTENT_TYPE:-}" in
        [Aa][Pp][Pp][Ll][Ii][Cc][Aa][Tt][Ii][Oo][Nn]/[Ss][Dd][Pp]|[Aa][Pp][Pp][Ll][Ii][Cc][Aa][Tt][Ii][Oo][Nn]/[Ss][Dd][Pp]\;*) ;;
        *) reply 415 "Unsupported Media Type" text/plain "Content-Type must be application/sdp" ;;
      esac ;;
  esac
fi

_alive=0
whep_alive && _alive=1

if [ "$_alive" = 0 ]; then
  case "$QUERY_STRING" in stop=*) reply 503 "Service Unavailable" application/json '{"enabled":0}' ;; esac
  whep_enabled || reply 503 "Service Unavailable" application/json '{"enabled":0}'
  case "$REQUEST_METHOD" in
    GET|HEAD)
      reply 200 OK application/json '{"viewers":0,"ondemand":1}'
      ;;
    POST)
      sh /mnt/controlscripts/whep start >/dev/null 2>&1 || true
      whep_alive || reply 503 "Service Unavailable" application/json '{"enabled":0}'
      ;;
    *)
      reply 503 "Service Unavailable" application/json '{"enabled":0}'
      ;;
  esac
fi

case "$QUERY_STRING" in
  stop=*)
    _id=${QUERY_STRING#stop=}
    case "$_id" in *[!0-9a-f]*|'') reply 400 "Bad Request" text/plain "bad viewer id" ;; esac
    [ "${#_id}" = 16 ] || reply 400 "Bad Request" text/plain "bad viewer id"
    case "$REQUEST_METHOD" in POST|DELETE) ;; *) reply 405 "Method Not Allowed" text/plain "POST or DELETE" ;; esac
    "$CURL" -s -m 10 -o /dev/null -w '%{http_code}' -X DELETE "$BASE/whep/$_id" > "$T.code" 2>/dev/null
    read -r _c < "$T.code" 2>/dev/null
    case "$_c" in 200) reply 200 OK text/plain "" ;; 404) reply 404 "Not Found" text/plain "no such viewer" ;; *) reply 502 "Bad Gateway" text/plain "whep daemon" ;; esac
    ;;
esac

case "$REQUEST_METHOD" in
  GET|HEAD)
    "$CURL" -s -m 5 -o "$T.body" "$BASE/status" 2>/dev/null || reply 503 "Service Unavailable" application/json '{"enabled":0}'
    read -r _j < "$T.body" 2>/dev/null
    reply 200 OK application/json "$_j"
    ;;
  POST)
    _cl=${CONTENT_LENGTH:-0}
    case "$_cl" in ''|*[!0-9]*) reply 400 "Bad Request" text/plain "no body" ;; esac
    # a browser offer is bigger than it looks: Chrome 157 (video + audio, recvonly, host candidates) is 7607 bytes; the
    # former limit of 6000 answered 413 and the page fell back to MP4 at once (tester, IPCAM2, rc28). Same limit as
    # tc100-whep (WH_MAX_OFFER).
    { [ "$_cl" -gt 0 ] && [ "$_cl" -le 12000 ]; } || reply 413 "Payload Too Large" text/plain "offer too large"
    # exactly Content-Length bytes: the web server keeps the connection open, EOF never comes
    head -c "$_cl" > "$T.in"
    "$CURL" -s -m 25 -D "$T.hdr" -o "$T.body" -H 'Content-Type: application/sdp' --data-binary "@$T.in" "$BASE/whep" 2>/dev/null \
      || reply 502 "Bad Gateway" text/plain "whep daemon"
    read -r _st _code _reason < "$T.hdr"
    case "$_code" in 201|400|415|429|500|503) ;; *) reply 502 "Bad Gateway" text/plain "whep daemon" ;; esac
    _loc=""
    while IFS= read -r _l; do
      case "$_l" in [Ll]ocation:*) _loc=${_l#*: }; _loc=${_loc%"$(printf '\r')"} ;; esac
    done < "$T.hdr"
    printf 'Status: %s %s\r\n' "$_code" "${_reason%"$(printf '\r')"}"
    if [ "$_code" = 201 ]; then
      printf 'Content-Type: application/sdp\r\n'
      case "$_loc" in /whep/*) printf 'Location: /cgi-bin/whep.cgi?stop=%s\r\n' "${_loc#/whep/}" ;; esac
    else
      printf 'Content-Type: text/plain\r\n'
    fi
    printf 'Cache-Control: no-store\r\n\r\n'
    cat "$T.body"
    ;;
  *)
    reply 405 "Method Not Allowed" text/plain "GET, POST or DELETE"
    ;;
esac
exit 0
