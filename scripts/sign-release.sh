#!/bin/sh
# sign-release.sh TAG: sign the update package of a GitHub release, in one command, on the owner's machine
# (docs/linux-port/upgrade-3.2/sign.md, a-faire-implementeur.md R4c). Run it once the CI has published the release:
#   sh scripts/sign-release.sh v3.5.0
# It downloads tc100-<version>-update-unsigned.tar and SHA256SUMS.txt (gh), checks the sum, signs with the private key
# found in ~/.tc100-keys/ (or ~/tc100-keys/; TC100_SIGN_KEY=<file or folder> or --key to choose), verifies the signature
# as the camera does with v3/install/update-keys/, uploads the result as tc100-<version>-update.tar (the name the
# cameras look for) and updates SHA256SUMS.txt / MD5SUMS.txt of the release. Ends with "signed, key <id>, ready".
# Running it again does nothing ("already signed"). Needs python3, a C compiler and gh logged in (gh auth login).
# The private key is read by the local signing tool only: never printed, copied or uploaded.
[ $# -ge 1 ] || { echo "usage: sh scripts/sign-release.sh TAG [--key FILE_OR_DIR] [--repo OWNER/NAME] [--force]" >&2; exit 2; }
command -v python3 >/dev/null 2>&1 || { echo "python3 is needed" >&2; exit 2; }
exec python3 "$(cd "$(dirname "$0")" && pwd)/sign_update.py" release "$@"
