"""Exercise the local assistant against PostgreSQL and the offline dashboard."""
import pytest

import history
from query_assistant import scope


@pytest.mark.parametrize("text,labels,intent", [
    ("c3 deki gerçek kazanç düşüş nedeni nedir", ["C3"], "diagnose"),
    ("C3'teki tahmin", ["C3"], "estimate"),
    ("C3teki kazanç", ["C3"], "summary"),
    ("C3 ile Q3 karşılaştır", ["C3", "Q3"], "compare"),
    ("Peki hangi indeks?", ["C3"], "recommend"),
    ("Sağlık puanı kaç?", [], None),
])
def test_intent(text, labels, intent):
    assert scope(text, "C3") == (labels, intent)


def measurements(db):
    history.ensure_history(db)
    history.record(db, "C3", "products (category_id, status, price)",
                   (3.631, None, None, 7.413, 10.446, -40.915))
    history.record(db, "C3", "cycle:no_op no_op", (None, None, None, 1, 2, -100))
    history.record(db, "Q3", "unrelated", (60, None, None, 5, 4, 20))


def test_scoped_evidence(client, db, monkeypatch):
    measurements(db)
    monkeypatch.setenv("GEMINI_API_KEY", "unused")
    def ask(question, previous=None):
        response = client.post("/assistant/ask", json=dict(question=question, previous=previous))
        assert response.status_code == 200
        return response.json()

    result = ask("c3 deki gerçek kazanç düşüş nedeni nedir")
    assert result["mode"] == "local" and "unrelated" not in str(result)
    report, = result["evidence"]["queries"]
    assert report["template"] == "C3" and report["comparable_count"] == 1
    assert report["error_pp"] == pytest.approx(44.546)
    assert report["delta_ms"] == pytest.approx(3.033)
    assert "kesin neden" in result["answer"] and "tek ölçüm" in result["answer"]
    assert report["plans"]["after"] and report["candidate"] == 0
    assert any(o["name"] == "order_items (product_id) INCLUDE (quantity)"
               for o in report["plans"]["options"])
    assert ask("Peki hangi indeks?", "C3")["evidence"]["queries"][0]["template"] == "C3"
    assert ask("C3 ile Q3 karşılaştır")["evidence"]["comparison"]
    assert "ölçümü yok" in ask("Q4 neden yavaş?")["answer"]
    assert not ask("C30 neden yavaş?")["evidence"]
    history.record(db, "C3", "products (category_id, status, price)",
                   (3.631, None, None, 10, 9, 10))
    again, = ask("C3 önceki ölçüm")["evidence"]["queries"]
    assert again["previous"]["gain_pct"] == -40.915


def test_recheck_validation_and_rollback(client, db):
    measurements(db)
    def indexes():
        return db.execute("SELECT indexname FROM pg_indexes WHERE schemaname='tuner_v03' ORDER BY 1").fetchall()
    original = indexes()
    for template, candidate in [("C3", -1), ("C3", 100), ("C3", "sql"), ("C9", 0)]:
        assert client.post("/assistant/recheck", json=dict(template=template, candidate=candidate)).status_code == 422
    response = client.post("/assistant/recheck", json=dict(template="C3", candidate=2))
    assert response.status_code == 200
    result = response.json()
    assert result["rolled_back"] and "INCLUDE" in result["index"]
    for key in ("before", "after"):
        assert len(result[key]["samples_ms"]) == 5
        assert result[key]["plan"]["nodes"][0]["actual_rows"] is not None
    assert indexes() == original and len(history.history(db)) == 3


def test_all_demo_templates_without_history(client):
    for family in "CQ":
        for n in range(1, 6):
            label = f"{family}{n}"
            result = client.post("/assistant/ask", json={"question": label + " planı"}).json()
            report, = result["evidence"]["queries"]
            assert report["template"] == label and report["count"] == 0
            assert report["plans"]["before"]["nodes"] and report["plans"]["after"] is None


def test_assistant_in_browser(dashboard, db):
    measurements(db)
    page = dashboard
    page.set_viewport_size({"width": 794, "height": 686})
    page.fill("#question", "c3 deki gerçek kazanç düşüş nedeni nedir")
    page.click("#askButton")
    card = page.locator(".diagnosis")
    card.wait_for()
    assert "C3" in card.inner_text() and "7,413" in card.inner_text()
    assert "unrelated" not in card.inner_text()
    page.fill("#question", "Peki hangi indeks?")
    page.click("#askButton")
    page.locator(".diagnosis details[open]").wait_for()
    assert "INCLUDE" in card.inner_text()
    page.once("dialog", lambda dialog: dialog.accept())
    card.locator("button").click()
    page.get_by_text("Deneme geri alındı.", exact=False).wait_for()
    assert page.evaluate("document.body.scrollWidth <= innerWidth")
    page.click("#resetScope")
    assert page.locator("#resetScope").is_hidden()
