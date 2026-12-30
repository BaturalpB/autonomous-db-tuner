"""Measure PG16 index shapes on disjoint generated tables. No DDL is committed."""
import json
from math import ceil
import os
from statistics import median

from psycopg import sql
from index_lab import ddl, joint_cost
from size_calibration import classify, estimate_design, fit
from tools.release41 import fixture

DESIGNS = {
    "multi":dict(columns=["a","b"]),
    "text":dict(columns=["label"]),
    "include":dict(columns=["a"],include=["label"]),
    "partial":dict(columns=["a"],partial="active"),
}


def trial(db,shape,split,rep,cell):
    spec = DESIGNS[shape]
    group = {"train":0,"validation":1,"test":2}[split]
    n = 16000+rep*9000+group*2701+cell*307
    if split=="test":
        # New evaluation tables after the discovery run, distinct keys and lengths.
        n += 1913+41*cell
    repeat = (17+rep*3+group) if not cell%2 else n+1
    null_every = (5+group) if cell&2 else n+1
    width = (58 if cell&4 else 12)+rep*4+group*2
    if split=="test":
        repeat = repeat+7 if repeat<100 else n+1
        null_every = 6 if cell&2 else n+1
        width += 3
    table = f"confirm44_{shape}_{split}_{rep}_{cell}"
    item = dict(schema="public",table=table,**spec)
    with db.transaction(force_rollback=True):
        db.execute(sql.SQL("""CREATE TABLE public.{} AS
            SELECT CASE WHEN i%{}<>0 THEN i%{} END AS a, (i%13)::int AS b,
              CASE WHEN i%{}<>0 THEN lpad((i%{})::text,{},'z') END AS label,
              (i%{}<>0) AS active FROM generate_series(1,{}) i""").format(
              sql.Identifier(table),*map(sql.Literal,(null_every,repeat,null_every,repeat,width,
                                                      2+rep+group,n))))
        db.execute(sql.SQL("ANALYZE public.{}").format(sql.Identifier(table)))
        item["index"] = ddl(item).as_string(db)
        joint_cost(db,[],[item])
        key,_ = classify(db,item)
        db.execute(ddl(item,"physical44"))
        actual, = db.execute("SELECT pg_relation_size('public.physical44')").fetchone()
        return dict(table=table,rows=n,modulus=repeat,width=width,null_every=null_every,
                    split=split,shape=shape,bucket=key,raw=item["size_bytes"],actual=actual)


def errors(rows,key):
    values = sorted(100*abs(r[key]/r["actual"]-1) for r in rows)
    return dict(n=len(values),median=median(values),p95=values[ceil(.95*len(values))-1])


def evaluate(rows):
    if len({r["table"] for r in rows})!=len(rows):
        raise ValueError("Overlapping tables")
    factors,results = {},{}
    for shape in DESIGNS:
        train,valid,test = [[r for r in rows if r["shape"]==shape and r["split"]==part]
                            for part in ("train","validation","test")]
        mapping = {k:v for k,v in fit(train).items() if .1<=v<=3}
        if shape=="text":
            for key in {r["bucket"] for r in train if r["bucket"] and r["bucket"].startswith("44/text/0/")}:
                rates = [(r["actual"]-2*8192)/r["rows"] for r in train if r["bucket"]==key]
                if len(rates)>=3:
                    mapping.pop(key,None)
                    mapping["per_row/"+key] = median(rates)
        for r in valid+test:
            r["adjusted"] = estimate_design(r["raw"],r["bucket"],r["rows"],mapping)
        method = min(("raw","adjusted"),key=lambda k:(
            errors(valid,k)["median"],errors(valid,k)["p95"]))
        for r in test:
            r["estimate"] = r[method]
        score = errors(test,"estimate")
        passed = score["n"]>=20 and score["median"]<=15 and score["p95"]<=35
        if passed and method=="adjusted":
            factors.update(mapping)
        results[shape] = dict(raw=errors(test,"raw"),selected=method,score=score,passed=passed,
                              fallback=not passed,validation={k:errors(valid,k) for k in ("raw","adjusted")})
    return dict(factors=factors,classes=results,rows=rows,
                passed=all(r["passed"] for r in results.values()))


def run(dsn, repeats=(3,1,3),cells=8):
    with fixture(dsn,"sales") as (_,_,db,_):
        rows = [trial(db,shape,split,i,c) for split,count in zip(
                ("train","validation","test"),repeats,strict=True)
                for shape in DESIGNS for i in range(count) for c in range(cells)]
    return evaluate(rows)


if __name__=="__main__":
    print(json.dumps(run(os.environ["LAB_A"]),indent=2,allow_nan=False))
