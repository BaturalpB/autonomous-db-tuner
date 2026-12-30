"""Fault and command entry points identified by the v4.4.9 per-file audit."""
from contextlib import nullcontext
import json
import runpy
import sqlite3
import sys
from unittest.mock import MagicMock, Mock

import pytest

import analysis_service
import audit_benchmark
from bandit_agent import BanditAgent
import complex_workload
import config_eval
import config_tuner
import dba_assistant
import dba_report
from domain import AnalysisOptions
import history
import index_auditor
import mixed_bench
import ml_predictor
import monitor_history
import orchestrator
import safety
import services
import simulator
import write_overhead
import workloads.basic
import workloads.complex


def test_safety_rejects():
    for cols,kwargs in [([],{}),(["id"],dict(method="brin",include=["data"]))]:
        with pytest.raises(ValueError):
            safety.index_ddl("t",cols,**kwargs)
    with pytest.raises(ValueError):
        config_tuner.tune_config(None,16)
    with pytest.raises(ValueError):
        monitor_history.history(None,None,"demo",limit=101)
    with pytest.raises(ValueError,match="source"):
        orchestrator.validated_feedback(dict(event_id="1",context={},action="add_index",before_ms=1,after_ms=2))


def test_unsafe_verification(monkeypatch):
    monkeypatch.setattr(orchestrator,"runtime",lambda *a,**k: 1)
    monkeypatch.setattr(orchestrator,"measure",lambda *a,**k:dict(operations={"insert":dict(slowdown_pct=2)}))
    db = MagicMock()
    db.execute.return_value.fetchone.return_value = (11,)
    with pytest.raises(ValueError,match="exceeds"):
        orchestrator.verify_action(db,"add_index","select 1",None,Mock(),10)
    with pytest.raises(ValueError,match="differ"):
        orchestrator.verify_action(db,"rewrite_query","select 1",None,None,10)


def test_replay_and_plan_failures(monkeypatch):
    db = MagicMock()
    monkeypatch.setattr(orchestrator,"targets",lambda *_:("demo",[("Q","select 1",None)]))
    monkeypatch.setattr(orchestrator,"optimization_session",lambda db:nullcontext())
    monkeypatch.setattr(orchestrator,"replay_pending",Mock(side_effect=[
        orchestrator.InvalidPolicyEvents([1],2),OSError("disk")]))
    monkeypatch.setattr(orchestrator,"explain",Mock(side_effect=[ValueError("invalid"),{}]))
    monkeypatch.setattr(orchestrator,"plan_budget",Mock(side_effect=ValueError("no plan")))
    for expected in [2,0]:
        cycle = orchestrator.run_cycle(db,agent=Mock(),events=Mock())
        assert cycle["replayed_count"]==expected and cycle["failed_count"]==1
        assert cycle["status"]=="failed" and not cycle["policy_updated"]


def test_history_missing_and_legacy(tmp_path,monkeypatch):
    assert history.history(None,offset=2**63)==[]
    path = tmp_path/"empty.sqlite"
    monkeypatch.setattr(history,"SNAPSHOT_FILE",path)
    sqlite3.connect(path).close()
    assert history.load_snapshot()=={}
    db = MagicMock()
    db.execute.return_value.fetchone.return_value=(True,)
    history.record(db,"Q","cycle:",[None,None,None,1,2,-100],cycle={})
    assert any("DROP NOT NULL" in call.args[0] for call in db.execute.call_args_list)
    agent = BanditAgent(tmp_path/"agent.db")
    assert agent.warm_start([(1,"now","Q","cycle:test")],db_id="test",costs={})["count"]==0


def test_catalog_collision(monkeypatch):
    monkeypatch.setitem(workloads.complex.WORKLOAD,next(iter(workloads.basic.WORKLOAD)), "select 1")
    monkeypatch.delitem(sys.modules, "workloads.catalog", raising=False)
    with pytest.raises(ValueError,match="Duplicate"):
        runpy.run_module("workloads.catalog")


def test_index_specialization():
    db = Mock()
    db.execute.return_value = [
        ("s","t",name,scans,protected,keys,[1]*len(keys),[0]*len(keys),[0]*len(keys),comparable)
        for name,scans,protected,keys,comparable in [
            ("protected",0,True,[1],False),("expr",0,False,[2],False),
            ("used",3,False,[3],False),("long",2,False,[1,2],True),
            ("prefix",1,False,[1],True),("active",1,False,[5],True)]]
    flags = {x["index"]:x["reasons"] for x in index_auditor.audit_indexes(db)}
    assert flags=={"prefix":["redundant_prefix"],"expr":["unused"]}


def test_assistant_gaps(monkeypatch):
    assert dba_assistant.recommendation({"timeline":[]}) is None
    assert dba_assistant.recommendation({"timeline":[{"query":"missing"}]}) is None
    with pytest.raises(ValueError):
        dba_report.dba_report(None,days=0)
    assert dba_report.utc("2026-01-01").tzinfo
    report = dba_report.build_report(dict(timeline=[],observations={"test":dict(
        status="incomplete",rewrite={},cardinality=[])},generated_at="now",incidents=[]),
        dict(score=90,breakdown=[]))
    assert "incomplete" in dba_report.markdown(report)
    evidence = dict(health=dict(score=90,components={"locks":80}),report=report,feedback=dict(count=0),
                    bandit=None,incidents=[])
    monkeypatch.setattr(dba_assistant,"collect_evidence",lambda _:evidence)
    monkeypatch.setattr(dba_assistant,"gemini",lambda *_:"")
    monkeypatch.setenv("GEMINI_API_KEY","test")
    answer = dba_assistant.ask("health")
    assert answer["mode"]=="fallback" and "locks 80" in answer["answer"]


def test_demo_prediction(monkeypatch):
    predictor = Mock()
    monkeypatch.setattr(ml_predictor,"load_predictor",lambda:predictor)
    for service in (complex_workload,analysis_service):
        monkeypatch.setattr(service,"seed",Mock())
        monkeypatch.setattr(service,"ensure_history",Mock())
        monkeypatch.setattr(service,"evaluate",lambda db,work,verify,model,*args: (verify,model))
    monkeypatch.setattr(analysis_service,"run_workload",Mock())
    assert analysis_service.analyze(Mock(),AnalysisOptions(predict=True))==(False,predictor)
    assert complex_workload.run_complex(Mock(),predict=True)==(True,predictor)
    assert analysis_service.analyze(Mock(),AnalysisOptions())==(False,None)
    assert complex_workload.run_complex(Mock())==(True,None)
    monkeypatch.setattr(services,"read_session",lambda _:nullcontext())
    monkeypatch.setattr(services,"explain",lambda *_:{"Total Cost":1})
    monkeypatch.setattr(services,"history",lambda _ : [])
    agent = Mock()
    agent.warm_start.return_value=0
    result = services.recommendations(MagicMock(),query="select * from orders",agent=agent,warm_start=True)
    assert result["imported"]==0 and "custom" in result["recommendations"]
    cold = services.recommendations(MagicMock(),query="select * from orders",agent=agent)
    assert "imported" not in cold and "custom" in cold["recommendations"]
    agent.warm_start.assert_called_once()


def test_sample_guard(monkeypatch):
    db = MagicMock()
    monkeypatch.setattr(write_overhead,"optimization_session",lambda _:nullcontext())
    db.execute.return_value.fetchone.return_value=(100,)
    with pytest.raises(ValueError,match="1100"):
        write_overhead.measure(db,"products",())
    db.execute.return_value.fetchone.return_value=(None,)
    seed = Mock()
    monkeypatch.setattr(write_overhead,"seed",seed)
    monkeypatch.setattr(write_overhead,"WORKLOAD",{})
    assert write_overhead.write_overhead(db)==[]
    seed.assert_called_once_with(db)


def test_zero_hypothetical_size(monkeypatch):
    db = MagicMock()
    db.closed=False
    db.execute.return_value.fetchone.side_effect=[(1,),(0,)]
    monkeypatch.setattr(simulator,"explain",lambda *_:{"Total Cost":5})
    assert list(simulator.simulate_options(db,["select 1"],specs=[Mock()]))==[]
    db.closed=True
    monkeypatch.setattr(simulator,"optimization_session",lambda _:nullcontext())
    monkeypatch.setattr(simulator,"explain",Mock(side_effect=ValueError("lost")))
    with pytest.raises(ValueError,match="lost"):
        simulator.simulate_combined(db,["select 1"],[])


def test_benchmark_interfaces(tmp_path,monkeypatch):
    output = tmp_path/"audit.json"
    monkeypatch.setattr(audit_benchmark,"run",lambda *_:dict(medians={"p95":0}))
    monkeypatch.setattr(audit_benchmark,"evaluate_ml",lambda:{"mae":3})
    for flag in ([],["--ml"]):
        monkeypatch.setattr(sys,"argv",["audit","--output",str(output),*flag])
        audit_benchmark.main()
        assert ("ml" in json.loads(output.read_text()))==bool(flag)
    monkeypatch.setattr(config_eval,"optuna",None)
    with pytest.raises(RuntimeError,match="Optuna"):
        config_eval.run()
    monkeypatch.setattr(config_eval,"__file__",str(tmp_path/"config_eval.py"))
    monkeypatch.setattr(config_eval,"run",lambda:[dict(method="random",trials=1,search_ms=1,gain_ms=-2)])
    config_eval.main()
    assert json.loads((tmp_path/"config-v384.json").read_text())[0]["gain_ms"]==-2
    monkeypatch.setattr(mixed_bench,"__file__",str(tmp_path/"mixed_bench.py"))
    monkeypatch.setattr(mixed_bench,"run",lambda:[
        dict(profile=p,indexed=i,tps=1,index_bytes=0,read_ms={"p95":1},write_ms={"p95":2},all_ms={"p95":2})
        for p in mixed_bench.MIX for i in (False,True)])
    mixed_bench.main()
    assert len(json.loads((tmp_path/"mixed-v382.json").read_text()))==4
    worker = MagicMock()
    worker.execute.return_value.rowcount=0
    db = MagicMock()
    db.execute.return_value.fetchone.return_value=("0/0",)
    with pytest.raises(RuntimeError,match="write count"):
        mixed_bench.phase(db,[worker],"balanced",0,False)


def test_validation_cli(tmp_path,monkeypatch):
    # Verify the command writes recomputable scores to an isolated directory.
    # The PG integration test exercises the actual learner and all 80 timings.
    import dotenv
    import psycopg
    import external_validation as ev
    from types import SimpleNamespace
    monkeypatch.setattr(ml_predictor,"ROOT",tmp_path)
    model = tmp_path/"model"
    model.write_bytes(b"frozen")
    monkeypatch.setattr(ml_predictor,"MODEL",model)
    monkeypatch.setattr(ml_predictor,"read_model",lambda:([],SimpleNamespace(
        planner_model_=(["total_cost"],object()))))
    monkeypatch.setattr(ml_predictor,"load_predictor",lambda _:lambda p:3)
    monkeypatch.setattr(simulator,"explain",lambda *_:{"Total Cost":1})
    monkeypatch.setattr(simulator,"runtime",lambda *a,**kw:5)
    monkeypatch.setattr(dotenv,"dotenv_values",lambda _:{"POSTGRES_PASSWORD":"fixture"})
    monkeypatch.setattr(psycopg,"connect",MagicMock())
    psycopg.connect.return_value.__enter__.return_value.info.server_version=160000
    (tmp_path/"data").mkdir()
    (tmp_path/"data/query_metrics.csv").write_text("execution_time_ms\n1\n")
    runpy.run_path(ev.__file__,run_name="__main__")
    report = json.loads((tmp_path/"external-v383.json").read_text())
    assert report["scores"]["all"]["predicted_ms"]==ev.metrics(report["rows"],"predicted_ms")
    assert report["scores"]["all"]["predicted_ms"]["mae_ms"]==2


def test_review_width_limit():
    from live_advisor import advise
    q = "SELECT * FROM sales.x WHERE "+" OR ".join(f"c{i}=1" for i in range(9))
    out = advise({("sales","x"):dict(columns=[f"c{i}" for i in range(9)],indexes=[])},[],[(1,q,1,5)])
    assert "review_candidates" not in out and not out["suggestions"]


def test_closed_simulation(monkeypatch):
    db = MagicMock()
    db.closed=True
    monkeypatch.setattr(simulator,"explain",Mock(side_effect=[{"Total Cost":1},ValueError("lost")]))
    import psycopg
    monkeypatch.setattr(psycopg.sql.Composed,"as_string",lambda *_:"test")
    with pytest.raises(ValueError,match="lost"):
        simulator.simulate(db,"select 1","orders",("id",),False)
