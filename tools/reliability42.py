"""Run with python -m tools.reliability42 <soak|compare> [baseline] on disposable clusters."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import json
import math
import os
from pathlib import Path
from random import Random
import sys
from threading import Barrier
from time import perf_counter

from db_settings import DatabaseSettings
from monitor import inspect_target
from monitor_pool import MonitorPool
from tools.release41 import fixture, engine, summarize


def p95(values):
    return sorted(values)[math.ceil(.95*len(values))-1]


def regression(before, after, draws=2000, *, limit=.10):
    if not before or len(before) != len(after) or len(before) % 2:
        raise ValueError("Need paired AB/BA rounds")
    old, new = summarize(before), summarize(after)
    result = dict(old=old, new=new, passed=False)
    if old["errors"] or new["errors"] or old["p95_ms"] <= 0:
        return result
    rng = Random(42)
    n = len(before)//2
    differences = []
    for _ in range(draws):
        ids = [2*k+j for k in rng.choices(range(n), k=n) for j in (0,1)]
        differences.append(p95([after[i] for i in ids])-p95([before[i] for i in ids]))
    differences.sort()
    change = new["p95_ms"]/old["p95_ms"] - 1
    return dict(result, change_pct=100*change, passed=change <= limit+1e-12,
                interval_ms=[differences[math.ceil(draws*q)-1] for q in (.025,.975)])


def compare(baseline, rounds=600, *, limit=.05):
    root = Path(__file__).resolve().parents[1]
    baseline = Path(baseline).resolve()
    if baseline == root or not (baseline/"monitor.py").is_file() or rounds < 2 or rounds%2:
        raise ValueError("Provide a separate baseline and even rounds")
    with ExitStack() as stack:
        labs = [stack.enter_context(fixture(os.environ["LAB_"+k],schema))
                for k,schema in (("A","sales"),("B","logistics"))]
        if labs[0][0] == labs[1][0]:
            raise ValueError("Need two clusters")
        env = dict(os.environ, **{"TEST_READER_"+str(i):v[1] for i,v in enumerate(labs)})
        runs = [stack.enter_context(engine(path,env)) for path in (baseline,root)]
        samples = [[[],[]],[[],[]]]
        for step in range(-12,rounds):
            for arm in ((0,1) if step%2 == 0 else (1,0)):
                for batch,x in zip(samples[arm],runs[arm](),strict=True):
                    if step >= 0:
                        batch.append(x)
    results = [regression(a,b,limit=limit) for a,b in zip(*samples)]
    return dict(targets=results, rounds=rounds, limit=limit, passed=rounds>=600 and all(t["passed"] for t in results))


def soak(dsn, seconds=300):
    with fixture(dsn,"sales") as (_,reader,admin,_):
        settings = DatabaseSettings(reader)
        pool = MonitorPool(4)
        start = perf_counter()
        windows = []
        errors = []
        try:
            with ThreadPoolExecutor(4) as workers:
                while perf_counter()-start < seconds:
                    barrier = Barrier(4,timeout=10)
                    def measure(_):
                        barrier.wait()
                        tick = perf_counter()
                        try:
                            report = inspect_target(pool,settings)
                            if not report["workload"]:
                                raise ValueError("missing workload")
                            return (perf_counter()-tick)*1000
                        except Exception as exc:
                            errors.append(type(exc).__name__)
                            return None
                    times = []
                    stop = min(start+seconds, perf_counter()+max(.2, seconds/10))
                    while True:
                        times.extend(t for t in workers.map(measure,range(4)) if t is not None)
                        if perf_counter() >= stop:
                            break
                    if pool.active or not pool.idle or len(pool.idle)>4:
                        raise RuntimeError("Pool capacity failure")
                    killed = False
                    if perf_counter()-start < seconds:
                        pid = pool.idle[0][1].info.backend_pid
                        killed, = admin.execute("SELECT pg_terminate_backend(%s,5000)",(pid,)).fetchone()
                    windows.append(dict(count=len(times),p95_ms=p95(times) if times else None,
                                        idle=len(pool.idle), killed=killed))
            # Occupy all four slots at once after the last fault.
            with ExitStack() as sessions:
                conns = [sessions.enter_context(pool.session(settings)) for _ in range(4)]
                restored = len({c.info.backend_pid for c in conns})==4
        finally:
            pool.close()
        elapsed = perf_counter()-start
        closed = not pool.active and not pool.idle and all(c.closed for c in conns)
        passed = elapsed>=300 and not errors and restored and closed and sum(w["killed"] for w in windows)>=2
        return dict(windows=windows, elapsed=elapsed, errors=errors, restored=restored,
                    closed=closed, passed=passed)


if __name__ == "__main__":
    if sys.argv[1:] == ["soak"]:
        result = soak(os.environ["LAB_A"])
    elif len(sys.argv)==3 and sys.argv[1]=="compare":
        result = compare(sys.argv[2])
    else:
        raise SystemExit("Use soak or compare BASELINE")
    print(json.dumps(result,indent=2))
    raise SystemExit(0 if result["passed"] else 1)
