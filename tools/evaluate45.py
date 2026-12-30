"""Pre-registered development, lock, collect and replay. Never applies decisions."""
from collections import Counter
from datetime import datetime
from functools import lru_cache
from math import isfinite
from pathlib import Path
from statistics import fmean, median
import json
import sys

import sklearn
import learning45 as ml
import policy45 as policy
from tools.workload45 import (ROOT, WINDOWS, BUDGET, KINDS, subsets, digest, template,
                              manifest, now, run)


@lru_cache
def history():
    from tools.manifest44 import generate
    from tools.holdout44 import corpus
    from tools.labels41 import CASES
    from tools.learning42 import QUERIES
    from external_validation import QUERIES as campus
    queries = [r["query"] for r in [*generate(),*corpus()]]
    queries.extend(q for _,q,_ in CASES)
    queries.extend(q.format(k=5) for q in campus.values())
    queries.extend(q.format(t="events",k=3,i=1,v=9) for group in QUERIES.values() for q in group)
    return frozenset(template(q) for q in queries)


@lru_cache
def expected(split):
    return manifest(split)


def check_design():
    seen = set(history())
    names = set()
    for split in WINDOWS:
        rows = expected(split)
        shapes = {r["family"] for r in rows}
        schemas = {r["schema"] for r in rows}
        if (len(shapes)!=25 or shapes & seen or len(schemas)!=4 or schemas & names
                or len({r["id"] for r in rows})!=len(WINDOWS[split])*100):
            raise ValueError("Template, schema or identity collision")
        seen.update(shapes)
        names.update(schemas)


def check_data(data):
    last = None
    for split in data:
        previous_part = last
        part = data[split]
        for r,definition in zip(part,expected(split),strict=True):
            if any(r[k]!=v for k,v in definition.items()):
                raise ValueError("Changed identity, order or budget")
            times = tuple(datetime.fromisoformat(r[k]) for k in ("start","boundary","finish"))
            if not times[0]<times[1]<times[2] or last and times!=last and times[0]<last[2]:
                raise ValueError("Non-causal windows")
            if previous_part and times[0]<previous_part[2]:
                raise ValueError("Overlapping partitions")
            last = times
            outcomes = r["outcomes"]
            if (set(outcomes)!={a or "-" for a in subsets(r["columns"])}
                    or r["actual_ms"]!=outcomes["-"]["ms"] or r["cost"]!=r["x"][1]
                    or not 0<r["lag_ms"]<float("inf") or r["plans"]!=2):
                raise ValueError("Incomplete or inconsistent outcomes")
            for arm,v in outcomes.items():
                if (not all(isfinite(x) for x in v.values()) or min(v["ms"],v["write_ms"])<=0
                        or (arm=="-" and (v["bytes"] or v["build_ms"]))
                        or (arm!="-" and min(v["bytes"],v["build_ms"])<=0)):
                    raise ValueError("Invalid measurement")
    ml.planner_eval.check_splits(*data.values())


def learn(train):
    enabled = policy.guarded(train,BUDGET)
    limits = {k:[min(r[k] for r in train),max(r[k] for r in train)]
              for k in ("writes","estimated_bytes","projected_pct")}
    states = {(m,s):policy.train(train,BUDGET,m,s) for m in policy.LEARNERS for s in policy.SEEDS}
    return states,enabled,limits


def replay(rows,learned):
    states,enabled,limits = learned
    reports = {}
    for method in policy.REFERENCES+policy.LEARNERS:
        runs = [policy.replay(rows,BUDGET,method,states.get((method,s)),s,enabled,limits)
                for s in policy.SEEDS]
        rewards = [fmean(v) for v in zip(*(r["rewards"] for r in runs),strict=True)]
        reports[method] = dict(reward=fmean(rewards),values=rewards,
                               seeds=[r["reward"] for r in runs],
                               actions=[sum(r["actions"]) for r in runs],
                               votes=[sum(v) for v in zip(*(r["actions"] for r in runs),strict=True)],
                               mean_net_ms=fmean(
                                   (r["calls"]*(r["actual_ms"]-o["ms"]-r["writes"]*
                                    (o["write_ms"]-r["outcomes"]["-"]["write_ms"])/32)
                                    -o["build_ms"]-o["bytes"]/1048576-r["cold_ms"]-r["plan_ms"])
                                   for trial in runs for r,a in zip(rows,trial["actions"],strict=True)
                                   for o in [r["outcomes"][r["columns"] if a else "-"]]),
                               reasons=dict(Counter(x for r in runs for x in r["reasons"])),
                               violations=sum(r["violations"] for r in runs),
                               regret=fmean(r["regret"] for r in runs)
                               if all(r["regret"] is not None for r in runs) else None)
    return reports


def freeze(dev):
    if list(dev)!=["train","selection"]:
        raise ValueError("Two ordered development sets required")
    check_design()
    check_data(dev)
    train,selection = dev.values()
    model,info = ml.fit(train,selection)
    learned = learn(train)
    results = replay(selection,learned)
    winner = max(policy.LEARNERS,key=lambda k:results[k]["reward"])
    sources = ["policy45.py","learning45.py","tools/workload45.py","tools/evaluate45.py",
               "PROTOCOL-v4.5.md","planner_eval.py","size_calibration.py"]
    lock = dict(development=digest(dev),test_design=digest(expected("test")),budget=BUDGET,
                sources={f:digest((ROOT/f).read_text(encoding="utf8")) for f in sources},
                prior_templates=len(history()),sklearn=sklearn.__version__,model=info,
                support={k:[min(r[k] for r in train),max(r[k] for r in train)]
                         for k in ("rows","width","cost")},seeds=list(policy.SEEDS),policy=winner,guarded=learned[1],limits=learned[2],
                selection_rewards={k:v["reward"] for k,v in results.items()})
    return lock,model,learned


def compare(rows,reports,winner):
    safe = [k for k in policy.REFERENCES if not reports[k]["violations"]]
    reference = max(safe,key=lambda k:reports[k]["reward"])
    groups = ml.blocks(rows)
    for name in policy.LEARNERS:
        report = reports[name]
        report["delta"] = {k:ml.paired({cell:fmean(report["values"][i]-reports[k]["values"][i]
                                                for i in idx) for cell,idx in groups.items()})
                           for k in safe}
    selected = reports[winner]
    passed = (not selected["violations"] and selected["regret"] is not None
              and min(v["low"] for v in selected["delta"].values())>0)
    return dict(reference=reference,selected=winner,passed=passed,methods=reports,
                mode="shadow" if passed else "experimental",applied=False)


def interaction(rows):
    triples = [r for r in rows if r["kind"]=="triple"]
    winners = Counter()
    gaps = []
    for r in triples:
        values = {arm:policy.utility(r,arm) for arm in r["outcomes"]}
        best = max(values,key=values.get)
        winners[best] += 1
        gaps.append(values[best]-max(0,values["abc"]))
    return dict(count=len(triples),best=dict(winners),binary_oracle_loss=fmean(gaps))


def coverage(rows):
    def mass(group):
        return sum(r["calls"]*r["actual_ms"] for r in group)
    return dict(n=len(rows),eligible_ms=mass(rows),sampled_ms=mass(rows),
                resolved_ms=mass(r for r in rows if r["resolved"]),
                resolved=sum(r["resolved"] for r in rows),
                candidate_ms=mass(r for r in rows if r["columns"]),
                templates=len({r["family"] for r in rows}),
                cells=len(ml.blocks(rows)),max_bytes=max(o["bytes"] for r in rows
                                                        for o in r["outcomes"].values()),
                max_plans=max(r["plans"] for r in rows),
                mean_common_ms=fmean(r["cold_ms"]+r["plan_ms"] for r in rows),
                medians={k:median(r[k] for r in rows) for k in ("cold_ms","warm_ms","plan_ms")})


def shadow(rows,policies,allowed,lock,rank):
    method = policies["selected"]
    return [dict(id=r["id"],source=ml.source(r,allowed,lock["support"],rank["passed"]),
                 estimate_ms=r[lock["model"]["selected"]] if ml.source(
                     r,allowed,lock["support"],rank["passed"])=="model" else None,
                 index_votes=votes,proposal="review" if policies["passed"] and votes==len(policy.SEEDS)
                 else "no_op")
            for r,votes in zip(rows,policies["methods"][method]["votes"],strict=True)]


def score(dev,test,lock,model,learned):
    if list(test)!=["test"] or digest(dev)!=lock["development"]:
        raise ValueError("Unexpected split")
    check_data({**dev,**test})
    rows = test["test"]
    if not dev["selection"][-1]["finish"]<lock["sealed"]<rows[0]["start"]:
        raise ValueError("Unsealed holdout")
    predicted = ml.predict(model,rows)
    selected = lock["model"]["selected"]
    scores = {}
    for kind in ("all",*KINDS):
        part = [r for r in predicted if kind=="all" or r["kind"]==kind]
        stats = ml.evaluate(part)
        scores[kind] = dict(scores=stats,passed=ml.accepted(stats,selected))
    rank = ml.ranking(predicted,selected)
    permitted = [k for k in KINDS if scores[k]["passed"] and scores["all"]["passed"]]
    policies = compare(rows,replay(rows,learned),lock["policy"])
    return dict(test_digest=digest(test),lock_digest=digest(lock),coverage=coverage(rows),
                selected=selected,accuracy=scores,allowed=permitted,ranking=rank,
                policy=policies,shadow=shadow(predicted,policies,permitted,lock,rank),interaction=interaction(rows),live_enabled=False)


def read(root,name):
    return json.loads((root/(name+".json")).read_text(encoding="utf8"))


def write(root,name,data):
    payload = json.dumps(data,allow_nan=False,separators=(",",":"))
    with (root/(name+".json")).open("x",encoding="utf8") as f:
        f.write(payload+"\n")


def main(command,directory):
    root = Path(directory)
    dev = read(root,"development")
    lock,model,learned = freeze(dev)
    if command=="freeze":
        write(root,"lock",dict(lock,sealed=now()))
        return
    saved = read(root,"lock")
    if saved!=dict(lock,sealed=saved["sealed"]):
        raise ValueError("Lock mismatch")
    if command=="collect":
        if (root/"test.json").exists():
            raise ValueError("Holdout already opened")
        write(root,"test",run(["test"]))
    elif command!="replay":
        raise ValueError("Expected freeze, collect or replay")
    report = score(dev,read(root,"test"),saved,model,learned)
    if command=="collect":
        write(root,"report",report)
    elif read(root,"report")!=report:
        raise ValueError("Replay differs")
    print(json.dumps({k:report[k] for k in ("coverage","selected","allowed","ranking")},indent=2))


if __name__=="__main__":
    main(*sys.argv[1:])
