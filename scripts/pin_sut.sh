#!/usr/bin/env bash
# Emit a JSON pin of the system under test and the harness: broadened
# source-tree hash, vendored source tarball, image IDs, base digests,
# package versions, host fields, testbed commit + harness hash.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SUT_REPO="${SUT_REPO:-$(cd "$ROOT/../../raven2-network-video-stream" && pwd)}"
PIN_DIR="$ROOT/data/sut-pin"
mkdir -p "$PIN_DIR"

sut_files() {
  (cd "$SUT_REPO" && find common console-link robot-link sim-controller scripts -type f \
    ! -path '*/__pycache__/*' ! -path '*/build/*' ! -path '*/devel/*' \
    ! -name '*.pyc' ! -name '*.o' ! -name '*.so' -print
   for f in docker-compose.yml Makefile .dockerignore; do
     [[ -f "$SUT_REPO/$f" ]] && echo "$f"
   done) | LC_ALL=C sort
}

mapfile -t FILES < <(sut_files)
tree_hash=$(
  cd "$SUT_REPO"
  printf '%s\n' "${FILES[@]}" | tr '\n' '\0' | xargs -0 sha256sum | sha256sum | cut -d' ' -f1
)

TARBALL="$PIN_DIR/sut-${tree_hash:0:12}.tar.gz"
if [[ ! -f "$TARBALL" ]]; then
  (cd "$SUT_REPO" && printf '%s\n' "${FILES[@]}" | tr '\n' '\0' \
    | tar --null -T - -czf "$TARBALL")
fi
tarball_hash=$(sha256sum "$TARBALL" | cut -d' ' -f1)

harness_hash=$(
  cd "$ROOT"
  find compose docker attacks measure scripts analysis -type f \
    ! -path '*/__pycache__/*' ! -name '*.pyc' -print | LC_ALL=C sort \
    | tr '\n' '\0' | xargs -0 sha256sum | sha256sum | cut -d' ' -f1
)
testbed_commit=$(git -C "$ROOT" rev-parse HEAD 2>/dev/null || echo "uncommitted")

img() { docker image inspect --format '{{.Id}}' "$1" 2>/dev/null || echo "missing"; }
digest() { docker image inspect --format '{{index .RepoDigests 0}}' "$1" 2>/dev/null || echo "missing"; }

PIP_FREEZE=$(docker run --rm rst-attacker:local pip freeze 2>/dev/null || echo "unavailable")
APK_VERSIONS=$(docker run --rm rst-netem:local apk list --installed 2>/dev/null | grep -E '^(iproute2|bash)-' || echo "unavailable")
OS_PRETTY=$(. /etc/os-release && echo "$PRETTY_NAME")
CPU_MODEL=$(grep -m1 'model name' /proc/cpuinfo | cut -d: -f2 | xargs)

export ROOT SUT_REPO tree_hash tarball_hash TARBALL harness_hash testbed_commit \
       PIP_FREEZE APK_VERSIONS OS_PRETTY CPU_MODEL
export IMG_ROBOT="$(img raven-robot-link:local)" IMG_CONSOLE="$(img raven-console-link:local)" \
       IMG_SIM="$(img raven-sim-controller:local)" IMG_NETEM="$(img rst-netem:local)" \
       IMG_ATTACKER="$(img rst-attacker:local)" IMG_RECORDER="$(img rst-recorder:local)"
export DIG_UBUNTU="$(digest ubuntu:24.04)" DIG_PYTHON="$(digest python:3.12-slim)" DIG_ALPINE="$(digest alpine:3.20)"

python3 - <<'EOF'
import json, os, platform

def env(k): return os.environ.get(k, "")

m = {
    "sut_repo": env("SUT_REPO"),
    "sut_tree_sha256": env("tree_hash"),
    "sut_tarball": os.path.relpath(env("TARBALL"), env("ROOT")),
    "sut_tarball_sha256": env("tarball_hash"),
    "testbed_commit": env("testbed_commit"),
    "testbed_harness_sha256": env("harness_hash"),
    "images": {
        "robot_link": env("IMG_ROBOT"), "console_link": env("IMG_CONSOLE"),
        "sim_controller": env("IMG_SIM"), "rst_netem": env("IMG_NETEM"),
        "rst_attacker": env("IMG_ATTACKER"), "rst_recorder": env("IMG_RECORDER"),
    },
    "base_digests": {
        "ubuntu_24_04": env("DIG_UBUNTU"), "python_3_12_slim": env("DIG_PYTHON"),
        "alpine_3_20": env("DIG_ALPINE"),
    },
    "attacker_pip_freeze": [l for l in env("PIP_FREEZE").splitlines() if l],
    "netem_apk_versions": [l for l in env("APK_VERSIONS").splitlines() if l],
    "host": {
        "os": env("OS_PRETTY"), "kernel": platform.release(),
        "cpu_model": env("CPU_MODEL"), "cpu_count": os.cpu_count(),
        "mem_total_kb": int(next(l.split()[1] for l in open("/proc/meminfo") if l.startswith("MemTotal"))),
        "loadavg_start": list(os.getloadavg()),
    },
    "docker_engine": os.popen("docker version --format '{{.Server.Version}}'").read().strip(),
    "docker_compose": os.popen("docker compose version --short").read().strip(),
    "egress": "internal:true bridge rstest 10.213.0.0/24, no published ports, runner target allowlist",
    "pinned_at": __import__("datetime").datetime.now().astimezone().isoformat(),
}
print(json.dumps(m, indent=2))
EOF
