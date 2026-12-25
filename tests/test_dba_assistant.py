from unittest.mock import MagicMock

import httpx
import pytest
from fastapi.testclient import TestClient

import api
import dba_assistant as assistant


@pytest.fixture
def snapshot(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(assistant.psycopg, "connect", MagicMock())
    monkeypatch.setattr(assistant, "recent_history", lambda db: [
        (1, None, "secret", "secret", 24, None, None, 10, 8, 20)])
    monkeypatch.setattr(assistant, "health_score", lambda db: {"score": 85, "breakdown": []})
    monkeypatch.setattr(assistant, "root_cause", lambda db, rows: {
        "generated_at": "2026-12-25", "observations": {},
        "timeline": [{"query": "secret", "alerts": ["secret"], "gain_pct": 20}],
        "incidents": [{"type": "INCIDENT", "measurement_id": 1, "query": "secret",
                       "possible_causes": []}]})
    monkeypatch.setattr(assistant.httpx, "post", lambda *a, **kw: pytest.fail("Network"))


def test_offline(snapshot):
    result = assistant.ask("MAE ve başarı oranı?")
    assert result == assistant.ask("MAE ve başarı oranı?")
    assert result["mode"] == "fallback"
    assert "4.00" in result["answer"] and "%100.00" in result["answer"]
    assert "secret" not in str(result)
    assert result["evidence"]["report"]["average_gain_pct"] == 20


def test_endpoint(snapshot):
    client = TestClient(api.app)
    response = client.post("/assistant/ask", json={"question": "Sağlık ve olaylar?"})
    assert response.status_code == 200
    data = response.json()
    assert data["mode"] == "fallback"
    assert "85/100" in data["answer"] and "INCIDENT" in data["answer"]
    assert data["evidence"]["incidents"][0]["measurement_id"] == 1
    for invalid in ("", "  ", "x" * 2001):
        assert client.post("/assistant/ask", json={"question": invalid}).status_code == 422


def test_gemini(snapshot, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "fake-key")
    post = MagicMock()
    post.return_value.json.return_value = {"candidates": [
        {"content": {"parts": [{"text": "Sağlık puanı 85."}]}}]}
    monkeypatch.setattr(assistant.httpx, "post", post)
    result = assistant.ask("Sağlık? postgresql://user:secret@host/db")
    assert result["mode"] == "llm"
    body = str(post.call_args.kwargs["json"])
    assert "85" in body and "secret" not in body and "fake-key" not in body
    post.side_effect = httpx.TimeoutException("secret")
    assert assistant.ask("Sağlık")["mode"] == "fallback"


def test_unavailable(monkeypatch):
    monkeypatch.setattr(assistant.psycopg, "connect",
                        MagicMock(side_effect=assistant.psycopg.Error("secret")))
    result = assistant.ask("Özet")
    assert result["evidence"] == {} and "secret" not in str(result)
