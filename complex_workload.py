"""Complex commerce reports for verification and concurrent replay."""

from functools import partial

from analyzer import candidates
from history import ensure_history, record
from schema_seed import seed
from simulator import simulate

WORKLOAD = {
    "C1": """SELECT c.city, p.category_id, sum(i.quantity*i.unit_price) revenue
             FROM customers c JOIN orders o ON o.customer_id=c.id
             JOIN order_items i ON i.order_id=o.id JOIN products p ON p.id=i.product_id
             WHERE o.status='paid' AND o.created_at >= current_date-30
             GROUP BY c.city, p.category_id HAVING count(*) >= 5
             ORDER BY revenue DESC LIMIT 20""",
    "C2": """WITH totals AS (
                 SELECT i.order_id, sum(i.quantity*i.unit_price) amount
                 FROM order_items i GROUP BY i.order_id)
             SELECT c.email, sum(t.amount) spend FROM customers c
             JOIN orders o ON o.customer_id=c.id JOIN totals t ON t.order_id=o.id
             WHERE c.city='Izmir' AND c.created_at >= current_date-450
             GROUP BY c.email HAVING sum(t.amount)>500 ORDER BY spend DESC LIMIT 20""",
    "C3": """SELECT p.name, sum(i.quantity) units FROM products p
             JOIN order_items i ON i.product_id=p.id
             WHERE p.category_id=3 AND p.status='active'
             AND p.price > (SELECT avg(x.price) FROM products x WHERE x.category_id=3)
             GROUP BY p.id, p.name ORDER BY units DESC LIMIT 20""",
    "C4": """SELECT o.customer_id, count(*) purchases FROM orders o
             WHERE o.status='pending' AND o.customer_id < 100
             AND EXISTS (SELECT 1 FROM order_items i WHERE i.order_id=o.id AND i.quantity>2)
             GROUP BY o.customer_id HAVING count(*)>1 ORDER BY purchases DESC LIMIT 20""",
    "C5": """SELECT date_trunc('week', i.created_at) week_start,
                    count(DISTINCT o.customer_id), sum(i.quantity)
             FROM order_items i JOIN orders o ON o.id=i.order_id
             WHERE i.product_id=1 AND i.created_at >= current_date-90
             GROUP BY 1 ORDER BY 1""",
}


def evaluate(db, workload, verify, predict=None, raw=False):
    rows = []
    # Replay known literals because pg_stat_statements replaces them with $n.
    for label, query in workload.items():
        for table, columns in candidates(query):
            index = f"{table} ({', '.join(columns)})"
            save = partial(record, db, label, index) if verify else None
            metrics = simulate(db, query, table, columns, verify, predict, save, raw=raw)
            rows.append([label, index, *metrics])
    return rows


def run_complex(db, full=False, predict=False):
    db.execute("SET search_path = tuner_v03, public")
    db.execute("SET statement_timeout = '60s'")
    db.execute("SET lock_timeout = '5s'")
    seed(db, full)
    ensure_history(db)
    model = None
    if predict:
        from ml_predictor import load_predictor
        model = load_predictor()
    return evaluate(db, WORKLOAD, True, model)
