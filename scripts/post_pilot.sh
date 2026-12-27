#!/usr/bin/env bash
# Post-pilot sequence: re-run conditions whose pilot repetitions were
# invalidated by harness bugs (A4/A5 argparse fix, N1 probe fix), run the
# pilot-check-1 controlled confirmation, regenerate all pilot summaries with
# the final metrics, and archive pilot runs under data/pilot/ so the main
# campaign starts from a clean data directory.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

rerun() {
  local name="$1"; shift
  for i in 4 5 6; do
    ./scripts/run_condition.sh "${name}-r${i}" "$@"
    local d
    d=$(ls -d "data/${name}-r${i}-"* | tail -1)
    python3 analysis/metrics.py "$d/record.jsonl" --manifest "$d/manifest.json" \
      --out "$d/summary.json" > "$d/metrics.stdout"
  done
}

rerun a4-replay --insider --attack replay.py
rerun a5-corrupt --insider --attack corrupt.py
rerun n1-delay100 --netem delay100

./scripts/confirm_health_rtt.sh

for d in data/*-r[0-9]-*; do
  [[ -f "$d/record.jsonl" ]] || continue
  python3 analysis/metrics.py "$d/record.jsonl" --manifest "$d/manifest.json" \
    --out "$d/summary.json" > "$d/metrics.stdout" || echo "metrics failed: $d" >&2
done

mkdir -p data/pilot
mv data/*-r[0-9]-* data/pilot/
mv data/pilot.log data/pilot/
echo POST_PILOT_COMPLETE
