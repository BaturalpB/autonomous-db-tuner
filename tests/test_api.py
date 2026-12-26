from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

import api


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(api, "connect", MagicMock())
    with TestClient(api.app) as http:
        yield http


def test_health(client, monkeypatch):
    estimator = SimpleNamespace(
        planner_model_=(["plan_rows"], object()),
        metadata_={"planner_model": {"GroupKFold": {"mae_ms": 3.2, "r2": 0.7}}},
    )
    monkeypatch.setattr(api, "model", lambda: ([], estimator))
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["groupkfold_mae_ms"] == 3.2
    assert response.json()["groupkfold_r2"] == 0.7


def test_legacy_metrics_are_not_planner_scores(client, monkeypatch):
    estimator = SimpleNamespace(
        planner_model_=([], object()),
        metadata_={"best_model": "X", "scores": {"X": {"GroupKFold": {"r2": 0.9}}}},
    )
    monkeypatch.setattr(api, "model", lambda: ([], estimator))
    assert client.get("/health").json()["groupkfold_r2"] is None


@pytest.mark.parametrize("path,service,payload", [
    ("/health-score", "health_score", {"score": 85}),
    ("/root-cause", "root_cause", {"incidents": []}),
    ("/reports/dba", "dba_report", {"issue_count": 0}),
])
def test_report_routes(client, monkeypatch, path, service, payload):
    monkeypatch.setattr(api, service, lambda db, **kwargs: payload)
    response = client.get(path)
    assert response.status_code == 200
    assert response.json() == payload


def test_feedback_endpoint(client, monkeypatch):
    monkeypatch.setattr(api, "recent_history", lambda db: [(1, None, "Q", "idx", 12, None, None, 100, 80, 20)])
    response = client.get("/feedback/summary")
    assert response.status_code == 200
    assert response.json()["mean_error_pp"] == -8
