import unittest
from unittest.mock import MagicMock
from health_score import health_score
from plan_diff import plan_diff


def scan(kind, table, cost):
    return {"Node Type": kind, "Relation Name": table, "Total Cost": cost}


class DiagnosticsTests(unittest.TestCase):
    def test_diff(self):
        first = scan("Seq Scan", "orders", 100)
        second = scan("Index Scan", "orders", 20)
        result = plan_diff([{"Plan": first}], second)
        self.assertTrue(result["scan_changed"])
        self.assertEqual(result["cost_drop_pct"], 80)

    def test_tree(self):
        a = scan("Seq Scan", "a", 1)
        b = scan("Seq Scan", "b", 2)
        join = {"Node Type": "Nested Loop", "Total Cost": 8, "Plans": [a, b]}
        result = plan_diff(join, dict(join, Plans=[b]))
        self.assertEqual([c["status"] for c in result["children"]], ["removed", "same"])
        self.assertEqual(plan_diff(dict(join, Plans=[b]), join)["children"][1]["status"], "added")

    def test_invalid(self):
        for value in ([], {"Plan": None}, {}, {"Node Type": "Sort", "Total Cost": -1}):
            with self.assertRaises(ValueError):
                plan_diff(value, scan("Seq Scan", "a", 1))

    def test_health_without_history(self):
        db = MagicMock()
        db.execute.return_value.fetchone.side_effect = [
            (900, 100, 0, 100), (900, 100, 2, 1), (20,), (0,), (False,)]
        result = health_score(db)
        self.assertEqual([p["score"] for p in result["breakdown"]], [95, 100, 0, 90, 50])
        self.assertEqual(result["score"], 67)
        db.transaction.assert_called_once_with(force_rollback=True)
