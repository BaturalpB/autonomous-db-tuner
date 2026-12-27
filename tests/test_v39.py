import asyncio
import json
import sqlite3
from types import SimpleNamespace
from unittest.mock import Mock

import psycopg
import pytest
from pydantic import ValidationError

from admission import AdmissionLimit
from bandit_agent import BanditAgent, Context, Feedback
from diagnostics import failure
from domain import AnalysisOptions, CycleOptions
from orchestrator import replay_pending
from repositories import PostgresEvents


@pytest.mark.parametrize("options", [
    dict(verify="false"), dict(verify=True, budget_bytes=True),
    dict(verify=False, config_trials=16), dict(verify=True, unknown=1),
])
def test_contract(options):
    with pytest.raises(ValidationError):
        CycleOptions(**options)


def test_shared_analysis_contract():
    args = SimpleNamespace(verify=True, full=False, predict=False, report=None)
    options = AnalysisOptions.from_args(args)
    assert options == AnalysisOptions(verify=True)
    with pytest.raises(ValidationError):
        options.full = True


def test_lost_ack_retry(tmp_path):
    policy = BanditAgent(tmp_path / "retry.db")
    event = Feedback(context=Context(source="demo"), action="no_op",
                     before_ms=10, after_ms=8).model_dump()
    repo = Mock()
    repo.pending.return_value = [(9, dict(event, event_id="abc"))]
    repo.acknowledge.side_effect = [psycopg.OperationalError(), None]
    with pytest.raises(psycopg.OperationalError):
        replay_pending(None, policy, repo)
    assert replay_pending(None, policy, repo) == 1
    assert policy.state()["arms"]["no_op"]["count"] == 1


def test_quarantine_conflict():
    db = Mock()
    db.execute.return_value.rowcount = 0
    with pytest.raises(ValueError, match="changed"):
        PostgresEvents(db).quarantine(11, {})


@pytest.mark.parametrize("kind,code", [(psycopg.errors.LockNotAvailable, "lock_timeout"),
    (psycopg.errors.QueryCanceled, "query_cancelled"), (sqlite3.Error, "policy_store_error"),
    (ValueError, "invalid_input"), (OSError, "io_error")])
def test_no_secret_in_log(caplog, kind, code):
    assert failure("cycle", kind("password=secret SELECT 1")) == code
    assert json.loads(caplog.records[-1].message) == {"category": code, "operation": "cycle"}
    assert "secret" not in caplog.text and "SELECT" not in caplog.text


def test_admission_limit():
    async def exercise():
        started, finish = asyncio.Event(), asyncio.Event()
        async def app(scope, receive, send):
            started.set()
            await finish.wait()
            raise RuntimeError("test failure")
        messages = []
        async def send(message):
            messages.append(message)
        limiter = AdmissionLimit(app, limit=1)
        args = ({"type": "http", "path": "/history"}, None, send)
        active = asyncio.create_task(limiter(*args))
        await started.wait()
        await limiter(*args)
        assert messages[0]["status"] == 503
        finish.set()
        with pytest.raises(RuntimeError):
            await active
        with pytest.raises(RuntimeError):
            await limiter(*args)
    asyncio.run(exercise())


def test_adapter_equivalence(monkeypatch, capsys):
    import api
    import tuner_cli
    from unittest.mock import MagicMock
    db = MagicMock()
    run = Mock(return_value=[])
    monkeypatch.setattr(api, "model", lambda: None)
    monkeypatch.setattr(api, "analyze", run)
    monkeypatch.setattr(tuner_cli, "analyze", run)
    api.run_analysis(verify=True, db=db)
    tuner_cli.main(["--verify"], settings=MagicMock())
    assert [call.args[1] for call in run.call_args_list] == [AnalysisOptions(verify=True)] * 2


def test_http_storage_error(monkeypatch, caplog):
    import api
    from fastapi.testclient import TestClient
    monkeypatch.setattr(api.agent, "state", Mock(side_effect=sqlite3.Error("secret SQL")))
    response = TestClient(api.app).get("/agent/state")
    assert response.status_code == 503
    assert response.json() == {"detail": "policy_store_error"}
    assert "secret" not in caplog.text


def test_layer_boundaries():
    from pathlib import Path
    from tools.import_graph import audit
    graph = audit(Path(__file__).resolve().parents[1])["imports"]
    for name in ("domain", "diagnostics", "repositories", "orchestrator", "services", "analysis_service"):
        deps = set(graph[name]["top"] + graph[name]["nested_only"])
        assert not deps.intersection({"api", "tuner_cli"})
    assert graph["domain"]["fan_out"] == 0
    assert "history" not in graph["orchestrator"]["top"]
