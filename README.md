# Raven II Telesurgery Security Testbed

An open, containerized adversarial evaluation substrate for telesurgical
security, built on a software-only Raven II teleoperation stack. It addresses
the need for a surgical-robot command-channel benchmark with recorded attack
campaigns, simulator-state ground truth, and a rebuildable evaluation protocol.

This repository contains the complete experimental harness and stored campaign
evidence.

## Evaluation tier

Simulation plus containerized software stack only. There is no physical robot,
human subject, or patient data. The simulator controller is a no-hardware
stand-in for `r2_control`; its integration scale and workspace clamping are
documented and differ from real Raven II dynamics. The deterministic command
script is synthetic and is not a recorded surgical task. The reported findings
apply only to this software tier.

The 410-run main campaign and pilot evidence are included. Supported outcomes and
known analysis limitations are summarized in [LIMITATIONS.md](LIMITATIONS.md).
The recovery-time caveat is important when reusing those outputs.

## System under test

The SUT is the `raven2-network-video-stream` stack. Its exact build inputs are
vendored in `data/sut-pin/` and pinned by SHA-256 in every run manifest:

```text
console-link --AES-256-GCM UDP :36010--> robot-link --plaintext u_struct :36000--> sim-controller
     |                                      |                                        |
     +------------ SRT AES-256 :9000 -------+                              GUI /state :8090
```

- Command datagram: 162 bytes, magic `R2C1`, 10-byte header as AAD, 12-byte
  nonce, 124-byte packed `u_struct`, and 16-byte GCM tag. The test key is
  SHA-256 of a lab PSK. Replay window: 2048 sequences. The gateway verifies the
  inner `u_struct` checksum after decryption.
- The plaintext :36000 hop is the documented baseline vulnerability. In the
  secured configuration it binds loopback only; an exposed bind permits direct
  injection by an attacker who can reach the controller port.
- Optional surgeon login (`R2A1`, same port and PSK) gates teleop forwarding by
  source socket when `AUTH_REQUIRED=1`.

To rebuild the SUT, extract the vendored source into a directory of your
choice and set `SUT_REPO` to that directory. For example:

```bash
mkdir -p /tmp/raven2-network-video-stream
tar -xzf data/sut-pin/sut-1d5009ba9a16.tar.gz -C /tmp/raven2-network-video-stream
export SUT_REPO=/tmp/raven2-network-video-stream
sha256sum data/sut-pin/sut-1d5009ba9a16.tar.gz
# Expected: 0d4c78041dee7ff3b050522fa3084219b1cfd7bdd6d83d4f7ece39b98b286cef
```

The SUT Dockerfiles contain unpinned system packages, so bit-identical rebuilds
are not guaranteed. Local image IDs are recorded per run; portable exact-image
reconstruction requires an exported image archive, which is not included in
this snapshot.

## Testbed topology

All services run on an isolated Docker bridge (`10.213.0.0/24`,
`internal: true`, no outbound NAT), with no published ports and no host
networking. The runner enforces a target allowlist for attack tools:

| Role | Container | Address | Notes |
|---|---|---|---|
| Surgeon console | `rst-console` | 10.213.0.10 | Scripted nominal 100 Hz teleop, headless SUT image |
| Netem sidecar | `rst-netem` | Shares console netns | Alpine + iproute2; shapes console eth0 egress |
| Robot link + simulator | `rst-robot` + `rst-sim` | 10.213.0.20 | Shared robot netns; simulator bind is a test factor |
| Attacker | `rst-attacker` | 10.213.0.66 | Off-path by default; insider via shared robot netns |
| Recorder | `rst-recorder` | 10.213.0.99 | Polls state at 50 Hz and health at 1 Hz; writes JSONL |

Attack scenarios, exact invocations, threat models, and decision rules are in
[PROTOCOL.md](PROTOCOL.md).

## Build and run

Requirements: Linux, Docker Engine with Compose, Bash, Python 3, and `curl`.
Run attacks only inside the isolated testbed.

```bash
make build-sut      # requires SUT_REPO as configured above
make build          # build testbed-only images
make up             # secured bind, authentication off
make smoke          # short benign recording; harness check only
make down
```

Run one condition:

```bash
./scripts/run_condition.sh b0-baseline --duration 60
./scripts/run_condition.sh a1-fdi-exposed --bind exposed --attack fdi_plain.py --duration 60
```

Run the pilot or full condition table:

```bash
make pilot
./scripts/campaign.sh main
```

A smoke test establishes only that the stack launches and records. Functional
claims come from the pre-registered campaign. Reusing the existing raw campaign
for analysis does not require rerunning attacks.

## Analysis

```bash
python3 analysis/metrics.py data/<run>/record.jsonl \
  --manifest data/<run>/manifest.json --out data/<run>/summary.json
python3 analysis/decide.py --data data
python3 analysis/infer.py compare \
  --baseline 'data/b0-baseline-r*' \
  --condition 'data/n1-delay100-r*' --metric delivery_ratio
python3 analysis/infer.py proportion --successes 0 --n 20
```

See the [known limitations](LIMITATIONS.md) before using recovery outputs or
adapting `decide.py` to other datasets.

## Repository layout

```text
PROTOCOL.md             Pre-registered experimental protocol v2
LIMITATIONS.md          Supported outcomes and known analysis limitations
compose/                Isolated-network Compose definitions
docker/                 Testbed images with digest-pinned bases
attacks/                Attack tools and wire-format codec
measure/                Recorder and netem control
scripts/                Orchestration, campaign table, and SUT pinning
analysis/               Per-run metrics, inference, and decision rules
data/                   Complete main campaign, pilot, confirmation, and SUT pin
LICENSE                 Testbed license (GPL-3.0)
licenses/               Upstream Raven II license notice
```

## Safety

- Confinement is enforced by an `internal: true` bridge, no host networking,
  no published ports, and a runner target allowlist.
- Public demo keys and credentials are non-secret laboratory fixtures. Never
  reuse them on a shared network or deployed system.
- DoS floods are rate-bounded and time-boxed by the runner.
- No human subjects, patient data, or physical robot are involved.

## License

The original testbed harness is distributed under GPL-3.0; see `LICENSE`.
The SUT incorporates Raven II software. The upstream
[`uw-biorobotics/raven2`](https://github.com/uw-biorobotics/raven2) project is
LGPL-3.0 licensed; its license is reproduced in `licenses/LGPL-3.0-raven2.txt`.
Container bases and installed packages retain their respective licenses.
