import subprocess
import sys
import json
import os
from pathlib import Path
import socket
import sqlite3
from threading import Thread
from time import monotonic,sleep
from unittest.mock import patch
from uuid import UUID

from fastapi.testclient import TestClient
import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict
import pytest
import uvicorn

from monitor_pool import MonitorPool
from desk48 import Command, Desk, Conflict, copy_status
from executor46 import act, call
import operator_api as api
from tools import lab46 as m
from tools.install46 import install
from tools.install47 import install as install47
from tools.install48 import install as install48
from tools.lab48 import desk, settings
from tools.release41 import fixture
from tools.report48 import report
from review48 import decision, number, safe, state


@pytest.fixture(scope="module")
def lab(tmp_path_factory):
    with desk(os.environ["V34_TEST_DSN"],tmp_path_factory.mktemp("desk")) as l:
        l.env = settings(l)
        l.reader = l.env["TUNER48_KEY_READ"]
        l.admin = l.env["TUNER48_KEY_ADMIN"]
        with patch.dict(os.environ,l.env,TUNER48_TOKEN=l.admin):
            yield l


@pytest.fixture
def fresh(lab):
    # This fixture owns a separate, disposable target including the events table.
    l = lab
    l.db.execute("TRUNCATE tuner46.events,tuner46.jobs,tuner46.stops,tuner46.audit47")
    with sqlite3.connect(l.path) as db:
        db.execute("DELETE FROM audit")
    l.db.execute("UPDATE tuner46.control SET stopped=false,enabled=true,generation=generation+1")
    l.scan()
    l.sample()
    l.sample()
    yield l
    for idx, in l.db.execute("SELECT indexname FROM pg_indexes WHERE schemaname='sales' AND indexname LIKE 't46_%'"):
        l.db.execute(sql.SQL("DROP INDEX sales.{}").format(sql.Identifier(idx)))


def pending(l):
    doc = dict(m.request(l),nonce="SECRET_CANARY")
    key = act(l.witness,"request",doc)["id"]
    assert l.scan()["added"]==1
    return key


def sent(l):
    return [s for s, in l.db.execute("SELECT state FROM tuner46.audit47 ORDER BY seq")]


def command(data,op):
    job = data["job"] or {}
    return dict(target=data["target"],generation=data["generation"],job=job.get("id"),
                prior=job.get("state"),seq=data["seq"],run=data["source"]["run"],action=op)


def test_api_scope_and_delivery(fresh):
    l = fresh
    path = "/api/profiles/sales"
    key = pending(l)
    with TestClient(api.app) as c:
        assert c.get(path).status_code==401
        c.headers["Authorization"]="Bearer "+l.reader
        assert c.get("/api/profiles").json()=={"sales":"viewer"}
        assert c.get("/api/profiles/other").status_code==403
        read = c.get(path).json()
        assert read["actions"]==[]
        assert c.post(path,json=command(read,"approve")).status_code==403
        c.headers["Authorization"]="Bearer "+l.admin
        assert c.get(path+"?job=bad").status_code==422
        response = c.get(path)
        assert response.headers["cache-control"]=="no-store"
        data = response.json()
        assert data==report("sales",key)
        for secret in ["SECRET_CANARY","SELECT ","password=",l.admin,l.roles["worker"],l.roles["reviewer"]]:
            assert secret not in response.text
        payload = command(data,"approve")
        for field,value,code in [("target","f"*64,409),("prior","cancelled",409),
                ("generation",99999,409),("seq",0,409),("run",None,409),("job",None,409),
                ("job","b"*64,409),("action","apply",422),("sql","SECRET_CANARY",422)]:
            result = c.post(path,json=dict(payload,**{field:value}))
            assert result.status_code==code and "SECRET_CANARY" not in result.text
        assert sent(l)==["pending"]
        assert c.post(path,json=payload).json()=={"state":"approved"}
        assert c.post(path,json=payload).status_code==409
        assert sent(l)==["pending","approved"]
        with patch.object(api.app.state.desk,"run",side_effect=ValueError("SECRET_CANARY")):
            error = c.get(path)
            assert error.status_code==503 and "SECRET_CANARY" not in error.text


def test_invalid_config_and_data(fresh,tmp_path):
    l = fresh
    for changes in (dict(TUNER48_BINDINGS="{}"),dict(TUNER48_ACCESS='{"k":1,"k":2}'),
                    dict(TUNER48_ACCESS='{"TUNER48_KEY_ADMIN":{"sales":"worker"}}'),
                    dict(TUNER48_KEY_READ=l.admin)):
        with pytest.raises(ValueError):
            Desk(dict(os.environ,**changes))
    for fn,v in [(state,"bad"),(number,float("nan")),(number,"SECRET_CANARY")]:
        with pytest.raises(ValueError):
            fn(v)
    assert copy_status(tmp_path/"absent",l.ident,[])["status"]=="unavailable"
    with patch.dict(os.environ,TUNER48_BINDINGS=json.dumps({"sales":["b"*64,"TUNER48_REVIEW_A"]})):
        with pytest.raises(Conflict):
            report("sales")
    with patch.dict(os.environ,TUNER_METADATA_DSN="host=127.0.0.1 port=1"):
        assert report("sales")["source"]["period"]=="offline"
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        l.worker.execute("SELECT tuner46.console48(%s,NULL,'read',NULL,NULL,NULL)",(l.ident,))
    with pytest.raises(psycopg.Error):
        l.reviewer.execute("SELECT tuner46.console48(%s,NULL,'apply',NULL,NULL,NULL)",(l.ident,))


def test_blockers_and_redaction(fresh):
    l = fresh
    key = pending(l)
    original = report("sales")
    raw = l.reviewer.execute("SELECT tuner46.console48(%s,NULL,'read',NULL,NULL,NULL)",(l.ident,)).fetchone()[0]
    def build(r,**changes):
        return decision(r,dict(original["source"],**changes),"sales",l.ident,"reviewer",original["audit"],{})
    assert "approve" in build(raw)["actions"]
    for change in (dict(excluded=1),dict(captured_at=None),dict(statistics="unavailable"),
                   dict(period="observation_gap"),dict(resolved=0),dict(candidates=[]),
                   dict(candidates=[dict(design="other",families=["different"])])):
        assert "approve" not in build(raw,**change)["actions"]
    raw["job"]["reason"]="SECRET_CANARY"
    assert "SECRET_CANARY" not in json.dumps(build(raw))
    raw["job"]["request"]["families"]=[]
    with pytest.raises(ValueError):
        build(raw)
    from shadow_record import digest
    raw["job"]["id"]=digest(raw["job"]["request"])
    assert "approve" not in build(raw)["actions"]
    assert original["job"]["id"]==key
    with pytest.raises(ValueError):
        safe("bad sql","[a-z]+")
    with patch("desk48.delta",return_value={"current_run":"changed"}),pytest.raises(Conflict):
        report("sales")
    with patch("desk48.delta",return_value={"status":"complete","records":[{"candidate":{
            "schema":"sales","table":"bad sql","columns":["x"]}}]}):
        assert not report("sales")["source"]["alternatives"]
    with sqlite3.connect(l.path) as db:
        db.execute("UPDATE checks48 SET checked=0")
    assert report("sales")["audit"]["status"]=="stale"
    with pytest.raises(Conflict):
        Desk().run({"sales":"reviewer"},"sales","f"*64,Command(**command(original,"approve")))


@pytest.fixture(scope="module")
def browser(lab):
    pw = pytest.importorskip("playwright.sync_api")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        lab.url48 = "http://127.0.0.1:"+str(sock.getsockname()[1])
        server = uvicorn.Server(uvicorn.Config(api.app,log_level="error",ws="none"))
        thread = Thread(target=server.run,kwargs={"sockets":[sock]},daemon=True)
        thread.start()
        try:
            end = monotonic()+15
            while not server.started and monotonic()<end:
                sleep(.05)
            assert server.started
            with pw.sync_playwright() as runner:
                browser = runner.chromium.launch(channel=os.getenv("TUNER_BROWSER_CHANNEL"))
                yield browser
                browser.close()
        finally:
            server.should_exit=True
            thread.join(10)


@pytest.fixture
def ui(fresh,browser):
    l = fresh
    page = browser.new_page()
    page.set_default_timeout(6500)
    errors=[]
    page.on("pageerror",lambda error:errors.append(str(error)))
    page.goto(l.url48)
    l.page = page
    def login(token=None):
        page.click("#live")
        page.fill("#key",token or l.admin)
        page.press("#key","Enter")
        page.wait_for_selector("#body:not([hidden])")
        page.wait_for_selector("#leave:visible")
    l.login = login
    def action(op):
        page.click("#"+op)
        page.click("#accept")
        page.wait_for_selector("#body:not([hidden])")
    l.action = action
    yield l
    page.close()
    assert not errors


def test_browser_demo_keyboard_mobile(ui):
    p=ui.page
    assert "orders" in p.inner_text("#candidate")
    p.set_viewport_size({"width":390,"height":844})
    assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert p.locator(".scroll").evaluate("(node)=>node.scrollWidth<=node.clientWidth")
    p.focus("#live")
    p.keyboard.press("Enter")
    p.keyboard.type(ui.admin)
    p.keyboard.press("Enter")
    p.wait_for_selector("#stop")
    assert "orders" not in p.inner_text("body") and "İş yok" in p.inner_text("#badge")
    assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
    p.focus("#demo")
    p.keyboard.press("Enter")
    assert p.is_hidden("#leave") and sent(ui)==[]


def test_browser_unauthorized_viewer(ui):
    p = ui.page
    pending(ui)
    p.click("#live")
    p.fill("#key","z"*32)
    p.press("#key","Enter")
    p.get_by_text("Erişim reddedildi",exact=False).wait_for()
    ui.login(ui.reader)
    assert p.locator("#actions button").count()==0
    assert "Salt okunur" in p.inner_text("#context") and sent(ui)==["pending"]


def test_browser_approve_twice_then_cancel(ui):
    pending(ui)
    ui.login()
    p = ui.page
    p.click("#approve")
    p.evaluate("document.querySelector('#accept').click(); document.querySelector('#accept').click()")
    p.wait_for_selector("#cancel")
    ui.action("cancel")
    assert sent(ui)==["pending","approved","cancelled"]


def test_browser_reject_and_history(ui):
    first=pending(ui)
    second=pending(ui)
    ui.login()
    p=ui.page
    p.select_option("#job",first)
    p.get_by_text(first[:12],exact=False).first.wait_for(state="attached")
    p.wait_for_function("(key)=>document.querySelector('#job').value===key && !document.querySelector('#body').hidden",arg=first)
    ui.action("reject")
    assert act(ui.worker,"inspect",first)["state"]=="rejected"
    assert act(ui.worker,"inspect",second)["state"]=="pending"


def test_browser_expired_approval(ui):
    pending(ui)
    ui.login()
    p=ui.page
    p.click("#approve")
    ui.db.execute("UPDATE tuner46.jobs SET expires=now()")
    p.click("#accept")
    p.get_by_text("Hedef veya kayıt değişti",exact=False).wait_for()
    p.click("#refresh")
    p.wait_for_selector("#reject")
    assert p.locator("#approve").count()==0 and sent(ui)==["pending"]


def test_browser_offline(ui):
    pending(ui)
    ui.login()
    p=ui.page
    p.context.set_offline(True)
    p.get_by_text("Çevrimdışı",exact=False).wait_for()
    assert p.is_visible("#body") and p.is_disabled("#job")
    assert p.locator("#approve").count()==0
    p.context.set_offline(False)
    p.click("#refresh")
    p.wait_for_selector("#approve")
    assert sent(ui)==["pending"]


def test_browser_stop(ui):
    key=pending(ui)
    ui.login()
    ui.action("stop")
    assert "durduruldu" in ui.page.inner_text("#badge")
    assert sent(ui)==["pending","stopped"]
    assert act(ui.worker,"apply",key)["state"]=="denied"


def test_browser_missing_statistics(ui):
    pending(ui)
    ui.meta.execute("""UPDATE tuner_meta.runs SET summary=jsonb_set(summary,'{statistics}','"unavailable"')
                       WHERE run_id=(SELECT run_id FROM tuner_meta.runs ORDER BY captured_at DESC LIMIT 1)""")
    ui.login()
    assert "İstatistikler" in ui.page.inner_text("#reasons")
    assert ui.page.locator("#approve").count()==0 and sent(ui)==["pending"]


def test_browser_observation_gap(ui):
    pending(ui)
    ui.meta.execute("UPDATE tuner_meta.runs SET captured_at=captured_at-interval '2 hours'")
    ui.sample()
    ui.login()
    assert "observation_gap" in ui.page.inner_text("#candidate")
    assert ui.page.locator("#approve").count()==0 and sent(ui)==["pending"]


def test_browser_mirror_conflict(ui):
    pending(ui)
    with sqlite3.connect(ui.path) as db:
        db.execute("UPDATE audit SET state='manual'")
    ui.login()
    assert "Uyuşmazlık" in ui.page.inner_text("#copy")
    assert ui.page.locator("#approve").count()==0 and sent(ui)==["pending"]


def test_browser_wrong_physical_index(ui):
    key=pending(ui)
    data=report("sales",key)
    desk_service=api.app.state.desk
    assert desk_service.run({"sales":"reviewer"},"sales",key,Command(**command(data,"approve")))["state"]=="approved"
    job=act(ui.worker,"apply",key)
    idx=sql.Identifier(job["index"])
    ui.db.execute(sql.SQL("DROP INDEX sales.{}; CREATE INDEX {} ON sales.events(id)").format(idx,idx))
    ui.scan()
    ui.login()
    assert "kimliği" in ui.page.inner_text("#reasons")
    assert ui.page.locator("#undo").count()==0 and sent(ui)[-1]=="applied"


def test_browser_export_and_undo(ui):
    key=pending(ui)
    data=report("sales",key)
    desk_service=api.app.state.desk
    assert desk_service.run({"sales":"reviewer"},"sales",key,Command(**command(data,"approve")))["state"]=="approved"
    job=act(ui.worker,"apply",key)
    act(ui.witness,"observe",key,m.measure(ui.db,job))
    ui.scan()
    p=ui.page
    with p.expect_response("**/api/profiles/sales") as network:
        ui.login()
    body = network.value.json()
    with p.expect_download() as download:
        p.click("#export")
    saved=json.loads(download.value.path().read_bytes())
    cli = subprocess.check_output([sys.executable,"-m","tools.report48","sales","--job",key],timeout=30)
    assert saved==body==report("sales",key)==json.loads(cli)
    for metric in body["job"]["metrics"]:
        row=p.locator('[data-metric="'+metric["key"]+'"]')
        assert row.count()==1
        # Independently parse Turkish grouping and decimal signs from the DOM.
        for i,field in ((1,"baseline"),(2,"value")):
            text=row.locator("td").nth(i).inner_text().strip()
            if metric[field] is None:
                assert text=="—"
            else:
                unit=metric["unit"]
                assert text.endswith(unit)
                value=text.removesuffix(unit).strip().replace(".","").replace(",",".")
                assert float(value)==pytest.approx(metric[field],abs=.000501,rel=0)
    assert body["job"]["state"] in ("verified","review")
    ui.action("undo")
    assert sent(ui)[-1]=="undo_requested"
    assert act(ui.worker,"revert",key)["state"]=="reverted"
    ui.scan()
    p.click("#refresh")
    p.get_by_text("Geri alındı",exact=True).first.wait_for()
    assert sent(ui)[-1]=="reverted"


def test_browser_profile_switch(ui):
    from psycopg.conninfo import make_conninfo
    l = ui
    dsn = os.environ["V34_TEST_DSN"]
    key = pending(l)
    before=report("sales",key)
    l.pool.close()
    l.pool=MonitorPool(2)
    with fixture(dsn,"sales") as (_,reader,db,_):
        role = sql.Identifier(conninfo_to_dict(reader)["user"])
        owner = sql.Identifier(l.roles["owner"])
        db.execute(sql.SQL("""GRANT EXECUTE ON FUNCTION pg_catalog.pg_control_system() TO {};
            GRANT CREATE,USAGE ON SCHEMA sales TO {};
            ALTER TABLE sales.events OWNER TO {}""").format(role,owner,owner))
        spec = install(db,l.roles,l.record["candidate"],"west",str(UUID(int=0)),m.LIMITS)
        install47(db,conninfo_to_dict(l.url)["user"])
        install48(db)
        access = json.loads(l.env["TUNER48_ACCESS"])
        access["TUNER48_KEY_ADMIN"]["west"]="reviewer"
        bindings = json.loads(l.env["TUNER48_BINDINGS"])
        bindings["west"]=[spec["target_id"],"TUNER48_REVIEW_B"]
        env = dict(os.environ,TUNER_PROFILES='{"sales":"TUNER_TARGET_SALES","west":"TUNER_TARGET_WEST"}',
                   TUNER_POOL_SIZE="1",TUNER_TARGET_WEST=reader,TUNER48_REVIEW_B=make_conninfo(l.urls["reviewer"],dbname=db.info.dbname),
                   TUNER48_ACCESS=json.dumps(access),TUNER48_BINDINGS=json.dumps(bindings))
        # Release the fixture DBA session once both targets are provisioned.
        db.close()
        other = Desk(env)
        try:
            with patch.object(api.app.state,"desk",other):
                p=l.page
                l.login()
                assert p.locator("#approve").count()==1
                p.select_option("#profile","west")
                p.get_by_text("Hedef durduruldu",exact=True).wait_for()
                assert "west" in p.inner_text("#context") and "bir iş yok" in p.inner_text("#candidate")
                assert key[:12] not in p.inner_text("body") and p.locator("#approve").count()==0
                assert p.request.post(l.url48+"/api/profiles/west",headers={"Authorization":"Bearer "+l.admin},
                                      data=command(before,"approve")).status==409
                assert sent(l)==["pending"]
                with psycopg.connect(dsn,dbname=conninfo_to_dict(reader)["dbname"]) as control:
                    assert control.execute("SELECT count(*) FROM tuner46.events").fetchone()==(0,)
        finally:
            other.pool.close()


def test_browser_lost_response(ui):
    pending(ui)
    ui.login()
    p=ui.page
    def lost(route):
        assert route.fetch().ok
        route.abort()
    p.route("**/api/profiles/sales",lost,times=1)
    p.click("#approve")
    p.click("#accept")
    p.get_by_text("Bağlantı kurulamadı",exact=False).wait_for()
    assert p.locator("#approve").count()==0
    p.click("#refresh")
    p.wait_for_selector("#cancel")
    assert sent(ui)==["pending","approved"]
