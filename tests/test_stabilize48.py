"""Real HTTP, separate capture session, restricted target and two stores."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import os
import sqlite3
import subprocess
import sys
from threading import Barrier
from time import perf_counter
from unittest.mock import patch
from uuid import uuid4

import httpx
import psycopg
import pytest

from executor46 import act
from tools.bench48 import serve
from tools.lab46 import request
from tools.lab48 import desk,settings
from watchdog47 import mirror


def payload(data,action="approve"):
    return dict(target=data["target"],generation=data["generation"],job=data["job"]["id"],
                prior=data["job"]["state"],seq=data["seq"],run=data["source"]["run"],action=action)


def test_independent_capture_and_http(tmp_path):
    path="/api/profiles/sales"
    with desk(os.environ["V34_TEST_DSN"],tmp_path) as lab:
        lab.db.execute("""INSERT INTO tuner46.audit47(job,state,occurred)
                     SELECT lpad(to_hex(i),64,'0'),'verified',clock_timestamp()
                     FROM generate_series(1,10000) i""")
        env=settings(lab)
        key=act(lab.witness,"request",request(lab))["id"]
        lab.scan()
        with patch.dict(os.environ,env),serve() as url,httpx.Client(base_url=url,trust_env=False,
                headers={"Authorization":"Bearer "+env["TUNER48_KEY_ADMIN"]}) as client:
            before=client.get(path).raise_for_status().json()
            assert "approve" in before["actions"], (before["reasons"],before["source"],before["audit"])
            # Different OS process exits without restoring the in-memory chain.
            code = """
from monitor_pool import MonitorPool
from monitor_history import capture
from db_settings import DatabaseSettings
import psycopg,os
try:
    capture(MonitorPool(1),DatabaseSettings(os.environ["TUNER_TARGET_SALES"]),"sales")
except psycopg.OperationalError:
    print("failed")
"""
            child=dict(os.environ,TUNER_METADATA_DSN="host=127.0.0.1 port=1")
            assert subprocess.check_output([sys.executable,"-c",code],env=child,timeout=20).strip()==b"failed"
            for n in range(2):
                data=client.get(path).json()
                assert data["source"]["period"] in ({"observation_gap","partial"} if n else {"observation_gap"})
                assert "approve" not in data["actions"]
                assert client.post(path,json=payload(data)).status_code==409
                assert act(lab.worker,"inspect",key)["state"]=="pending"
                lab.sample()
            assert client.post(path,json=payload(before)).status_code==409
            current=client.get(path).json()
            assert "approve" in current["actions"]
            with pytest.raises(psycopg.Error):
                act(lab.reviewer,"approve",key)
            # Return three fixture-only sessions before the concurrent HTTP burst.
            lab.meta.close()
            lab.witness.close()
            lab.reviewer.close()
            barrier=Barrier(2)
            def race(i):
                barrier.wait(timeout=10)
                start=perf_counter()
                response=client.post(path,json=payload(current))
                return response.status_code,1000*(perf_counter()-start)
            with ThreadPoolExecutor(2) as threads:
                result=list(threads.map(race,range(2)))
            assert sorted(code for code,_ in result)==[200,409]
            assert act(lab.worker,"inspect",key)["state"]=="approved"
            with patch.dict(os.environ,TUNER_METADATA_DSN="host=127.0.0.1 port=1"):
                with pytest.raises(psycopg.OperationalError):
                    lab.sample()
            assert act(lab.worker,"apply",key)["state"]=="denied"
            assert not lab.db.execute("SELECT FROM pg_indexes WHERE schemaname='sales' AND indexname LIKE 't46_%'").fetchall()
            assert lab.db.execute("SELECT state FROM tuner46.events WHERE job=%s ORDER BY seq",(key,)).fetchall()==[
                ("pending",),("approved",),("denied",)]
            lab.scan()
            lab.pool.close()
            def read(i):
                start=perf_counter()
                data=client.get(path).raise_for_status().json()
                assert data["job"]["state"]=="denied" and len(data["events"])==100
                return 1000*(perf_counter()-start)
            with ThreadPoolExecutor(3) as threads:
                samples=list(threads.map(read,range(30)))
            print(json.dumps(dict(read_ms=samples,post=result)))
            with psycopg.connect(lab.marker,autocommit=True) as signal:
                with pytest.raises(psycopg.errors.InsufficientPrivilege):
                    signal.execute("SELECT * FROM tuner46.control")
                token=uuid4()
                signal.execute("SELECT tuner46.mark48(%s,NULL,NULL,NULL)",(token,))
                signal.execute("SELECT tuner46.mark48(%s,NULL,NULL,NULL)",(uuid4(),))
                with pytest.raises(psycopg.errors.RaiseException):
                    signal.execute("SELECT tuner46.mark48(%s,%s,NULL,%s)",(token,uuid4(),lab.ident))


def test_mirror_keeps_integrity_and_rolls_back(tmp_path):
    path=tmp_path/"journal.db"
    rows=[(i*2,None,"stopped",i) for i in range(5000)]
    targets=[format(k,"064x") for k in range(8)]
    for expected in (len(rows),0):
        with ThreadPoolExecutor(8) as pool:
            assert list(pool.map(lambda k:mirror(path,k,rows),targets))==[expected]*8
    for i in (0,2048,len(rows)-1):
        damaged=rows.copy()
        damaged[i]=(2*i,None,"pending",i)
        with pytest.raises(ValueError,match="Diverged"):
            mirror(path,targets[0],damaged)
    with pytest.raises(ValueError,match="Invalid"):
        mirror(path,targets[0],rows+[(11000,None,"pending",1),(11001,None,"bad",2)])
    assert mirror(path,targets[0],rows)==0
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT count(*) FROM audit").fetchone()==(40000,)


def test_reuse_does_not_change_snapshot_or_replay_failure():
    from db_settings import DatabaseSettings
    from monitor_pool import MonitorPool
    from tools.release41 import fixture
    with fixture(os.environ["V34_TEST_DSN"],"sales") as (_,reader,admin,_):
        target=DatabaseSettings(reader)
        pool=MonitorPool(1)
        try:
            with pool.session(target) as first:
                pid=first.info.backend_pid
                first.execute("SET application_name='temporary'")
                assert first.execute("SHOW transaction_read_only").fetchone()==("on",)
            with pool.session(target) as second:
                assert second.info.backend_pid==pid
                assert second.execute("SHOW application_name").fetchone()!=("temporary",)
                assert second.execute("SHOW search_path").fetchone()==("pg_catalog",)
                assert second.execute("SHOW transaction_isolation").fetchone()==("repeatable read",)
                assert second.execute("SHOW statement_timeout").fetchone()==("4s",)
                assert second.execute("SHOW lock_timeout").fetchone()==("500ms",)
            assert admin.execute("SELECT pg_terminate_backend(%s,5000)",(pid,)).fetchone()==(True,)
            attempts=[]
            with pytest.raises(psycopg.errors.DivisionByZero),pool.session(target) as new:
                attempts.append(new.info.backend_pid)
                new.execute("SELECT 1/0")
            assert len(attempts)==1 and pid not in attempts and not pool.active and not pool.idle
        finally:
            pool.close()


def test_empty_write_target_is_not_a_measured_update(db):
    from index_lab import physical_trial
    db.execute("CREATE TEMP TABLE no_events(id integer)")
    empty=physical_trial(db,[],[],{("pg_temp","no_events"):"id"},3)
    assert empty["writes_ms"]==[]
    db.execute("INSERT INTO no_events VALUES (1)")
    before=db.execute("SELECT ctid FROM no_events").fetchone()
    measured=physical_trial(db,[],[],{("pg_temp","no_events"):"id"},3)
    assert len(measured["writes_ms"])==3
    assert db.execute("SELECT ctid FROM no_events").fetchone()==before


def test_demo_write_benchmark_does_not_reseed_existing_schema(db,monkeypatch):
    import write_overhead
    monkeypatch.setattr(write_overhead,"WORKLOAD",{"Q4":write_overhead.WORKLOAD["Q4"]})
    before=db.execute("SELECT count(*),sum(price) FROM products").fetchone()
    with patch.object(write_overhead,"seed",side_effect=AssertionError("unexpected reseed")):
        rows=write_overhead.write_overhead(db)
    assert rows and all(row["table"]=="products" and row["batch_rows"]==100 for row in rows)
    assert db.execute("SELECT count(*),sum(price) FROM products").fetchone()==before


def test_model_reloads_only_on_timestamp_change(tmp_path,monkeypatch):
    import api
    file=tmp_path/"local.joblib"
    monkeypatch.setattr(api,"MODEL",file)
    api.cached_model.cache_clear()
    try:
        with patch.object(api,"read_model",side_effect=["first","second"]) as load:
            assert api.model() is None
            file.write_bytes(b"one")
            assert api.model()==api.model()=="first"
            stamp=file.stat().st_mtime_ns+2_000_000_000
            file.write_bytes(b"two")
            os.utime(file,ns=(stamp,stamp))
            assert api.model()=="second" and load.call_count==2
            file.unlink()
            assert api.model() is None
    finally:
        api.cached_model.cache_clear()


def test_overlapping_query_families_abort_before_training(tmp_path,monkeypatch):
    import ml_predictor
    from sklearn.model_selection import GroupKFold
    monkeypatch.setattr(ml_predictor,"ROOT",tmp_path)
    (tmp_path/"data").mkdir()
    (tmp_path/"data"/"query_metrics.csv").write_text(
        "query_id,cost,execution_time_ms\nQ1-a,10,1\nQ1-b,20,2\nQ2-a,30,3\n")
    with patch.object(GroupKFold,"split",return_value=[([0,2],[1])]),pytest.raises(
            RuntimeError,match="Template leakage"):
        ml_predictor.train()
    assert not (tmp_path/"models").exists()


def test_join_covering_requires_bounded_payload(monkeypatch):
    import query_assistant as assistant
    def specs(fields,operator):
        query=f"SELECT {fields} FROM orders o JOIN customers c ON o.customer_id{operator}c.id"
        monkeypatch.setitem(assistant.QUERIES,"edge",query)
        with patch.object(assistant,"index_options",return_value=[]):
            return assistant.designs("edge")
    assert specs("o.id",">")==[]
    assert [s.kind for s in specs("o.customer_id","=")]==["btree"]
    assert [s.kind for s in specs("o.id","=")]==["btree","covering"]
    assert [s.kind for s in specs("o.id,o.status,o.created_at,o.a,o.b","=")]==["btree"]
