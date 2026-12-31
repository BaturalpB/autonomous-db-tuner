from unittest.mock import Mock

from fastapi.testclient import TestClient
import pytest

from monitor_api import access_rules, app
from monitor_pool import MonitorPool


@pytest.mark.parametrize("value", [
    "", "{}", "[]", '{"TUNER_KEY_A":["missing"]}', '{"TUNER_KEY_A":[]}',
    '{"TUNER_KEY_A":["sales","sales"]}', '{"TUNER_KEY_A":"sales"}',
    '{"TUNER_KEY_A":["sales"],"TUNER_KEY_A":["clinic"]}',
    '{"TUNER_KEY_A":["sales"],"TUNER_KEY_B":["clinic"]}',
    '{"TUNER_KEY_UNKNOWN":["sales"]}', '{"DATABASE_URL":["sales"]}'
])
def test_invalid_rules(value):
    env = dict(TUNER_KEY_A="x"*32, TUNER_KEY_B="x"*32, TUNER_MONITOR_ACCESS=value)
    with pytest.raises(ValueError, match="^Invalid monitor access configuration$"):
        access_rules(env, ["sales", "clinic"])


def test_scope_and_rotation(monkeypatch):
    monkeypatch.setenv("TUNER_PROFILES", '{"sales":"TUNER_TARGET_S","clinic":"TUNER_TARGET_C"}')
    monkeypatch.setenv("TUNER_TARGET_S", "dbname=s")
    monkeypatch.setenv("TUNER_TARGET_C", "dbname=c")
    monkeypatch.setenv("TUNER_MONITOR_ACCESS",
                       '{"TUNER_KEY_A":["sales"],"TUNER_KEY_B":["clinic","sales"]}')
    monkeypatch.setenv("TUNER_KEY_A", "a"*32)
    monkeypatch.setenv("TUNER_KEY_B", "b"*32)
    monkeypatch.setenv("TUNER_MONITOR_TOKEN", "legacy"*6)
    with pytest.raises(ValueError):
        with TestClient(app):
            pass
    monkeypatch.delenv("TUNER_MONITOR_TOKEN")
    inspect = Mock(return_value={"read_only": True})
    monkeypatch.setattr("monitor_api.inspect_target", inspect)
    auth = {"Authorization": "Bearer " + "a"*32}
    with TestClient(app) as client:
        assert client.get("/profiles", headers=auth).json() == ["sales"]
        for path in ("clinic", "unknown"):
            r = client.get("/profiles/" + path, headers=auth)
            assert r.status_code == 404 and r.json() == {"detail": "Unknown profile"}
        inspect.assert_not_called()
        assert client.get("/profiles/sales", headers=auth).status_code == 200
        assert client.get("/profiles", headers=list(auth.items())*2).status_code == 401
        admin = {"Authorization": "Bearer " + "b"*32}
        assert client.get("/profiles", headers=admin).json() == ["clinic","sales"]
        assert client.get("/profiles/clinic", headers=admin).headers["cache-control"] == "no-store"
    monkeypatch.setenv("TUNER_KEY_A", "c"*32)
    with TestClient(app) as client:
        assert client.get("/profiles", headers=auth).status_code == 401
        assert client.get("/profiles", headers={"Authorization": "Bearer " + "c"*32}).json() == ["sales"]


@pytest.mark.parametrize("phase", ["BEGIN", "ROLLBACK", "DISCARD"])
def test_cleanup_exception_releases_slot(phase):
    pool = MonitorPool(1)
    target = Mock()
    db = target.connect.return_value
    executed = []
    def fail_at(statement):
        executed.append(statement.split()[0])
        if executed[-1] == phase:
            raise RuntimeError("disconnected")
    db.execute.side_effect = fail_at
    db.close.side_effect = RuntimeError("cleanup failed")
    with pytest.raises(RuntimeError, match="cleanup failed"):
        with pool.session(target):
            pass
    assert executed[-1] == phase
    db.close.assert_called_once_with()
    assert not pool.idle and pool.active == 0 and pool.slots.acquire(False)
    pool.slots.release()
    pool.close()
