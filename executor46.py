"""Separate operator/witness/worker CLI. No HTTP endpoint, free-form DDL or model input."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys

import psycopg
from psycopg.types.json import Jsonb
from pydantic import Field, PositiveInt

from decision_budget import Contract, Limits, Window, assess
from shadow_record import digest, design, POLICY, MODEL


class Sample(Contract):
    window: Window
    measured_at: datetime
    free_bytes: PositiveInt
    errors: int = Field(ge=0)
    waiting_locks: int = Field(ge=0)


def check_sample(sample, limits, after=False):
    w = sample.window
    m = w.metrics()
    if (not w.committed or min(w.counts)<20 or sample.errors or sample.waiting_locks
            or sample.free_bytes < 2*limits.index_bytes
            or not 0<=(datetime.now(timezone.utc)-sample.measured_at).total_seconds()<=60
            or any(m[k]>getattr(limits,k) for k in
                   ("wal_per_write","wal_per_second","write_p95_ms","index_bytes"))
            or m["tps"]<limits.min_tps or bool(w.index_bytes)!=after):
        raise ValueError("Load or capacity outside permit")


def evidence(record,proof,spec):
    def valid(obj,key):
        return obj[key]==digest({k:v for k,v in obj.items() if k!=key})
    if (not valid(record,"record_id") or not valid(proof,"evidence_id")
            or record["candidate"]!=spec["candidate"] or record["candidate"]!=design(record["candidate"])
            or record["candidate_id"]!=digest(record["candidate"])
            or record["model"]!=MODEL or record["policy"]!=POLICY
            or record["database_id"]!=spec["database_id"] or record["target_id"]!=spec["target_id"]
            or record["schema_id"]!=spec["schema_id"] or not record["queryids"] or proof["lab"]==record["database_id"]
            or any(proof[k]!=record[k] for k in ("record_id","candidate_id","schema_id","target_id","policy"))
            or proof["model"]!="hypopg-joint-1" or proof["applied"] is not False
            or not 0<proof["actual_bytes"]<=proof["capacity"]==spec["limits"]["index_bytes"]
            or not 0<proof["measured_read_gain_pct"]<=100
            or len(proof["paired_range_pct"])!=2 or min(proof["paired_range_pct"])<=0):
        raise ValueError("Invalid clone evidence")


def packet(spec,record,proof,sample,ttl,nonce,coverage):
    evidence(record,proof,spec)
    if any(coverage.get(q)!="suggested" for q in record["queryids"]):
        raise ValueError("Unresolved query")
    check_sample(sample,Limits.model_validate(spec["limits"]))
    if type(ttl)!=int or not 1<=ttl<=900 or not isinstance(nonce,str) or not 1<=len(nonce)<=64:
        raise ValueError("Invalid request")
    return dict(spec=spec,record_id=record["record_id"],proof_id=proof["evidence_id"],
                families=sorted({digest(q)[:16] for q in record["queryids"]}),
                cost_gain_pct=proof["expected_cost_gain_pct"],
                clone_bytes=proof["actual_bytes"],gain_pct=proof["measured_read_gain_pct"],
                schema_id=record["schema_id"],measured_at=sample.measured_at.isoformat(),
                before=sample.model_dump(mode="json"),checked=True,ttl=ttl,nonce=nonce)


def call(db,op,key,arg=None):
    return db.execute("SELECT tuner46.operation(%s,%s,%s)",
                      (key,op,Jsonb(arg or {}))).fetchone()[0]


def observation(job,sample):
    try:
        req = job["request"]
        limits = Limits.model_validate(req["spec"]["limits"])
        check_sample(sample,limits,True)
        before = Sample.model_validate_json(json.dumps(req["before"]))
        outcome = assess(before.window,sample.window,limits)
        if sample.window.index_bytes!=job["owned"]["bytes"]:
            raise ValueError("Size mismatch")
        return dict(ok=outcome["decision"]=="manual_review",reasons=outcome["reasons"],
                    measured_at=sample.measured_at.isoformat(),sample=sample.model_dump(mode="json"))
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):
        return dict(ok=False,reasons=["invalid_observation"])


def act(db,action,key,sample=None):
    if not db.autocommit or db.info.transaction_status!=psycopg.pq.TransactionStatus.IDLE:
        raise ValueError("Dedicated idle session required")
    if action=="stop":
        return call(db,action,"")
    if action=="request":
        return call(db,action,digest(key),key)
    if action in ("inspect","reject","cancel","reconcile"):
        return call(db,action,key)
    if action in ("apply","revert"):
        # An interrupted delivery first observes committed catalogue and journal state.
        job = call(db,"reconcile",key)
        if job["state"]!={"apply":"approved","revert":"undo_requested"}[action]:
            return job
        return call(db,action,key)
    job = call(db,"inspect",key)
    if digest(job["request"])!=key:
        raise ValueError("Unexpected request digest")
    if action in ("approve","undo"):
        return call(db,action,key,dict(confirm=key))
    if action=="observe":
        return call(db,action,key,observation(job,sample))
    raise ValueError("Unknown operation")


def main(argv):
    action,*args = argv
    if action in ("apply","revert") and os.getenv("TUNER46_ENABLED")!="1":
        raise ValueError("Executor disabled")
    if action=="request":
        doc = json.loads(Path(args[0]).read_text(encoding="utf8"))
        doc["sample"] = Sample.model_validate_json(json.dumps(doc["sample"]))
        key = packet(**doc)
    else:
        key = args[0] if action!="stop" else ""
    sample = None
    if action=="observe":
        sample = Sample.model_validate_json(Path(args[1]).read_text(encoding="utf8"))
    with psycopg.connect(os.environ["TUNER46_DSN"],autocommit=True,connect_timeout=5,
                         options="-c statement_timeout=15000 -c lock_timeout=500") as db:
        return act(db,action,key,sample)


if __name__=="__main__":
    try:
        print(json.dumps(main(sys.argv[1:]),sort_keys=True))
    except (KeyError,IndexError,TypeError,ValueError,OSError,psycopg.Error) as exc:
        raise SystemExit("Operation unavailable: "+type(exc).__name__) from None
