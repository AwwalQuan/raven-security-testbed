#!/usr/bin/env bash
# Run one pre-registered condition end to end and tear the stack down.
# Usage: scripts/run_condition.sh NAME [--bind secured|exposed] [--auth 0|1]
#          [--netem PROFILE] [--attack TOOL.py] [--attack-args "..."]
#          [--insider] [--duration 60] [--seed N]
# Window layout (protocol v2): warmup, condition window, recovery. For the
# standard 60 s run: 0-10 warmup, 10-40 window, 40-60 recovery. Short runs
# (smoke) scale proportionally. All phase boundaries are recorded as wall
# times so analysis can align to the actual attack/netem interval.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

NAME="${1:?condition name}"; shift
BIND=secured AUTH=0 NETEM="" ATTACK="" ATTACK_ARGS="" INSIDER=0 DURATION=60 SEED=$RANDOM
while [[ $# -gt 0 ]]; do
  case "$1" in
    --bind) BIND="$2"; shift 2 ;;
    --auth) AUTH="$2"; shift 2 ;;
    --netem) NETEM="$2"; shift 2 ;;
    --attack) ATTACK="$2"; shift 2 ;;
    --attack-args) ATTACK_ARGS="$2"; shift 2 ;;
    --insider) INSIDER=1; shift ;;
    --duration) DURATION="$2"; shift 2 ;;
    --seed) SEED="$2"; shift 2 ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
done

case "$BIND" in
  secured) export SIM_BIND=127.0.0.1 ;;
  exposed) export SIM_BIND=0.0.0.0 ;;
  *) echo "bad --bind" >&2; exit 2 ;;
esac
export AUTH_REQUIRED="$AUTH"

# Target allowlist: attacks may only aim at the isolated bridge, or at
# loopback from inside the robot netns (insider). Enforced confinement.
if [[ -n "$ATTACK_ARGS" ]]; then
  TARGET=$(printf '%s\n' $ATTACK_ARGS | awk '/^--target$/{getline; print}')
  if [[ -n "$TARGET" ]]; then
    if [[ "$TARGET" =~ ^10\.213\.0\.[0-9]+$ ]]; then :
    elif [[ "$TARGET" == "127.0.0.1" && "$INSIDER" == 1 ]]; then :
    else echo "ERROR: target $TARGET outside allowlist" >&2; exit 2
    fi
  fi
fi

RUN="data/${NAME}-$(date +%Y%m%dT%H%M%S)"
mkdir -p "$RUN"
RUN_BASE="$(basename "$RUN")"

WARMUP=$(( DURATION / 6 )); (( WARMUP < 2 )) && WARMUP=2
RECOVERY=$(( DURATION / 3 )); (( RECOVERY < 2 )) && RECOVERY=2
WINDOW_END=$(( DURATION - RECOVERY ))
ATTACK_DUR=$(( WINDOW_END - WARMUP ))

now_ms() { python3 -c 'import time; print(int(time.time() * 1000))'; }
sleep_until_ms() {
  local target="$1" remain
  remain=$(( target - $(now_ms) ))
  if (( remain > 0 )); then sleep "$(python3 -c "print($remain / 1000)")"; fi
}
mset() {
  python3 - "$RUN/manifest.json" "$@" <<'EOF'
import json, sys, time
p = sys.argv[1]
m = json.load(open(p))
for pair in sys.argv[2:]:
    k, v = pair.split("=", 1)
    if v == "@now":
        v = time.time()
    elif v in ("true", "false"):
        v = v == "true"
    else:
        try:
            v = int(v)
        except ValueError:
            try:
                v = float(v)
            except ValueError:
                pass
    m[k] = v
json.dump(m, open(p, "w"), indent=2)
EOF
}

./scripts/up.sh | tee "$RUN/up.log"

./scripts/pin_sut.sh > "$RUN/manifest.json"
mset "condition=$NAME" "bind=$BIND" "auth_required=$AUTH" "netem_profile=$NETEM" \
     "attack=$ATTACK" "attack_args=$ATTACK_ARGS" "insider=$([[ $INSIDER == 1 ]] && echo true || echo false)" \
     "duration_s=$DURATION" "seed=$SEED" "warmup_s=$WARMUP" "window_end_s=$WINDOW_END"

T0_MS=$(now_ms)
mset "t0_wall=@now"
# Phase covariate: console counters at T0 (script phase reconstruction).
curl -sf --max-time 2 http://10.213.0.10:8089/health > "$RUN/console-at-t0.json" || true

docker exec -d rst-recorder python /measure/recorder.py \
  --out "/data/$RUN_BASE/record.jsonl" --duration "$DURATION"

sleep_until_ms "$(( T0_MS + WARMUP * 1000 ))"
mset "warmup_end_wall=@now"

if [[ -n "$NETEM" ]]; then
  ./measure/netem.sh rst-netem "$NETEM"
  mset "netem_apply_wall=@now"
  ./measure/netem.sh rst-netem show > "$RUN/netem-show.txt"
  ./measure/netem.sh rst-netem verify > "$RUN/netem-verify-before.txt"
fi

ATTACK_PID=""
if [[ -n "$ATTACK" ]]; then
  mset "attack_start_wall=@now"
  if [[ "$INSIDER" == 1 ]]; then
    docker run --rm --network container:rst-robot --cap-add NET_RAW \
      -v "$ROOT/attacks:/attacks:ro" rst-attacker:local \
      python "/attacks/$ATTACK" --duration "$ATTACK_DUR" $ATTACK_ARGS \
      > "$RUN/attack.log" 2>&1 &
  else
    docker exec rst-attacker python "/attacks/$ATTACK" --duration "$ATTACK_DUR" $ATTACK_ARGS \
      > "$RUN/attack.log" 2>&1 &
  fi
  ATTACK_PID=$!
fi

sleep_until_ms "$(( T0_MS + WINDOW_END * 1000 ))"
mset "window_end_wall=@now"

# Realized netem evidence BEFORE clearing; CPU accounting at window end.
if [[ -n "$NETEM" ]]; then
  ./measure/netem.sh rst-netem show > "$RUN/netem-window-stats.txt"
  ./measure/netem.sh rst-netem verify > "$RUN/netem-verify-after.txt"
  ./measure/netem.sh rst-netem clear
  mset "netem_clear_wall=@now"
fi
docker stats --no-stream --format '{{.Name}} cpu={{.CPUPerc}} mem={{.MemUsage}}' \
  rst-robot rst-console rst-sim rst-attacker rst-recorder > "$RUN/cpu-window-end.txt" 2>/dev/null || true

if [[ -n "$ATTACK_PID" ]]; then
  wait "$ATTACK_PID" || echo "attack tool exited nonzero" >> "$RUN/attack.log"
  mset "attack_end_wall=@now"
fi

sleep_until_ms "$(( T0_MS + DURATION * 1000 ))"
for _ in $(seq 1 15); do
  if tail -n 1 "$RUN/record.jsonl" 2>/dev/null | grep -q '"stop"'; then break; fi
  sleep 1
done
mset "run_end_wall=@now" "loadavg_end=$(cut -d' ' -f1-3 /proc/loadavg | tr ' ' ',')"

./scripts/down.sh > "$RUN/down.log" 2>&1
echo "run complete: $RUN"
