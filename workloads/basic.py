"""Small, repeatable commerce workload in a dedicated namespace."""

WORKLOAD = {
    "Q1": """SELECT o.id, c.email, o.created_at FROM orders o
             JOIN customers c ON c.id=o.customer_id
             WHERE o.customer_id=1 AND o.status='paid'
             AND o.created_at >= current_date - 180
             ORDER BY o.created_at DESC LIMIT 20""",
    "Q2": """SELECT o.id, c.city, o.created_at FROM orders o
             JOIN customers c ON c.id=o.customer_id
             WHERE o.status='cancelled' AND o.created_at >= current_date - 90
             ORDER BY o.created_at DESC LIMIT 30""",
    "Q3": """SELECT p.name, i.quantity, i.created_at FROM order_items i
             JOIN products p ON p.id=i.product_id
             WHERE i.product_id=1 AND i.created_at >= current_date - 120
             ORDER BY i.created_at DESC LIMIT 15""",
    "Q4": """SELECT name, price FROM products WHERE category_id=3
             AND status='active' AND price BETWEEN 50 AND 900
             ORDER BY price DESC LIMIT 10""",
    "Q5": """SELECT email FROM customers WHERE city='Izmir'
             AND created_at >= current_date - 600
             ORDER BY created_at DESC LIMIT 25""",
}


def run_workload(db):
    for _ in range(5):
        for query in WORKLOAD.values():
            db.execute(query).fetchall()
