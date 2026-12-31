"""Offline migration, with the active v4.7 observer stopped during installation."""
import os
from pathlib import Path

import psycopg
from psycopg import sql


def install(db):
    base = Path(__file__).resolve().parents[1]
    with db.transaction():
        db.execute("SET LOCAL search_path=pg_catalog")
        db.execute("SET LOCAL lock_timeout='2s'")
        db.execute("SELECT pg_advisory_xact_lock(46009,1)")
        owner,reviewer,watcher = db.execute("""SELECT pg_get_userbyid(nspowner),reviewer,watcher
              FROM pg_namespace,tuner46.control WHERE nspname='tuner46' FOR UPDATE OF control""").fetchone()
        if not watcher or not 160000<=db.info.server_version<170000:
            raise ValueError("Requires PostgreSQL 16 and v4.7 watchdog")
        db.execute(sql.SQL("SET LOCAL ROLE {}").format(sql.Identifier(owner)))
        db.execute("ALTER TABLE tuner46.jobs ADD COLUMN IF NOT EXISTS ddl jsonb")
        db.execute("""UPDATE tuner46.control SET enabled=false,stopped=true,
                      generation=generation+1,heartbeat=NULL""")
        script = (base/"execution46.sql").read_text(encoding="utf8")
        db.execute(script[script.index("CREATE OR REPLACE FUNCTION tuner46.operable"):])
        db.execute((base/"console48.sql").read_text(encoding="utf8"))
        db.execute(sql.SQL("""GRANT EXECUTE ON FUNCTION
              tuner46.console48(text,text,text,bigint,text,bigint) TO {}""").format(sql.Identifier(reviewer)))


if __name__=="__main__":
    with psycopg.connect(os.environ["TUNER46_DBA_DSN"],autocommit=True) as db:
        install(db)
