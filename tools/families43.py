"""Independent parameters and chronological phases on the campus fixture."""
import json
import os
from pathlib import Path

from external_validation import DDL, QUERIES
from planner_eval import fit, study, vector
from simulator import explain, runtime
from tools.release41 import fixture


def run(dsn, steps=20):
    frozen = json.loads((Path(__file__).resolve().parents[1]/"evidence42/learning.json").read_text())
    (_,model), info = fit(frozen["train"], frozen["validation"])
    with fixture(dsn,"sales") as (_,_,db,_):
        db.execute(DDL)
        def collect(offset):
            rows = []
            for i in range(steps):
                k = 5*i+offset
                for family,template in QUERIES.items():
                    q = template.format(k=k)
                    plan = explain(db,q)
                    x = vector(plan)
                    rows.append(dict(family=family,k=k,cost=plan["Total Cost"],x=x,
                                     global_ms=float(model.predict([x])[0]),
                                     actual_ms=runtime(db,q,samples=5)))
            return rows
        result = study(collect(1),collect(3),collect(5))
    return dict(result,global_fit=info["fit_sha256"],passed=steps>=20)


if __name__=="__main__":
    print(json.dumps(run(os.environ["LAB_A"]),indent=2,allow_nan=False))
