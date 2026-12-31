"""Separate DDL WAL and concurrent writer waiting in an isolated PG16 lab."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter,sleep

import psycopg
from executor46 import act,call
from tools import lab46 as m
from tools.observer47 import observer
from watchdog47 import check


def exercise(dsn,path,n=10):
    with observer(dsn) as l, psycopg.connect(dsn,dbname=l.db.info.dbname,autocommit=True) as writer, \
            ThreadPoolExecutor(1) as thread:
        def scan():
            status = check(l.ident,l.url,path,False)
            assert "added" in status
            return status

        def insert():
            start = perf_counter()
            with writer.transaction(force_rollback=True):
                writer.execute("SET LOCAL statement_timeout='5s'")
                writer.execute("INSERT INTO sales.events VALUES(-1,42,0,2,'test')")
                return (perf_counter()-start)*1000

        def action(key,op):
            baseline = insert()
            with l.worker.transaction():
                lsn = l.db.execute("SELECT pg_current_wal_insert_lsn()").fetchone()[0]
                start = perf_counter()
                result = call(l.worker,op,key)
                latency = (perf_counter()-start)*1000
                assert result["state"]==("applied" if op=="apply" else "reverted")
                wal = l.db.execute("SELECT pg_wal_lsn_diff(pg_current_wal_insert_lsn(),%s)::bigint",
                                   (lsn,)).fetchone()[0]
                assert wal>0
                waiter = thread.submit(insert)
                for _ in range(100):
                    blocked = l.db.execute("""SELECT mode FROM pg_locks WHERE NOT granted
                        AND pid=%s AND relation='sales.events'::regclass""",(writer.info.backend_pid,)).fetchone()
                    if blocked:
                        break
                    sleep(.005)
                assert blocked==("RowExclusiveLock",)
                sleep(.05)
            duration = waiter.result(timeout=6)
            assert duration>=50
            return dict(action=op,wal_bytes=wal,operation_ms=latency,control_insert_ms=baseline,
                        insert_ms=duration,observed_lock=blocked[0],intentional_hold_ms=50)

        assert scan()["stopped"]
        m.enable(l)
        results = []
        for _ in range(n):
            assert scan()["alarm"] is None
            key = m.ready(l)
            results.append(action(key,"apply"))
            assert act(l.reviewer,"undo",key)["state"]=="undo_requested"
            results.append(action(key,"revert"))
        act(l.reviewer,"stop","")
        status = scan()
        assert status["events"]==5*n+1 and scan()["added"]==0
        return dict(rows=results,mirror_events=status["events"],missing=0,duplicates=0)


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    with TemporaryDirectory() as tmp:
        print(json.dumps(exercise(os.environ["LAB_A"],Path(tmp)/"audit"),indent=2))
