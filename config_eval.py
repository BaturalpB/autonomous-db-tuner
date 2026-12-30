"""Paired configuration searches, with fresh timing after selection."""
import json
from pathlib import Path
from statistics import median
from time import perf_counter
from uuid import uuid4

from dotenv import dotenv_values
import psycopg
from psycopg import sql

from config_tuner import optuna, tune_config
from demo.seed import seed
from workloads.basic import WORKLOAD
from simulator import optimization_session, runtime


def compare(db):
    methods = [("tpe", 3), ("random", 8), ("tpe", 8)]
    rows = []
    for i, rng in enumerate((42, 7, 101)):
        for label in ("Q1", "Q3", "Q5"):
            query = WORKLOAD[label]
            for method, n in methods[i:] + methods[:i]:
                start = perf_counter()
                report = tune_config(db, n, queries=[query], strategy=method, seed=rng)
                elapsed = (perf_counter()-start)*1000
                timings = {}
                for tuned in ([False, True] if len(rows)%2 == 0 else [True, False]):
                    with optimization_session(db):
                        if tuned:
                            for key, value in report["best_config"].items():
                                db.execute("SELECT set_config(%s,%s,true)", (key, str(value)))
                        timings[tuned] = runtime(db, query, samples=7)
                rows.append(dict(label=label, seed=rng, strategy=method, search_ms=elapsed,
                                 before_ms=timings[False], after_ms=timings[True],
                                 gain_ms=timings[False]-timings[True], **report))
    return rows


def run():
    if optuna is None:
        raise RuntimeError("Install Optuna for comparison")
    optuna.logging.set_verbosity(optuna.logging.WARNING)
    name = "tuning_" + uuid4().hex
    params = dict(host="127.0.0.1", user="tuner", autocommit=True, prepare_threshold=None,
                  password=dotenv_values(Path(__file__).with_name(".env"))["POSTGRES_PASSWORD"])
    with psycopg.connect(dbname="tunerdb", **params) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        try:
            with psycopg.connect(dbname=name, **params) as db:
                db.execute("SET search_path=tuner_v03,public")
                seed(db)
                return compare(db)
        finally:
            admin.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(name)))


def main():
    rows = run()
    Path(__file__).with_name("config-v384.json").write_text(json.dumps(rows, indent=2))
    for key in sorted({(r["method"], r["trials"]) for r in rows}):
        group = [r for r in rows if (r["method"], r["trials"]) == key]
        print(key, median(r["search_ms"] for r in group), median(r["gain_ms"] for r in group),
              sum(r["gain_ms"] > 0 for r in group))


if __name__ == "__main__":
    main()
