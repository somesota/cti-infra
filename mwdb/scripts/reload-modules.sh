#!/usr/bin/env bash
# Make the extractors and unpackers of MODULES_DIR live: recreate the service and report what it loaded.
# Usage: scripts/reload-modules.sh
# The modules are mounted read-only and loaded at start, so a reload is a recreate. The service is healthy once its modules
# are loaded; a module that cannot be loaded stops it, and the library's error is in its log.
# Exit: 0 healthy, 1 otherwise.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
compose=(docker compose --profile reporter)
services=(karton-config-extractor)

"${compose[@]}" up -d --no-deps --force-recreate --wait "${services[@]}" \
  || { echo "the service did not load its modules. Its last log lines:" >&2; "${compose[@]}" logs --no-log-prefix --tail 15 "${services[@]}" >&2; exit 1; }

for service in "${services[@]}"; do
  echo "== $service"
  "${compose[@]}" logs --no-log-prefix --since 10m "$service" | grep -E " ready, [0-9]+ module" | tail -1 | sed 's/^.*ready, /  /; s/: /:\n    /; s/, /\n    /g'
done
