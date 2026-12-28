import pytest
from monitor_delta import compare


def point(*values, **changes):
    return dict(dict(status="available", reset="a", restart="b", dealloc=0, observer=1,
                     rows=[dict(userid=user, queryid="q", calls=n, total_ms=ms)
                           for user,n,ms in values]), **changes)


def test_exercise():
    a,b,c,d = [point((1,n,ms)) for n,ms in [(10000,200000),(12000,250000),
                                            (300,9000),(800,24000)]]
    assert compare(a,b,300)["observed"]["mean_ms"] == 25
    lost = compare(b,c,300)
    assert lost["observed"] is None
    assert lost["queries"][0]["status"] == "counter_decreased"
    assert compare(c,d,300)["observed"]["mean_ms"] == 30


def test_top_and_roles():
    a = point((1,10,100),(2,2,20),(3,8,10))
    b = point((1,12,140),(2,3,30),(4,99,500))
    r = compare(a,b,12)
    assert r["status"] == "partial"
    assert [x["status"] for x in r["queries"]] == [
        "measured","measured","left_sample","entered_sample"]
    assert r["observed"] == dict(calls=3,total_ms=50,mean_ms=50/3,calls_per_second=.25)
    assert r["queries"][-1]["delta"] is None


@pytest.mark.parametrize("key", ["reset","restart","dealloc","observer"])
def test_discontinuity_even_when_counters_grow(key):
    r = compare(point((1,2,5)), point((1,50,90), **{key: 42}), 5)
    assert r["status"] == key + "_changed" and r["observed"] is None


def test_unknown_vs_idle():
    p = point((1,5,60))
    assert compare(None,p,3)["status"] == "missing_counters"
    assert compare(p,p,0)["status"] == "invalid_interval"
    assert compare(p,point(status="unavailable"),1)["observed"] is None
    assert compare(point(),point(),1)["status"] == "empty_sample"
    assert compare(p,point((1,5,65)),1)["queries"][0]["status"] == "inconsistent"
    assert compare(p,point((1,8,30)),1)["observed"] is None
    assert compare(p,p,5)["observed"] == dict(calls=0,total_ms=0,mean_ms=None,calls_per_second=0)
