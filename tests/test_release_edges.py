"""Cross-module release failures and limits."""
from types import SimpleNamespace
from unittest.mock import MagicMock

import psycopg
import pytest
from fastapi import HTTPException

import concurrency_bench as bench
import monitor
import monitor_api as api
from db_settings import DatabaseSettings
import monitor_cli as cli
from plan_diff import plan_diff, summary
from rewrite_advisor import measurable, parse_query, projected_key
from sqlglot import exp


def test_invalid_plan():
    node = {"Node Type":"Result", "Total Cost":1}
    with pytest.raises(ValueError, match="Expected plan node"):
        summary([])
    with pytest.raises(ValueError, match="Invalid child"):
        plan_diff(node, dict(node, Plans=[None]))
    tree = node
    for _ in range(65):
        tree = dict(node, Plans=[tree])
    with pytest.raises(ValueError, match="too large"):
        plan_diff(node, tree)
    result = plan_diff(node, dict(node, Plans=[node]))
    assert result["children"][0]["status"] == "added"


def test_benchmark_bounds():
    for options in [dict(workers=9),dict(iterations=0),dict(duration=301)]:
        with pytest.raises(ValueError):
            bench.benchmark(None,None,**options)
    db = MagicMock()
    db.execute.return_value.fetchone.return_value = (False,)
    with pytest.raises(RuntimeError, match="Another"):
        bench.benchmark(db,None,workers=1)
    db.execute.reset_mock()
    db.execute.return_value.fetchall.return_value = []
    bench.cleanup_bench_indexes(db)
    db.execute.assert_called_once()
    run = bench.measure([db],None,0.000000001)
    assert run["transactions"] == 1 and run["p99_ms"] == run["avg_ms"]


@pytest.mark.parametrize("query",[
    "select extract(month from created_at) from orders",
    'select "Invalid" from orders', "select 1e3 from orders"])
def test_rewrite_refusals(query):
    assert not measurable(parse_query(query))


def test_unknown_keys():
    for query in ["select other.id from orders", "select id from bad.orders",
                  "select id from orders x(id)"]:
        tree = parse_query(query)
        assert not projected_key(None,tree.find(exp.Table),tree.expressions)


def test_sample_failures(monkeypatch):
    db = MagicMock()
    db.execute.return_value.fetchone.return_value = ("public",)
    db.execute.return_value.fetchall.return_value = []
    for epochs,status in [([None,None],"epoch_unavailable"),
                          ([(1,2,3,4),(1,2,4,4)],"unstable_sample")]:
        it = iter(epochs)
        with monkeypatch.context() as m:
            m.setattr(monitor,"counter_epoch",lambda *_:next(it))
            counters = {}
            monitor.sample(db,counters)
            assert counters == {"status":status}
    db.execute.return_value.fetchall.side_effect = psycopg.errors.InsufficientPrivilege()
    assert monitor.sample(db) == ("unavailable",[],None)
    db.execute.side_effect = psycopg.errors.UndefinedColumn()
    assert monitor.counter_epoch(db,psycopg.sql.Identifier("public")) is None


def test_readonly_and_privilege(monkeypatch):
    db = MagicMock()
    db.execute.return_value.fetchone.return_value = (160000,False,False,False,False)
    with pytest.raises(RuntimeError,match="Read-only"):
        monitor.read_target(db)
    db.execute.return_value.fetchone.return_value = (160000,True,False,False,False)
    monkeypatch.setattr(monitor,"inventory",lambda _,**kwargs:({},[]))
    monkeypatch.setattr(monitor,"sample",lambda *_:("available",[],None))
    counters = {"rows":[1]}
    assert "limited_statistics" in monitor.render_report(*monitor.read_target(db,counters))["warnings"]
    assert counters == {"status":"limited_statistics"}


def test_api_redaction(monkeypatch):
    targets = {"a":DatabaseSettings("dbname=test")}
    state = SimpleNamespace(pool=None,targets=targets,isolation=api.Isolation(targets,1))
    monkeypatch.setattr(api,"app",SimpleNamespace(state=state))
    for error,code in [(ValueError,422),(psycopg.Error,503),(api.HistoryUnavailable,503),
                       (api.BusyError,503)]:
        with pytest.raises(HTTPException) as failure:
            api.execute("a",{"a"},MagicMock(side_effect=error("secret")))
        assert failure.value.status_code == code and "secret" not in failure.value.detail
        stats = state.isolation.snapshot("a")
        assert stats["active"]==0 and "secret" not in str(stats)


def test_cli_errors(monkeypatch):
    monkeypatch.setattr(cli,"profiles",lambda: {"a":None})
    with pytest.raises(ValueError):
        cli.benchmark({},2,5)
    for args in [["--benchmark","--delta"],["--profile","unknown"]]:
        with pytest.raises(SystemExit) as failure:
            cli.main(args)
        assert failure.value.code == 2
