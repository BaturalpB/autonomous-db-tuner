"""Persistent verification feedback."""
def ensure_history(db):
    db.execute("""
        CREATE TABLE IF NOT EXISTS public.tuning_history (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            query_template text NOT NULL,
            suggested_index text NOT NULL,
            hypopg_gain_pct double precision NOT NULL,
            ml_pred_before_ms double precision,
            ml_pred_after_ms double precision,
            actual_before_ms double precision NOT NULL,
            actual_after_ms double precision NOT NULL,
            actual_gain_pct double precision NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now()
        )
    """)


def record(db, template, index, metrics):
    db.execute("""
        INSERT INTO public.tuning_history
        (query_template, suggested_index, hypopg_gain_pct, ml_pred_before_ms,
         ml_pred_after_ms, actual_before_ms, actual_after_ms, actual_gain_pct)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
    """, (template, index, *metrics))


def recent_history(db):
    return history(db, limit=200)


def history(db, limit=None):
    if not db.execute("SELECT to_regclass('public.tuning_history') IS NOT NULL").fetchone()[0]:
        return []
    return db.execute("""
        SELECT id, created_at, query_template, suggested_index, hypopg_gain_pct,
               ml_pred_before_ms, ml_pred_after_ms, actual_before_ms,
               actual_after_ms, actual_gain_pct
        FROM public.tuning_history ORDER BY id DESC
    LIMIT %s
    """, (limit,)).fetchall()

# Keep only the latest workload baseline locally, separate from PostgreSQL writes.
from contextlib import closing, contextmanager
from pathlib import Path
import json
import sqlite3

SNAPSHOT_FILE = Path(__file__).with_name("data") / "workload.sqlite3"


@contextmanager
def workload_history():
    SNAPSHOT_FILE.parent.mkdir(exist_ok=True)
    with closing(sqlite3.connect(SNAPSHOT_FILE, timeout=10)) as store, store:
        store.execute("BEGIN IMMEDIATE")
        store.execute("CREATE TABLE IF NOT EXISTS workload (id INTEGER PRIMARY KEY, payload TEXT)")
        current = load_snapshot(store)
        yield current
        store.execute("INSERT OR REPLACE INTO workload VALUES (1, ?)", (json.dumps(current),))


def load_snapshot(store=None):
    if store is None:
        if not SNAPSHOT_FILE.exists():
            return {}
        with closing(sqlite3.connect(SNAPSHOT_FILE.as_uri() + "?mode=ro", uri=True)) as reader:
            if not reader.execute("SELECT 1 FROM sqlite_master WHERE name='workload'").fetchone():
                return {}
            return load_snapshot(reader)
    row = store.execute("SELECT payload FROM workload WHERE id=1").fetchone()
    return json.loads(row[0]) if row else {}
