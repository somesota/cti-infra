#!/usr/bin/env bash
# Compile MODULES_DIR/yara into yara-compiled/rules.yarc with the karton-yara image, then restart the service.
# Usage: scripts/compile-yara.sh [--dry-run]        (--dry-run: compile and check, install nothing)
# A broken lab rule file (yara/<LAB_ORG>/) stops everything before the running rules are touched.
# If the service is not healthy with the new file, the previous file is put back and the service restarted.
# Exit: 0 installed (or dry-run ok), 1 refused or rolled back, 2 usage or missing setting.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

dry_run=0
[ "${1:-}" = "--dry-run" ] && dry_run=1
[ -f .env ] || { echo "missing .env: run 'make env'" >&2; exit 2; }
# Read the resolved settings once from Compose (the single source of truth for paths and image names).
read -r modules_dir lab_org image compiled_dir < <(docker compose --profile reporter config --format json | python3 -I -c '
import json, sys
services = json.load(sys.stdin)["services"]
extractor, yara = services["karton-config-extractor"], services["karton-yara"]
print(extractor["volumes"][0]["source"].rsplit("/extractors", 1)[0],
      extractor["environment"]["CONFIG_EXTRACTOR_DIRS"].rsplit("/", 1)[1],
      yara["image"], yara["volumes"][0]["source"])')
[ -d "$modules_dir/yara" ] || { echo "no rules folder: $modules_dir/yara" >&2; exit 2; }
work="$(mktemp -d)"; trap 'rm -rf "$work"' EXIT
chmod 777 "$work"                                   # the image runs as uid 65534
echo "compiling $modules_dir/yara with $image"
docker run --rm --network none --read-only --tmpfs /tmp --user 65534:65534 --cap-drop ALL \
  --security-opt no-new-privileges:true --memory 2g --workdir /tmp \
  -v "$modules_dir/yara:/rules:ro" -v "$PWD/config:/config:ro" -v "$PWD/scripts:/scripts:ro" -v "$work:/out" \
  --entrypoint python "$image" -B /scripts/compile_yara.py /rules /out/rules.yarc /config/excluded-rules.txt "$lab_org" \
  || { echo "REFUSED: the running rules are unchanged" >&2; exit 1; }
[ "$dry_run" -eq 1 ] && { echo "dry-run: nothing installed"; exit 0; }

mkdir -p "$compiled_dir"
previous=""
if [ -f "$compiled_dir/rules.yarc" ]; then
  previous="$compiled_dir/rules.yarc.previous"
  cp -p "$compiled_dir/rules.yarc" "$previous"
fi
install -m 644 "$work/rules.yarc" "$compiled_dir/rules.yarc.new"
mv "$compiled_dir/rules.yarc.new" "$compiled_dir/rules.yarc"      # atomic on the same filesystem

if ! docker compose --profile reporter ps --status running --quiet karton-yara | grep -q .; then
  echo "installed $compiled_dir/rules.yarc (karton-yara is not running: nothing restarted)"; exit 0
fi
if docker compose --profile reporter up -d --no-deps --force-recreate --wait karton-yara; then
  docker compose --profile reporter logs --tail 6 --no-log-prefix karton-yara
  echo "installed and loaded; previous file kept as rules.yarc.previous"
  exit 0
fi
echo "karton-yara is not healthy with the new rules" >&2
if [ -n "$previous" ]; then
  mv "$previous" "$compiled_dir/rules.yarc"
  docker compose --profile reporter up -d --no-deps --force-recreate --wait karton-yara \
    && echo "ROLLED BACK to the previous rules" >&2 || echo "ROLLBACK FAILED: see 'make logs'" >&2
fi
exit 1
