"""Independent ternary stress distribution for the bounded portfolio solver."""
from itertools import combinations
import json
from random import Random
from statistics import mean, median
from tools import search44


def replay(seed):
    rng = Random(seed)
    rows = []
    for _ in range(100):
        items = [dict(index=i,size_bytes=rng.randint(5,20)) for i in range(10)]
        values = [rng.randint(3,18) for i in range(10)]
        triples = rng.sample(list(combinations(range(10),3)),4)
        limit = rng.randint(30,60)
        def score(g):
            ids = {x["index"] for x in g}
            return sum(values[i] for i in ids)+35*sum(set(t)<=ids for t in triples)
        result = search44.case(items,limit,score)
        if not result["within_budget"] or result["evaluations"]>96:
            raise ValueError("Budget exceeded")
        rows.append(result)
    loss = [row["loss_pct"] for row in rows]
    return dict(optimal=loss.count(0),median=median(loss),mean=mean(loss),worst=max(loss),rows=rows)


if __name__=="__main__":
    print(json.dumps({k:replay(k) for k in [192204,192205]}))
