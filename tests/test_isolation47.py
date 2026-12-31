import json
import os

from fastapi.testclient import TestClient
import pytest

from db_settings import DatabaseSettings
from diagnostics import BusyError
import monitor_api
from resilience47 import budget, Isolation
from tools.gaps47 import run
from tools.release41 import fixture


def test_sizing_and_saturation():
    for value in (-1,0,True,2.7):
        with pytest.raises(ValueError):
            budget(20,value,2,2,1,2,2,3)
    assert budget(20,3,2,2,1,2,2,3)==dict(peak=20,headroom=0,per_worker=3,safe=True)
    assert not budget(20,4,2,2,1,2,2,3)["safe"]
    with pytest.raises(ValueError):
        Isolation({},1)
    gate = Isolation({"a":DatabaseSettings("dbname=one"),"alias":DatabaseSettings("dbname=one user=alias"),
                      "b":DatabaseSettings("dbname=two")},2)
    with gate.request("a"):
        with pytest.raises(BusyError),gate.request("alias"):
            pytest.fail()
        with gate.request("b"):
            assert gate.snapshot("alias")["group_active"]==1
    for exc in (BusyError,ValueError,TimeoutError):
        with pytest.raises(exc),gate.request("b"):
            raise exc()
    result = gate.snapshot("b")
    assert result["completed"]==result["timeouts"]==result["rejected"]==1
    assert result["age_s"]>=0 and result["failures"]==2 and not result["active"]


def test_gaps():
    assert run(*[os.environ["V34_TEST_DSN"]]*2)["events"]


def test_live_lock_health(monkeypatch):
    with fixture(os.environ["V34_TEST_DSN"],"sales") as (_,reader,admin,_):
        env = dict(TUNER_PROFILES=json.dumps(dict(a="TUNER_TARGET_A",b="TUNER_TARGET_B")),
                   TUNER_TARGET_A=reader,TUNER_TARGET_B="dbname=unused",TUNER_POOL_SIZE="2",
                   TUNER_KEY_SAMPLE="k"*32,TUNER_MONITOR_ACCESS='{"TUNER_KEY_SAMPLE":["a"]}')
        monkeypatch.delenv("TUNER_MONITOR_TOKEN",raising=False)
        for k,v in env.items():
            monkeypatch.setenv(k,v)
        with TestClient(monitor_api.app) as client:
            client.headers["Authorization"]="Bearer "+"k"*32
            assert client.get("/profiles/b/health").status_code==404
            assert client.get("/profiles/a/health").json()["age_s"] is None
            assert client.get("/profiles/a").json()["workload"]
            with admin.transaction():
                admin.execute("LOCK TABLE public.pg_stat_statements IN ACCESS EXCLUSIVE MODE")
                res = client.get("/profiles/a").json()
                assert res["warnings"]==["database_timeout"] and res["status"]=="partial"
            assert client.get('/profiles/a/health').json()['completed']==1
            with monitor_api.app.state.isolation.request("a"):
                assert client.get("/profiles/a").status_code==503
            assert client.get("/profiles/a").json()["workload"]
            status = client.get("/profiles/a/health")
            assert "password" not in status.text and "reader_" not in status.text
            stats = status.json()
            assert stats["timeouts"]==stats["rejected"]==stats["idle_connections"]==1
            assert stats["completed"]==3  # Two HTTP reports and the held admission slot.
