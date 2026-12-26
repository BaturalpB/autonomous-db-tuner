"""Frozen e-commerce planner evaluated on a disposable university database."""
import csv
import json
from hashlib import sha256
from math import sqrt
from statistics import mean, median
from uuid import uuid4

import psycopg
from dotenv import dotenv_values
from psycopg import sql

import ml_predictor as ml
from simulator import explain, runtime

QUERIES = {
    "lookup": "SELECT course, grade FROM campus.enrolment WHERE student={k} ORDER BY grade DESC",
    "group": "SELECT course, avg(grade) FROM campus.enrolment WHERE grade >= {k} GROUP BY course",
    "join": """SELECT s.department, count(*) FROM campus.student s JOIN campus.enrolment e
               ON s.id=e.student WHERE e.course <= {k} GROUP BY s.department""",
    "rank": """SELECT student, course, dense_rank() OVER (PARTITION BY course ORDER BY grade DESC)
               FROM campus.enrolment WHERE course <= {k}""",
    "anti": """SELECT id FROM campus.student s WHERE NOT EXISTS
               (SELECT 1 FROM campus.enrolment e WHERE e.student=s.id AND e.grade >= {k})""",
}
DDL = """
CREATE SCHEMA campus;
CREATE TABLE campus.student AS SELECT n id, n%17 department FROM generate_series(1,10000) n;
ALTER TABLE campus.student ADD PRIMARY KEY(id);
CREATE TABLE campus.enrolment AS SELECT 1+n%10000 student,
 1+(n*17+n/10000)%100 course, (n*37+n/10000)%101 grade FROM generate_series(0,79999) n;
CREATE INDEX ON campus.enrolment(student);
ANALYZE campus.student;
ANALYZE campus.enrolment;
SET max_parallel_workers_per_gather=0;
SET work_mem='4MB';
"""


def metrics(rows, key):
    actual = [r["actual_ms"] for r in rows]
    errors = [r[key]-r["actual_ms"] for r in rows]
    center = mean(actual)
    total = sum((t-center)**2 for t in actual)
    squared = sum(e*e for e in errors)
    return dict(mae_ms=mean(map(abs, errors)), rmse_ms=sqrt(squared/len(rows)),
                r2=1-squared/total if total else None)


def collect(db, predict, baseline):
    rows = []
    for k in range(5, 81, 5):
        for label, template in QUERIES.items():
            query = template.format(k=k)
            plan = explain(db, query)
            prediction = predict(plan)
            rows.append(dict(template=label, k=k, cost=plan["Total Cost"], predicted_ms=prediction,
                             baseline_ms=baseline, actual_ms=runtime(db, query, samples=5)))
    return rows


def run():
    data = ml.ROOT / "data/query_metrics.csv"
    with data.open(encoding="utf8") as f:
        train = [float(r["execution_time_ms"]) for r in csv.DictReader(f)]
    bundle = ml.read_model()
    columns, estimator = bundle[1].planner_model_
    if set(columns).intersection({"shared_hit_blocks", "shared_read_blocks", "temp_read_blocks",
                                  "rows_removed_by_filter", "execution_time_ms"}):
        raise ValueError("Execution counters in planner")
    predict = ml.load_predictor((columns, estimator))
    params = dict(host="127.0.0.1", user="tuner", autocommit=True, prepare_threshold=None,
                  connect_timeout=5, options="-c statement_timeout=30000",
                  password=dotenv_values(ml.ROOT / ".env")["POSTGRES_PASSWORD"])
    name = "external_" + uuid4().hex
    with psycopg.connect(dbname="tunerdb", **params) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        try:
            with psycopg.connect(dbname=name, **params) as db:
                db.execute(DDL)
                rows = collect(db, predict, median(train))
                version = db.info.server_version
        finally:
            admin.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(name)))
    scores = {label: {key: metrics([r for r in rows if label in ("all", r["template"])], key)
                      for key in ("predicted_ms", "baseline_ms")} for label in ["all", *QUERIES]}
    return dict(postgres=version, training_rows=len(train), model=type(estimator).__name__,
                model_sha256=sha256(ml.MODEL.read_bytes()).hexdigest(),
                csv_sha256=sha256(data.read_bytes()).hexdigest(), features=columns, scores=scores, rows=rows)


if __name__ == "__main__":
    report = run()
    (ml.ROOT / "external-v383.json").write_text(json.dumps(report, indent=2, allow_nan=False))
    for label, values in report["scores"].items():
        print(label, [[round(x, 3) if x is not None else None for x in s.values()] for s in values.values()])
