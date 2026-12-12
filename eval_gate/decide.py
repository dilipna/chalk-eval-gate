"""The gate's decision rule. Pure Python, no Chalk dependency, fully unit-tested.

Inputs are k baseline runs (main) and k candidate runs (the pull request) of the
same evaluation on the same pinned dataset revision. Each run is a mapping
row_id -> RowResult.

The rule, in order:
1. Row errors are failures. A run can be SUCCEEDED while `output_error` or
   `<scorer>_error` is set on some rows; those rows score 0 here, and any row
   that errors on the candidate but not on the baseline is reported.
2. Compare per row, not just averages. Both sides scored the same rows, so the
   per-row difference (paired) has much less variance than two means.
3. Only fail when the drop is bigger than the noise. The noise band comes from
   the baseline's own repeated runs on unchanged code (two standard errors of a
   k-run mean difference); a drop must exceed it (and a floor, default 0.02)
   AND a paired bootstrap must put the 95% interval of the drop above zero.
4. Optional per-row budgets (for example p95 of a latency column) fail
   independently of quality.
"""
from __future__ import annotations

import random
import statistics
from dataclasses import dataclass, field
from typing import Mapping, Sequence


@dataclass(frozen=True)
class RowResult:
    score: float | None          # <scorer>_value
    error: str | None = None     # output_error or <scorer>_error
    extra: Mapping[str, float] = field(default_factory=dict)  # optional numeric columns


Run = Mapping[str, RowResult]


@dataclass
class Verdict:
    passed: bool
    baseline_mean: float
    candidate_mean: float
    drop: float
    allowed_drop: float
    ci_low: float
    ci_high: float
    noise_band: float
    new_error_rows: list[str]
    flipped_rows: list[tuple[str, float, float]]  # row, baseline, candidate (mean over runs)
    budget_failures: list[str]
    reasons: list[str]


def _row_score(r: RowResult | None) -> float:
    if r is None or r.error or r.score is None:
        return 0.0
    return float(r.score)


def _run_mean(run: Run, rows: Sequence[str]) -> float:
    return statistics.fmean(_row_score(run.get(i)) for i in rows)


def _per_row_mean(runs: Sequence[Run], rows: Sequence[str]) -> dict[str, float]:
    return {i: statistics.fmean(_row_score(r.get(i)) for r in runs) for i in rows}


def _p(values: list[float], q: float) -> float:
    v = sorted(values)
    if not v:
        return float("nan")
    k = (len(v) - 1) * q
    lo, hi = int(k), min(int(k) + 1, len(v) - 1)
    return v[lo] + (v[hi] - v[lo]) * (k - lo)


def bootstrap_drop_ci(diffs: list[float], *, iters: int = 2000, seed: int = 7) -> tuple[float, float]:
    """95% interval of mean(baseline - candidate) over rows, resampling rows."""
    rng = random.Random(seed)
    n = len(diffs)
    means = sorted(statistics.fmean(diffs[rng.randrange(n)] for _ in range(n)) for _ in range(iters))
    return means[int(0.025 * iters)], means[int(0.975 * iters) - 1]


def decide(baseline: Sequence[Run], candidate: Sequence[Run], *, min_drop: float = 0.02,
           budgets: Mapping[str, tuple[str, float]] | None = None, flip_threshold: float = 0.5) -> Verdict:
    """budgets: {"latency_ms": ("p95", 1200.0)} fails if the candidate's p95 of that column exceeds the limit."""
    if not baseline or not candidate:
        raise ValueError("need at least one baseline run and one candidate run")
    rows = sorted(set().union(*[set(r) for r in baseline]))
    missing = sorted(set(rows) - set().union(*[set(r) for r in candidate]))
    reasons: list[str] = []
    if missing:
        reasons.append(f"{len(missing)} baseline rows are missing from the candidate runs (scored as 0)")

    base_means = [_run_mean(r, rows) for r in baseline]
    cand_means = [_run_mean(r, rows) for r in candidate]
    # Noise: how much the mean of k runs moves on unchanged code. The spread of
    # single-run means (stdev) shrinks by sqrt(k) for a k-run mean, and comparing
    # two such means doubles the variance; allow two standard errors.
    sd = statistics.stdev(base_means) if len(base_means) > 1 else 0.0
    noise = 2 * sd * (2 / len(base_means)) ** 0.5
    allowed = max(noise, min_drop)

    b_row = _per_row_mean(baseline, rows)
    c_row = _per_row_mean(candidate, rows)
    diffs = [b_row[i] - c_row[i] for i in rows]
    drop = statistics.fmean(diffs)
    lo, hi = bootstrap_drop_ci(diffs)

    def errored(runs: Sequence[Run], i: str) -> bool:
        return any((r.get(i) is None) or bool(r.get(i).error) for r in runs)

    new_errors = [i for i in rows if errored(candidate, i) and not errored(baseline, i)]
    flipped = [(i, b_row[i], c_row[i]) for i in rows if b_row[i] >= flip_threshold > c_row[i]]

    budget_fail = []
    for col, (stat, limit) in (budgets or {}).items():
        vals = [r[i].extra[col] for r in candidate for i in rows if i in r and col in r[i].extra]
        if not vals:
            budget_fail.append(f"{col}: no values found in candidate runs")
            continue
        q = {"p50": 0.5, "p90": 0.9, "p95": 0.95, "p99": 0.99, "mean": None}[stat]
        got = statistics.fmean(vals) if q is None else _p(vals, q)
        if got > limit:
            budget_fail.append(f"{col} {stat} {got:.1f} > budget {limit:.1f}")

    quality_fail = drop > allowed and lo > 0
    if quality_fail:
        reasons.append(f"score dropped {drop:.3f}, more than the allowed {allowed:.3f} "
                       f"(95% CI of the drop {lo:.3f} to {hi:.3f})")
    elif drop > allowed:
        reasons.append(f"score dropped {drop:.3f} but the 95% CI ({lo:.3f} to {hi:.3f}) includes 0: not blocking")
    if new_errors:
        reasons.append(f"{len(new_errors)} rows error on the candidate but not on the baseline")
    reasons += budget_fail

    passed = not quality_fail and not new_errors and not budget_fail
    return Verdict(passed, statistics.fmean(base_means), statistics.fmean(cand_means), drop, allowed, lo, hi,
                   noise, new_errors, flipped, budget_fail, reasons)
