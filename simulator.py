from contextlib import contextmanager
from statistics import median
from uuid import uuid4

from psycopg import sql
import psycopg
import sqlglot
from safety import index_keys
from analyzer import LowerKey, IndexSpec, advanced_indexes, candidates


def gain(before, after):
    return 100 * (before - after) / before if before else 0


def explain(db, query):
    return db.execute("EXPLAIN (FORMAT JSON) " + query).fetchone()[0][0]["Plan"]


def runtime(db, query, *, rollback=False, samples=5):
    statement = "EXPLAIN (ANALYZE, TIMING OFF, FORMAT JSON) " + query
    def sample():
        if rollback:
            with db.transaction(force_rollback=True):
                return db.execute(statement).fetchone()[0][0]["Execution Time"]
        return db.execute(statement).fetchone()[0][0]["Execution Time"]

    sample()
    return median(sample() for _ in range(samples))


def index_target(table, columns):
    return sql.SQL("{} ({})").format(sql.Identifier("tuner_v03", table), index_keys(columns))


def simulate(db, query, table, columns, verify, predict=None, on_verified=None, *, raw=False):
    target = index_target(table, columns)
    db.execute("SELECT hypopg_reset()")
    before = explain(db, query)
    try:
        with db.transaction():
            ddl = sql.SQL("CREATE INDEX ON {}").format(target).as_string(db)
            db.execute("SELECT * FROM hypopg_create_index(%s)", (ddl,))
            after = explain(db, query)
            estimate = gain(before["Total Cost"], after["Total Cost"])
    finally:
        if not db.closed:
            db.execute("SELECT hypopg_reset()")

    result = [f"{estimate:.2f}%"]
    estimates = [predict(p) for p in (before, after)] if predict else []
    predictions = [f"{v:.3f}" for v in estimates]
    values = (estimate, *(estimates or [None, None]))
    if not verify:
        if raw:
            return (*values, None, None, None)
        return result + ["-"] * 4 + predictions

    name = "tuner_test_" + uuid4().hex
    # Any exception rolls back CREATE INDEX as well.
    with db.transaction(force_rollback=True):
        start = runtime(db, query)
        db.execute(sql.SQL("CREATE INDEX {} ON {}").format(sql.Identifier(name), target))
        end = runtime(db, query)
        result.extend([f"{start:.3f}", f"{end:.3f}", f"{start-end:.3f}",
                       f"{gain(start, end):.2f}%"])
        db.execute(sql.SQL("DROP INDEX {}").format(sql.Identifier("tuner_v03", name)))
    metrics = (*values, start, end, gain(start, end))
    if on_verified:
        on_verified(metrics)
    if raw:
        return metrics
    return result + predictions

@contextmanager
def optimization_session(db):
    with db.transaction(force_rollback=True):
        db.execute("SET LOCAL search_path = tuner_v03, public")
        db.execute("SET LOCAL statement_timeout = '30s'")
        db.execute("SET LOCAL lock_timeout = '5s'")
        yield


def index_options(query):
    for table, columns in candidates(query):
        kind = "expression" if any(isinstance(c, LowerKey) for c in columns) else "btree"
        yield IndexSpec(table, kind, columns)
    yield from advanced_indexes(sqlglot.parse_one(query, read="postgres"), structured=True)


def simulate_options(db, queries, *, specs=None):
    """Isolate unsupported HypoPG methods and compare against one clean baseline."""
    queries = tuple(queries)
    options = dict.fromkeys(specs if specs is not None else
                            (spec for query in queries for spec in index_options(query)))

    def cost():
        return [explain(db, query)["Total Cost"] for query in queries]

    db.execute("SELECT public.hypopg_reset()")
    baseline = cost()
    for spec in options:
        try:
            with db.transaction(force_rollback=True):
                oid = db.execute("SELECT indexrelid FROM public.hypopg_create_index(%s)",
                                 (spec.ddl(trial=True),)).fetchone()[0]
                size = db.execute("SELECT public.hypopg_relation_size(%s::oid)", (oid,)).fetchone()[0]
                after = cost()
        except psycopg.Error as exc:
            if exc.sqlstate in ("57014", "55P03") or db.closed:
                raise
            continue
        finally:
            if not db.closed:
                db.execute("SELECT public.hypopg_reset()")
        if size and size > 0:
            yield spec, dict(index=spec.ddl(trial=True), type=spec.kind, size_bytes=size,
                             column_count=spec.column_count,
                             cost_drop=round(sum(baseline)-sum(after), 4),
                             gain_pct=gain(sum(baseline), sum(after)),
                             query_gains=[gain(b, a) for b, a in zip(baseline, after)])


def simulate_combined(db, queries, selected_indexes):
    """Measure the chosen portfolio on one backend, with all indexes active."""
    queries = tuple(queries)
    selected = {item["index"]: item for item in selected_indexes}

    def cost():
        return [explain(db, query)["Total Cost"] for query in queries]

    with optimization_session(db):
        db.execute("SELECT public.hypopg_reset()")
        try:
            base_costs = cost()
            baseline = sum(base_costs)
            # HypoPG state is session-local, independent of savepoint rollback.
            with db.transaction():
                for ddl in selected:
                    db.execute("SELECT * FROM public.hypopg_create_index(%s)", (ddl,))
                end_costs = cost()
                final = sum(end_costs)
        finally:
            if not db.closed:
                db.execute("SELECT public.hypopg_reset()")
    return dict(joint_gains=[gain(x, y) for x, y in zip(base_costs, end_costs, strict=True)],
                baseline_cost=baseline, final_cost=final,
                naive_sum_cost_drop=round(sum(i["cost_drop"] for i in selected.values()), 4),
                combined_cost_drop=round(baseline-final, 4))
