"""Isolated portfolio validation on a trusted disposable PostgreSQL clone."""
import argparse
import json
import math
import os
from pathlib import Path
from statistics import median
from time import perf_counter
from uuid import uuid4

import psycopg
from psycopg import sql
from sqlglot import exp
from sqlglot.errors import SqlglotError

from db_settings import DatabaseSettings
from live_advisor import advise, parse_select
from monitor import inventory
from portfolio import choose
from shadow import review
from size_calibration import apply_size
from simulator import explain, gain, runtime


def ddl(item, name=None):
    statement = sql.SQL("CREATE INDEX {} ON {} ({})").format(
        sql.Identifier(name) if name else sql.SQL(""),
        sql.Identifier(item["schema"], item["table"]),
        sql.SQL(", ").join(map(sql.Identifier, item["columns"])))
    if item.get("include"):
        statement += sql.SQL(" INCLUDE ({})").format(sql.SQL(", ").join(map(sql.Identifier,item["include"])))
    if item.get("partial"):
        # Only a boolean column, never accept an arbitrary WHERE fragment.
        statement += sql.SQL(" WHERE {}").format(sql.Identifier(item["partial"]))
    return statement


def reviewed_sql(text):
    # Never consume captured SQL. Accept only literal, operator-reviewed lab inputs.
    if not isinstance(text, str) or len(text) > 4096:
        raise ValueError("Expected bounded SQL")
    query = parse_select(text)
    if query is None or any(
            isinstance(x, (exp.Parameter, exp.Placeholder, exp.Anonymous, exp.Command))
            or (isinstance(x, exp.Func) and x.key not in {
                "count", "avg", "min", "max", "sum", "and", "or"})
            for x in query.walk()):
        raise ValueError("Unsupported lab expression")
    for identifier in query.find_all(exp.Identifier):
        if not identifier.args.get("quoted"):
            identifier.set("this", identifier.name.lower())
    return query.sql(dialect="postgres", comments=False, identify=True)


def joint_cost(db, queries, group):
    db.execute("SELECT public.hypopg_reset()")
    try:
        with db.transaction():
            for item in group:
                oid = db.execute("SELECT indexrelid FROM public.hypopg_create_index(%s)",
                                 (item["index"],)).fetchone()[0]
                if "size_bytes" not in item:
                    item["size_bytes"] = db.execute(
                        "SELECT public.hypopg_relation_size(%s::oid)", (oid,)).fetchone()[0]
            return [explain(db, q)["Total Cost"] for q in queries]
    finally:
        if not db.closed:
            db.execute("SELECT public.hypopg_reset()")


def physical_trial(db, queries, group, write_targets, repetitions):
    with db.transaction(force_rollback=True):
        sizes = []
        for item in group:
            name = "trial_" + uuid4().hex
            db.execute(ddl(item, name))
            relation = sql.Identifier(item["schema"], name).as_string(db)
            sizes.append(db.execute("SELECT pg_relation_size(%s::regclass)", (relation,)).fetchone()[0])
        reads = [runtime(db, q, samples=repetitions) for q in queries]
        writes = []
        for (schema, table), column in write_targets.items():
            relation = sql.Identifier(schema, table)
            # Same first row and column in both arms, rollback each statement.
            update = sql.SQL("UPDATE ONLY {} SET {}={} WHERE ctid=(SELECT ctid FROM ONLY {} LIMIT 1)").format(
                relation, sql.Identifier(column), sql.Identifier(column), relation)
            for _ in range(repetitions):
                with db.transaction(force_rollback=True):
                    start = perf_counter()
                    count = db.execute(update).rowcount
                    elapsed = 1000 * (perf_counter() - start)
                    if count:
                        writes.append(elapsed)
        return dict(index_bytes=sum(sizes), read_median_ms=reads, writes_ms=writes)


def validate(db, workload, capacity, repetitions=20, *, factors=None):
    if not db.info.dbname.startswith("tuner_lab_") or not db.autocommit:
        raise ValueError("Use a separate disposable tuner_lab_ database")
    if not 1 <= len(workload) <= 20 or not 5 <= repetitions <= 100:
        raise ValueError("Invalid workload or repetitions")
    if factors is not None and not isinstance(factors, dict):
        raise ValueError("Expected size factors")
    queries = [reviewed_sql(row["sql"]) for row in workload]
    weights = [row.get("calls", 1) for row in workload]
    if not all(type(w) is int and 1 <= w <= 10**9 for w in weights):
        raise ValueError("Invalid calls")
    with db.transaction(force_rollback=True):
        db.execute("SET LOCAL search_path=pg_catalog")
        db.execute("SET LOCAL statement_timeout='10s'")
        db.execute("SET LOCAL lock_timeout='500ms'")
        tables, edges = inventory(db)
        rows = [(i, q, w, 0.0) for i, (q, w) in enumerate(zip(queries, weights))]
        report = advise(tables, [], rows)
        if report["coverage"]["resolved"] != len(queries):
            raise ValueError("Require fully resolved lab predicates")
        base = joint_cost(db, queries, [])
        rows = [(i, q, w, w*c) for i, (q, w, c) in enumerate(zip(queries, weights, base))]
        ranked = advise(tables, [], rows)
        candidates = ranked["suggestions"][:12]
        for item in candidates:
            item.pop("observed_ms")
            item["index"] = ddl(item).as_string(db)
        def score(group):
            after = joint_cost(db, queries, group)
            return sum(w*(b-a) for w,b,a in zip(weights, base, after, strict=True))
        for item in candidates:
            item["standalone_cost_drop"] = score([item])
            apply_size(db,item,factors)
        solution = choose(candidates, capacity, score)
        selected = solution["selected"]
        estimates = joint_cost(db, queries, selected)
        targets = {(x["schema"], x["table"]): x["columns"][0] for x in selected}
        # ABBA balances cache warming; the second arm is always rolled back.
        runs = [physical_trial(db, queries, g, targets, repetitions)
                for g in ([], selected, selected, [])]
        def arm(a, b):
            times = [median(pair) for pair in zip(a["read_median_ms"], b["read_median_ms"])]
            writes = sorted(a["writes_ms"] + b["writes_ms"])
            return dict(read_ms=times, weighted_read_ms=sum(t*w for t,w in zip(times, weights)),
                        write_p95_ms=writes[math.ceil(.95*len(writes))-1] if writes else None,
                        index_bytes=max(a["index_bytes"], b["index_bytes"]))
        before, after = arm(runs[0],runs[3]), arm(runs[1],runs[2])
        estimated_total = sum(w*b for w,b in zip(weights,base))
        physical_fit = after["index_bytes"] <= capacity
        return dict(**solution, capacity=capacity, candidates=candidates,
                    physically_verified=selected if physical_fit else [],
                    rejection=None if physical_fit else "physical_budget",
                    truncated=ranked["candidates_total"]-len(candidates),
                    calls=weights, baseline_costs=base, estimated_costs=estimates,
                    estimated_gain_pct=gain(estimated_total, estimated_total-solution["objective"]),
                    measured_gain_pct=gain(before["weighted_read_ms"],after["weighted_read_ms"]),
                    within_real_budget=physical_fit,
                    review=review(before,after,after["index_bytes"],capacity),
                    before=before, after=after, runs=runs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workload", type=Path)
    parser.add_argument("--budget-bytes", type=int, required=True)
    parser.add_argument("--calibration",type=Path)
    args = parser.parse_args()
    try:
        workload = json.loads(args.workload.read_text(encoding="utf-8"))
        factors = json.loads(args.calibration.read_text(encoding="utf-8-sig"))["factors"] if args.calibration else None
        with DatabaseSettings(os.environ["TUNER_LAB_DSN"]).connect() as db:
            print(json.dumps(validate(db, workload, args.budget_bytes, factors=factors), indent=2))
    except (psycopg.Error, SqlglotError, KeyError, ValueError, TypeError, OSError):
        parser.error("Check disposable clone, HypoPG, reviewed workload and budget")


if __name__ == "__main__":
    main()
