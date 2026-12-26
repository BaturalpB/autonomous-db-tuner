import json
from math import sqrt

import pytest

import external_validation as ev


def test_metrics():
    rows = [dict(actual_ms=1, p=1), dict(actual_ms=3, p=5)]
    assert ev.metrics(rows, "p") == dict(mae_ms=1, rmse_ms=sqrt(2), r2=-1)
    assert ev.metrics(rows[:1], "p")["r2"] is None


def test_prediction_first(monkeypatch):
    events = []
    monkeypatch.setattr(ev, "explain", lambda db, q: {"Total Cost": 1})
    monkeypatch.setattr(ev, "runtime", lambda *a, **kw: events.append("measure") or 3)
    rows = ev.collect(None, lambda plan: events.append("predict") or 2, 4)
    assert events == ["predict", "measure"] * 80
    assert len({(r["template"], r["k"]) for r in rows}) == 80


def test_report():
    report = json.loads((ev.ml.ROOT / "external-v383.json").read_text())
    rows = report["rows"]
    assert len(rows) == 80
    assert len({r["baseline_ms"] for r in rows}) == 1
    for key in ("predicted_ms", "baseline_ms"):
        assert ev.metrics(rows, key) == pytest.approx(report["scores"]["all"][key])
