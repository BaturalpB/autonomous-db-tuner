"""Private, paired backup of the history outbox and one dedicated SQLite policy."""
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3

from bandit_agent import BanditAgent
import history
from orchestrator import replay_pending, validated_feedback

FILES = ("history.json","policy.db")


def checksum(path):
    return sha256(path.read_bytes()).hexdigest()


def ledger(rows,store):
    events = {}
    for row in rows:
        data = row.get("cycle_metrics")
        if not data or data.get("policy_status")=="invalid":
            continue
        feedback = validated_feedback(data)
        key = data["event_id"]
        state = data["policy_status"]
        if key in events or state not in ("applied","pending"):
            raise ValueError("Ambiguous outbox")
        events[key] = (state,feedback.context.source)
    delivered = dict(store.execute("SELECT event_id,source FROM policy_events"))
    if (any(events.get(k,(None,None))[1]!=v for k,v in delivered.items()) or
            any(s=="applied" and k not in delivered for k,(s,_) in events.items())):
        raise ValueError("Different policy or incomplete history")
    return dict(events=len(events),delivered=len(delivered),
                pending=sum(s=="pending" for s,_ in events.values()))


def require_idle(db):
    if not db.autocommit or db.info.transaction_status:
        raise ValueError("Dedicated idle database connection required")


def backup(db,agent,folder):
    require_idle(db)
    if not agent.path.is_file():
        raise ValueError("Missing policy")
    folder = Path(folder)
    folder.mkdir(mode=0o700)
    with db.transaction():
        # Writers append to PostgreSQL before delivery. Freeze the event set
        # first. BEGIN IMMEDIATE then holds SQLite updates until both copies exist.
        db.execute("LOCK TABLE public.tuning_history IN SHARE MODE NOWAIT")
        with closing(sqlite3.connect(agent.path.resolve().as_uri()+"?mode=rw",uri=True)) as writer:
            writer.execute("BEGIN IMMEDIATE")
            rows = [r for r, in db.execute(
                "SELECT to_jsonb(h) FROM public.tuning_history h ORDER BY id")]
            stats = ledger(rows,writer)
            (folder/FILES[0]).write_text(json.dumps(rows,allow_nan=False),encoding="utf8")
            with closing(sqlite3.connect(agent.path)) as src, closing(sqlite3.connect(folder/FILES[1])) as dst:
                src.backup(dst)
    result = dict(version=47,rows=len(rows),**stats,sha256={f:checksum(folder/f) for f in FILES})
    (folder/"manifest.json").write_text(json.dumps(result,sort_keys=True),encoding="utf8")
    return result


def restore(db,folder,destination):
    """Only offline, new stores. A failed staging directory must never be activated."""
    require_idle(db)
    folder,destination = Path(folder),Path(destination)
    manifest = json.loads((folder/"manifest.json").read_text(encoding="utf8"))
    if manifest["version"]!=47 or manifest["sha256"]!={f:checksum(folder/f) for f in FILES}:
        raise ValueError("Damaged backup")
    raw = (folder/FILES[0]).read_text(encoding="utf8")
    rows = json.loads(raw)
    if len(rows)!=manifest["rows"] or db.execute(
            "SELECT to_regclass('public.tuning_history')").fetchone()[0] is not None:
        raise ValueError("Expected complete backup and empty target")
    destination.mkdir(mode=0o700)
    agent = BanditAgent(destination/"policy.db")
    with closing(sqlite3.connect(folder.resolve().joinpath(FILES[1]).as_uri()+"?mode=ro",uri=True)) as src:
        if src.execute("PRAGMA integrity_check").fetchall()!=[("ok",)]:
            raise ValueError("Invalid policy file")
        before = ledger(rows,src)
        if any(before[k]!=manifest[k] for k in before):
            raise ValueError("Manifest mismatch")
        with closing(sqlite3.connect(agent.path)) as dst:
            src.backup(dst)
    with db.transaction():
        history.ensure_history(db)
        db.execute("ALTER TABLE public.tuning_history ADD COLUMN cycle_metrics jsonb")
        db.execute("""INSERT INTO public.tuning_history OVERRIDING SYSTEM VALUE
            SELECT * FROM jsonb_populate_recordset(NULL::public.tuning_history,%s::jsonb)""",(raw,))
        db.execute("""SELECT setval(pg_get_serial_sequence('public.tuning_history','id'),
                   COALESCE(max(id),1),count(*)>0) FROM public.tuning_history""")
        acknowledged = 0
        while batch:=replay_pending(db,agent):
            acknowledged += batch
        restored = [r for r, in db.execute("SELECT to_jsonb(h) FROM public.tuning_history h ORDER BY id")]
        with agent.store() as policy:
            after = ledger(restored,policy)
        if (after["delivered"]!=before["events"] or acknowledged!=before["pending"]
                or len(rows)!=len(restored) or after["pending"]):
            raise ValueError("Replay mismatch")
    result = dict(before=before,after=after,acknowledged=acknowledged,
                  new_rewards=after["delivered"]-before["delivered"])
    (destination/"ready.json").write_text(json.dumps(result),encoding="utf8")
    return result
