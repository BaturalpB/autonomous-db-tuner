"""Extra out-of-domain check using the unmodified v3.8 campus workload."""
import json
import os
from pathlib import Path

import external_validation as campus
from ml_predictor import load_predictor
from planner_eval import fit
from tools.release41 import fixture


def check(db, data):
    bundle,info = fit(data["train"],data["validation"])
    if info["fit_sha256"]!=data["model"]["fit_sha256"] or info["selected"]!=data["model"]["selected"]:
        raise ValueError("Training record mismatch")
    db.execute(campus.DDL)
    rows = campus.collect(db,load_predictor(bundle),info["training_median"])
    scores = {}
    for name in ["all", *campus.QUERIES]:
        group = [r for r in rows if name in ("all",r["template"])]
        scores[name] = {k:campus.metrics(group,k) for k in ("predicted_ms","baseline_ms")}
    return dict(rows=rows,scores=scores,fit_sha256=info["fit_sha256"])


if __name__ == "__main__":
    source = json.loads(Path("evidence42/learning.json").read_text())
    with fixture(os.environ["LAB_A"],"sales") as (_,_,db,_):
        print(json.dumps(check(db,source),indent=2,allow_nan=False))
