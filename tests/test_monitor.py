import json
import os
from uuid import uuid4

from fastapi.testclient import TestClient
import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo
import pytest

from diagnostics import BusyError
from live_advisor import advise, fingerprint, parse_select
from monitor import inspect_target, inventory
from monitor_api import app
from monitor_cli import main
from monitor_pool import MonitorPool, profiles


@pytest.mark.parametrize("value", ["{}", "[]", "bad", '{"x":"DATABASE_URL"}',
                                   '{"x":"TUNER_TARGET_X","x":"TUNER_TARGET_Y"}',
                                   '{"../x":"TUNER_TARGET_X"}', '{"x":1}'])
def test_invalid_profile(value):
    with pytest.raises(ValueError, match="Invalid monitor"):
        profiles({"TUNER_PROFILES": value})


def test_fingerprint_and_priority():
    def fp(q):
        return fingerprint(parse_select(q))
    assert fp("SELECT * FROM a.T WHERE id=42") == fp("select * from a.t where id=$1 /* x */")
    assert fp('select * from a."T"') != fp("select * from a.t")
    tables = {("a", "t"): dict(columns=["id","b"], indexes=[["b","id"]])}
    rows = [(1, "select * from a.t x where x.id=5 and x.b=1", 3, 18),
            (2, "select * from a.t where id=8", 1, 6),
            (3, "select * from t where id=1", 1, 500),
            (4, "select * from a.t where id=1 or b=2", 1, 999),
            (5, "select (", 1, 1), (6, "delete from a.t", 1, 1)]
    result = advise(tables, [], rows)
    assert result["skipped"] == 2
    assert [s["observed_ms"] for s in result["suggestions"]] == [24]
    assert result["suggestions"][0]["columns"] == ["id"]
    assert result["workload"][0]["total_ms"] == 999


@pytest.fixture
def pair(monkeypatch):
    dsn = os.getenv("V34_TEST_DSN")
    if not dsn:
        pytest.skip("Requires isolated PostgreSQL with CREATEROLE and CREATEDB")
    suffix = uuid4().hex
    role = "reader_" + suffix
    password = uuid4().hex
    created = []
    with psycopg.connect(dsn, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
            sql.Identifier(role), sql.Literal(password)))
        try:
            admin.execute(sql.SQL("GRANT pg_read_all_stats TO {}").format(sql.Identifier(role)))
            for schema in ["sales", "clinic"]:
                name = schema + suffix
                admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
                created.append(name)
                with psycopg.connect(dsn, dbname=name, autocommit=True) as db:
                    db.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
                    db.execute(sql.SQL("GRANT USAGE ON SCHEMA {} TO {}").format(
                        sql.Identifier(schema), sql.Identifier(role)))
                    if schema == "sales":
                        db.execute("CREATE EXTENSION pg_stat_statements")
                        db.execute("CREATE TABLE sales.parent(a int,b int,primary key(a,b))")
                        db.execute("""CREATE TABLE sales.child(x int,y int,flag text,
                                   FOREIGN KEY(y,x) REFERENCES sales.parent(a,b))""")
                        db.execute("CREATE INDEX ON sales.child(x) INCLUDE(flag)")
                        db.execute("CREATE INDEX ON sales.child(flag) WHERE x>0")
                        for _ in range(10):
                            db.execute("SELECT * FROM sales.child WHERE flag='private-literal'")
                    else:
                        db.execute("CREATE TABLE clinic.patient(id bigint PRIMARY KEY)")
                monkeypatch.setenv("TUNER_TARGET_"+schema.upper(), make_conninfo(
                    dsn, dbname=name, user=role, password=password))
            monkeypatch.setenv("TUNER_PROFILES", '{"sales":"TUNER_TARGET_SALES","clinic":"TUNER_TARGET_CLINIC"}')
            monkeypatch.setenv("TUNER_MONITOR_TOKEN", "a"*32)
            monkeypatch.setenv("TUNER_POOL_SIZE", "2")
            yield profiles()
        finally:
            for name in created:
                admin.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(name)))
            admin.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(role)))


def test_session(pair):
    pool = MonitorPool(1)
    try:
        with pool.session(pair["sales"]) as db:
            pid = db.info.backend_pid
            db.execute("SELECT pg_advisory_lock(60004)")
            db.execute("SET application_name='leaked'")
            with pytest.raises(BusyError):
                with pool.session(pair["clinic"]):
                    pass
        with pool.session(pair["sales"]) as db:
            assert pid == db.info.backend_pid
            assert db.execute("SHOW application_name").fetchone()[0] != "leaked"
            assert not db.execute("SELECT FROM pg_locks WHERE pid=pg_backend_pid() AND locktype='advisory'").fetchall()
        with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
            with pool.session(pair["sales"]) as db:
                db.execute("CREATE TABLE public.fail(id int)")
        assert db.closed
        with pool.session(pair["clinic"]) as db:
            assert db.info.dbname.startswith("clinic")
        with pool.session(pair["sales"]) as other:
            assert db.closed
        other.close()
        with pool.session(pair["sales"]) as replacement:
            assert not replacement.closed
    finally:
        pool.close()
    with pytest.raises(BusyError):
        with pool.session(pair["sales"]):
            pass


def test_live(pair, capsys):
    with TestClient(app) as client:
        assert client.get("/profiles").status_code == 401
        client.headers["Authorization"] = "Bearer " + "a"*32
        assert client.get("/profiles").json() == ["clinic","sales"]
        assert client.get("/profiles/unknown").status_code == 404
        assert client.post("/orchestrate").status_code == 404
        response = client.get("/profiles/sales")
        assert response.status_code == 200
        data = response.json()
        assert data["read_only"] and not data["warnings"]
        assert data["relationships"][0]["columns"] == ["y","x"]
        assert data["relationships"][0]["references"] == ["a","b"]
        assert data["tables"][1]["primary_key"] == ["a","b"]
        assert any(q["calls"] == 10 for q in data["workload"])
        assert {tuple(s["columns"]) for s in data["suggestions"]} == {("flag",), ("y","x")}
        assert "private-literal" not in response.text and "SELECT" not in response.text
        assert client.get("/profiles/clinic").json()["statistics"] == "not_installed"
        with app.state.pool.session(pair["sales"]), app.state.pool.session(pair["sales"]):
            assert client.get("/profiles/clinic").status_code == 503
    main(["--profile","clinic"])
    assert json.loads(capsys.readouterr().out)["tables"][0]["table"] == "patient"
    main(["--benchmark"])
    result = json.loads(capsys.readouterr().out)
    assert result["profiles"]["sales"]["tables"] == 2
    assert result["profiles"]["clinic"]["tables"] == 1
    print(json.dumps(result))


def test_monitor_config(monkeypatch):
    monkeypatch.delenv("TUNER_MONITOR_TOKEN", raising=False)
    with pytest.raises(ValueError):
        with TestClient(app):
            pass
    with pytest.raises(ValueError):
        MonitorPool(0)
    with pytest.raises(SystemExit):
        main(["--profile","missing"])


def test_empty_and_limit():
    from unittest.mock import Mock
    db = Mock()
    db.execute.return_value = []
    assert inventory(db) == ({}, [])
    db.execute.return_value = [(i, "s", str(i), -1, [], [], False) for i in range(501)]
    with pytest.raises(ValueError, match="500"):
        inventory(db)


def test_no_stats_privilege(pair):
    params = psycopg.conninfo.conninfo_to_dict(pair["sales"].dsn)
    with psycopg.connect(os.environ["V34_TEST_DSN"], autocommit=True) as admin:
        admin.execute(sql.SQL("REVOKE pg_read_all_stats FROM {}").format(
            sql.Identifier(params["user"])))
    pool = MonitorPool()
    try:
        report = inspect_target(pool, pair["sales"])
        assert "limited_statistics" in report["warnings"]
        assert not report["workload"]
        assert report["suggestions"][0]["foreign_key"]
    finally:
        pool.close()


def test_join_and_ambiguity():
    tables = {("s", t): dict(columns=["id"], indexes=[]) for t in ("a", "b")}
    queries = ["select * from s.a x join s.b y on x.id=y.id",
               "select * from s.a where id in (select id from s.b)",
               "select * from s.a where id=3; delete from s.a"]
    report = advise(tables, [], [(i, q, 1, 15) for i, q in enumerate(queries)])
    assert [(x["table"], x["observed_ms"]) for x in report["suggestions"]] == [
        ("a", 15), ("b", 15)]
    assert report["skipped"] == 1
