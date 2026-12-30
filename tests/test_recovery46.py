"""Dedicated disposable labs. Keep manual intervention cases isolated."""
import os

import psycopg
from psycopg import sql
import pytest

from executor46 import act
from tools import lab46 as m

pytestmark = pytest.mark.skipif(not os.getenv("V34_TEST_DSN"),reason="Disposable PostgreSQL required")


@pytest.fixture
def enabled():
    with m.laboratory(os.environ["V34_TEST_DSN"]) as lab:
        m.enable(lab)
        yield lab


def test_protect_replaced_index(enabled):
    l = enabled
    key = m.ready(l)
    job = act(l.worker,"apply",key)
    assert act(l.reviewer,"undo",key)["state"]=="undo_requested"
    name = sql.Identifier(job["index"])
    l.db.execute(sql.SQL("DROP INDEX sales.{}").format(name))
    l.db.execute(sql.SQL("CREATE INDEX {} ON sales.events(id)").format(name))
    oid = l.db.execute("SELECT to_regclass(%s)::oid",("sales."+job["index"],)).fetchone()[0]
    assert oid!=job["owned"]["oid"]
    assert act(l.worker,"revert",key)["state"]=="manual"
    assert l.db.execute("SELECT to_regclass(%s)::oid",("sales."+job["index"],)).fetchone()==(oid,)

def test_invalid_index_and_blocked_undo():
    with m.laboratory(os.environ["V34_TEST_DSN"]) as l:
        m.enable(l)
        key = m.ready(l)
        with pytest.raises(psycopg.errors.UniqueViolation):
            l.db.execute("CREATE UNIQUE INDEX CONCURRENTLY invalid_user ON sales.events(day)")
        assert act(l.worker,"apply",key)["state"]=="denied"
        assert l.db.execute("""SELECT indisvalid FROM pg_index
            WHERE indexrelid='sales.invalid_user'::regclass""").fetchone()==(False,)
        # Only the independent fixture owner removes this intentionally invalid fixture.
        l.db.execute("DROP INDEX sales.invalid_user")
        key = m.ready(l)
        created = act(l.worker,"apply",key)
        assert act(l.reviewer,"undo",key)["state"]=="undo_requested"
        with l.db.transaction():
            l.db.execute("LOCK TABLE sales.events IN ACCESS SHARE MODE")
            assert act(l.worker,"revert",key)["state"]=="manual"
        assert act(l.worker,"inspect",key)["catalog_match"]
        assert created["owned"]["valid"]


def test_independent_ddl_ledger():
    report = m.run(os.environ["V34_TEST_DSN"],5)
    assert report["committed_ddl"]==10 and report["interruptions"]==4
    assert not report["passed"]  # the release requires at least 100
    assert not any(report[k] for k in ("wrong","unauthorized","orphan","duplicate","user_lost"))
