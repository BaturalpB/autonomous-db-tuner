"""Paired, alternating mixed workloads on disposable PostgreSQL tables."""
import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from math import ceil
from pathlib import Path
from random import Random
from statistics import median
from threading import Barrier
from time import perf_counter
from uuid import uuid4

import psycopg
from dotenv import dotenv_values
from psycopg import sql

from demo.seed import seed
from decision_budget import measurement

MIX = {"read_heavy": (90, 5, 4, 1), "balanced": (50, 20, 20, 10)}
SQL = {
    "select": "SELECT id FROM bench WHERE customer_id=%s AND status='paid' ORDER BY created_at DESC LIMIT 20",
    "insert": "INSERT INTO bench VALUES (%s, 1, 'paid', current_date)",
    "update": "UPDATE bench SET status='updated' WHERE id=%s",
    "delete": "DELETE FROM bench WHERE id=%s",
}


PROFILES = {**MIX, "write_heavy": (10, 35, 35, 20)}


def schedule(profile, worker, trial):
    rng = Random(100 * trial + worker)
    ops = [op for op, count in zip(SQL, PROFILES[profile]) for _ in range(count)]
    rng.shuffle(ops)
    base = 1 + worker * 1000
    return [(op, rng.randint(1, 500) if op == "select" else
             base + i + (50000 if op == "insert" else 0)) for i, op in enumerate(ops)]


def summarize(samples, elapsed):
    def stats(values):
        values = sorted(values)
        return dict(n=len(values), p50=median(values), p95=values[ceil(.95*len(values))-1])
    return dict(read_total_ms=sum(t for op,t in samples if op=="select"),
                tps=len(samples)/elapsed, elapsed_s=elapsed,
                all_ms=stats(t for _, t in samples),
                read_ms=stats(t for op, t in samples if op == "select"),
                write_ms=stats(t for op, t in samples if op != "select"),
                **{op+"_ms": stats(t for k, t in samples if k == op) for op in list(SQL)[1:]})


def phase(db, workers, profile, trial, indexed, *, batches=1):
    if type(batches) is not int or not 1<=batches<=10:
        raise ValueError("Use 1..10 disjoint batches")
    plan = [profile]*batches
    if profile == "shift":
        if batches < 2:
            raise ValueError("Need at least two batches")
        plan = ["read_heavy" if b<batches//2 else "write_heavy" for b in range(batches)]
    db.execute("DROP TABLE IF EXISTS tuner_v03.bench")
    db.execute("CREATE TABLE bench (LIKE orders INCLUDING INDEXES)")
    db.execute("INSERT INTO bench SELECT * FROM orders ORDER BY id")
    if indexed:
        db.execute("CREATE INDEX bench_idx ON bench(customer_id,status,created_at DESC)")
    db.execute("ANALYZE bench")
    for conn in workers:
        conn.execute(SQL["select"], (1,)).fetchall()

    def begin():
        nonlocal start
        start = perf_counter()

    start = None
    gate = Barrier(len(workers), action=begin, timeout=15)

    shift = Barrier(len(workers), timeout=30)

    def replay(pair):
        i, conn = pair
        ops = [(op,key if op=="select" else key+100*b)
               for b, kind in enumerate(plan)
               for op,key in schedule(kind,i,trial+b*100)]
        samples = []
        gate.wait()
        for j,(op,key) in enumerate(ops):
            if profile=="shift" and j==100*(batches//2):
                shift.wait()
            tick = perf_counter()
            cursor = conn.execute(SQL[op], (key,))
            if op == "select":
                cursor.fetchall()
            elif cursor.rowcount != 1:
                raise RuntimeError("Unexpected write count")
            end = perf_counter()
            samples.append((op, (end-tick)*1000))
        return samples, end

    # Cluster-wide WAL delta. Run in an otherwise idle disposable cluster.
    wal_start, = db.execute("SELECT pg_current_wal_insert_lsn()").fetchone()
    with ThreadPoolExecutor(len(workers)) as pool:
        runs = list(pool.map(replay, enumerate(workers)))
    wal, = db.execute("SELECT pg_wal_lsn_diff(pg_current_wal_insert_lsn(), %s::pg_lsn)",
                      (wal_start,)).fetchone()
    metrics = summarize([s for batch, _ in runs for s in batch], max(t for _, t in runs)-start)
    size = db.execute("SELECT pg_relation_size('bench_idx')").fetchone()[0] if indexed else 0
    workload = f"orders-v1/{trial}/{len(workers)}/" + "/".join(plan)
    row = dict(workload=workload, committed=all(c.autocommit for c in workers),
                profile=profile, trial=trial, indexed=indexed, index_bytes=size, wal_bytes=int(wal), **metrics)
    measurement(row).metrics()  # Fail at the source on malformed counters or rates.
    return row


def run():
    name = "mixed_" + uuid4().hex
    params = dict(host="127.0.0.1", user="tuner", autocommit=True, prepare_threshold=None,
                  connect_timeout=5, options="-c search_path=tuner_v03,public -c statement_timeout=30000",
                  password=dotenv_values(Path(__file__).with_name(".env"))["POSTGRES_PASSWORD"])
    with psycopg.connect(dbname="tunerdb", **params) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        try:
            with ExitStack() as stack:
                db, *workers = [stack.enter_context(psycopg.connect(dbname=name, **params)) for _ in range(5)]
                seed(db)
                return [phase(db, workers, profile, trial, indexed)
                        for trial in range(4) for profile in MIX
                        for indexed in (bool(trial % 2), not trial % 2)]
        finally:
            admin.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(name)))


def main():
    rows = run()
    Path(__file__).with_name("mixed-v382.json").write_text(json.dumps(rows, indent=2))
    for profile in MIX:
        for indexed in (False, True):
            group = [r for r in rows if r["profile"] == profile and r["indexed"] == indexed]
            print(profile, indexed, [round(r["tps"]) for r in group], median(r["tps"] for r in group),
                  *[round(median(r[k+"_ms"]["p95"] for r in group), 3) for k in ("all","read","write")],
                  median(r["index_bytes"] for r in group))


if __name__ == "__main__":
    main()
