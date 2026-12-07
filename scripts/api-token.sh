#!/bin/sh
# Read-only API token (roadmap 3.5.0 R3, test-queue APITOKEN-01). Sourced, never run: scripts/action.d/system.sh
# (set_api_token, security_status).
# The token lets dashboards and scripts read /cgi-bin/metrics.cgi, /cgi-bin/currentpic.cgi and the read commands of
# /cgi-bin/state.cgi with "Authorization: Bearer <token>", without the admin password; httpfront checks it
# (src/httpfront/bearer.h). Off while the hash file does not exist (the default).
# The token is made here from 32 bytes of /dev/urandom (64 hex digits), printed once for the admin, and never stored:
# the file keeps only its SHA-256 (64 hex digits and a newline), mode 600 (also in SECRET_FILES of
# scripts/secret-modes.sh). The file is not a *.conf, so the support bundle (*.conf only) never takes it, and the
# settings export (config_exchange.cgi) has no row for it. It is kept across reboots by cfg-persist like every file of
# the settings folder; a factory reset erases it.
API_TOKEN_FILE="${TC100_API_TOKEN_FILE:-${TC100_CONFIG_DIR:-/mnt/config}/api-token.hash}"

# api_token_hex64 VALUE: VALUE is 64 lower-case hex digits
api_token_hex64() {
  case "$1" in *[!0-9a-f]*|'') return 1 ;; esac
  [ "${#1}" -eq 64 ]
}

# api_token_enabled: a token exists (the hash file holds a hash)
api_token_enabled() {
  _ate_h=""
  [ -r "$API_TOKEN_FILE" ] && IFS= read -r _ate_h < "$API_TOKEN_FILE" 2>/dev/null
  api_token_hex64 "$_ate_h"
}

# api_token_persist: save the settings folder to the flash slots now (cfg-persist flush, as scripts/reboot-tracker.sh
# does before a reboot) instead of at the next pass of the cfg-persist daemon (up to a minute): a power cut in that window
# would bring a revoked token back after the boot (review 2026-12-07). Flash mode only (the daemon's signature exists),
# nothing when nothing changed; in the background, detached from the CGI's output, so the answer does not wait for the
# flash write (the two slots keep the previous settings if the power goes during it).
api_token_persist() {
  _atp_cp="${CFG_PERSIST_SH:-/mnt/v3/linux66-sd/cfg-persist}"
  [ -f "$_atp_cp" ] && [ -f "${CFG_PERSIST_SIG:-/tmp/cfg-persist.sig}" ] || return 0
  ( CFG="${TC100_CONFIG_DIR:-/mnt/config}" sh "$_atp_cp" flush </dev/null >/dev/null 2>&1 & ) 2>/dev/null
  return 0
}

# api_token_create: a new token replaces the old one (which stops working at once: httpfront reads the file at each
# request). Prints the token on stdout, nothing else; returns 1 (and changes nothing) when it cannot make or save one.
api_token_create() {
  _atc_t=$(head -c 32 /dev/urandom 2>/dev/null | hexdump -v -e '32/1 "%02x"' 2>/dev/null)
  api_token_hex64 "$_atc_t" || _atc_t=$(head -c 32 /dev/urandom 2>/dev/null | od -An -v -tx1 2>/dev/null | tr -d ' \n')
  api_token_hex64 "$_atc_t" || return 1
  _atc_h=$(printf '%s' "$_atc_t" | sha256sum 2>/dev/null)
  _atc_h=${_atc_h%% *}
  api_token_hex64 "$_atc_h" || return 1
  _atc_tmp="$API_TOKEN_FILE.tmp.$$"
  if ! ( umask 077 && printf '%s\n' "$_atc_h" > "$_atc_tmp" ) 2>/dev/null; then rm -f "$_atc_tmp"; return 1; fi
  chmod 600 "$_atc_tmp" 2>/dev/null
  mv -f "$_atc_tmp" "$API_TOKEN_FILE" 2>/dev/null || { rm -f "$_atc_tmp"; return 1; }
  api_token_persist
  printf '%s\n' "$_atc_t"
  _atc_t=""
}

# api_token_revoke: no token any more (every request with the old one gets 401 from then on)
api_token_revoke() {
  rm -f "$API_TOKEN_FILE" "$API_TOKEN_FILE".tmp.* 2>/dev/null
  [ ! -e "$API_TOKEN_FILE" ] || return 1
  api_token_persist
}
