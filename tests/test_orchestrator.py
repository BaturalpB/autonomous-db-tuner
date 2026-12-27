from datetime import datetime
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

import api
import health_score
import orchestrator as cycle
import simulator
from bandit_agent import BanditAgent
from budget_optimizer import knapsack
from root_cause import root_cause


def test_priority_and_safe_fallback(monkeypatch):
    rows = []
    monkeypatch.setattr(cycle.workload_collector, "collect", lambda db: {"queries": rows})
    rows.append(dict(query="SELECT pg_sleep(10)", weighted_cost_ms=200))
    assert cycle.targets(None)[0] == "demo"
    normalized = cycle.WORKLOAD["Q5"].replace("'Izmir'", "$1").replace("600", "$2").replace("25", "$3")
    rows.extend([dict(query=cycle.WORKLOAD["Q4"], weighted_cost_ms=5),
                 dict(query=normalized, weighted_cost_ms=80)])
    skipped = []
    source, targets = cycle.targets(None, skipped)
    assert source == "pg_stat_statements"
    assert len(targets) == 1 and targets[0][0] == "Q4"
    assert skipped[0]["status"] == "skipped_unparameterized"


def test_hypopg_options(monkeypatch):
    db = MagicMock()
    db.execute.return_value.fetchone.return_value = (10,)
    costs = iter([100, 90, 80, 70, 60])
    monkeypatch.setattr(simulator, "explain", lambda *_: {"Total Cost": next(costs)})
    options = list(simulator.simulate_options(db, [cycle.WORKLOAD["Q5"]]))
    assert {s.kind for s, _ in options} == {"btree", "partial", "covering", "brin"}
    assert all("pg_temp" in s.ddl(temporary=True) for s, _ in options)
    items = [item for _, item in options]
    assert knapsack(items, 10)["selected"] == [items[-1]]
    assert knapsack(items, 9)["selected"] == []
    assert sum("hypopg_create_index" in str(c) for c in db.execute.call_args_list) == 4


@pytest.mark.parametrize("verify,budget,action", [(False, 100, "add_index"),
                                                  (True, 100, "add_index"),
                                                  (True, 0, "no_op")])
def test_cycle(monkeypatch, tmp_path, verify, budget, action):
    db = MagicMock()
    query = cycle.WORKLOAD["Q5"]
    monkeypatch.setattr(cycle, "targets", lambda *_: ("demo", [("Q5", query, None)]))
    agent = BanditAgent(tmp_path / "policy.db")
    monkeypatch.setattr(cycle, "BanditAgent", lambda: agent)
    spec = list(simulator.index_options(query))[1]
    item = dict(index=spec.ddl(trial=True), size_bytes=10, cost_drop=50, query_gains=[50])
    monkeypatch.setattr(cycle, "plan_budget", lambda *_: (
        knapsack([item], budget), {spec.ddl(trial=True): spec}))
    monkeypatch.setattr(cycle, "replay_pending", lambda *_: 0)
    plan = {"Node Type": "Seq Scan", "Plan Rows": 1, "Actual Rows": 1, "Total Cost": 100}
    db.execute.return_value.fetchone.side_effect = [([{"Plan": plan}],)] * 2 + [(20,)]
    monkeypatch.setattr(cycle, "runtime", MagicMock(side_effect=[10, 5]))
    monkeypatch.setattr(cycle, "measure", MagicMock(return_value={
        "operations": {"INSERT": {"slowdown_pct": 10}}}))
    save = MagicMock()
    monkeypatch.setattr("history.record", save)
    report = cycle.run_cycle(db, verify, budget)
    row = report["results"][0]
    assert row["action"] == action
    assert save.call_count == agent.state()["arms"][action]["count"] == int(verify)
    db.transaction.assert_any_call(force_rollback=True)
    if verify:
        assert save.call_args.kwargs["cycle"]["reward"] == row["reward"]
        assert row["reward"] == pytest.approx(.2 if budget else .5)
        assert report["used_bytes"] == (20 if budget else 0)
    else:
        cycle.runtime.assert_not_called()


@pytest.mark.parametrize("action", ["rewrite_query", "tune_config", "analyze_stats"])
def test_other_actions(monkeypatch, action):
    db = MagicMock()
    monkeypatch.setattr(cycle, "runtime", MagicMock(side_effect=[10, 8]))
    query = "SELECT id FROM orders WHERE EXTRACT(YEAR FROM created_at)=2020"
    db.execute.return_value.fetchone.return_value = (True,)
    if action == "tune_config":
        monkeypatch.setattr(cycle, "tune_config", lambda *a, **k: {"best_config": {"work_mem": "2MB"}})
    _, rewrite = cycle.inspect_query(cycle.parse_query(query))
    result = cycle.verify_action(db, action, query, rewrite, None, 0)
    assert result["latency_improvement"] == .2
    if action == "rewrite_query":
        assert rewrite and cycle.runtime.call_args.args[1] == rewrite
    else:
        assert db.execute.called


def test_ml_diagnostics(monkeypatch):
    rows = [(i, datetime.now(), "unknown", "idx", 20, None, None, 100, 100-i, i)
            for i in [95, *range(30)]]
    db = MagicMock()
    report = root_cause(db, rows)
    assert "IsolationForest" in report["incidents"][0]["alerts"][0]
    monkeypatch.setattr(health_score, "recent_history", lambda _: rows)
    monkeypatch.setattr(health_score, "audit_indexes", lambda _: [])
    db.execute.return_value.fetchone.side_effect = [(100, 0, 0, 1), (1, 0, 1, 0), (0,), (1,)]
    health = health_score.health_score(db)
    assert "IsolationForest" in health["alerts"][0]
    assert health["breakdown"][0]["score"] < 100


def test_endpoint(monkeypatch):
    monkeypatch.setitem(api.app.dependency_overrides, api.exclusive_db, lambda: MagicMock())
    run = MagicMock(return_value={"results": []})
    monkeypatch.setattr(api, "run_cycle", run)
    client = TestClient(api.app)
    assert client.post("/orchestrate/run?budget_bytes=-1").status_code == 422
    assert client.post("/orchestrate/run?verify=false&budget_bytes=42").status_code == 200
    assert run.call_args.args[1:] == (False, 42)
