import itertools
from pathlib import Path
import os
from random import Random
from uuid import uuid4

import psycopg
from psycopg import sql
import pytest

from index_lab import reviewed_sql, validate
from live_advisor import advise
from monitor_pool import profiles
from portfolio import choose

TABLES = {("sales","t"): dict(columns=["id","a","b","c"], indexes=[]),
          ("old","t"): dict(columns=["id","x"], indexes=[])}


def result(q, path=(), tables=TABLES):
    return advise(tables, [], [(1,q,1,10.0)], search_path=path)


def names(q, path=()):
    return {(i["schema"],tuple(i["columns"])) for i in result(q,path)["suggestions"]}


def test_path():
    q = "select * from t where id=42"
    assert result(q)["coverage"]["reasons"] == {"ambiguous_table":1}
    assert names(q, ["old","sales"]) == {("old",("id",))}
    assert names(q, ["sales","old"]) == {("sales",("id",))}
    assert not names(q, ["other"])
    env = dict(TUNER_PROFILES='{"sales":"TUNER_TARGET_A"}', TUNER_TARGET_A="dbname=a",
               TUNER_SOURCE_PATHS='{"sales":["old","sales"]}')
    assert profiles(env)["sales"].search_path == ("old","sales")
    for invalid in ['{"sales":"old"}','{"unknown":["old"]}','{"sales":["$user"]}']:
        with pytest.raises(ValueError):
            profiles(dict(env,TUNER_SOURCE_PATHS=invalid))


@pytest.mark.parametrize("q,expected", [
    ("select * from other.sales.t where a=1", []),
    ("select * from (select a from sales.t) where a=1", []),
    ("select * from generate_series(1,5) as t where t.a=1", []),
    ("select * from sales.t where wrong.t.id=42", []),
    ("select * from (select a,a from sales.t) d where d.a=42", []),
    ("select * from sales.t where b between a and c", []),
    ("select * from sales.t where b>c+1", []),
    ("select * from sales.t join old.t using (id)", []),
    ("select a from sales.t group by a having count(*)>2", ["a"]),
    ("with x as (select a from sales.t) select * from sales.t where a in (select a from x)", []),
    ("select * from sales.t where a in (1,2)", ["a"]),
    ("select * from sales.t where a=1 or a=2", ["a"]),
    ("select * from sales.t where 1<a", ["a"]),
    ("select * from sales.t where a=2 and b between 1 and 9", ["a","b","ab"]),
    ("select * from sales.t where a=2 and b=4 and c>5", ["a","b","c","ab","abc"]),
    ("select * from sales.t where a=2 order by b desc", ["a","ab"]),
    ("select a,b,count(*) from sales.t group by a,b", ["ab"]),
    ("with x as (select a as field from sales.t) select * from x where field=2", ["a"]),
    ("select * from (select * from sales.t) s where s.b=5", ["b"]),
    ("select * from sales.t u join old.t v on u.id=v.id where a=3", ["id","a","aid"]),
    ("select * from sales.t where id in (select id from old.t where x=7)", []),
    ("select * from sales.t where a>1 or b<2", []),
    ("select * from sales.t where a=1 or b=3", []),
    ("select * from sales.t where a is null", ["a"]),
    ("select * from sales.t order by a asc,b desc", []),
    ("select * from sales.t where unknown=5", []),
    ("select * from sales.t where 1=2", []),
    ("select * from sales.t where a=b", []),
    ("select * from sales.t where not(a>2)", []),
    ("select * from (select a+1 as a from sales.t) d where a=3", []),
    ("select * from (select a from sales.t limit 3) d where a=3", []),
    ("with x(y) as (select a from sales.t) select * from x where y=4", ["a"]),
    ("with recursive x as (select 1) select * from x", []),
    ("select * from sales.t u join old.t v on id=1", []),
    ("select * from sales.t a join old.t a on a.id=2", []),
    ("select * from sales.t order by a+1", []),
    ("select a as b from sales.t order by b", ["a"]),
    ("select * from sales.t order by a,b,c,id", ["abc"]),
])
def test_shapes(q, expected):
    assert {cols for s,cols in names(q) if s=="sales"} == {
        (x,) if x=="id" else ("a","id") if x=="aid" else tuple(x) for x in expected}


def test_caps_and_prefix():
    qs = [(i, f"select * from s.t where c{i}=1", 1, i) for i in range(100)]
    tables = {("s","t"):dict(columns=[f"c{i}" for i in range(100)], indexes=[])}
    report = advise(tables, [], qs)
    assert report["candidates_total"] == 100 and len(report["suggestions"]) == 64
    assert report["suggestions"][0]["columns"] == ["c99"]
    assert not result("select * from s.t where a=1 and b>1",
                      tables={("s","t"):dict(columns=["a","b"],indexes=[["a","b"],["b"]])})["suggestions"]


def test_joint_budget():
    items = [dict(index=k,size_bytes=w) for k,w in zip("ABCD",[40,40,50,30])]
    score = {"A":100,"B":90,"C":80,"D":60,"AB":110,"AC":180,"AD":150,
             "BC":165,"BD":140,"CD":130}
    solution = choose(items,90,lambda g: score["".join(i["index"] for i in g)])
    assert solution["selected"] == [items[0],items[2]]
    assert solution["objective"] == 180
    assert choose(items,0,lambda _: 100)["selected"] == []
    for bad in (-1, 1.5):
        with pytest.raises(ValueError):
            choose(items,bad,lambda _:0)
    with pytest.raises(ValueError):
        choose(items*2,50,lambda _:1)
    with pytest.raises(ValueError):
        choose(items,50,lambda _:float("nan"))
    with pytest.raises(ValueError):
        choose([dict(index="a",size_bytes=0)],50,lambda _:1)


def test_exhaustive_reference():
    rng = Random(410)
    for _ in range(100):
        items = [dict(index=i,size_bytes=rng.randrange(1,40),hits=set(rng.sample(range(12),5)))
                 for i in range(6)]
        capacity = rng.randrange(100)
        def score(group):
            return len(set().union(*(item["hits"] for item in group)))
        expected = max((score(g),-sum(x["size_bytes"] for x in g))
                       for n in range(7) for g in itertools.combinations(items,n)
                       if sum(x["size_bytes"] for x in g) <= capacity)
        actual = choose(items, capacity, score)
        assert (actual["objective"], -actual["used_bytes"]) == expected
        approx = choose(items,capacity,score,exact_limit=0,max_evaluations=8)
        assert approx["evaluations"] <= 8 and approx["used_bytes"] <= capacity
        assert approx["objective"] <= expected[0]


@pytest.mark.parametrize("text", ["delete from sales.t", "select 1; select 2",
    "select * from sales.t where id=$1","select pg_sleep(1)","select 1 into x",
    "select * from sales.t for update", "select " + "1"*4100])
def test_reviewed_inputs(text):
    with pytest.raises(ValueError):
        reviewed_sql(text)


def test_disposable_lab():
    dsn = os.getenv("V34_TEST_DSN")
    if not dsn:
        pytest.skip("Requires PG16 with HypoPG and CREATEDB")
    name = "tuner_lab_" + uuid4().hex
    with psycopg.connect(dsn,autocommit=True) as admin:
        with pytest.raises(ValueError):
            validate(admin,[],0)
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        try:
            with psycopg.connect(dsn,dbname=name,autocommit=True,prepare_threshold=None) as db:
                db.execute("CREATE EXTENSION hypopg")
                db.execute("CREATE SCHEMA depot")
                db.execute("CREATE TABLE depot.t AS SELECT i AS id,i%37 AS a FROM generate_series(1,25000) i")
                db.execute("ANALYZE depot.t")
                workload = [dict(sql="select * from depot.t where id=12 and a=12")]
                report = validate(db,workload,5_000_000,5)
                assert report["estimated_gain_pct"] > 0 and report["after"]["index_bytes"] > 0
                assert report["after"]["write_p95_ms"] > 0 and report["within_real_budget"]
                assert not db.execute("SELECT * FROM public.hypopg_list_indexes").fetchall()
                assert not db.execute("SELECT FROM pg_indexes WHERE schemaname='depot'").fetchall()
                assert db.execute("SELECT count(*) FROM depot.t").fetchone() == (25000,)
                assert not validate(db,workload,0,5)["selected"]
                for invalid in [[],[dict(sql="select 1")],[dict(sql="select 1",calls=0)]]:
                    with pytest.raises(ValueError):
                        validate(db,invalid,0)
        finally:
            admin.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(name)))


def test_cte_references_and_case():
    assert not names("with x as (select a from sales.t where b=1) select 1")
    assert names("with x as (select a from sales.t) select * from x p join x q on p.a=q.a") == {("sales",("a",))}
    assert reviewed_sql('SELECT * FROM Sales.T WHERE "ID"=1') == 'SELECT * FROM "sales"."t" WHERE "ID" = 1'


def test_labels_and_percentiles():
    from tools.labels41 import evaluate
    from tools.release41 import summarize
    report = evaluate(advise)
    assert report["mismatches"] == []
    assert report["counts"]["total"] == dict(tp=28,fp=0,fn=0,count=22)
    stats = summarize([float(x) for x in range(1,21)] + ["Timeout"])
    assert (stats["p50_ms"],stats["p95_ms"],stats["errors"]) == (10.5,19,1)
    assert summarize(["Error"])["p95_ms"] is None


def test_release_monitor(monkeypatch, capsys):
    from tools.release41 import fixture, engine
    dsn = os.getenv("V34_TEST_DSN")
    if not dsn:
        pytest.skip("Requires disposable PostgreSQL")
    with fixture(dsn,"sales") as (_,reader,db,queries):
        env = dict(os.environ,TEST_READER_0=reader,TEST_READER_1=reader)
        import io
        import json
        import sys
        from tools import release41
        for key in ("TEST_READER_0","TEST_READER_1"):
            monkeypatch.setenv(key,reader)
        monkeypatch.setattr(sys,"argv",["release41","worker",str(Path.cwd())])
        monkeypatch.setattr(sys,"stdin",io.StringIO("next\n"))
        monkeypatch.setattr(sys,"path",sys.path.copy())
        release41.worker()
        assert all(isinstance(x,float) for x in json.loads(capsys.readouterr().out))
        with engine(Path(__file__).resolve().parents[1],env) as run:
            assert all(isinstance(x,float) and x>0 for x in run())
        assert len(queries)==5 and db.execute("SELECT count(*) FROM sales.events").fetchone()==(60000,)
