#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
python3.11 -m venv .venv
.venv/bin/python -m pip install --dry-run -r requirements.txt
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip check
asset=assets/hand_landmarker.task
hash=fbc2a30080c3c557093b5ddfc334698132eb341044ccee322ccf8bcf3607cde1
if ! echo "$hash  $asset" | sha256sum -c --status; then
  tmp=$(mktemp assets/landmarker.XXXXXX)
  trap 'rm -f "$tmp"' EXIT
  curl --fail --location --retry 2 https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task -o "$tmp"
  echo "$hash  $tmp" | sha256sum -c
  mv "$tmp" "$asset"
fi
.venv/bin/python -m src.pilot
