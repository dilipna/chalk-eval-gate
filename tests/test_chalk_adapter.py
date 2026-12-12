"""Runs `load_chalk_run` through the real chalkcompute SDK objects (2.15.x), with only the
network edge replaced: EvaluationClient.get_run and DatasetClient.read. This exercises the
SDK's own from_id -> wait -> result_dataset path and the documented result-table columns.
It is not a live Chalk call."""
import pytest

cc = pytest.importorskip("chalkcompute")
pa = pytest.importorskip("pyarrow")
ev = pytest.importorskip("chalkcompute._evaluation")

from eval_gate.sources import load_chalk_run  # noqa: E402


def make_run(status, client):
    return ev.EvaluationRun(id="run_1", evaluation_id="eval_1", status=status,
                            metadata={"git_sha": "abc123"}, result_dataset_id="ds_1",
                            result_dataset_revision_id="rev_7", _client=client)


@pytest.fixture
def fake_network(monkeypatch):
    calls = {"get_run": 0, "read": []}

    class FakeEvaluationClient:
        def __init__(self, chalk_client=None):
            pass

        def get_run(self, run_id):
            calls["get_run"] += 1
            # first poll RUNNING, then SUCCEEDED, so the SDK's own wait loop runs
            status = ev.EvaluationRunStatus.RUNNING if calls["get_run"] == 1 else ev.EvaluationRunStatus.SUCCEEDED
            return make_run(status, self)

    class FakeDatasetClient:
        def read(self, revision, *, timeout=300.0):
            calls["read"].append(revision)
            return pa.table({"id": ["a", "b", "c"], "output": ["x", "y", None],
                             "output_error": [None, None, "TimeoutError"],
                             "intent_value": [1.0, 0.0, None], "intent_error": [None, None, None],
                             "intent_metadata": ["{}", "{}", "{}"], "latency_ms": [410.0, 520.0, 30000.0]})

    monkeypatch.setattr(ev.time, "sleep", lambda s: None)
    monkeypatch.setattr(ev, "EvaluationClient", FakeEvaluationClient)
    monkeypatch.setattr(cc, "DatasetClient", FakeDatasetClient)
    return calls


def test_load_chalk_run_through_sdk_objects(fake_network):
    run, meta = load_chalk_run("run_1", "intent", extra_columns=["latency_ms"], timeout=5)
    assert fake_network["get_run"] == 2                      # from_id, then one refresh inside wait()
    ref = fake_network["read"][0]
    assert (ref.dataset_id, ref.revision_id) == ("ds_1", "rev_7")
    assert meta == {"git_sha": "abc123"}
    assert run["a"].score == 1.0 and run["b"].score == 0.0
    assert run["c"].error.startswith("output_error")         # SUCCEEDED run, errored row: counted as a failure
    assert run["a"].extra["latency_ms"] == 410.0


def test_failed_run_raises(monkeypatch):
    class Failing:
        def __init__(self, chalk_client=None):
            pass

        def get_run(self, run_id):
            return make_run(ev.EvaluationRunStatus.FAILED, self)

    monkeypatch.setattr(ev, "EvaluationClient", Failing)
    with pytest.raises(ev.EvaluationRunFailedError):
        load_chalk_run("run_1", "intent", timeout=5)
