import pyarrow as pa
import pytest

from eval_gate.decide import RowResult, decide
from eval_gate.report import markdown
from eval_gate.sources import table_to_run


def run(scores, errors=(), extra=None):
    return {f"r{i}": RowResult(score=s, error=("boom" if i in errors else None), extra=extra or {})
            for i, s in enumerate(scores)}


GOOD = [1.0] * 90 + [0.0] * 10


def test_identical_runs_pass():
    v = decide([run(GOOD)] * 3, [run(GOOD)] * 3)
    assert v.passed and v.drop == 0


def test_clear_regression_blocks_and_lists_flipped_rows():
    bad = [0.0] * 20 + [1.0] * 70 + [0.0] * 10
    v = decide([run(GOOD)] * 3, [run(bad)] * 3)
    assert not v.passed
    assert len(v.flipped_rows) == 20
    assert "Rows that went from pass to fail" in markdown(v, "intent-match")


def test_row_errors_count_even_if_scores_look_fine():
    # a SUCCEEDED run where some rows still carry output_error
    v = decide([run(GOOD)] * 3, [run(GOOD, errors={0, 1})] * 3)
    assert not v.passed
    assert v.new_error_rows == ["r0", "r1"]


def test_drop_inside_baseline_noise_does_not_block():
    a = [1.0] * 85 + [0.0] * 15
    b = [1.0] * 92 + [0.0] * 8
    c = [1.0] * 88 + [0.0] * 12          # within the spread of a/b
    v = decide([run(a), run(b), run(a)], [run(c)] * 3)
    assert v.passed


def test_budget_on_extra_column():
    v = decide([run(GOOD, extra={"latency_ms": 500})] * 3, [run(GOOD, extra={"latency_ms": 2000})] * 3,
               budgets={"latency_ms": ("p95", 1200.0)})
    assert not v.passed and "latency_ms" in v.budget_failures[0]


def test_missing_rows_are_scored_as_zero_and_reported():
    cand = run(GOOD)
    del cand["r0"]
    v = decide([run(GOOD)] * 3, [cand] * 3)
    assert any("missing" in r for r in v.reasons)


def test_table_to_run_reads_chalk_result_columns():
    # column names per chalkcompute.DatasetClient.read docstring (2.15.3)
    t = pa.table({"id": ["a", "b", "c"], "output": ["x", None, "z"],
                  "output_error": [None, "TimeoutError", None],
                  "intent-match_value": [1.0, None, 0.0], "intent-match_error": [None, None, "judge failed"]})
    r = table_to_run(t, "intent-match")
    assert r["a"].score == 1.0 and r["a"].error is None
    assert r["b"].error.startswith("output_error")
    assert r["c"].error.startswith("intent-match_error")


def test_table_to_run_names_missing_columns():
    with pytest.raises(KeyError):
        table_to_run(pa.table({"id": ["a"]}), "intent-match")
