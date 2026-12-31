"""Synthetic clock and raw evidence integrity. These tests never measure endurance."""
from datetime import datetime,timedelta,timezone
import json

import pytest

from tools.audit47 import verify
from tools.soak47 import FAULTS, summarize


def test_reject_short_and_invalid_soak(tmp_path):
    begin = datetime(2026,1,1,tzinfo=timezone.utc)
    setup = dict(duration=28800,pace=1,windows=96,control="340dfd9",started=begin.isoformat())
    rows = []
    for i in range(96):
        resources = [dict(seconds=i*300+j*30,rss=1,handles=1,active=0,idle=2,queued=0,
                          connections=2,locks=0) for j in range(10)]
        end = 300*(i+1)
        rows.append(dict(window=i+1,resources=resources,candidate=[1.]*600,control=[1.]*600,
                         fault=dict(kind=FAULTS[i%3],outcome="test",recovery_ms=1.),
                         elapsed=end,utc=(begin+timedelta(seconds=end)).isoformat(),max_gap_s=1))
    report = summarize(rows,28800,[0]*4,1)
    report.update(normal_pairs=28800,started=setup["started"],finished=rows[-1]["utc"])

    def save():
        (tmp_path/"start.json").write_text(json.dumps(setup))
        (tmp_path/"summary.json").write_text(json.dumps(report))
        (tmp_path/"samples.jsonl").write_text("".join(json.dumps(r)+"\n" for r in rows))

    save()
    assert verify(tmp_path)["resources"]==960
    for obj,name,bad in [(setup,"duration",960),(report,"elapsed_s",200),
                         (rows[0],"elapsed",15),(rows[-1]["resources"][0],"locks",1),
                         (report,"passed",False),(rows[0],"candidate",["failed",1.])]:
        old = obj[name]
        obj[name] = bad
        save()
        with pytest.raises(ValueError):
            verify(tmp_path)
        obj[name] = old
    for duration,final,gap in [(959,[0]*4,1),(28800,[1,0,0,0],1),(28800,[0]*4,31)]:
        assert not summarize(rows,duration,final,gap)["passed"]
    rows[0]["resources"][0]["seconds"] = 70
    save()
    with pytest.raises(ValueError,match="Instrumentation"):
        verify(tmp_path)
