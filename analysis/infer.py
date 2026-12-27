"""Frozen inferential/descriptive analysis for protocol v2 (stdlib only).

Per PROTOCOL.md: all baseline comparisons are DESCRIPTIVE (no confirmatory
alpha, no multiplicity correction claimed). Primary endpoints are the
pre-registered binary decision rules, evaluated with Clopper-Pearson CIs.

Usage:
  infer.py compare --baseline data/b0-* --condition data/n1-* --metric delivery_ratio
  infer.py proportion --successes 0 --n 20
  infer.py pool-health --runs data/a6c-* --endpoint robot

compare reads summary.json from each run directory (produced by
metrics.py --out). Bootstrap seed 20261215, 10000 resamples, percentile CI.
"""
from __future__ import annotations

import argparse
import glob
import json
import math
import random
import statistics
from typing import Any


def _betacf(a: float, b: float, x: float) -> float:
    MAXIT, EPS, FPMIN = 200, 3e-12, 1e-300
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c, d = 1.0, 1.0 - qab * x / qap
    if abs(d) < FPMIN:
        d = FPMIN
    d = 1.0 / d
    h = d
    for m in range(1, MAXIT + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < FPMIN:
            d = FPMIN
        c = 1.0 + aa / c
        if abs(c) < FPMIN:
            c = FPMIN
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < FPMIN:
            d = FPMIN
        c = 1.0 + aa / c
        if abs(c) < FPMIN:
            c = FPMIN
        d = 1.0 / d
        de = d * c
        h *= de
        if abs(de - 1.0) < EPS:
            break
    return h


def betainc(a: float, b: float, x: float) -> float:
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    lbeta = math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
    front = math.exp(lbeta + a * math.log(x) + b * math.log(1.0 - x))
    if x < (a + 1.0) / (a + b + 2.0):
        return front * _betacf(a, b, x) / a
    return 1.0 - math.exp(lbeta + b * math.log(1.0 - x) + a * math.log(x)) * _betacf(b, a, 1.0 - x) / b


def beta_ppf(p: float, a: float, b: float) -> float:
    lo, hi = 0.0, 1.0
    for _ in range(200):
        mid = (lo + hi) / 2
        if betainc(a, b, mid) < p:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def clopper_pearson(k: int, n: int, alpha: float = 0.05) -> tuple[float, float]:
    lo = 0.0 if k == 0 else beta_ppf(alpha / 2, k, n - k + 1)
    hi = 1.0 if k == n else beta_ppf(1 - alpha / 2, k + 1, n - k)
    return lo, hi


def _rankdata(xs: list[float]) -> list[float]:
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    ranks = [0.0] * len(xs)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        avg = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            ranks[order[k]] = avg
        i = j + 1
    return ranks


def mann_whitney(x: list[float], y: list[float]) -> dict[str, Any]:
    """Two-sided MWU, normal approximation with tie correction."""
    n1, n2 = len(x), len(y)
    if n1 == 0 or n2 == 0:
        return {"error": "empty group"}
    ranks = _rankdata(x + y)
    r1 = sum(ranks[:n1])
    u1 = r1 - n1 * (n1 + 1) / 2
    u2 = n1 * n2 - u1
    u = min(u1, u2)
    mu = n1 * n2 / 2
    combined = x + y
    tie_counts: dict[float, int] = {}
    for v in combined:
        tie_counts[v] = tie_counts.get(v, 0) + 1
    n = n1 + n2
    tie_term = sum(t**3 - t for t in tie_counts.values())
    sigma = math.sqrt(n1 * n2 / 12 * ((n + 1) - tie_term / (n * (n - 1))))
    z = (u - mu) / sigma if sigma > 0 else 0.0
    p = math.erfc(abs(z) / math.sqrt(2))
    r_rb = 1 - 2 * u1 / (n1 * n2)  # rank-biserial, positive = x tends larger
    return {"U": u, "z": z, "p_two_sided": p, "rank_biserial": r_rb,
            "n1": n1, "n2": n2, "note": "descriptive, no confirmatory alpha"}


def bootstrap_median_diff(x: list[float], y: list[float], reps: int = 10000,
                          seed: int = 20261215) -> dict[str, Any]:
    rng = random.Random(seed)
    diffs = []
    for _ in range(reps):
        bx = [rng.choice(x) for _ in x]
        by = [rng.choice(y) for _ in y]
        diffs.append(statistics.median(bx) - statistics.median(by))
    diffs.sort()
    return {
        "median_diff": statistics.median(x) - statistics.median(y),
        "ci95": [diffs[int(0.025 * reps)], diffs[int(0.975 * reps) - 1]],
        "reps": reps, "seed": seed,
    }


def load_summaries(patterns: list[str], metric: str) -> list[float]:
    vals = []
    for pattern in patterns:
        for path in sorted(glob.glob(pattern)):
            spath = path if path.endswith("summary.json") else f"{path.rstrip('/')}/summary.json"
            try:
                s = json.load(open(spath))
            except FileNotFoundError:
                continue
            if s.get("harness_failure"):
                continue
            v = s.get(metric)
            if isinstance(v, (int, float)):
                vals.append(float(v))
    return vals


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("compare")
    c.add_argument("--baseline", nargs="+", required=True)
    c.add_argument("--condition", nargs="+", required=True)
    c.add_argument("--metric", default="delivery_ratio")
    p = sub.add_parser("proportion")
    p.add_argument("--successes", type=int, required=True)
    p.add_argument("--n", type=int, required=True)
    h = sub.add_parser("pool-health")
    h.add_argument("--runs", nargs="+", required=True)
    h.add_argument("--endpoint", choices=["robot", "console"], default="robot")
    args = ap.parse_args()

    if args.cmd == "compare":
        x = load_summaries(args.baseline, args.metric)
        y = load_summaries(args.condition, args.metric)
        out = {
            "metric": args.metric, "n_baseline": len(x), "n_condition": len(y),
            "baseline_median": statistics.median(x) if x else None,
            "condition_median": statistics.median(y) if y else None,
            "mann_whitney": mann_whitney(x, y),
            "bootstrap_median_diff_condition_minus_baseline": bootstrap_median_diff(y, x) if x and y else None,
        }
    elif args.cmd == "proportion":
        lo, hi = clopper_pearson(args.successes, args.n)
        out = {"successes": args.successes, "n": args.n,
               "proportion": args.successes / args.n,
               "clopper_pearson_95": [lo, hi],
               "one_sided_95_upper": 1 - 0.05 ** (1 / args.n) if args.successes == 0 else None}
    else:
        rtts: list[float] = []
        for pattern in args.runs:
            for path in sorted(glob.glob(pattern)):
                rpath = f"{path.rstrip('/')}/record.jsonl"
                try:
                    fh = open(rpath)
                except FileNotFoundError:
                    continue
                with fh:
                    for line in fh:
                        rec = json.loads(line)
                        if rec.get("kind") == args.endpoint and rec.get("ok"):
                            rtts.append(rec["rtt_ms"])
        s = sorted(rtts)
        out = {"endpoint": args.endpoint, "n_pooled": len(s),
               "median": statistics.median(s) if s else None,
               "p95": s[max(0, math.ceil(0.95 * len(s)) - 1)] if s else None,
               "p99": s[max(0, math.ceil(0.99 * len(s)) - 1)] if s else None}
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
