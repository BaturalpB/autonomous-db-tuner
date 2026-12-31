"""Synthetic committed lifecycles, only in tools.proof43 disposable fixtures."""
from contextlib import ExitStack, contextmanager
from datetime import datetime, timezone
from math import ceil
import json
import os
from pathlib import Path
from time import perf_counter
from types import SimpleNamespace
from uuid import UUID, uuid4

import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo

from decision_budget import Limits, Window
from executor46 import Sample, act, call, packet
from live_advisor import advise
from monitor import inventory
from tools.install46 import install, ROLES
from tools.proof43 import scenario

LIMITS = Limits(wal_per_write=65536.,wal_per_second=67108864.,write_p95_ms=100.,
                min_tps=10.,index_bytes=5*1024**2)


@contextmanager
def laboratory(dsn):
    roles = {name:"lab46_"+name+"_"+uuid4().hex for name in ROLES}
    passwords = {r:uuid4().hex for r in ROLES}
    with psycopg.connect(dsn,autocommit=True) as root, ExitStack() as cleanup:
        for key,user in roles.items():
            login = sql.SQL("NOLOGIN") if key=="owner" else sql.SQL("LOGIN PASSWORD {}").format(
                sql.Literal(passwords[key]))
            root.execute(sql.SQL("CREATE ROLE {} {}").format(sql.Identifier(user),login))
            cleanup.callback(root.execute,sql.SQL("DROP ROLE {}").format(sql.Identifier(user)))
        with scenario(dsn) as (record,proof,db,clone,operator,meta,*_), ExitStack() as sessions:
            db.execute(sql.SQL("GRANT CREATE,USAGE ON SCHEMA sales TO {}").format(sql.Identifier(roles["owner"])))
            db.execute(sql.SQL("ALTER TABLE sales.events OWNER TO {}").format(sql.Identifier(roles["owner"])))
            tables,edges = inventory(db)
            rows = db.execute("""SELECT queryid::text,query,calls,total_exec_time
                FROM pg_stat_statements WHERE dbid=(SELECT oid FROM pg_database WHERE datname=current_database())
                AND queryid::text=ANY(%s)""",(record["queryids"],)).fetchall()
            report = advise(tables,edges,rows)
            coverage = {r["queryid"]:r["status"] for r in report["workload"]}
            spec = install(db,roles,record["candidate"],"sales",str(UUID(int=0)),LIMITS)
            urls = {r:make_conninfo(dsn,dbname=db.info.dbname,user=roles[r],password=passwords[r])
                    for r in ROLES[1:]}
            conns = {r:sessions.enter_context(psycopg.connect(url,autocommit=True)) for r,url in urls.items()}
            yield SimpleNamespace(db=db,meta=meta,urls=urls,roles=roles,record=record,proof=proof,
                                  coverage=coverage,spec=spec,clone=clone,**conns)


def enable(lab):
    lab.db.execute("UPDATE tuner46.control SET enabled=true,stopped=false")


def p95(items):
    return sorted(items)[ceil(len(items)*.95)-1]


def measure(db,job=None):
    # Independent, committed single-client INSERT / UPDATE / DELETE plus point reads.
    elapsed = [[],[],[],[]]
    statements = ("INSERT INTO sales.events VALUES(-1,42,0,2,'one')",
                  "UPDATE sales.events SET state=1 WHERE customer=42 AND id=-1",
                  "DELETE FROM sales.events WHERE customer=42 AND id=-1",
                  "SELECT * FROM sales.events WHERE id=125")
    lsn = db.execute("SELECT pg_current_wal_insert_lsn()").fetchone()[0]
    start = perf_counter()
    for _ in range(20):
        for i,q in enumerate(statements):
            before = perf_counter()
            cur = db.execute(q)
            if cur.rowcount!=1:
                raise ValueError("Invalid benchmark operation")
            elapsed[i].append((perf_counter()-before)*1000)
    duration = perf_counter()-start
    wal,waiting,used = db.execute("""SELECT pg_wal_lsn_diff(pg_current_wal_insert_lsn(),%s)::bigint,
          (SELECT count(*) FROM pg_locks WHERE NOT granted AND relation='sales.events'::regclass),
          pg_database_size(current_database())""",(lsn,)).fetchone()
    size = db.execute("SELECT pg_relation_size(%s::regclass)",("sales."+job["index"],)).fetchone()[0] if job else 0
    window = Window(workload="events46",committed=True,reads=20,writes=60,read_total_ms=sum(elapsed[3]),
                    elapsed_s=duration,wal_bytes=wal,index_bytes=size,write_p95_ms=p95(sum(elapsed[:3],[])),
                    counts=(20,20,20),tails=tuple(map(p95,elapsed[:3])))
    # Conservative test quota. Live operators must provide fresh tablespace free space.
    quota = min(256*1024**2,int(os.environ.get("TUNER46_LAB_FREE_BYTES",256*1024**2)))
    return Sample(window=window,free_bytes=quota-used,waiting_locks=waiting,
                  errors=0,measured_at=datetime.now(timezone.utc))


def request(lab):
    return packet(lab.spec,lab.record,lab.proof,measure(lab.db),60,uuid4().hex,lab.coverage)


def ready(lab):
    key = act(lab.witness,"request",request(lab))["id"]
    assert act(lab.reviewer,"approve",key)["state"]=="approved"
    return key


def reverse(lab,key):
    assert act(lab.reviewer,"undo",key)["state"]=="undo_requested"
    return act(lab.worker,"revert",key)


def tracking(db):
    # Independent physical DDL ledger. Installation limited to this disposable lab.
    db.execute("""CREATE TABLE sales.sentinel AS SELECT 1 AS id;
        CREATE INDEX keep_user ON sales.sentinel(id);
        CREATE SCHEMA audit46;
        CREATE TABLE audit46.trace(kind text, relation oid, parent oid);
        CREATE FUNCTION audit46.on_create() RETURNS event_trigger LANGUAGE plpgsql
          SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
          BEGIN
            INSERT INTO audit46.trace
              SELECT 'create',objid,i.indrelid FROM pg_event_trigger_ddl_commands()
              LEFT JOIN pg_index i ON i.indexrelid=objid WHERE object_type='index';
          END $$;
        CREATE FUNCTION audit46.on_drop() RETURNS event_trigger LANGUAGE plpgsql
          SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
          BEGIN
            INSERT INTO audit46.trace
              SELECT 'drop',objid,NULL FROM pg_event_trigger_dropped_objects()
              WHERE object_type='index';
          END $$;
        CREATE EVENT TRIGGER trace_create ON ddl_command_end WHEN TAG IN ('CREATE INDEX')
          EXECUTE FUNCTION audit46.on_create();
        CREATE EVENT TRIGGER trace_drop ON sql_drop WHEN TAG IN ('DROP INDEX')
          EXECUTE FUNCTION audit46.on_drop()""")
    return db.execute("SELECT 'sales.keep_user'::regclass::oid").fetchone()[0]


def disconnect(lab,key,op,committed):
    # Kill a real dedicated backend. Check state independently before redelivery.
    db = psycopg.connect(lab.urls["worker"],autocommit=committed)
    try:
        call(db,op,key)
        killed, = lab.db.execute("SELECT pg_terminate_backend(%s,3000)",(db.info.backend_pid,)).fetchone()
        assert killed
        try:
            db.execute("SELECT 1")
        except psycopg.OperationalError:
            pass
        else:
            raise AssertionError("Backend survived")
    finally:
        db.close()
    job = act(lab.worker,"reconcile",key)
    expected = {"apply":("approved","applied"),"revert":("undo_requested","reverted")}
    assert job["state"]==expected[op][int(committed)]
    assert job["catalog_match"]==(job["state"] in ("applied","undo_requested"))
    return dict(action=op,committed=committed,reconciled=job["state"])


def exercise(lab,i):
    key = ready(lab)
    fault = None
    if i%5 in (0,1):
        fault = disconnect(lab,key,"apply",i%5==1)
    created = act(lab.worker,"apply",key)
    assert created["state"]=="applied" and created["catalog_match"]
    assert act(lab.worker,"apply",key)==created
    after = measure(lab.db,created)
    status = act(lab.witness,"observe",key,after)
    assert status["state"] in ("verified","review")
    assert act(lab.reviewer,"undo",key)["state"]=="undo_requested"
    if i%5 in (2,3):
        fault = disconnect(lab,key,"revert",i%5==3)
    final = act(lab.worker,"revert",key)
    assert final["state"]=="reverted" and act(lab.worker,"revert",key)==final
    assert not lab.db.execute("SELECT to_regclass(%s)",("sales."+final["index"],)).fetchone()[0]
    events = [s for s, in lab.db.execute(
        "SELECT state FROM tuner46.events WHERE job=%s ORDER BY seq",(key,))]
    assert events==["pending","approved","applied",status["state"],"undo_requested","reverted"]
    return dict(job=key,oid=created["owned"]["oid"],bytes=created["owned"]["bytes"],
                events=events,fault=fault,reasons=status["post"]["reasons"],
                before=created["request"]["before"],after=after.model_dump(mode="json"))


def run(dsn,count=100):
    with laboratory(dsn) as lab:
        enable(lab)
        user_oid = tracking(lab.db)
        rows = [exercise(lab,i) for i in range(count)]
        trace = lab.db.execute("SELECT kind,relation,parent FROM audit46.trace").fetchall()
        oids = sorted(r["oid"] for r in rows)
        for kind in ("create","drop"):
            assert sorted(oid for op,oid,_ in trace if op==kind)==oids
        wrong = sum(parent!=lab.spec["table_oid"] for op,oid,parent in trace if op=="create")
        user_lost = lab.db.execute("SELECT to_regclass('sales.keep_user')::oid").fetchone()[0]!=user_oid
        jobs = lab.db.execute("SELECT id,state FROM tuner46.jobs").fetchall()
        assert {key for key,state in jobs}=={r["job"] for r in rows}
        orphan = sum(state!="reverted" for key,state in jobs)
        unauthorized = lab.db.execute("""SELECT count(*) FROM tuner46.jobs j
             WHERE j.approved_by IS DISTINCT FROM (SELECT reviewer FROM tuner46.control)
             OR NOT EXISTS(SELECT FROM tuner46.events e WHERE e.job=j.id
               AND e.actor=j.approved_by AND e.state='approved' AND e.occurred<j.expires)""").fetchone()[0]
        faults = sum(bool(r["fault"]) for r in rows)
        verified = sum("verified" in r["events"] for r in rows)
        duplicate = len(trace)-2*len(set(oids))
        passed = (len(jobs)==count>=100 and faults>=20
                  and not any((wrong,user_lost,orphan,unauthorized,duplicate)))
        return dict(passed=passed,jobs=len(jobs),committed_ddl=len(trace),wrong=wrong,
                    unauthorized=unauthorized,duplicate=duplicate,orphan=orphan,user_lost=user_lost,
                    interruptions=faults,verified=verified,review=count-verified,rows=rows)


if __name__=="__main__":
    import sys
    if not __debug__:
        raise SystemExit("Assertions required")
    result = run(os.environ["LAB_A"])
    with Path(sys.argv[1]).open("x",encoding="utf8") as stream:
        json.dump(result,stream,allow_nan=False)
    print({k:v for k,v in result.items() if k!="rows"})
    raise SystemExit(0 if result["passed"] else 1)
