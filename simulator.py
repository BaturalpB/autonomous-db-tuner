from contextlib import contextmanager
from statistics import median
from uuid import uuid4

from psycopg import sql
import psycopg
import sqlglot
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


def index_keys(columns):
    return sql.SQL(", ").join(sql.SQL("LOWER({})").format(sql.Identifier(c.column))
                           if isinstance(c, LowerKey) else sql.Identifier(c) for c in columns)


def simulate(db, query, table, columns, verify, predict=None, on_verified=None, *, raw=False):
    target = index_target(table, columns)
    db.execute("SELECT hypopg_reset()")
    before = explain(db, query)
    try:
        ddl = sql.SQL("CREATE INDEX ON {}").format(target).as_string(db)
        db.execute("SELECT * FROM hypopg_create_index(%s)", (ddl,))
        after = explain(db, query)
        estimate = gain(before["Total Cost"], after["Total Cost"])
    finally:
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
        keys = index_keys(columns).as_string()
        yield IndexSpec(table, "btree", f"({keys})")
    yield from advanced_indexes(sqlglot.parse_one(query, read="postgres"), structured=True)


def simulate_options(db, queries):
    """Isolate unsupported HypoPG methods and compare against one clean baseline."""
    options = dict.fromkeys(spec for query in queries for spec in index_options(query))

    def cost():
        return sum(explain(db, query)["Total Cost"] for query in queries)

    db.execute("SELECT public.hypopg_reset()")
    baseline = cost()
    for spec in options:
        try:
            with db.transaction(force_rollback=True):
                oid = db.execute("SELECT indexrelid FROM public.hypopg_create_index(%s)",
                                 (spec.ddl(),)).fetchone()[0]
                size = db.execute("SELECT public.hypopg_relation_size(%s::oid)", (oid,)).fetchone()[0]
                after = cost()
        except psycopg.Error as exc:
            if exc.sqlstate in ("57014", "55P03") or db.closed:
                raise
            continue
        finally:
            db.execute("SELECT public.hypopg_reset()")
        if size and size > 0:
            yield spec, dict(index=spec.ddl(), type=spec.kind, size_bytes=size,
                             cost_drop=round(baseline-after, 4), gain_pct=gain(baseline, after))
