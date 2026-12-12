"""Render a verdict as a pull-request comment (Markdown) and as terminal text."""
from __future__ import annotations

from .decide import Verdict


def markdown(v: Verdict, scorer: str, *, max_rows: int = 10) -> str:
    head = "### ✅ Eval gate passed" if v.passed else "### ❌ Eval gate blocked this change"
    lines = [head, "",
             f"| | baseline (main) | this PR |", "|---|---:|---:|",
             f"| `{scorer}` mean | {v.baseline_mean:.3f} | {v.candidate_mean:.3f} |", "",
             f"Drop {v.drop:+.3f}, allowed {v.allowed_drop:.3f} (noise band {v.noise_band:.3f}), "
             f"95% CI of the drop [{v.ci_low:.3f}, {v.ci_high:.3f}].", ""]
    if v.reasons:
        lines += ["**Why:**"] + [f"- {r}" for r in v.reasons] + [""]
    if v.flipped_rows:
        lines += [f"**Rows that went from pass to fail** ({len(v.flipped_rows)}):", "",
                  "| row | baseline | this PR |", "|---|---:|---:|"]
        lines += [f"| `{i}` | {b:.2f} | {c:.2f} |" for i, b, c in v.flipped_rows[:max_rows]]
        if len(v.flipped_rows) > max_rows:
            lines.append(f"| … {len(v.flipped_rows) - max_rows} more | | |")
    return "\n".join(lines)


def terminal(v: Verdict, scorer: str, label: str = "") -> str:
    tag = "PASS " if v.passed else "BLOCK"
    s = (f"[{tag}] {label:<28} {scorer}: {v.baseline_mean:.3f} -> {v.candidate_mean:.3f}  "
         f"drop {v.drop:+.3f} (allowed {v.allowed_drop:.3f}, CI [{v.ci_low:+.3f}, {v.ci_high:+.3f}])")
    for r in v.reasons:
        s += f"\n        - {r}"
    return s
