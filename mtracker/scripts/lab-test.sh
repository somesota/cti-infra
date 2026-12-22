#!/usr/bin/env bash
# Prove the chain and the confinement of the tracker on this machine, without MWDB and without any real server.
# Usage: scripts/lab-test.sh
# It starts, in a separate Compose project, the gate, a local SOCKS5 proxy and a fake C2 (profile "lab"), then checks:
#   1. the dummy module of lab/modules reaches the fake C2 through gate -> proxy, and returns what the C2 sent;
#   2. the tracker cannot connect to the fake C2 directly;
#   3. the tracker cannot connect to the internet.
# The project is removed at the end. The real stack, its data and its proxy file are not touched.
# Exit: 0 the three checks passed, 1 one failed.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
export STACK_NAME="${LAB_STACK_NAME:-somesota-mtracker-lab}" PROXIES_FILE=./lab/config/proxies.env MODULES_DIR=./lab/modules
compose=(docker compose --profile lab)
tracker=("${compose[@]}" run --rm --no-deps -T)
# --volumes: this project holds no data, only the empty log volume the one-off tracker containers created.
cleanup() { "${compose[@]}" --profile armed down --remove-orphans --volumes >/dev/null 2>&1 || true; }
trap cleanup EXIT
failed=0
report() { if [ "$1" -eq 0 ]; then echo "PASS  $2"; else echo "FAIL  $2"; failed=1; fi; }

"${compose[@]}" up -d --wait mtracker-gate mtracker-lab-socks mtracker-lab-c2

output=$("${tracker[@]}" mtracker-tracker fetch --proxy zz < lab/config/labdummy.json 2>&1) && status=0 || status=$?
echo "$output" | sed 's/^/      /'
{ [ "$status" -eq 0 ] && grep -q '^status   working' <<<"$output" && grep -q 'lab-c2 command' <<<"$output"; } && ok=0 || ok=1
report "$ok" "the module reached the fake C2 through the gate and the proxy"
"${compose[@]}" logs --no-log-prefix mtracker-lab-socks mtracker-lab-c2 mtracker-gate 2>/dev/null | grep -E 'CONNECT|GET|forwarded' | sed 's/^/      /' || true

c2_address=$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' "$("${compose[@]}" ps -q mtracker-lab-c2)")
connect='import socket, sys
try:
    socket.create_connection((sys.argv[1], int(sys.argv[2])), timeout=4).close()
except OSError as error:
    print("no connection:", error); sys.exit(0)
print("CONNECTED"); sys.exit(1)'
"${tracker[@]}" --entrypoint python mtracker-tracker -c "$connect" "$c2_address" 8080 | sed 's/^/      /'; report "${PIPESTATUS[0]}" "the tracker cannot connect to the fake C2 directly ($c2_address:8080)"
"${tracker[@]}" --entrypoint python mtracker-tracker -c "$connect" 1.1.1.1 443 | sed 's/^/      /'; report "${PIPESTATUS[0]}" "the tracker cannot connect to the internet (1.1.1.1:443)"

[ "$failed" -eq 0 ] && echo "lab test passed" || { echo "lab test FAILED" >&2; exit 1; }
