#!/bin/sh
# /mnt/bin/curl, the one name every script calls (flash item F3). Runs the small free client tc100-fetch (src/fetch),
# or the real curl when boot.conf has FETCH_CURL=1 (v3/autorun-linux66.sh writes /tmp/fetch_curl at boot; for an
# immediate effect: touch /tmp/fetch_curl, and rm it to come back). tc100-fetch itself hands over to the real curl
# for what it does not implement (rtsp://, mqtt://, unusual options) and logs the reason once in /tmp/logs/tc100-fetch.log.
# Without tc100-fetch in the image, the real curl runs.
if [ -e /tmp/fetch_curl ] || [ ! -x /mnt/ext/bin/tc100-fetch ]; then exec /mnt/ext/bin/curl "$@"; fi
exec /mnt/ext/bin/tc100-fetch "$@"
