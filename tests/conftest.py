"""Isolated PostgreSQL, FastAPI and browser fixtures."""
import os
import socket
import threading
import time
from uuid import uuid4

import psycopg
import pytest
import uvicorn
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.conninfo import make_conninfo

import api
import bandit_agent
import history
from schema_seed import seed


@pytest.fixture
def db(tmp_path, monkeypatch):
    dsn = os.getenv("V34_TEST_DSN")
    if not dsn:
        pytest.skip("V34_TEST_DSN requires PG16, HypoPG, pg_stat_statements and CREATEDB")
    monkeypatch.setattr(history, "SNAPSHOT_FILE", tmp_path / "collector.db")
    name = "test_v34_" + uuid4().hex
    with psycopg.connect(dsn, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        try:
            with psycopg.connect(dsn, dbname=name, autocommit=True, prepare_threshold=None) as conn:
                conn.execute("CREATE EXTENSION hypopg")
                conn.execute("CREATE EXTENSION pg_stat_statements")
                conn.execute("SET search_path=tuner_v03, public")
                seed(conn)
                yield conn
        finally:
            admin.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(name)))


@pytest.fixture
def client(db, tmp_path, monkeypatch):
    dsn = make_conninfo(os.environ["V34_TEST_DSN"], dbname=db.info.dbname)
    monkeypatch.setattr(api, "DSN", dsn)
    monkeypatch.setattr(api, "MODEL", tmp_path / "model.joblib")
    monkeypatch.setattr(bandit_agent, "POLICY", tmp_path / "policy.db")
    monkeypatch.setattr(api, "agent", bandit_agent.BanditAgent())
    with TestClient(api.app) as c:
        yield c


@pytest.fixture
def dashboard(client):
    playwright = pytest.importorskip("playwright.sync_api")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}"
        server = uvicorn.Server(uvicorn.Config(api.app, log_level="error", ws="none"))
        worker = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        worker.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started and time.monotonic() < deadline:
                time.sleep(.05)
            assert server.started
            with playwright.sync_playwright() as pw:
                browser = pw.chromium.launch(channel=os.getenv("TUNER_BROWSER_CHANNEL"))
                page = browser.new_page()
                page.set_default_timeout(30000)
                page.route("https://**/*", lambda route: route.abort())
                page.goto(url)
                yield page
                browser.close()
        finally:
            server.should_exit = True
            worker.join(timeout=10)
