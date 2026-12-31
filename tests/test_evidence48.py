"""Exercise real entry points, frozen data, and diagnostics on disposable fixtures."""
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import runpy
import sys
from unittest.mock import patch

import pytest

from tools import accuracy44,holdout44,lineage44,strategies419,search44,stress419
from tools.release41 import fixture


def cli(module,*args,exit_code=None):
    stream=io.StringIO()
    with patch.object(sys,"path",sys.path.copy()),patch.object(sys,"argv",[module,*args]),redirect_stdout(stream):
        try:
            runpy.run_path("tools/"+module+".py",run_name="__main__")
        except SystemExit as exc:
            assert exit_code is not None and exc.code==exit_code
        else:
            assert exit_code is None
    return stream.getvalue()


def test_frozen_inputs_and_failed_reports(monkeypatch):
    monkeypatch.setenv("LAB_A",os.environ["V34_TEST_DSN"])
    assert json.loads(cli("accuracy44",".","--final"))["passed"]
    assert json.loads(cli("lineage44"))["statements"]==252
    assert json.loads(cli("holdout44"))["templates"]==220
    assert cli("manifest44").strip().split()==["252",lineage44.FROZEN]
    assert json.loads(cli("labels41","."))["counts"]["total"]["count"]>0
    assert json.loads(cli("import_graph"))["cycles"]==[]
    assert json.loads(cli("audit47","evidence47"))["verified"]
    assert json.loads(cli("review419"))
    monkeypatch.delenv("TUNER48_ACCESS",raising=False)
    cli("report48","sales",exit_code="Operator report unavailable")
    cli("reliability42","unknown",exit_code="Use soak or compare BASELINE")
    cli("workload45","test",exit_code="Use development. Final collection requires tools.evaluate45.")
    for module,fn in [(lineage44,lineage44.validate),(holdout44,holdout44.verify),(accuracy44,accuracy44.evaluate)]:
        with patch.object(module,"fingerprint",return_value="drift"),pytest.raises(ValueError):
            fn(None)


def test_blind_solver_uses_same_reference(monkeypatch):
    original=search44.synthetic
    monkeypatch.setattr(search44,"synthetic",lambda n,seed:original(6,seed))
    report=strategies419.replay(".",[4819])["4819"]
    assert report["plans"]["before"]==report["plans"]["after"]
    assert len(report["plans"])==7
    altered=0
    def drift(n,seed):
        nonlocal altered
        altered+=1
        result=original(4,seed)
        result[0]["optimum"]+=altered
        return result
    monkeypatch.setattr(search44,"synthetic",drift)
    with pytest.raises(ValueError,match="Reference mismatch"):
        strategies419.replay(".",[4819])


def test_stress_worker_checks_real_fixtures(monkeypatch,capsys):
    monkeypatch.setattr(sys,"path",sys.path.copy())
    with fixture(os.environ["V34_TEST_DSN"],"sales") as (_,reader,db,_),patch.dict(
            os.environ,TUNER_TARGET_LAB=reader):
        with pytest.raises(ValueError,match="Fixture drift"):
            stress419.worker(".")
        db.execute(";".join(f"CREATE TABLE sales.tab{i}(id int)" for i in range(500)))
        for i in range(1,1002):
            fields=["id" if c=="1" else "customer" for c in format(i,"010b")]
            db.execute("SELECT "+",".join(fields)+" FROM sales.events LIMIT 0").fetchall()
        stress419.worker(".")
        result=json.loads(capsys.readouterr().out)
        assert result["status"]=="sampled" and result["sampled"]==1000 and result["active"]==0


def test_stress_driver_preserves_order(monkeypatch):
    # Isolate scheduler protocol, without treating these mock responses as timings.
    monkeypatch.setenv("LAB_A",os.environ["V34_TEST_DSN"])
    paths=[]
    def child(args,env):
        paths.append(args[-1])
        assert env["TUNER_TARGET_LAB"]
        return json.dumps(dict(analysis_ms=100 if args[-1]=="old" else 40,ms=50,
                        digest="same",status="sampled",sampled=1000,active=0)).encode()
    with patch.object(stress419.subprocess,"check_output",child):
        assert stress419.run("old")["passed"]
    assert paths==["old",".",".","old"]*4

def test_isolated_recovery_cli(tmp_path,monkeypatch):
    import history
    from psycopg.conninfo import make_conninfo
    dsn=os.environ["V34_TEST_DSN"]
    with fixture(dsn,"sales") as (_,_,db,_),fixture(dsn,"stage") as (_,_,stage,_):
        history.ensure_history(db)
        history.record(db,"legacy","legacy",(None,None,None,10,9,10))
        from bandit_agent import BanditAgent
        with BanditAgent(tmp_path/"agent.db").store() as store:
            assert store.execute("SELECT count(*) FROM policy_events").fetchone()==(0,)
        backup=tmp_path/"archive"
        monkeypatch.setenv("TUNER47_HISTORY_DSN",make_conninfo(dsn,dbname=db.info.dbname))
        assert "events" in cli("recover47","backup",str(backup),str(tmp_path/"agent.db"))
        monkeypatch.setenv("TUNER47_HISTORY_DSN",make_conninfo(dsn,dbname=stage.info.dbname))
        assert "events" in cli("recover47","restore",str(backup),str(tmp_path/"restored"))
        assert stage.execute("SELECT count(*) FROM tuning_history").fetchone()==(1,)


def test_compare_journals_and_role_isolation(tmp_path):
    from tools import journal48,physical47
    with pytest.raises(ValueError,match="Expected full"):
        physical47.run("dbname=none","bad",tmp_path)
    with patch("subprocess.check_output",return_value="127.0.0.1:1100"):
        with pytest.raises(ValueError,match="matching disposable"):
            physical47.run("host=127.0.0.1 port=1200","a"*64,tmp_path)
    result=journal48.exercise(".",os.environ["V34_TEST_DSN"],[12])
    assert len(result["locks"])==12 and len(result["checks"])==22
    assert all(not r["error"] for item in result["locks"] for r in item["results"])


def test_real_two_slow_databases():
    from tools.scale47 import worker
    from contextlib import ExitStack
    from threading import Barrier
    with ExitStack() as stack:
        readers=[]
        for i in range(4):
            _,reader,db,_=stack.enter_context(fixture(os.environ["V34_TEST_DSN"],"sales"))
            db.close()
            readers.append(reader)
        _,stats=worker(readers,Barrier(1))
        assert stats["0"]["rejected"]==stats["3"]["rejected"]==1
        assert stats["2"]["reports"]==11

def test_postgres_bench_contract(tmp_path,monkeypatch):
    from tools import bench48
    from tools.lab48 import desk,settings
    from tools.lab46 import request
    from executor46 import act
    with desk(os.environ["V34_TEST_DSN"],tmp_path) as lab:
        env=settings(lab)
        key=act(lab.witness,"request",request(lab))["id"]
        lab.scan()
        with patch.dict(os.environ,env),bench48.serve() as url:
            with pytest.raises(ValueError,match="Unexpected job"):
                bench48.run(url,env["TUNER48_KEY_ADMIN"],"wrong")
            result=bench48.run(url,env["TUNER48_KEY_ADMIN"],key)
            assert len(result["samples_ms"])==100 and result["errors"]==0
            assert result["p95_ms"]==sorted(result["samples_ms"])[94]
            assert result["passed"]==(result["p95_ms"]<=1000)


def test_two_process_budget_and_fairness():
    from tools.scale47 import run,worker
    from threading import Barrier
    dsn=os.environ["V34_TEST_DSN"]
    with fixture(dsn,"sales") as (_,reader,_,_):
        _,solo=worker([reader],Barrier(1))
        assert solo["0"]["rejected"]==1 and solo["0"]["reports"]==11
    report=run(dsn)
    assert report["remaining"]==0
    for n,processes in report["groups"].items():
        assert len(processes)==2
        for stats in processes:
            assert len(stats)==n
            assert sum(target["reports"] for target in stats.values())==10*n+(2 if n>1 else 1)
            assert sum(target["rejected"] for target in stats.values())==(2 if n>1 else 1)


def test_unavailable_stats_and_catalog_errors(monkeypatch):
    from tools import scope44
    from db_settings import DatabaseSettings
    dsn=os.environ["V34_TEST_DSN"]
    monkeypatch.setenv("LAB_A",dsn)
    with patch("monitor.sample",return_value=("missing",[],{})),pytest.raises(ValueError,match="Missing statistics"):
        cli("paging44",".")
    with patch("tools.scope44.sample",return_value=("missing",[],{})),pytest.raises(ValueError,match="Require statement"):
        scope44.run(dsn)
    with fixture(dsn,"sales") as (_,reader,db,_),patch.object(scope44,"inventory",side_effect=ValueError("catalog failed")):
        with pytest.raises(ValueError,match="catalog failed"):
            scope44.probe(db,DatabaseSettings(reader),steps=(1,),repeats=1)
    with patch("monitor.inventory",side_effect=ValueError("catalog failed")),pytest.raises(ValueError,match="catalog failed"):
        # Skip query generation in this test of catalog error handling.
        with patch("monitor.sample",return_value=("available",[],{"eligible":1001,"excluded_by_limit":0})):
            cli("paging44")


def test_cli_rejects_misconfigured_measurement(tmp_path,monkeypatch):
    from uuid import uuid4
    monkeypatch.setenv("LAB_A",os.environ["V34_TEST_DSN"])
    monkeypatch.delenv("TUNER_RETENTION_DSN",raising=False)
    cli("retention43","sales",str(uuid4()),exit_code=2)
    with pytest.raises(ValueError,match="separate baseline"):
        cli("reliability42","compare",".")
    with pytest.raises(ValueError,match="extracted"):
        cli("release41",".")
    monkeypatch.setenv("LAB_B",os.environ["V34_TEST_DSN"])
    (tmp_path/"monitor.py").write_text("")
    with pytest.raises(ValueError,match="independent"):
        cli("release41",str(tmp_path))
    monkeypatch.setenv("TEST_READER_0",os.environ["V34_TEST_DSN"])
    monkeypatch.setenv("TEST_READER_1",os.environ["V34_TEST_DSN"])
    with patch("monitor.inspect_target",return_value={"statistics":"available","workload":[]}),patch.object(
            sys,"stdin",io.StringIO("next\n")):
        assert json.loads(cli("release41","worker","."))==["ValueError","ValueError"]


def test_observer_loop_propagates_only_unfinished_targets(monkeypatch):
    from tools import watch47
    from threading import Event
    stop=Event()
    restarts=[]
    def cycle(targets,dest,restart):
        restarts.append(restart)
        return [{"target":"a","added":1,"alarm":None},{"target":"b","alarm":"offline"}]
    def tick(wait):
        assert wait==5
        if len(restarts)==2:
            stop.set()
    monkeypatch.setenv("TUNER47_AUDIT","unused")
    with patch.object(sys,"argv",["watch47"]),patch("signal.signal"),patch.object(
            stop,"wait",tick),patch.object(watch47,"Event",return_value=stop),patch.object(
            watch47,"cycle",cycle),patch.object(watch47,"config",return_value=["a","b"]):
        watch47.main()
    assert restarts==[{"a","b"},{"b"}]
    with patch("signal.signal"),patch("watchdog47.config",side_effect=ValueError("bad configuration")):
        cli("watch47",exit_code="Observer configuration or runtime failure")


def test_observer_experiment_rejects_missing_duplicate_and_failed_journal(tmp_path):
    from tools import journal48
    from unittest.mock import Mock
    from sqlite3 import OperationalError
    arm=Mock()
    arm.mirror.return_value=1
    with pytest.raises(ValueError,match="Incomplete"):
        journal48.contention({"dev":arm},2,tmp_path)
    with pytest.raises(ValueError,match="Repeated"):
        journal48.contention({"dev":arm},1,tmp_path)
    arm.mirror.side_effect=[1]*8+[OperationalError("busy")]*26
    data=journal48.contention({"dev":arm},1,tmp_path)
    assert all(r["error"]=="OperationalError" for item in data for r in item["results"])
    arm.check.return_value={"events":42}
    with pytest.raises(ValueError,match="Unexpected observation"):
        journal48.scans({"dev":arm},1,tmp_path,os.environ["V34_TEST_DSN"])


def test_reinstall_rejects_privileged_marker_and_resets_guard(monkeypatch):
    from tools.observer47 import observer
    from tools.install48 import install
    from psycopg.conninfo import make_conninfo
    dsn=os.environ["V34_TEST_DSN"]
    with observer(dsn) as lab:
        db=lab.db
        before=db.execute("SELECT generation,watcher FROM tuner46.control").fetchone()
        with pytest.raises(ValueError,match="Dedicated measurement"):
            install(db,before[1])
        assert db.execute("SELECT generation,watcher FROM tuner46.control").fetchone()==before
        assert db.execute("SELECT to_regclass('tuner46.guard48')").fetchone()==(None,)
        with db.transaction(force_rollback=True):
            db.execute("UPDATE tuner46.control SET watcher=NULL")
            with pytest.raises(ValueError,match="watchdog"):
                install(db)
        monkeypatch.delenv("TUNER48_MARKER_ROLE",raising=False)
        monkeypatch.setenv("TUNER46_DBA_DSN",make_conninfo(dsn,dbname=db.info.dbname))
        cli("install48")
        cli("install48")
        assert db.execute("SELECT marker,ready FROM tuner46.guard48").fetchall()==[(None,False)]
        assert db.execute("SELECT generation,enabled,stopped FROM tuner46.control").fetchone()==(before[0]+2,False,True)


def test_two_cluster_gap_cli(monkeypatch):
    a=os.environ["V34_TEST_DSN"]
    monkeypatch.setenv("LAB_A",a)
    if os.environ.get("LAB_B") and os.environ["LAB_B"]!=a:
        report=json.loads(cli("gaps47"))
        assert report["separate_servers"] and report["simulated_8h_gap"]=="observation_gap"
        assert report["restart"]=="observation_gap" and report["new_lineage"]=="no_history"
    with pytest.raises(ValueError,match="Independent baseline"):
        cli("soak47",".","unused")
    with pytest.raises(FileNotFoundError):
        cli("journal48","missing-baseline")


def test_recovery_enforces_support_matrix(monkeypatch):
    from types import SimpleNamespace
    from contextlib import nullcontext
    from tools import workload45
    monkeypatch.setenv("LAB_A",os.environ["V34_TEST_DSN"])
    with patch.object(workload45,"fixture",return_value=nullcontext((
            None,None,SimpleNamespace(info=SimpleNamespace(server_version=150000)),None))):
        with pytest.raises(ValueError,match="PG16"):
            workload45.run(["train"])
    with patch.object(workload45,"WINDOWS",{"train":[0]}),patch.object(workload45,"collect",
            side_effect=lambda _,s,w,p:[(s,w,p)]):
        assert workload45.run(["train"])["train"]==[("train",0,p) for p in range(4)]
    with fixture(os.environ["V34_TEST_DSN"],"sales") as (_,_,db,_):
        with patch.object(workload45,"trial") as trial,patch.object(workload45,"observe"):
            rows=workload45.collect(db,"train",0,1)
            assert rows and [c.args[2] for c in trial.call_args_list]==list(reversed(workload45.subsets("abc")))
            assert db.execute("SELECT to_regnamespace(%s)",(rows[0]["schema"],)).fetchone()==(None,)


def test_short_telemetry_is_never_long_run(monkeypatch):
    from tools import soak47
    result=soak47.summarize([],0,[0]*4,0)
    assert result["trends"]=={} and not result["passed"]
    with patch("monitor.inspect_target",side_effect=RuntimeError("missing catalog")),patch.object(
            sys,"stdin",io.StringIO("next\n")):
        for i in range(2):
            monkeypatch.setenv(f"TEST_READER_{i}",os.environ["V34_TEST_DSN"])
        assert json.loads(cli("release41","worker","."))==["RuntimeError","RuntimeError"]
