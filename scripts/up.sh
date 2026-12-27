#!/usr/bin/env bash
# Start the isolated testbed stack and wait for health.
# Factors: SIM_BIND=127.0.0.1|0.0.0.0, AUTH_REQUIRED=0|1 (env passthrough).
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

export SIM_BIND="${SIM_BIND:-127.0.0.1}"
export AUTH_REQUIRED="${AUTH_REQUIRED:-0}"

docker compose -f compose/docker-compose.testbed.yml up -d --build

for url in http://10.213.0.20:8088/health http://10.213.0.20:8090/state http://10.213.0.10:8089/health; do
  ok=0
  for _ in $(seq 1 60); do
    if curl -sf --max-time 2 "$url" >/dev/null 2>&1; then ok=1; break; fi
    sleep 1
  done
  if [[ "$ok" != 1 ]]; then
    echo "ERROR: $url never became healthy" >&2
    docker compose -f compose/docker-compose.testbed.yml ps >&2
    exit 1
  fi
done
echo "stack healthy (SIM_BIND=$SIM_BIND AUTH_REQUIRED=$AUTH_REQUIRED)"
