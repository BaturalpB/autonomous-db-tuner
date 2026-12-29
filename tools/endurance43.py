"""One hour of paced parallel reports with controlled fault injection in disposable labs."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
from time import monotonic, sleep
from unittest.mock import patch

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from db_settings import DatabaseSettings
from monitor import inspect_target
from monitor_history import capture, history
from monitor_pool import MonitorPool
from tools.reliability42 import p95
from tools.release41 import fixture


def census(admin, role):
    return admin.execute("""
        SELECT count(*), (SELECT count(*) FROM pg_locks WHERE pid IN
            (SELECT pid FROM pg_stat_activity WHERE usename=%s))
        FROM pg_stat_activity WHERE usename=%s
    """, (role, role)).fetchone()


def resources(admin, meta):
    return admin.execute("""
        WITH sessions AS (SELECT pid FROM pg_stat_activity
            WHERE datname IN (%s,%s) AND pid NOT IN (%s,%s) AND backend_type='client backend')
        SELECT count(*), (SELECT count(*) FROM pg_locks WHERE pid IN (SELECT pid FROM sessions))
        FROM sessions
    """,(admin.info.dbname,meta.info.dbname,admin.info.backend_pid,meta.info.backend_pid)).fetchone()


def fault(kind, pool, target, admin, meta_name):
    started = monotonic()
    expected = None
    if kind == "metadata":
        statement = sql.SQL("ALTER DATABASE {} ALLOW_CONNECTIONS ").format(sql.Identifier(meta_name))
        admin.execute(statement + sql.SQL("false"))
        try:
            try:
                capture(pool, target, "sales")
            except psycopg.OperationalError as exc:
                expected = type(exc).__name__
                if not inspect_target(pool, target)["workload"]:
                    raise RuntimeError("Read path unavailable")
        finally:
            admin.execute(statement + sql.SQL("true"))
        saved = capture(pool, target, "sales")
        if history(pool, target, "sales")[0]["run_id"] != saved["run_id"]:
            raise RuntimeError("Metadata recovery failed")
    elif kind == "idle":
        pid = pool.idle[0][1].info.backend_pid
        if admin.execute("SELECT pg_terminate_backend(%s,5000)",(pid,)).fetchone()[0]:
            expected = "idle_replaced"
    else:
        with ThreadPoolExecutor(1) as worker:
            try:
                with pool.session(target) as db:
                    pid = db.info.backend_pid
                    task = worker.submit(db.execute, "SELECT pg_sleep(3)")
                    for _ in range(100):
                        if admin.execute("SELECT 1 FROM pg_stat_activity WHERE pid=%s AND wait_event='PgSleep'",
                                         (pid,)).fetchone():
                            break
                        sleep(.01)
                    else:
                        raise RuntimeError("Active query not observed")
                    admin.execute("SELECT pg_terminate_backend(%s,5000)",(pid,))
                    task.result()
            except psycopg.OperationalError as exc:
                expected = type(exc).__name__
    if not expected:
        raise RuntimeError("Expected fault was not observed")
    with ExitStack() as stack:
        sessions = [stack.enter_context(pool.session(target)) for _ in range(4)]
        if len({c.info.backend_pid for c in sessions})!=4 or not all(
                c.execute("SELECT 1").fetchone()==(1,) for c in sessions):
            raise RuntimeError("Pool failed to recover")
    return dict(kind=kind, outcome=expected, recovery_ms=1000*(monotonic()-started))


def run(dsn, seconds=3600, windows=12, pause=.35):
    with fixture(dsn,"sales") as (_,reader,admin,_), fixture(dsn,"archive") as (_,_,meta,_):
        role = conninfo_to_dict(reader)["user"]
        admin.execute(sql.SQL("GRANT EXECUTE ON FUNCTION pg_catalog.pg_control_system() TO {}")
                      .format(sql.Identifier(role)))
        meta.execute((Path(__file__).resolve().parents[1]/"metadata.sql").read_text())
        store = make_conninfo(dsn,dbname=meta.info.dbname)
        target = DatabaseSettings(reader)
        pool = MonitorPool(4)
        baseline = census(admin,role)
        initial_resources = resources(admin,meta)
        start = monotonic()
        report = dict(start=datetime.now(timezone.utc).isoformat(),baseline=baseline,windows=[])
        def inspect(_):
            tick = monotonic()
            try:
                if not inspect_target(pool,target)["workload"]:
                    return "missing_workload"
                return 1000*(monotonic()-tick)
            except Exception as exc:
                return type(exc).__name__
        try:
            with patch.dict(os.environ, TUNER_METADATA_DSN=store), ThreadPoolExecutor(4) as workers:
                capture(pool,target,"sales")
                for i in range(windows):
                    times,errors = [],[]
                    deadline = start + (i+1)*seconds/windows
                    while True:
                        for value in workers.map(inspect,range(4)):
                            (times if isinstance(value,float) else errors).append(value)
                        if monotonic()>=deadline:
                            break
                        sleep(min(pause,max(0,deadline-monotonic())))
                    event = fault(("active","idle","metadata")[i%3],pool,target,admin,meta.info.dbname)
                    record = dict(window=i+1,count=len(times),errors=errors,p95_ms=p95(times) if times else None,
                                  elapsed=monotonic()-start,event=event,active=pool.active,idle=len(pool.idle))
                    report["windows"].append(record)
                    if __name__=="__main__":
                        print(json.dumps(record),file=sys.stderr,flush=True)
        finally:
            pool.close()
        for _ in range(50):
            final = census(admin,role)
            final_resources = resources(admin,meta)
            if final == baseline and final_resources == initial_resources:
                break
            sleep(.02)
        passed = (monotonic()-start>=3600 and windows>=3 and final==baseline==(0,0)
                  and final_resources==initial_resources==(0,0)
                  and all(not w["errors"] and w["count"]>=4 and w["active"]==0 and w["idle"]==4
                          for w in report["windows"]))
        return dict(report,elapsed=monotonic()-start,final=final,passed=passed,
                    all_initial=initial_resources,all_final=final_resources)


if __name__=="__main__":
    result = run(os.environ["LAB_A"])
    print(json.dumps(result,indent=2))
    raise SystemExit(0 if result["passed"] else 1)
