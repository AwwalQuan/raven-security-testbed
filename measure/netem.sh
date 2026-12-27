#!/usr/bin/env bash
# Apply/clear/verify netem profiles on a container's eth0 egress.
# Usage: measure/netem.sh <container> <profile|clear|show|verify>
# Profiles are pre-registered in PROTOCOL.md. Realized conditions are
# evidenced by `tc -s qdisc` stats and TCP-handshake RTT probes (verify).
set -euo pipefail

CONTAINER="${1:?container name}"
ACTION="${2:?profile|clear|show|verify}"
ROBOT_IP="${ROBOT_IP:-10.213.0.20}"

apply() {
  docker exec "$CONTAINER" tc qdisc replace dev eth0 root netem "$@"
}

case "$ACTION" in
  clean)    docker exec "$CONTAINER" tc qdisc del dev eth0 root 2>/dev/null || true ;;
  delay100) apply delay 100ms 20ms distribution normal ;;
  delay250) apply delay 250ms 50ms distribution normal ;;
  loss5)    apply loss 5% ;;
  loss20)   apply loss 20% ;;
  burstloss) apply loss 25% 50% ;;
  clear)    docker exec "$CONTAINER" tc qdisc del dev eth0 root 2>/dev/null || true ;;
  show)     docker exec "$CONTAINER" tc -s qdisc show dev eth0 ;;
  verify)
    # 10 TCP-handshake RTT samples to the robot health port (bash /dev/tcp).
    # EPOCHREALTIME (bash 5+) gives microsecond resolution; busybox date
    # lacks %N, which silently reduced this probe to whole seconds.
    docker exec "$CONTAINER" bash -c '
      for i in $(seq 1 10); do
        s=${EPOCHREALTIME/./}
        if timeout 3 bash -c ">/dev/tcp/'"$ROBOT_IP"'/8088" 2>/dev/null; then
          e=${EPOCHREALTIME/./}; echo $(( (e - s) / 1000 ))
        else
          echo "fail"
        fi
        sleep 0.2
      done'
    ;;
  *) echo "unknown action: $ACTION" >&2; exit 2 ;;
esac
