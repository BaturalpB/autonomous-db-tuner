import json
import os
from pathlib import Path
from unittest.mock import Mock

import pytest

import shadow
from planner_eval import check_splits, FIELDS, ranking, policies
from size_calibration import bucket, calibrated, fit
from tools import reliability42 as rel


def test_regression():
    for bad in ([],[1.0],[1.0]*4):
        with pytest.raises(ValueError):
            rel.regression(bad,[1.0]*2)
    assert rel.p95(range(1,21)) == 19
    assert not rel.regression([10.0]*4,["disconnect"]*4)["passed"]
    assert rel.regression([10.0]*20,[11.0]*20,100)["passed"]
    result = rel.regression([10.0]*20,[12.0]*20,100)
    assert result["interval_ms"] == [2,2] and not result["passed"]
    with pytest.raises(ValueError):
        rel.compare(Path.cwd())


@pytest.mark.parametrize("key,value",[(1,"dense"),(500,"repeated"),(-.5,"sparse"),
                                      (None,None),(0,None)])
def test_bucket(key,value):
    assert bucket(10000, key)==value
    assert bucket(9900,key) is None


def test_size():
    row = dict(split="train",actual=8192,raw=16384,bucket="dense")
    assert not fit([row]*2)
    factors = fit([row]*3)
    assert calibrated(16384,"dense",factors)==8192
    assert calibrated(16384,"other",factors)==16384
    with pytest.raises(ValueError):
        fit([dict(row,split="test")])
    with pytest.raises(ValueError):
        calibrated(8192,"dense",{"dense":float("nan")})


def test_review():
    before = dict(weighted_read_ms=100,write_p95_ms=10)
    after = dict(weighted_read_ms=80,write_p95_ms=11)
    assert shadow.review(before,after,10,10)["decision"]=="abstain"
    assert shadow.review(before,after,10,10,committed=True)["decision"]=="manual_review"
    for field,value in [("weighted_read_ms",100),("write_p95_ms",11.01),
                        ("write_p95_ms",None),("weighted_read_ms",float("nan"))]:
        result = shadow.review(before,dict(after,**{field:value}),10,10,committed=True)
        assert not result["applied"] and result["decision"]=="abstain"
    assert "storage" in shadow.review(before,after,11,10,committed=True)["reasons"]


def test_partial(monkeypatch):
    period = dict(status="partial",queries=[
        dict(status="measured",userid=2,queryid="q",delta=dict(calls=3,mean_ms=20)),
        dict(status="entered_sample",delta=None)])
    monkeypatch.setattr(shadow,"delta",Mock(return_value=period))
    report = shadow.shadow(None,None,None)
    assert report["decision"]=="abstain" and report["excluded"]==1
    assert report["priorities"][0]["total_ms"]==60
    with pytest.raises(ValueError):
        shadow.rank([("unknown",0,0)])


def test_ranking():
    rows = [dict(actual_ms=10,predicted_ms=9,cost=3,calls=10),
            dict(actual_ms=50,predicted_ms=60,cost=100,calls=1)]
    result = ranking(rows)
    assert result["predicted_ms"]["share"]==pytest.approx(2/3)
    assert result["cost"]["share"]==pytest.approx(1/3)


def test_leakage():
    a = dict(schema="a",family="a",x=[0]*len(FIELDS),actual_ms=10)
    for b in [dict(a,family="b"),dict(a,schema="b")]:
        with pytest.raises(ValueError):
            check_splits([a],[b])
    with pytest.raises(ValueError):
        check_splits([dict(a,x=[])])
    with pytest.raises(ValueError):
        policies([dict(cycle=0,id="q"),dict(cycle=4,id="q")])


@pytest.fixture
def dsn():
    if not os.getenv("V34_TEST_DSN"):
        pytest.skip("Requires disposable PG16")
    return os.environ["V34_TEST_DSN"]


def test_short_soak(dsn):
    result = rel.soak(dsn,.8)
    assert not result["passed"] and result["closed"] and result["restored"]
    assert not result["errors"] and result["windows"][0]["count"]>0


def test_storage(dsn):
    from tools.storage42 import run
    data = run(dsn,pairs=1,batches=1)
    assert len(data["sizes"])==15 and len(data["runs"])==4
    assert len(data["factors"])==3
    assert all(r["wal_bytes"]>0 and r["all_ms"]["n"]==400 for r in data["runs"])
    assert not data["passed"]


def test_lab_calibration(dsn):
    from index_lab import validate
    with rel.fixture(dsn,"sales") as (_,_,db,queries):
        with pytest.raises(ValueError,match="size factors"):
            validate(db,[{"sql":queries[3]}],0,factors=[])
        r = validate(db,[{"sql":queries[3]}],1000000,5,factors={"repeated":.5})
        assert r["selected"] and r["selected"][0]["raw_bytes"]>1000000
        assert r["within_real_budget"] and not r["review"]["applied"]
        assert r["review"]["decision"]=="abstain"


def test_learning(dsn):
    from tools.learning42 import experiment
    with rel.fixture(dsn,"sales") as (_,_,db,_):
        result,bundle = experiment(db,count=2,samples=1)
    assert bundle[0]==list(FIELDS) and result["agent"]["held"]==16
    assert len(result["agent"]["methods"])==5
    assert not result["passed"] and not result["agent"]["applied"]
    assert len(result["model"]["validation"])==2
    assert "predicted_ms" in result["model"]["scores"]["all"]
    json.dumps(result,allow_nan=False)



def evidence(name):
    root = Path(__file__).resolve().parents[1]
    return json.loads((root/"evidence42"/(name+".json")).read_text())


def test_reproduce_model():
    from planner_eval import fit as train, score_model, predict
    r = evidence("learning")
    bundle,info = train(r["train"],r["validation"])
    assert info["fit_sha256"] == r["model"]["fit_sha256"]
    test = r["model"]["rows"]
    score = score_model(bundle,info,r["train"],r["validation"],test)
    assert score["passed"]
    assert score["ranking"] == r["model"]["ranking"]
    assert score["scores"]["all"]["predicted_ms"]["mae_ms"] == pytest.approx(
        r["model"]["scores"]["all"]["predicted_ms"]["mae_ms"])
    with pytest.raises(ValueError):
        score_model(([],None),info,r["train"],r["validation"],test)
    with pytest.raises(ValueError):
        predict(Mock(predict=lambda x:[float("nan")]),test,0)
    held = r["agent"]["held"]
    assert held>=60 and held==len({x["id"] for x in r["decisions"] if x["cycle"]>=4})
    assert not r["agent"]["applied"]


def test_storage_evidence():
    from tools.storage42 import comparison
    from mixed_bench import phase
    with pytest.raises(ValueError):
        phase(None,None,None,None,None,batches=11)
    data = evidence("storage")
    assert data["passed"] and data["calibrated_mdape"] < data["raw_mdape"]
    assert sum(r["all_ms"]["n"] for r in data["runs"])==64000
    for profile,saved in data["profiles"].items():
        assert saved == comparison(data["runs"],profile)
        assert not saved["review"]["applied"]
    for r in data["runs"]:
        if r["indexed"]:
            r["delete_ms"]["p95"] = 1000000
            r["tps"] = 1
    assert {"regression_delete","lower_tps"}.issubset(
        comparison(data["runs"],"balanced")["review"]["reasons"])


def test_measurements():
    soak = evidence("soak")
    assert soak["elapsed"]>=300 and not soak["errors"] and soak["restored"] and soak["closed"]
    assert sum(w["killed"] for w in soak["windows"])>=2
    data = evidence("comparison")
    assert len(data["targets"])==2 and data["rounds"]>=600
    for target in data["targets"]:
        assert len(target["old"]["samples"])==data["rounds"]
        check = rel.regression(target["old"]["samples"],target["new"]["samples"],100)
        assert check["passed"] and check["change_pct"]==pytest.approx(target["change_pct"])


def test_guarded(dsn):
    from planner_eval import guarded
    from tools.learning42 import challenge
    result = evidence("challenge")
    assert result==guarded(result["training"],result["held"])
    with pytest.raises(ValueError):
        guarded([],result["training"])
    with rel.fixture(dsn,"sales") as (_,_,db,_):
        short = challenge(db,count=1)
    assert not short["enabled"] and not short["beats_references"]


def test_campus(dsn):
    from tools import campus42
    data = evidence("learning")
    with rel.fixture(dsn,"sales") as (_,_,db,_):
        result = campus42.check(db,data)
        assert len(result["rows"])==80
        data["model"]["fit_sha256"]="missing"
        with pytest.raises(ValueError):
            campus42.check(db,data)
