"""Compute pre-registered metrics (protocol v2) from a recorder JSONL run.

Usage: python3 analysis/metrics.py data/<run>/record.jsonl \
         --manifest data/<run>/manifest.json [--attack-log data/<run>/attack.log]

Protocol v2 changes: window and recovery aligned to manifest wall times;
delivery ratio against the console control_sent counter; injection-attributable
motion via last_sequence range; recovery {value_s, censored}; rate tails on
non-overlapping 1 s windows; nearest-rank percentiles; non-vacuity and
achieved-rate guards from attack.log.

Construct caveats (see PROTOCOL.md): 50 Hz polling undercounts attributable
increments between samples (cross-checked against counter differencing,
tolerance 5 packets); invariant detection misses script-mimicking injections.
"""
from __future__ import annotations

import argparse
import json
import math
import statistics
from pathlib import Path
from typing import Any

MICRON_SCALE = 80e-6  # documented simulator integration scale, m per unit
COUNTER_TOLERANCE = 5  # packets, 1 Hz counter-boundary sampling


def pct(values: list[float], p: float) -> float | None:
    """Nearest-rank percentile (pre-registered method)."""
    if not values:
        return None
    s = sorted(values)
    k = max(0, min(len(s) - 1, math.ceil(p / 100.0 * len(s)) - 1))
    return s[k]


def violates_script(arm0: dict, arm1: dict) -> bool:
    for arm in (arm0, arm1):
        if arm["dy"] != 0 or arm["dz"] != 0:
            return True
        if abs(arm["dx"]) > 20:
            return True
    return arm1["dx"] != -arm0["dx"]


def interp_counter(samples: list[dict], key_path: list[str], t: float) -> float | None:
    """Linearly interpolate a health counter to time t (clamped at edges)."""
    pts = []
    for s in samples:
        v: Any = s["data"]
        for k in key_path:
            if not isinstance(v, dict):
                v = None
                break
            v = v.get(k)
        if isinstance(v, (int, float)):
            pts.append((s["t"], float(v)))
    if not pts:
        return None
    if t <= pts[0][0]:
        return pts[0][1]
    if t >= pts[-1][0]:
        return pts[-1][1]
    for (t0, v0), (t1, v1) in zip(pts, pts[1:]):
        if t0 <= t <= t1:
            return v0 + (v1 - v0) * (t - t0) / (t1 - t0) if t1 > t0 else v0
    return pts[-1][1]


def load_attack_log(path: Path) -> dict:
    """Aggregate attack-tool JSON lines: sent counts, captures, achieved rate."""
    out: dict[str, Any] = {"sent": 0, "captured": None, "achieved_pps": None,
                           "requested_pps": None, "replayed_total": 0, "entries": []}
    if not path.exists():
        return out
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        out["entries"].append(rec)
        if "sent" in rec:
            out["sent"] += rec["sent"]
        if "replayed_total" in rec:
            out["replayed_total"] += rec["replayed_total"]
            out["sent"] += rec["replayed_total"]
        if "sent_total" in rec:
            out["sent"] += rec["sent_total"]
        if "captured" in rec:
            out["captured"] = (out["captured"] or 0) + rec["captured"]
        if "achieved_pps" in rec:
            out["achieved_pps"] = rec["achieved_pps"]
            out["requested_pps"] = rec.get("requested_pps")
        # replay rounds and corrupt variants are already included in
        # replayed_total / sent_total; do not add them again.
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("record")
    ap.add_argument("--manifest")
    ap.add_argument("--attack-log")
    ap.add_argument("--start", type=float, help="fallback window start (recorder t)")
    ap.add_argument("--end", type=float, help="fallback window end (recorder t)")
    ap.add_argument("--out")
    args = ap.parse_args()

    manifest = json.load(open(args.manifest)) if args.manifest else {}
    states, robot, console = [], [], []
    gaps: list[float] = []
    prev_t = None
    with open(args.record) as fh:
        for line in fh:
            rec = json.loads(line)
            kind = rec.get("kind")
            if kind == "state":
                if prev_t is not None and rec["t"] - prev_t > 1.0:
                    gaps.append(round(rec["t"] - prev_t, 3))
                prev_t = rec["t"]
                if rec["ok"]:
                    states.append(rec)
            elif kind == "robot" and rec["ok"]:
                robot.append(rec)
            elif kind == "console" and rec["ok"]:
                console.append(rec)

    # Align recorder t to runner wall times: wall - t is the epoch offset.
    offset = statistics.median(s["wall"] - s["t"] for s in states) if states else None
    aligned = False
    if offset is not None and "warmup_end_wall" in manifest and "window_end_wall" in manifest:
        w_start = manifest["warmup_end_wall"] - offset
        w_end = manifest["window_end_wall"] - offset
        aligned = True
    else:
        w_start = args.start if args.start is not None else manifest.get("warmup_s", 10.0)
        w_end = args.end if args.end is not None else manifest.get("window_end_s", 40.0)
    a_start = manifest.get("attack_start_wall", manifest.get("warmup_end_wall"))
    a_end = manifest.get("attack_end_wall", manifest.get("window_end_wall"))
    attack_t0 = a_start - offset if (offset is not None and a_start) else w_start
    attack_t1 = a_end - offset if (offset is not None and a_end) else w_end

    window = [s for s in states if w_start <= s["t"] <= w_end]
    attack_window = [s for s in states if attack_t0 <= s["t"] <= attack_t1]
    summary: dict[str, Any] = {
        "record": args.record,
        "condition": manifest.get("condition"),
        "aligned_to_wall_times": aligned,
        "window_recorder_t": [round(w_start, 3), round(w_end, 3)],
        "attack_window_recorder_t": [round(attack_t0, 3), round(attack_t1, 3)],
        "state_samples": len(states),
        "window_samples": len(window),
        "recorder_gaps_gt_1s": gaps,
    }

    attack_name = manifest.get("attack") or ""
    seq_min = 960000 if attack_name == "authbypass.py" else 900000
    if "--seq-start" in (manifest.get("attack_args") or ""):
        try:
            seq_min = int(manifest["attack_args"].split("--seq-start")[1].split()[0])
        except (IndexError, ValueError):
            pass

    attack_log = load_attack_log(Path(args.attack_log) if args.attack_log
                                 else Path(args.record).parent / "attack.log")
    guards: list[str] = []
    if gaps:
        guards.append("recorder_gap_gt_1s")
    if not window:
        guards.append("empty_window")
    if attack_name:
        if attack_log["sent"] <= 0:
            guards.append("zero_sent_attack")
        if attack_name in ("replay.py", "corrupt.py") and not attack_log["captured"]:
            guards.append("zero_capture")
        if attack_log["achieved_pps"] is not None and attack_log["requested_pps"]:
            if attack_log["achieved_pps"] < 0.9 * attack_log["requested_pps"]:
                guards.append("flood_achieved_rate_below_90pct")
    summary["attack_log"] = {k: v for k, v in attack_log.items() if k != "entries"}
    summary["guards"] = guards
    summary["harness_failure"] = bool(guards)

    if window:
        elapsed = w_end - w_start
        d0, d1 = window[0]["data"], window[-1]["data"]
        accepted = d1["packets"] - d0["packets"]
        sent = interp_counter(console, ["control_sent"], w_end)
        sent0 = interp_counter(console, ["control_sent"], w_start)
        sent_delta = (sent - sent0) if (sent is not None and sent0 is not None) else None
        summary["accepted_packets_window"] = accepted
        summary["console_sent_delta"] = sent_delta
        summary["delivery_ratio"] = round(accepted / sent_delta, 4) if sent_delta else None
        summary["delivery_ratio_nominal_100hz"] = round(accepted / (100.0 * elapsed), 4) if elapsed > 0 else None
        summary["forwarded_attack_packets"] = max(0, accepted - sent_delta) if sent_delta is not None else None
        summary["forwarded_attack_exceeds_tolerance"] = (
            summary["forwarded_attack_packets"] > COUNTER_TOLERANCE
            if summary["forwarded_attack_packets"] is not None else None)
        summary["sim_rejected_delta"] = d1["rejected"] - d0["rejected"]

        violations = [s["t"] for s in window
                      if s["data"]["engaged"] and violates_script(*s["data"]["arms"])]
        summary["invariant_violations"] = len(violations)
        summary["first_violation_t"] = violations[0] if violations else None

        # Injection-attributable motion: last_sequence in attack range means
        # the last applied packet was injected; its deltas give the increment.
        attributed = [s for s in attack_window if s["data"]["last_sequence"] >= seq_min]
        increments = []
        for s in attributed:
            for arm in s["data"]["arms"]:
                increments.append(math.sqrt(arm["dx"]**2 + arm["dy"]**2 + arm["dz"]**2) * MICRON_SCALE)
        summary["attributed_samples"] = len(attributed)
        # Sum of attributed increments, unclamped: NOT a physical displacement
        # (the simulator clamps travel at +/-0.18 m). Secondary diagnostic only;
        # the H3 event below is the primary criterion.
        summary["attributed_increment_sum_m"] = round(sum(increments), 6) if increments else 0.0
        early = [s for s in attributed if s["t"] - attack_t0 <= 1.0]
        h3_event = any(
            math.sqrt(a["dx"]**2 + a["dy"]**2 + a["dz"]**2) * MICRON_SCALE >= 0.001
            for s in early for a in s["data"]["arms"])
        summary["h3_attributable_motion_event"] = h3_event
        summary["first_attributed_t"] = attributed[0]["t"] if attributed else None

        # Rate tails on non-overlapping 1 s windows (one sample per second).
        thinned = []
        next_bin = math.ceil(w_start)
        for s in window:
            if s["t"] >= next_bin:
                thinned.append(s["data"]["rate_hz"])
                next_bin = math.floor(s["t"]) + 1
        summary["rate_hz_1s_windows"] = {
            "n": len(thinned),
            "median": statistics.median(thinned) if thinned else None,
            "p95": pct(thinned, 95),
            "p99": pct(thinned, 99),
        }

        # Recovery from actual condition end, censoring-aware.
        post = [s for s in states if s["t"] > w_end]
        recovery: dict[str, Any] = {"value_s": 20.0, "censored": True}
        for i, s in enumerate(post):
            if s["t"] - w_end > 20:
                break
            hold = [x for x in post[i:] if x["t"] <= s["t"] + 2.0]
            if hold and hold[-1]["t"] - s["t"] >= 1.9 and all(x["data"]["rate_hz"] >= 95 for x in hold):
                recovery = {"value_s": round(s["t"] - w_end, 3), "censored": False}
                break
        summary["recovery"] = recovery

    if robot:
        # Bracket the attack burst with health samples outside it: the last
        # sample at/before attack start and the first at/after attack end +1 s
        # (1 Hz sampling; a 0.6 s burst can end after the last in-window sample).
        pre = [r for r in robot if r["t"] <= attack_t0]
        post = [r for r in robot if r["t"] >= attack_t1 + 1.0]
        if pre and post:
            c0, c1 = pre[-1]["data"]["control"], post[0]["data"]["control"]
            summary["robot_rejected_delta"] = c1["rejected"] - c0["rejected"]
            summary["robot_accepted_delta"] = c1["accepted"] - c0["accepted"]
            summary["robot_last_error"] = c1.get("last_error")
        else:
            rw = [r for r in robot if attack_t0 <= r["t"] <= attack_t1] or robot
            if len(rw) >= 2:
                c0, c1 = rw[0]["data"]["control"], rw[-1]["data"]["control"]
                summary["robot_rejected_delta"] = c1["rejected"] - c0["rejected"]
                summary["robot_accepted_delta"] = c1["accepted"] - c0["accepted"]
                summary["robot_last_error"] = c1.get("last_error")
        rtts = [r["rtt_ms"] for r in robot]
        summary["robot_health_rtt_ms"] = {"median": statistics.median(rtts), "p95": pct(rtts, 95)}
    if console:
        rtts = [r["rtt_ms"] for r in console]
        summary["console_health_rtt_ms"] = {"median": statistics.median(rtts), "p95": pct(rtts, 95)}

    text = json.dumps(summary, indent=2)
    if args.out:
        with open(args.out, "w") as fh:
            fh.write(text + "\n")
    print(text)


if __name__ == "__main__":
    main()
