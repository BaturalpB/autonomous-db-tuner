"""v4.4.10-19. Candidate fidelity, context separation, search regret and hard limits."""
import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock

import pytest
import analysis_cache as cache
from live_advisor import advise, analyze_text, fingerprint, parse_select
from portfolio import choose
from tools import review419, search44, strategies419, stress419

EVIDENCE = Path(__file__).resolve().parents[1]/"evidence419"


def catalog():
    return {(s,"t"):dict(columns=["id","label","kind"],types=["int","text","int"],indexes=[])
            for s in ("sales","old")}


def report(text, *, tables=None, path=(), ms=5):
    return advise(tables or catalog(),[],[(1,text,1,ms)],search_path=path)


def test_order_invariant():
    for sql in ("p.kind=q.kind AND p.id=q.id","p.id=q.id AND p.kind=q.kind"):
        result = report("SELECT * FROM sales.t p LEFT JOIN old.t q ON "+sql)
        assert {(s["schema"],tuple(s["columns"])) for s in result["suggestions"]
                if len(s["columns"])==2}=={("sales",("id","kind")),("old",("id","kind"))}


@pytest.mark.parametrize("where,kind,fields",[
    ("lower(p.label)='a'","lower",["label"]),
    ("upper(p.label)=$1","upper",["label"]),
    ("p.id=1 OR p.kind=4 OR p.id=2","bitmap_or",["id","kind"])])
def test_only_review(where,kind,fields):
    out = report("SELECT * FROM sales.t p WHERE "+where)
    assert not out["suggestions"] and not out["coverage"]["resolved_ms"]
    assert out["review_candidates"]==[dict(kind=kind,fields=fields,schema="sales",table="t",
                                         observed_ms=5,review_only=True)]


@pytest.mark.parametrize("q",[
    "sales.t WHERE lower(kind)='a'", "sales.t WHERE upper(trim(label))='x'",
    "sales.t WHERE lower(missing)='a'", "sales.t WHERE length(label)=1",
    "sales.t WHERE label='a' OR id>1","sales.t WHERE id=1 OR kind=id",
    "sales.t WHERE lower(label)=random()","sales.t WHERE id=1 OR missing=3",
    "sales.t JOIN old.t b ON true WHERE lower(b.label)='a'",
    "(SELECT * FROM sales.t) d WHERE lower(d.label)='a'",
    "sales.t WHERE EXISTS (SELECT 1)", "sales.t WHERE id=1 OR kind IS NULL"])
def test_review_abstains(q):
    assert "review_candidates" not in report("select * from "+q)


def test_postgres_review():
    if not os.getenv("V34_TEST_DSN"):
        pytest.skip("Requires disposable PG16")
    result = review419.proof(os.environ["V34_TEST_DSN"])
    assert "BitmapOr" in result["bitmap_or"]["nodes"]
    assert result["lower"]["keys"]==result["upper"]["keys"]==["label"]


def test_context_and_mutable_results(monkeypatch):
    cache.clear_analysis_cache()
    q = "select * from t where id=101"
    t = catalog()
    one = report(q,tables=t,path=["old","sales"])["suggestions"][0]
    assert one["schema"]=="old"
    one["columns"].append("poison")
    assert report(q,tables=t,path=["old","sales"],ms=7)["suggestions"][0]["columns"]==["id"]
    t["old","t"]["indexes"]=[["id"]]
    assert not report(q,tables=t,path=["old","sales"])["suggestions"]
    assert report(q,tables=t,path=["sales","old"])["suggestions"][0]["schema"]=="sales"
    t["sales","t"]["columns"][0]="uid"
    assert not report(q,tables=t,path=["sales","old"])["suggestions"]
    assert not report(q,tables=t)["suggestions"]
    t = catalog()
    expression = "select * from sales.t where lower(label)='SENSITIVE_MARKER'"
    assert report(expression,tables=t)["review_candidates"]
    t["sales","t"]["types"][1]="int"
    assert "review_candidates" not in report(expression,tables=t)
    assert "SENSITIVE_MARKER" not in repr(cache._cache)
    cache.clear_analysis_cache()
    monkeypatch.setattr(cache,"MAX_ENTRIES",2)
    for i in (1,2,1,3):
        report(f"select * from sales.t where id={i}")
    assert len(cache._cache)==2
    cache.clear_analysis_cache()
    assert cache.lookup(b"key","d"*4097,lambda: "sentinel")=="sentinel"
    assert not cache._cache


def test_concurrent_namespaces():
    def check(i):
        schema = "sales" if i%2 else "old"
        row, = report("select * from t where id=7",path=[schema],ms=i)["suggestions"]
        return row["schema"]==schema and row["observed_ms"]==i
    with ThreadPoolExecutor(max_workers=8) as pool:
        assert all(pool.map(check,range(500)))


def test_projection_equivalence():
    for n in (1,10,500,1001):
        text = "SELECT "+", ".join(["id"]*n)+" FROM SALES.t LIMIT 0;"
        digest,keys,reason,_ = cache.flat_projection(text,catalog())
        assert digest==fingerprint(parse_select(text)) and keys==() and reason=="no_predicate"
    basic = "select ID, kind from sales.t"
    assert cache.flat_projection(basic,catalog())[0]==fingerprint(parse_select(basic))
    for q in [basic+";select 1",basic+" where kind=1","select id from bad.t",
              "select label as id from sales.t","select missing from sales.t",
              "select * from sales.t","select id from sales.t for update"]:
        assert cache.flat_projection(q,catalog()) is None
    assert report(basic+";select 1")["skipped"]==1
    assert advise(catalog(),[dict(source=["sales","t"],columns=["id"])],[])["suggestions"][0]["foreign_key"]


def test_hidden_interaction_and_overflow():
    # No assumption that two-way effects upper-bound higher-order synergy.
    items = [dict(index=i,size_bytes=1) for i in range(10)]
    secret = (7,8,9)
    def score(group):
        return 100 if tuple(x["index"] for x in group)==secret else 0
    out = choose(items,3,score)
    assert out["evaluations"]<=96 and out["objective"]==0
    assert choose(items,3,score,max_evaluations=200)["objective"]==100
    with pytest.raises(ValueError):
        choose(items,2,lambda _:float("inf"))
    assert choose(items,3,lambda _:0,max_evaluations=1)["evaluations"]==1
    assert choose(items,1,lambda _:5)["used_bytes"]==1


def test_frozen_replay():
    data = json.loads((EVIDENCE/"strategies.json").read_text())
    for seed in strategies419.SEEDS:
        rows = search44.synthetic(200,seed)
        summary = strategies419.stats(rows)
        assert summary["passed"] and summary==data[str(seed)]["metrics"]["after"]
        assert [[r["optimum"],r["approx"],r["evaluations"]] for r in rows]==data[str(seed)]["plans"]["after"]
    assert not strategies419.stats([dict(loss_pct=0,within_budget=False,evaluations=96,
        exact_match=True,approx=1,optimum=1)])["passed"]


def test_search_controls():
    items = [dict(index=i,size_bytes=1) for i in range(6)]
    for method in ("greedy","swap","local","capacity_dfs","beam"):
        for exact in (0,6):
            found = strategies419.alternative(method,items,3,len,exact_limit=exact,max_evaluations=10)
            expected = 3 if exact or method=="capacity_dfs" else 2
            assert found["objective"]==found["used_bytes"]==expected
            if not exact:
                assert found["evaluations"]<=10
                assert strategies419.alternative(method,items,3,len,exact_limit=0)["objective"]==3
    with pytest.raises(ValueError):
        stress419.summarize([])


def test_pg_normalized_projection_and_limits():
    from tools.reliability42 import regression
    from tools.gate419 import check,CRITICAL
    for q in ["SELECT id, label FROM sales.t LIMIT $1","select kind from sales.t LIMIT $24"]:
        assert cache.flat_projection(q,catalog())[0]==fingerprint(parse_select(q))
    assert regression([10.]*20,[10.5]*20,10,limit=.05)["passed"]
    assert not regression([10.]*20,[10.51]*20,10,limit=.05)["passed"]
    graph = dict(imports=dict.fromkeys(CRITICAL|{"other"}),cycles=[])
    s = dict(covered_lines=93,num_statements=100,covered_branches=95,num_branches=100)
    files = {k+".py":dict(summary=s.copy()) for k in graph["imports"]}
    report = dict(totals=s.copy(),files=files)
    assert check(report,graph)["failed"]==[]
    files["portfolio.py"]["summary"]["covered_branches"]=94
    report["totals"]["covered_lines"]=92
    assert set(check(report,graph)["failed"])=={"portfolio","num_statements"}
    graph["cycles"]=[["a","a"]]
    assert "module graph" in check(report,graph)["failed"]


def test_api_timeout_is_not_a_speedup():
    rows = [dict(scenario=shape,version=v,analysis_ms=100 if v=="before" else 50,ms=100,
                 sampled=1000,status="sampled",active=0,digest="same")
            for shape in ("wide","short") for v in ("before","after") for _ in range(4)]
    assert stress419.summarize(rows)["passed"]
    rows[-1]["status"]="partial"
    assert not stress419.summarize(rows)["passed"]
    rows[-1].update(status="sampled",digest="wrong")
    assert not stress419.summarize(rows)["passed"]


def test_independent_triples():
    from tools.triples419 import replay
    evidence = json.loads((EVIDENCE/"triple_check.json").read_text())
    study = replay(192205)
    assert study==evidence["192205"]["after"]
    assert study["optimal"]>=90 and study["median"]<=2
    assert study["mean"]<=1.5 and study["worst"]<=15
    assert all(a["optimum"]==b["optimum"] for a,b in zip(
        study["rows"],evidence["192205"]["before"]["rows"],strict=True))
    items = [dict(index=i,size_bytes=1) for i in range(8)]
    result = choose(items,3,lambda group:100 if [x["index"] for x in group]==[1,2,3] else 0)
    assert result["strategy"]=="triple_probe" and result["objective"]==100
    assert result["evaluations"]<=96
