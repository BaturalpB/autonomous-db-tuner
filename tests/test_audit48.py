"""Synthetic tests only. Release evidence comes from timed raw files."""
from datetime import datetime,timedelta,timezone
from pathlib import Path
from copy import deepcopy
import json
import os
from unittest.mock import patch
import pytest
from tools import audit48,soak47


def synthetic():
    begin=datetime(2026,1,1,tzinfo=timezone.utc)
    data=[]
    for i in range(3):
        end=300*(i+1)
        resources=[dict(seconds=i*300+n,rss=1,handles=10,threads=1,connections=3,active=0,
                     locks=0,idle=2,queued=0,rejected=0,timeouts=0) for n in range(0,300,10)]
        data.append(dict(window=i+1,ticks=[[j,j] for j in range(i*300,end)],resources=resources,
            candidate=[10.]*600,control=[10.]*600,elapsed=end,max_gap_s=1,
            utc=(begin+timedelta(seconds=end)).isoformat(),
            fault=dict(kind=soak47.FAULTS[i],outcome=("AdminShutdown","idle_replaced","OperationalError")[i],recovery_ms=100.)))
    setup=dict(duration=900,windows=3,pace=1,control="0b9f16b",started=begin.isoformat())
    summary=dict(elapsed_s=900,started=setup["started"],finished=data[-1]["utc"],max_gap_s=1,
                 normal_pairs=900,final=[0]*4)
    rebuilt=soak47.summarize(data,900,[0]*4,1)
    rebuilt["legacy_8h_gate"]=rebuilt.pop("passed")
    summary.update(rebuilt)
    panel=[dict(id=i,t=10*i,events=10000+i,state="ok",alarm=None,scan=50,get=100,
                handles=30,rss=100,threads=8,post=None if i%25 else 110) for i in range(90)]
    return setup,data,summary,panel


def test_gate_rebuild_and_reject(tmp_path):
    setup,rows,summary,panel=synthetic()
    for name,item in (("start",setup),("summary",summary)):
        (tmp_path/(name+".json")).write_text(json.dumps(item))
    for name,items in (("samples",rows),("panel",panel),("active",[dict(t=s["t"],active=2,admitted=2) for s in panel])):
        (tmp_path/(name+".jsonl")).write_text("".join(json.dumps(r)+"\n" for r in items))
    assert audit48.verify(tmp_path,900)["windows"]==3
    with pytest.raises(ValueError):
        audit48.verify(tmp_path,86400)
    (tmp_path/"summary.json").write_text(json.dumps(dict(summary,p95_change_pct=-99)))
    with pytest.raises(ValueError,match="Summary mismatch"):
        audit48.verify(tmp_path,900)
    (tmp_path/"summary.json").write_text(json.dumps(summary))
    (tmp_path/"active.jsonl").write_text("")
    with pytest.raises(ValueError):
        audit48.verify(tmp_path,900)
    for obj,key,bad in [
        (rows[1],"resources",rows[1]["resources"][:1]),(rows[0],"resources",[]),
        (rows[0],"ticks",rows[0]["ticks"][:-1]),(rows[1]["ticks"][0],0,12),
        (rows[2],"window",2),(rows[1],"elapsed",700),(rows[2]["fault"],"kind","idle"),
        (rows[0]["fault"],"recovery_ms",float("nan")),(rows[2],"candidate",[12.]*600),
        (rows[0],"control",["err"]*3+[10.]*597),(rows[0]["resources"][0],"seconds",-1),
        (rows[0]["resources"][2],"rss",-1),(rows[1]["resources"][0],"connections",9),
        (rows[2],"resources",[dict(s,handles=100) for s in rows[2]["resources"]]),
        (panel[0],"handles",-1),(rows[0]["fault"],"outcome","not observed"),
        (rows[1]["ticks"][12],1,311.5),(panel[1],"id",33),(panel[2],"t",9),(panel[1],"events",999),
        (panel[1],"alarm","stopped"),(panel[0],"post",None),(panel[0],"post",1200),
        (summary,"final",[0,0,0,1]),(summary,"elapsed_s",899),(summary,"normal_pairs",899)]:
        old=obj[key]
        obj[key]=bad
        with pytest.raises(ValueError):
            audit48.evaluate(setup,rows,summary,panel,900)
        obj[key]=old
    panel[0]["get"]=float("nan")
    with pytest.raises(ValueError):
        audit48.evaluate(setup,rows,summary,panel,900)


def test_regrade_actual_eight_hours():
    folder=Path("evidence47")
    data=[json.loads(line) for line in (folder/"samples.jsonl").read_bytes().splitlines()]
    orig=json.loads((folder/"summary.json").read_bytes())
    def passed(items):
        return soak47.summarize(items,orig["elapsed_s"],orig["final"],orig["max_gap_s"])["passed"]
    assert passed(data)
    corrupt=deepcopy(data)
    corrupt[30]["resources"]=corrupt[30]["resources"][:1]
    assert not passed(corrupt)
    data[30].update(control=[1.,1.],candidate=[1.,1.])
    assert not passed(data)


def test_driver_requires_two_clusters(tmp_path,monkeypatch):
    import shutil
    root=Path.cwd()
    with pytest.raises(ValueError,match="Independent baseline"):
        soak47.run(root,tmp_path/"same")
    other=tmp_path/"other"
    other.mkdir()
    for f in ("monitor.py","monitor_pool.py","db_settings.py"):
        shutil.copy(root/f,other)
    a=os.environ["V34_TEST_DSN"]
    monkeypatch.setenv("LAB_A",a)
    with patch.dict(os.environ,LAB_B=a),pytest.raises(ValueError,match="Independent servers"):
        soak47.run(other,tmp_path/"single",1,1)
    if os.getenv("LAB_B") and os.environ["LAB_B"]!=a:
        # Explicit short integration, never accepted as a timed run.
        for f in root.glob("*.py"):
            shutil.copy(f,other)
        class Probe:
            def start(self,t):
                self.times=[]
            def sample(self,pool,gate,start):
                self.times.append(start)
            def finish(self):
                assert self.times
        result=soak47.run(other,tmp_path/"short",3,3,observer=Probe())
        assert not result["legacy_8h_gate"] and not any(result["final"])
        assert len(result["faults"])==3 and result["normal_pairs"]>=3
        with patch.object(soak47,"inspect_target",return_value={"statistics":"unavailable"}):
            failed=soak47.run(other,tmp_path/"invalid",1,1)
        assert failed["candidate"]["errors"]==failed["candidate"]["total"]>0
        assert not failed["passed"] and not any(failed["final"])

def test_panel_records_real_response(tmp_path,monkeypatch):
    from tools import rehearse48
    import time
    monkeypatch.setenv("LAB_C",os.environ["V34_TEST_DSN"])
    monkeypatch.setattr("builtins.input",lambda:str(time.perf_counter()-11))
    def write(stream,row):
        soak47.write(stream,row)
        if row["id"]==1:
            (tmp_path/"stop").touch()
    monkeypatch.setattr(rehearse48,"write",write)
    rehearse48.panel(tmp_path)
    first,second=[json.loads(row) for row in (tmp_path/"panel.jsonl").read_text().splitlines()]
    assert first["post"]>0 and second["post"] is None and second["events"]>first["events"]


def test_release_targets_are_independent():
    from tools.gate419 import release48,CRITICAL
    graph=dict(imports=dict.fromkeys(CRITICAL),cycles=[])
    s=dict(covered_lines=100,num_statements=100,covered_branches=100,num_branches=100)
    report=dict(totals=s,files={k+".py":dict(summary=s.copy()) for k in CRITICAL})
    assert "auditor.covered_branches" in release48(report,graph)["failed"]
    report["files"]["tools/audit48.py"]=dict(summary=s.copy())
    assert not release48(report,graph)["failed"]
    report["files"]["tools/audit48.py"]["summary"]["covered_branches"]=91
    assert release48(report,graph)["failed"]==["auditor.covered_branches"]


def test_observer_exit_and_incomplete_evidence(tmp_path,monkeypatch):
    from tools import rehearse48
    from time import perf_counter,sleep
    from types import SimpleNamespace
    # Real subprocess and HTTP. Break the parent report before final verification.
    monkeypatch.setenv("LAB_C",os.environ["V34_TEST_DSN"])
    def interrupted(base,folder,seconds,windows,*,control_id,observer):
        assert seconds==900 and windows==3
        start=perf_counter()
        observer.start(start)
        observer.sample(SimpleNamespace(active=2),SimpleNamespace(snapshot=lambda _:{"active":2}),start)
        while perf_counter()-start<20:
            data=folder.parent/"panel.jsonl"
            if data.exists() and data.stat().st_size:
                break
            sleep(.05)
        else:
            pytest.fail("missing first observation")
        folder.mkdir()
        observer.finish()
    monkeypatch.setattr(rehearse48,"run",interrupted)
    dest=tmp_path/"interrupted"
    with pytest.raises(FileNotFoundError,match="start.json"):
        rehearse48.launch(tmp_path,dest,900)
    assert (dest/"stop").exists() and not (dest/"verified.json").exists()
    assert json.loads((dest/"raw"/"active.jsonl").read_text())["admitted"]==2
    assert json.loads((dest/"raw"/"panel.jsonl").read_text())["post"]>0
    with pytest.raises(FileExistsError):
        rehearse48.launch(tmp_path,dest,900)
