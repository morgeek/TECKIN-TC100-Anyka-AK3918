#!/bin/sh
# httpscert_admin.cgi: the HTTPS certificate card of Settings -> Security (P36-01).
#   GET                      the certificate in use: subject, issuer, validity, SHA-256, imported or the camera's own
#   POST ?action=install     body = PEM certificate chain (leaf first) + PEM private key, one text, at most 32 KB
#   POST ?action=revert      back to the camera's own certificate
# The upload goes from standard input straight to `tc100-httpsd --install-cert - DIR`, which validates it (parse, key
# matches the leaf, not expired, server key usage, RSA 2048-4096 / EC P-256 / P-384, at most 5 certificates) and installs
# the pair atomically (https-cert-custom.pem 0644, https-key-custom.pem 0600): no temporary copy of the key, nothing of
# it in a variable, in the answer or in a log. The helper's `key=value` answer holds certificate facts only.
# The daemon is restarted after the answer (it reads the files at start and then drops root); the settings folder is
# saved to the flash slots by cfg-persist like every other file there.
FUNC_CGI_SKIP_BODY=1
export FUNC_CGI_SKIP_BODY
if [ -r /mnt/www/cgi-bin/func.cgi ]; then
  . /mnt/www/cgi-bin/func.cgi
else
  . "${0%/*}/func.cgi"
fi

CERTDIR="${HTTPSD_CERTDIR:-/mnt/config}"
BIN="${HTTPSD_BIN:-/mnt/ext/bin/tc100-httpsd}"
[ -x "$BIN" ] || BIN="/usr/bin/tc100-httpsd"
SVC="${HTTPSD_SERVICE:-/mnt/controlscripts/https-server}"
CUSTOM_CERT="$CERTDIR/https-cert-custom.pem"
CUSTOM_KEY="$CERTDIR/https-key-custom.pem"
OWN_CERT="$CERTDIR/https-cert.pem"
MAX_BODY=32768

hdr() {
  printf 'Content-Type: application/json\r\nCache-Control: no-store, no-cache\r\nPragma: no-cache\r\n\r\n'
}

fail() {
  hdr
  printf '{"ok":false,"code":"%s","error":"%s"}\n' "$1" "$(json_escape "$2")"
  exit 0
}

# the helper's key=value lines -> c_<key> variables (only the known keys; the values never reach a shell)
c_subject=""; c_issuer=""; c_not_before=""; c_not_after=""; c_sha256=""; c_self_signed=0; c_key=""; c_chain=0
c_days_left=""; c_expired=0; c_error=""; c_message=""; c_warn=""
read_facts() {
  while IFS='=' read -r _k _v; do
    case "$_k" in
      subject) c_subject=$_v ;; issuer) c_issuer=$_v ;; not_before) c_not_before=$_v ;; not_after) c_not_after=$_v ;;
      sha256) c_sha256=$_v ;; key) c_key=$_v ;; error) c_error=$_v ;; message) c_message=$_v ;;
      self_signed) case "$_v" in 1) c_self_signed=1 ;; *) c_self_signed=0 ;; esac ;;
      expired) case "$_v" in 1) c_expired=1 ;; *) c_expired=0 ;; esac ;;
      chain) case "$_v" in ''|*[!0-9]*) ;; *) c_chain=$_v ;; esac ;;
      days_left) case "$_v" in ''|*[!0-9-]*) ;; *) c_days_left=$_v ;; esac ;;
      warn) case "$_v" in *[!A-Z_]*) ;; *) c_warn="${c_warn:+$c_warn,}$_v" ;; esac ;;
    esac
  done
}

cert_json() {
  printf '{"subject":"%s","issuer":"%s","not_before":"%s","not_after":"%s","sha256":"%s","self_signed":%s,"key":"%s","chain":%s,"days_left":%s,"expired":%s}' \
    "$(json_escape "$c_subject")" "$(json_escape "$c_issuer")" "$(json_escape "$c_not_before")" "$(json_escape "$c_not_after")" \
    "$(json_escape "$c_sha256")" "$c_self_signed" "$(json_escape "$c_key")" "$c_chain" "${c_days_left:-null}" "$c_expired"
}

# detached from the answer: the restart cuts the connection that carries it, then the settings are saved to the flash
after_change() {
  (
    sleep 2
    [ -f "$SVC" ] && sh "$SVC" restart
    _cp="${CFG_PERSIST_SH:-/mnt/v3/linux66-sd/cfg-persist}"
    if [ -f "$_cp" ] && [ -f "${CFG_PERSIST_SIG:-/tmp/cfg-persist.sig}" ]; then
      CFG="$CERTDIR" sh "$_cp" flush
    fi
  ) </dev/null >/dev/null 2>&1 &
}

action="${F_action:-}"
if [ -z "$action" ]; then
  # no func.cgi form parse here (FUNC_CGI_SKIP_BODY): the action is in the query string
  case "${QUERY_STRING:-}" in *action=install*) action=install ;; *action=revert*) action=revert ;; *) action=status ;; esac
fi

case "$action" in
  status)
    if [ -f "$CUSTOM_CERT" ]; then
      custom=1; src="$CUSTOM_CERT"
    else
      custom=0; src="$OWN_CERT"
    fi
    if [ -s "$src" ] && [ -x "$BIN" ]; then
      read_facts <<EOF2
$("$BIN" --cert-info "$src" 2>/dev/null)
EOF2
    fi
    hdr
    if [ -n "$c_subject" ] || [ -n "$c_sha256" ]; then
      _soon=0
      [ "$custom" = 1 ] && [ -n "$c_days_left" ] && [ "$c_days_left" -le 30 ] && _soon=1
      printf '{"ok":true,"custom":%s,"expiring":%s,"cert":%s}\n' "$custom" "$_soon" "$(cert_json)"
    else
      printf '{"ok":true,"custom":%s,"expiring":0,"cert":null}\n' "$custom"
    fi
    ;;
  install)
    mutation_guard
    rate_limit_check 6 60
    [ -x "$BIN" ] || fail "SERVICE_UNAVAILABLE" "tc100-httpsd is not installed"
    case "${CONTENT_LENGTH:-0}" in ''|*[!0-9]*) fail "INVALID_REQUEST" "Content-Length is missing" ;; esac
    [ "${CONTENT_LENGTH:-0}" -gt 0 ] || fail "EMPTY" "nothing to import"
    [ "${CONTENT_LENGTH:-0}" -le "$MAX_BODY" ] || fail "TOO_LARGE" "the upload is larger than 32 KB"
    [ -d "$CERTDIR" ] || fail "WRITE_FAILED" "the settings folder is missing"
    _out=$("$BIN" --install-cert - "$CERTDIR" 2>/dev/null)
    _rc=$?
    read_facts <<EOF2
$_out
EOF2
    if [ "$_rc" != 0 ]; then
      fail "${c_error:-REFUSED}" "${c_message:-the certificate was refused}"
    fi
    audit_log_event "https_cert_import" "sha256=$c_sha256"
    after_change
    hdr
    printf '{"ok":true,"custom":1,"restart":1,"warn":"%s","cert":%s}\n' "$c_warn" "$(cert_json)"
    ;;
  revert)
    mutation_guard
    rate_limit_check 6 60
    # the certificate first: without it the pair is not used, whatever happens to the key
    rm -f "$CUSTOM_CERT" "$CUSTOM_CERT.new" 2>/dev/null
    rm -f "$CUSTOM_KEY" "$CUSTOM_KEY.new" 2>/dev/null
    if [ -e "$CUSTOM_CERT" ] || [ -e "$CUSTOM_KEY" ]; then
      fail "WRITE_FAILED" "the imported certificate could not be removed"
    fi
    audit_log_event "https_cert_revert" ""
    after_change
    hdr
    printf '{"ok":true,"custom":0,"restart":1}\n'
    ;;
  *)
    fail "INVALID_VALUE" "action must be status, install or revert"
    ;;
esac
exit 0
