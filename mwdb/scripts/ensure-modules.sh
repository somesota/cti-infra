#!/usr/bin/env bash
# Create the folders the triage services expect in MODULES_DIR, for the configured LAB_ORG.
# Usage: scripts/ensure-modules.sh
# It only creates missing folders: nothing is changed or removed. Safe to run again.
# Exit: 0 the layout exists, 2 missing setting.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
[ -f .env ] || { echo "missing .env: run 'make env'" >&2; exit 2; }
# The resolved settings come from Compose, the single source of truth for paths.
read -r modules_dir lab_org < <(docker compose --profile reporter config --format json | python3 -I -c '
import json, sys
unpacker = json.load(sys.stdin)["services"]["karton-unpacker"]
print(unpacker["volumes"][0]["source"].rsplit("/unpackers", 1)[0],
      unpacker["environment"]["CONFIG_EXTRACTOR_DIRS"].rsplit("/", 1)[1])')
for folder in "extractors/$lab_org" "unpackers/$lab_org" "yara/$lab_org"; do
  [ -d "$modules_dir/$folder" ] || { mkdir -p "$modules_dir/$folder"; echo "created  $modules_dir/$folder"; }
done
echo "modules  $modules_dir (LAB_ORG=$lab_org)"
