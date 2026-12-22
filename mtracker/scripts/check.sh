#!/usr/bin/env bash
# Validate the compose file with the current settings and report what the stack still lacks.
# Usage: scripts/check.sh
# Reads no secret value: it only tests that the key line and the proxy lines are filled.
# Exit: 0 the stack can start (warnings may be printed), 1 it cannot.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
docker compose --profile armed --profile lab config --quiet && echo "compose file valid"
network=$(docker compose config --format json | python3 -I -c 'import json, sys; print(json.load(sys.stdin)["networks"]["mwdb"]["name"])')
if docker network inspect "$network" >/dev/null 2>&1; then
  echo "MWDB network $network found"
else
  echo "error: the Docker network $network does not exist: start the MWDB stack (make -C ../mwdb up) or correct MWDB_NETWORK in .env" >&2
  exit 1
fi
grep -Eq '^MWDB_TOKEN=.+' secrets/mwdb.env \
  || echo "warning: secrets/mwdb.env holds no key: mtracker cannot read or write MWDB (README, section 2.1)"
# The proxies are the PROXY_* variables Compose gives the gate: counted by name, no value is read.
proxies=$(docker compose config --format json | python3 -I -c '
import json, re, sys
names = json.load(sys.stdin)["services"]["mtracker-gate"].get("environment", {})
print(sum(1 for name in names if re.match(r"^PROXY_[A-Z]{2}(_[A-Z0-9_]+)?$", name)))')
[ "$proxies" -gt 0 ] && echo "proxy file: $proxies proxy(ies)" \
  || echo "warning: the proxy file holds no proxy: no configuration can be registered and no run can leave (README, section 2.2)"
