from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

import api
import history
from rewrite_advisor import advise


def test_collection(tmp_path, monkeypatch):
    monkeypatch.setattr(history, "SNAPSHOT_FILE", tmp_path / "history.sqlite3")
    db = MagicMock()
    monkeypatch.setattr(api, "connect", lambda: db)
    db.__enter__.return_value = db
    samples = iter([
        [(1, 2, 3, True, "slow", 1, 10, 3, 10),
         (1, 2, 4, True, "busy", 5, 10, 5, 2)],
        [(1, 2, 3, True, "slow", 2, 20, 6, 10),
         (1, 2, 4, True, "busy", 15, 30, 45, 2)],
        [(1, 2, 4, True, "busy", 1, 2, 1, 2)],
    ])

    def execute(sql):
        assert sql.strip().startswith(("SET", "SELECT"))
        if "pg_stat_statements_info" in sql:
            return MagicMock(fetchone=lambda: ("db", "user", None, None, "reset"))
        if "public.pg_stat_statements" in sql:
            return next(samples)

    db.execute.side_effect = execute
    with TestClient(api.app) as client:
        assert client.get("/collector/snapshot").json()["captured_at"] is None
        assert client.post("/collector/collect").json()["baseline"]
        report = client.post("/collector/collect").json()
        assert client.get("/collector/snapshot").json() == report
        busy, slow = report["queries"]
        assert busy["query"] == "busy" and slow["query"] == "slow"
        assert busy["calls_delta"] == 10
        assert busy["total_exec_time_delta"] == busy["weighted_cost_ms"] == 20
        assert busy["rows_delta"] == 40
        assert client.post("/collector/collect").json()["queries"] == []


def test_indexes():
    result = advise("""SELECT o.id, o.customer_id FROM orders o
        WHERE o.status = 'pending' AND o.created_at >= '2025-01-01'""")
    indexes = {i["type"]: i["sql"] for i in result["index_recommendations"] if i["reason"]}
    assert "(\"created_at\") WHERE \"status\" = 'pending'" in indexes["partial"]
    assert "INCLUDE (\"id\", \"customer_id\")" in indexes["covering"]
    assert "USING BRIN (\"created_at\")" in indexes["brin"]
    assert not advise("SELECT * FROM orders WHERE status=$1")["index_recommendations"]


@pytest.mark.parametrize("expr", ["lower(email)", "upper(email)", "coalesce(email,'')",
                                  "date(created_at)", "date_trunc('day', created_at)",
                                  "created_at::date", "extract(month from created_at)"])
def test_non_sargable(expr):
    result = advise(f"SELECT id FROM customers WHERE {expr} = $1")
    assert any(key.startswith("non_sargable") for key in result["issues"])
    assert result["rewritten_sql"] is None


def test_distinct():
    assert "redundant_distinct" in advise("select distinct id from orders")["issues"]
    for query in ("select distinct status from orders",
                  "select distinct o.id from orders o join customers c on true",
                  "select distinct on (status) id from orders"):
        assert "redundant_distinct" not in advise(query)["issues"]
