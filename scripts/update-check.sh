#!/bin/sh
# update-check.sh — Secure HTTPS check for new releases on GitHub.

VERSION_FILE="/mnt/VERSION"
CACHE_FILE="/tmp/update_status.json"
CACHE_TTL=86400 # 24 hours
# the curl of the flash image gets its CA bundle from CURL_CA_BUNDLE (v3/autorun-linux66.sh)
CACERT="${CURL_CA_BUNDLE:-}"
REPO="morgeek/TECKIN-TC100-Anyka-AK3918"
GITHUB_API="https://api.github.com/repos/$REPO/releases/latest"

CURL="/mnt/bin/curl"
# the GitHub answer is read with scripts/jsonflat.awk (audit 2026-11-06 S1: no jq in the flash image any more)
JSONFLAT="${JSONFLAT:-/mnt/scripts/jsonflat.awk}"

# ver_older A B: 0 when version A is older than B (3.2.3-rc2 < 3.2.3, 3.4.0-rc1 < 3.4.0, rc2 < rc10, 3.9 < 3.10).
# Same logic as ver_older in www/cgi-bin/update.cgi (keep the two in step; tests/test_update_check_ver.py runs both),
# plus the optional "v" prefix of a GitHub tag. A release is newer than its own -rcN.
ver_older() {
    awk -v a="$1" -v b="$2" 'function key(v,   base, rc, n, p) {
        base = v; sub(/^v/, "", base); sub(/-.*/, "", base); n = split(base, p, ".")
        rc = 999999; if (match(v, /-rc[0-9]+/)) rc = substr(v, RSTART + 3, RLENGTH - 3) + 0
        return sprintf("%06d%06d%06d%06d", p[1], p[2], p[3], rc) }
        BEGIN { exit !(key(a) < key(b)) }'
}

is_newer() {
    ver_older "$1" "$2"
}

# 1. Check if check is forced or cache is expired
if [ -f "$CACHE_FILE" ]; then
    _now=$(date +%s)
    _stat=$(stat -c %Y "$CACHE_FILE")
    _age=$((_now - _stat))
    if [ "$_age" -lt "$CACHE_TTL" ] && [ "$1" != "--force" ]; then
        exit 0
    fi
fi

# 2. Identify current version
if [ -f "$VERSION_FILE" ]; then
    CURRENT_VERSION=$(awk '{ gsub(/[ \r]/, ""); print; exit }' "$VERSION_FILE")
else
    # Fallback if VERSION file is missing
    CURRENT_VERSION="v0.0.0"
fi

# 3. Fetch latest release from GitHub
# We use a custom User-Agent as required by GitHub API.
# We use --cacert for secure, verified HTTPS connectivity.
_response=$( "$CURL" -s --connect-timeout 5 --max-time 15 -H "User-Agent: Elite-TC100-Updater" \
             ${CACERT:+--cacert "$CACERT"} \
             "$GITHUB_API" 2>/dev/null )

if [ $? -ne 0 ] || [ -z "$_response" ]; then
    # Silent failure to avoid bothering isolated users
    exit 1
fi

# 4. Parse tag_name
LATEST_TAG=$(printf '%s' "$_response" | LC_ALL=C awk -f "$JSONFLAT" 2>/dev/null | awk -F '\t' '$1 == ".tag_name" { print $3; exit }')

if [ -z "$LATEST_TAG" ] || [ "$LATEST_TAG" = "null" ]; then
    exit 1
fi

# 5. Compare and Save Status
UPDATE_AVAILABLE=0
if is_newer "$CURRENT_VERSION" "$LATEST_TAG"; then
    UPDATE_AVAILABLE=1
fi

# Output JSON to cache file
printf '{"update_available":%s,"latest_version":"%s","current_version":"%s","last_check":%s}\n' \
    "$UPDATE_AVAILABLE" "$LATEST_TAG" "$CURRENT_VERSION" "$(date +%s)" > "$CACHE_FILE"

exit 0
