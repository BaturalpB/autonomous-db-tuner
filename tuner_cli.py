"""Autonomous DB Tuner v4.8.19"""

import argparse
import sqlite3
import json
from index_auditor import audit_indexes
from write_overhead import write_overhead

from analysis_service import analyze
from services import acquire_exclusive, run_cycle, recommendations
from diagnostics import BusyError, failure
from domain import AnalysisOptions
from db_settings import DSN, DatabaseSettings
import sys

import psycopg
from dba_report import dba_report, markdown
from root_cause import root_cause
import workload_collector
from rewrite_advisor import advise
from sqlglot.errors import SqlglotError
from concurrency_bench import benchmark

from complex_workload import run_complex
from history import ensure_history, history
from anomaly import detect_ml_anomalies
from workloads.basic import WORKLOAD


def report(rows, predict=False):
    print("Autonomous DB Tuner v4.8.19")
    header = ["Sorgu", "Önerilen indeks", "HypoPG", "Önce ms", "Sonra ms", "Kazanç ms", "Gerçek %"]
    if predict:
        header.extend(['Tahmin önce ms', 'Tahmin sonra ms'])
    widths = [max(map(len, values)) for values in zip(header, *rows)]
    for row in [header, ["-" * width for width in widths], *rows]:
        print(" | ".join(value.ljust(width) if i < 2 else value.rjust(width)
                         for i, (value, width) in enumerate(zip(row, widths))))


def main(argv=None, *, settings=None):
    settings = settings or DatabaseSettings(DSN)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--orchestrate", action="store_true", help="Run one cycle; add --verify to learn")
    parser.add_argument("--budget-bytes", type=int, default=5 * 1024**2)
    parser.add_argument("--agent", action="store_true", help="Recommend actions without executing them")
    parser.add_argument("--warm-start", action="store_true", help="Import tuning_history for --agent")
    parser.add_argument("--strategy", choices=["ucb1", "epsilon_greedy"], default="ucb1")
    parser.add_argument("--collect", action="store_true", help="Collect workload deltas and exit")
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
    parser.add_argument("--rewrite", action="store_true")
    parser.add_argument("--cardinality", action="store_true")
    parser.add_argument("--query", help="Single SELECT for --agent, --rewrite or --cardinality")
    reports = parser.add_mutually_exclusive_group()
    reports.add_argument("--rca", action="store_true", help="Incident timeline (JSON)")
    reports.add_argument("--report", nargs="?", choices=["markdown", "json"], const="markdown")
    reports.add_argument("--ask", metavar="SORU", help="DBA Assistant")
    with_args = parser.parse_args(argv)
    if with_args.ask is not None:
        from dba_assistant import ask
        if not with_args.ask.strip() or len(with_args.ask) > 2000:
            parser.error("--ask: 1-2000 karakter girin")
        sys.stdout.reconfigure(encoding="utf-8")
        print(json.dumps(ask(with_args.ask, dsn=settings), ensure_ascii=False, indent=2))
        sys.exit(0)
    if with_args.warm_start and not with_args.agent:
        parser.error("--warm-start requires --agent")
    if with_args.agent:
        try:
            result = recommendations(settings, query=with_args.query, strategy=with_args.strategy,
                                     warm_start=with_args.warm_start)
            print(json.dumps(result, indent=2))
        except (ValueError, SqlglotError, psycopg.Error, sqlite3.Error) as exc:
            parser.error(failure("cli_request", exc))
        sys.exit(0)
    if with_args.query is not None and not (with_args.rewrite or with_args.cardinality):
        parser.error("--query requires --rewrite or --cardinality")
    try:
        with settings.connect() as connection:
            if with_args.orchestrate:
                if not 0 <= with_args.budget_bytes <= 2**40:
                    parser.error("Invalid --budget-bytes")
                acquire_exclusive(connection)
                print(json.dumps(run_cycle(connection, with_args.verify, with_args.budget_bytes), indent=2))
                sys.exit(0)
            if with_args.collect:
                print(json.dumps(workload_collector.collect(connection), indent=2))
                sys.exit(0)
            if with_args.rca or with_args.report:
                data = root_cause(connection) if with_args.rca else dba_report(connection)
                output = markdown(data) if with_args.report == "markdown" else json.dumps(data, indent=2)
                sys.stdout.reconfigure(encoding="utf-8")
                print(output)
                sys.exit(0)
            if with_args.rewrite or with_args.cardinality:
                queries = {"custom": with_args.query} if with_args.query is not None else WORKLOAD
                try:
                    print(json.dumps({key: advise(q, connection, rewrite=with_args.rewrite,
                                                  cardinality=with_args.cardinality)
                                      for key, q in queries.items()}, indent=2))
                except (ValueError, SqlglotError, RecursionError) as exc:
                    parser.error(failure("cli_request", exc))
                sys.exit(0)
            run_analysis = with_args.verify or not (
                with_args.concurrency or with_args.audit or with_args.write_overhead
                or with_args.history or with_args.anomalies)
            if run_analysis or with_args.complex or with_args.concurrency or with_args.write_overhead:
                acquire_exclusive(connection)
            if with_args.concurrency:
                connect = settings.connect
                try:
                    print(json.dumps(benchmark(connection, connect, with_args.workers,
                                               with_args.iterations, with_args.duration,
                                               with_args.full), indent=2))
                except ValueError as exc:
                    parser.error(failure("cli_request", exc))
            if with_args.audit:
                print(json.dumps(audit_indexes(connection), indent=2))
            if with_args.write_overhead:
                print(json.dumps(write_overhead(connection), indent=2))
            if with_args.complex:
                report(run_complex(connection, with_args.full, with_args.predict), with_args.predict)
            elif run_analysis:
                report(analyze(connection, AnalysisOptions.from_args(with_args)), with_args.predict)
            if with_args.history or with_args.anomalies:
                ensure_history(connection)
                rows = history(connection)
                if with_args.history:
                    print("ID | Tarih | Sorgu | İndeks | HypoPG % | ML önce ms | ML sonra ms | önce ms | Sonra ms | Kazanç %")
                    for row in rows:
                        print(" | ".join("-" if v is None else f"{v:.3f}" if isinstance(v, float)
                                         else str(v) for v in row))
                if with_args.anomalies:
                    for alert in detect_ml_anomalies(rows) or ["Anomali bulunamadı."]:
                        print(alert)
    except BusyError as error:
        sys.exit(str(error))
    except (sqlite3.Error, psycopg.Error) as error:
        sys.exit(failure("cli_database", error))



if __name__ == "__main__":
    main()
