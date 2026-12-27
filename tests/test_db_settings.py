from concurrent.futures import ThreadPoolExecutor
from dataclasses import FrozenInstanceError
import os
from unittest.mock import Mock

import psycopg
import pytest

import api
import dba_assistant
from db_settings import DatabaseSettings
import tuner_cli


def test_precedence(tmp_path):
    file = tmp_path / ".env"
    file.write_text("DATABASE_URL=dbname=file\nTUNER_DSN=dbname=other")
    assert DatabaseSettings.from_env({"DATABASE_URL": "dbname=env"}, env_file=file).dsn == "dbname=env"
    assert DatabaseSettings.from_env({}, env_file=file).dsn == "dbname=file"
    assert DatabaseSettings.from_env({"TUNER_DSN": "dbname=secondary"}).dsn == "dbname=secondary"
    assert psycopg.conninfo.conninfo_to_dict(DatabaseSettings.from_env({}).dsn)["dbname"] == "tunerdb"


@pytest.mark.parametrize("value", [" ", "bad=secret", "port=65536", "port=0", "port=bad", "x\x00y"])
def test_bad_dsn(value):
    with pytest.raises(ValueError, match="^Invalid PostgreSQL settings$"):
        DatabaseSettings(value)


def test_redaction(monkeypatch):
    profile = DatabaseSettings.from_env({"POSTGRES_PASSWORD": "secret ${X}"})
    assert "secret" not in repr(profile)
    assert psycopg.conninfo.conninfo_to_dict(profile.dsn)["password"] == "secret ${X}"
    with pytest.raises(FrozenInstanceError):
        profile.timeout = 3
    with pytest.raises(ValueError):
        DatabaseSettings("dbname=test", timeout=0)
    monkeypatch.setattr(psycopg, "connect", Mock(side_effect=psycopg.OperationalError("secret")))
    with pytest.raises(psycopg.OperationalError) as exc:
        profile.connect()
    assert "secret" not in str(exc.value)


def test_assistant_target(monkeypatch):
    connect = Mock(side_effect=psycopg.OperationalError("offline"))
    monkeypatch.setattr(psycopg, "connect", connect)
    for question in ("Q1", "health"):
        dba_assistant.ask(question, dsn=DatabaseSettings("dbname=selected", timeout=11))
        assert connect.call_args.kwargs["connect_timeout"] == 11
        assert connect.call_args.args == ("dbname=selected",)
    assert connect.call_count == 2


def test_parallel_targets(db):
    original = os.environ["V34_TEST_DSN"]
    profiles = [DatabaseSettings(original),
                DatabaseSettings(psycopg.conninfo.make_conninfo(original, dbname=db.info.dbname))]
    def identify(profile):
        with api.connect(profile) as conn:
            return conn.execute("SELECT current_database()").fetchone()[0]
    with ThreadPoolExecutor(2) as pool:
        first, second = pool.map(identify, profiles)
    assert first != second == db.info.dbname
    assert os.environ["V34_TEST_DSN"] == original


def test_cli_injection(monkeypatch):
    handler = Mock(return_value={})
    monkeypatch.setattr(dba_assistant, "ask", handler)
    with pytest.raises(SystemExit) as exc:
        tuner_cli.main(["--ask","Q1"], settings=DatabaseSettings("dbname=selected"))
    assert exc.value.code == 0
    handler.assert_called_once_with("Q1", dsn=DatabaseSettings("dbname=selected"))
