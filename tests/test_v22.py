import pytest

from anomaly import detect_anomalies, detect_ml_anomalies
from feedback_analyzer import feedback_summary


def run(i, estimate=20, actual=10, index="idx"):
    return (i, "today", "Q1", index, estimate, None, None, 100, 100-actual, actual)


def test_fallback_is_per_candidate():
    rows = [run(40, actual=-50)] + [run(i) for i in range(14)]
    rows += [run(i, index="other") for i in range(15, 30)]
    assert detect_ml_anomalies(rows) == detect_anomalies(rows) != []
    assert detect_ml_anomalies([]) == []


def test_ml_outlier():
    rows = [run(31, actual=95)] + [run(i, actual=i) for i in range(30)]
    assert not detect_anomalies(rows)
    assert any("IsolationForest" in alert for alert in detect_ml_anomalies(rows, grouped=True)[31])


def test_feedback():
    summary = feedback_summary([run(4), run(3, 0, 5), run(2, 0, 0), run(1, 0, -3)])
    assert summary == dict(count=4, mae_pp=4.5, mean_error_pp=2,
                           successful_pct=25, weak_pct=25, failed_pct=50)
    assert feedback_summary([])["mae_pp"] is None
