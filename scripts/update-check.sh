#!/bin/sh
# update-check.sh — Secure HTTPS check for new releases on GitHub.
#   update-check.sh [--force]   at most once a day (UPDATE_CHECK=1, v3/autorun-linux66.sh), or now (Settings -> Check for update)
# Writes /tmp/update_status.json, one line (statelib.cgi reads it with a case match):
#   {"update_available":0|1,"latest_version":TAG,"current_version":…,"last_check":EPOCH
#    [,"asset_url":URL,"asset_size":BYTES][,"release_url":URL]}
# asset_url (roadmap 3.5.0 R3, one-click update): the web update package tc100-<version>-update.tar of THAT release, kept
# only when it is exactly https://github.com/morgeek/TECKIN-TC100-Anyka-AK3918/releases/download/<tag>/tc100-<version>-update.tar
# (the repository is fixed in the firmware, owner's decision of 2026-12-07; a fork needs an SD or manual update).
# update.cgi cmd=fetch checks the same again before it downloads anything, and the package signature decides in the end.
# A release without that asset (the CI publishes tc100-<version>-update-unsigned.tar, the owner's signing step adds the
# canonical name, R4c) is not offered: update_available 0 and latest_version = the current version.

VERSION_FILE="/mnt/VERSION"
CACHE_FILE="/tmp/update_status.json"
CACHE_TTL=86400 # 24 hours
# the curl of the flash image gets its CA bundle from CURL_CA_BUNDLE (v3/autorun-linux66.sh)
CACERT="${CURL_CA_BUNDLE:-}"
REPO="morgeek/TECKIN-TC100-Anyka-AK3918"
GITHUB_API="https://api.github.com/repos/$REPO/releases/latest"
# the only place a one-click update may come from (update.cgi has the same constant: keep the two in step)
OTA_PREFIX="https://github.com/$REPO/releases/download/"

CURL="/mnt/bin/curl"
# the GitHub answer is read with scripts/jsonflat.awk (audit 2026-11-06 S1: no jq in the flash image any more)
JSONFLAT="${JSONFLAT:-/mnt/scripts/jsonflat.awk}"

# ver_older A B: 0 when version A is older than B (3.2.3-rc2 < 3.2.3, 3.4.0-rc1 < 3.4.0, rc2 < rc10, 3.9 < 3.10).
# Same logic as ver_older in www/cgi-bin/update.cgi (keep the two in step; tests/test_update_check_ver.py runs both),
# plus the optional "v" prefix of a GitHub tag. A release is newer than its own -rcN, an -rcN newer than any -devN.
ver_older() {
    awk -v a="$1" -v b="$2" 'function key(v,   base, rc, n, p) {
        base = v; sub(/^v/, "", base); sub(/-.*/, "", base); n = split(base, p, ".")
        rc = 999999; if (match(v, /-rc[0-9]+/)) rc = 500000 + substr(v, RSTART + 3, RLENGTH - 3)
        else if (match(v, /-dev[0-9]*/)) rc = substr(v, RSTART + 4, RLENGTH - 4) + 0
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
case "$CURRENT_VERSION" in *[!0-9A-Za-z._-]*) CURRENT_VERSION="v0.0.0" ;; esac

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
# a tag goes into JSON and into a URL: letters, digits, dot, dash and underscore only
case "$LATEST_TAG" in *[!0-9A-Za-z._-]*|*..*) exit 1 ;; esac

# 5. Compare and Save Status
UPDATE_AVAILABLE=0
if is_newer "$CURRENT_VERSION" "$LATEST_TAG"; then
    UPDATE_AVAILABLE=1
fi

# 6. The web update package of this release (one-click update): detect F7 A/B vs F6 flash layout so F7 cameras
# fetch tc100-<ver>-f7-update.tar and F6 cameras fetch tc100-<ver>-update.tar; the URL must match the fixed repo.
_f7_has() { for _d in "${MTD_SYS:-/sys/class/mtd}"/mtd[0-9]*; do case "$_d" in *ro) continue ;; esac; [ -r "$_d/name" ] && [ "$(cat "$_d/name" 2>/dev/null)" = "$1" ] && return 0; done; return 1; }
_pkg_sfx="-update.tar"
_f7_has stack_a && _f7_has stack_b && _pkg_sfx="-f7-update.tar"
_ver=${LATEST_TAG#v}
_name="tc100-$_ver$_pkg_sfx"
_want="$OTA_PREFIX$LATEST_TAG/$_name"
_extra=""
_asset=$(printf '%s' "$_response" | LC_ALL=C awk -f "$JSONFLAT" 2>/dev/null | awk -F '\t' -v name="$_name" '
    $1 ~ /^\.assets\[[0-9]+\]\.(name|browser_download_url|size)$/ {
        i = $1; sub(/^\.assets\[/, "", i); sub(/\].*/, "", i); k = $1; sub(/^.*\]\./, "", k); v[i, k] = $3; seen[i] = 1 }
    $1 == ".html_url" { rel = $3 }
    END { for (i in seen) if (v[i, "name"] == name) { print v[i, "browser_download_url"] "\t" v[i, "size"]; break }
          print "REL\t" rel }')
_url=$(printf '%s\n' "$_asset" | awk -F '\t' '$1 != "REL" { print $1; exit }')
_size=$(printf '%s\n' "$_asset" | awk -F '\t' '$1 != "REL" { print $2; exit }')
_rel=$(printf '%s\n' "$_asset" | awk -F '\t' '$1 == "REL" { print $2; exit }')
case "$_size" in ''|*[!0-9]*) _size=0 ;; esac
if [ "$_url" = "$_want" ] && [ "$_size" -gt 0 ]; then
    _extra=",\"asset_url\":\"$_url\",\"asset_size\":$_size"
    case "$_rel" in "https://github.com/$REPO/releases/"*) case "$_rel" in *[!0-9A-Za-z._/:-]*) ;; *) _extra="$_extra,\"release_url\":\"$_rel\"" ;; esac ;; esac
else
    # [sign-release] R4c: the CI publishes tc100-<version>-update-unsigned.tar; tc100-<version>-update.tar only exists
    # once the owner has signed it (scripts/sign-release.sh). Until then the release is not offered at all: the camera
    # reports its own version as the latest (no "update available", no "package refused" for the users)
    UPDATE_AVAILABLE=0
    LATEST_TAG=$CURRENT_VERSION
fi

# Output JSON to cache file (whole, then renamed: a reader never sees half a line)
printf '{"update_available":%s,"latest_version":"%s","current_version":"%s","last_check":%s%s}\n' \
    "$UPDATE_AVAILABLE" "$LATEST_TAG" "$CURRENT_VERSION" "$(date +%s)" "$_extra" > "$CACHE_FILE.$$" &&
    mv -f "$CACHE_FILE.$$" "$CACHE_FILE"

exit 0
