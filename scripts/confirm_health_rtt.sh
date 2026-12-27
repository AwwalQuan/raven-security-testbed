#!/usr/bin/env bash
# Pilot check 1 controlled confirmation: with a non-default surgeon store
# (no "surgeon" entry), still_lab_default() returns false without PBKDF2,
# so robot health RTT should drop from ~30 ms to ~1 ms. Run only when the
# campaign stack is down (fixed container names).
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
mkdir -p data/confirm

python3 - <<'EOF'
import hashlib, os, secrets
salt = secrets.token_bytes(16)
pw = secrets.token_urlsafe(18)
dk = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, 100000)
with open("data/confirm/surgeons", "w") as f:
    f.write(f"operator pbkdf2-sha256 100000 {salt.hex()} {dk.hex()}\n")
print("provisioned non-default account 'operator' (no 'surgeon' entry)")
EOF

docker compose -f compose/docker-compose.testbed.yml -f compose/docker-compose.confirm.yml up -d --build
for url in http://10.213.0.20:8088/health http://10.213.0.10:8089/health; do
  for _ in $(seq 1 60); do
    curl -sf --max-time 2 "$url" >/dev/null 2>&1 && break
    sleep 1
  done
done
sleep 3

python3 - <<'EOF' | tee data/confirm/health-rtt.json
import json, statistics, time, urllib.request

def probe(url, n=20):
    ts = []
    for _ in range(n):
        t0 = time.perf_counter()
        with urllib.request.urlopen(url, timeout=3) as r:
            body = json.loads(r.read().decode())
        ts.append((time.perf_counter() - t0) * 1000)
        time.sleep(0.1)
    return ts, body

robot_ts, robot_body = probe("http://10.213.0.20:8088/health")
console_ts, _ = probe("http://10.213.0.10:8089/health")
out = {
    "robot_health_rtt_ms": {"median": round(statistics.median(robot_ts), 2),
                            "p95": round(sorted(robot_ts)[int(0.95 * len(robot_ts)) - 1], 2)},
    "console_health_rtt_ms": {"median": round(statistics.median(console_ts), 2)},
    "lab_default_password": robot_body.get("auth", {}).get("lab_default_password"),
    "expectation": "robot median ~1 ms (PBKDF2 short-circuited), lab_default_password false",
}
print(json.dumps(out, indent=2))
EOF

docker compose -f compose/docker-compose.testbed.yml -f compose/docker-compose.confirm.yml down --remove-orphans
echo "confirmation complete: data/confirm/health-rtt.json"
