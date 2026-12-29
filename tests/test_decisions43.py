from math import inf, nan
import os
from pathlib import Path

import pytest

from bandit_agent import BanditAgent, Context, Feedback, MixedContext, PriorWindow
from decision_budget import Limits, Window, assess
from mixed_bench import phase
from planner_eval import family_estimate, family_metrics, study
from shadow import review_mixed
from tools import families43, mixed43


LIMITS = dict(wal_per_write=200,wal_per_second=10000,write_p95_ms=11,index_bytes=1000,min_tps=100)
BEFORE = dict(workload="w",committed=True,reads=100,writes=100,read_total_ms=100,elapsed_s=2,
              wal_bytes=10000,index_bytes=0,write_p95_ms=10,counts=(30,30,40),tails=(10.,10.,10.))
AFTER = dict(BEFORE,read_total_ms=10,wal_bytes=20000,index_bytes=1000,write_p95_ms=11,tails=(11.,11.,11.))


def gate(before=BEFORE,after=AFTER,limits=LIMITS):
    return assess(Window(**before),Window(**after),Limits(**limits))


@pytest.mark.parametrize("metric",LIMITS)
def test_numeric_boundaries(metric):
    v = LIMITS[metric]
    sign = -1 if metric=="min_tps" else 1
    assert gate(limits=dict(LIMITS,**{metric:v+sign}))["decision"]=="manual_review"
    assert gate()["decision"]=="manual_review"
    result = gate(limits=dict(LIMITS,**{metric:v-sign}))
    assert ("tps" if metric=="min_tps" else metric) in result["reasons"]
    assert result["reward"]==-1 and not result["applied"]
    with pytest.raises(ValueError):
        gate(limits={k:v for k,v in LIMITS.items() if k!=metric})
    for bad in (0,-1,None,inf,nan,True):
        with pytest.raises(ValueError):
            gate(limits=dict(LIMITS,**{metric:bad}))


@pytest.mark.parametrize("change",[
    dict(writes=0),dict(writes=1),dict(elapsed_s=0),dict(elapsed_s=1e-320),
    dict(wal_bytes=0),dict(reads=0),dict(index_bytes=0),dict(read_total_ms=nan),
    dict(workload="other"),dict(committed=False),dict(tails=(nan,1.,1.)),dict(reads=99)])
def test_bad_measurements(change):
    with pytest.raises(ValueError):
        gate(after=dict(AFTER,**change))


def test_penalties_and_vetoes():
    assert gate()["reward"]==pytest.approx(.375)
    assert gate(after=dict(AFTER,wal_bytes=15000))["reward"]>gate()["reward"]
    assert gate(after=dict(AFTER,elapsed_s=1))["reasons"]==["wal_per_second"]
    assert gate(after=dict(AFTER,write_p95_ms=11.01))["reasons"]==["write_p95_ms","write_regression"]
    assert gate(after=dict(AFTER,tails=(11.,11.1,10.)))["reasons"]==["regression_update"]
    assert gate(after=dict(AFTER,read_total_ms=100))["reasons"]==["no_read_gain","nonpositive_reward"]
    assert gate(dict(BEFORE,counts=(19,41,40)),dict(AFTER,counts=(19,41,40)))["reasons"]==["small_sample_insert"]
    assert review_mixed({}, {},None)["reward"] is None
    with pytest.raises(ValueError):
        assess(Window(**BEFORE),Window(**AFTER),None)
    with pytest.raises(ValueError):
        gate(before=dict(BEFORE,read_total_ms=1e-320))
    with pytest.raises(ValueError):
        phase(None,None,"shift",0,False)


def test_context_and_storage(tmp_path):
    agent = BanditAgent(tmp_path/"policy.sqlite")
    legacy = Context(source="demo")
    assert legacy.key()=="demo:select:unknown:0:0:1"
    agent.feedback(Feedback(context=legacy,action="add_index",before_ms=1,after_ms=2),event_id="w")
    def context(w=.1,space=1000,weight=.25,omit=False):
        return MixedContext(prior=PriorWindow(write_ratio=w,selectivity=.02,table_bytes=65536,
                                              remaining_bytes=space),
                            limits=Limits(**LIMITS,wal_weight=weight),omit_write=omit)
    ctx = context()
    assert agent.choose_mixed(ctx)["support"]==0
    assert ctx.key()!=context(.9).key()
    assert context(.1,omit=True).key()==context(.9,omit=True).key()
    for i in [0,0,1,2,3]:
        a,b = [Window(**dict(r,workload=str(i))) for r in (BEFORE,AFTER)]
        agent.learn_mixed(ctx,a,b)
    reopened = BanditAgent(agent.path)
    assert reopened.choose_mixed(ctx)["support"]==4
    assert reopened.choose_mixed(ctx)["action"]=="add_index"
    for other in [context(.9),context(omit=True),context(weight=.3)]:
        assert reopened.choose_mixed(other)["action"]=="no_op"
    assert reopened.state()["arms"]["add_index"]["count"]==1
    # A cancellation near the decision boundary must not flip a positive mean to zero.
    other = context(weight=.5)
    with reopened.store() as db:
        db.executemany("INSERT INTO mixed_events VALUES (?,?,?,?)",
                       [(other.key(),str(i),v,"{}") for i,v in enumerate((.5,1e-18,-.5,0.))])
    assert reopened.choose_mixed(other)["mean"]==2.5e-19
    assert reopened.choose_mixed(other)["action"]=="add_index"
    assert reopened.choose_mixed(context(space=999))["action"]=="no_op"
    with pytest.raises(ValueError):
        agent.learn_mixed(context(space=999),a,b)


def test_families():
    data = [dict(actual_ms=10,pred=10+i) for i in range(20)]
    assert family_metrics(data,"pred")==dict(n=20,cv=0.,mae_ms=9.5,p95_ms=18,r2=None)
    assert family_metrics(data+[dict(actual_ms=120,pred=50)],"pred")["r2"] is not None
    for rows in [[],[dict(actual_ms=0,pred=1)],[dict(actual_ms=2,pred=inf)]]:
        with pytest.raises(ValueError):
            family_metrics(rows,"pred")
    assert family_estimate({},"unknown",[],33)==dict(source="plan",cost=33,predicted_ms=None)
    with pytest.raises(ValueError):
        family_estimate({},"join",[],nan)
    with pytest.raises(ValueError):
        study([],[],[])
    class Broken:
        def predict(self,x):
            return [nan]
    with pytest.raises(ValueError):
        family_estimate({"join":Broken()},"join",[],10)


@pytest.mark.skipif(not os.getenv("V34_TEST_DSN"),reason="Require disposable PG16")
def test_families_postgres():
    report = families43.run(os.environ["V34_TEST_DSN"],steps=2)
    assert len(report["test"])==10 and not report["promoted"]
    with pytest.raises(ValueError,match="Repeated"):
        study(report["train"],report["train"],report["test"])


@pytest.mark.skipif(not os.getenv("V34_TEST_DSN"),reason="Require disposable PG16")
def test_four_profiles(monkeypatch):
    rows = mixed43.collect(os.environ["V34_TEST_DSN"],1,2)
    assert [r["profile"] for r in rows]==list(mixed43.SCENARIOS)
    assert rows[-1]["prior"]["write_ratio"]==.1
    assert rows[-1]["pair"][0]["write_ms"]["n"]==400
    with pytest.raises(ValueError,match="Overlapping"):
        mixed43.replay(rows+rows)
    with pytest.raises(ValueError,match="split"):
        mixed43.replay(rows)
    # Fast replay against the actual frozen run, no second long benchmark in CI.
    import json
    report = json.loads((Path(__file__).resolve().parents[1]/"evidence43/mixed.json").read_text())
    monkeypatch.setattr(mixed43,"collect",lambda *args:report["rows"])
    replayed = mixed43.run(None)
    assert replayed["passed"] and replayed["replay"]==report["replay"]
    for r in report["rows"]:
        a,b = sorted(r["pair"],key=lambda x:x["indexed"])
        assert review_mixed(a,b,mixed43.LIMITS)==r["review"]
