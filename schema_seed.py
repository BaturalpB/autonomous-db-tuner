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

DDL = """
CREATE SCHEMA tuner_v03;
CREATE TABLE customers (
 id int PRIMARY KEY, email text UNIQUE NOT NULL, city text NOT NULL,
 created_at timestamp NOT NULL);
CREATE TABLE products (
 id int PRIMARY KEY, name text NOT NULL, category_id int NOT NULL,
 price numeric(10,2) NOT NULL, status text NOT NULL, created_at timestamp NOT NULL);
CREATE TABLE orders (
 id int PRIMARY KEY, customer_id int NOT NULL REFERENCES customers,
 status text NOT NULL, created_at timestamp NOT NULL);
CREATE TABLE order_items (
 id int PRIMARY KEY, order_id int NOT NULL REFERENCES orders,
 product_id int NOT NULL REFERENCES products, quantity int NOT NULL,
 unit_price numeric(10,2) NOT NULL, created_at timestamp NOT NULL);
INSERT INTO customers
 SELECT n, 'user'||n||'@example.com',
 CASE WHEN random()<0.7 THEN 'Istanbul' WHEN random()<0.5 THEN 'Ankara' ELSE 'Izmir' END,
 current_date - 366 - random()*interval '365 days' FROM generate_series(1,10000) n;
INSERT INTO products
 SELECT n, 'Product '||n, 1+floor(random()^2*40), 10+random()*990,
 CASE WHEN random()<0.9 THEN 'active' ELSE 'inactive' END, current_date - 732
 FROM generate_series(1,2000) n;
INSERT INTO orders
 SELECT n, 1+floor(random()^3*10000),
 CASE WHEN random()<0.75 THEN 'paid' WHEN random()<0.8 THEN 'pending' ELSE 'cancelled' END,
 current_date - random()*interval '365 days' FROM generate_series(1,50000) n;
"""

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


def run_workload(db):
    for _ in range(5):
        for query in WORKLOAD.values():
            db.execute(query).fetchall()
