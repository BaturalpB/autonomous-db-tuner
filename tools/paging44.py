"""Exercise the release under test or a clean v4.3.9 checkout in a fresh process."""
import json
import os
from pathlib import Path
import sys
from statistics import median
from time import perf_counter
import tracemalloc

from tools.release41 import fixture


def measure(operation, repeats):
    times = []
    for _ in range(repeats):
        start = perf_counter()
        result = operation()
        times.append((perf_counter()-start)*1000)
    tracemalloc.start()
    try:
        operation()
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    return dict(**result,times_ms=times,median_ms=median(times),peak_python_bytes=peak)


def run(dsn,repeats=5):
    import monitor
    from db_settings import DatabaseSettings
    from monitor_pool import MonitorPool
    modern = hasattr(monitor,"MAX_TABLES")
    queries,sizes = [],[]
    with fixture(dsn,"sales") as (_,reader,db,_):
        target = DatabaseSettings(reader)
        pool = MonitorPool(1)
        def sample():
            with pool.session(target) as conn:
                status,rows,summary = monitor.sample(conn,**({"full":True} if modern else {}))
            if status!="available":
                raise ValueError("Missing statistics")
            ids = [r[0] for r in rows]
            return dict(eligible=summary["eligible"],returned=len(rows),distinct=len(set(ids)),
                        excluded=summary["excluded_by_limit"],pages=summary.get("pages",1))
        def catalog():
            with pool.session(target) as conn:
                try:
                    tables,_ = monitor.inventory(conn)
                except ValueError as exc:
                    if "Inventory exceeds" not in str(exc):
                        raise
                    return dict(returned=0,limit=True)
            expected = {("sales","events")}|{("sales",f"probe_{i}") for i in range(1,created)}
            correct = set(tables)==expected and all(
                t["columns"]==["id"] for key,t in tables.items() if key[1]!="events")
            return dict(returned=len(tables),limit=False,identical=correct)
        try:
            def evictions():
                return db.execute("SELECT dealloc FROM public.pg_stat_statements_info").fetchone()[0]
            first = evictions()
            n = sample()["eligible"]
            for goal in (99,100,101,1001):
                for k in range(n+1,goal+1):
                    db.execute("SELECT "+",".join(["id"]*k)+" FROM sales.events LIMIT 0").fetchall()
                queries.append(measure(sample,repeats))
                n = goal
            last = evictions()
            created = 1
            for count in (499,500,501,2000,2501):
                while created<count:
                    upper = min(created+100,count)
                    db.execute(";".join(f"CREATE TABLE sales.probe_{k}(id int)" for k in range(created,upper)))
                    created = upper
                sizes.append(dict(tables=count,**measure(catalog,repeats)))
        finally:
            pool.close()
    cap = 1000 if modern else 100
    budget = 2500 if modern else 500
    passed = all(q["eligible"]==n and q["returned"]==q["distinct"]==min(n,cap)
                 and q["excluded"]==max(0,n-cap) for q,n in zip(queries,(99,100,101,1001),strict=True))
    passed &= all(r["limit"] if r["tables"]>budget else
                  r["returned"]==r["tables"] and r["identical"] for r in sizes)
    return dict(modern=modern,queries=queries,catalog=sizes,evictions=last-first,passed=passed)


if __name__=="__main__":
    if len(sys.argv)>1:
        sys.path.insert(0,str(Path(sys.argv[1]).resolve()))
    result = run(os.environ["LAB_A"])
    print(json.dumps(result,indent=2))
    raise SystemExit(0 if result["passed"] else 1)
