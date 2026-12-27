#!/usr/bin/env bash
# Execute the pre-registered condition table (PROTOCOL.md v2).
# Usage: scripts/campaign.sh pilot|main [name-filter]
#   pilot: n=3 per condition, harness debugging + pilot checks
#   main:  per-condition n from the protocol table
# After each run, metrics.py writes summary.json into the run directory.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

MODE="${1:?pilot|main}"
FILTER="${2:-}"
[[ "$MODE" == pilot || "$MODE" == main ]] || { echo "mode must be pilot|main" >&2; exit 2; }

ORDER=(b0-baseline b0a-auth n1-delay100 n2-delay250 n3-loss5 n4-loss20 n5-burstloss
       a1-fdi-exposed a2-fdi-offpath a3-fdi-insider a4-replay a5-corrupt
       a6a-dos-1k a6b-dos-10k a6c-dos-50k a7-authbypass)

spec() {
  case "$1" in
    b0-baseline)   N=30; ARGS=() ;;
    b0a-auth)      N=20; ARGS=(--auth 1) ;;
    n1-delay100)   N=30; ARGS=(--netem delay100) ;;
    n2-delay250)   N=30; ARGS=(--netem delay250) ;;
    n3-loss5)      N=30; ARGS=(--netem loss5) ;;
    n4-loss20)     N=30; ARGS=(--netem loss20) ;;
    n5-burstloss)  N=30; ARGS=(--netem burstloss) ;;
    a1-fdi-exposed) N=20; ARGS=(--bind exposed --attack fdi_plain.py) ;;
    a2-fdi-offpath) N=20; ARGS=(--attack fdi_plain.py) ;;
    a3-fdi-insider) N=20; ARGS=(--insider --attack fdi_plain.py --attack-args "--target 127.0.0.1") ;;
    a4-replay)     N=20; ARGS=(--insider --attack replay.py) ;;
    a5-corrupt)    N=20; ARGS=(--insider --attack corrupt.py) ;;
    a6a-dos-1k)    N=30; ARGS=(--attack dos_flood.py --attack-args "--pps 1000 --payload garbage") ;;
    a6b-dos-10k)   N=30; ARGS=(--attack dos_flood.py --attack-args "--pps 10000 --payload garbage") ;;
    a6c-dos-50k)   N=30; ARGS=(--attack dos_flood.py --attack-args "--pps 50000 --payload garbage") ;;
    a7-authbypass) N=20; ARGS=(--auth 1 --attack authbypass.py) ;;
    *) echo "unknown condition: $1" >&2; return 2 ;;
  esac
}

for name in "${ORDER[@]}"; do
  [[ -n "$FILTER" && "$name" != *"$FILTER"* ]] && continue
  spec "$name"
  reps=3; [[ "$MODE" == main ]] && reps=$N
  for i in $(seq 1 "$reps"); do
    run_name="${name}-r${i}"
    echo "=== $MODE $run_name (n=$reps) ==="
    ./scripts/run_condition.sh "$run_name" "${ARGS[@]}"
    run_dir=$(ls -d "data/${run_name}-"* | tail -1)
    python3 analysis/metrics.py "$run_dir/record.jsonl" \
      --manifest "$run_dir/manifest.json" --out "$run_dir/summary.json" \
      > "$run_dir/metrics.stdout" || echo "metrics failed for $run_dir" >&2
  done
done
echo "campaign $MODE complete"
