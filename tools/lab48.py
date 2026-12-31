"""Disposable operator, read-only collector, metadata store and observer."""
from contextlib import contextmanager
from uuid import uuid4
import os
from unittest.mock import patch

import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo

from db_settings import DatabaseSettings
from monitor_history import capture
from monitor_pool import MonitorPool
from tools.install48 import install
from tools.lab46 import enable
from tools.observer47 import observer
from watchdog47 import check


@contextmanager
def desk(dsn,folder):
    name,password = "report_"+uuid4().hex,uuid4().hex
    role = sql.Identifier(name)
    with psycopg.connect(dsn,autocommit=True) as db:
        db.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(role,sql.Literal(password)))
        marker,secret = "mark_"+uuid4().hex,uuid4().hex
        db.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(sql.Identifier(marker),sql.Literal(secret)))
        try:
            with observer(dsn) as lab:
                install(lab.db,marker)
                lab.db.execute(sql.SQL("""GRANT pg_read_all_stats TO {};
                   GRANT USAGE ON SCHEMA sales TO {};
                   GRANT EXECUTE ON FUNCTION pg_catalog.pg_control_system() TO {}""").format(role,role,role))
                reader = make_conninfo(dsn,user=name,password=password,dbname=lab.db.info.dbname)
                lab.path = folder/"audit.db"
                lab.scan = lambda:check(lab.ident,lab.url,lab.path,False)
                assert lab.scan()["stopped"]
                enable(lab)
                lab.settings = DatabaseSettings(reader)
                lab.pool = MonitorPool(2)
                lab.metadata = make_conninfo(dsn,dbname=lab.meta.info.dbname)
                try:
                    lab.marker = make_conninfo(dsn,user=marker,password=secret,dbname=lab.db.info.dbname)
                    with patch.dict(os.environ,TUNER_METADATA_DSN=lab.metadata,TUNER48_MARKER_SALES=lab.marker):
                        def sample():
                            lab.db.execute("SELECT * FROM sales.events WHERE id=125").fetchall()
                            capture(lab.pool,lab.settings,"sales")
                        lab.sample = sample
                        # Warm both marker phases before comparing two stable samples.
                        sample()
                        sample()
                        sample()
                        assert not lab.scan()["alarm"]
                        yield lab
                finally:
                    lab.pool.close()
        finally:
            db.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(marker)))
            db.execute(sql.SQL("DROP ROLE {}").format(role))


def settings(l):
    import json
    return dict(TUNER_PROFILES='{"sales":"TUNER_TARGET_SALES"}',
                TUNER_TARGET_SALES=l.settings.dsn,TUNER47_AUDIT=str(l.path),
                TUNER48_KEY_ADMIN=uuid4().hex,TUNER48_KEY_READ=uuid4().hex,
                TUNER48_BINDINGS=json.dumps({"sales":[l.ident,"TUNER48_REVIEW_A"]}),
                TUNER48_REVIEW_A=l.urls["reviewer"],TUNER_METADATA_DSN=l.metadata,
                TUNER48_ACCESS='{"TUNER48_KEY_ADMIN":{"sales":"reviewer"},"TUNER48_KEY_READ":{"sales":"viewer"}}')
