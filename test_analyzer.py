import unittest

from analyzer import candidates
from schema_seed import WORKLOAD


class AnalyzerTests(unittest.TestCase):
    def test_workload(self):
        expected = [
            ("orders", ("customer_id", "status", "created_at")),
            ("orders", ("status", "created_at")),
            ("order_items", ("product_id", "created_at")),
            ("products", ("category_id", "status", "price")),
            ("customers", ("city", "created_at")),
        ]
        for query, index in zip(WORKLOAD.values(), expected, strict=True):
            self.assertEqual(list(candidates(query)), [index])

    def test_equality_first(self):
        query = "SELECT * FROM orders WHERE id > 3 AND status='paid' ORDER BY created_at DESC"
        self.assertEqual(list(candidates(query)), [("orders", ("status", "id", "created_at"))])

    def test_no_single_column(self):
        self.assertEqual(list(candidates("SELECT * FROM orders WHERE id=1")), [])
