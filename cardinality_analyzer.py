from contextlib import contextmanager

from psycopg import sql


@contextmanager
def read_session(db):
    with db.transaction(force_rollback=True):
        db.execute("SET TRANSACTION READ ONLY")
        db.execute("SET LOCAL search_path = pg_catalog, tuner_v03")
        db.execute("SET LOCAL statement_timeout = '5s'")
        db.execute("SET LOCAL lock_timeout = '1s'")
        db.execute("SET LOCAL work_mem = '4MB'")
        db.execute("SET LOCAL max_parallel_workers_per_gather = 0")
        yield


def analyze_plan(plan, threshold=10, min_difference=1000):
    rows = []
    pending = [plan]
    while pending:
        node = pending.pop()
        pending.extend(reversed(node.get("Plans", [])))
        if not node.get("Actual Loops", 1):
            continue
        estimated, actual = node["Plan Rows"], node["Actual Rows"]
        low, high = sorted((estimated, actual))
        ratio = high / low if low else (None if high else 1)
        advice = None
        table = node.get("Relation Name")
        if high - low >= min_difference and (ratio is None or ratio >= threshold):
            advice = "Review extended statistics for correlated predicates."
            if table:
                name = sql.Identifier(node.get("Schema", "tuner_v03"), table).as_string()
                advice = f"ANALYZE {name}; " + advice
        rows.append(dict(node=node["Node Type"], table=table, estimated=estimated,
                         actual=actual, ratio=ratio, unbounded=ratio is None, advice=advice))
    return rows


