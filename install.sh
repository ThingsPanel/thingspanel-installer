#!/bin/sh
# ThingsPanel All-in-One — bootstrap installer (POSIX sh)
#
# This wrapper exists so the recommended command works:
#   curl -fsSL https://install.thingspanel.io/install.sh | sh
#
# It downloads the real Bash installer and executes it with bash.
set -eu

RAW_BASE=${RAW_BASE:-https://install.thingspanel.io}

# Use the same published installer as the user-facing entry point.
URL1="$RAW_BASE/install.bash"

if ! command -v bash >/dev/null 2>&1; then
  echo "[ERROR] bash is required. Please install bash and re-run." >&2
  exit 1
fi

script=$(mktemp "${TMPDIR:-/tmp}/thingspanel-install.XXXXXX")
trap 'rm -f "$script"' 0
if command -v curl >/dev/null 2>&1; then
  curl -fsSL --retry 4 --connect-timeout 15 --max-time 180 "$URL1" -o "$script"
elif command -v wget >/dev/null 2>&1; then
  wget -q --tries=5 --timeout=30 -O "$script" "$URL1"
else
  echo "[ERROR] curl or wget is required to download installer." >&2
  exit 1
fi
bash < "$script"
