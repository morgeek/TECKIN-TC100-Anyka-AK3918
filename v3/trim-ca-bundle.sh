#!/bin/sh
# trim-ca-bundle.sh (flash item F5): keep the major public root CAs needed by
# camera integrations (GitHub, Telegram, ntfy, Pushover, Let's Encrypt, Google,
# Cloudflare, DigiCert, GlobalSign, Sectigo/USERTrust/Comodo, Amazon, GoDaddy,
# Starfield, Entrust, SSL.com, ZeroSSL, Microsoft, QuoVadis, Buypass) and drop
# regional/niche roots from the Buildroot Mozilla CA bundle (~220 KB -> ~55 KB).
#
# Usage: sh v3/trim-ca-bundle.sh INPUT_PEM OUTPUT_PEM
# Set CA_BUNDLE_FULL=1 to keep the full bundle unmodified.
set -eu

IN="${1:-}"
OUT="${2:-}"
[ -r "$IN" ] && [ -n "$OUT" ] || { echo "usage: $0 INPUT_PEM OUTPUT_PEM" >&2; exit 2; }

if [ "${CA_BUNDLE_FULL:-0}" = 1 ] || ! command -v openssl >/dev/null 2>&1; then
	cp -L "$IN" "$OUT"
	exit 0
fi

# Case-insensitive ERE matching Subject CN/O of major global root CAs
KEEP_RE='ISRG Root|Let.?s Encrypt|DigiCert|Baltimore CyberTrust|GlobalSign|Google Trust Services|GTS Root|Sectigo|USERTrust|COMODO|AAA Certificate Services|Amazon Root|Starfield|Go Daddy|GoDaddy|Entrust|SSL\.com|Cloudflare|QuoVadis|Buypass|ZeroSSL|Microsoft|Baltimore|AffirmTrust|IdenTrust|DST Root|GeoTrust|VeriSign|thawte'

TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT

# Split PEM bundle into individual certificate files
awk -v dir="$TMP" '
	/-----BEGIN CERTIFICATE-----/ { n++; f = sprintf("%s/%04d.pem", dir, n); in_c = 1 }
	in_c { print > f }
	/-----END CERTIFICATE-----/ { close(f); in_c = 0 }
' "$IN"

: > "$TMP/out.pem"
total=0
kept=0
for f in "$TMP"/[0-9][0-9][0-9][0-9].pem; do
	[ -f "$f" ] || continue
	total=$((total + 1))
	subj=$(openssl x509 -noout -subject -in "$f" 2>/dev/null || true)
	if printf '%s\n' "$subj" | grep -qiE "$KEEP_RE"; then
		cat "$f" >> "$TMP/out.pem"
		kept=$((kept + 1))
	fi
done

# Safety net: if fewer than 15 roots matched (unexpected format), keep full bundle
if [ "$kept" -lt 15 ]; then
	echo "trim-ca-bundle: only $kept/$total roots matched; keeping full bundle" >&2
	cp -L "$IN" "$OUT"
	exit 0
fi

cp "$TMP/out.pem" "$OUT"
sz_in=$(wc -c < "$IN")
sz_out=$(wc -c < "$OUT")
echo "trim-ca-bundle: kept $kept/$total root CAs ($sz_in -> $sz_out bytes)"
