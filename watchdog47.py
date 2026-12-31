"""Periodic least-privilege reconciliation and offline journal mirror."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, suppress
import json
import os
import re
import sqlite3
from threading import Lock

import psycopg

HEX = r"[a-f0-9]{64}"
STATES = frozenset(("pending","approved","rejected","cancelled","denied","applied","verified",
                    "review","undo_requested","reverted","manual","stopped"))


def config(env):
    entries = json.loads(env["TUNER47_WATCH"],object_pairs_hook=tuple)
    if type(entries)!=tuple or not 1<=len(entries)<=64:
        raise ValueError("Invalid observer list")
    result = {}
    for ident,key in entries:
        if (not re.fullmatch(HEX,ident) or ident in result or
                not re.fullmatch("TUNER47_DSN_[A-Z0-9_]+",key)):
            raise ValueError("Invalid observer binding")
        result[ident] = env[key]
    return result


# One writer per observer process. SQLite still serializes independent processes.
_WRITER = Lock()


def mirror(path,ident,rows):
    # Compare the entire prefix, but never materialize another history-sized list.
    with _WRITER, closing(sqlite3.connect(path,timeout=3)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS audit(
            target TEXT,seq INTEGER,job TEXT,state TEXT,at_us INTEGER,
            PRIMARY KEY(target,seq)) WITHOUT ROWID""")
        cursor = db.execute("SELECT seq,job,state,at_us FROM audit WHERE target=? ORDER BY seq",
                            (ident,))
        pos = 0
        while batch := cursor.fetchmany(2048):
            if batch!=rows[pos:pos+len(batch)]:
                raise ValueError("Diverged journal")
            pos += len(batch)
        def additions():
            for i in range(pos,len(rows)):
                seq,job,state,at_us = rows[i]
                if state not in STATES or (job is not None and not re.fullmatch(HEX,job)):
                    raise ValueError("Invalid event")
                yield ident,seq,job,state,at_us
        db.executemany("INSERT INTO audit VALUES (?,?,?,?,?)",additions())
        db.execute("CREATE TABLE IF NOT EXISTS checks48(target TEXT PRIMARY KEY, checked INTEGER)")
        db.execute("INSERT OR REPLACE INTO checks48 VALUES (?,strftime('%s','now'))",(ident,))
        return len(rows)-pos


def check(ident,dsn,path,startup):
    try:
        with psycopg.connect(dsn,connect_timeout=3,options="-c statement_timeout=4000 -c lock_timeout=500") as db:
            status, = db.execute("SELECT tuner46.sweep(%s,%s)",(ident,startup)).fetchone()
            rows = db.execute("""SELECT seq,job,state,(extract(epoch FROM occurred)*1000000)::bigint
                                 FROM tuner46.audit47 ORDER BY seq""",binary=True).fetchall()
        if not status["matched"]:
            return dict(target=ident,alarm="wrong_target",gap=True)
        added = mirror(path,ident,rows)
        alarm = ("quarantine" if status["quarantine"] else "review" if status["attention"] else
                 "stopped" if status["stopped"] else "gap" if status["gap"] else None)
        return dict(target=ident,alarm=alarm,added=added,events=len(rows),
                    **{k:status[k] for k in ("gap","attention","changed","stopped")})
    except (ValueError,sqlite3.Error):
        # A broken or divergent external copy must never keep renewing a live permit.
        # NULL is the explicit fail-closed binding. If unreachable, the lease expires.
        with suppress(psycopg.Error):
            with psycopg.connect(dsn,connect_timeout=3,options="-c statement_timeout=4000") as db:
                db.execute("SELECT tuner46.sweep(NULL,true)")
        return dict(target=ident,alarm="audit_unavailable",gap=True)
    except psycopg.Error:
        return dict(target=ident,alarm="observer_unavailable",gap=True)


def cycle(bindings,path,restart):
    with ThreadPoolExecutor(max_workers=8) as threads:
        pending = [threads.submit(check,k,v,path,k in restart) for k,v in bindings.items()]
        return [p.result() for p in pending]
