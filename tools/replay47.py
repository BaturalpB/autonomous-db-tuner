"""Exercise crashes on both sides of the reward commit using disposable databases."""
from pathlib import Path
import json
import os
from tempfile import TemporaryDirectory
from uuid import uuid4

import history
from bandit_agent import BanditAgent, Feedback
from orchestrator import replay_pending
from policy_backup import backup, restore
from tools.release41 import fixture


def exercise(dsn,root):
    policy = BanditAgent(root/"original.db")
    reference = BanditAgent(root/"reference.db")
    folder = root/"private"
    with fixture(dsn,"source") as (_,_,db,_), fixture(dsn,"stage") as (_,_,stage,_):
        history.ensure_history(db)
        history.record(db,"legacy","legacy",(None,None,None,10,9,10))
        for i in range(150):
            event = uuid4().hex
            reward = Feedback(context={"source":"demo"},action="add_index",before_ms=10,after_ms=5+i%8)
            payload = dict(reward.model_dump(),event_id=event,policy_status="pending")
            ident = history.record(db,"synthetic","test",(None,None,None,10,9,10),cycle=payload)
            reference.feedback(reward,event_id=event)
            if i<40:
                policy.feedback(reward,event_id=event)
            if i<20:
                history.acknowledge_policy(db,ident,event)
        stats = backup(db,policy,folder)
        report = restore(stage,folder,root/"new")
        agent = BanditAgent(root/"new/policy.db")
        retry = replay_pending(stage,agent)
        assert agent.state()==reference.state()
        assert stats["rows"]==151 and report["acknowledged"]==130 and report["new_rewards"]==110
        assert retry==0 and report["after"]==dict(events=150,delivered=150,pending=0)
        assert history.record(stage,"new","test",(None,None,None,10,9,10),cycle=payload)==152
        return dict(report,rows=stats["rows"],duplicate=0,lost=0,second_replay=retry,reference_match=True)


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    with TemporaryDirectory() as tmp:
        print(json.dumps(exercise(os.environ["LAB_A"],Path(tmp)),indent=2))
