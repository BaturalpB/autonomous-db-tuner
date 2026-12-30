"""Live PG16 approval, preflight, durable delivery and bounded compensation."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json
import os
import subprocess
import sys
from uuid import uuid4

import psycopg
import pytest

import executor46 as exe
from executor46 import act,call
from tools import lab46 as m
from tools.install46 import install


@pytest.fixture(scope="module")
def lab():
    if not os.getenv("V34_TEST_DSN"):
        pytest.skip("Disposable PostgreSQL required")
    with m.laboratory(os.environ["V34_TEST_DSN"]) as target:
        yield target


@pytest.fixture
def enabled(lab):
    m.enable(lab)
    return lab


def test_disabled_and_separate_roles(lab,monkeypatch):
    lab.db.execute("UPDATE tuner46.control SET enabled=false,stopped=true")
    monkeypatch.delenv("TUNER46_ENABLED",raising=False)
    with pytest.raises(ValueError,match="disabled"):
        exe.main(["apply","no"])
    with pytest.raises(psycopg.Error,match="permit"):
        act(lab.witness,"request",m.request(lab))
    for actor in [lab.witness,lab.worker,lab.reviewer]:
        for statement in ("CREATE INDEX forbidden ON sales.events(id)",
                          "UPDATE tuner46.control SET enabled=true",
                          "DELETE FROM tuner46.events"):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                actor.execute(statement)
    with pytest.raises(psycopg.Error,match="denied"):
        call(lab.worker,"approve","bad")
    with pytest.raises(psycopg.Error,match="denied"):
        call(lab.reviewer,"apply","bad")
    with pytest.raises(psycopg.Error,match="denied"):
        call(lab.worker,"DROP TABLE","bad")
    with lab.worker.transaction(),pytest.raises(ValueError,match="idle"):
        act(lab.worker,"inspect","any")


def test_reject_load_and_missing_data(enabled):
    sample = m.measure(enabled.db)
    for changes in (dict(errors=1),dict(waiting_locks=1),dict(free_bytes=1),
                    dict(measured_at=datetime.now(timezone.utc)-timedelta(seconds=61)),
                    dict(window=sample.window.model_copy(update={"committed":False}))):
        with pytest.raises(ValueError):
            exe.check_sample(sample.model_copy(update=changes),m.LIMITS)
    for changes in (dict(wal_bytes=999999999),dict(write_p95_ms=101.),dict(elapsed_s=500.),
                    dict(index_bytes=1),dict(counts=(1,29,30))):
        with pytest.raises(ValueError):
            exe.check_sample(sample.model_copy(update={"window":sample.window.model_copy(update=changes)}),m.LIMITS)
    assert not exe.observation({},None)["ok"]
    args = [enabled.spec,enabled.record,enabled.proof,sample,30,"x",enabled.coverage]
    with pytest.raises(ValueError,match="Unresolved"):
        exe.packet(*args[:-1],{})
    with pytest.raises(ValueError,match="request"):
        exe.packet(*args[:4],0,*args[5:])
    with pytest.raises(ValueError,match="clone"):
        exe.packet(*args[:2],dict(enabled.proof,actual_bytes=42),*args[3:])
    with pytest.raises(ValueError,match="clone"):
        exe.packet(dict(enabled.spec,target_id="other"),*args[1:])


def test_invalid_permit(enabled):
    l = enabled
    for candidate in (dict(l.spec["candidate"],columns=["id;"]),dict(l.spec["candidate"],method="gin"),
                      dict(l.spec["candidate"],columns=["id","id"])):
        with pytest.raises(ValueError):
            install(l.db,l.roles,candidate,"sales",str(uuid4()),m.LIMITS)
    with pytest.raises(ValueError,match="Unknown key"):
        install(l.db,l.roles,dict(l.spec["candidate"],columns=["absent"]),"sales",str(uuid4()),m.LIMITS)
    with pytest.raises(ValueError,match="Dedicated"):
        install(l.db,dict(l.roles,owner="postgres"),l.spec["candidate"],"sales",str(uuid4()),m.LIMITS)
    body = m.request(l)
    for changes in (dict(target_id="x"),dict(limits={}),dict(database_id="y"),
                    dict(candidate=dict(l.spec["candidate"],columns=["day"]))):
        with pytest.raises(psycopg.Error,match="permit"):
            act(l.witness,"request",dict(body,spec=dict(l.spec,**changes)))


def test_approval_binding_and_cancel(enabled):
    l = enabled
    body = m.request(l)
    job = act(l.witness,"request",body)
    key = job["id"]
    assert act(l.witness,"request",body)==job
    assert act(l.worker,"apply",key)["state"]=="pending"
    with pytest.raises(psycopg.Error,match="immutable"):
        call(l.witness,"request",key,dict(body,proof_id="altered"))
    with pytest.raises(psycopg.Error,match="denied"):
        call(l.reviewer,"approve",key,dict(confirm="wrong"))
    assert act(l.reviewer,"approve",key)["state"]=="approved"
    assert act(l.reviewer,"cancel",key)["state"]=="cancelled"
    assert act(l.worker,"apply",key)["state"]=="cancelled"
    with pytest.raises(ValueError,match="Unknown"):
        act(l.worker,"bad",key)
    with pytest.raises(psycopg.Error,match="unknown"):
        act(l.worker,"inspect","0"*64)
    with pytest.raises(psycopg.Error,match="denied"):
        call(l.witness,"apply",key)
    with pytest.raises(psycopg.Error,match="denied"):
        call(l.worker,"undo",key)


def test_stop_and_expiry(enabled):
    l = enabled
    key = m.ready(l)
    assert act(l.reviewer,"stop","")["state"]=="stopped"
    assert act(l.worker,"apply",key)["state"]=="denied"
    m.enable(l)
    assert act(l.worker,"apply",key)["state"]=="denied"
    key = m.ready(l)
    l.db.execute("UPDATE tuner46.jobs SET expires=clock_timestamp() WHERE id=%s",(key,))
    assert act(l.worker,"apply",key)["state"]=="denied"
    key = m.ready(l)
    l.db.execute("UPDATE tuner46.control SET generation=generation+1")
    assert act(l.worker,"apply",key)["state"]=="denied"


def test_schema_drift(enabled):
    l = enabled
    key = m.ready(l)
    l.db.execute("CREATE INDEX user_day ON sales.events(day)")
    try:
        assert act(l.worker,"apply",key)["state"]=="denied"
        assert l.db.execute("SELECT to_regclass('sales.user_day') IS NOT NULL").fetchone()[0]
    finally:
        l.db.execute("DROP INDEX sales.user_day")


def test_nowait_and_redelivery(enabled):
    l = enabled
    key = m.ready(l)
    with l.db.transaction():
        l.db.execute("LOCK TABLE sales.events IN ROW EXCLUSIVE MODE")
        assert act(l.worker,"apply",key)["state"]=="denied"
    assert act(l.worker,"apply",key)["state"]=="denied"
    assert l.db.execute("SELECT reason FROM tuner46.events WHERE job=%s AND state='denied'",(key,)).fetchone()==("55P03",)


def test_concurrent_target_jobs(enabled):
    l = enabled
    keys = [m.ready(l),m.ready(l)]
    def apply(key):
        with psycopg.connect(l.urls["worker"],autocommit=True) as db:
            return act(db,"apply",key)
    with ThreadPoolExecutor(4) as pool:
        jobs = list(pool.map(apply,keys*2))
    assert sorted(j["state"] for j in jobs)==["applied","applied","denied","denied"]
    job, = [j for j in jobs[:2] if j["state"]=="applied"]
    key = job["id"]
    assert l.db.execute("SELECT count(*) FROM tuner46.events WHERE job=%s AND state='applied'",(key,)).fetchone()==(1,)
    assert act(l.worker,"revert",key)["state"]=="applied"
    assert act(l.witness,"observe",key,None)["state"]=="review"
    assert m.reverse(l,key)["state"]=="reverted"


def test_separate_process_and_postcheck(enabled,monkeypatch,tmp_path):
    l = enabled
    def run(role,*args):
        e = {"TUNER46_DSN":l.urls[role],"TUNER46_ENABLED":"1"}
        for k,v in e.items():
            monkeypatch.setenv(k,v)
        return exe.main(args)
    before = m.measure(l.db)
    doc = dict(spec=l.spec,record=l.record,proof=l.proof,sample=before.model_dump(mode="json"),
               ttl=60,nonce=uuid4().hex,coverage=l.coverage)
    path = tmp_path/"input.json"
    path.write_text(json.dumps(doc))
    key = run("witness","request",str(path))["id"]
    assert run("reviewer","approve",key)["state"]=="approved"
    proc = subprocess.run([sys.executable,"-m","executor46","apply",key],capture_output=True,
                          env={**os.environ,"TUNER46_DSN":l.urls["worker"]},timeout=20,check=True)
    job = json.loads(proc.stdout)
    assert job["state"]=="applied" and job["catalog_match"]
    sample = m.measure(l.db,job)
    assert not exe.observation(dict(job,owned={"bytes":0}),sample)["ok"]
    path.write_text(sample.model_dump_json())
    assert run("witness","observe",key,str(path))["state"] in ("verified","review")
    assert run("reviewer","undo",key)["state"]=="undo_requested"
    assert run("worker","revert",key)["state"]=="reverted"


def test_disconnected_backend_and_compensation(enabled):
    for i in range(4):
        assert m.exercise(enabled,i)["fault"]


def test_mismatched_request_digest(monkeypatch):
    from unittest.mock import Mock
    db = Mock(autocommit=True)
    db.info.transaction_status = psycopg.pq.TransactionStatus.IDLE
    monkeypatch.setattr(exe,"call",lambda *args:dict(request={}))
    with pytest.raises(ValueError,match="digest"):
        act(db,"approve","0"*64)

def test_direct_witness_cannot_skip_telemetry(enabled):
    l = enabled
    body = m.request(l)
    for before in ({},dict(body["before"],errors=1),dict(body["before"],free_bytes=0)):
        with pytest.raises(psycopg.Error,match="permit"):
            act(l.witness,"request",dict(body,before=before))
    monitor, = l.db.execute("""SELECT r.rolname FROM pg_namespace n
        CROSS JOIN LATERAL aclexplode(n.nspacl) a JOIN pg_roles r ON r.oid=a.grantee
        WHERE n.nspname='sales' AND r.rolname LIKE 'reader_%' AND a.privilege_type='USAGE'
        AND pg_has_role(r.oid,'pg_read_all_stats','member')""").fetchone()
    from psycopg import sql
    with pytest.raises(psycopg.errors.InsufficientPrivilege),l.db.transaction(force_rollback=True):
        l.db.execute(sql.SQL("SET LOCAL SESSION AUTHORIZATION {}").format(sql.Identifier(monitor)))
        call(l.db,"apply","0"*64)
    with pytest.raises(psycopg.errors.InsufficientPrivilege),l.db.transaction(force_rollback=True):
        l.db.execute(sql.SQL("SET LOCAL SESSION AUTHORIZATION {}").format(sql.Identifier(monitor)))
        l.db.execute("CREATE INDEX forbidden ON sales.events(id)")


def test_missing_postcheck_and_emergency_stop(enabled):
    l = enabled
    key = m.ready(l)
    assert act(l.worker,"apply",key)["state"]=="applied"
    l.db.execute("UPDATE tuner46.jobs SET changed=clock_timestamp()-interval '61 seconds' WHERE id=%s",(key,))
    assert act(l.worker,"reconcile",key)["state"]=="review"
    assert act(l.reviewer,"undo",key)["state"]=="undo_requested"
    with l.db.transaction():
        l.db.execute("SELECT pg_advisory_xact_lock(46009,1)")
        assert act(l.reviewer,"stop","")["state"]=="stopped"
    with pytest.raises(psycopg.Error,match="stopped"):
        act(l.worker,"revert",key)
    m.enable(l)
    assert act(l.worker,"revert",key)["state"]=="reverted"
