"""Run as python -m tools.storage42 on an idle disposable PostgreSQL cluster."""
from contextlib import ExitStack
import json
import os
from statistics import median

import psycopg

from demo.seed import seed
from index_lab import joint_cost, ddl
from mixed_bench import MIX, phase
from shadow import review
from size_calibration import bucket, fit, calibrated
from tools.release41 import fixture


def sizes(db):
    records = []
    with db.transaction(force_rollback=True):
        for split,counts in (("train",(20000,40000,80000)),("test",(30000,60000))):
            for n in counts:
                for modulus in (50,n//10,n):
                    table = f"size_{n}_{modulus}"
                    db.execute(f"CREATE TABLE public.{table} AS SELECT i%{modulus} AS k FROM generate_series(1,{n}) i")
                    db.execute(f"ANALYZE public.{table}")
                    distinct, = db.execute("""SELECT n_distinct FROM pg_stats
                        WHERE schemaname='public' AND tablename=%s AND attname='k'""",(table,)).fetchone()
                    item = dict(schema="public",table=table,columns=["k"])
                    item["index"] = ddl(item).as_string(db)
                    joint_cost(db,[],[item])
                    db.execute(ddl(item,table+"_idx"))
                    actual, = db.execute("SELECT pg_relation_size(%s::regclass)",("public."+table+"_idx",)).fetchone()
                    records.append(dict(split=split,table=table,bucket=bucket(n,distinct),
                                        raw=item["size_bytes"],actual=actual))
    factors = fit([x for x in records if x["split"]=="train"])
    test = [x for x in records if x["split"]=="test"]
    for x in test:
        x["estimate"] = calibrated(x["raw"],x["bucket"],factors)
    raw,new = [median(abs(x[k]/x["actual"]-1)*100 for x in test) for k in ("raw","estimate")]
    return dict(factors=factors, sizes=records, raw_mdape=raw, calibrated_mdape=new, improved=new<raw)


def comparison(rows,profile):
    arms = []
    for indexed in (False,True):
        subset = [r for r in rows if r["indexed"]==indexed and r["profile"]==profile]
        arm = {k:median(r[k] for r in subset) for k in ("tps","wal_bytes","index_bytes")}
        arm.update({op+"_p95_ms":median(r[op+"_ms"]["p95"] for r in subset)
                    for op in ("read","write","insert","update","delete")})
        arm["weighted_read_ms"] = median(r["read_total_ms"] for r in subset)
        arms.append(arm)
    before,after = arms
    gate = review(before,after,max(r["index_bytes"] for r in subset),5*1024**2,committed=True)
    for op in ("insert","update","delete"):
        field = op+"_p95_ms"
        if min(r[op+"_ms"]["n"] for r in rows if r["profile"]==profile) < 20:
            gate["reasons"].append("small_sample_"+op)
        elif after[field] > 1.10*before[field]:
            gate["reasons"].append("regression_"+op)
    if gate["reasons"]:
        gate["decision"] = "abstain"
    if after["tps"] < before["tps"]:
        gate.update(decision="abstain")
        gate["reasons"].append("lower_tps")
    return dict(before=before,after=after,review=gate)


def run(dsn, pairs=4, batches=10):
    with fixture(dsn,"sales") as (_,_,db,_), ExitStack() as stack:
        calibration = sizes(db)
        workers = [stack.enter_context(psycopg.connect(dsn,dbname=db.info.dbname,autocommit=True,
                                                       prepare_threshold=None)) for _ in range(4)]
        for conn in [db,*workers]:
            conn.execute("SET search_path=tuner_v03,public")
            conn.execute("SET statement_timeout='30s'")
            conn.execute("SET synchronous_commit=on")
        seed(db)
        rows = [phase(db,workers,profile,i,indexed,batches=batches) for i in range(pairs) for profile in MIX
                for indexed in (bool(i%2),not i%2)]
    return dict(**calibration,batches=batches,runs=rows,profiles={p:comparison(rows,p) for p in MIX},
                passed=pairs>=4 and pairs%2==0 and calibration["improved"] and
                all(r["wal_bytes"]>0 and r["all_ms"]["n"]==400*batches for r in rows))


if __name__ == "__main__":
    result = run(os.environ["LAB_A"])
    print(json.dumps(result,indent=2))
    raise SystemExit(0 if result["passed"] else 1)
