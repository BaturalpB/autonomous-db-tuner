"""Synthetic, time-ordered PostgreSQL holdout. Only creates objects inside fixture()."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys

import joblib

from bandit_agent import Context
from index_lab import joint_cost
from simulator import gain
from planner_eval import fit, policies, score_model, vector
from simulator import explain, runtime
from tools.release41 import fixture

# Schema, fact table, row count, key cardinality and bytes of padding.
DESIGN = {"train":[("commerce","orders",20000,700,20),("network","packets",80000,2000,96)],
          "validation":[("library","loans",45000,900,32)],
          "test":[("freight","shipments",60000,3000,72),("metering","readings",32000,400,44)]}
QUERIES = {
    "train":[
        "SELECT * FROM {t} WHERE id={i}",
        "SELECT sum(amount) FROM {t} WHERE segment={k}",
        "SELECT segment,count(*) FROM {t} WHERE amount<{v} GROUP BY segment",
        "SELECT * FROM {t} WHERE amount<{v} ORDER BY amount,id"],
    "validation":[
        "SELECT amount FROM {t} WHERE id IN ({i},{i}+1)",
        "SELECT max(amount) FROM {t} WHERE segment={k} AND amount>3",
        "SELECT segment,min(id) FROM {t} WHERE amount>={v} GROUP BY segment",
        "SELECT id,amount FROM {t} WHERE amount>{v} ORDER BY amount DESC"],
    "test":[
        "SELECT segment FROM {t} WHERE id BETWEEN {i} AND {i}+2",
        "SELECT avg(amount) FROM {t} WHERE segment={k}",
        "SELECT segment,sum(amount) FROM {t} WHERE amount BETWEEN 1 AND {v} GROUP BY segment",
        "SELECT id,segment,amount FROM {t} WHERE amount<={v} ORDER BY amount DESC,id"]
}


def collect(db, split, count=12, samples=3, *, preview=False):
    rows, decisions = [],[]
    for pos,(schema,table,n,keys,width) in enumerate(DESIGN[split]):
        t = schema+"."+table
        db.execute(f"CREATE SCHEMA {schema}")
        db.execute(f"""CREATE TABLE {t} AS SELECT i id, (i*17)%{keys} AS segment,
                    (i*37+i/53)%1000 AS amount, repeat('x',{width}) AS payload
                    FROM generate_series(1,{n}) i""")
        db.execute(f"ALTER TABLE {t} ADD PRIMARY KEY (id)")
        db.execute(f"ANALYZE {t}")
        batch = []
        for family,template in enumerate(QUERIES[split]):
            for j in range(count):
                q = template.format(t=t,i=1+(j*991)%n,k=(j*31+1)%keys,v=30+j*77)
                batch.append((family,j,q))
        # Reverse the arm order on the second schema. Roll back both DDL and probe writes.
        arms = ["no_op","tune_config","add_index"]
        measurements = {}
        baseline_plans = []
        size = 0
        writes = {}
        for action in arms[::1 if pos==0 else -1]:
            with db.transaction(force_rollback=True):
                if action == "add_index":
                    db.execute(f"CREATE INDEX trial ON {t}(segment)")
                    size, = db.execute(f"SELECT pg_relation_size('{schema}.trial')").fetchone()
                elif action == "tune_config":
                    db.execute("SET LOCAL work_mem='16MB'")
                if action == "no_op":
                    baseline_plans = [explain(db,q) for _,_,q in batch]
                measurements[action] = [runtime(db,q,samples=samples) for _,_,q in batch]
                writes[action] = runtime(db,f"UPDATE {t} SET segment=segment+1 WHERE id BETWEEN 1 AND 64",
                                         rollback=True,samples=5)
        if preview:
            item = {"index":f"CREATE INDEX ON {t}(segment)"}
            costs = joint_cost(db,[q for _,_,q in batch],[item])
        for i,((family,j,_),plan) in enumerate(zip(batch,baseline_plans,strict=True)):
            before = measurements["no_op"][i]
            ident = f"{schema}-{family}-{j}"
            rows.append(dict(id=ident,schema=schema,family=QUERIES[split][family],x=vector(plan),
                             cost=plan["Total Cost"],actual_ms=before,calls=1+(j*7+family)%19))
            if split == "validation":
                continue
            ctx = Context(source="demo",cost=plan["Total Cost"],index_type="btree",
                          column_count_bucket="1")
            outcomes = {a:dict(before_ms=before,after_ms=measurements[a][i],
                               storage_penalty=min(1,size/(5*1024**2)) if a=="add_index" else 0,
                               write_overhead_penalty=min(1,max(0,writes[a]/writes["no_op"]-1)))
                        for a in arms}
            decisions.append(dict(id=ident,cycle=0 if split=="train" else 4,
                                  context=ctx.model_dump(),outcomes=outcomes,write_ms=writes,
                                  index_bytes=size))
            if preview:
                decisions[-1].update(projected_pct=gain(plan["Total Cost"],costs[i]),
                                     estimated_bytes=item["size_bytes"])
    return rows,decisions


def experiment(db, count=12, samples=3):
    db.execute("SET max_parallel_workers_per_gather=0")
    db.execute("SET work_mem='4MB'")
    db.execute("SET statement_timeout='30s'")
    train, early = collect(db,"train",count,samples)
    validation,_ = collect(db,"validation",count,samples)
    bundle,info = fit(train,validation)
    frozen = datetime.now(timezone.utc).isoformat()
    test, late = collect(db,"test",count,samples)
    evaluation = score_model(bundle,info,train,validation,test)
    agent = policies(early+late)
    return dict(frozen=frozen,postgres=db.info.server_version,train=train,validation=validation,
                model=evaluation,agent=agent,decisions=early+late,
                passed=evaluation["passed"] and agent["held"]>=60),bundle


DESIGN["challenge"] = [("courier","parcels",51000,1000,68),("energy","bills",39000,1100,28)]
QUERIES["challenge"] = [
    "SELECT amount FROM {t} WHERE id BETWEEN {i} AND {i}+7 ORDER BY id DESC",
    "SELECT min(amount),max(amount) FROM {t} WHERE segment IN ({k},{k}+1)",
    "SELECT segment,avg(amount) FROM {t} WHERE amount>{v} GROUP BY segment",
    "SELECT segment,id FROM {t} WHERE amount<{v} ORDER BY amount DESC,segment"]


def challenge(db, count=12):
    from planner_eval import guarded
    db.execute("SET max_parallel_workers_per_gather=0")
    db.execute("SET work_mem='4MB'")
    db.execute("SET statement_timeout='30s'")
    _,training = collect(db,"train",count,preview=True)
    _,held = collect(db,"challenge",count,preview=True)
    return guarded(training,held)


if __name__ == "__main__":
    with fixture(os.environ["LAB_A"],"sales") as (_,_,db,_):
        if sys.argv[1:] == ["--challenge"]:
            print(json.dumps(challenge(db),indent=2,allow_nan=False))
            raise SystemExit(0)
        result,bundle = experiment(db)
    if len(sys.argv)>1 and result["passed"]:
        with Path(sys.argv[1]).open("xb") as output:
            joblib.dump(bundle,output,compress=3)
    print(json.dumps(result,indent=2,allow_nan=False))
    raise SystemExit(0 if result["passed"] else 1)
