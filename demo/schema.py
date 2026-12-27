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
