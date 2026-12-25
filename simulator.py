from contextlib import contextmanager
from statistics import median
from uuid import uuid4

from psycopg import sql
from analyzer import LowerKey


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
    return sql.SQL("{} ({})").format(
        sql.Identifier("tuner_v03", table),
        sql.SQL(", ").join(sql.SQL("LOWER({})").format(sql.Identifier(c.column))
                           if isinstance(c, LowerKey) else sql.Identifier(c) for c in columns))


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
