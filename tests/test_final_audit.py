import importlib
from pathlib import Path
import sqlite3
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

import api
import concurrency_bench as bench
import history
import workload_collector
from bandit_agent import BanditAgent, Context, QUERIES
from feedback_analyzer import feedback_summary

ROOT = Path(__file__).resolve().parents[1]


def test_imports():
    for name in ("api", "bandit_agent", "dba_assistant", "dba_report", "root_cause",
                 "history", "tuner_cli", "workload_collector", "concurrency_bench"):
        assert importlib.import_module(name)


def test_cost_buckets_and_distinct_templates():
    query = QUERIES["Q1"]
    with pytest.raises(TypeError):
        Context.from_query(query)
    for cost, bucket in [(99, "low"), (100, "medium"), (1000, "high")]:
        assert Context.from_query(query, cost).key().split(":")[1] == bucket
    assert len({Context.from_query(q, 1200).key() for q in QUERIES.values()}) == 10


def test_complex_import_and_source_reset(tmp_path):
    agent = BanditAgent(tmp_path / "policy.db")
    with sqlite3.connect(agent.path) as db:
        db.execute("CREATE TABLE imported(id INTEGER PRIMARY KEY)")
        db.execute("INSERT INTO imported VALUES(1)")
    costs = {f"C{i}": i * 500 for i in range(1, 6)}
    rows = [(i, "first", label, "idx", 10, None, None, 10, 5, 50)
            for i, label in enumerate(costs, 1)]
    assert agent.warm_start(rows, db_id="a", costs=costs)["count"] == 5
    weights = agent.state()["arms"]["add_index"]["context_weights"]
    assert set(weights) == {Context.from_query(QUERIES[k], v).key() for k, v in costs.items()}
    assert agent.warm_start(rows, db_id="a", costs=costs)["count"] == 0
    assert agent.warm_start(rows, db_id="b", costs=costs)["count"] == 5
    reset = [(1, "second", *rows[0][2:])]
    assert agent.warm_start(reset, db_id="a", costs=costs)["count"] == 1


def test_interval_cost(tmp_path, monkeypatch):
    monkeypatch.setattr(history, "SNAPSHOT_FILE", tmp_path / "stats.db")
    db = MagicMock()
    samples = iter([(10, 100, 10), (11, 220, 20)])

    def execute(sql):
        if sql == workload_collector.STATS:
            calls, total, mean = next(samples)
            return [(1, 2, 3, True, "query", calls, total, calls, mean)]
        return MagicMock(fetchone=lambda: ("source",))

    db.execute.side_effect = execute
    workload_collector.collect(db)
    item = workload_collector.collect(db)["queries"][0]
    assert item["weighted_cost_ms"] == item["total_exec_time_delta"] == 120


@pytest.mark.parametrize("path,expected", [
    ("/history", []), ("/feedback/summary", feedback_summary([])), ("/anomalies", []),
])
def test_read_without_table(monkeypatch, path, expected):
    db = MagicMock()
    db.execute.return_value.fetchone.return_value = (False,)
    monkeypatch.setattr(api, "connect", MagicMock(return_value=MagicMock(__enter__=lambda _: db)))
    response = TestClient(api.app).get(path)
    assert response.status_code == 200 and response.json() == expected
    db.execute.assert_called_once()
    assert db.execute.call_args.args[0].startswith("SELECT to_regclass")


@pytest.mark.parametrize("path", ["/optimize-budget", "/tune-config"])
def test_uninitialized_demo(monkeypatch, path):
    db = MagicMock()
    db.execute.return_value.fetchone.side_effect = [(True,), (False,)]
    monkeypatch.setattr(api, "connect", MagicMock(return_value=MagicMock(__enter__=lambda _: db)))
    response = TestClient(api.app).post(path)
    assert response.status_code == 409
    assert response.json()["detail"] == "Demo schema not initialized; run POST /analyze first"


def test_cleanup_on_failure(monkeypatch):
    db = MagicMock()
    monkeypatch.setattr(bench, "seed", MagicMock())
    monkeypatch.setattr(bench, "measure", MagicMock(side_effect=[{}, RuntimeError("failed")]))
    db.execute.return_value.fetchall.return_value = [("idx_tuner_bench_" + "a"*32,)]
    with pytest.raises(RuntimeError, match="failed"):
        bench.benchmark(db, None, workers=1)
    statements = [s if isinstance(s, str) else s.as_string()
                  for (s,), _ in db.execute.call_args_list]
    drops = [i for i, s in enumerate(statements) if s.startswith("DROP INDEX")]
    creates = [i for i, s in enumerate(statements) if s.startswith("CREATE INDEX")]
    assert len(drops) == 2 and drops[0] < min(creates) <= max(creates) < drops[1]
    assert all('"idx_tuner_bench_' in statements[i] for i in creates)
    assert all('"tuner_v03".' in statements[i] for i in drops)
    assert "pg_advisory_unlock" in statements[-1]


def test_repository_configuration():
    rules = (ROOT / ".gitignore").read_text().splitlines()
    assert {"data/*.csv.part", "models/*.joblib.tmp", ".env.local"} <= set(rules)
    ci = (ROOT / ".github/workflows/ci.yml").read_text()
    assert "pip install -r requirements.txt" in ci
    assert "pytest" in (ROOT / "requirements.txt").read_text()
    docs = (ROOT / "README.md").read_text(encoding="utf8")
    for term in ("--agent --warm-start", "--agent --strategy epsilon_greedy", "--collect",
                 "--ask", "0.739", "6.247 ms", "20%", "%20"):
        assert term in docs
    assert "No pg_stat_statements snapshots" not in docs
    assert "verisi toplamaz" not in docs
