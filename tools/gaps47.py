"""Verify gaps against two disposable instances or two separate lab databases."""
from contextlib import ExitStack
import json
import os
from pathlib import Path
from time import perf_counter
from unittest.mock import patch
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from db_settings import DatabaseSettings
from monitor import inspect_target
from monitor_history import capture, delta
from monitor_pool import MonitorPool
from tools.release41 import fixture


def run(first,second):
    with ExitStack() as stack:
        a,reader,admin,queries = stack.enter_context(fixture(first,"sales"))
        b,_,meta,_ = stack.enter_context(fixture(second,"archive"))
        role = sql.Identifier(conninfo_to_dict(reader)["user"])
        admin.execute(sql.SQL("GRANT EXECUTE ON FUNCTION pg_catalog.pg_control_system() TO {}").format(role))
        meta.execute((Path(__file__).resolve().parents[1]/"metadata.sql").read_text())
        stack.enter_context(patch.dict(os.environ,TUNER_METADATA_DSN=make_conninfo(
            second,dbname=meta.info.dbname)))
        target = DatabaseSettings(reader)
        pool = MonitorPool(3)
        stack.callback(pool.close)

        def save():
            admin.execute(queries[1]).fetchall()
            capture(pool,target,"sales")
            return delta(pool,target,"sales",evidence=True)

        assert save()["status"]=="baseline"
        assert save()["status"]=="complete"
        report = dict(separate_servers=a!=b,events=[])
        for name,db in [("metadata",meta),("target",admin)]:
            pool.close()
            pool = MonitorPool(3)
            stack.callback(pool.close)
            save()
            assert save()["status"]=="complete"
            stmt = sql.SQL("ALTER DATABASE {} ALLOW_CONNECTIONS ").format(sql.Identifier(db.info.dbname))
            start = perf_counter()
            control = stack.enter_context(psycopg.connect(second if name=="metadata" else first,autocommit=True))
            control.execute(stmt+sql.SQL("false"))
            try:
                try:
                    capture(pool,target if name=="metadata" else DatabaseSettings(reader,timeout=2),"sales")
                except psycopg.OperationalError:
                    pass
                else:
                    raise AssertionError("Did not observe failure")
                if name=="metadata":
                    assert inspect_target(pool,target)["workload"]
            finally:
                control.execute(stmt+sql.SQL("true"))
            assert delta(pool,target,"sales")["status"]=="observation_gap"
            gap = save()
            assert gap["status"]=="observation_gap" and not gap["records"] and gap["observed"] is None
            assert save()["status"]=="complete"
            report["events"].append(dict(outage=name,recovery_ms=1000*(perf_counter()-start),
                                         first=gap["status"],second="complete"))
        pool.close()
        pool = MonitorPool(3)
        stack.callback(pool.close)
        assert save()["status"]=="observation_gap"
        assert save()["status"]=="complete"
        with patch.dict(os.environ,TUNER_LINEAGE_SALES=str(uuid4())):
            assert delta(pool,target,"sales")["status"]=="no_history"
        meta.execute("UPDATE tuner_meta.runs SET captured_at=captured_at-interval '8 hours'")
        assert save()["status"]=="observation_gap"
        return dict(report,restart="observation_gap",new_lineage="no_history",simulated_8h_gap="observation_gap")


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    result = run(os.environ["LAB_A"],os.environ["LAB_B"])
    assert result["separate_servers"]
    print(json.dumps(result,indent=2))
