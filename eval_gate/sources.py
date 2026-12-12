"""Where runs come from.

* `load_chalk_run` reads a real Chalk evaluation run with the `chalkcompute`
  SDK. The column names follow the SDK's own docstring for
  `DatasetClient.read`: an evaluation result has the dataset's columns plus
  `output`, `output_error`, and `<scorer>_value` / `<scorer>_error` per scorer.
  This path is written against chalkcompute 2.15.3 but has NOT been run against
  a live Chalk environment (no account); `table_to_run` is unit-tested on a
  pyarrow table with those columns.
* `load_json_run` reads the demo fixtures (same shape, as JSON).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterable

from .decide import RowResult, Run


def table_to_run(table: Any, scorer: str, *, id_column: str = "id",
                 extra_columns: Iterable[str] = ()) -> Run:
    cols = set(table.column_names)
    need = {id_column, f"{scorer}_value"}
    if not need <= cols:
        raise KeyError(f"result table is missing {sorted(need - cols)}; has {sorted(cols)}")
    data = table.to_pydict()
    n = table.num_rows
    out: dict[str, RowResult] = {}
    for k in range(n):
        err = None
        for c in ("output_error", f"{scorer}_error"):
            if c in data and data[c][k]:
                err = f"{c}: {data[c][k]}"
                break
        extra = {c: float(data[c][k]) for c in extra_columns if c in data and data[c][k] is not None}
        out[str(data[id_column][k])] = RowResult(score=data[f"{scorer}_value"][k], error=err, extra=extra)
    return out


def load_chalk_run(run_id: str, scorer: str, *, id_column: str = "id",
                   extra_columns: Iterable[str] = (), timeout: float = 600.0) -> tuple[Run, dict]:
    import chalkcompute  # imported lazily so the demo and tests need no Chalk credentials

    run = chalkcompute.EvaluationRun.from_id(run_id).wait(timeout=timeout)
    if run.result_dataset is None:
        raise RuntimeError(f"run {run_id} finished as {run.status.value} with no result dataset")
    table = chalkcompute.DatasetClient().read(run.result_dataset)
    return table_to_run(table, scorer, id_column=id_column, extra_columns=extra_columns), dict(run.metadata)


def load_json_run(path: str | Path) -> Run:
    raw = json.loads(Path(path).read_text())
    return {r["id"]: RowResult(score=r.get("score"), error=r.get("error"), extra=r.get("extra", {}))
            for r in raw["rows"]}
