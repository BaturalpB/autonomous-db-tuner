import json
from unittest.mock import MagicMock, Mock

import psycopg
import pytest

import bandit_agent
import complex_workload
import ml_predictor
import orchestrator
import simulator
import tuner_cli as cli
import analysis_service


@pytest.fixture
def conn(monkeypatch, tmp_path):
    db = MagicMock()
    db.__enter__.return_value = db
    db.execute.return_value.fetchone.return_value = (True,)
    monkeypatch.setattr(cli.psycopg, "connect", Mock(return_value=db))
    monkeypatch.setattr(bandit_agent, "POLICY", tmp_path / "policy.db")
    return db


@pytest.mark.parametrize("args", [
    ["--warm-start"], ["--query", "select 1"], ["--ask", " "],
    ["--orchestrate", "--budget-bytes", "-1"], ["--agent", "--query", "delete from orders"],
])
def test_reject(conn, args):
    with pytest.raises(SystemExit) as exc:
        cli.main(args)
    assert exc.value.code == 2


@pytest.mark.parametrize("limit", [0, 2**40])
def test_budget_boundary(conn, limit, monkeypatch, capsys):
    run = Mock(return_value={"verified": False})
    monkeypatch.setattr(orchestrator, "run_cycle", run)
    with pytest.raises(SystemExit) as exc:
        cli.main(["--orchestrate", "--budget-bytes", str(limit)])
    assert exc.value.code == 0
    run.assert_called_once_with(conn, False, limit)
    assert json.loads(capsys.readouterr().out) == {"verified": False}


@pytest.mark.parametrize("flag", ["--complex", "--orchestrate", "--concurrency"])
def test_busy(conn, flag, monkeypatch):
    run = Mock(side_effect=AssertionError("cycle entered without lock"))
    monkeypatch.setattr(orchestrator, "run_cycle", run)
    conn.execute.return_value.fetchone.return_value = (False,)
    with pytest.raises(SystemExit, match="already running"):
        cli.main([flag])


def test_connection_error(conn):
    cli.psycopg.connect.side_effect = psycopg.OperationalError("offline")
    with pytest.raises(SystemExit, match="database_error"):
        cli.main([])


def test_agent(conn, monkeypatch, capsys):
    monkeypatch.setattr("services.explain", lambda *a: {"Total Cost": 12})
    monkeypatch.setattr("services.history", lambda db: [])
    with pytest.raises(SystemExit) as exc:
        cli.main(["--agent", "--warm-start", "--query", "SELECT id FROM orders WHERE id=1"])
    assert exc.value.code == 0
    result = json.loads(capsys.readouterr().out)
    assert result["recommendations"]["custom"]["context"]["cost"] == 12


def test_reports(conn, monkeypatch, capsys):
    for name in ("benchmark", "audit_indexes", "write_overhead"):
        monkeypatch.setattr(cli, name, Mock(return_value={name: True}))
    monkeypatch.setattr(cli, "ensure_history", Mock())
    monkeypatch.setattr(cli, "history", lambda db: [(1, 1.23, None)])
    monkeypatch.setattr(cli, "detect_ml_anomalies", lambda rows: ["slow"])
    cli.main(["--concurrency", "--audit", "--write-overhead", "--history", "--anomalies"])
    out = capsys.readouterr().out
    assert all(s in out for s in ("benchmark", "audit_indexes", "write_overhead", "1.230", "slow"))


def test_analysis(conn, monkeypatch, capsys):
    model = lambda plan: 1
    monkeypatch.setattr(ml_predictor, "load_predictor", lambda: model)
    for module in (analysis_service, complex_workload):
        for name in ("seed", "ensure_history"):
            monkeypatch.setattr(module, name, Mock())
    monkeypatch.setattr(analysis_service, "run_workload", Mock())
    simulate = Mock(return_value=["5%", "-", "-", "-", "-", "1", "1"])
    monkeypatch.setattr(complex_workload, "simulate", simulate)
    for flag, label in [("--verify", "Q1"), ("--complex", "C1")]:
        cli.main([flag, "--predict"])
        assert label in capsys.readouterr().out
        assert simulate.call_args.args[4:6] == (True, model)
        assert callable(simulate.call_args.args[6])


def test_real_rollback(db, monkeypatch):
    query = cli.WORKLOAD["Q1"]
    def indexes():
        return db.execute("SELECT indexname FROM pg_indexes WHERE schemaname='tuner_v03' ORDER BY 1").fetchall()
    original = indexes()
    args = (db, query, "orders", ("customer_id",))
    dry = simulator.simulate(*args, False, raw=True)
    assert dry[1:] == (None,)*5
    assert simulator.simulate(*args, False)[1:] == ["-"]*4
    saved = Mock()
    metrics = simulator.simulate(*args, True, lambda p: 2, saved, raw=True)
    saved.assert_called_once_with(metrics)
    assert metrics[1:3] == (2, 2)
    assert len(simulator.simulate(*args, True)) == 5
    assert indexes() == original

    def fail_after_create(*a):
        if indexes() != original:
            raise RuntimeError("measurement failed")
        return 1

    monkeypatch.setattr(simulator, "runtime", fail_after_create)
    with pytest.raises(RuntimeError, match="measurement failed"):
        simulator.simulate(*args, True, on_verified=saved)
    assert indexes() == original
    assert saved.call_count == 1


@pytest.mark.parametrize("args,service", [
    (["--collect"], "collect"), (["--rca"], "root_cause"), (["--report", "json"], "dba_report"),
    (["--rewrite", "--query", "SELECT 1"], "advise"), (["--ask", "Q1"], "ask"),
])
def test_json_routes(conn, args, service, monkeypatch):
    import dba_assistant
    import io
    import sys
    output = io.StringIO()
    monkeypatch.setattr(output, "reconfigure", Mock(), raising=False)
    monkeypatch.setattr(sys, "stdout", output)
    module = {"collect": cli.workload_collector, "ask": dba_assistant}.get(service, cli)
    handler = Mock(return_value={"ok": True})
    monkeypatch.setattr(module, service, handler)
    with pytest.raises(SystemExit) as exc:
        cli.main(args)
    assert exc.value.code == 0
    handler.assert_called_once()
    result = json.loads(output.getvalue())
    assert result.get("custom", result) == {"ok": True}


def test_mixed_pair(db):
    import mixed_bench
    for indexed in (False, True):
        result = mixed_bench.phase(db, [db], "balanced", 0, indexed)
        assert (result["index_bytes"] > 0) == indexed
        assert result["write_ms"]["n"] == 50
        assert db.execute("SELECT count(*) FROM bench").fetchone()[0] == 50010


def test_config_validation_is_independent(monkeypatch):
    import config_eval
    from contextlib import nullcontext
    monkeypatch.setattr(config_eval, "optimization_session", lambda db: nullcontext())
    search = Mock(return_value={"best_config": {"work_mem": "2MB"}, "best_ms": 0.01})
    monkeypatch.setattr(config_eval, "tune_config", search)
    db = Mock()
    tuned = False

    def apply(*args):
        nonlocal tuned
        tuned = True

    def measure(*args, samples):
        nonlocal tuned
        result = 5 if tuned else 4
        tuned = False
        return result

    db.execute.side_effect = apply
    monkeypatch.setattr(config_eval, "runtime", measure)
    rows = config_eval.compare(db)
    assert len(rows) == 27
    assert all(row["gain_ms"] == -1 for row in rows)


@pytest.mark.parametrize("module_name", ["agent_eval", "mixed_bench", "config_eval", "audit_benchmark"])
def test_cleanup_on_failure(monkeypatch, module_name):
    import importlib
    module = importlib.import_module(module_name)
    admin = MagicMock()
    admin.__enter__.return_value = admin
    connect = Mock(side_effect=[admin, psycopg.OperationalError("startup failed")])
    monkeypatch.setattr(psycopg, "connect", connect)
    monkeypatch.setattr(module, "dotenv_values", lambda path: {"POSTGRES_PASSWORD": "dummy"})
    with pytest.raises(psycopg.OperationalError, match="startup failed"):
        if module_name == "audit_benchmark":
            module.run(3, 4, 50)
        elif module_name == "agent_eval":
            module.collect()
        else:
            module.run()
    name = connect.call_args.kwargs["dbname"]
    assert name != "tunerdb"
    assert [c.args[0].as_string() for c in admin.execute.call_args_list] == [
        f'CREATE DATABASE "{name}"', f'DROP DATABASE "{name}"']


def test_agent_collection(monkeypatch, conn):
    import agent_eval as agent
    monkeypatch.setattr(agent, "dotenv_values", lambda path: {"POSTGRES_PASSWORD": "dummy"})
    monkeypatch.setattr(agent, "seed", Mock())
    monkeypatch.setattr(agent, "explain", lambda *args: {"Total Cost": 1})
    verify = Mock(return_value=dict(before_ms=10, after_ms=5,
                                    storage_bytes=agent.BUDGET//2, write_overhead=1.5))
    monkeypatch.setattr(agent, "verify_action", verify)
    rows = agent.collect()
    assert len(rows) == 18 and verify.call_count == 54
    assert all(call.kwargs["config_trials"] == 8 for call in verify.call_args_list)
    for row in rows:
        assert set(row["outcomes"]) == {"no_op", "add_index", "tune_config"}
        index = row["outcomes"]["add_index"]
        assert index["storage_penalty"] == .5 and index["write_overhead_penalty"] == 1


def test_audit_median(monkeypatch, conn):
    import audit_benchmark as audit
    monkeypatch.setenv("POSTGRES_PASSWORD", "dummy")
    def result(n):
        return {phase: dict.fromkeys(("tps", "avg_ms", "p50_ms", "p95_ms", "p99_ms"), n)
                for phase in ("before", "after")}
    monkeypatch.setattr(audit, "benchmark", Mock(side_effect=map(result, (100, 1, 2))))
    assert audit.run(3, 4, 50)["medians"]["after"]["p95_ms"] == 2
