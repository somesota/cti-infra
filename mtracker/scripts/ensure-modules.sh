#!/usr/bin/env bash
# Create the content folder (MODULES_DIR) and its __init__.py with an empty module list, when they are missing.
# Usage: scripts/ensure-modules.sh
# It only creates what is missing: nothing is changed or removed. Safe to run again.
# Exit: 0 the folder is usable, 2 missing setting.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
[ -f .env ] || { echo "missing .env: run 'make env'" >&2; exit 2; }
# The resolved path comes from Compose, the single source of truth for paths.
modules_dir=$(docker compose config --format json | python3 -I -c '
import json, sys
volumes = json.load(sys.stdin)["services"]["mtracker-web"]["volumes"]
print(next(volume["source"] for volume in volumes if volume["target"] == "/modules"))')
[ -d "$modules_dir" ] || { mkdir -p "$modules_dir"; echo "created  $modules_dir"; }
if [ ! -f "$modules_dir/__init__.py" ]; then
  printf '%s\n' '"""Tracker modules of this stack: family name -> module class (README, section 2.3)."""' \
    'trackers = {}' > "$modules_dir/__init__.py"
  echo "created  $modules_dir/__init__.py (no module)"
fi
echo "modules  $modules_dir"
