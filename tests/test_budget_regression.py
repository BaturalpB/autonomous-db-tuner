from contextlib import nullcontext
from unittest.mock import MagicMock

import psycopg
import pytest

import budget_optimizer as budget
import simulator


def test_weighted_overlap(monkeypatch):
    # Two alternatives accelerate the same hot query. C covers a second query.
    gains = {"A":[70,0],"B":[60,0],"C":[0,90]}
    options = [(name, dict(index=name,size_bytes=1,query_gains=row,cost_drop=sum(row)))
               for name,row in gains.items()]
    def combined(db, queries, group):
        joint = [max((item["query_gains"][i] for item in group),default=0) for i in range(2)]
        return dict(joint_gains=joint,combined_cost_drop=sum(joint))
    monkeypatch.setattr(budget,"optimization_session",lambda db:nullcontext())
    monkeypatch.setattr(budget,"simulate_options",lambda *_:options)
    monkeypatch.setattr(budget,"simulate_combined",combined)
    report,_ = budget.plan_budget(MagicMock(),["q1","q2"],2,weights=[1000,100])
    assert {item["index"] for item in report["selected"]} == {"A","C"}
    assert report["objective"] == 790
    assert report["joint_gains"] == [70,90]
    with pytest.raises(ValueError,match="Invalid budget"):
        budget.optimize_budget(None,-1)


@pytest.mark.parametrize("error,closed,fatal",[
    (psycopg.errors.InvalidParameterValue,False,False),
    (psycopg.errors.QueryCanceled,False,True),
    (psycopg.errors.LockNotAvailable,False,True),
    (psycopg.OperationalError,True,True)])
def test_hypopg_failures(error,closed,fatal):
    db = MagicMock()
    db.closed = closed
    db.execute.side_effect = [None,error(),None]
    results = simulator.simulate_options(db,[],specs=[MagicMock()])
    if fatal:
        with pytest.raises(error):
            list(results)
    else:
        assert list(results) == []
    assert db.execute.call_count == (2 if closed else 3)
    if not closed:
        assert "hypopg_reset" in db.execute.call_args.args[0]
