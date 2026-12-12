"""Synthetic runs for the demo and for measuring the gate's own error rates.

Nothing here comes from Chalk. Each row has a fixed "difficulty" p (the chance
an LLM-judged answer passes); every run re-samples the judge, so unchanged code
still produces a slightly different mean each time, which is the noise the gate
has to tolerate.
"""
from __future__ import annotations

import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from eval_gate import report  # noqa: E402
from eval_gate.decide import RowResult, decide  # noqa: E402

N_ROWS, K = 120, 3


def rows(seed: int = 1, n: int = N_ROWS):
    rng = random.Random(seed)
    return {f"row-{i:03d}": rng.choice([0.97, 0.95, 0.9, 0.85, 0.6]) for i in range(n)}


def run(p: dict, rng: random.Random, *, broken=(), errors=(), latency=650.0):
    out = {}
    for i, pi in p.items():
        if i in errors:
            out[i] = RowResult(score=None, error="output_error: TimeoutError", extra={"latency_ms": latency})
            continue
        q = 0.05 if i in broken else pi
        out[i] = RowResult(score=1.0 if rng.random() < q else 0.0,
                           extra={"latency_ms": rng.gauss(latency, latency * 0.25)})
    return out


SCENARIOS = {
    "no code change":            dict(slug="no_change"),
    "prompt edit breaks 12 rows": dict(slug="prompt_edit", broken=12),
    "SUCCEEDED, 6 rows errored": dict(slug="errored_rows", errors=6),
    "latency doubled":            dict(slug="latency", latency=1300.0),
}


def scenario_runs(name, seed=11):
    p = rows()
    ids = list(p)
    rng = random.Random(seed)
    cfg = SCENARIOS[name]
    broken = set(random.Random(3).sample([i for i in ids if p[i] >= 0.9], cfg.get("broken", 0)))
    errors = set(random.Random(4).sample(ids, cfg.get("errors", 0)))
    base = [run(p, rng) for _ in range(K)]
    cand = [run(p, rng, broken=broken, errors=errors, latency=cfg.get("latency", 650.0)) for _ in range(K)]
    return base, cand


def dump(run_, path):
    path.write_text(json.dumps({"rows": [{"id": i, "score": r.score, "error": r.error, "extra": dict(r.extra)}
                                         for i, r in run_.items()]}, indent=0))


def error_rates(trials=200, broken=6, k=K, n=N_ROWS):
    """False blocks on unchanged code, and catches when `broken` reliable rows start failing."""
    p = rows(n=n)
    ids = [i for i in p if p[i] >= 0.9]
    false_blocks = caught = 0
    for t in range(trials):
        rng = random.Random(1000 + t)
        base = [run(p, rng) for _ in range(k)]
        same = [run(p, rng) for _ in range(k)]
        false_blocks += not decide(base, same).passed
        bad = set(random.Random(t).sample(ids, broken))
        worse = [run(p, rng, broken=bad) for _ in range(k)]
        caught += not decide(base, worse).passed
    return false_blocks, caught, trials


if __name__ == "__main__":
    budgets = {"latency_ms": ("p95", 1200.0)}
    fx = Path(__file__).parent / "fixtures"
    fx.mkdir(exist_ok=True)
    print(f"chalk-eval-gate demo: {N_ROWS} rows, {K} baseline runs vs {K} candidate runs, scorer intent-match\n")
    for name in SCENARIOS:
        b, c = scenario_runs(name)
        slug = SCENARIOS[name]["slug"]
        for j, r in enumerate(b):
            dump(r, fx / f"{slug}_base{j}.json")
        for j, r in enumerate(c):
            dump(r, fx / f"{slug}_cand{j}.json")
        print(report.terminal(decide(b, c, budgets=budgets), "intent-match", name))
    if "--rates" in sys.argv:
        print("\nThe gate's own error rates on synthetic data (200 trials per cell):")
        print("  runs per side | false blocks (no change) | caught: 6 rows broken | caught: 12 rows broken")
        for k in (3, 5):
            fb, c6, n = error_rates(broken=6, k=k)
            _, c12, _ = error_rates(broken=12, k=k)
            print(f"  k={k:<12}| {fb:>3}/{n:<20}| {c6:>3}/{n:<18}| {c12:>3}/{n}")
    if "--size" in sys.argv:
        print("\nHow many rows a 5% drop needs (5% of rows start failing, k=5, 200 trials per cell):")
        print("  rows | false blocks (no change) | caught")
        for n_rows in (120, 240, 480, 960):
            fb, c, n = error_rates(broken=n_rows // 20, k=5, n=n_rows)
            print(f"  {n_rows:<5}| {fb:>3}/{n:<20}| {c:>3}/{n}")
