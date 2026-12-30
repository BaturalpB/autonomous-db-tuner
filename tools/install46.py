"""One-time provisioning by a DBA. No change of application table ownership here."""
from pathlib import Path
import re
from uuid import UUID
import json
import os
import sys

import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb

from decision_budget import Limits
from monitor import inventory
from shadow_record import design, digest, schema_id

ROLES = ("owner","witness","reviewer","worker")


def install(db,roles,candidate,profile,lineage,limits):
    keys = candidate["columns"]
    if (set(roles)!=set(ROLES) or len(set(roles.values()))!=4
            or candidate!=design(candidate) or not 1<=len(keys)<=4 or len(keys)!=len(set(keys))
            or any(not re.fullmatch("[a-z][a-z0-9_]{0,62}",s) for s in
                   [*roles.values(),candidate["schema"],candidate["table"],*keys,profile])
            or not 160000<=db.info.server_version<170000):
        raise ValueError("Unsupported permit")
    limits = Limits.model_validate(limits)
    table = (candidate["schema"],candidate["table"])
    catalog,edges = inventory(db)
    tables = list(catalog.values())
    if not set(keys)<=set(catalog[table]["columns"]):
        raise ValueError("Unknown key")
    with db.transaction():
        db.execute("SET LOCAL search_path=pg_catalog")
        for role,name in roles.items():
            attrs = db.execute("""SELECT rolcanlogin,rolsuper,rolcreatedb,rolcreaterole,rolreplication,
                rolbypassrls,EXISTS(SELECT 1 FROM pg_auth_members WHERE member=r.oid)
                FROM pg_roles r WHERE rolname=%s""",(name,)).fetchone()
            if attrs!=(role!="owner",False,False,False,False,False,False):
                raise ValueError("Dedicated roles required")
        oid,owner = db.execute("""SELECT c.oid,pg_get_userbyid(c.relowner)
             FROM pg_class c JOIN pg_namespace n ON c.relnamespace=n.oid
             WHERE n.nspname=%s AND c.relname=%s AND c.relkind='r' AND NOT c.relispartition
               AND c.relpersistence='p' AND NOT EXISTS
                 (SELECT 1 FROM pg_inherits WHERE c.oid IN (inhrelid,inhparent))""",table).fetchone()
        if owner!=roles["owner"] or any(db.execute(
                "SELECT has_schema_privilege(%s,%s,'CREATE') OR has_table_privilege(%s,%s,'INSERT,UPDATE,DELETE,TRUNCATE')",
                (roles[r],table[0],roles[r],oid)).fetchone()[0] for r in ROLES[1:]):
            raise ValueError("Role separation required")
        system,dboid = db.execute("""SELECT system_identifier::text,oid::bigint
              FROM pg_control_system(),pg_database WHERE datname=current_database()""").fetchone()
        spec = dict(target_id=digest([profile,system,dboid,str(UUID(lineage))]),
                    database_id=digest([system,dboid]),schema_id=schema_id(tables,edges),
                    candidate=candidate,limits=limits.model_dump(),policy=limits.key(),table_oid=oid)
        ident = sql.Identifier(owner)
        db.execute(sql.SQL("CREATE SCHEMA tuner46 AUTHORIZATION {}").format(ident))
        db.execute(sql.SQL("GRANT EXECUTE ON FUNCTION pg_catalog.pg_control_system() TO {}").format(ident))
        db.execute(sql.SQL("SET LOCAL ROLE {}").format(ident))
        db.execute((Path(__file__).resolve().parents[1]/"execution46.sql").read_text())
        db.execute("""INSERT INTO tuner46.control
          (system_id,database_oid,spec,baseline,witness,reviewer,worker)
          VALUES(%s,%s,%s,tuner46.signature(%s),%s,%s,%s)""",
          (system,dboid,Jsonb(spec),oid,roles["witness"],roles["reviewer"],roles["worker"]))
        for name in ROLES[1:]:
            principal = sql.Identifier(roles[name])
            db.execute(sql.SQL("GRANT USAGE ON SCHEMA tuner46 TO {}").format(principal))
            db.execute(sql.SQL("GRANT EXECUTE ON FUNCTION tuner46.operation(text,text,jsonb) TO {}").format(principal))
        return spec


if __name__=="__main__":
    doc = json.loads(Path(sys.argv[1]).read_text(encoding="utf8"))
    with psycopg.connect(os.environ["TUNER46_DBA_DSN"],autocommit=True) as db:
        print(json.dumps(install(db,**doc)))
