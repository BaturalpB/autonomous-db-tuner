"""Black-box portfolio replay. Solvers only get sizes, IDs and the scoring callback."""
import importlib.util
import json
from pathlib import Path
from statistics import mean, median
import sys

from portfolio import choose
from tools import search44

SEEDS = (4407,4479,441901,441902)


def alternative(method,items,cap,evaluate,*,exact_limit=6,max_evaluations=96):
    if exact_limit:
        return choose(items,cap,evaluate,exact_limit=exact_limit)
    scores = {():(0.,0)}
    def probe(indices):
        group = tuple(sorted(indices))
        if group not in scores and len(scores)<=max_evaluations:
            size = sum(items[i]["size_bytes"] for i in group)
            if size<=cap:
                scores[group] = evaluate([items[i] for i in group]), -size
        return group
    ids = range(len(items))
    if method=="capacity_dfs":
        # No admissible profit bound for arbitrary synergy. Prune only on size.
        def visit(group,start):
            for i in range(start,len(items)):
                if len(scores)>max_evaluations:
                    return
                child = probe((*group,i))
                if child in scores:
                    visit(child,i+1)
        visit((),0)
    else:
        parents = [()]
        while parents and len(scores)<=max_evaluations:
            children = {}
            for group in parents:
                for i in ids:
                    if i not in group:
                        child = probe((*group,i))
                        if child in scores:
                            delta = scores[child][0]-scores[group][0]
                            if method=="beam":
                                children[child] = scores[child]
                            elif delta>0:
                                children[child] = delta/items[i]["size_bytes"]
            parents = sorted(children,key=children.get,reverse=True)[:4 if method=="beam" else 1]
        if method in {"swap","local"}:
            current = max(scores,key=scores.get)
            while len(scores)<=max_evaluations:
                for i in current:
                    rest = tuple(j for j in current if j!=i)
                    if method=="local":
                        probe(rest)
                    for j in ids:
                        if j not in current:
                            probe((*rest,j))
                if method=="local":
                    for j in ids:
                        if j not in current:
                            probe((*current,j))
                best = max(scores,key=scores.get)
                if current==best:
                    break
                current = best
    score,negative_size = max(scores.values())
    return dict(evaluations=len(scores)-1,objective=score,used_bytes=-negative_size)


def stats(rows):
    loss = [x["loss_pct"] for x in rows if x["loss_pct"] is not None]
    hit = 100*loss.count(0)/len(loss)
    valid = all(x["within_budget"] and x["evaluations"]<=96 and x["exact_match"] is not False
                and x["approx"]<=x["optimum"] for x in rows)
    return dict(count=len(loss),zero=len(rows)-len(loss),optimal_pct=hit,median=median(loss),
                mean=mean(loss),worst=max(loss),evaluations=mean(x["evaluations"] for x in rows),
                passed=valid and hit>=90 and median(loss)<=2 and mean(loss)<=1.5 and max(loss)<=15)


def replay(root,seeds=SEEDS):
    spec = importlib.util.spec_from_file_location("prior",Path(root)/"portfolio.py")
    old = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(old)
    from functools import partial
    solvers = {method:partial(alternative,method) for method in
               ("capacity_dfs","greedy","swap","local","beam")}
    solvers.update(before=old.choose, after=choose)
    result = {}
    for seed in seeds:
        metrics,plans = {},{}
        for name,fn in solvers.items():
            def blind(items,cap,evaluate,**options):
                public = [dict(index=i,size_bytes=x["size_bytes"]) for i,x in enumerate(items)]
                def oracle(group):
                    return evaluate([items[x["index"]] for x in group])
                return fn(public,cap,oracle,**options)
            original = search44.choose
            try:
                search44.choose = blind
                rows = search44.synthetic(200, seed)
            finally:
                search44.choose = original
            metrics[name] = stats(rows)
            plans[name] = [[x["optimum"],x["approx"],x["evaluations"]] for x in rows]
        if any([x[0] for x in values]!=[x[0] for x in plans["before"]] for values in plans.values()):
            raise ValueError("Reference mismatch")
        result[str(seed)] = dict(metrics=metrics,plans=plans)
    return result


if __name__=="__main__":
    report = replay(sys.argv[1])
    print(json.dumps(report,indent=1))
    raise SystemExit(0 if all(r["metrics"]["after"]["passed"] for r in report.values()) else 1)
