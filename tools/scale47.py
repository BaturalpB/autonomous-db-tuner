"""1/4/8/10 independent databases, two concurrent processes, bounded thread fanout."""
from concurrent.futures import ThreadPoolExecutor, ProcessPoolExecutor
from contextlib import ExitStack
import json
import multiprocessing
import os
from threading import Event, Barrier
from time import perf_counter, sleep

import psycopg
from psycopg.conninfo import conninfo_to_dict

from db_settings import DatabaseSettings
from diagnostics import BusyError
from monitor import inspect_target
from monitor_pool import MonitorPool
from resilience47 import Isolation, budget
from tools.lab46 import p95
from tools.release41 import fixture


def worker(readers,barrier):
    targets = {str(i):DatabaseSettings(dsn) for i,dsn in enumerate(readers)}
    pool = MonitorPool(3)
    gate = Isolation(targets,3)
    times = {k:[] for k in targets}

    def report(k):
        begin = perf_counter()
        with gate.request(k):
            r = inspect_target(pool,targets[k])
            assert r["workload"] and r["statistics"]=="available"
        times[k].append(1000*(perf_counter()-begin))

    def blocked(name):
        with gate.request(name),pool.session(targets[name]) as db:
            waiting.wait(10)
            db.execute("SELECT pg_sleep(.15)")
            assert release.wait(10)

    def reject(k):
        try:
            report(k)
        except BusyError:
            return
        raise AssertionError("No saturation signal")

    try:
        barrier.wait(30)
        with ThreadPoolExecutor(3) as threads:
            for _ in range(10):
                list(threads.map(report,targets))
            names = ['0','1'] if len(targets)>2 else ['0']*gate.limit
            waiting = Barrier(len(names)+1)
            release = Event()
            slow = [threads.submit(blocked,name) for name in names]
            try:
                waiting.wait(10)
                reject("0")
                if len(targets)>1:
                    report("2")
                    assert pool.active==2
                    with gate.request("2"),pool.session(targets["2"]):
                        reject("3")
                else:
                    assert pool.active==3
            finally:
                release.set()
            for task in slow:
                task.result()
            report("0")
        assert pool.active==0 and len(pool.idle)<=3
        result = {k:dict(gate.snapshot(k),p95_ms=p95(t),reports=len(t),
                         idle=sum(target==targets[k] for target,_ in pool.idle)) for k,t in times.items()}
        assert result["0"]["rejected"]==1 and all(
            r["queued"]==r["active"]==r["failures"]==0 for r in result.values())
        return os.getpid(),result
    finally:
        pool.close()


def run(dsn):
    ctx = multiprocessing.get_context("spawn")
    with ExitStack() as stack,ctx.Manager() as manager,ProcessPoolExecutor(2,mp_context=ctx) as workers:
        fixtures = []
        for _ in range(10):
            item = stack.enter_context(fixture(dsn,"sales"))
            fixtures.append(item)
            # fixture retains an independent control session for teardown
            item[2].close()
        readers = [r for _,r,_,_ in fixtures]
        roles = [conninfo_to_dict(r)["user"] for r in readers]
        groups = {}
        for n in (1,4,8,10):
            barrier = manager.Barrier(2)
            futures = [workers.submit(worker,readers[:n],barrier) for _ in range(2)]
            results = dict(f.result(timeout=90) for f in futures)
            assert len(results)==2
            groups[n] = list(results.values())
        with psycopg.connect(dsn,autocommit=True) as db:
            for _ in range(100):
                left = db.execute("SELECT count(*) FROM pg_stat_activity WHERE usename=ANY(%s)",(roles,)).fetchone()[0]
                if not left:
                    break
                sleep(.05)
        assert left==0
        return dict(groups=groups,remaining=left,sizing20=budget(20,3,2,2,1,2,2,3),
                    overflow20=budget(20,4,2,2,1,2,2,3))


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    print(json.dumps(run(os.environ["LAB_A"]),indent=2))
