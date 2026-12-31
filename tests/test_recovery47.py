import json
import os

import psycopg
import pytest

from bandit_agent import BanditAgent
import history
import policy_backup as b
from tools.replay47 import exercise


def test_replay_two_crash_points(tmp_path):
    result = exercise(os.environ["V34_TEST_DSN"],tmp_path)
    assert result["before"]==dict(events=150,delivered=40,pending=130)


def test_backup_fail_closed(db,tmp_path,monkeypatch):
    agent = BanditAgent(tmp_path/"policy.db")
    archive,stage = tmp_path/"backup",tmp_path/"stage"
    with pytest.raises(ValueError,match="Missing"):
        b.backup(db,agent,archive)
    with db.transaction(),pytest.raises(ValueError,match="idle"):
        b.backup(db,agent,archive)
    history.ensure_history(db)
    with agent.store() as store:
        data = dict(context={"source":"demo"},action="no_op",before_ms=1,after_ms=1,
                    policy_status="applied",event_id="evt")
        rows = [dict(cycle_metrics=data)]
        for error,items in [("Different",rows),("Ambiguous",rows*2),
                            ("Ambiguous",[dict(cycle_metrics=dict(data,policy_status="x"))])]:
            with pytest.raises(ValueError,match=error):
                b.ledger(items,store)
        store.execute("INSERT INTO policy_events VALUES ('other','demo')")
        with pytest.raises(ValueError,match="Different"):
            b.ledger([],store)
        store.execute("DELETE FROM policy_events")
    with psycopg.connect(os.environ["V34_TEST_DSN"],dbname=db.info.dbname) as second:
        second.execute("LOCK TABLE public.tuning_history IN ROW EXCLUSIVE MODE")
        with pytest.raises(psycopg.errors.LockNotAvailable):
            b.backup(db,agent,tmp_path/"busy")
    evidence = b.backup(db,agent,archive)
    with pytest.raises(ValueError,match="empty"):
        b.restore(db,archive,stage)
    db.execute("DROP TABLE public.tuning_history")
    manifest = archive/"manifest.json"
    for changes,error in [(dict(version=0),"Damaged"),(dict(events=17),"Manifest")]:
        manifest.write_text(json.dumps(dict(evidence,**changes)))
        with pytest.raises(ValueError,match=error):
            b.restore(db,archive,tmp_path/error)
    manifest.write_text(json.dumps(evidence))
    with monkeypatch.context() as patch:
        patch.setattr(b,"replay_pending",lambda *_:next(batches))
        batches = iter([1,0])
        with pytest.raises(ValueError,match="Replay mismatch"):
            b.restore(db,archive,stage)
        assert not (stage/"ready.json").exists()
    assert not b.restore(db,archive,tmp_path/"fresh")["new_rewards"]
    (archive/"policy.db").write_bytes(b"tampered")
    with pytest.raises(ValueError,match="Damaged"):
        b.restore(db,archive,tmp_path/"damaged")
