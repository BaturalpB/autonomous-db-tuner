from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

import api
from dba_report import dba_report, markdown
from history import history
from rewrite_advisor import advise


@pytest.mark.parametrize("table,keys,expected", [
    ("event_log", [], False), ("orders", [], False),
    ("orders", [(["id", "status"],)], False),
    ("orders", [(["id"],)], True),
])
def test_catalog(table, keys, expected):
    db = MagicMock()
    db.execute.return_value.fetchall.return_value = keys
    result = advise(f"SELECT DISTINCT id FROM {table}", db)
    assert ("redundant_distinct" in result["issues"]) == expected
    assert "pg_constraint" in db.execute.call_args.args[0]


@pytest.mark.parametrize("equal", [True, False])
def test_diff(equal):
    db = MagicMock()
    db.execute.return_value.fetchone.return_value = (equal,)
    with patch("rewrite_advisor.runtime", side_effect=[10, 5]) as runtime:
        result = advise("SELECT id FROM orders WHERE EXTRACT(YEAR FROM created_at)=2024", db)
    assert db.execute.call_args.args[0].count("EXCEPT ALL") == 2
    assert result["equivalent"] is equal
    assert bool(result["timing"]) == bool(result["rewritten_sql"]) == equal
    assert runtime.call_count == (2 if equal else 0)


def test_period_and_history_limit():
    db = MagicMock()
    history(db)
    assert db.execute.call_args.args[1] == (100, 0)
    with pytest.raises(ValueError):
        history(db, None)
    db.execute.return_value.fetchall.return_value = []
    with patch("dba_report.health_score", return_value=dict(score=99, breakdown=[])):
        report = dba_report(db, until="2026-01-08")
    sql, params = db.execute.call_args.args
    assert "created_at >= %s AND created_at < %s" in sql and "LIMIT" not in sql
    assert params == tuple(datetime(2026, 1, d, tzinfo=timezone.utc) for d in (1, 8))
    assert report["since"] in markdown(report)


def test_report_api(monkeypatch):
    monkeypatch.setattr(api, "connect", MagicMock())
    with TestClient(api.app) as client:
        assert client.get("/reports/dba?days=0").status_code == 422
        assert client.get("/reports/dba?since=2026-02-01&until=2026-01-01").status_code == 422
        with patch("api.dba_report", return_value={}) as report:
            assert client.get("/reports/dba?days=3&until=2026-02-01").status_code == 200
            assert report.call_args.kwargs["days"] == 3
            assert report.call_args.kwargs["until"].day == 1
