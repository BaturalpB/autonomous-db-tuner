"""One-shot B-tree rehearsal. Disposable databases only. No persistent index path."""
import re
from math import isfinite

from psycopg import sql
from psycopg.types.json import Jsonb
from psycopg.pq import TransactionStatus

from index_lab import ddl, validate
from monitor import inventory
from shadow_record import design, digest, schema_id, POLICY, MODEL


def target(db):
    if (not re.fullmatch(r"tuner_lab_[a-f0-9]{32}",db.info.dbname) or not db.autocommit
            or db.info.transaction_status!=TransactionStatus.IDLE):
        raise ValueError("Require a new idle disposable lab session")
    return digest(db.execute("""SELECT system_identifier::text,oid::bigint
        FROM pg_catalog.pg_control_system(),pg_catalog.pg_database
        WHERE datname=current_database()""").fetchone())


def signature(db):
    tables,edges = inventory(db)
    return schema_id([v for (schema,_),v in tables.items() if schema!="tuner_guard"],edges)


def check_record(record):
    body = {k:v for k,v in record.items() if k!="record_id"}
    if (record["record_id"]!=digest(body) or record["candidate_id"]!=digest(design(record["candidate"]))
            or record["policy"]!=POLICY or record["model"]!=MODEL
            or record["candidate"]!=design(record["candidate"])):
        raise ValueError("Stale or malformed shadow identity")


def measure(db, record, workload, capacity, repetitions=10):
    check_record(record)
    lab = target(db)
    if lab==record["database_id"] or signature(db)!=record["schema_id"]:
        raise ValueError("Expected a separate matching copy")
    result = validate(db,workload,capacity,repetitions)
    if ([design(s) for s in result["selected"]]!=[record["candidate"]]
            or not result["within_real_budget"] or signature(db)!=record["schema_id"]):
        raise ValueError("Isolated candidate does not match or exceeds budget")
    def weighted(run):
        return sum(w*x for w,x in zip(result["calls"],run["read_median_ms"],strict=True))
    a,b,c,d = map(weighted,result["runs"])
    changes = sorted([100*(1-b/a),100*(1-c/d)])
    proof = dict(record_id=record["record_id"],candidate_id=record["candidate_id"],
                 target_id=record["target_id"],lab=lab,schema_id=record["schema_id"],
                 capacity=capacity,actual_bytes=result["after"]["index_bytes"],
                 model="hypopg-joint-1",policy=POLICY,expected_cost_gain_pct=result["estimated_gain_pct"],
                 measured_read_gain_pct=result["measured_gain_pct"],paired_range_pct=changes,
                 read_trials_ms=[a,b,c,d],applied=False)
    return dict(proof,evidence_id=digest(proof))


def check_match(db, record, proof):
    check_record(record)
    if (proof["evidence_id"]!=digest({k:v for k,v in proof.items() if k!="evidence_id"})
            or proof["lab"]!=target(db) or proof["lab"]==record["database_id"]
            or any(record[k]!=proof[k] for k in ("record_id","target_id","candidate_id","schema_id","policy"))
            or signature(db)!=proof["schema_id"] or not 0<proof["actual_bytes"]<=proof["capacity"]
            or not isfinite(proof["measured_read_gain_pct"])):
        raise ValueError("Evidence mismatch")


def forecast(db,record,calibration):
    """Freeze an optional estimate BEFORE validation. Never fill it with test outcomes."""
    check_match(db,record,calibration)
    result = dict(record,model="clone-abba-1",expected_gain_pct=calibration["measured_read_gain_pct"],
                  uncertainty=dict(kind="paired_range_pct",values=calibration["paired_range_pct"]),
                  calibration_id=calibration["evidence_id"])
    return dict(result,forecast_id=digest(result))


def propose(db,record,proof,ttl=300):
    check_match(db,record,proof)
    if type(ttl) is not int or not 1<=ttl<=900:
        raise ValueError("Invalid approval lifetime")
    proposal = digest([proof["lab"],record["record_id"],proof["evidence_id"]])
    row = db.execute("""INSERT INTO tuner_guard.rehearsals
        (id,lab,item,signature,capacity,expires,owner_name,reviewer)
        SELECT %s,lab,%s,%s,%s,clock_timestamp()+%s * interval '1 second',current_user,reviewer
        FROM tuner_guard.permit WHERE lab=%s AND candidate=%s AND evidence=%s AND reviewer<>current_user
        ON CONFLICT(id) DO NOTHING RETURNING id""",
        (proposal,Jsonb(record["candidate"]),proof["schema_id"],proof["capacity"],ttl,
         proof["lab"],proof["candidate_id"],proof["evidence_id"])).fetchone()
    if not row:
        raise ValueError("Unapproved lab or duplicate proposal")
    return proposal


def approve(db, proposal):
    if not db.autocommit or db.info.transaction_status!=TransactionStatus.IDLE:
        raise ValueError("Require idle approval session")
    row = db.execute("""UPDATE tuner_guard.rehearsals SET approved=true
        WHERE id=%s AND reviewer=current_user AND owner_name<>current_user AND NOT approved
        AND state='pending' AND expires>clock_timestamp() RETURNING id""",(proposal,)).fetchone()
    if not row:
        raise ValueError("Approval denied")


def verify(db, relation, capacity):
    row = db.execute("""SELECT i.indisvalid AND i.indisready, pg_relation_size(i.indexrelid)
        FROM pg_catalog.pg_index i WHERE indexrelid=%s::regclass""",(relation,)).fetchone()
    if not row or not row[0] or not 0<row[1]<=capacity:
        raise ValueError("Invalid or oversized index")
    return row[1]


def rehearse(db, proposal):
    lab = target(db)
    # Commit the claim before DDL. A lost connection leaves a non-replayable claim.
    row = db.execute("""UPDATE tuner_guard.rehearsals r SET state='claimed'
        FROM tuner_guard.permit p WHERE r.id=%s AND r.lab=%s AND r.owner_name=current_user
        AND p.lab=r.lab AND p.reviewer=r.reviewer AND r.state='pending' AND r.approved
        AND r.expires>clock_timestamp()
        RETURNING r.item,r.signature,r.capacity,p.candidate""",(proposal,lab)).fetchone()
    if not row:
        raise ValueError("Claim denied")
    item,stamp,capacity,allowed = row
    name = "rehearsal_"+proposal[:32]
    relation = sql.Identifier(item["schema"],name).as_string(db)
    try:
        with db.transaction(force_rollback=True):
            db.execute("SET LOCAL search_path=pg_catalog")
            db.execute("SET LOCAL lock_timeout='500ms'")
            db.execute("SET LOCAL statement_timeout='10s'")
            if item!=design(item) or digest(design(item))!=allowed:
                raise ValueError("Candidate outside permit")
            db.execute(sql.SQL("LOCK TABLE ONLY {} IN SHARE MODE").format(
                sql.Identifier(item["schema"],item["table"])))
            if stamp!=signature(db) or not db.execute("""SELECT 1 FROM tuner_guard.rehearsals
                    WHERE id=%s AND expires>clock_timestamp()""",(proposal,)).fetchone():
                raise ValueError("Expired or changed schema")
            db.execute(ddl(item,name))
            size = verify(db,relation,capacity)
        if db.execute("SELECT to_regclass(%s)",(relation,)).fetchone()[0] is not None:
            raise RuntimeError("Reconciliation required")
    except Exception:
        if not db.closed and db.info.transaction_status==TransactionStatus.IDLE:
            db.execute("UPDATE tuner_guard.rehearsals SET state='needs_review' WHERE id=%s",(proposal,))
        raise
    db.execute("UPDATE tuner_guard.rehearsals SET state='rolled_back' WHERE id=%s",(proposal,))
    return dict(id=proposal,verified_bytes=size,state="rolled_back",applied=False)
