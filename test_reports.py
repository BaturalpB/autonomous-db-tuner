import json
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

from dba_report import dba_report, markdown
from root_cause import observe, root_cause


def sample(i, after):
    return (i, datetime(2026, 1, i, tzinfo=timezone.utc), "Q1", "orders (id)",
            0, None, None, 10, after, 100 - after * 10)


def test_incident_evidence():
    observation = dict(status="ok", rewrite={"select_star": "limit columns"},
                       cardinality=[{"node": "Scan", "estimated": 1, "actual": 5000,
                                     "advice": "ANALYZE"}])
    with patch("root_cause.recent_history", return_value=[sample(2, 12), sample(1, 4)]), \
         patch("root_cause.observe", return_value=observation) as check:
        result = root_cause(MagicMock())
    check.assert_called_once()
    assert [r["id"] for r in result["timeline"]] == [1, 2]
    incident, = result["incidents"]
    assert incident["previous_id"] == 1
    assert len(incident["possible_causes"]) == 3
    with patch("dba_report.root_cause", return_value=result), \
         patch("dba_report.health_score", return_value={"score": 100, "breakdown": []}):
        report = dba_report(MagicMock())
    assert report["average_gain_pct"] == 20
    assert report["issue_count"] == 3
    assert "20.00" in markdown(json.loads(json.dumps(report)))


def test_empty_history():
    with patch("root_cause.recent_history", return_value=[]), \
         patch("dba_report.health_score", return_value={"score": 100, "breakdown": []}):
        report = dba_report(MagicMock())
    assert report["average_gain_pct"] is None
    assert report["incident_count"] == report["query_count"] == 0


def test_history_sql_is_static_only():
    db = MagicMock()
    assert observe(db, "SELECT * FROM orders")["status"] == "static_only"
    db.execute.assert_not_called()


def test_no_causal_claim_for_latency_spike():
    history = [sample(6, 8)] + [sample(i, 4) for i in range(5, 0, -1)]
    with patch("root_cause.recent_history", return_value=history), \
         patch("root_cause.observe", return_value={"rewrite": {}, "cardinality": []}):
        incident, = root_cause(MagicMock())["incidents"]
    assert not incident["possible_causes"]
