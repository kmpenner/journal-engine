#!/usr/bin/env bash
# Usage: fetch_attachment.sh BODY_FILE OUT_MD
# If the issue body links exactly one GitHub-hosted .docx attachment, download it (size-capped)
# and convert to Markdown with pandoc --sandbox. Only github.com/user-attachments URLs are accepted.
set -euo pipefail
body=$1 out=$2
url=$(grep -oE 'https://github\.com/user-attachments/files/[0-9]+/[A-Za-z0-9._-]+\.docx' "$body" | head -1 || true)
[ -z "$url" ] && exit 1
tmp=$(mktemp -d)
curl -fsSL -H "Authorization: Bearer ${GH_TOKEN:-}" --max-filesize 5242880 --proto '=https' -o "$tmp/in.docx" "$url"
file "$tmp/in.docx" | grep -q 'Microsoft Word\|Zip archive' || { echo "not a docx" >&2; exit 2; }
pandoc --sandbox -f docx -t markdown -o "$out" "$tmp/in.docx"
rm -rf "$tmp"
