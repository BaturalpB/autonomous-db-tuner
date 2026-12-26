"""Concurrent replay with one autocommit connection per worker."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from math import ceil
from statistics import fmean
from threading import Barrier
from time import perf_counter
from uuid import uuid4

from psycopg import sql

from analyzer import candidates
from complex_workload import WORKLOAD
from schema_seed import seed
from simulator import index_target


def cleanup_bench_indexes(db):
    """Caller holds the benchmark session lock. Only drop generated demo indexes."""
    names = db.execute("""
        SELECT indexname FROM pg_indexes
        WHERE schemaname = 'tuner_v03'
          AND tablename IN ('customers', 'orders', 'products', 'order_items')
          AND indexname ~ '^(idx_)?tuner_bench_[0-9a-f]{32}$'
    """).fetchall()
    if names:
        db.execute(sql.SQL("DROP INDEX IF EXISTS {}").format(
            sql.SQL(", ").join(sql.Identifier("tuner_v03", name) for name, in names)))


def measure(connections, iterations, duration):
    queries = tuple(WORKLOAD.values())
    start = None

    def begin():
        nonlocal start
        start = perf_counter()

    gate = Barrier(len(connections), action=begin, timeout=10)

    def replay(pair):
        offset, conn = pair
        samples = []
        gate.wait()
        while iterations is None or len(samples) < iterations:
            query = queries[(offset + len(samples)) % len(queries)]
            tick = perf_counter()
            if duration is not None and samples and tick >= start + duration:
                break
            conn.execute(query).fetchall()
            end = perf_counter()
            samples.append((end - tick) * 1000)
        return samples, end

    with ThreadPoolExecutor(max_workers=len(connections)) as pool:
        runs = list(pool.map(replay, enumerate(connections)))
    elapsed = max(end for _, end in runs) - start
    times = sorted(t for samples, _ in runs for t in samples)
    n = len(times)
    return dict(transactions=n, elapsed_s=elapsed, tps=n / elapsed,
                avg_ms=fmean(times), p50_ms=times[ceil(.50*n)-1], p95_ms=times[ceil(.95*n)-1],
                p99_ms=times[ceil(.99*n)-1])


def benchmark(db, connect, workers=4, iterations=None, duration=None, full=False, *, snapshot=None):
    if not 1 <= workers <= 8:
        raise ValueError("workers must be 1..8")
    if iterations is not None and not 1 <= iterations <= 100000:
        raise ValueError("iterations must be 1..100000")
    if duration is not None and not 0 < duration <= 300:
        raise ValueError("duration must be in (0, 300]")
    if iterations is None and duration is None:
        iterations = 10

    targets = dict.fromkeys(pair for q in WORKLOAD.values() for pair in candidates(q))
    names = ["idx_tuner_bench_" + uuid4().hex for _ in targets]
    with ExitStack() as stack:
        connections = [db] + [stack.enter_context(connect()) for _ in range(workers-1)]
        for conn in connections:
            conn.execute("SET search_path = tuner_v03, public")
            conn.execute("SET statement_timeout = '60s'")
            conn.execute("SET lock_timeout = '5s'")
            conn.execute("SET max_parallel_workers_per_gather = 0")
            conn.execute("SET work_mem = '4MB'")
        if not db.execute("SELECT pg_try_advisory_lock(732008)").fetchone()[0]:
            raise RuntimeError("Another benchmark is running")
        stack.callback(db.execute, "SELECT pg_advisory_unlock(732008)")
        cleanup_bench_indexes(db)
        seed(db, full)

        def phase():
            for query in WORKLOAD.values():
                db.execute(query).fetchall()
            initial = snapshot() if snapshot else None
            result = measure(connections, iterations, duration)
            if snapshot:
                final = snapshot()
                result["container"] = {
                    "memory_start_bytes": initial["memory"],
                    "memory_end_bytes": final["memory"],
                    **{k: final[k] - initial[k] for k in ("cpu_us", "read_bytes", "write_bytes")},
                }
            return result

        before = phase()
        try:
            # Commit together so all worker sessions see the same indexes.
            with db.transaction():
                for name, (table, columns) in zip(names, targets):
                    db.execute(sql.SQL("CREATE INDEX {} ON {}").format(
                        sql.Identifier(name), index_target(table, columns)))
            after = phase()
        finally:
            cleanup_bench_indexes(db)
    return dict(workers=workers, iterations=iterations, duration=duration,
                before=before, after=after,
                delta={k: after[k]-before[k] for k in ("tps", "avg_ms", "p50_ms", "p95_ms", "p99_ms")})
