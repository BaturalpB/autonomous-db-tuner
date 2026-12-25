import pytest
from fastapi.testclient import TestClient

import api
from bandit_agent import ACTIONS, BanditAgent, Context, Feedback, Recommendation


@pytest.fixture
def agent(tmp_path):
    return BanditAgent(tmp_path / "policy.db")


def test_normalized_reward():
    data = dict(context=Context(), action="add_index", before_ms=100)
    assert Feedback(**data, after_ms=40, storage_penalty=.1,
                    write_overhead_penalty=.2).reward() == pytest.approx(.3)
    assert Feedback(**data, after_ms=500).reward() == -1


def test_ucb_exploration_and_persistence(agent):
    ctx = Context(cardinality_error=True, rewrite_candidate=True)
    req = Recommendation(context=ctx)
    seen = set()
    for _ in ACTIONS:
        action = agent.recommend(req)["action"]
        seen.add(action)
        agent.feedback(Feedback(context=ctx, action=action, before_ms=10,
                                after_ms=1 if action == "rewrite_query" else 12))
    assert seen == set(ACTIONS)
    choice = BanditAgent(agent.path).recommend(req)
    assert choice["action"] == "rewrite_query"
    assert choice["confidence"] > 0


def test_context_specific_epsilon(agent):
    for cost, action in [(10, "add_index"), (2000, "tune_config")]:
        ctx = Context(cost=cost)
        agent.feedback(Feedback(context=ctx, action=action, before_ms=10, after_ms=2))
    for cost, action in [(10, "add_index"), (2000, "tune_config")]:
        req = Recommendation(context=Context(cost=cost), strategy="epsilon_greedy", epsilon=0)
        assert agent.recommend(req)["action"] == action
        req.epsilon = 1
        assert agent.recommend(req) == agent.recommend(req)
    assert agent.recommend(Recommendation(context=Context(query_type="insert")))["action"] == "no_op"


def test_warm_start_once(agent):
    rows = [(1, None, "Q1", "idx", 60, None, None, 100, 50, 50)]
    assert agent.warm_start(rows)["count"] == 1
    assert BanditAgent(agent.path).warm_start(rows)["count"] == 0
    arm = agent.state()["arms"]["add_index"]
    assert arm["count"] == 1
    assert arm["mean_reward"] == .5


def test_api(monkeypatch, agent):
    monkeypatch.setattr(api, "agent", agent)
    client = TestClient(api.app)
    ctx = {"cardinality_error": True}
    result = client.post("/agent/recommend", json={"context": ctx}).json()
    assert result["action"] == "analyze_stats"
    payload = dict(context=ctx, action=result["action"], before_ms=10, after_ms=5)
    assert client.post("/agent/feedback", json=payload).json()["reward"] == .5
    payload["before_ms"] = 0
    assert client.post("/agent/feedback", json=payload).status_code == 422
    assert client.get("/agent/state").json()["arms"]["analyze_stats"]["count"] == 1
