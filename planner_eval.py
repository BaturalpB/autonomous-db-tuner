"""Frozen planner selection and held-out workload ranking, no live actions."""
from math import ceil, isfinite
from statistics import median, fmean
from hashlib import sha256
import json

import numpy as np
from sklearn.ensemble import RandomForestRegressor
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from agent_eval import evaluate
from external_validation import metrics
from ml_predictor import features
from shadow import rank


# Explicit allow-list, including no ANALYZE instrumentation.
FIELDS = ("plan_depth","total_cost","startup_cost","plan_rows","plan_width","has_seq_scan",
          "has_index_scan","has_sort","has_join","has_aggregate","node_count","max_rows")


def vector(plan):
    data = features(plan)
    return [data[name] for name in FIELDS]


def check_splits(*splits):
    schemas, families = set(), set()
    for part in splits:
        names = {r["schema"] for r in part}
        kinds = {r["family"] for r in part}
        if not names or schemas & names or families & kinds:
            raise ValueError("Missing or overlapping split")
        for r in part:
            x = r["x"]
            if len(x)!=len(FIELDS) or not all(map(isfinite,x)) or not 0 < r["actual_ms"] < float("inf"):
                raise ValueError("Invalid sample")
        schemas.update(names)
        families.update(kinds)


def fit(train, validation):
    check_splits(train,validation)
    x = [r["x"] for r in train]
    y = [r["actual_ms"] for r in train]
    candidates = {"ridge":make_pipeline(StandardScaler(),Ridge(alpha=1)),
                  "forest":RandomForestRegressor(n_estimators=100,random_state=42,n_jobs=1)}
    scores = {}
    for label,model in candidates.items():
        model.fit(x,y)
        scores[label] = metrics(predict(model,validation,median(y)),"predicted_ms")
    label = min(scores,key=lambda k:(scores[k]["mae_ms"],scores[k]["rmse_ms"]))
    fingerprint = sha256(json.dumps([train,validation],sort_keys=True).encode()).hexdigest()
    return (list(FIELDS),candidates[label]), dict(selected=label,validation=scores,
                                                training_median=median(y),fit_sha256=fingerprint)


def predict(model, rows, baseline):
    values = model.predict([r["x"] for r in rows])
    if not np.isfinite(values).all():
        raise ValueError("Non-finite prediction")
    return [dict(row,predicted_ms=max(0,float(y)),baseline_ms=baseline)
            for row,y in zip(rows,values,strict=True)]


def ranking(rows):
    count = ceil(len(rows)/5)
    def ordered(key):
        return rank((i,r["calls"],r[key]) for i,r in enumerate(rows))
    actual = dict(ordered("actual_ms"))
    total = sum(actual.values())
    result = {}
    for key in ("predicted_ms","cost","actual_ms"):
        first = [i for i,_ in ordered(key)[:count]]
        result[key] = dict(top=first,share=sum(actual[i] for i in first)/total)
    return result


def score_model(bundle, info, train, validation, test):
    check_splits(train,validation,test)
    if list(FIELDS)!=bundle[0]:
        raise ValueError("Unexpected features")
    rows = predict(bundle[1],test,info["training_median"])
    groups = {"all":rows}
    for r in rows:
        groups.setdefault(r["schema"],[]).append(r)
    scores = {g:{k:metrics(v,k) for k in ("predicted_ms","baseline_ms")} for g,v in groups.items()}
    result = scores["all"]["predicted_ms"]
    passed = (len(groups)>=3 and len(rows)>=80 and (result["r2"] or 0)>0
              and result["mae_ms"]<scores["all"]["baseline_ms"]["mae_ms"])
    return dict(**info,fields=FIELDS,scores=scores,ranking=ranking(rows),passed=passed,rows=rows)


def policies(decisions):
    # Replay only training feedback. Holdout actions have no effect on subsequent choices.
    held = [r for r in decisions if r["cycle"]>=4]
    ids = {r["id"] for r in held}
    if len(ids)!=len(held) or ids.intersection(r["id"] for r in decisions if r["cycle"]<4):
        raise ValueError("Repeated holdout decision")
    results = evaluate(decisions)
    report = {}
    for method,runs in results.items():
        final = [run[-1] for run in runs]
        report[method] = {key:fmean(r[key] for r in final)
                          for key in ("reward","regret","positive_rate")}
        report[method]["seeds"] = final
    reference = max(report[k]["reward"] for k in ("no_op","priority"))
    better = [k for k in ("ucb1","epsilon_greedy") if report[k]["reward"] > reference]
    return dict(held=len(ids),methods=report,beats_references=better,applied=False)


def guarded(training, held):
    from agent_eval import score
    from bandit_agent import Context

    def eligible(r):
        return r["projected_pct"] >= 50 and 0 < r["estimated_bytes"] <= 5*1024**2

    def observation(r,action):
        feedback,gap = score(Context(**r["context"]),action,r["outcomes"])
        return feedback.reward(),gap

    if (not held or any(r["cycle"]>=4 for r in training) or any(r["cycle"]<4 for r in held)
            or len({r["id"] for r in training+held})!=len(training)+len(held)):
        raise ValueError("Invalid time split")
    values = [observation(r,"add_index")[0] for r in training if eligible(r)]
    enabled = len(values)>=10 and fmean(values)>0
    results = {}
    for policy in ("no_op","priority","guarded"):
        choices = ["add_index" if policy=="priority" or
                   (policy=="guarded" and enabled and eligible(r)) else "no_op" for r in held]
        rewards,gaps = zip(*(observation(r,a) for r,a in zip(held,choices,strict=True)))
        results[policy] = dict(actions=choices,reward=fmean(rewards),regret=fmean(gaps))
    best = max(results[k]["reward"] for k in ("no_op","priority"))
    return dict(methods=results,train_support=len(values),enabled=enabled,applied=False,
                beats_references=len(held)>=60 and results["guarded"]["reward"]>best,
                training=training,held=held)


# This is a within-family calibration study, separate from schema holdout above.
FAMILIES = ("lookup","join","group","rank","anti")
LOW_CV = .10


def family_metrics(rows, key):
    actual = np.array([r["actual_ms"] for r in rows])
    if not rows or not np.isfinite(actual).all() or min(actual)<=0:
        raise ValueError("Invalid durations")
    errors = sorted(abs(r[key]-r["actual_ms"]) for r in rows)
    if not all(map(isfinite,errors)):
        raise ValueError("Invalid predictions")
    cv = float(np.std(actual)/np.mean(actual))
    return dict(n=len(rows),cv=cv,mae_ms=fmean(errors),p95_ms=errors[ceil(.95*len(rows))-1],
                r2=metrics(rows,key)["r2"] if cv>=LOW_CV else None)


def family_estimate(models, family, x, cost):
    if family not in FAMILIES or family not in models:
        if not isfinite(cost) or cost<0:
            raise ValueError("Invalid planner cost")
        return dict(source="plan",cost=cost,predicted_ms=None)
    model = models[family]
    value = float(model.predict([x])[0])
    if not isfinite(value):
        raise ValueError("Invalid estimate")
    return dict(source="local",cost=cost,predicted_ms=max(0,value))


def calibrate(train, validation):
    from sklearn.dummy import DummyRegressor
    models, report = {}, {}
    for name in FAMILIES:
        fit_rows, held = [[r for r in part if r["family"]==name] for part in (train,validation)]
        x = [r["x"] for r in fit_rows]
        y = [r["actual_ms"] for r in fit_rows]
        methods = dict(median=DummyRegressor(strategy="median"),
                       ridge=make_pipeline(StandardScaler(),Ridge(alpha=1)),
                       forest=RandomForestRegressor(n_estimators=64,random_state=42,n_jobs=1))
        scores = {}
        for k,model in methods.items():
            model.fit(x,y)
            scores[k] = family_metrics(predict(model,held,median(y)),"predicted_ms")
        best = min(scores,key=lambda k:(scores[k]["mae_ms"],scores[k]["p95_ms"]))
        models[name] = methods[best]
        report[name] = dict(selected=best,validation=scores,median=median(y))
    return models,report


def study(train,validation,test):
    seen = set()
    for part in (train,validation,test):
        if set(r["family"] for r in part)!=set(FAMILIES):
            raise ValueError("Missing family")
        for r in part:
            key = r["family"],r["k"]
            if key in seen:
                raise ValueError("Repeated family and parameter")
            seen.add(key)
    models,report = calibrate(train,validation)
    scored = []
    for r in test:
        name = r["family"]
        result = family_estimate(models,name,r["x"],r["cost"])
        scored.append(dict(r,local_ms=result["predicted_ms"],median_ms=report[name]["median"]))
    for name,info in report.items():
        rows = [r for r in scored if r["family"]==name]
        info["test"] = {k:family_metrics(rows,k) for k in ("global_ms","median_ms","local_ms")}
    return dict(families=report,train=train,validation=validation,test=scored,low_cv=LOW_CV,
                fallback=family_estimate(models,"unknown",[],100),promoted=False)
