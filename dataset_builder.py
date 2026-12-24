"""Collect 1,000 observations with temporary, real indexes."""
import csv
from pathlib import Path

import psycopg

from analyzer import candidates
from schema_seed import WORKLOAD as BASIC, seed
from complex_workload import WORKLOAD as COMPLEX

WORKLOAD = {**BASIC, **COMPLEX}
from simulator import index_target
from tuner_cli import DSN

DATA = Path(__file__).resolve().parent / "data" / "query_metrics.csv"


def variants(label):
    for i in range(50):
        query = WORKLOAD[label]
        key = 1 + i * i % 2000
        status = ("paid", "pending", "cancelled")[i % 3]
        city = ("Izmir", "Ankara", "Istanbul")[i % 3]
        if label in COMPLEX:
            if label == "C1":
                query = query.replace("'paid'", f"'{status}'").replace("-30", f"-{1+i*7}").replace(">= 5", f">= {1+i%10}")
            elif label == "C2":
                query = query.replace("Izmir", city).replace("-450", f"-{370+i*7}").replace(">500", f">{100+i*50}")
            elif label == "C3":
                query = query.replace("category_id=3", f"category_id={1+i%40}")
            elif label == "C4":
                query = query.replace("pending", status).replace("< 100", f"< {20+i*150}").replace(">2", f">{1+i%4}")
            else:
                query = query.replace("product_id=1", f"product_id={key}").replace("-90", f"-{10+i*7}")
            yield query.replace("LIMIT 20", f"LIMIT {5+i}")
            continue
        if label == "Q1":
            query = query.replace("customer_id=1", f"customer_id={key}").replace("180", str(10+i*12))
        elif label == "Q2":
            query = query.replace("90", str(1+i*12)).replace("cancelled", ("paid", "pending", "cancelled")[i%3])
        elif label == "Q3":
            query = query.replace("product_id=1", f"product_id={key}").replace("120", str(15+i*12))
        elif label == "Q4":
            query = query.replace("category_id=3", f"category_id={1+i%40}").replace("900", str(100+i*30))
        else:
            query = query.replace("600", str(380+i*12)).replace("Izmir", ("Izmir", "Ankara", "Istanbul")[i%3])
        if i % 5 == 1:
            query = query.split("ORDER BY")[0]
        elif i % 5 == 2:
            query = query.split("LIMIT")[0]
        elif i:
            query = query.split("LIMIT")[0] + f"LIMIT {5+i*3}"
        yield query


def collect(db):
    from ml_predictor import features
    db.execute("SET search_path = tuner_v03, public")
    db.execute("SET lock_timeout = '5s'")
    db.execute("SET statement_timeout = '60s'")
    db.execute("SET work_mem = '4MB'")
    db.execute("SET maintenance_work_mem = '32MB'")
    db.execute("SET max_parallel_workers_per_gather = 0")
    seed(db)
    for label, template in WORKLOAD.items():
        table, columns = next(candidates(template))
        target = index_target(table, columns)
        for indexed in (0, 1):
            with db.transaction(force_rollback=True):
                if indexed:
                    db.execute(psycopg.sql.SQL("CREATE INDEX ON {}").format(target))
                for i, query in enumerate(variants(label)):
                    plan = db.execute("EXPLAIN (ANALYZE, BUFFERS, TIMING OFF, FORMAT JSON) " + query).fetchone()[0][0]
                    yield dict(query_id=f"{label}-{i}", indexed=indexed,
                               **features(plan["Plan"]), execution_time_ms=plan["Execution Time"])


if __name__ == "__main__":
    with psycopg.connect(DSN, autocommit=True, prepare_threshold=None, connect_timeout=5) as db:
        DATA.parent.mkdir(exist_ok=True)
        partial = DATA.with_suffix(".csv.part")
        with partial.open("w", newline="", encoding="utf-8") as stream:
            count = 0
            for count, row in enumerate(collect(db), 1):
                if count == 1:
                    writer = csv.DictWriter(stream, fieldnames=row.keys())
                    writer.writeheader()
                writer.writerow(row)
                if count % 25 == 0:
                    stream.flush()
        if count != 1000:
            raise RuntimeError(f"Incomplete dataset: {count}")
        partial.replace(DATA)
    print(count, DATA)
