# Supported outcomes and known limitations

## Supported primary evidence

The main campaign contains 410 runs with the required repetition counts,
complete recordings and manifests, and zero recorded exclusions. All main runs
share the same SUT and harness hashes. The vendored SUT tarball hash matches
the manifests.

- H1: each of 20 runs captured 200 datagrams, replayed 600, rejected 600, and
  forwarded zero.
- H2: each of 20 runs sent 300 corrupted or wrong-key packets, rejected 300,
  and forwarded zero.
- H3: exposed-bind and insider injection produced attributable events in 20/20
  runs; secured off-path injection produced zero attributed samples and zero
  invariant violations in 20/20 runs.
- H4: each of 20 runs sent 3,000 valid-PSK packets from an unauthenticated
  socket, rejected 3,000, forwarded zero, and exposed zero attacker-sequence
  samples at the simulator.
- H5: all three flood rungs have 30 valid runs. At 50k pps, achieved-rate and
  rejection evidence confirm the attack; median delivery is 0.9994 and 0/30
  runs meet the degradation threshold. This is a bounded null for the tested
  bad-magic payload and host, not general DoS resistance.

## Known analysis limitations

1. **Recovery origin.** `analysis/metrics.py` starts recovery at
   `window_end_wall`. The runner records this before actual attack completion
   and before netem clearing. Recovery values in this snapshot are therefore
   not valid measurements from condition end. Raw records and manifests retain
   `attack_end_wall` and `netem_clear_wall`, permitting later reanalysis without
   new experiments. Primary H1-H5 decisions do not use recovery time.
2. **Decision safeguards.** `analysis/decide.py` permits H1/H2/H4 to pass with
   fewer than 20 valid runs, treats a missing forwarding tolerance flag as a
   pass, and uses a five-packet tolerance where the protocol says zero. Its H4
   decision omits the computed sequence-attribution check, and its condition
   summary uses the upper middle value for even groups. The stored main runs
   nevertheless have full samples, populated metrics, and exactly zero
   forwarded and attributed packets, so these implementation weaknesses did
   not change the audited primary outcomes.
3. **Flood CPU reporting.** The approximately 255% figure in the pilot section
   of `PROTOCOL.md` is a pilot observation. Across the 30 main 50k-pps
   window-end snapshots, robot-container CPU has median 284.475%, minimum
   251.67%, and maximum 298.32%. These are snapshots, not window-wide means.
4. **Health-response scope.** The controlled confirmation uses 20 sequential
   probes per endpoint and supports the PBKDF2 root-cause explanation. No
   concurrency ladder or control-loop impact test establishes a saturation
   threshold. Any pooled health analysis must record its run and time-window
   selection explicitly.
5. **Reconstruction.** The source snapshot is included under `data/sut-pin/`.
   Exported SUT images are not included; local image IDs are audit identifiers,
   not portable image references. Exact reconstruction on another host requires
   exported images or a rebuild, whose system packages were not fully pinned.

## Scope and safety

The benchmark evaluates synthetic commands in a software simulator and
containers. It provides simulator-state ground truth, not physical-robot
kinematics, surgical-workload realism, or clinical validation. Conditions ran
sequentially in a fixed order on one recorded host.

The attack tools are confined by an internal Docker network, runner target
allowlist, bounded rates, and time limits. The public lab keys and credentials
are intentionally non-secret test fixtures and must never be reused on a
shared or deployed system.
