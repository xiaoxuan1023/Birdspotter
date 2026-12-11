#!/usr/bin/env bash
# Download an eBird Basic Dataset archive with the recipient's approved HTTPS URL.
set -euo pipefail

if [[ $# -ne 1 ]]; then
    printf 'Usage: bash fetch_ebd.sh /path/to/ebd_US_release.tar\n' >&2
    exit 2
fi

archive=$1
partial=$archive.partial
if [[ -e "$archive" || -L "$archive" || -L "$partial" ]]; then
    printf 'Choose an unused archive path.\n' >&2
    exit 1
fi
mkdir -p -- "$(dirname -- "$archive")"

printf 'Paste the approved eBird HTTPS download link (hidden): ' >&2
IFS= read -r -s download_url
printf '\n' >&2
if [[ "$download_url" != https://* || "$download_url" == *\"* || "$download_url" == *\\* || "$download_url" == *$'\r'* ]]; then
    printf 'Expected a single HTTPS link from eBird.\n' >&2
    exit 2
fi

# Supply the signed URL over stdin so it stays out of the argument list and shell history.
printf 'url = "%s"\n' "$download_url" |
    curl --config - --proto '=https' --proto-redir '=https' --location --fail --silent --show-error \
        --retry 3 --continue-at - --output "$partial"
unset download_url
mv -n -- "$partial" "$archive"
if [[ -e "$partial" ]]; then
    printf 'The destination appeared during download. The completed download remains at %s.\n' "$partial" >&2
    exit 1
fi
printf 'Saved %s\n' "$archive"
