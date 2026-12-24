"""Autonomous DB Tuner MVP v0.10"""

import argparse
import json
from index_auditor import audit_indexes
from write_overhead import write_overhead

import os
import sys

import psycopg
from concurrency_bench import benchmark

from complex_workload import evaluate, run_complex
from history import ensure_history, history
from anomaly import detect_anomalies
from functools import partial
from schema_seed import WORKLOAD, run_workload, seed

DSN = os.getenv("TUNER_DSN", "postgresql://tuner:tuner_dev@127.0.0.1:5432/tunerdb")


def analyze(db, args, *, raw=False, predict=None):
    db.execute("SET statement_timeout = '60s'")
    db.execute("SET lock_timeout = '5s'")
    db.execute("SELECT 1 FROM public.pg_stat_statements LIMIT 1")
    db.execute("SELECT public.hypopg_reset()")
    db.execute("SET search_path = tuner_v03, public")
    if args.predict and predict is None:
        from ml_predictor import load_predictor
        predict = load_predictor()
    if args.verify:
        ensure_history(db)
    seed(db, args.full)
    run_workload(db)
    return evaluate(db, WORKLOAD, args.verify, predict, raw)


def report(rows, predict=False):
    print("Autonomous DB Tuner MVP v0.10")
    header = ["Sorgu", "Önerilen indeks", "HypoPG", "Önce ms", "Sonra ms", "Kazanç ms", "Gerçek %"]
    if predict:
        header.extend(['Tahmin önce ms', 'Tahmin sonra ms'])
    widths = [max(map(len, values)) for values in zip(header, *rows)]
    for row in [header, ["-" * width for width in widths], *rows]:
        print(" | ".join(value.ljust(width) if i < 2 else value.rjust(width)
                         for i, (value, width) in enumerate(zip(row, widths))))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true", help="Gerçek indeksle süreleri ölç")
    parser.add_argument("--full", action="store_true", help="Sipariş kalemlerini 100.000'e tamamla")
    parser.add_argument('--predict', action='store_true', help='Tahmini süreleri göster')
    parser.add_argument("--history", action="store_true", help="Doğrulama geçmişini göster")
    parser.add_argument("--anomalies", action="store_true", help="Gecikme uyarılarını göster")
    parser.add_argument("--audit", action="store_true", help="Review index DROP suggestions only")
    parser.add_argument("--write-overhead", action="store_true", help="Benchmark INSERT and UPDATE on temporary copies")
    parser.add_argument("--complex", action="store_true")
    parser.add_argument("--concurrency", action="store_true")
    parser.add_argument("--workers", type=int, choices=range(1, 9), default=4)
    parser.add_argument("--iterations", type=int, help="Queries per worker per phase")
    parser.add_argument("--duration", type=float, help="Seconds per phase")
    with_args = parser.parse_args()
    try:
        with psycopg.connect(DSN, autocommit=True, prepare_threshold=None,
                             connect_timeout=5) as connection:
            if with_args.complex or with_args.concurrency:
                if not connection.execute("SELECT pg_try_advisory_lock(603006)").fetchone()[0]:
                    sys.exit("Benchmark already running")
            if with_args.concurrency:
                connect = partial(psycopg.connect, DSN, autocommit=True,
                                  prepare_threshold=None, connect_timeout=5)
                try:
                    print(json.dumps(benchmark(connection, connect, with_args.workers,
                                               with_args.iterations, with_args.duration,
                                               with_args.full), indent=2))
                except ValueError as exc:
                    parser.error(str(exc))
            if with_args.audit:
                print(json.dumps(audit_indexes(connection), indent=2))
            if with_args.write_overhead:
                print(json.dumps(write_overhead(connection), indent=2))
            if with_args.complex:
                report(run_complex(connection, with_args.full, with_args.predict), with_args.predict)
            elif with_args.verify or not (with_args.concurrency or with_args.audit or with_args.write_overhead or with_args.history or with_args.anomalies):
                report(analyze(connection, with_args), with_args.predict)
            if with_args.history or with_args.anomalies:
                ensure_history(connection)
                rows = history(connection)
                if with_args.history:
                    print("ID | Tarih | Sorgu | İndeks | HypoPG % | ML önce ms | ML sonra ms | önce ms | Sonra ms | Kazanç %")
                    for row in rows:
                        print(" | ".join("-" if v is None else f"{v:.3f}" if isinstance(v, float)
                                         else str(v) for v in row))
                if with_args.anomalies:
                    for alert in detect_anomalies(rows) or ["Anomali bulunamadı."]:
                        print(alert)
    except psycopg.Error as error:
        sys.exit(f"PostgreSQL: {error}")

