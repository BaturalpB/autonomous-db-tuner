import json
from pathlib import Path

import pytest

from agent_eval import Context, BanditAgent, replay, score


def test_reward_and_regret():
    ctx = Context()
    same = dict(before_ms=100, after_ms=100)
    index = dict(before_ms=100, after_ms=70, storage_penalty=.1, write_overhead_penalty=.05)
    outcomes = dict(add_index=index, no_op=same, tune_config=same)
    assert score(ctx, "no_op", outcomes)[1] == pytest.approx(.15)
    index["write_overhead_penalty"] = .25
    selected, gap = score(ctx, "add_index", outcomes)
    assert selected.reward() == pytest.approx(-.05)
    assert gap == pytest.approx(.05)
    del outcomes["no_op"]
    assert score(ctx, "add_index", outcomes)[1] is None
    with pytest.raises(ValueError, match="missing"):
        score(ctx, "no_op", outcomes)
    with pytest.raises(ValueError, match="Unavailable"):
        score(ctx, "rewrite_query", outcomes)


def test_feedback_isolation(monkeypatch):
    calls = []
    original = BanditAgent.feedback

    def track(self, observation):
        calls.append((self.path, observation.action))
        return original(self, observation)

    monkeypatch.setattr(BanditAgent, "feedback", track)
    ctx = Context(index_candidate=False)
    rows = [dict(cycle=i, context=ctx.model_dump(), outcomes={
        arm: dict(before_ms=10, after_ms=10) for arm in ctx.available()}) for i in (0, 4)]
    result = replay(rows, "ucb1", 42)
    assert [a for _, a in calls] == [epoch["actions"][0] for epoch in result[:-1]]
    assert not calls[0][0].exists()
    assert result == replay(rows, "ucb1", 42)
    assert calls[0][0] != calls[-1][0]


def test_frozen_replay():
    data = json.loads((Path(__file__).parents[1] / "agent-v381.json").read_text())
    assert replay(data["rows"], "ucb1", 7) == data["results"]["ucb1"][0]
