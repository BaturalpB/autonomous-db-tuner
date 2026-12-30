"""Run a v3.8 audit in a disposable database on the local Compose server."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
from platform import python_version
from statistics import median
from subprocess import check_output
from tempfile import TemporaryDirectory
from uuid import uuid4

from dotenv import dotenv_values
import psycopg
from psycopg import sql

from concurrency_bench import benchmark
import ml_predictor

ROOT = Path(__file__).resolve().parent


def counters(raw):
    lines = raw.splitlines()
    result = {"read_bytes": 0, "write_bytes": 0}
    for line in lines:
        if line.startswith("usage_usec "):
            result["cpu_us"] = int(line.split()[1])
        elif line.isdecimal():
            result["memory"] = int(line)
        elif ":" in line:
            fields = dict(item.split("=") for item in line.split()[1:])
            result["read_bytes"] += int(fields["rbytes"])
            result["write_bytes"] += int(fields["wbytes"])
    if "cpu_us" not in result or "memory" not in result:
        raise ValueError("Expected cgroup v2 counters")
    return result


def snapshot():
    return counters(check_output(
        ["docker", "exec", "db-tuner-postgres", "cat",
         "/sys/fs/cgroup/cpu.stat", "/sys/fs/cgroup/memory.current",
         "/sys/fs/cgroup/io.stat"], text=True, timeout=10))


def evaluate_ml():
    data = ROOT / "data/query_metrics.csv"
    original = ml_predictor.MODEL
    with TemporaryDirectory() as tmp:
        try:
            ml_predictor.MODEL = Path(tmp) / "audit.joblib"
            ml_predictor.train()
            meta = json.loads(ml_predictor.MODEL.with_suffix(".metadata.json").read_text())
            return {"dataset_sha256": sha256(data.read_bytes()).hexdigest(), **meta}
        finally:
            ml_predictor.MODEL = original


def run(repeats, workers, iterations):
    password = os.getenv("POSTGRES_PASSWORD") or dotenv_values(ROOT / ".env")["POSTGRES_PASSWORD"]
    name = "audit_" + uuid4().hex

    def connect(database=name):
        return psycopg.connect(host="127.0.0.1", port=5432, user="tuner", password=password,
                               dbname=database, autocommit=True, connect_timeout=5,
                               prepare_threshold=None)

    with connect("tunerdb") as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        try:
            with connect() as db:
                runs = [benchmark(db, connect, workers, iterations, snapshot=snapshot)
                        for _ in range(repeats)]
                version = db.execute("SHOW server_version").fetchone()[0]
        finally:
            admin.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(name)))
    summary = {phase: {key: median(r[phase][key] for r in runs)
                       for key in ("tps", "avg_ms", "p50_ms", "p95_ms", "p99_ms")}
               for phase in ("before", "after")}
    return dict(postgres=version, python=python_version(), runs=runs, medians=summary,
                timestamp=datetime.now(timezone.utc).isoformat())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, choices=range(1, 11), default=3)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--iterations", type=int, default=50)
    parser.add_argument("--ml", action="store_true")
    parser.add_argument("--output", type=Path, default=Path("audit-results.json"))
    args = parser.parse_args()
    report = run(args.repeats, args.workers, args.iterations)
    if args.ml:
        report["ml"] = evaluate_ml()
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    print(report["medians"])


if __name__ == "__main__":
    main()
