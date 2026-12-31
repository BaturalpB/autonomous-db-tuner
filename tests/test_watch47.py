import json
import os
import sqlite3

import psycopg
from psycopg import sql
import pytest

from executor46 import act,call
from tools import lab46 as m
from tools.install47 import install
from tools.observer47 import observer
import watchdog47 as w


def test_settings_and_mirror(tmp_path):
    key = "f"*64
    name = "TUNER47_DSN_MAIN"
    env = {name:"secret","TUNER47_WATCH":json.dumps({key:name})}
    assert w.config(env)=={key:"secret"}
    for invalid in ("{}",'{"x":"private"}',json.dumps({key:"PGPASSWORD"}),
                    '{"%s":"%s","%s":"%s"}'%(key,name,key,name)):
        with pytest.raises(ValueError):
            w.config(dict(env,TUNER47_WATCH=invalid))
    path = tmp_path/"audit"
    assert w.mirror(path,key,[(1,key,"pending",10)])==1
    with pytest.raises(ValueError,match="Diverged"):
        w.mirror(path,key,[])
    with pytest.raises(ValueError,match="Invalid"):
        w.mirror(path,key,[(1,key,"pending",10),(2,key,"sql",30)])


@pytest.fixture
def lab(tmp_path):
    with observer(os.environ["V34_TEST_DSN"]) as l:
        l.audit = tmp_path/"audit"
        l.scan = lambda startup=False:w.check(l.ident,l.url,l.audit,startup)
        assert l.scan(True)["alarm"]=="stopped"
        m.enable(l)
        assert l.scan()["alarm"] is None
        yield l


def test_restart_separation_and_mirror(lab):
    l = lab
    for role in ("invalid!",l.roles["worker"]):
        with pytest.raises(ValueError):
            install(l.db,role)
    with psycopg.connect(l.url,autocommit=True) as watch:
        for q in ("DELETE FROM tuner46.audit47","SELECT * FROM tuner46.jobs",
                  "SELECT tuner46.operation('','stop','{}')","CREATE INDEX x ON sales.events(id)"):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                watch.execute(q)
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        l.worker.execute("SELECT tuner46.sweep('x',true)")
    key = m.ready(l)
    result = l.scan(True)
    assert result["alarm"]=="gap" and result["changed"]==1
    assert act(l.worker,"apply",key)["state"]=="denied"
    assert l.scan()["added"]==0
    key = m.ready(l)
    assert act(l.worker,"apply",key)["state"]=="applied"
    l.db.execute("UPDATE tuner46.jobs SET changed=now()-interval '61 seconds' WHERE state='applied'")
    assert l.scan()["alarm"]=="review"
    assert act(l.worker,"inspect",key)["state"]=="review"
    assert m.reverse(l,key)["state"]=="reverted"
    act(l.reviewer,"stop","")
    assert l.scan()["events"]==10
    with sqlite3.connect(l.audit) as db:
        states = [state for state, in db.execute("SELECT state FROM audit ORDER BY seq")]
        assert states==["pending","approved","denied","pending","approved","applied",
                        "review","undo_requested","reverted","stopped"]
        db.execute("UPDATE audit SET state='conflict' WHERE seq=1")
    m.enable(l)
    assert l.scan()["alarm"]=="audit_unavailable"
    assert l.db.execute("SELECT stopped AND NOT enabled FROM tuner46.control").fetchone()==(True,)


def test_outage_roles_and_lineage(lab):
    l = lab
    key = m.ready(l)
    l.db.execute("UPDATE tuner46.control SET heartbeat=now()-interval '40 seconds'")
    assert call(l.worker,"apply",key)["state"]=="denied"
    assert l.scan()["gap"]
    key = m.ready(l)
    role = sql.Identifier(l.roles["reviewer"])
    l.db.execute(sql.SQL("REVOKE EXECUTE ON FUNCTION tuner46.operation(text,text,jsonb) FROM {}").format(role))
    assert l.scan()["alarm"]=="quarantine"
    assert call(l.worker,"apply",key)["state"]=="denied"
    l.db.execute(sql.SQL("GRANT EXECUTE ON FUNCTION tuner46.operation(text,text,jsonb) TO {}").format(role))
    assert l.scan()["alarm"]=="stopped"
    m.enable(l)
    key = m.ready(l)
    bad = "0"*64
    results = w.cycle({bad:"host=127.0.0.1 port=1 password=secret",l.ident:l.url},l.audit,set())
    assert results[0]["alarm"]=="observer_unavailable" and results[1]["alarm"] is None
    assert "secret" not in json.dumps(results)
    assert w.check(bad,l.url,l.audit,False)["alarm"]=="wrong_target"
    assert l.scan()["alarm"]=="stopped"
    assert call(l.worker,"apply",key)["state"]=="denied"


def test_expired_request_and_undo(lab):
    l = lab
    key = act(l.witness,"request",m.request(l))["id"]
    l.db.execute("UPDATE tuner46.jobs SET expires=now()")
    assert l.scan()["changed"]==1
    assert act(l.worker,"inspect",key)["state"]=="denied"
    key = m.ready(l)
    assert act(l.worker,"apply",key)["state"]=="applied"
    act(l.reviewer,"undo",key)
    assert l.scan(True)["attention"]==1
    assert act(l.worker,"revert",key)["state"]=="manual"


def test_writer_waits_and_audit(tmp_path):
    from tools.ddl47 import exercise
    result = exercise(os.environ["V34_TEST_DSN"],tmp_path/"journal",2)
    assert result["mirror_events"]==11 and len(result["rows"])==4


def test_observer_once(lab,monkeypatch,capsys):
    import sys
    import signal
    from tools.watch47 import main
    monkeypatch.setenv("TUNER47_WATCH",json.dumps({lab.ident:"TUNER47_DSN_MAIN"}))
    monkeypatch.setenv("TUNER47_DSN_MAIN",lab.url)
    monkeypatch.setenv("TUNER47_AUDIT",str(lab.audit))
    monkeypatch.setattr(sys,"argv",["watch47","--once"])
    previous = {sig:signal.getsignal(sig) for sig in (signal.SIGINT,signal.SIGTERM)}
    try:
        key = m.ready(lab)
        assert main()==0
        output = capsys.readouterr().out
        assert "password" not in output and key not in output
        assert json.loads(output)[0]["alarm"]=="gap"
        assert act(lab.worker,"apply",key)["state"]=="denied"
    finally:
        for sig,handler in previous.items():
            signal.signal(sig,handler)
