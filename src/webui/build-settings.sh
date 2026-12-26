#!/bin/sh
# Build www/settings.html from src/webui/settings/[0-9][0-9]-*.html, concatenated in name order
# (3.6.0 Step 3 / REF-03: one source file per tab and script section, while serving one single
# settings.html file on the camera). Edit the parts, run this, commit both.
#   src/webui/build-settings.sh [--check]
set -eu
root=$(cd "$(dirname "$0")/../.." && pwd)
out="$root/www/settings.html"
tmp=$(mktemp -d)/settings.html; trap 'rm -rf "${tmp%/*}"' EXIT
cat "$root"/src/webui/settings/[0-9][0-9]-*.html > "$tmp"
if [ "${1:-}" = --check ]; then
  cmp -s "$tmp" "$out" || { echo "www/settings.html is not built from src/webui/settings (run src/webui/build-settings.sh)" >&2; exit 1; }
  exit 0
fi
cp "$tmp" "$out"
echo "$out: $(wc -l < "$out") lines"
