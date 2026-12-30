"""v4.4 acceptance, including historical stability and failure paths."""
import json
import os
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from psycopg import errors

from db_settings import DatabaseSettings
from live_advisor import advise
import monitor
from monitor_pool import MonitorPool
from portfolio import choose
from size_calibration import apply_size, design_bucket, estimate_design
from tools import accuracy44, holdout44, lineage44, paging44, search44, storage44
from tools.manifest44 import fingerprint, generate
from tools.release41 import fixture

ROOT = Path(__file__).resolve().parents[1]/"evidence44"


@pytest.fixture
def dsn():
    if not os.getenv("V34_TEST_DSN"):
        pytest.skip("Requires disposable PostgreSQL 16")
    return os.environ["V34_TEST_DSN"]


def saved(name):
    return json.loads((ROOT/(name+".json")).read_text())


def test_manifest_and_coverage():
    assert fingerprint(generate())==lineage44.FROZEN
    rows = holdout44.corpus()
    assert len({r["query"] for r in rows})==len(rows)==220
    assert fingerprint(rows)==holdout44.LOCK
    study = accuracy44.evaluate(advise,final=True)
    assert study["passed"] and study["stats"]["all"]["wrong_table"]==0
    assert study["stats"]==saved("holdout_after")["stats"]
    historical = accuracy44.evaluate(advise)
    assert len(saved("accuracy")["misses"])==12
    assert historical["passed"] and historical["misses"]==[]
    assert historical["stats"]["all"]["tp"]==516


def test_postgres_label_witnesses(dsn):
    assert lineage44.validate(dsn)["statements"]==252
    assert holdout44.verify(dsn)["templates"]==220


@pytest.mark.parametrize("q,reason",[
    ("select * from s.t where a=2 and (a=1 or b=3)","unsupported"),
    ("select * from s.t where b is not null","negated_predicate"),
    ("select * from s.t t join s.t u using (d)","unknown_column"),
    ("select * from s.t t join s.t u using (b) join s.t v using (b)","ambiguous_using"),
    ("select * from s.t natural join s.t u","natural_join"),
    ("with f as materialized (select a from s.t) select * from f where a=2","materialized_cte"),
    ("with f as (select * from s.t), f as (select * from s.t) select * from f","ambiguous_alias"),
    ("select a as b,b from s.t where a=1 order by b","ambiguous_column"),
    ("select * from s.t order by a,abs(b)","unsupported"),
    ("select * from s.t order by b asc nulls first","unsupported_order"),
    ("select * from s.t where a=2 and missing=1","unknown_column"),
    ("select * from (select bad.t.* from s.t) d where d.a=5","unknown_table"),
])
def test_reasons(q,reason):
    result = advise({("s","t"):dict(columns=["a","b"],indexes=[])},[],[(1,q,1,1)])
    assert not result["suggestions"] and result["coverage"]["reasons"]=={reason:1}


def test_frozen_statement_pages_and_time_denominators():
    conn = MagicMock()
    conn.execute.return_value.fetchone.return_value=("public",)
    rows = [(i,"select * from s.t where a is null",1,1.,120,150.,8) for i in range(100)]
    tail = [(101,"select * from s.t where b is not null",1,5.,120,150.,8)]
    conn.execute.return_value.fetchmany.side_effect=[rows,tail,[]]
    status,statements,summary = monitor.sample(conn,full=True)
    assert conn.execute.call_count==2 and len(statements)==101
    assert summary["excluded_by_limit"]==19 and summary["excluded_ms"]==45
    report = monitor.render_report(160000,True,False,True,False,
        {("s","t"):dict(columns=["a","b"],indexes=[],writable=False)},[],status,statements,summary)
    assert report["status"]=="sampled"
    assert report["coverage"]["eligible_workload_pct"]==pytest.approx(100*100/150)
    assert report["coverage"]["workload_pct"]==pytest.approx(100*100/105)
    assert report["coverage"]["unresolved_sample_ms"]==5


def test_paging_postgres(dsn):
    measured = paging44.run(dsn,repeats=1)
    assert measured["passed"] and measured["modern"], measured
    assert measured["catalog"][-1]["limit"]
    assert measured["queries"][-1]["excluded"]==1


def test_budget_does_not_leak_incomplete_candidates(monkeypatch):
    pool = MagicMock()
    for failure in [errors.QueryCanceled("secret"),errors.LockNotAvailable("secret"),
                    monitor.Incomplete("catalog_deadline")]:
        pool.session.return_value.__enter__.side_effect=failure
        report = monitor.inspect_target(pool,None)
        assert report["status"]=="partial" and not report["suggestions"]
        assert "secret" not in str(report)
    with pytest.raises(ValueError):
        monitor.inventory(None,limit=2501)
    with pytest.raises(monitor.Incomplete,match="catalog"):
        monitor.inventory(MagicMock(),deadline=-1)
    with pytest.raises(monitor.Incomplete,match="analysis"):
        monitor.render_report(16,True,False,True,False,{},[],"available",[(1,"select 1",1,1)],None,
                              deadline=-1)


def test_live_cancel_recovers(dsn,monkeypatch):
    with fixture(dsn,"sales") as (_,reader,_,_):
        pool = MonitorPool(1)
        try:
            target = DatabaseSettings(reader)
            def cancel(db,**params):
                db.execute("SET LOCAL statement_timeout='10ms'")
                db.execute("SELECT pg_sleep(1)")
            with monkeypatch.context() as m:
                m.setattr(monitor,"inventory",cancel)
                assert monitor.inspect_target(pool,target)["warnings"]==["database_timeout"]
            assert pool.active==0
            assert monitor.inspect_target(pool,target)["workload"]
        finally:
            pool.close()


def test_calibration_limits_and_reproduction():
    assert design_bucket("text",30000,[("text",40,64,.1)])=="44/text/0/1/1"
    for col in [("varchar",12,10,.1),("text",None,30,.1),("text",70,20,.1),
                ("text",50,180,.1),("text",20,30,.5)]:
        assert design_bucket("text",20000,[col]) is None
    key = "44/text/0/0/1"
    assert estimate_design(500,key,15000,{"per_row/"+key:float("nan")})==500
    previous = saved("storage_discovery")
    assert not previous["classes"]["text"]["passed"]
    assert not any("/text/" in k for k in previous["factors"])
    final = saved("storage")
    assert storage44.evaluate(final["rows"])==final
    assert final["passed"] and len(final["classes"])==4
    for shape,r in final["classes"].items():
        assert r["score"]["n"]>=20 and r["score"]["median"]<=15 and r["score"]["p95"]<=35
    with pytest.raises(ValueError,match="Overlapping"):
        storage44.evaluate(final["rows"]*2)
    result = saved("storage")
    for row in result["rows"]:
        if row["split"]=="test":
            row["actual"]=8192
    rejected = storage44.evaluate(result["rows"])
    assert not rejected["passed"] and not rejected["factors"]


def test_storage_shapes_postgres(dsn):
    report = storage44.run(dsn,(1,1,1),cells=2)
    assert not report["passed"] and not report["factors"]
    with fixture(dsn,"sales") as (_,_,db,_):
        item = dict(schema="sales",table="events",columns=["customer","state"],size_bytes=100000)
        apply_size(db,item,saved("storage")["factors"])
        assert item["size_bucket"].startswith("44/multi/") and "raw_bytes" in item
        item = dict(schema="sales",table="events",columns=["missing"],include=["payload"],size_bytes=90000)
        apply_size(db,item,saved("storage")["factors"])
        assert item["size_bytes"]==90000


def test_search_replay():
    result = saved("search")
    assert result["passed"]
    for seed,part in [(4407,"cases"),(4479,"confirmation")]:
        current = search44.synthetic(200,seed)
        assert len(current)==len(result[part])==200
        assert [r["optimum"] for r in current]==[r["optimum"] for r in result[part]]
        assert all(r["approx"]==r["optimum"] and r["within_budget"] and r["evaluations"]<=96
                   and r["exact_match"] is not False for r in current)
        assert sum(x["exact_match"] is True for x in result[part])==100
        assert all(x["evaluations"]<=96 and x["within_budget"] for x in result[part])
    assert result["median_loss"]<=5 and result["confirmation_median"]<=5
    with pytest.raises(ValueError):
        choose([],0,None,max_evaluations=0)
    items = [dict(index=i,size_bytes=1) for i in range(7)]
    out = choose(items,2,lambda group: 100 if [x["index"] for x in group]==[1,5] else 0)
    assert out["objective"]==100
    assert choose(items,2,lambda _:0,max_evaluations=1)["evaluations"]==1


def test_real_budget_rejection(dsn):
    result = search44.run(dsn,count=6)
    guard = result["postgres"]
    assert guard["estimated"]<guard["budget"]<guard["actual"]
    assert guard["blocked"] and guard["remaining"]==0
    assert guard["search"]["exact_match"]


def test_join_using_does_not_merge_ambiguous_relations():
    tables = {(schema,"t"):dict(columns=["id"],indexes=[]) for schema in ("s","old")}
    def analyze(q):
        return advise(tables,[],[(1,q,1,1)])
    failed = analyze("select * from s.t join old.t using (id)")
    assert not failed["suggestions"] and failed["coverage"]["reasons"]=={"ambiguous_alias":1}
    result = analyze("select * from s.t a join old.t b using (id)")
    assert {(x["schema"],tuple(x["columns"])) for x in result["suggestions"]}=={
        ("s",("id",)),("old",("id",))}


def test_no_depth_starvation_under_small_oracle_budget():
    items = [dict(index=i,size_bytes=1) for i in range(12)]
    selected = choose(items,12,lambda group:len(group),max_evaluations=48)
    assert selected["evaluations"]<=48
    assert len(selected["selected"])>=4
