"""Self-contained synthetic source, metadata and clone. No production entry point."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import json
import os
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

import approval_lab as lab
from db_settings import DatabaseSettings
from monitor_history import capture
from monitor_pool import MonitorPool
from shadow import shadow
from tools.release41 import fixture


def install(db, reviewer, proof):
    # This permit and its role exist only inside our disposable fixture.
    db.execute("""CREATE SCHEMA tuner_guard;
        CREATE TABLE tuner_guard.permit(lab text PRIMARY KEY,candidate text,evidence text,reviewer name);
        CREATE TABLE tuner_guard.rehearsals(
          id text PRIMARY KEY, lab text NOT NULL, item jsonb NOT NULL, signature text NOT NULL,
          capacity bigint NOT NULL, expires timestamptz NOT NULL,
          owner_name name NOT NULL, reviewer name NOT NULL, approved boolean NOT NULL DEFAULT false,
          state text NOT NULL DEFAULT 'pending')""")
    db.execute("INSERT INTO tuner_guard.permit VALUES (%s,%s,%s,%s)",
               (proof["lab"],proof["candidate_id"],proof["evidence_id"],reviewer))
    db.execute(sql.SQL("GRANT USAGE ON SCHEMA tuner_guard TO {}").format(sql.Identifier(reviewer)))
    db.execute(sql.SQL("GRANT SELECT,UPDATE(approved) ON tuner_guard.rehearsals TO {}").format(
        sql.Identifier(reviewer)))


@contextmanager
def scenario(dsn):
    with (fixture(dsn,"sales") as (_,reader,source,queries),
          fixture(dsn,"sales") as (_,_,clone,_),
          fixture(dsn,"archive") as (_,_,meta,_)):
        role = conninfo_to_dict(reader)["user"]
        source.execute(sql.SQL("GRANT EXECUTE ON FUNCTION pg_catalog.pg_control_system() TO {}")
                       .format(sql.Identifier(role)))
        meta.execute((Path(__file__).resolve().parents[1]/"metadata.sql").read_text())
        store = make_conninfo(dsn,dbname=meta.info.dbname)
        target = DatabaseSettings(reader)
        pool = MonitorPool(2)
        try:
            with patch.dict(os.environ,TUNER_METADATA_DSN=store):
                capture(pool,target,"sales")
                for _ in range(4):
                    source.execute(queries[1]).fetchall()
                report = shadow_after_capture(pool,target)
                record, = report["records"]
                workload = [dict(sql=queries[1],calls=4)]
                calibration = lab.measure(clone,record,workload,5*1024**2)
                prediction = lab.forecast(clone,record,calibration)
                proof = lab.measure(clone,record,workload,5*1024**2)
        finally:
            pool.close()
        reviewer = "reviewer_"+uuid4().hex
        password = uuid4().hex
        clone.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
            sql.Identifier(reviewer),sql.Literal(password)))
        try:
            install(clone,reviewer,proof)
            with psycopg.connect(dsn,dbname=clone.info.dbname,user=reviewer,password=password,
                                  autocommit=True) as operator:
                yield record,proof,source,clone,operator,meta,prediction,calibration
        finally:
            clone.execute(sql.SQL("DROP OWNED BY {}").format(sql.Identifier(reviewer)))
            clone.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(reviewer)))


def shadow_after_capture(pool,target):
    capture(pool,target,"sales")
    return shadow(pool,target,"sales")


def run(dsn):
    with scenario(dsn) as (record,proof,source,clone,operator,meta,prediction,calibration):
        proposal = lab.propose(clone,record,proof)
        lab.approve(operator,proposal)
        def attempt(_):
            with psycopg.connect(dsn,dbname=clone.info.dbname,autocommit=True) as db:
                try:
                    return lab.rehearse(db,proposal)
                except ValueError:
                    return dict(state="denied")
        with ThreadPoolExecutor(2) as workers:
            outcomes = list(workers.map(attempt,range(2)))
        events = meta.execute("SELECT snapshot FROM tuner_meta.runs").fetchall()
        remaining = [db.execute("SELECT count(*) FROM pg_indexes WHERE schemaname='sales'").fetchone()[0]
                     for db in (source,clone)]
        passed = (sorted(x["state"] for x in outcomes)==["denied","rolled_back"]
                  and remaining==[0,0] and len(events)==2 and "SELECT " not in json.dumps(events))
        return dict(record=record,calibration=calibration,forecast=prediction,proof=proof,
                    error_pp=proof["measured_read_gain_pct"]-prediction["expected_gain_pct"],
                    attempts=outcomes,indexes_after=remaining,passed=passed)


if __name__=="__main__":
    result = run(os.environ["LAB_A"])
    print(json.dumps(result,indent=2))
    raise SystemExit(0 if result["passed"] else 1)
