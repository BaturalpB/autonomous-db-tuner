"""v3.5 regression checks with real SQLite, PostgreSQL, HypoPG and sklearn."""
import pytest

import history
from anomaly import detect_ml_anomalies
from bandit_agent import BanditAgent, Context, Feedback
from dba_report import dba_report
from orchestrator import design_features, run_cycle, workload_weight
from root_cause import root_cause
from schema_seed import WORKLOAD
from simulator import index_options
from workload_collector import collect


def test_design_keys_and_sqlite(tmp_path):
    agent = BanditAgent(tmp_path / "policy.db")
    designs = [Context(index_type=kind) for kind in
               ("none", "btree", "partial", "covering", "brin", "expression")]
    designs.extend([Context(index_type="btree", column_count_bucket="2+"),
                    Context(index_type="btree", budget_ratio_bucket="high")])
    for i, ctx in enumerate(designs):
        agent.feedback(Feedback(context=ctx, action="add_index", before_ms=100, after_ms=90-i))
    weights = BanditAgent(agent.path).state()["arms"]["add_index"]["context_weights"]
    assert len(weights) == len(designs)
    assert all(weights[ctx.key()]["count"] == 1 for ctx in designs)


def test_structured_index_features():
    specs = {s.kind: s for s in index_options(WORKLOAD["Q5"])}
    expr, = index_options("SELECT id FROM customers WHERE lower(email) = 'x'")
    assert expr.kind == "expression" and expr.column_count == 1
    assert {k: s.column_count for k, s in specs.items()} == {
        "btree": 2, "partial": 1, "covering": 3, "brin": 1}
    for size, bucket in [(1, "low"), (10, "medium"), (50, "high")]:
        assert design_features(specs["partial"], size, 100) == dict(
            index_type="partial", column_count_bucket="1", budget_ratio_bucket=bucket)


def test_cycle_context_and_replay(db, tmp_path):
    agent = BanditAgent(tmp_path / "agent.db")
    report = run_cycle(db, agent=agent)
    assert report["status"] == "success", report
    arms = agent.state()["arms"]["add_index"]["context_weights"]
    assert arms
    for result in report["results"]:
        if result["action"] != "add_index":
            continue
        item = result["selected_index"]
        ctx = Context.model_validate(result["context"])
        assert ctx.index_type == item["type"]
        assert ctx.column_count_bucket == ("1" if item["column_count"] == 1 else "2+")
        ratio = item["size_bytes"] / report["budget_bytes"]
        assert ctx.budget_ratio_bucket == ("high" if ratio >= .5 else "medium" if ratio >= .1 else "low")
        assert arms[ctx.key()]["weight"] == pytest.approx(result["reward"])
        assert result["workload_weight"] == 1


@pytest.mark.parametrize("after", [75, 125])
def test_signed_weighted_reward(after):
    args = dict(context=Context(), action="no_op", before_ms=100, after_ms=after)
    default = Feedback(**args).reward()
    light, heavy = [Feedback(**args, workload_weight=workload_weight(cost, 50)).reward()
                    for cost in (10, 90)]
    assert abs(light) < abs(default) < abs(heavy)
    assert heavy * light > 0
    assert default == 1 - after / 100
    assert workload_weight(50, 50) == workload_weight(None, None) == 1
    assert Feedback(**args, workload_weight=2).reward() == 2 * default


def test_live_weighted_feedback(db, tmp_path):
    collect(db)
    db.execute("SELECT id FROM products").fetchall()
    db.execute("SELECT id FROM orders ORDER BY id").fetchall()
    report = run_cycle(db, budget_bytes=0, agent=BanditAgent(tmp_path / "policy.db"))
    assert report["source"] == "pg_stat_statements" and report["status"] == "success", report
    high, low = report["results"]
    assert high["weighted_cost_ms"] > low["weighted_cost_ms"]
    assert high["workload_weight"] > 1 > low["workload_weight"]
    for result in (high, low):
        event, = db.execute("SELECT cycle_metrics FROM public.tuning_history WHERE id=%s",
                            (result["history_id"],)).fetchone()
        assert event["workload_weight"] == result["workload_weight"]
        assert event["reward"] == pytest.approx(result["reward"])
        assert event["context"]["index_type"] == "none"


def test_recovered_ml_incident_survives_in_report(db):
    history.ensure_history(db)
    for gain in [*range(15), 95, 7, 6, 8]:
        history.record(db, "Q1", "idx", (10, None, None, 100, 100-gain, gain))
    rows = history.history(db)
    events = detect_ml_anomalies(rows, grouped=True)
    assert all(not events[i] for i in range(1, 16))
    alert, = events[16]
    assert "IsolationForest" in alert
    assert not events[19]
    assert events[16] == detect_ml_anomalies(rows[3:], grouped=True)[16]
    assert any(alert in i["alerts"] for i in root_cause(db)["incidents"])
    assert alert in dba_report(db, days=7)["issues"]
