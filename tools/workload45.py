"""Synthetic, offline PG16 lab. Fixed SQL only. No user queries or persistent indexes."""
import itertools
import json
import os
import sys
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from time import perf_counter

from sqlglot import exp
from live_advisor import advise, fingerprint, parse_select
from analysis_cache import clear_analysis_cache
from simulator import explain, runtime, gain
from index_lab import joint_cost
from planner_eval import vector
from size_calibration import apply_size
from tools.release41 import fixture

ROOT = Path(__file__).resolve().parents[1]
FACTORS = json.loads((ROOT/"evidence44/storage.json").read_text())["factors"]
BUDGET = dict(bytes=5*1024**2, plans=96, search="fixed-binary-45.1", factors=FACTORS)
WINDOWS = dict(train=range(3), selection=range(3,5), test=range(5,8))
PROFILES = ("narrow","wide","batch","ingest")
KINDS = ("filter","group","join","sort","triple")
EXPRESSIONS = ("f.body","upper(f.body)","translate(f.body,'acd','xyz')",
               "replace(f.body,'ab','x')","regexp_replace(f.body,'[a-z]+','x','g')")


def digest(obj):
    return sha256(json.dumps(obj,sort_keys=True,allow_nan=False).encode()).hexdigest()


def template(query):
    tree = parse_select(query)
    for table in tree.find_all(exp.Table):
        table.set("db",None)
    return fingerprint(tree)


def schema_name(split, profile):
    return "lab45_"+split+"_"+PROFILES[profile]


def cases(split, window, profile):
    schema = schema_name(split,profile)
    agg = dict(train="sum",selection="max",test="avg")[split]
    phase = list(WINDOWS[split]).index(window)
    n = (8500,12000,16500,13500)[profile]+phase*500
    width = (4,12,6,8)[profile]
    for group,kind in enumerate(KINDS):
        for op,expr in enumerate(EXPRESSIONS):
            bucket = (op+2*group+phase+profile)%5
            cutoff = (1,7,120,510,895)[bucket]
            cols = "abc" if kind=="triple" else "a"
            field = f"{agg}(length({expr}))"
            src = f"{schema}.facts f"
            where = f"f.a < {cutoff}"
            if kind=="group":
                field = "f.b, "+field
                where += " GROUP BY f.b"
            elif kind=="join":
                src += f" JOIN {schema}.dim d ON f.b=d.id"
                field = "d.zone, "+field
                where += " GROUP BY d.zone"
            elif kind=="sort":
                field = f"{agg}(length({expr})) AS value, f.c"
                where += " GROUP BY f.c ORDER BY value DESC"
            elif kind=="triple":
                where = f"f.a < {40+bucket*43} AND f.b={op} AND f.c={phase}"
            query = f"SELECT {field} FROM {src} WHERE {where}"
            family = template(query)
            key = dict(lineage="pg45/"+schema,schema=schema,version=1,window=window,
                       family=family,columns=cols)
            yield query,dict(**key,id=digest(key),split=split,kind=kind,op=op,rows=n,
                             width=width*8,calls=50+10*((group*3+op+profile+phase)%7),
                             writes=(1,12,2,300)[profile],budget=digest(BUDGET))


def manifest(split):
    return [r for window in WINDOWS[split] for p in range(4)
            for _,r in cases(split,window,p)]


def create(db, row):
    schema,n = row["schema"],row["rows"]
    # Called only with locally generated constants from cases().
    db.execute(f"CREATE SCHEMA {schema}")
    db.execute(f"""CREATE TABLE {schema}.facts AS SELECT i rid,
        (i*137)%1000 a,(i*17+i/31)%11 b,(i*23+i/89)%13 c,
        repeat('abcdxyz0',{row['width']//8}) body FROM generate_series(1,{n}) i""")
    db.execute(f"CREATE TABLE {schema}.dim AS SELECT i id, i%4 zone FROM generate_series(0,10) i")
    db.execute(f"ALTER TABLE {schema}.dim ADD PRIMARY KEY(id)")
    for name in ("dim","facts"):
        db.execute(f"ANALYZE {schema}.{name}")


def elapsed(start):
    return (perf_counter()-start)*1000


def observe(db, query, row):
    schema = row["schema"]
    tables = {(schema,"facts"):dict(columns=["rid","a","b","c","body"],indexes=[]),
              (schema,"dim"):dict(columns=["id","zone"],indexes=[["id"]])}
    lag = runtime(db,query,samples=3)
    clear_analysis_cache()
    start = perf_counter()
    def suggest():
        return advise(tables,[],[(1,query,row["calls"],lag*row["calls"])])
    result = suggest()
    cold = elapsed(start)
    start = perf_counter()
    warm_result = suggest()
    warm = elapsed(start)
    singles = {s["columns"][0] for s in result["suggestions"]
               if s["table"]=="facts" and len(s["columns"])==1}
    if (warm_result!=result or not set(row["columns"])<=singles
            or result["skipped"]):
        raise ValueError("Unresolved lab design")
    start = perf_counter()
    plan = explain(db,query)
    items = [dict(schema=schema,table="facts",columns=[col],
                  index=f"CREATE INDEX ON {schema}.facts ({col})") for col in row["columns"]]
    after, = joint_cost(db,[query],items)
    for item in items:
        apply_size(db,item,FACTORS)
    plan_ms = elapsed(start)
    row.update(resolved=bool(result["coverage"]["resolved"]),x=vector(plan),lag_ms=lag,cost=plan["Total Cost"],plans=2,
               projected_pct=gain(plan["Total Cost"],after),
               estimated_bytes=sum(i["size_bytes"] for i in items),
               cold_ms=cold,warm_ms=warm,plan_ms=plan_ms,outcomes={})


def subsets(cols):
    return ["".join(keys) for k in range(len(cols)+1) for keys in itertools.combinations(cols,k)]


def trial(db, schema, cols, workload):
    with db.transaction(force_rollback=True):
        start = perf_counter()
        for col in cols:
            db.execute(f"CREATE INDEX trial_{col} ON {schema}.facts ({col})")
        build = elapsed(start) if cols else 0
        size = sum(db.execute("SELECT pg_relation_size(%s::regclass)",
                              (f"{schema}.trial_{col}",)).fetchone()[0] for col in cols)
        for query,row in workload:
            if set(cols)<=set(row["columns"]):
                read = runtime(db,query,samples=3)
                row["outcomes"][cols or "-"] = dict(ms=read,bytes=size,build_ms=build)
                if not cols:
                    row["actual_ms"] = read
        write = runtime(db,f"INSERT INTO {schema}.facts SELECT -i,i,i%11,i%13,"
                        f"repeat('abcdxyz0',{workload[0][1]['width']//8}) "
                        "FROM generate_series(1,32) i",rollback=True,samples=5)
        for _,row in workload:
            if (cols or "-") in row["outcomes"]:
                row["outcomes"][cols or "-"]["write_ms"] = write


def now():
    return datetime.now(timezone.utc).isoformat()


def collect(db,split,window,profile):
    records = list(cases(split,window,profile))
    schema = records[0][1]["schema"]
    # The outer rollback isolates windows, inner savepoints remove each trial.
    with db.transaction(force_rollback=True):
        db.execute("SET LOCAL max_parallel_workers_per_gather=0")
        db.execute("SET LOCAL jit=off")
        create(db,records[0][1])
        start = now()
        for query,row in records:
            observe(db,query,row)
        boundary = now()
        arms = subsets("abc")
        if (window+profile)%2:
            arms.reverse()
        for cols in arms:
            trial(db,schema,cols,records)
        finish = now()
    return [dict(row,start=start,boundary=boundary,finish=finish) for _,row in records]


def run(splits):
    with fixture(os.environ["LAB_A"],"sales") as (_,_,db,_):
        if not 160000<=db.info.server_version<170000:
            raise ValueError("PG16 required")
        return {s:[row for w in WINDOWS[s] for p in range(4) for row in collect(db,s,w,p)]
                for s in splits}


if __name__=="__main__":
    if sys.argv[1:]==["development"]:
        print(json.dumps(run(["train","selection"]),allow_nan=False))
    else:
        raise SystemExit("Use development. Final collection requires tools.evaluate45.")
