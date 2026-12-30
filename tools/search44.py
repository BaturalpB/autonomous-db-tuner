"""Compare bounded joint search with an independent bitmask reference."""
from itertools import combinations
import json
import os
from random import Random
from statistics import median

from index_lab import ddl, joint_cost, validate
from portfolio import choose
from tools.release41 import fixture


def case(items,capacity,evaluate):
    cache = {():0.}
    def score(group):
        key = tuple(x["index"] for x in group)
        if key not in cache:
            cache[key] = evaluate(group)
        return cache[key]
    reference = (0.,0)
    for mask in range(1,1<<len(items)):
        group = [x for i,x in enumerate(items) if (1<<i)&mask]
        size = sum(x["size_bytes"] for x in group)
        if size<=capacity:
            reference = max(reference,(score(group),-size))
    exact = choose(items,capacity,score,exact_limit=8) if len(items)<=8 else None
    approx = choose(items,capacity,score,exact_limit=0,max_evaluations=96)
    best = reference[0]
    return dict(n=len(items),capacity=capacity,optimum=best,used=-reference[1],
                exact_match=(exact["objective"],-exact["used_bytes"])==reference if exact else None,
                evaluations=approx["evaluations"],approx=approx["objective"],
                within_budget=approx["used_bytes"]<=capacity,
                loss_pct=100*(best-approx["objective"])/best if best else None)


def synthetic(count,seed=4407):
    rng = Random(seed)
    results = []
    for trial in range(count):
        n = 8+2*(trial%2)
        items = [dict(index=i,size_bytes=rng.randint(4,25),
                      cover=set(rng.sample(range(30),rng.randint(1,10)))) for i in range(n)]
        weights = [rng.randint(1,9) for _ in range(30)]
        bonus = {pair:rng.randint(15,90) for pair in rng.sample(list(combinations(range(n),2)),4)}
        def value(group):
            hits = set().union(*(x["cover"] for x in group))
            both = sum(bonus.get(pair,0) for pair in combinations((x["index"] for x in group),2))
            return sum(weights[i] for i in hits)+both
        results.append(case(items,0 if trial%40==0 else rng.randint(24,72),value))
    return results


def physical(dsn):
    with fixture(dsn,"sales") as (_,_,db,queries):
        items = []
        for cols in (["id"],["customer"],["state"],["day"],["customer","state"],
                     ["state","day"],["state","customer"]):
            row = dict(schema="sales",table="events",columns=cols)
            row["index"] = ddl(row).as_string(db)
            joint_cost(db,[],[row])
            items.append(row)
        base = sum(joint_cost(db,queries,[]))
        def benefit(group):
            return base-sum(joint_cost(db,queries,group))
        outcome = case(items,sum(x["size_bytes"] for x in items)//3,benefit)
        # Force underestimation to exercise the mandatory physical veto.
        guard = validate(db,[dict(sql=queries[1])],500000,5,factors={"sparse":.2})
        remaining, = db.execute("SELECT count(*) FROM pg_indexes WHERE schemaname='sales'").fetchone()
        return dict(search=outcome,estimated=guard["used_bytes"],actual=guard["after"]["index_bytes"],
                    budget=guard["capacity"],reason=guard["rejection"],remaining=remaining,
                    blocked=bool(guard["selected"]) and not guard["physically_verified"]
                    and not guard["within_real_budget"] and not remaining and not guard["review"]["applied"])


def run(dsn,count=200):
    rows = synthetic(count)
    check = synthetic(count,4479)
    pg = physical(dsn)
    valid = [r["loss_pct"] for r in rows if r["loss_pct"] is not None]
    other = [r["loss_pct"] for r in check if r["loss_pct"] is not None]
    combined = rows+check+[pg["search"]]
    passed = (all(r["exact_match"] is not False and r["within_budget"] and r["evaluations"]<=96
                  for r in combined) and median(valid)<=5 and median(other)<=5 and pg["blocked"])
    return dict(cases=rows,confirmation=check,confirmation_seed=4479,confirmation_median=median(other),seed=4407,zero=len(rows)-len(valid),median_loss=median(valid),
                max_loss=max(valid),nonoptimal=sum(x>0 for x in valid),postgres=pg,passed=passed)


if __name__=="__main__":
    results = run(os.environ["LAB_A"])
    print(json.dumps(results,indent=2))
    raise SystemExit(0 if results["passed"] else 1)
