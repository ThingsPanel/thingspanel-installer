#!/bin/sh
# ThingsPanel All-in-One — bootstrap installer (POSIX sh)
#
# This wrapper exists so the recommended command works:
#   curl -fsSL https://install.thingspanel.io/install.sh | sh
#
# It downloads the real Bash installer and executes it with bash.
set -eu

export RAW_BASE=${RAW_BASE:-https://install.thingspanel.io}

# Use the same published installer as the user-facing entry point.
URL1="$RAW_BASE/install.bash"

download_https_with_retry() {
  url=$1
  destination=$2
  case "$url" in
    https://*) ;;
    *) echo "[ERROR] installer downloads require HTTPS." >&2; return 1 ;;
  esac

  attempt=1
  while [ "$attempt" -le 5 ]; do
    partial="${destination}.part"
    rm -f "$partial"
    if command -v curl >/dev/null 2>&1; then
      if curl -fsSL --proto '=https' --proto-redir '=https' --connect-timeout 15 --max-time 180 "$url" -o "$partial" && [ -s "$partial" ]; then
        mv -f "$partial" "$destination"
        return 0
      fi
    elif command -v wget >/dev/null 2>&1; then
      if wget -q --https-only --tries=1 --timeout=30 -O "$partial" "$url" && [ -s "$partial" ]; then
        mv -f "$partial" "$destination"
        return 0
      fi
    else
      echo "[ERROR] curl or wget is required to download installer." >&2
      return 1
    fi
    rm -f "$partial"
    if [ "$attempt" -lt 5 ]; then
      delay=$((attempt * 2))
      echo "[WARN] Download attempt $attempt failed; retrying in ${delay}s..." >&2
      sleep "$delay"
    fi
    attempt=$((attempt + 1))
  done
  echo "[ERROR] Could not download installer after 5 attempts: $url" >&2
  return 1
}

if ! command -v bash >/dev/null 2>&1; then
  echo "[ERROR] bash is required. Please install bash and re-run." >&2
  exit 1
fi

script=$(mktemp "${TMPDIR:-/tmp}/thingspanel-install.XXXXXX")
trap 'rm -f "$script"' 0
download_https_with_retry "$URL1" "$script"
bash < "$script"
