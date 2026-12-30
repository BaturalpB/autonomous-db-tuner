"""Deterministic failure injection for the experiment controllers."""
from contextlib import contextmanager
import json
import sys
from unittest.mock import Mock

import pytest

from tools import release41 as legacy
from tools import reliability42 as rel


@pytest.fixture
def simulation(tmp_path,monkeypatch):
    (tmp_path/"monitor.py").touch()
    monkeypatch.setenv("LAB_A","a")
    monkeypatch.setenv("LAB_B","b")
    state = dict(order=[],closed=[],mode="normal",leak=False)

    @contextmanager
    def fixture(dsn, schema):
        db = Mock()
        db.execute.return_value.fetchone.return_value = (int(state["leak"]),)
        try:
            yield dsn,"test-reader",db,["SELECT 1"]
        finally:
            state["closed"].append(schema)

    @contextmanager
    def engine(path,env):
        label = "a" if path==tmp_path else "b"
        def run():
            state["order"].append(label)
            if state["mode"]=="missing":
                return [1.0]
            fail = state["mode"]=="loss" and label=="b"
            if len(state["order"])<=24 and state["mode"]=="normal":
                return [999.0,999.0]
            return [10.0 if label=="a" else 11.0,"disconnect" if fail else 9.0]
        yield run

    for controller in (rel,legacy):
        monkeypatch.setattr(controller,"fixture",fixture)
        monkeypatch.setattr(controller,"engine",engine)
    return tmp_path,state


def test_paired_order_and_loss(simulation):
    root,state = simulation
    result = rel.compare(root,600)
    assert state["order"] == list("abba"*306)
    assert not result["passed"] and result["limit"]==.05
    assert result["targets"][0]["new"]["p95_ms"]==11.0
    assert not result["targets"][0]["passed"] and result["targets"][1]["passed"]
    assert state["closed"]==["logistics","sales"]
    state["mode"]="loss"
    result = rel.compare(root,600)
    assert result["targets"][1]["new"]["errors"]==600 and not result["passed"]
    state["mode"]="missing"
    with pytest.raises(ValueError):
        rel.compare(root,2)
    assert len(state["closed"])==6


def test_previous_ten_percent_limit(simulation):
    root,_ = simulation
    result = rel.compare(root,600,limit=.10)
    assert result["passed"] and result["targets"][0]["new"]["p95_ms"]==11.0


def test_reject_same_cluster(simulation,monkeypatch):
    root,state = simulation
    monkeypatch.setenv("LAB_B","a")
    with pytest.raises(ValueError,match="two clusters"):
        rel.compare(root)
    assert not state["order"] and len(state["closed"])==2


def test_previous_benchmark_cleanup(simulation,monkeypatch,capsys):
    import index_lab
    root,state = simulation
    monkeypatch.setattr(index_lab,"validate",Mock(return_value={}))
    monkeypatch.setattr(sys,"path",sys.path.copy())
    monkeypatch.setattr(sys,"argv",["release41",str(root)])
    legacy.main()
    assert len(json.loads(capsys.readouterr().out)["monitor"]["v4.1.9"][0]["samples"])==30
    state["mode"]="loss"
    with pytest.raises(SystemExit):
        legacy.main()
    state["leak"]=True
    with pytest.raises(AssertionError,match="Leaked session"):
        legacy.main()
    assert len(state["closed"])==6


def test_soak_no_workload(simulation,monkeypatch):
    _,state=simulation
    monkeypatch.setattr(rel,"DatabaseSettings",lambda _:None)
    monkeypatch.setattr(rel,"inspect_target",lambda *_:{"workload":[]})
    with pytest.raises(RuntimeError,match="capacity"):
        rel.soak("empty",.01)
    assert state["closed"]==["sales"]


def test_calibration_missing_statistics():
    from size_calibration import apply_size
    db = Mock()
    db.info.server_version=160000
    db.execute.return_value.fetchone.return_value=None
    item = dict(schema="s",table="t",columns=["a"],size_bytes=12000)
    apply_size(db,item,{"dense":.3})
    assert item["size_bytes"]==12000 and "raw_bytes" not in item
