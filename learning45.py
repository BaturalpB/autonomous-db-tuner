"""Cost conversion, training-only estimators and paired workload-level inference."""
from collections import defaultdict
from math import isfinite
from statistics import median, fmean

import numpy as np
from sklearn.ensemble import RandomForestRegressor
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

import planner_eval
from external_validation import metrics

FEATURES = planner_eval.FIELDS+("table_rows","payload_width")+tuple(
    f"expression_bytes_{i}" for i in range(5))
BASELINES = ("median","cost_ms","previous","lag_ms")
MODELS = ("ridge","forest")


def design(rows):
    # Static planner estimate of rows reaching the CPU-intensive SQL expression.
    output = []
    for r in rows:
        x = r["x"]
        if (len(x)!=len(planner_eval.FIELDS) or r["op"] not in range(5)
                or not all(map(isfinite,[*x,r["width"],r["rows"]]))):
            raise ValueError("Unknown or invalid features")
        output.append(x+[r["rows"],r["width"]]+
                      [r["width"]*x[-1]*int(r["op"]==i) for i in range(5)])
    return output


def fit(train,selection):
    previous,info = planner_eval.fit(train,selection)
    y = [r["actual_ms"] for r in train]
    cost = [r["cost"] for r in train]
    scale = sum(c*t for c,t in zip(cost,y,strict=True))/sum(c*c for c in cost)
    estimators = dict(ridge=make_pipeline(StandardScaler(),Ridge(alpha=1)),
                      forest=RandomForestRegressor(n_estimators=100,random_state=45,n_jobs=1))
    x = design(train)
    for model in estimators.values():
        model.fit(x,y)
    bundle = (median(y),scale,previous[1],estimators)
    scores = evaluate(predict(bundle,selection))
    winner = min(MODELS,key=lambda k:(scores[k]["mae_ms"],scores[k]["rmse_ms"]))
    return bundle,dict(selected=winner,previous=info["selected"],median=median(y),scale=scale,
                       features=list(FEATURES),validation=scores)


def predict(bundle,rows):
    center,scale,old,estimators = bundle
    x = design(rows)
    result = [dict(r,previous=r["predicted_ms"],median=center,cost_ms=r["cost"]*scale)
              for r in planner_eval.predict(old,rows,center)]
    for k,model in estimators.items():
        for r,value in zip(result,model.predict(x),strict=True):
            if not isfinite(value):
                raise ValueError("Invalid prediction")
            r[k] = max(0.,float(value))
    return result


def evaluate(rows):
    return {k:metrics(rows,k) for k in BASELINES+MODELS}


def accepted(scores,key):
    return (scores[key]["mae_ms"]<=.8*scores["median"]["mae_ms"]
            and (scores[key]["r2"] or 0)>0)


def route(allowed, supported, lag):
    if allowed and supported:
        return "model"
    return "observed" if lag is not None and 0<lag<float("inf") else "plan"


def source(row,allowed,limits,rank_passed):
    supported = (row["kind"] in allowed and all(
        lo<=row[field]<=hi for field,(lo,hi) in limits.items()))
    return route(rank_passed,supported,row.get("lag_ms"))


def blocks(rows):
    result = defaultdict(list)
    for i,r in enumerate(rows):
        result[r["schema"],r["window"]].append(i)
    return result


def paired(cells):
    names = sorted({s for s,w in cells})
    times = sorted({w for s,w in cells})
    if min(len(names),len(times))<2 or len(cells)!=len(names)*len(times):
        raise ValueError("Incomplete crossed design")
    x = np.array([[cells[s,w] for w in times] for s in names])
    if not np.isfinite(x).all():
        raise ValueError("Non-finite difference")
    rng = np.random.default_rng(4505)
    a = rng.integers(len(names),size=(2000,len(names),1))
    b = rng.integers(len(times),size=(2000,1,len(times)))
    lo,hi = np.quantile(x[a,b].mean(axis=(1,2)),[.025,.975])
    return dict(mean=float(x.mean()),low=float(lo),high=float(hi))


def share(rows,key):
    # Identical tie-breaking by decision identity for all scoring methods.
    order = sorted(rows,key=lambda r:(-r["calls"]*r[key],r["id"]))
    mass = [r["calls"]*r["actual_ms"] for r in order]
    return 100*sum(mass[:len(rows)//5])/sum(mass)


def ranking(rows,selected):
    groups = blocks(rows)
    methods = BASELINES+MODELS+("actual_ms",)
    cells = {k:{key:share([rows[i] for i in idx],k) for key,idx in groups.items()} for k in methods}
    delta = paired({cell:v-cells["cost_ms"][cell] for cell,v in cells[selected].items()})
    return dict(block_pct={k:fmean(v.values()) for k,v in cells.items()},
                pooled_pct={k:share(rows,k) for k in methods},delta_pp=delta,
                passed=delta["mean"]>=2 and delta["low"]>0)
