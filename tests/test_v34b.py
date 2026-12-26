"""End-to-end v3.4b checks using PostgreSQL, the ASGI application and Chromium."""
import pytest

import history
from rewrite_advisor import advise, equivalent_results
from workload_collector import collect


def fill(db):
    history.ensure_history(db)
    # Only row 52 should be anomalous within the last 200, outside the last 100.
    db.execute("""INSERT INTO public.tuning_history
        (query_template, suggested_index, hypopg_gain_pct, actual_before_ms,
         actual_after_ms, actual_gain_pct)
        SELECT 'Q1', 'idx_' || i, 10, 100,
               CASE WHEN i IN (1,52) THEN 130 ELSE 90 END,
               CASE WHEN i IN (1,52) THEN -30 ELSE 10 END
        FROM generate_series(1,250) i ORDER BY i""")


def test_pages_and_validation(client, db):
    fill(db)
    assert len(client.get("/history").json()) == 100
    assert [r["id"] for r in client.get("/history?limit=2&offset=1").json()] == [249, 248]
    assert history.history(db, 1, 249)[0][0] == 1
    assert client.get("/history?offset=250").json() == []
    assert len(client.get("/history?limit=500").json()) == 250
    for params in ("limit=0", "limit=501", "offset=-1", "offset=abc"):
        assert client.get("/history?" + params).status_code == 422
    for args in [(501, 0), (1, -1), (1, False)]:
        with pytest.raises(ValueError):
            history.history(db, *args)


def test_shared_window(client, db):
    fill(db)
    alerts = client.get("/anomalies").json()
    assert len(alerts) == 1 and alerts[0].startswith("#52 ")
    assert client.get("/health-score").json()["alerts"] == alerts
    rca = client.get("/root-cause").json()
    assert len(rca["timeline"]) == 200
    assert rca["incidents"][0]["alerts"] == alerts
    summary = client.get("/feedback/summary").json()
    assert summary["count"] == 200 and summary["mae_pp"] == pytest.approx(.2)


def test_alias_positions(client, db):
    suffix = " FROM customers AS c(id2, email2, id, created_at2)"
    query = "SELECT DISTINCT c.id" + suffix
    assert len(db.execute(query).fetchall()) == 3
    for column, expected in [("c.id", False), ("id2", True), ("c.email2", True),
                             ("c.id AS id2", False), ("missing", False)]:
        response = client.post("/analyze/rewrite", json={"query": "SELECT DISTINCT " + column + suffix})
        assert response.status_code == 200
        assert ("redundant_distinct" in response.json()["issues"]) == expected
    for names in ("city", "x,x", "a,b,c,d,e"):
        assert "redundant_distinct" not in advise(
            f"SELECT DISTINCT * FROM customers AS c({names})", db)["issues"]
    assert "redundant_distinct" not in advise("SELECT DISTINCT id2" + suffix)["issues"]
    assert "redundant_distinct" in advise("SELECT DISTINCT c.k FROM customers c(k)", db)["issues"]


def test_cycle_uses_catalog(client, db):
    # This key is absent from the offline demo schema.
    db.execute("ALTER TABLE customers ADD COLUMN external_key int GENERATED ALWAYS AS (id) STORED NOT NULL UNIQUE")
    collect(db)
    db.execute("SELECT DISTINCT external_key FROM customers").fetchall()
    data = client.post("/orchestrate/run?verify=false").json()
    assert data["source"] == "pg_stat_statements" and data["status"] == "success"
    assert any("redundant_distinct" in r["issues"] for r in data["results"])


def test_order_multiset_and_nulls(db):
    base = "SELECT x FROM (VALUES (1),(2),(NULL),(1)) AS t(x)"
    asc, desc = base + " ORDER BY x", base + " ORDER BY x DESC"
    assert equivalent_results(db, asc, asc)
    assert not equivalent_results(db, asc, desc)
    assert not equivalent_results(db, base, asc)
    assert not equivalent_results(db, asc, base)
    assert equivalent_results(db, base, "SELECT * FROM (" + desc + ") s")
    assert not equivalent_results(db, base, "SELECT DISTINCT x FROM (" + base + ") t")
    large = "SELECT i FROM generate_series(1,100000) i ORDER BY i"
    assert not equivalent_results(db, large, large + " DESC")


def test_dashboard_live(dashboard, db):
    page = dashboard
    history.ensure_history(db)
    for action in ("no_op", "analyze_stats", "rewrite_query", "tune_config"):
        history.record(db, "Q1", "cycle:" + action, (0, None, None, 10, 9, 10))
    page.reload()
    page.wait_for_function("document.querySelector('#rows').rows.length === 4")
    assert page.locator("#empty").text_content() == "Henüz indeks doğrulaması yok."
    for name in ("cycle:add_index idx_new", "idx_old"):
        history.record(db, "Q1", name, (12, None, None, 10, 9, 10))
    indices = page.evaluate("""async () => (await (await fetch('/history')).json())
        .filter(isIndexMeasurement).map(r => r.suggested_index)""")
    assert indices == ["idx_old", "cycle:add_index idx_new"]
    for verify in (False, True):
        page.locator("#verify").set_checked(verify)
        with page.expect_response("**/orchestrate/run?verify=" + str(verify).lower()) as response:
            page.locator("#cycle").click()
        data = response.value.json()
        assert data["status"] == "success" and data["policy_updated"] is verify
        page.wait_for_function("document.querySelector('#cycleResult').textContent.includes('success')")
        output = page.locator("#cycleResult").text_content()
        assert f"Doğrulanan: {data['verified_count']}" in output
        assert f"Başarısız: {data['failed_count']}" in output
        assert output.endswith("Evet" if verify else "Hayır")
