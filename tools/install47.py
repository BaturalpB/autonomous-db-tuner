"""Offline, one-time upgrade of a v4.6 target. Always leaves execution disabled."""
from pathlib import Path
import os
import re
import sys

import psycopg
from psycopg import sql


def install(db,watcher):
    if not re.fullmatch("[a-z][a-z0-9_]{0,62}",watcher) or not 160000<=db.info.server_version<170000:
        raise ValueError("Unsupported watcher")
    base = Path(__file__).resolve().parents[1]
    with db.transaction():
        db.execute("SET LOCAL search_path=pg_catalog")
        db.execute("SET LOCAL lock_timeout='2s'")
        db.execute("SELECT pg_advisory_xact_lock(46009,1)")
        db.execute("LOCK TABLE tuner46.control IN ACCESS EXCLUSIVE MODE")
        owner,table = db.execute("""SELECT pg_get_userbyid(nspowner), (spec->>'table_oid')::oid
            FROM pg_namespace,tuner46.control WHERE nspname='tuner46'""").fetchone()
        ok = db.execute("""SELECT rolcanlogin AND NOT (rolsuper OR rolcreatedb OR rolcreaterole
            OR rolreplication OR rolbypassrls OR EXISTS(SELECT FROM pg_auth_members WHERE member=r.oid)
            OR has_function_privilege(r.oid,'tuner46.operation(text,text,jsonb)','EXECUTE')
            OR has_table_privilege(r.oid,%s,'INSERT,UPDATE,DELETE,TRUNCATE')
            OR has_schema_privilege(r.oid,'tuner46','CREATE')
            OR has_schema_privilege(r.oid,(SELECT relnamespace FROM pg_class WHERE oid=%s),'CREATE'))
            FROM pg_roles r WHERE rolname=%s""",(table,table,watcher)).fetchone()
        if ok!=(True,):
            raise ValueError("Separate observer role required")
        db.execute(sql.SQL("SET LOCAL ROLE {}").format(sql.Identifier(owner)))
        db.execute("""ALTER TABLE tuner46.control ADD COLUMN IF NOT EXISTS watcher name,
            ADD COLUMN IF NOT EXISTS heartbeat timestamptz,
            ADD COLUMN IF NOT EXISTS boot_at bigint NOT NULL DEFAULT
              (extract(epoch FROM pg_postmaster_start_time())*1000000)::bigint""")
        db.execute("""UPDATE tuner46.control SET enabled=false,stopped=true,generation=generation+1,
                      watcher=%s,heartbeat=NULL""",(watcher,))
        db.execute("ALTER TABLE tuner46.jobs ADD COLUMN IF NOT EXISTS ddl jsonb")
        script = (base/"execution46.sql").read_text(encoding="utf8")
        db.execute(script[script.index("CREATE OR REPLACE FUNCTION tuner46.operable"):])
        db.execute((base/"watchdog47.sql").read_text(encoding="utf8"))
        for permission in ("USAGE ON SCHEMA tuner46","EXECUTE ON FUNCTION tuner46.sweep(text,boolean)",
                           "SELECT ON TABLE tuner46.audit47"):
            db.execute(sql.SQL("GRANT "+permission+" TO {}").format(sql.Identifier(watcher)))


if __name__=="__main__":
    with psycopg.connect(os.environ["TUNER46_DBA_DSN"],autocommit=True) as db:
        install(db,sys.argv[1])
