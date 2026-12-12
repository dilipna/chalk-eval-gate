"""eval-gate CLI.

Live (inside CI, after chalk-ai/deploy-action):
  eval-gate --scorer intent-match --baseline-run R1 R2 R3 --candidate-run C1 C2 C3 --comment out.md

Offline (fixtures):
  eval-gate --scorer intent-match --baseline-json a.json b.json --candidate-json c.json d.json
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import report
from .decide import decide
from .sources import load_chalk_run, load_json_run


def parse_budget(s: str) -> tuple[str, tuple[str, float]]:
    # "latency_ms:p95<=1200"
    col, rest = s.split(":", 1)
    stat, limit = rest.split("<=", 1)
    return col, (stat, float(limit))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="eval-gate", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--scorer", required=True)
    ap.add_argument("--baseline-run", nargs="*", default=[], help="Chalk evaluation run ids on main")
    ap.add_argument("--candidate-run", nargs="*", default=[], help="Chalk evaluation run ids for this PR")
    ap.add_argument("--baseline-json", nargs="*", default=[])
    ap.add_argument("--candidate-json", nargs="*", default=[])
    ap.add_argument("--id-column", default="id")
    ap.add_argument("--min-drop", type=float, default=0.02)
    ap.add_argument("--budget", action="append", default=[], help='e.g. "latency_ms:p95<=1200"')
    ap.add_argument("--comment", help="write a Markdown PR comment here")
    a = ap.parse_args(argv)

    budgets = dict(parse_budget(b) for b in a.budget)
    extra = list(budgets)
    base = [load_json_run(p) for p in a.baseline_json] + \
           [load_chalk_run(r, a.scorer, id_column=a.id_column, extra_columns=extra)[0] for r in a.baseline_run]
    cand = [load_json_run(p) for p in a.candidate_json] + \
           [load_chalk_run(r, a.scorer, id_column=a.id_column, extra_columns=extra)[0] for r in a.candidate_run]
    v = decide(base, cand, min_drop=a.min_drop, budgets=budgets)
    print(report.terminal(v, a.scorer))
    if a.comment:
        Path(a.comment).write_text(report.markdown(v, a.scorer))
    return 0 if v.passed else 1


if __name__ == "__main__":
    sys.exit(main())
