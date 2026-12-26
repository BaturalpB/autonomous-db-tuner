"""Exercise deployment DDL, seeded data, sampling, and offline dashboard controls."""
import re

import pytest
from psycopg import sql

import history
from analyzer import LowerKey
from rewrite_advisor import advise
from safety import index_ddl
from schema_seed import seed
from simulator import optimization_session
from write_overhead import sample_rows, measure


def test_deploy_and_rollback(db):
    for columns, options, expected in [
        ([LowerKey("city")], {}, 'LOWER("city")'),
        (["LOWER(email)"], {}, 'LOWER("email")'),
        (["created_at"], {"where": "city = 'Izmir'"}, """WHERE "city" = 'Izmir'"""),
        (["city"], {"include": ["email"]}, 'INCLUDE ("email")'),
        (["created_at"], {"method": "brin"}, 'USING BRIN ("created_at")'),
    ]:
        ddl = index_ddl("customers", columns, **options)
        create, rollback = ddl["create_sql"], ddl["rollback_sql"]
        assert create.startswith("CREATE INDEX CONCURRENTLY") and expected in create
        name = re.search(r'"(tuner_[a-f0-9]+)"', create)[1]
        assert rollback.startswith("DROP INDEX CONCURRENTLY") and name in rollback
        db.execute(create)
        assert db.execute("SELECT indisvalid FROM pg_index WHERE indexrelid=to_regclass(%s)",
                          ("tuner_v03." + name,)).fetchone() == (True,)
        db.execute(rollback)
        assert db.execute("SELECT to_regclass(%s)", ("tuner_v03." + name,)).fetchone() == (None,)
    with pytest.raises(ValueError):
        index_ddl("customers", ["city"], where="id = 1; SELECT 1")


def test_advisor_deployments(db):
    advice = advise("SELECT email FROM customers WHERE city='Izmir' AND created_at >= '2020-01-01'")
    assert {i["type"] for i in advice["index_recommendations"]} == {"brin", "partial", "covering"}
    for index in advice["index_recommendations"]:
        assert "CONCURRENTLY" in index["sql"]
        db.execute(index["sql"])
        db.execute(index["rollback_sql"])
    expr, = advise("SELECT id FROM customers WHERE lower(email)='x'")["expression_indexes"]
    assert "CONCURRENTLY" in expr
    db.execute(expr)


def test_repeated_seed_and_full_upgrade(db):
    seed(db, full=True)
    db.execute("ALTER SCHEMA tuner_v03 RENAME TO previous_seed")
    db.execute("SELECT setseed(-0.7)")
    seed(db, full=True)
    for table in ("customers", "products", "orders", "order_items"):
        count, changes = db.execute(sql.SQL("""
            SELECT count(*), count(*) FILTER (WHERE a IS DISTINCT FROM b)
            FROM previous_seed.{} a FULL JOIN tuner_v03.{} b USING (id)
        """).format(sql.Identifier(table), sql.Identifier(table))).fetchone()
        assert count > 0 and changes == 0, table


def test_sample_is_stable_and_spread(db):
    def ids():
        with optimization_session(db):
            sample_rows(db, "orders")
            return [r[0] for r in db.execute("SELECT id FROM tuner_sample ORDER BY id")]
    first = ids()
    assert first == ids() and len(first) == 1100
    assert all(150 < sum((i-1)//10000 == bucket for i in first) < 300 for bucket in range(5))
    result = measure(db, "orders", ["status"])
    assert set(result["operations"]) == {"UPDATE", "INSERT"}


def test_controls_and_local_assets(client):
    html = client.get("/").text
    for url in ("/collector/collect", "/collector/snapshot", "/audit", "/analyze/rewrite",
                "/reports/dba?days=", "/agent/recommend"):
        assert url in html
    assert "https://" not in html
    for path in ("/static/chart.umd.js", "/static/dashboard.css"):
        assert path in html and client.get(path).status_code == 200


def test_controls_offline(dashboard, db):
    page = dashboard
    history.ensure_history(db)
    history.record(db, "Q1", "idx", (12, None, None, 10, 9, 10))
    db.execute("CREATE INDEX dashboard_test_idx ON customers(city)")
    page.reload()
    page.wait_for_function("Chart.getChart('chart')?.data.labels.length === 1")
    assert page.evaluate("Chart.getChart('chart').data.datasets[1].data[0]") == 10
    for button, path, output, expected in [
        ("#collect", "/collector/collect", "#snapshot", "ilk"),
        ("#audit", "/audit", "#auditResult", "dashboard_test_idx"),
        ("#rewrite button", "/analyze/rewrite", "#rewriteResult", "CONCURRENTLY"),
        ("#recommend button", "/agent/recommend", "#recommendResult", "add_index"),
    ]:
        with page.expect_response("**" + path) as response:
            page.locator(button).click()
        assert response.value.ok
        if button == "#collect":
            assert response.value.json()["baseline"]
            page.wait_for_function("document.querySelector('#snapshot').textContent.includes('tekrar')")
        else:
            page.wait_for_function("([id,text]) => document.querySelector(id).textContent.includes(text)",
                                   arg=[output, expected])
    page.select_option("#days", "14")
    with page.expect_download() as download:
        page.click("#reportMd")
    assert "days=14&format=markdown" in download.value.url
    assert "DBA" in download.value.path().read_text(encoding="utf8")
