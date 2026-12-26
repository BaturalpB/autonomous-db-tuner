import pytest

import audit_benchmark as audit
import concurrency_bench as bench


def test_container_counters():
    raw = "usage_usec 130\nuser_usec 80\n450\n8:1 rbytes=5 wbytes=7\n8:2 rbytes=4 wbytes=1"
    assert audit.counters(raw) == dict(cpu_us=130, memory=450, read_bytes=9, write_bytes=8)
    with pytest.raises(ValueError):
        audit.counters("")


def test_nearest_rank(monkeypatch):
    class Conn:
        def execute(self, query):
            return self

        def fetchall(self):
            return []

    clock = iter([0, 0, 1, 1, 3, 3, 6, 6, 10])
    monkeypatch.setattr(bench, "perf_counter", lambda: next(clock))
    result = bench.measure([Conn()], 4, None)
    assert result["p50_ms"] == 2000
    assert result["p95_ms"] == result["p99_ms"] == 4000
    assert result["tps"] == .4


def test_model_path_restored(monkeypatch):
    def fail():
        raise RuntimeError("training failed")

    original = audit.ml_predictor.MODEL
    monkeypatch.setattr(audit.ml_predictor, "train", fail)
    with pytest.raises(RuntimeError):
        audit.evaluate_ml()
    assert audit.ml_predictor.MODEL == original


def test_template_variants():
    import dataset_builder as builder
    assert len(builder.WORKLOAD) == 10
    for label in builder.WORKLOAD:
        queries = list(builder.variants(label))
        assert len(queries) == 50
        assert len(set(queries)) >= 3


def test_dataset_training_and_rollback(db, tmp_path, monkeypatch):
    import csv
    import dataset_builder as builder
    import ml_predictor as model

    def indexes():
        return db.execute("SELECT indexname FROM pg_indexes WHERE schemaname='tuner_v03' ORDER BY 1").fetchall()

    original = indexes()
    variants = builder.variants
    monkeypatch.setattr(builder, "variants", lambda label: [next(variants(label))])
    rows = list(builder.collect(db))
    assert len(rows) == 20 and indexes() == original
    for label in builder.WORKLOAD:
        assert {r["indexed"] for r in rows if r["query_id"] == label + "-0"} == {0, 1}
    monkeypatch.setattr(model, "ROOT", tmp_path)
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    (tmp_path / "data").mkdir()
    with (tmp_path / "data/query_metrics.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
    result = audit.evaluate_ml()
    assert result["rows"] == 20 and result["folds"] == 5
    assert result["planner_model"]["GroupKFold"]["mae_ms"] >= 0
