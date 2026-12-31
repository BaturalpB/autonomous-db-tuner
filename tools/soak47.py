"""Paced, real-time soak against independent PostgreSQL clusters and a pinned control tree."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from datetime import datetime, timezone
import json
from math import ceil
import os
from pathlib import Path
from statistics import median
import sys
from time import perf_counter, sleep
from unittest.mock import patch

from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from db_settings import DatabaseSettings
from monitor import inspect_target
from monitor_history import capture
from monitor_pool import MonitorPool
from resilience47 import Isolation
from tools.endurance43 import census, fault, resources
from tools.release41 import engine, fixture

DURATION = 28800
WINDOWS = 96
FAULTS = ("active","idle","metadata")


def utc():
    return datetime.now(timezone.utc).isoformat()


def write(stream,record):
    stream.write(json.dumps(record,allow_nan=False,separators=(",",":"))+"\n")
    stream.flush()
    os.fsync(stream.fileno())


def sample(process,admin,meta,pool,gate,start):
    with process.oneshot():
        handles = process.num_handles() if os.name=="nt" else process.num_fds()
        rss = process.memory_info().rss
    count,locks = resources(admin,meta)
    stats = gate.snapshot("sales")
    return dict(seconds=perf_counter()-start,rss=rss,handles=handles,threads=process.num_threads(),connections=count,locks=locks,
                active=pool.active,idle=len(pool.idle),queued=stats["queued"],
                rejected=stats["rejected"],timeouts=stats["timeouts"],peak=stats["peak"])


def summarize(records,elapsed,final,largest_gap):
    times = {"control":[],"candidate":[]}
    faults = []
    curve = []
    for record in records:
        faults.append(record["fault"])
        curve.extend(record["resources"])
        for key,t in times.items():
            t.extend(record[key])
    result = {}
    for name,all_values in times.items():
        ok = sorted(v for v in all_values if type(v) in (float,int) and 0<v<float("inf"))
        result[name] = dict(total=len(all_values),errors=len(all_values)-len(ok),
                            success=len(ok)/len(all_values) if all_values else 0.,
                            p95=ok[ceil(len(ok)*.95)-1] if ok else None)
    a,b = result.values()
    change = 100*(b["p95"]/a["p95"]-1) if a["p95"] and b["p95"] else None
    trends = {}
    for k in ("rss","handles","connections","locks","queued","active","idle"):
        values = [v[k] for v in curve]
        if values:
            trends[k] = dict(first=median(values[:60]),last=median(values[-60:]),
                             minimum=min(values),maximum=max(values))
    timestamps = [item["seconds"] for item in curve]
    continuous = (bool(timestamps) and 0<=timestamps[0]<=30 and 0<=elapsed-timestamps[-1]<=30
                  and all(0<b-a<=30 for a,b in zip(timestamps,timestamps[1:])))
    passed = (continuous and elapsed>=DURATION and len(records)==WINDOWS and largest_gap<=30
              and all(r["window"]==i+1 and r["fault"]["kind"]==FAULTS[i%3]
                      and r["fault"]["recovery_ms"]>0 and r["resources"]
                      and len(r["control"])==len(r["candidate"])>=2*ceil(DURATION/WINDOWS/30)
                      for i,r in enumerate(records))
              and min(a["success"],b["success"])>=.999 and change is not None and change<=10
              and not any(final) and trends["active"]["maximum"]==0
              and trends["connections"]["maximum"]<=4 and trends["queued"]["maximum"]==0
              and trends["handles"]["last"]<=trends["handles"]["first"]+8
              and trends["rss"]["last"]<=trends["rss"]["first"]+32*1024**2)
    return dict(result,elapsed_s=elapsed,windows=len(records),max_gap_s=largest_gap,
                p95_change_pct=change,final=final,trends=trends,faults=faults,passed=passed)


def run(baseline,out,seconds=DURATION,windows=WINDOWS,pace=1.,*,control_id='340dfd9',observer=None):
    import psutil
    if baseline.resolve()==Path.cwd() or not (baseline/"monitor.py").is_file():
        raise ValueError("Independent baseline required")
    proc = psutil.Process()
    out.mkdir()
    with ExitStack() as stack:
        cluster,reader,admin,_ = stack.enter_context(fixture(os.environ["LAB_A"],"sales"))
        _,_,meta,_ = stack.enter_context(fixture(os.environ["LAB_A"],"archive"))
        other,control,control_db,_ = stack.enter_context(fixture(os.environ["LAB_B"],"sales"))
        if cluster==other:
            raise ValueError("Independent servers required")
        role = conninfo_to_dict(reader)["user"]
        admin.execute(sql.SQL("GRANT EXECUTE ON FUNCTION pg_catalog.pg_control_system() TO {}")
                      .format(sql.Identifier(role)))
        meta.execute((Path(__file__).resolve().parents[1]/"metadata.sql").read_text())
        stack.enter_context(patch.dict(os.environ,TUNER_METADATA_DSN=make_conninfo(
            os.environ["LAB_A"],dbname=meta.info.dbname)))
        env = dict(os.environ,TEST_READER_0=control,TEST_READER_1=control)
        target = DatabaseSettings(reader)
        pool = MonitorPool(4)
        gate = Isolation({"sales":target,"other":DatabaseSettings(control)},pool.limit)

        def inspect(_):
            start = perf_counter()
            try:
                with gate.request("sales"):
                    result = inspect_target(pool,target)
                    if result["statistics"]!="available" or not result["workload"]:
                        return "invalid"
                return round((perf_counter()-start)*1000,3)
            except Exception as exc:
                return type(exc).__name__

        with (engine(baseline.resolve(),env) as reference,ThreadPoolExecutor(2) as threads,
              (out/"samples.jsonl").open("x",encoding="ascii") as stream):
            stack.callback(pool.close)
            capture(pool,target,"sales")
            for _ in range(10):
                reference()
                list(threads.map(inspect,range(2)))
            # Validate active, idle and metadata recovery before the timed experiment.
            for name in FAULTS:
                fault(name,pool,target,admin,meta.info.dbname)
            start_utc = utc()
            (out/"start.json").write_text(json.dumps(dict(started=start_utc,duration=seconds,
                windows=windows,pace=pace,control=control_id,platform=sys.platform)))
            start = last = next_sample = perf_counter()
            if observer:
                observer.start(start)
            largest_gap = 0.
            n = 0
            for i in range(windows):
                record = dict(window=i+1,candidate=[],control=[],resources=[],ticks=[])
                deadline = start+seconds*(i+1)/windows
                while True:
                    tick = perf_counter()
                    largest_gap = max(largest_gap,tick-last)
                    last = tick
                    record["ticks"].append([n,tick-start])
                    if n%2==0:
                        record["control"].extend(reference())
                    batch = threads.map(inspect,range(2))
                    if observer and tick>=next_sample:
                        observer.sample(pool,gate,start)
                    record["candidate"].extend(batch)
                    if n%2:
                        record["control"].extend(reference())
                    n += 1
                    if tick>=next_sample or not record["resources"]:
                        record["resources"].append(sample(proc,admin,meta,pool,gate,start))
                        next_sample = tick+(10 if observer else 29)
                    if perf_counter()>=deadline:
                        break
                    sleep(max(0,min(deadline,tick+pace)-perf_counter()))
                begin_fault = perf_counter()
                record["fault"] = fault(FAULTS[i%3],pool,target,admin,meta.info.dbname)
                record["fault"]["recovery_ms"] = 1000*(perf_counter()-begin_fault)
                record.update(elapsed=perf_counter()-start,utc=utc(),max_gap_s=largest_gap)
                write(stream,record)
            elapsed = perf_counter()-start
            largest_gap = max(largest_gap,perf_counter()-last)
            if observer:
                observer.finish()
            pool.close()
        for _ in range(100):
            final = [*resources(admin,meta),*census(control_db,conninfo_to_dict(control)["user"])]
            if not any(final):
                break
            sleep(.05)
        with (out/"samples.jsonl").open() as f:
            report = summarize([json.loads(line) for line in f],elapsed,final,largest_gap)
        if observer:
            report["legacy_8h_gate"] = report.pop("passed")
        report.update(started=start_utc,finished=utc(),normal_pairs=n)
        (out/"summary.json").write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
        return report


if __name__=="__main__":
    report = run(Path(sys.argv[1]),Path(sys.argv[2]))
    print(report["elapsed_s"],report["windows"],report["passed"])
    raise SystemExit(0 if report["passed"] else 1)
