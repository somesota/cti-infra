#!/usr/bin/env bash
# Make the extractors and unpackers of MODULES_DIR live: recreate the two services and report what they loaded.
# Usage: scripts/reload-modules.sh
# The modules are mounted read-only and loaded at start, so a reload is a recreate. A service is healthy once its modules
# are loaded; a module that cannot be loaded stops it, and the library's error is in its log.
# Exit: 0 both healthy, 1 otherwise.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
compose=(docker compose --profile reporter)
services=(karton-config-extractor karton-unpacker)

"${compose[@]}" up -d --no-deps --force-recreate --wait "${services[@]}" \
  || { echo "a service did not load its modules. Its last log lines:" >&2; "${compose[@]}" logs --no-log-prefix --tail 15 "${services[@]}" >&2; exit 1; }

for service in "${services[@]}"; do
  echo "== $service"
  "${compose[@]}" logs --no-log-prefix --since 10m "$service" | grep -E " ready, role " | tail -1 | sed 's/^.*ready, role /  role /; s/: /:\n    /; s/, /\n    /g'
done
