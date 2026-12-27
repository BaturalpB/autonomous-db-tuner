"""Bounded benchmark on temporary copies of the demo tables."""
from psycopg import sql

from analyzer import candidates
from safety import index_ddl
from demo.seed import seed
from workloads.basic import WORKLOAD
from simulator import gain, optimization_session, runtime


def sample_rows(db, table):
    db.execute(sql.SQL("""
        CREATE TEMP TABLE tuner_sample AS
        SELECT * FROM {} ORDER BY hashint8extended(id::bigint, 42), id LIMIT 1100
    """).format(sql.Identifier("tuner_v03", table)))


def measure(db, table, columns, threshold=30, *, spec=None):
    target = sql.Identifier("tuner_v03", table)
    with optimization_session(db):
        db.execute("SET LOCAL maintenance_work_mem = '16MB'")
        sample_rows(db, table)
        count = db.execute("SELECT count(*) FROM pg_temp.tuner_sample").fetchone()[0]
        if count < 1100:
            raise ValueError(f"{table} requires 1100 sample rows")
        changed = "price" if table == "products" else "created_at"
        delta = "0.01" if changed == "price" else "interval '1 second'"
        # Materialize the same batches once so sample sorting is outside timed DML.
        db.execute("""CREATE TEMP TABLE tuner_inserts AS
            SELECT * FROM pg_temp.tuner_sample
            ORDER BY hashint8extended(id::bigint, 42), id OFFSET 1000""")
        db.execute("""CREATE TEMP TABLE tuner_updates AS
            SELECT id FROM pg_temp.tuner_sample
            ORDER BY hashint8extended(id::bigint, 42), id LIMIT 100""")
        db.execute("ANALYZE pg_temp.tuner_updates, pg_temp.tuner_inserts")
        queries = {
            "INSERT": "INSERT INTO pg_temp.tuner_copy SELECT * FROM pg_temp.tuner_inserts",
            "UPDATE": f"""UPDATE pg_temp.tuner_copy SET {changed} = {changed} + {delta}
                          WHERE id IN (SELECT id FROM pg_temp.tuner_updates)"""
        }
        timings = {}
        for operation, query in queries.items():
            values = []
            for indexed in (False, True):
                with db.transaction(force_rollback=True):
                    db.execute(sql.SQL("CREATE TEMP TABLE tuner_copy (LIKE {} INCLUDING INDEXES)").format(target))
                    db.execute("""INSERT INTO pg_temp.tuner_copy SELECT * FROM pg_temp.tuner_sample
                                  ORDER BY hashint8extended(id::bigint, 42), id LIMIT 1000""")
                    if indexed:
                        ddl = (spec.ddl(temporary=True) if spec else
                               index_ddl("tuner_copy", columns, "pg_temp", concurrent=False)["create_sql"])
                        db.execute(ddl)
                    db.execute("ANALYZE pg_temp.tuner_copy")
                    values.append(runtime(db, query, rollback=True))
            before, after = values
            pct = -gain(before, after)
            timings[operation] = dict(before_ms=before, after_ms=after, delta_ms=round(after-before, 6),
                                      slowdown_pct=round(pct, 2), warning=pct > threshold)
        return dict(table=table, columns=columns, batch_rows=100, threshold_pct=threshold,
                    operations=timings, **(spec.statements() if spec else index_ddl(table, columns)))


def write_overhead(db, threshold=30):
    with optimization_session(db):
        if not db.execute("SELECT to_regnamespace('tuner_v03')").fetchone()[0]:
            seed(db)
        return [dict(query=label, **measure(db, table, cols, threshold))
                for label, query in WORKLOAD.items() for table, cols in candidates(query)]
