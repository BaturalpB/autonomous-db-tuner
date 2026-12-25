import unittest
from unittest.mock import MagicMock

from cardinality_analyzer import analyze_plan
from rewrite_advisor import advise


class AdvisorTests(unittest.TestCase):
    def test_patterns(self):
        result = advise("""SELECT o.* FROM orders o WHERE EXTRACT(YEAR FROM o.created_at)=2024
            AND o.status LIKE '%id' AND o.id NOT IN (SELECT id FROM customers) OFFSET 10000""")
        self.assertEqual(set(result["issues"]), {"select_star", "extract_year", "leading_wildcard",
                                                "not_in", "high_offset"})
        self.assertIn("2025-01-01", result["rewritten_sql"])
        self.assertIn("not_in", advise(result["rewritten_sql"])["issues"])

    def test_expression(self):
        ddl, = advise("SELECT id FROM customers c WHERE lower(c.email)='x'")["expression_indexes"]
        self.assertIn('LOWER("email")', ddl)

    def test_reject_writes(self):
        for query in ("DELETE FROM orders", "SELECT 1; SELECT 2", "SELECT * INTO x FROM orders",
                      "WITH d AS (DELETE FROM orders RETURNING id) SELECT * FROM d"):
            with self.assertRaises(ValueError):
                advise(query)

    def test_skip_functions(self):
        db = MagicMock()
        advise("SELECT pg_sleep(5) FROM orders", db, cardinality=True)
        db.execute.assert_not_called()

    def test_cardinality(self):
        scan = {"Node Type": "Seq Scan", "Plan Rows": 10000, "Actual Rows": 0,
                "Relation Name": "orders"}
        root = {"Node Type": "Join", "Plan Rows": 120, "Actual Rows": 1200,
                "Plans": [scan, dict(scan, **{"Actual Loops": 0})]}
        join, leaf = analyze_plan(root)
        self.assertEqual(join["ratio"], 10)
        self.assertIn("extended statistics", join["advice"])
        self.assertTrue(leaf["unbounded"])
        self.assertIn("ANALYZE", leaf["advice"])
