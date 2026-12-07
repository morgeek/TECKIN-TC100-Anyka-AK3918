#!/bin/sh
# /mnt/bin/curl, the one name every script calls (flash item F3): the small free client tc100-fetch (src/fetch).
# curl, libcurl and boot.conf FETCH_CURL left the image in 3.5.0 (roadmap R2, docs/linux-port/upgrade-3.5/mbedtls4.md):
# what tc100-fetch does not implement (rtsp://, mqtt://, unusual options) fails with exit code 2 and is logged once in
# /tmp/logs/tc100-fetch.log. A wrapper, not a link: a FAT card cannot hold links.
exec /mnt/ext/bin/tc100-fetch "$@"
