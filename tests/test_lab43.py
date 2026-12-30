from copy import deepcopy
import json
import os
from uuid import uuid4

import psycopg
import pytest
from psycopg.conninfo import make_conninfo

import approval_lab as lab
from shadow_record import records, schema_id, digest
from tools import endurance43, proof43, retention43


@pytest.fixture
def dsn():
    if not os.getenv("V34_TEST_DSN"):
        pytest.skip("Require disposable PG16")
    return os.environ["V34_TEST_DSN"]


@pytest.fixture
def example(dsn):
    with proof43.scenario(dsn) as values:
        yield values


def test_concurrent_claims(dsn):
    result = proof43.run(dsn)
    assert result["passed"]
    assert result["forecast"]["calibration_id"]==result["calibration"]["evidence_id"]
    assert result["forecast"]["expected_gain_pct"]==result["calibration"]["measured_read_gain_pct"]
    assert result["forecast"]["record_id"]==result["proof"]["record_id"]


def test_expiry_and_mismatch(example):
    record,proof,source,db,operator,*_ = example
    assert record["candidate"]["columns"]==["id"] and record["database_id"]==lab.target(source)
    with pytest.raises(ValueError,match="copy"):
        lab.measure(source,record,[],500)
    with pytest.raises(ValueError,match="candidate"):
        lab.measure(db,record,[dict(sql="SELECT * FROM sales.events WHERE day=3")],5*1024**2)
    with pytest.raises(ValueError):
        lab.propose(source,record,proof)
    with pytest.raises(ValueError):
        lab.propose(db,record,proof,0)
    for k in ["candidate","target_id","start","policy"]:
        bad = deepcopy(record)
        if k=="candidate":
            bad[k]["columns"]=["state"]
        else:
            bad[k]="wrong"
        with pytest.raises(ValueError):
            lab.propose(db,bad,proof)
    with pytest.raises(ValueError):
        lab.propose(db,record,dict(proof,capacity=5))
    for key,value in [("record_id","wrong"),("capacity",1),("lab","wrong")]:
        new = {k:v for k,v in proof.items() if k!="evidence_id"}
        new[key]=value
        with pytest.raises(ValueError):
            lab.check_match(db,record,dict(new,evidence_id=digest(new)))
    # A recomputed digest alone is not an owner-installed permit.
    modified = {k:v for k,v in proof.items() if k!="evidence_id"}
    modified["capacity"]+=1
    with pytest.raises(ValueError,match="Unapproved"):
        lab.propose(db,record,dict(modified,evidence_id=digest(modified)))
    proposal = lab.propose(db,record,proof)
    with pytest.raises(ValueError):
        lab.propose(db,record,proof)
    with pytest.raises(ValueError):
        lab.rehearse(db,proposal)
    with pytest.raises(ValueError):
        lab.approve(db,proposal)
    with operator.transaction(),pytest.raises(ValueError):
        lab.approve(operator,proposal)
    with db.transaction(),pytest.raises(ValueError):
        lab.target(db)
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        operator.execute("CREATE INDEX unauthorized ON sales.events(id)")
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        operator.execute("UPDATE tuner_guard.rehearsals SET state='claimed'")
    lab.approve(operator,proposal)
    with pytest.raises(ValueError):
        lab.approve(operator,proposal)
    db.execute("UPDATE tuner_guard.rehearsals SET expires=clock_timestamp()-interval '1 second'")
    with pytest.raises(ValueError):
        lab.rehearse(db,proposal)
    db.execute("UPDATE tuner_guard.rehearsals SET approved=false")
    with pytest.raises(ValueError):
        lab.approve(operator,proposal)


@pytest.mark.parametrize("failure",["schema","permit","capacity","disconnect","extra_definition"])
def test_interrupted_ddl(example,dsn,monkeypatch,failure):
    record,proof,source,db,operator,*_ = example
    proposal = lab.propose(db,record,proof)
    lab.approve(operator,proposal)
    if failure=="schema":
        db.execute("ALTER TABLE sales.events ADD COLUMN extra int")
    elif failure=="permit":
        db.execute("UPDATE tuner_guard.permit SET candidate='other'")
    elif failure=="extra_definition":
        db.execute("""UPDATE tuner_guard.rehearsals SET item=item || '{"include":["payload"]}'::jsonb""")
    elif failure=="capacity":
        db.execute("UPDATE tuner_guard.rehearsals SET capacity=1")
    else:
        original = lab.verify
        def cut(conn,name,capacity):
            assert original(conn,name,capacity)>0
            assert db.execute("SELECT pg_terminate_backend(%s,5000)",(conn.info.backend_pid,)).fetchone()[0]
            conn.execute("SELECT 1")
        monkeypatch.setattr(lab,"verify",cut)
    with psycopg.connect(dsn,dbname=db.info.dbname,autocommit=True) as fresh:
        with pytest.raises(psycopg.OperationalError if failure=="disconnect" else ValueError):
            lab.rehearse(fresh,proposal)
    assert db.execute("SELECT state FROM tuner_guard.rehearsals").fetchone()[0] in ("claimed","needs_review")
    assert db.execute("SELECT count(*) FROM pg_indexes WHERE schemaname='sales'").fetchone()==(0,)
    with pytest.raises(ValueError,match="denied"):
        lab.rehearse(db,proposal)


def test_retention(example,dsn,monkeypatch,capsys):
    _,_,_,_,_,meta,*_ = example
    instance, = meta.execute("SELECT id FROM tuner_meta.instances").fetchone()
    meta.execute("UPDATE tuner_meta.runs SET captured_at=now()-interval '31 days'")
    meta.execute("""INSERT INTO tuner_meta.instances(profile,cluster_id,database_oid,lineage)
        SELECT 'other',cluster_id,database_oid,lineage FROM tuner_meta.instances""")
    meta.execute("""INSERT INTO tuner_meta.runs SELECT i.id,r.run_id,r.captured_at,r.summary,r.snapshot
        FROM tuner_meta.instances i CROSS JOIN tuner_meta.runs r WHERE i.profile='other'""")
    for v in (0,False,3651):
        with pytest.raises(ValueError):
            retention43.expire(meta,"sales",instance,v)
    with pytest.raises(ValueError):
        retention43.expire(meta,"other",instance)
    stats = retention43.expire(meta,"sales",instance)
    assert stats["selected"]==2 and stats["removed"]==0
    monkeypatch.setenv("TUNER_RETENTION_DSN",make_conninfo(dsn,dbname=meta.info.dbname))
    retention43.main(["sales",str(instance),"--apply"])
    assert json.loads(capsys.readouterr().out)["removed"]==2
    assert meta.execute("SELECT DISTINCT instance_id FROM tuner_meta.runs").fetchone()[0]!=instance
    assert retention43.expire(meta,"sales",instance,apply=True)["removed"]==0
    with pytest.raises(SystemExit):
        retention43.main(["sales",str(uuid4())])


def test_shadow_suppression():
    t = dict(schema="s",table="t",columns=["x"],primary_key=[],types=["int"],indexes=[])
    assert schema_id([t],[])==schema_id([dict(t,estimated_rows=1)],[])
    assert schema_id([t],[])!=schema_id([dict(t,columns=["y"])],[])
    snap = dict(target_id="a",schema_id="s",model="m",policy="p",database_id="d",
                candidates=[dict(queryids=["1"])])
    period = dict(status="complete",queries=[dict(queryid="1",status="idle")])
    for prev in [None,snap,dict(snap,schema_id="changed")]:
        assert records(period,prev,snap)==[]
    assert records(dict(period,status="partial"),snap,snap)==[]


def test_endurance_probe(dsn):
    result = endurance43.run(dsn,seconds=1,windows=3,pause=.05)
    assert not result["passed"]
    assert result["all_final"]==result["all_initial"]==(0,0)
    assert [r["event"]["kind"] for r in result["windows"]]==["active","idle","metadata"]
    assert all(not r["errors"] and r["idle"]==4 and r["active"]==0 for r in result["windows"])



def test_scope_baseline(dsn):
    from tools.scope44 import run
    result = run(dsn)
    assert result["baseline_reproduced"]
    assert result["catalog"][-1]["results"]==["limit"]*5
    assert result["queries"][-1]["excluded"]==1


def test_controller_errors(monkeypatch):
    from unittest.mock import MagicMock
    ctrl = endurance43
    admin,pool = MagicMock(),MagicMock()
    admin.execute.return_value.fetchone.return_value=(False,)
    with pytest.raises(RuntimeError,match="not observed"):
        ctrl.fault("idle",pool,None,admin,"meta")
    admin.execute.return_value.fetchone.return_value=(True,)
    with pytest.raises(RuntimeError,match="recover"):
        ctrl.fault("idle",pool,None,admin,"meta")
    admin.execute.return_value.fetchone.return_value=None
    monkeypatch.setattr(ctrl,"sleep",lambda _:None)
    with pytest.raises(RuntimeError,match="not observed"):
        ctrl.fault("active",pool,None,admin,"meta")
    monkeypatch.setattr(ctrl,"capture",MagicMock(side_effect=psycopg.OperationalError()))
    monkeypatch.setattr(ctrl,"inspect_target",lambda *args:dict(workload=[]))
    with pytest.raises(RuntimeError,match="Read path"):
        ctrl.fault("metadata",pool,None,admin,"meta")
    monkeypatch.setattr(ctrl,"capture",lambda *args:dict(run_id=1))
    monkeypatch.setattr(ctrl,"history",lambda *args:[dict(run_id=2)])
    with pytest.raises(RuntimeError,match="Metadata recovery"):
        ctrl.fault("metadata",pool,None,admin,"meta")


def test_endurance_records_bad_reads(dsn,monkeypatch):
    from unittest.mock import Mock
    monkeypatch.setattr(endurance43,"inspect_target",Mock(side_effect=[
        dict(workload=[]),RuntimeError("canary"),dict(workload=[1]),dict(workload=[1])]))
    monkeypatch.setattr(endurance43,"fault",lambda *args:dict(kind="test"))
    outcome = endurance43.run(dsn,seconds=0,windows=1)
    assert not outcome["passed"]
    assert sorted(outcome["windows"][0]["errors"])==["RuntimeError","missing_workload"]
    assert "canary" not in json.dumps(outcome)
