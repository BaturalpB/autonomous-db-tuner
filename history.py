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
    if db.execute("SELECT to_regclass('public.tuning_history') IS NOT NULL").fetchone()[0]:
        return history(db, limit=200)
    return []


def history(db, limit=None):
    return db.execute("""
        SELECT id, created_at, query_template, suggested_index, hypopg_gain_pct,
               ml_pred_before_ms, ml_pred_after_ms, actual_before_ms,
               actual_after_ms, actual_gain_pct
        FROM public.tuning_history ORDER BY id DESC
    LIMIT %s
    """, (limit,)).fetchall()
