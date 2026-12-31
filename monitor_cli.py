"""Run with python monitor_cli.py --profile NAME or --benchmark."""
import argparse
from uuid import UUID
from shadow import shadow
from monitor_history import capture, delta, history, HistoryUnavailable
from concurrent.futures import ThreadPoolExecutor
import json
import os
from statistics import median
from time import perf_counter

import psycopg
from diagnostics import BusyError
from monitor import inspect_target
from monitor_pool import MonitorPool, profiles


def benchmark(targets, limit, repeats):
    if len(targets) < 2 or not 2 <= repeats <= 50:
        raise ValueError("Use at least two profiles and 2..50 rounds")
    samples = {key: {"pooled": [], "fresh": []} for key in targets}
    counts = {}

    def run(name):
        start = perf_counter()
        current = pool if mode == "pooled" else MonitorPool(1)
        try:
            report = inspect_target(current, targets[name])
        finally:
            if current is not pool:
                current.close()
        return name, (perf_counter()-start)*1000, len(report["tables"]), len(report["workload"])

    pool = MonitorPool(limit)
    try:
        with ThreadPoolExecutor(max_workers=limit) as executor:
            for mode in ("pooled", "fresh"):
                if mode == "fresh":
                    pool.close()
                for i in range(repeats):
                    for name, elapsed, tables, queries in executor.map(
                            run, reversed(targets) if i % 2 else targets):
                        samples[name][mode].append(round(elapsed, 3))
                        counts[name] = dict(tables=tables, queries=queries)
    finally:
        pool.close()
    return dict(limit=limit, rounds=repeats, profiles={
        name: dict(**counts[name], samples_ms=data,
                   median_ms={k: median(v) for k, v in data.items()})
        for name, data in samples.items()})


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--profile")
    mode.add_argument("--benchmark", action="store_true")
    parser.add_argument("--rounds", type=int, default=5)
    operation = parser.add_mutually_exclusive_group()
    operation.add_argument("--capture", action="store_true")
    operation.add_argument("--history", action="store_true")
    operation.add_argument("--delta", action="store_true")
    operation.add_argument("--shadow", action="store_true")
    parser.add_argument("--run-id", type=UUID)
    parser.add_argument("--full",action="store_true",help="Read up to 1000 statements in one observation")
    args = parser.parse_args(argv)
    if args.full and (args.benchmark or args.history or args.delta or args.shadow):
        parser.error("--full is only available with a profile report or capture")
    if (args.run_id and not args.capture) or (args.benchmark and (args.capture or args.history or args.delta or args.shadow)):
        parser.error("History operations require --profile and --run-id requires --capture")
    try:
        targets = profiles()
        limit = int(os.environ.get("TUNER_POOL_SIZE", "3"))
        if args.benchmark:
            result = benchmark(targets, limit, args.rounds)
        else:
            if args.profile not in targets:
                parser.error("Unknown profile")
            pool = MonitorPool(limit)
            try:
                if args.capture:
                    # Consecutive one-shot invocations share a stream. A dedicated
                    # service uses its own collector epoch and detects restarts.
                    pool._capture_chain = {args.profile:"cli-47"}
                    result = capture(pool, targets[args.profile], args.profile, args.run_id,args.full)
                elif args.shadow:
                    result = shadow(pool, targets[args.profile], args.profile)
                elif args.delta:
                    result = delta(pool, targets[args.profile], args.profile)
                elif args.history:
                    result = history(pool, targets[args.profile], args.profile)
                else:
                    result = inspect_target(pool, targets[args.profile],args.full)
            finally:
                pool.close()
    except (psycopg.Error, BusyError, ValueError, HistoryUnavailable):
        parser.error("Check monitor configuration, inventory size and connectivity")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
