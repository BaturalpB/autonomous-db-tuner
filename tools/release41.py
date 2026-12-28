"""Reproducible two-cluster comparison. Use two disposable PG16 servers only."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
import json
import math
import os
from pathlib import Path
from statistics import median
import subprocess
import sys
from time import perf_counter
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo


def worker():
    sys.path.insert(0, sys.argv[2])
    from db_settings import DatabaseSettings
    from monitor_pool import MonitorPool
    from monitor import inspect_target
    pool = MonitorPool(2)
    try:
        targets = [DatabaseSettings(os.environ["TEST_READER_"+str(i)]) for i in range(2)]
        def measure(target):
            start = perf_counter()
            try:
                report = inspect_target(pool,target)
                if report["statistics"] != "available" or not report["workload"]:
                    raise ValueError("missing workload")
                return round((perf_counter()-start)*1000,3)
            except Exception as exc:
                return type(exc).__name__
        with ThreadPoolExecutor(2) as threads:
            for line in sys.stdin:
                print(json.dumps(list(threads.map(measure,targets))),flush=True)
    finally:
        pool.close()


@contextmanager
def fixture(dsn, schema):
    name = "tuner_lab_" + uuid4().hex
    role = "reader_" + uuid4().hex
    password = uuid4().hex
    with psycopg.connect(dsn,autocommit=True) as admin:
        cluster, = admin.execute("SELECT system_identifier FROM pg_control_system()").fetchone()
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        try:
            admin.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                sql.Identifier(role),sql.Literal(password)))
            try:
                admin.execute(sql.SQL("GRANT pg_read_all_stats TO {}").format(sql.Identifier(role)))
                with psycopg.connect(dsn,dbname=name,autocommit=True,prepare_threshold=None) as db:
                    db.execute("CREATE EXTENSION hypopg")
                    db.execute("CREATE EXTENSION pg_stat_statements")
                    db.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
                    db.execute(sql.SQL("GRANT USAGE ON SCHEMA {} TO {}").format(
                        sql.Identifier(schema),sql.Identifier(role)))
                    # Schema is one of two constants below.
                    table = schema + ".events"
                    db.execute(f"""CREATE TABLE {table} AS SELECT i AS id,
                            i%4000 AS customer, (i/4000)%5 AS state, i%365 AS day,
                            repeat('a',64) AS payload FROM generate_series(1,60000) i""")
                    db.execute(f"ANALYZE {table}")
                    queries = [f"SELECT * FROM {table} WHERE customer=32 AND state=1",
                               f"SELECT * FROM {table} WHERE id=125",
                               f"SELECT * FROM {table} WHERE day BETWEEN 5 AND 7",
                               f"SELECT * FROM {table} WHERE customer IN (2,3)",
                               f"SELECT * FROM {table} WHERE state=2 ORDER BY day LIMIT 10"]
                    for q in queries:
                        for _ in range(3):
                            db.execute(q).fetchall()
                    yield cluster, make_conninfo(dsn,dbname=name,user=role,password=password), db, queries
            finally:
                admin.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(name)))
                admin.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(role)))
        except Exception:
            if admin.execute("SELECT 1 FROM pg_database WHERE datname=%s",(name,)).fetchone():
                admin.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(name)))
            raise


def summarize(values):
    ok = sorted(x for x in values if isinstance(x,float))
    return dict(samples=values,errors=len(values)-len(ok),error_rate=1-len(ok)/len(values),
                p50_ms=median(ok) if ok else None,p95_ms=ok[math.ceil(.95*len(ok))-1] if ok else None)


@contextmanager
def engine(root, env):
    process = subprocess.Popen([sys.executable,__file__,"worker",str(root)],env=env,
                               stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
    def run():
        print("next",file=process.stdin,flush=True)
        return json.loads(process.stdout.readline())
    try:
        yield run
    finally:
        process.stdin.close()
        process.wait(timeout=30)


def main():
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0,str(root))
    from index_lab import validate
    baseline = Path(sys.argv[1]).resolve()
    if baseline == root or not (baseline/"monitor.py").is_file():
        raise ValueError("Provide the extracted v4.0.9 tree")
    with ExitStack() as stack:
        fixtures = [stack.enter_context(fixture(os.environ[key], schema))
                    for key,schema in [("LAB_A","sales"),("LAB_B","logistics")]]
        if fixtures[0][0] == fixtures[1][0]:
            raise ValueError("Need independent PG clusters")
        env = dict(os.environ, **{"TEST_READER_"+str(i):x[1] for i,x in enumerate(fixtures)})
        samples = {"v4.0.9":[[],[]],"v4.1.9":[[],[]]}
        with engine(baseline,env) as old, engine(root,env) as new:
            engines = [("v4.0.9",old),("v4.1.9",new)]
            for i in range(34):
                for label,run in engines[::1 if i%2==0 else -1]:
                    for values,x in zip(samples[label],run(),strict=True):
                        if i>=4:
                            values.append(x)
        results = {k:[summarize(x) for x in v] for k,v in samples.items()}
        trials = []
        for _,_,db,queries in fixtures:
            trials.append(validate(db,[dict(sql=q,calls=3) for q in queries], 3000000, 20))
            if db.execute("SELECT count(*) FROM public.hypopg_list_indexes").fetchone()[0]:
                raise AssertionError("Leaked session state")
            if db.execute("SELECT count(*) FROM pg_indexes WHERE schemaname IN ('sales','logistics')").fetchone()[0]:
                raise AssertionError("Leaked physical index")
        print(json.dumps(dict(rounds=30,warmups=4,monitor=results,portfolios=trials),indent=2))
        if any(x["errors"] for servers in results.values() for x in servers):
            raise SystemExit(1)


if __name__ == "__main__":
    if sys.argv[1] == "worker":
        worker()
    else:
        main()
