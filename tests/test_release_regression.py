"""Release checks for the existing training, validation and replay pipelines."""
import json
import os
from pathlib import Path
from types import SimpleNamespace

import psycopg
import pytest

import agent_eval as agent
import dataset_builder as dataset
import external_validation as external
import ml_predictor as ml


def test_atomic_csv(tmp_path):
    path = tmp_path / "data" / "metrics.csv"
    rows = [dict(id=i, ms=2*i) for i in range(1000)]
    assert dataset.write_dataset(rows, path) == 1000
    original = path.read_bytes()
    assert len(original.splitlines()) == 1001
    with pytest.raises(RuntimeError, match="Incomplete"):
        dataset.write_dataset(rows[:999], path)
    assert path.read_bytes() == original


def test_external_validation(tmp_path, monkeypatch):
    dsn = os.getenv("V34_TEST_DSN")
    if not dsn:
        pytest.skip("Needs disposable PostgreSQL")
    monkeypatch.setattr(ml, "ROOT", tmp_path)
    monkeypatch.setattr(ml, "MODEL", tmp_path / "test.joblib")
    with pytest.raises(SystemExit):
        ml.read_model()
    data = tmp_path / "data/query_metrics.csv"
    data.parent.mkdir()
    header = "query_id,total_cost,shared_hit_blocks,execution_time_ms\n"
    data.write_text(header+"a-0,1,2,3\n")
    with pytest.raises(SystemExit, match="two query templates"):
        ml.train()
    data.write_text(header+"".join(f"q{i%5}-{i},{i},{i+1},{2*i}\n" for i in range(20)))
    ml.train()
    plan = {"Node Type":"Seq Scan","Total Cost":3,"Startup Cost":0,"Plan Rows":1,"Plan Width":8}
    predict = ml.load_predictor()
    assert predict(plan) >= 0 and predict({**plan, "Shared Hit Blocks": 2}) >= 0

    def connect(dbname, **params):
        if dbname != "tunerdb":
            assert dbname.startswith("external_")
            return psycopg.connect(dsn,dbname=dbname,autocommit=True,prepare_threshold=None)
        return psycopg.connect(dsn,autocommit=True)
    monkeypatch.setattr(external, "psycopg", SimpleNamespace(connect=connect))
    monkeypatch.setattr(external, "dotenv_values", lambda _: {"POSTGRES_PASSWORD": ""})
    result = external.run()
    assert len(result["rows"]) == 80 and result["features"] == ["total_cost"]
    assert all(r["actual_ms"] >= 0 and r["baseline_ms"] == 19 for r in result["rows"])
    assert external.metrics([{"actual_ms":1,"p":2}],"p")["r2"] is None
    bad = SimpleNamespace(planner_model_=(["shared_hit_blocks"],None))
    monkeypatch.setattr(ml,"read_model",lambda: ([],bad))
    with pytest.raises(ValueError, match="Execution counters"):
        external.run()


def test_policy_replay():
    rows = json.loads(Path(agent.__file__).with_name("agent-v381.json").read_text())["rows"]
    with pytest.raises(ValueError):
        agent.replay([], "random", 7)
    result = agent.evaluate(rows)
    for policy in agent.METHODS:
        for epochs in result[policy]:
            assert [e["split"] for e in epochs] == ["train"]*8+["holdout"]
            assert epochs[-1]["n"] == 6
            assert epochs[-1]["regret"] >= 0
    assert result["no_op"][0][-1]["actions"] == ["no_op"]*6


def test_replay_cli(monkeypatch, capsys):
    import runpy
    import sys
    path = Path(agent.__file__).with_name("agent-v381.json")
    before = path.read_bytes()
    monkeypatch.setattr(sys,"argv",["agent_eval.py","--output",str(path)])
    runpy.run_path(agent.__file__,run_name="__main__")
    lines = capsys.readouterr().out.splitlines()
    assert [line.split()[0] for line in lines] == list(agent.METHODS)
    assert all("holdout regret" in line for line in lines)
    assert path.read_bytes() == before


def test_two_cluster_guard(monkeypatch, tmp_path):
    import sys
    from tools import release41
    dsn = os.getenv("V34_TEST_DSN")
    if not dsn:
        pytest.skip("Requires isolated PostgreSQL")
    monkeypatch.setattr(sys,"path",sys.path.copy())
    monkeypatch.setattr(sys,"argv",["release41.py",str(tmp_path)])
    with pytest.raises(ValueError, match="extracted"):
        release41.main()
    (tmp_path/"monitor.py").touch()
    monkeypatch.setenv("LAB_A",dsn)
    monkeypatch.setenv("LAB_B",dsn)
    with psycopg.connect(dsn,autocommit=True) as db:
        def inventory():
            return db.execute("SELECT datname FROM pg_database WHERE datname LIKE 'tuner_lab_%' "
                              "UNION SELECT rolname FROM pg_roles WHERE rolname LIKE 'reader_%' ORDER BY 1").fetchall()
        before = inventory()
        with pytest.raises(ValueError,match="independent"):
            release41.main()
        assert inventory() == before


def test_lab_cli_requires_dsn(tmp_path,monkeypatch,capsys):
    import sys
    import index_lab
    file = tmp_path/"lab.json"
    file.write_text("[]")
    monkeypatch.delenv("TUNER_LAB_DSN",raising=False)
    monkeypatch.setattr(sys,"argv",["index_lab.py",str(file),"--budget-bytes","10000"])
    with pytest.raises(SystemExit) as error:
        index_lab.main()
    assert error.value.code == 2
    assert "disposable clone" in capsys.readouterr().err
