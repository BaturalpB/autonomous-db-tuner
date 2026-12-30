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
    assert [s["observed_ms"] for s in result["suggestions"]] == [24, 18]
    assert result["suggestions"][1]["columns"] == ["id", "b"]
    assert result["suggestions"][0]["columns"] == ["id"]
    assert result["workload"][0]["total_ms"] == 999


@pytest.fixture
def pair(monkeypatch):
    monkeypatch.delenv('TUNER_MONITOR_ACCESS', raising=False)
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


def test_pool_settings_on_reuse(pair):
    pool = MonitorPool(1)
    try:
        pids = []
        for _ in range(2):
            with pool.session(pair["sales"]) as db:
                pids.append(db.info.backend_pid)
                settings = db.execute("""
                    SELECT current_setting('transaction_isolation'),
                           current_setting('transaction_read_only'),
                           current_setting('search_path'),
                           current_setting('statement_timeout') = '4s',
                           current_setting('lock_timeout') = '500ms'
                """).fetchone()
                assert settings == ("repeatable read", "on", "pg_catalog", True, True)
                db.execute("SET LOCAL statement_timeout = 0")
        assert pids[0] == pids[1]
    finally:
        pool.close()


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
        inventory(db,limit=500)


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


def test_real_alias_and_limit(pair):
    target = pair["sales"]
    name = psycopg.conninfo.conninfo_to_dict(target.dsn)["dbname"]
    pool = MonitorPool(1)
    try:
        with psycopg.connect(os.environ["V34_TEST_DSN"], dbname=name, autocommit=True) as db:
            db.execute("CREATE TABLE sales.t(id int, flag int)")
            db.execute("INSERT INTO sales.t VALUES (2,7)")
            statement = "SELECT * FROM sales.t AS a(flag,id) WHERE a.id=7"
            assert db.execute(statement).fetchall() == [(2, 7)]
            report = inspect_target(pool, target)
            assert [s["columns"] for s in report["suggestions"] if s["table"] == "t"] == [["flag"]]
            assert report["coverage"]["resolved"] == 2
            assert report["selection"]["eligible"] == 2
            # Distinct projection widths yield distinct query IDs without changing data.
            for width in range(1, 102):
                db.execute("SELECT " + ",".join(["id"] * width) + " FROM sales.t")
            report = inspect_target(pool, target)
            assert report["selection"]["eligible"] == 103
            assert report["selection"]["excluded_by_limit"] == 3
            assert report["coverage"]["sampled"] == 100
            assert sum(report["coverage"]["reasons"].values()) == 100
            assert report["selection"]["eligible_ms"] >= report["coverage"]["sampled_ms"]
            assert inspect_target(pool, pair["clinic"])["selection"] is None
    finally:
        pool.close()


def _pool_worker(target, barrier, output):
    pool = MonitorPool(2)
    try:
        with pool.session(target) as first:
            with pytest.raises(psycopg.OperationalError):
                with pool.session(target) as second:
                    barrier.wait(timeout=30)
                    with pytest.raises(BusyError):
                        with pool.session(target):
                            pass
                    pid = second.info.backend_pid
                    assert first.execute("SELECT pg_terminate_backend(%s,5000)", (pid,)).fetchone()[0]
                    second.execute("SELECT 1")
            with pool.session(target) as replacement:
                assert replacement.info.backend_pid != pid
                assert replacement.execute("SELECT 1").fetchone() == (1,)
                barrier.wait(timeout=30)
                output.put((first.info.backend_pid, replacement.info.backend_pid))
        assert pool.active == 0 and len(pool.idle) == 2
    finally:
        pool.close()


def test_two_process_recovery(pair):
    import multiprocessing
    ctx = multiprocessing.get_context("spawn")
    barrier, output = ctx.Barrier(2), ctx.Queue()
    workers = [ctx.Process(target=_pool_worker, args=(pair["sales"], barrier, output))
               for _ in range(2)]
    try:
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join(75)
            assert worker.exitcode == 0
        assert len(set(output.get(timeout=5) + output.get(timeout=5))) == 4
    finally:
        for worker in workers:
            if worker.is_alive():
                worker.terminate()
                worker.join()
        output.close()


@pytest.fixture
def metadata(pair, monkeypatch):
    from pathlib import Path

    dsn = os.environ["V34_TEST_DSN"]
    name = "metadata_" + uuid4().hex
    for profile, target in pair.items():
        monkeypatch.delenv("TUNER_LINEAGE_" + profile.upper(), raising=False)
        params = psycopg.conninfo.conninfo_to_dict(target.dsn)
        with psycopg.connect(dsn, dbname=params["dbname"], autocommit=True) as db:
            db.execute(sql.SQL("GRANT EXECUTE ON FUNCTION pg_catalog.pg_control_system() TO {}")
                       .format(sql.Identifier(params["user"])))
    with psycopg.connect(dsn, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        try:
            store = make_conninfo(dsn, dbname=name)
            monkeypatch.setenv("TUNER_METADATA_DSN", store)
            with psycopg.connect(store, autocommit=True) as meta:
                ddl = (Path(__file__).parents[1] / "metadata.sql").read_text()
                meta.execute(ddl)
                meta.execute(ddl)
                yield meta
        finally:
            admin.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(name)))


def test_metadata_isolation(pair, metadata, monkeypatch, capsys):
    run = str(uuid4())
    with TestClient(app) as client:
        client.headers["Authorization"] = "Bearer " + "a"*32
        path = "/profiles/sales/runs"
        assert client.get("/profiles/sales").status_code == 200
        assert client.get(path).json() == []
        first = client.post(path, headers={"Idempotency-Key": run}).json()
        assert first["created"] and first["summary"]["tables"] == 2
        assert client.post(path, headers={"Idempotency-Key": run}).json()["created"] is False
        assert client.get("/profiles/clinic/runs").json() == []
        app.state.targets["sales"] = pair["clinic"]
        assert client.get(path).json() == []
        second = client.post(path, headers={"Idempotency-Key": run}).json()
        assert second["instance_id"] != first["instance_id"]
        assert second["summary"]["tables"] == 1
        assert client.get("/profiles/clinic/runs").json() == []
    main(["--profile", "sales", "--capture", "--run-id", run])
    assert not json.loads(capsys.readouterr().out)["created"]
    main(["--profile", "sales", "--history"])
    assert json.loads(capsys.readouterr().out)[0]["instance_id"] == first["instance_id"]
    monkeypatch.setenv("TUNER_LINEAGE_SALES", str(uuid4()))
    main(["--profile", "sales", "--history"])
    assert json.loads(capsys.readouterr().out) == []
    records = metadata.execute("SELECT summary,snapshot FROM tuner_meta.runs").fetchall()
    assert len(records) == 2
    payload = json.dumps(records)
    for secret in ("private-literal", "password", "SELECT", "Bearer", "dbname="):
        assert secret not in payload
    assert "fingerprint" in payload and "relationships" in payload


def test_metadata_replay_concurrent(pair, metadata):
    from concurrent.futures import ThreadPoolExecutor
    from monitor_history import capture

    run = uuid4()
    pool = MonitorPool(2)
    try:
        with ThreadPoolExecutor(2) as executor:
            results = list(executor.map(lambda _: capture(pool, pair["sales"], "sales", run), range(2)))
        assert sorted(r["created"] for r in results) == [False, True]
        assert results[0]["captured_at"] == results[1]["captured_at"]
        assert metadata.execute("SELECT count(*) FROM tuner_meta.runs").fetchone() == (1,)
    finally:
        pool.close()


def test_metadata_disabled_and_denied(pair, monkeypatch):
    monkeypatch.delenv("TUNER_METADATA_DSN", raising=False)
    monkeypatch.delenv("TUNER_MONITOR_TOKEN")
    monkeypatch.setenv("TUNER_KEY_SALES", "k"*32)
    monkeypatch.setenv("TUNER_MONITOR_ACCESS", '{"TUNER_KEY_SALES":["sales"]}')
    with TestClient(app) as client:
        client.headers["Authorization"] = "Bearer " + "k"*32
        for method in (client.get, client.post):
            assert method("/profiles/clinic/runs").status_code == 404
            assert method("/profiles/sales/runs").status_code == 503
        assert client.get("/profiles/clinic/shadow").status_code == 404
        assert client.get("/profiles/sales/shadow").status_code == 503
        assert client.post("/profiles/sales/runs", headers={"Idempotency-Key": "bad"}).status_code == 422
        assert client.get("/profiles/sales").status_code == 200


def test_workload_delta(pair, metadata, capsys):
    path = "/profiles/sales"
    dbname = psycopg.conninfo.conninfo_to_dict(pair["sales"].dsn)["dbname"]
    with TestClient(app) as client:
        client.headers["Authorization"] = "Bearer " + "a"*32
        def capture_now():
            response = client.post(path + "/runs")
            assert response.status_code == 200
            return response.json()["run_id"]

        assert client.get(path + "/delta").json()["status"] == "no_history"
        first = capture_now()
        assert client.get(path + "/delta").json()["status"] == "baseline"
        with psycopg.connect(os.environ["V34_TEST_DSN"], dbname=dbname, autocommit=True) as db:
            for _ in range(3):
                db.execute("SELECT * FROM sales.child WHERE flag='different'")
        second = capture_now()
        r = client.get(path + "/delta").json()
        assert r["status"] == "complete", r
        assert r["previous_run"] == first and r["current_run"] == second
        assert r["interval_seconds"] > 0 and r["observed"]["calls"] == 3
        assert r["observed"]["mean_ms"] == pytest.approx(r["observed"]["total_ms"]/3)
        shadow = client.get(path + "/shadow").json()
        assert shadow["mode"] == "shadow" and shadow["applied"] is False
        assert shadow["decision"] == "inspect" and shadow["current_run"] == second
        assert shadow["priorities"][0]["share"] == pytest.approx(1)
        main(["--profile","sales","--shadow"])
        assert json.loads(capsys.readouterr().out) == shadow
        assert "different" not in json.dumps(r)
        assert client.get("/profiles/clinic/delta").json()["status"] == "no_history"
        main(["--profile", "sales", "--delta"])
        assert json.loads(capsys.readouterr().out) == r
        capture_now()
        assert client.get(path + "/delta").json()["observed"]["calls"] == 0
        metadata.execute("UPDATE tuner_meta.runs SET snapshot=snapshot-'counters' WHERE run_id=%s",
                         (second,))
        assert client.get(path + "/delta").json()["status"] == "missing_counters"


def test_viewer_capture_boundary(pair,metadata,monkeypatch,caplog):
    import monitor_api
    monkeypatch.delenv("TUNER_MONITOR_TOKEN")
    secret = "NOT-FOR-LOGS-"*4
    monkeypatch.setenv("TUNER_KEY_VIEWER",secret)
    monkeypatch.setenv("TUNER_KEY_COLLECTOR","z"*32)
    monkeypatch.setenv("TUNER_MONITOR_ACCESS",'{"TUNER_KEY_VIEWER":["sales"],"TUNER_KEY_COLLECTOR":["sales"]}')
    monkeypatch.setenv("TUNER_MONITOR_VIEWERS",'["TUNER_KEY_VIEWER"]')
    with TestClient(app) as client:
        client.headers["Authorization"] = "Bearer " + secret
        assert client.get("/profiles/sales/shadow").status_code==200
        assert client.get("/profiles/clinic/shadow").status_code==404
        assert client.post("/profiles/clinic/runs").status_code==404
        assert client.post("/profiles/sales/runs").status_code==403
        client.headers["Authorization"] = "Bearer " + "z"*32
        assert client.post("/profiles/sales/runs").status_code==200
        bad = client.post("/profiles/sales/runs",headers={"Idempotency-Key":secret})
        assert bad.status_code==422
        def fail(*args):
            raise psycopg.OperationalError("SELECT private-literal password=PASSWORD_CANARY " +
                                           "postgresql://dsn-canary Bearer "+secret)
        monkeypatch.setattr(monitor_api,"shadow",fail)
        response = client.get("/profiles/sales/shadow")
        assert response.status_code==503
        assert "monitor_database_unavailable" in caplog.text
        payload = json.dumps(metadata.execute("SELECT snapshot FROM tuner_meta.runs").fetchall())
        for token in (secret,"private-literal","SELECT ","PASSWORD_CANARY","dsn-canary","Bearer "):
            assert token not in payload+bad.text+response.text+caplog.text


@pytest.mark.parametrize("value",["{}","bad",'["none"]','["TUNER_KEY_X"]','["TUNER_KEY_X","TUNER_KEY_X"]'])
def test_viewer_config(value):
    from monitor_api import viewer_keys
    with pytest.raises(ValueError):
        viewer_keys({"TUNER_MONITOR_VIEWERS":value,"TUNER_KEY_X":"k"*32},{})


def test_extended_cli_and_snapshot(pair,metadata,capsys):
    name = psycopg.conninfo.conninfo_to_dict(pair["sales"].dsn)["dbname"]
    with psycopg.connect(os.environ["V34_TEST_DSN"],dbname=name,autocommit=True) as db:
        for n in range(1,104):
            db.execute("SELECT "+",".join(["x"]*n)+" FROM sales.child LIMIT 0").fetchall()
    path = "/profiles/sales"
    with TestClient(app) as client:
        client.headers["Authorization"] = "Bearer "+"a"*32
        limited = client.get(path).json()
        extended = client.get(path+"?full=true").json()
        assert limited["selection"]["excluded_by_limit"]==4
        assert extended["selection"]["complete"] and extended["selection"]["pages"]==2
        assert extended["coverage"]["sampled"]==104
        saved = client.post(path+"/runs?full=true").json()
        assert saved["summary"]["coverage"]["sampled"]==104
        assert "SELECT " not in json.dumps(metadata.execute("SELECT snapshot FROM tuner_meta.runs").fetchall())
    main(["--profile","sales","--full"])
    assert json.loads(capsys.readouterr().out)["selection"]["pages"]==2
    with pytest.raises(SystemExit):
        main(["--profile","sales","--full","--history"])
