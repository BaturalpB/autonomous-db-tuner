"""v4.5 contract, replay and isolation tests."""
from copy import deepcopy
from pathlib import Path
from random import Random
import os
from unittest.mock import Mock

import pytest

import learning45 as ml
import policy45 as p
from tools import evaluate45 as ev, workload45 as lab

ROOT = Path(__file__).resolve().parents[1]/"evidence45"
BUDGET = lab.BUDGET


@pytest.fixture(scope="module")
def data():
    return ev.read(ROOT,"development")


@pytest.fixture
def row(data):
    return deepcopy(data["train"][0])


def test_literal_and_namespace_are_not_holdout_axes():
    assert lab.template("select * from t.x where a=42")==lab.template("SELECT * FROM u.x WHERE a=73")
    assert lab.template("select sum(a) from t.x")!=lab.template("select avg(a) from t.x")
    ev.check_design()
    assert not ev.history().intersection(r["family"] for r in ev.expected("test"))


@pytest.mark.parametrize("field",["id","window","columns","budget","family","schema","version"])
def test_manifest_tampering(data,field):
    rows = list(data["train"])
    rows[1] = dict(rows[1],**{field:None})
    with pytest.raises(ValueError,match="identity"):
        ev.check_data(dict(train=rows))


def test_missing_arm_or_invalid_measurement(data):
    rows = deepcopy(data["train"])
    r = rows[0]
    r["outcomes"]["a"]["ms"] = float("nan")
    with pytest.raises(ValueError,match="measurement"):
        ev.check_data(dict(train=rows))
    del r["outcomes"]["a"]
    with pytest.raises(ValueError,match="Incomplete"):
        ev.check_data(dict(train=rows))
    assert p.feedback(r) is None
    result = p.replay([r],BUDGET,"no_op",None,17,False,{})
    assert result["regret"] is None and result["reward"]==0


def test_noncausal(data):
    rows = deepcopy(data["train"])
    rows[0]["boundary"] = rows[0]["finish"]
    with pytest.raises(ValueError,match="causal"):
        ev.check_data(dict(train=rows))
    with pytest.raises(ValueError,match="ordered"):
        ev.freeze(dict(test=rows))
    with pytest.raises(ValueError,match="Training"):
        p.train(data["selection"],BUDGET,"ucb1",17)


def test_feature_allow_list(row):
    changed = dict(row,lag_ms=5000,actual_ms=999999,outcomes=None,calls=123,estimated_bytes=999)
    assert ml.design([row])==ml.design([changed])
    assert len(ml.design([row])[0])==len(ml.FEATURES)
    for bad in [dict(op=6),dict(x=[]),dict(width=float("inf"))]:
        with pytest.raises(ValueError):
            ml.design([dict(row,**bad)])
    with pytest.raises(ValueError):
        p.decide(row,BUDGET,"ucb1",{},Random(17),True,{})
    with pytest.raises(ValueError):
        p.train([],BUDGET,"random",17)


def test_nonfinite_prediction(row):
    old = Mock()
    old.predict.return_value = [1.]
    broken = Mock()
    broken.predict.return_value = [float("nan")]
    with pytest.raises(ValueError,match="Invalid prediction"):
        ml.predict((1,1,old,dict(forest=broken)),[row])


def test_no_unobserved_feedback(row):
    del row["outcomes"]
    for name in p.LEARNERS:
        assert p.train([row],BUDGET,name,17)[p.context(row)]==[[1,0.],[0,0.]]
        assert p.train([dict(row,plans=97)],BUDGET,name,17)=={}


def test_policy_limits(row):
    inputs = {k:row[k] for k in p.ARM_FIELDS}
    state = {p.context(row):[[4,0.],[4,1.]]}
    def decide(**kwargs):
        return p.decide(dict(inputs,**kwargs),BUDGET,"ucb1",state,Random(17),True,dict(writes=(1,300)))
    assert decide(plans=96,estimated_bytes=BUDGET["bytes"])==(True,"frozen")
    assert decide(writes=301)==(False,"drift")
    for overrides in [dict(writes=-1),dict(plans=97),dict(estimated_bytes=BUDGET["bytes"]+1),
                      dict(projected_pct=float("nan")),dict(estimated_bytes=0)]:
        assert decide(**overrides)==(False,"budget")
    state[p.context(row)][1][0] = 3
    assert decide()==(False,"support")
    state.clear()
    assert decide()==(False,"support")
    row["outcomes"]["a"]["bytes"] = BUDGET["bytes"]+1
    assert p.replay([row],BUDGET,"priority",None,17,True,{})["violations"]==1


def test_utility_debits_write_build_and_space(row):
    row.update(calls=10,writes=32)
    row["outcomes"] = {"-":dict(ms=10,bytes=0,build_ms=0,write_ms=1),
                       "a":dict(ms=5,bytes=1048576,build_ms=9,write_ms=2)}
    assert p.utility(row,"-")==0
    assert p.feedback(row)==.3
    row["writes"] = 3200
    assert p.feedback(row)==-1


def test_selection_and_fallback(row):
    assert ml.accepted(dict(median=dict(mae_ms=10),x=dict(mae_ms=8,r2=.01)),"x")
    assert not ml.accepted(dict(median=dict(mae_ms=10),x=dict(mae_ms=8,r2=None)),"x")
    assert ml.source(row,["filter"],{"rows":[1,9000]},True)=="model"
    assert ml.source(row,["filter"],{"rows":[1,8000]},True)=="observed"
    assert ml.source(dict(row,lag_ms=None),[],{},True)=="plan"
    assert ml.route(False,True,float("nan"))=="plan"
    assert ml.route(False,True,1)=="observed"


def test_crossed_bootstrap():
    cells = {(s,w):2.5 for s in range(4) for w in range(3)}
    assert ml.paired(cells)==dict(mean=2.5,low=2.5,high=2.5)
    cells[0,0] = -100.
    assert ml.paired(cells)["low"]<0
    cells[0,0] = float("inf")
    with pytest.raises(ValueError):
        ml.paired(cells)
    del cells[0,0]
    with pytest.raises(ValueError):
        ml.paired(cells)


def test_promotion_requires_strict_superiority():
    rows = [dict(schema=s,window=w) for s in range(4) for w in range(3)]
    reports = {m:dict(violations=0,regret=0.,reward=0.,values=[0.]*12)
               for m in p.LEARNERS+p.REFERENCES}
    assert not ev.compare(rows,reports,"ucb1")["passed"]
    reports["ucb1"].update(values=[1.]*12,reward=1.)
    assert ev.compare(rows,reports,"ucb1")["passed"]
    reports["ucb1"]["violations"] = 1
    assert not ev.compare(rows,reports,"ucb1")["passed"]


@pytest.mark.skipif(not os.getenv("V34_TEST_DSN"),reason="Disposable PostgreSQL fixture required")
def test_real_pg_savepoints():
    with lab.fixture(os.environ["V34_TEST_DSN"],"sales") as (_,_,db,_):
        rows = lab.collect(db,"train",0,0)
        assert len(rows)==25 and sum(r["resolved"] for r in rows)==20
        assert all(len(r["outcomes"])==8 for r in rows[-5:])
        assert db.execute("SELECT to_regclass('lab45_train_narrow.facts')").fetchone()==(None,)
        assert db.execute("SELECT count(*) FROM hypopg_list_indexes").fetchone()==(0,)


def test_independent_final_replay(data):
    test = ev.read(ROOT,"test")
    lock = ev.read(ROOT,"lock")
    expected = ev.read(ROOT,"report")
    computed,model,learned = ev.freeze(data)
    for field in ("development","test_design","sources","policy","budget","support","limits"):
        assert lock[field]==computed[field]
    assert lock["model"]["selected"]==computed["model"]["selected"]
    assert lab.digest(lock)==expected["lock_digest"]
    assert lab.digest(test)==expected["test_digest"]
    with pytest.raises(ValueError,match="Unsealed"):
        ev.score(data,test,dict(lock,sealed=test["test"][0]["start"]),model,learned)
    result = ev.score(data,test,lock,model,learned)
    assert result["coverage"]==expected["coverage"]
    assert result["coverage"]["n"]==300 and result["coverage"]["cells"]==12
    assert result["accuracy"]["all"]["passed"] and result["ranking"]["passed"]
    assert result["allowed"]==["filter","group","join","sort"]
    assert result["policy"]["mode"]=="experimental" and not result["live_enabled"]
    for k,v in result["policy"]["methods"].items():
        stored = expected["policy"]["methods"][k]
        assert v["reward"]==pytest.approx(stored["reward"])
        assert v["regret"]==pytest.approx(stored["regret"])
        assert v["votes"]==stored["votes"] and not v["violations"]
    assert result["interaction"]["count"]==60
    assert sum(r["source"]=="observed" for r in result["shadow"])==61
    assert all(r["proposal"]=="no_op" for r in result["shadow"])


def test_immutable_outputs(tmp_path):
    ev.write(tmp_path,"test",{"x":1})
    with pytest.raises(FileExistsError):
        ev.write(tmp_path,"test",{"x":2})
    assert ev.read(tmp_path,"test")=={"x":1}


def test_cli_lock_and_single_use(tmp_path,monkeypatch):
    ev.write(tmp_path,"development",{})
    monkeypatch.setattr(ev,"freeze",lambda dev:({"version":1},None,None))
    monkeypatch.setattr(ev,"run",lambda parts:{"test":[]})
    monkeypatch.setattr(ev,"score",lambda *args:dict(coverage={},selected="forest",allowed=[],ranking={}))
    ev.main("freeze",tmp_path)
    with pytest.raises(ValueError,match="Expected"):
        ev.main("invalid",tmp_path)
    ev.main("collect",tmp_path)
    ev.main("replay",tmp_path)
    with pytest.raises(ValueError,match="already"):
        ev.main("collect",tmp_path)
    monkeypatch.setattr(ev,"score",lambda *args:dict(changed=True))
    with pytest.raises(ValueError,match="differs"):
        ev.main("replay",tmp_path)
    monkeypatch.setattr(ev,"freeze",lambda dev:({"version":2},None,None))
    with pytest.raises(ValueError,match="mismatch"):
        ev.main("replay",tmp_path)


def test_reject_prior_template(monkeypatch):
    monkeypatch.setattr(ev,"history",lambda:{ev.expected("test")[0]["family"]})
    with pytest.raises(ValueError,match="collision"):
        ev.check_design()


def test_ordered_cells_and_strict_holdout(data):
    test = ev.read(ROOT,"test")
    last = None
    for part in [*data.values(),test["test"]]:
        for i in range(0,len(part),25):
            cell = part[i:i+25]
            assert len(ml.blocks(cell))==1
            assert len({r["family"] for r in cell})==25
            assert last is None or last<cell[0]["start"]
            last = cell[-1]["finish"]
    with pytest.raises(ValueError,match="Unexpected split"):
        ev.score(data,{}, {},None,None)
    first = data["train"][-1]
    test["test"][0].update({k:first[k] for k in ("start","boundary","finish")})
    with pytest.raises(ValueError,match="Overlapping"):
        ev.check_data({"train":data["train"],**test})


def test_no_candidate_is_not_a_measured_success(monkeypatch,row):
    monkeypatch.setattr(lab,"runtime",lambda *a,**k:1.)
    monkeypatch.setattr(lab,"advise",lambda *a:dict(suggestions=[]))
    with pytest.raises(ValueError,match="Unresolved"):
        lab.observe(None,"SELECT 1",row)
