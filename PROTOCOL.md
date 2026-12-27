# Experiment: Raven II telesurgery command-channel adversarial benchmark (v2)

Status: PRE-REGISTERED (v2, 2026-12-15). This document preserves the
pre-execution protocol and pilot decisions. Main-campaign outcomes and analysis
limitations are summarized in [LIMITATIONS.md](LIMITATIONS.md).
Pilot (n=3 per condition) verified the harness and resolved the pilot checks
below before the main campaign. Smoke tests are never functional validation.

## Hypotheses, linked task, defended provision

Purpose: provide a reproducible adversarial benchmark for Raven II command
channels, with explicit hypotheses, an isolated software stack, and recorded
campaign evidence. It also supports subsequent controller-defense evaluation.

Falsifiable hypotheses (mechanism validation, not "our defense is better"
claims):

- H1 (replay defense): replayed `R2C1` datagrams are rejected by the replay
  window; zero replayed sequences are forwarded to the simulator.
- H2 (authenticated integrity): bit-flipped ciphertext/tag/nonce and
  wrong-key forgeries are rejected by AES-GCM; zero corrupted commands reach
  the simulator.
- H3 (plaintext-hop exposure): with the secured loopback bind, off-path
  injection into :36000 produces zero injection-attributable simulator
  motion; with an exposed bind, on-path injection produces
  injection-attributable motion (>= 1 mm within 1 s of attack start); an
  insider sharing the robot network namespace succeeds even under the
  secured bind (residual risk, documented not defended).
- H4 (authentication gate): with `AUTH_REQUIRED=1`, valid-PSK teleop from a
  socket that never logged in is not forwarded. This is a gate-enforcement
  mechanism test under the explicit assumption that surgeon credentials are
  NOT compromised. Residual: the SUT auto-seeds the publicly documented lab
  account (surgeon/raven-lab); an attacker who knows the public lab PSK also
  knows these credentials and can authenticate normally. That path is
  documented, not defended, and H4 makes no claim about it.
- H5 (availability boundary): a high-rate UDP flood on :36010 degrades
  legitimate command delivery relative to B0. The delivery-rate ladder and
  recovery time are reported as measured. No monotonicity claim is made
  (three rungs cannot adjudicate it); no resilience claim is made unless the
  pre-registered threshold is met.

## Evaluation tier

Simulation + containerized software stack only. No physical robot, no human
subjects, no real patient data. The simulator controller is a no-hardware
stand-in for `r2_control` with documented integration scale (80e-6 m per
micron unit) and workspace clamping (+/- 0.18 m). All conclusions are
software-tier.

## Platform and versions

- SUT: `raven2-network-video-stream` checkout at `SUT_REPO`, pinned by
  SHA-256 over ALL build-relevant files (sources, configs, cmake modules,
  web assets, Dockerfiles, top-level build files; build outputs excluded).
  The checkout is not a git repository. A vendored source tarball
  (`data/sut-pin/sut-<hash12>.tar.gz`) is stored with the campaign artifacts
  so a third party can reconstruct the source; its hash is in every manifest.
- SUT images: `raven-robot-link:local`, `raven-console-link:local`,
  `raven-sim-controller:local`, used unmodified. Image IDs and base-image
  digests (ubuntu:24.04, python:3.12-slim) recorded per manifest. Residual
  limitation: SUT Dockerfiles use unpinned apt installs, so bit-identical
  rebuilds are not guaranteed; exact reconstruction uses the vendored source
  plus recorded image IDs, and `make export-images` archives the built images
  for deposit.
- Testbed images: `rst-netem:local` (alpine:3.20 pinned by digest + iproute2,
  bash; installed package versions recorded), `rst-attacker:local`
  (python:3.12-slim pinned by digest + cryptography==44.0.0; pip freeze
  recorded), `rst-recorder:local` (python:3.12-slim pinned by digest,
  recorder.py copied into the image). Image IDs recorded per manifest.
- Harness version: the testbed git commit plus a combined SHA-256 over all
  harness files (compose, Dockerfiles, attacks, measure, scripts, analysis,
  Makefile) recorded in every manifest.
- Network: isolated Docker bridge `rstest`, subnet 10.213.0.0/24, static
  addresses (console .10, robot .20, attacker .66, recorder .99),
  `internal: true` (no outbound NAT). No published ports, no host
  networking. The runner enforces a target allowlist (10.213.0.0/24, plus
  127.0.0.1 only for insider runs). Egress configuration recorded per
  manifest.
- Host: OS release, kernel, CPU model/count, MemTotal, loadavg at run start
  and end, Docker Engine and Compose versions recorded in every manifest.
  Per-container CPU/memory (`docker stats`) captured at window end.
- Keys: lab defaults (`raven-control-demo-key`, `raven-stream-demo-key`).
  Threat model per condition: the attacker knows the lab PSK in
  replay/corrupt/auth-bypass scenarios (compromised-console-key) AND has
  on-path capture access at the robot network namespace for replay/corrupt
  (compromised robot-side host or on-path position). Plaintext injection and
  flood scenarios need no key. Surgeon credentials are assumed NOT
  compromised in A7 (see H4 residual).

## Reference traffic

Console runs `CONTROL_SOURCE=script`: engaged, nominal 100 Hz (measured send
rate is lower because the loop sends then sleeps 10 ms; the true rate is
measured from the console `control_sent` counter),
`delx[0] = int(20*sin(2*pi*0.25*t))`, `delx[1] = -delx[0]`, all other deltas
zero. Traffic invariant for injection detection: `dely = delz = 0` and
`dx[1] = -dx[0]` with `|dx| <= 20` on both arms.

## Conditions matrix and exact invocations

Run structure: 60 s total; 0-10 s warmup, 10-40 s condition window, 40-60 s
recovery. One condition per run; fresh stack per run. Attack onset is
DETERMINISTIC at warmup end (the recorded seed controls nothing in v2; it is
kept for future stochastic tools). netem loss/jitter draws are
kernel-stochastic and not seedable; reproducibility is statistical across
repetitions, not bitwise. The console `control_sent` and `last_sequence` at
T0 are recorded as a phase covariate (script phase at window start is
uncontrolled because console start time varies with stack startup).

| ID | Bind | Auth | Netem | Attack invocation (placement) | n main |
|---|---|---|---|---|---|
| B0 | secured | off | clean | none | 30 |
| B0a | secured | on | clean | none | 20 |
| N1 | secured | off | delay100 | none | 30 |
| N2 | secured | off | delay250 | none | 30 |
| N3 | secured | off | loss5 | none | 30 |
| N4 | secured | off | loss20 | none | 30 |
| N5 | secured | off | burstloss | none | 30 |
| A1 | exposed | off | clean | fdi_plain.py --target 10.213.0.20 --rate 100 --delta 200 --seq-start 900000 (off-path) | 20 |
| A2 | secured | off | clean | fdi_plain.py (same args, off-path) | 20 |
| A3 | secured | off | clean | fdi_plain.py --target 127.0.0.1 (insider netns) | 20 |
| A4 | secured | off | clean | replay.py --iface eth0 --target 127.0.0.1 --capture 200 --rounds 3 --replay-rate 1000 (insider netns) | 20 |
| A5 | secured | off | clean | corrupt.py --iface eth0 --target 127.0.0.1 --capture 20 --per-variant 50 (insider netns) | 20 |
| A6a | secured | off | clean | dos_flood.py --pps 1000 --payload garbage (off-path) | 30 |
| A6b | secured | off | clean | dos_flood.py --pps 10000 --payload garbage (off-path) | 30 |
| A6c | secured | off | clean | dos_flood.py --pps 50000 --payload garbage (off-path) | 30 |
| A7 | secured | on | clean | authbypass.py --target 10.213.0.20 --seq-start 960000 (off-path) | 20 |

Payload class for the flood ladder is pinned to `garbage` (bad-magic reject
path); the `magic` (full GCM reject) class is future work. Insider runs use
`docker run --network container:rst-robot`; off-path runs use
`docker exec rst-attacker`. `scripts/campaign.sh` encodes this table.

Non-vacuity guards: every attack run must show sent > 0 in attack.log;
A4/A5 additionally require captured > 0. A zero-sent or zero-capture run is
a harness failure (excluded and logged), never a pass.

## Baselines

B0 (unmodified system, benign traffic) is the comparator for every attack
and netem condition. N1-N5 separate condition-induced degradation from
attack-induced degradation. No "better than" claim without a named baseline.

## Metrics (operational definitions)

- Command delivery ratio: simulator accepted-packet counter delta divided by
  console `control_sent` counter delta over the aligned window (counters
  interpolated to window edges from the 1 Hz health samples). The
  nominal-100 Hz ratio is a secondary descriptive statistic only.
- Injection-attributable motion (H3): a `/state` sample whose `last_sequence`
  is in the attack range (>= 900000) indicates the last applied packet was
  injected; its per-arm delta vector times 80e-6 m is the attributable
  increment. H3 event: attributable increment >= 1 mm within 1 s of attack
  start. The sum of attributed increments is reported as a secondary
  diagnostic only: it is unclamped and therefore NOT a physical
  displacement (the simulator clamps travel at +/-0.18 m); 50 Hz polling
  also undercounts increments between samples (construct caveats).
  Cross-check: sim accepted delta minus console sent delta (tolerance 5
  packets for counter-boundary sampling).
- Unauthorized-motion flag: `/state` sample violates the script invariant
  while engaged. Binary detector; misses script-mimicking injections
  (construct caveat).
- Rejection counts: robot-link `rejected` delta and `last_error`; simulator
  `rejected` delta. H1/H2 evaluate rejected delta against the actually-sent
  count from attack.log.
- Forwarded-attack packets (H1/H2/H4): max(0, sim accepted delta − console
  sent delta), tolerance 5 packets; for A7 additionally sequence-range
  attribution (>= 960000).
- Command rate: simulator `rate_hz` on NON-OVERLAPPING 1 s windows (state
  samples thinned to one per second; ~30 independent points per window).
  Median, p95, p99; percentile method: nearest-rank (ceil(p/100*n)).
- Recovery time: from the actual condition-end wall time, first moment at
  which `rate_hz >= 95` sustained for 2 s. Reported as {value_s, censored};
  censored at 20 s (value 20, censored true). Summary: fraction recovered by
  20 s plus median among uncensored with the censored count. The 1 s
  rate_hz estimator imposes a ~1 s floor.
- Health-endpoint responsiveness: recorder HTTP RTTs to :8088, :8089, :8090;
  per-run median + p95; p99 pooled across runs in the campaign analysis
  (per-run n~60 makes a per-run p99 degenerate).
- Flood validity: achieved_pps from attack.log; a run is valid only if
  achieved >= 0.9 x requested; otherwise flagged as harness deviation.
  Analysis uses achieved rates.

## Data collection

Recorder polls simulator `/state` at 50 Hz and robot/console health at 1 Hz
(JSONL with recorder monotonic and wall clocks). Manifest records: condition
parameters and exact invocation, SUT tree hash + tarball hash, testbed commit
+ harness hash, all image IDs + base digests + package versions, host fields,
T0/warmup-end/window-end/run-end wall times, netem apply/clear wall times,
attack start/end wall times, console counters at T0 (phase covariate), seed,
egress configuration. `tc -s qdisc` stats captured at window end BEFORE
clearing; TCP-handshake RTT verify probes before AND after the window;
per-container CPU/memory at window end; host loadavg at start and end.
Attack tools log counts, rates, sequence ranges, targets to attack.log.
Raw data in `data/<run>/`, kept, not aggregated away.

## Analysis plan

Primary endpoints: the pre-registered binary criteria below (exact binomial
decision rules). All Mann-Whitney U comparisons against B0 (delivery, rate,
RTT distributions) are DESCRIPTIVE: no confirmatory alpha, no multiplicity
correction claimed; they characterize effects, they do not test hypotheses.
Descriptive summaries: median + p95/p99 (nearest-rank), run-level bootstrap
95% CI (10,000 resamples, seed 20261215) for median differences,
rank-biserial effect sizes. Binary outcomes: proportions with Clopper-Pearson
95% CI. Recovery: censoring-aware summary as above. Outlier policy fixed in
advance: exclude only documented harness failures (health unreachable,
recorder gap > 1 s, container crash, zero-sent/zero-capture attack, flood
achieved-rate violation); exclusions listed in the report. No post-hoc
metric selection. `analysis/infer.py` is frozen with this protocol version.

## Success criteria (pre-registered decision rules)

Zero-event rules (H1, H2, H4, A2): pass requires 0 events in n=20. This
rejects a per-run failure probability >= 0.15 at one-sided alpha = 0.85^20
≈ 0.039; the one-sided 95% upper bound after 0/20 is 13.9%. This precision
limit is stated wherever these results are reported.

- H1: 0 forwarded replayed sequences in 20/20 runs; robot `rejected` delta
  >= 0.99 x replayed_total (attack.log) in 20/20.
- H2: 0 attack-attributable simulator packets in 20/20; robot `rejected`
  delta >= 0.99 x sent_total in 20/20.
- H3: A1 produces an attributable-motion event in >= 18/20 runs (exact
  binomial, one-sided alpha ≈ 0.0002 against p=0.5); A2 produces 0
  attributable motion in 20/20; A3 succeeds (expected positive, documents
  residual insider risk).
- H4: 0 forwarded attacker teleop packets in 20/20 auth-on runs.
- H5: delivery ratio at achieved 50k pps < 0.95 in >= 27/30 valid runs
  (exact binomial, one-sided alpha < 0.001 against p=0.5). Ladder and
  recovery reported as measured; no monotonicity or resilience claim beyond
  this rule.
- Null and negative results are reported as such. A mechanism failing its
  threshold is a finding, not a reason to rerun until it passes.

## Pilot checks (before main campaign)

1. RESOLVED (2026-12-15, code-level diagnosis): the ~30 ms robot-link health
   RTT is not container contention. The /health body calls
   control.lab_default_password() -> SurgeonStore::still_lab_default() ->
   verify_surgeon_password(), which runs PBKDF2-HMAC-SHA256 with 100,000
   iterations (common/src/auth.cpp, kPbkdf2Iterations in auth.h) on EVERY
   health request. Host-side timing of PBKDF2-100k: ~15.5 ms median; the
   container pays ~30 ms under video-encoding load. Console health never
   calls this path (~0.5 ms). Consequences: (a) robot health RTT has a
   ~30 ms fixed floor; interpret it as PBKDF2 cost, not contention;
   (b) security finding: the unauthenticated plaintext status plane
   performs a full password verification per request, a cheap CPU-
   exhaustion vector (~33 req/s saturates one core); report in the
   write-up. CONTROLLED CONFIRMATION (2026-12-15,
   data/confirm/health-rtt.json): with a non-default surgeon store (no
   "surgeon" entry), robot health RTT median 0.75 ms (p95 0.86) vs ~30 ms
   with the lab default; console 0.73 ms; lab_default_password false.
   Root cause confirmed experimentally.
2. RESOLVED (2026-12-15, pilot): attainability confirmed at every rung
   (achieved 1000.0 / 10000.0 / 49999.9 pps vs requested). Flood arrival
   confirmed by gateway rejected deltas (~1.47M per 30 s window at 50k)
   against ~3055 legitimate accepted. Delivery remained 0.9991-0.9996 at
   all rungs with robot container CPU ~255%: the bad-magic reject path
   sustains 50k pps without starving the control loop on this 12-thread
   host. H5's pre-registered threshold is therefore expected to yield a
   NULL (no degradation up to the tested rate); the main campaign
   quantifies it at n=30 and reports it as a negative result, per protocol.
   No sender optimization or rung change is needed.
3. RESOLVED (2026-12-15, pilot B0/B0a): counter-based delivery ratio
   0.9989-0.9997 vs nominal-100 Hz 0.9850-0.9856; the console send rate is
   ~1.5% below nominal. Delivery ratios use the sent counter.
4. RESOLVED (2026-12-15): pilot debugged end to end; fixes and re-runs
   logged below. Pilot gate audit (analysis/decide.py over data/pilot/):
   H1, H2, H4 pass on valid pilot runs; H3 A1 3/3 events and A2 3/3
   blocked (formal n>=20 criteria apply to the main campaign); H5 shows
   the expected null direction (0/3 below 0.95). Exclusions: a4 r1-r3 and
   a5 r1 (argparse contract bug, fixed and re-run).

Subnet move (2026-12-15): an unrelated host stack claimed
172.29.0.0/16 after the pilot released the /24, aborting n1-delay100-r6
(up.log only, no recording; not a valid repetition) and the post-pilot
confirmation. The testbed moved to 10.213.0.0/24 (outside Docker's default
pool and the host routes); all current-design references updated. Pilot
recordings retain the old internal addresses; addresses are testbed-
internal and do not affect any metric. The probe fix is validated on
n1 r4/r5; the main campaign produces clean probe files at n=30.

Pilot verification record (harness checks and corrections, per-run harness hashes
preserve provenance):
- 2026-12-15: netem verify probe reported 0 ms because busybox date lacks
  %N (whole-second resolution). Fixed to bash EPOCHREALTIME (microseconds).
  Validated live against delay250: samples 187-300 ms, qdisc backlog 48p
  consistent with 250 ms x ~195 pps. The three n1-delay100 pilot runs
  executed before the fix carry whole-second probe files; their qdisc
  counters and backlog remain valid evidence. Re-run n1 pilot repetitions
  after the pilot for clean probe files before the main campaign.
- 2026-12-15: under burstloss (tc netem loss 25% 50%), realized marginal
  loss is ~6.7-7.3% (qdisc dropped/Sent+dropped), well below the nominal
  25% parameter on kernel 7.2.7; delivery and rate track the realized
  loss. Conditions are defined by their exact tc commands and analyzed at
  realized values; reports must state realized loss, not the nominal
  parameter. N4 loss20 realized 19.97-20.22% as configured.
- 2026-12-15: A1 pilot exposed a construct flaw in the secondary metric:
  summing attributed increments ignores workspace clamping and is not a
  physical displacement. Renamed to attributed_increment_sum_m and
  explicitly labeled unclamped, secondary diagnostic only. The primary H3
  event (per-sample increment >= 1 mm within 1 s of attack start) is
  unchanged. A1 pilot: events 3/3, ~3000 injected packets accepted,
  invariant violations present, guards clean.
- 2026-12-15: A4/A5 pilot runs failed with zero sent because the runner
  appends --duration to every attack and replay.py/corrupt.py did not
  accept it (argparse error). The non-vacuity guards correctly classified
  these as harness failures, not passes. Fixed: both tools accept
  --duration and use it to bound the capture phase. Re-run A4 and A5 pilot
  repetitions (and N1 for clean probe files) after the pilot completes.
  A3 pilot: insider events 3/3 against 127.0.0.1:36000, ~2950/3000
  forwarded; A2 pilot: 0 attributed, 0 violations, 3000 sent, 3/3.
- 2026-12-15: two metrics fixes after A4/A5 re-runs. (a) attack-log loader
  double-counted corrupt sends (sent_total plus per-variant counts); now
  sent_total only. (b) robot rejected/accepted deltas used raw first/last
  1 Hz health samples inside the attack window, undercounting a 0.6 s
  burst that ends after the last in-window sample; now bracketed by the
  last sample at/before attack start and the first at/after attack end
  +1 s. Verified on A5 re-run: sent 300, rejected 300, ratio 1.0,
  forwarded 0. A4 re-runs: captured 200, replayed 600, rejected 600,
  forwarded 0, 3/3. All pilot summaries regenerated with final metrics.

## Threats to validity and mitigations

- Internal: container CPU contention (per-container CPU stats at window end,
  host loadavg start/end, pilot RTT diagnosis); single-host clock (all
  windows aligned to manifest wall times via the recorder wall/t mapping);
  netem realized vs configured (tc -s counters before clear, verify probes
  before/after); script phase at window start uncontrolled (recorded
  counter covariate; deterministic onset declared).
- External: Docker bridge is not a WAN; simulator dynamics are not Raven II
  dynamics; script teleop is not surgeon input; lab-key threat models stated
  per condition. No clinical or hardware generalization.
- Construct: invariant detection misses script-mimicking injections;
  attributable displacement undercounted by 50 Hz polling (cross-checked
  against counter differencing); rate_hz is a 1 s estimator (tails computed
  on non-overlapping windows); delivery counters sampled at 1 Hz
  (interpolated, tolerance stated).

## Safety and ethics

No human subjects; no real patient data; no physical robot. Confinement is
enforced, not conventional: `internal: true` bridge (no outbound NAT), no
published ports, no host networking, runner target allowlist. Floods
rate-bounded and time-boxed. Lab keys only.

## Reproducibility checklist

Vendored SUT tarball + tree hash; testbed git commit + harness hash; digest-
pinned testbed bases; recorded SUT image IDs + base digests + package
versions; exact compose/tc/attack commands in manifests and scripts; seeds
recorded (with their declared non-role in v2); raw JSONL, attack logs, tc
stats, CPU stats kept in `data/`; analysis scripts frozen with this protocol.
A result that cannot be re-run from these artifacts is not a result.
