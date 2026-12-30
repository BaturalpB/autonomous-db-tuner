"""Disposable API test. Alternate fresh interpreter order on the same PG fixture."""
import json
import os
from pathlib import Path
import secrets
from statistics import median
import subprocess
import sys
from time import perf_counter
from tools.release41 import fixture


def worker(root):
    sys.path.insert(0, str(Path(root).resolve()))
    from fastapi.testclient import TestClient
    from monitor_api import app
    from monitor import inventory, sample
    from live_advisor import advise
    token = secrets.token_hex()
    os.environ.update(TUNER_PROFILES='{"sales":"TUNER_TARGET_LAB"}', TUNER_MONITOR_TOKEN=token)
    with TestClient(app) as client:
        client.headers["Authorization"] = "Bearer " + token
        pool = app.state.pool
        with pool.session(app.state.targets["sales"]) as db:
            tables, edges = inventory(db)
            _, rows, meta = sample(db, full=True)
        if len(tables)!=501 or meta["eligible"]!=1006 or len(rows)!=1000:
            raise ValueError("Fixture drift")
        from live_advisor import __dict__ as advisor
        def cold():
            if "clear_analysis_cache" in advisor:
                advisor["clear_analysis_cache"]()
        cold()
        start = perf_counter()
        response = client.get("/profiles/sales?full=true")
        ms = (perf_counter()-start)*1000
        response.raise_for_status()
        doc = response.json()
        cold()
        start = perf_counter()
        output = advise(tables,edges,rows)
        analysis = (perf_counter()-start)*1000
        import hashlib
        result = dict(ms=ms, status=doc["status"], active=pool.active, analysis_ms=analysis,
                      sampled=(doc["coverage"] or {}).get("sampled"), warnings=doc["warnings"],
                      digest=hashlib.sha256(json.dumps(output,sort_keys=True).encode()).hexdigest())
        print(json.dumps(result))


def summarize(rows):
    report = {}
    for shape in ("short","wide"):
        old,new = [[x for x in rows if x["scenario"]==shape and x["version"]==v]
                   for v in ("before","after")]
        if len(old)!=len(new) or len(new)<3:
            raise ValueError("Not enough pairs")
        before, after = [median(r["analysis_ms"] for r in group) for group in (old,new)]
        gain = 100*(1-after/before)
        elapsed = median(r["ms"] for r in new)
        complete = all(r["status"]=="sampled" and r["sampled"]==1000 for r in new)
        valid = all(r["active"]==0 for r in old+new) and len({r["digest"] for r in old+new})==1
        report[shape] = dict(before_ms=before, after_ms=after, gain=gain, api_ms=elapsed,
                              passed=valid and complete and (elapsed<=1000 if shape=="short" else gain>=30))
    return dict(rows=rows,metrics=report,passed=all(r["passed"] for r in report.values()))


def run(baseline):
    rows = []
    for scenario in ("short","wide"):
        with fixture(os.environ["LAB_A"],"sales") as (_,reader,db,_):
            env = dict(os.environ,TUNER_TARGET_LAB=reader)
            db.execute(";".join(f"CREATE TABLE sales.tab{i}(id int)" for i in range(500)))
            for i in range(1,1002):
                fields = ["id"]*i if scenario=="wide" else [
                    "id" if c=="1" else "customer" for c in format(i,"010b")]
                db.execute("SELECT "+",".join(fields)+" FROM sales.events LIMIT 0").fetchall()
            paths = [("before",baseline),("after",".")]
            for k in range(4):
                for version,path in paths[::1 if k%2==0 else -1]:
                    data = subprocess.check_output(
                        [sys.executable,"-m","tools.stress419","worker",path],env=env)
                    rows.append(dict(scenario=scenario,version=version,**json.loads(data)))
    return summarize(rows)


if __name__=="__main__":
    if sys.argv[1]=="worker":
        worker(sys.argv[2])
    else:
        result = run(sys.argv[1])
        print(json.dumps(result,indent=2))
        raise SystemExit(0 if result["passed"] else 1)
