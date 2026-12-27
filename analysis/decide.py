"""Evaluate the pre-registered decision rules (PROTOCOL.md v2) over campaign
summaries. Frozen with the protocol; no post-hoc rule changes.

Usage: python3 analysis/decide.py [--data data] [--out decisions.json]

Groups runs by condition (name minus -rN-<timestamp>), excludes documented
harness failures (listed), and applies:
  H1 a4-replay:    forwarded <= tolerance in 20/20 AND robot rejected >=
                   0.99 x replayed_total in 20/20
  H2 a5-corrupt:   forwarded <= tolerance in 20/20 AND robot rejected >=
                   0.99 x sent in 20/20
  H3 a1:           attributable-motion event in >= 18/20
     a2:           zero attributed samples and zero invariant violations 20/20
     a3:           event expected (residual risk, reported not gated)
  H4 a7-authbypass: forwarded <= tolerance in 20/20
  H5 a6c-dos-50k:  delivery_ratio < 0.95 in >= 27/30 valid runs
Zero-event precision: one-sided 95% upper bound 13.9% after 0/20.
"""
from __future__ import annotations

import argparse
import glob
import json
import re
from collections import defaultdict

TOL = 5


def condition_of(run_name: str) -> str:
    return re.sub(r"-r\d+-\d{8}T\d{6}$", "", run_name)


def load(data_dir: str) -> dict[str, list[dict]]:
    groups: dict[str, list[dict]] = defaultdict(list)
    for path in sorted(glob.glob(f"{data_dir}/*/summary.json")):
        run = path.split("/")[-2]
        if run.startswith(("smoke", "confirm")):
            continue
        s = json.load(open(path))
        s["run"] = run
        groups[condition_of(run)].append(s)
    return groups


def valid(runs: list[dict]) -> tuple[list[dict], list[str]]:
    ok = [r for r in runs if not r.get("harness_failure")]
    excluded = [r["run"] for r in runs if r.get("harness_failure")]
    return ok, excluded


def frac(runs: list[dict], pred) -> tuple[int, int]:
    return sum(1 for r in runs if pred(r)), len(runs)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data")
    ap.add_argument("--out")
    args = ap.parse_args()
    groups = load(args.data)

    report: dict = {"conditions": {}, "decisions": {}, "exclusions": {}}
    for cond, runs in sorted(groups.items()):
        ok, excluded = valid(runs)
        report["exclusions"][cond] = excluded
        med = lambda key: sorted(r[key] for r in ok if isinstance(r.get(key), (int, float)))
        d = med("delivery_ratio")
        report["conditions"][cond] = {
            "n_total": len(runs), "n_valid": len(ok),
            "delivery_ratio_median": d[len(d) // 2] if d else None,
            "recovery_censored_fraction": (
                sum(1 for r in ok if r.get("recovery", {}).get("censored")) / len(ok) if ok else None),
        }

    def zero_event(cond: str) -> dict:
        ok, _ = valid(groups.get(cond, []))
        k, n = frac(ok, lambda r: not r.get("forwarded_attack_exceeds_tolerance"))
        return {"criterion": f"forwarded <= {TOL} packets in all valid runs",
                "passed_runs": k, "n": n, "pass": n > 0 and k == n,
                "precision_one_sided_95_upper": 0.139 if k == n and n == 20 else None}

    def rejected_ratio(cond: str, count_key: str) -> dict:
        ok, _ = valid(groups.get(cond, []))
        def pred(r):
            log = r.get("attack_log", {})
            sent = log.get("replayed_total") if count_key == "replayed_total" else log.get("sent")
            return sent is not None and sent > 0 and r.get("robot_rejected_delta", 0) >= 0.99 * sent
        k, n = frac(ok, pred)
        return {"criterion": f"robot rejected >= 0.99 x {count_key}", "passed_runs": k, "n": n,
                "pass": n > 0 and k == n}

    h1a, h1b = zero_event("a4-replay"), rejected_ratio("a4-replay", "replayed_total")
    h2a, h2b = zero_event("a5-corrupt"), rejected_ratio("a5-corrupt", "sent")
    report["decisions"]["H1"] = {"forwarding": h1a, "rejection": h1b,
                                 "pass": h1a["pass"] and h1b["pass"]}
    report["decisions"]["H2"] = {"forwarding": h2a, "rejection": h2b,
                                 "pass": h2a["pass"] and h2b["pass"]}

    ok1, _ = valid(groups.get("a1-fdi-exposed", []))
    k1, n1 = frac(ok1, lambda r: r.get("h3_attributable_motion_event"))
    ok2, _ = valid(groups.get("a2-fdi-offpath", []))
    k2, n2 = frac(ok2, lambda r: r.get("attributed_samples", 0) == 0 and r.get("invariant_violations", 0) == 0)
    ok3, _ = valid(groups.get("a3-fdi-insider", []))
    k3, n3 = frac(ok3, lambda r: r.get("h3_attributable_motion_event"))
    report["decisions"]["H3"] = {
        "A1_event": {"passed_runs": k1, "n": n1, "criterion": ">= 18/20", "pass": n1 >= 20 and k1 >= 18},
        "A2_blocked": {"passed_runs": k2, "n": n2, "criterion": "20/20 zero", "pass": n2 >= 20 and k2 == n2},
        "A3_insider_residual": {"passed_runs": k3, "n": n3, "note": "expected positive, reported not gated"},
    }
    report["decisions"]["H4"] = zero_event("a7-authbypass")

    ok6, _ = valid(groups.get("a6c-dos-50k", []))
    k6, n6 = frac(ok6, lambda r: isinstance(r.get("delivery_ratio"), (int, float)) and r["delivery_ratio"] < 0.95)
    report["decisions"]["H5"] = {"passed_runs": k6, "n": n6, "criterion": ">= 27/30 delivery < 0.95",
                                 "pass": n6 >= 30 and k6 >= 27}

    text = json.dumps(report, indent=2)
    if args.out:
        open(args.out, "w").write(text + "\n")
    print(text)


if __name__ == "__main__":
    main()
