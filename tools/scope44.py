"""v4.4 development baseline only. No holdout labels, no product limits changed."""
import json
import os
from statistics import median
from time import perf_counter

from db_settings import DatabaseSettings
from monitor import inventory, sample
from monitor_pool import MonitorPool
from tools.release41 import fixture


def probe(db,reader,steps=(499,500,501,2000),repeats=5):
    pool = MonitorPool(1)
    queries, sizes = [],[]
    try:
        def workload():
            with pool.session(reader) as conn:
                status, rows, selection = sample(conn)
                if status!="available":
                    raise ValueError("Require statement statistics")
                return dict(eligible=selection["eligible"],returned=len(rows),
                            excluded=selection["excluded_by_limit"])
        n = workload()["eligible"]
        for goal in (99,100,101):
            for k in range(n+1,goal+1):
                db.execute("SELECT "+",".join(["1"]*k)).fetchone()
            queries.append(workload())
            n = goal
        created = 1
        for count in steps:
            while created<count:
                upper = min(created+100,count)
                db.execute(";".join(f"CREATE TABLE sales.probe_{k} (id int)"
                                   for k in range(created,upper)))
                created = upper
            observed,times = [],[]
            for _ in range(repeats):
                with pool.session(reader) as conn:
                    tick = perf_counter()
                    try:
                        tables,_ = inventory(conn,limit=500)
                        observed.append(len(tables))
                    except ValueError as exc:
                        if "Inventory exceeds" not in str(exc):
                            raise
                        observed.append("limit")
                    finally:
                        elapsed = 1000*(perf_counter()-tick)
                times.append(elapsed)
            actual, = db.execute("SELECT count(*) FROM pg_tables WHERE schemaname='sales'").fetchone()
            sizes.append(dict(tables=actual,results=observed,times_ms=times,median_ms=median(times)))
    finally:
        pool.close()
    passed = (queries==[dict(eligible=k,returned=min(k,100),excluded=max(0,k-100)) for k in (99,100,101)]
              and all(row["tables"]==n and row["results"]==[n if n<=500 else "limit"]*repeats
                      for n,row in zip(steps,sizes,strict=True)))
    return dict(queries=queries,catalog=sizes,baseline_reproduced=passed)


def run(dsn):
    with fixture(dsn,"sales") as (_,reader,db,_):
        return probe(db,DatabaseSettings(reader))


if __name__=="__main__":
    result = run(os.environ["LAB_A"])
    print(json.dumps(result,indent=2))
    raise SystemExit(0 if result["baseline_reproduced"] else 1)
