#!/usr/bin/env bash
# Stores the CurseForge API key from stdin in .env, readable only by you.
# Only bin/pakku and the export checks load that file.
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
IFS= read -r key || [ -n "${key:-}" ]
key="${key//[$'\r\n\t ']/}"
if [ -z "$key" ]; then
    echo "No key on stdin." >&2
    exit 1
fi
if [[ "$key" == *"'"* ]]; then
    echo "That does not look like a CurseForge key: it contains a quote." >&2
    exit 1
fi
if ! git -C "$root" check-ignore -q .env; then
    echo ".env is not ignored by Git; refusing to write a secret there." >&2
    exit 1
fi

umask 077
tmp="$(mktemp "$root/.env.XXXXXX")"
trap 'rm -f "$tmp"' EXIT
if [ -f "$root/.env" ]; then
    grep -v '^CURSEFORGE_API_KEY=' "$root/.env" > "$tmp" || true
fi
printf "CURSEFORGE_API_KEY='%s'\n" "$key" >> "$tmp"
mv "$tmp" "$root/.env"
echo "Saved the CurseForge key to .env."
