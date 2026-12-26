from contextlib import nullcontext

import pytest
import config_tuner as tuner


class DB:
    def execute(self, statement):
        pass


@pytest.mark.parametrize("n,method,adaptive", [(3,"tpe",0),(5,"tpe",0),(8,"tpe",3),(8,"random",0)])
def test_budget(monkeypatch, n, method, adaptive):
    monkeypatch.setattr(tuner, "optimization_session", lambda db: nullcontext())
    samples = []
    monkeypatch.setattr(tuner, "runtime", lambda db, q: samples.append(q) or 1)
    result = tuner.tune_config(DB(), n, strategy=method, queries=["q"])
    assert len(samples) == n+1
    assert result["tpe_trials"] == adaptive


def test_invalid_strategy():
    with pytest.raises(ValueError):
        tuner.tune_config(None, strategy="unknown")
