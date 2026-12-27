"""Live tests use a fresh database on an explicitly opted-in PostgreSQL server."""
import sqlite3
from datetime import datetime, timezone

import pytest

import history
from bandit_agent import BanditAgent, Context
from budget_optimizer import optimize_budget, plan_budget
from config_tuner import SPACE
from feedback_analyzer import feedback_summary
from orchestrator import replay_pending, run_cycle, verify_action
from root_cause import root_cause
from schema_seed import WORKLOAD
from simulator import optimization_session, simulate_combined
from workload_collector import collect


def test_combined(db):
    report = optimize_budget(db, 100)
    assert report["total_cost_drop"] == report["combined_cost_drop"]
    assert report["naive_sum_cost_drop"] > report["combined_cost_drop"]
    assert report["combined_cost_drop"] == pytest.approx(report["baseline_cost"] - report["final_cost"])
    assert {i["type"] for i in report["candidates"]} >= {"partial", "covering", "brin"}
    with optimization_session(db):
        for item in report["selected"]:
            db.execute("SELECT * FROM public.hypopg_create_index(%s)", (item["index"],))
        cost = sum(db.execute("EXPLAIN (FORMAT JSON) " + q).fetchone()[0][0]["Plan"]["Total Cost"]
                   for q in WORKLOAD.values())
        assert cost == pytest.approx(report["final_cost"])
    assert simulate_combined(db, WORKLOAD.values(), [])["combined_cost_drop"] == 0
    assert db.execute("SELECT count(*) FROM public.hypopg_list_indexes").fetchone()[0] == 0


def test_weighted_global_selection(db):
    queries = [WORKLOAD["Q1"], WORKLOAD["Q3"]]
    full, _ = plan_budget(db, queries, 2**30)
    capacity = max(i["size_bytes"] for i in full["candidates"])
    for pos, weights in enumerate(([1000, 1], [1, 1000])):
        report, _ = plan_budget(db, queries, capacity, weights)
        item, = report["selected"]
        assert item["query_gains"][pos] > 0
        assert item["query_gains"][1-pos] == 0


def test_dry_and_normalized_workload(db, tmp_path):
    agent = BanditAgent(tmp_path / "agent.db")
    collect(db)
    db.execute(WORKLOAD["Q5"]).fetchall()
    report = run_cycle(db, False, agent=agent)
    assert report["source"] == "demo"
    assert any(s["status"] == "skipped_unparameterized" and "customers" in s["query"]
               for s in report["skipped"])
    assert report["status"] == "success", report
    assert report["verified_count"] == report["failed_count"] == 0
    assert not report["policy_updated"]
    assert not db.execute("""SELECT query FROM public.pg_stat_statements
        WHERE dbid=(SELECT oid FROM pg_database WHERE datname=current_database())
        AND query ILIKE 'EXPLAIN%ANALYZE%'""").fetchall()
    assert history.history(db) == []
    db.execute("SELECT id FROM orders ORDER BY id").fetchall()
    report = run_cycle(db, False, agent=agent)
    assert report["source"] == "pg_stat_statements"
    assert all(r["context"]["source"] == report["source"] for r in report["results"])
    assert Context(source="demo").key() != Context(source="pg_stat_statements").key()


def test_verify_and_history(db, tmp_path):
    agent = BanditAgent(tmp_path / "agent.db")
    report = run_cycle(db, agent=agent)
    assert report["status"] == "success", report
    assert report["verified_count"] == 5 and report["failed_count"] == 0
    assert report["policy_updated"] and report["source"] == "demo"
    indexes = [r for r in report["results"] if r["action"] == "add_index"]
    assert indexes and all(r["selected_index"] in report["budget"]["selected"] for r in indexes)
    assert report["used_bytes"] <= report["budget_bytes"]
    assert feedback_summary(history.history(db))["count"] == len(indexes)
    assert not history.pending_policy(db)
    assert db.execute("""SELECT count(*) FROM public.tuning_history
        WHERE cycle_metrics->>'source'='demo' AND cycle_metrics->>'policy_status'='applied'""").fetchone()[0] == 5
    assert not db.execute("SELECT 1 FROM pg_indexes WHERE indexname LIKE 'cycle_%'").fetchall()


def test_search_applies_winner(db):
    with optimization_session(db):
        result = verify_action(db, "tune_config", WORKLOAD["Q5"], None, None, 0, config_trials=8)
        search = result["config_search"]
        assert search["tpe_trials"] == (3 if search["method"] == "optuna" else 0)
        assert search["trials"] == 8 and search["method"] in ("random", "optuna")
        assert set(search["best_config"]) == set(SPACE)
        assert db.execute("SHOW work_mem").fetchone()[0] == search["best_config"]["work_mem"]


def test_action_filter():
    rows = [(i, datetime.now(timezone.utc), "unknown", "cycle:" + action, estimate,
             None, None, 10, 20, -100) for i, (action, estimate) in enumerate([
                 ("no_op", 0), ("tune_config", 0), ("analyze_stats", 0),
                 ("rewrite_query", None), ("add_index", None), ("add_index", 10)])]
    summary = feedback_summary(rows)
    assert summary["count"] == 1 and summary["mae_pp"] == 110
    assert all(not i["possible_causes"] for i in root_cause(None, rows[:4])["incidents"])


def test_sqlite_failure_and_idempotent_replay(db, tmp_path):
    agent = BanditAgent(tmp_path / "agent.db")
    with agent.store() as store:
        store.execute("""CREATE TRIGGER block BEFORE INSERT ON arms
            BEGIN SELECT RAISE(ABORT, 'disk error'); END""")
    report = run_cycle(db, budget_bytes=0, agent=agent)
    assert report["status"] == "failed" and not report["policy_updated"]
    assert report["verified_count"] == report["failed_count"] == 5
    assert all(r["error"] == "policy_store_error" for r in report["results"])
    assert len(history.pending_policy(db)) == 5
    with agent.store() as store:
        store.execute("DROP TRIGGER block")
    assert replay_pending(db, agent) == 5
    # Simulate loss of the PostgreSQL acknowledgement after SQLite commit.
    db.execute("""UPDATE public.tuning_history SET cycle_metrics =
        cycle_metrics || '{"policy_status":"pending"}'::jsonb""")
    assert replay_pending(db, agent) == 5
    assert replay_pending(db, agent) == 0
    assert sum(a["count"] for a in agent.state()["arms"].values()) == 5
    with sqlite3.connect(agent.path) as store:
        assert store.execute("SELECT DISTINCT source FROM policy_events").fetchall() == [("demo",)]


def test_partial_failure_then_automatic_replay(db, tmp_path):
    agent = BanditAgent(tmp_path / "agent.db")
    with agent.store() as store:
        store.execute("""CREATE TRIGGER block_q5 BEFORE INSERT ON arms
            WHEN NEW.context LIKE '%:Q5:%'
            BEGIN SELECT RAISE(ABORT, 'q5 blocked'); END""")
    report = run_cycle(db, agent=agent)
    assert report["status"] == "partial_failure" and not report["policy_updated"]
    assert report["failed_count"] == 1 and report["verified_count"] == 5
    assert len(history.pending_policy(db)) == 1
    with agent.store() as store:
        store.execute("DROP TRIGGER block_q5")
    run_cycle(db, False, agent=agent)
    assert len(history.pending_policy(db)) == 1
    next_report = run_cycle(db, agent=agent)
    assert next_report["replayed_count"] == 1
    assert not history.pending_policy(db)
    assert sum(a["count"] for a in agent.state()["arms"].values()) == 5 + next_report["verified_count"]
