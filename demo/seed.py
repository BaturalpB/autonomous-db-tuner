from .schema import DDL


def seed(db, full=False):
    count = 100000 if full else 88000
    with db.transaction():
        db.execute("SELECT setseed(0.42)")
        db.execute("SELECT pg_advisory_xact_lock(732003)")
        if not db.execute("SELECT to_regnamespace('tuner_v03')").fetchone()[0]:
            db.execute(DDL)
        existing = db.execute("SELECT count(*) FROM order_items").fetchone()[0]
        if existing < count:
            # Draw both random values in series order, before the planner chooses a
            # join strategy. A staged upgrade to --full must match a clean full seed.
            db.execute("SELECT setseed(0.42)")
            db.execute("""
                WITH items AS MATERIALIZED (
                    SELECT n, 1+floor(random()^3*2000)::int pid,
                           1+floor(random()^3*5)::int quantity
                    FROM generate_series(1, %s::int) n
                )
                INSERT INTO order_items
                SELECT s.n, o.id, p.id, s.quantity, p.price, o.created_at
                FROM items s
                JOIN orders o ON o.id=1+mod(s.n-1,50000)
                JOIN products p ON p.id=s.pid
                ORDER BY s.n
                ON CONFLICT (id) DO NOTHING
            """, (count,))
        db.execute("ANALYZE customers, products, orders, order_items")
