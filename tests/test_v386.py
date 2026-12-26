import os
from concurrent.futures import ThreadPoolExecutor

import psycopg
import pytest

import history
import orchestrator
import simulator
from bandit_agent import BanditAgent, Context, Feedback
from schema_seed import WORKLOAD


def other(db):
    return psycopg.connect(os.environ["V34_TEST_DSN"], dbname=db.info.dbname, autocommit=True)


def test_disconnect_and_timeout(db):
    with other(db) as conn:
        conn.execute("BEGIN")
        conn.execute("CREATE INDEX disconnect_test ON tuner_v03.orders(customer_id)")
        assert conn.execute("SELECT to_regclass('tuner_v03.disconnect_test')").fetchone()[0]
        conn.close()
    assert db.execute("SELECT to_regclass('tuner_v03.disconnect_test')").fetchone()[0] is None
    with other(db) as holder, holder.transaction():
        holder.execute("LOCK TABLE tuner_v03.orders IN ACCESS EXCLUSIVE MODE")
        with pytest.raises(psycopg.errors.LockNotAvailable), simulator.optimization_session(db):
            db.execute("SET LOCAL lock_timeout='50ms'")
            db.execute("SELECT count(*) FROM orders")
    assert db.execute("SELECT count(*) FROM orders").fetchone()[0] == 50000


def test_hypopg_nested_error(db, monkeypatch):
    original = simulator.explain
    def explain(conn, query):
        if conn.execute("SELECT count(*) FROM hypopg_list_indexes").fetchone()[0]:
            conn.execute("SELECT 1/0")
        return original(conn, query)

    monkeypatch.setattr(simulator, "explain", explain)
    with db.transaction():
        with pytest.raises(psycopg.errors.DivisionByZero):
            simulator.simulate(db, WORKLOAD["Q1"], "orders", ("customer_id",), False)
        assert db.execute("SELECT count(*) FROM hypopg_list_indexes").fetchone()[0] == 0


def test_corrupt_and_duplicate(db, tmp_path):
    agent = BanditAgent(tmp_path / "policy.db")
    feedback = Feedback(context=Context(source="demo"), action="no_op", before_ms=10, after_ms=9)
    event = dict(**feedback.model_dump(), policy_status="pending")
    history.ensure_history(db)
    def insert(payload):
        return history.record(db, "Q1", "cycle:no_op", (None,None,None,10,9,10), cycle=payload)
    bad = insert(event)
    good = insert(dict(event, event_id="retry"))
    with pytest.raises(ValueError, match="mismatch"):
        history.acknowledge_policy(db, good, "wrong")
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda _: agent.feedback(feedback, event_id="retry"), range(8)))
    with pytest.raises(ValueError, match="Invalid policy"):
        orchestrator.replay_pending(db, agent)
    assert not history.pending_policy(db)
    assert db.execute("SELECT id,cycle_metrics->>'policy_status' FROM public.tuning_history ORDER BY id").fetchall() == [
        (bad, "invalid"), (good, "applied")]
    assert agent.state()["arms"]["no_op"]["count"] == 1


@pytest.mark.parametrize("args", [[], ["--verify"], ["--write-overhead"]])
def test_cli_respects_api_lock(db, monkeypatch, args):
    import tuner_cli
    monkeypatch.setattr(tuner_cli, "DSN", psycopg.conninfo.make_conninfo(os.environ["V34_TEST_DSN"], dbname=db.info.dbname))
    assert db.execute("SELECT pg_try_advisory_lock(603006)").fetchone()[0]
    with pytest.raises(SystemExit, match="Benchmark already running"):
        tuner_cli.main(args)


def test_budget_against_exhaustive():
    from random import Random
    from budget_optimizer import knapsack
    rng = Random(386)
    for _ in range(50):
        items = [dict(size_bytes=rng.randint(1, 9), cost_drop=rng.randint(-3, 12)) for _ in range(7)]
        capacity = rng.randrange(25)
        expected = (0, 0)
        for mask in range(1 << len(items)):
            subset = [item for i, item in enumerate(items) if mask & (1 << i)]
            weight = sum(i["size_bytes"] for i in subset)
            if weight <= capacity:
                expected = max(expected, (sum(i["cost_drop"] for i in subset), -weight))
        actual = knapsack(items, capacity)
        assert (actual["objective"], -actual["used_bytes"]) == expected
