"""Equal-weight diagnostics from cumulative counters and recent verifications."""
from anomaly import detect_ml_anomalies
from cardinality_analyzer import read_session
from history import recent_history
from index_auditor import audit_indexes


def health_score(db, rows=None):
    with read_session(db):
        hits, reads, deadlocks, transactions = db.execute("""
            SELECT blks_hit, blks_read, deadlocks, xact_commit+xact_rollback
            FROM pg_stat_database WHERE datname=current_database()
        """).fetchone()
        live, dead, populated, stale = db.execute("""
            SELECT coalesce(sum(n_live_tup),0)::bigint, coalesce(sum(n_dead_tup),0)::bigint,
                   count(*) FILTER (WHERE n_live_tup>0 OR n_mod_since_analyze>0),
                   count(*) FILTER (WHERE n_mod_since_analyze>50+0.1*n_live_tup
                     OR (n_live_tup>0 AND last_analyze IS NULL AND last_autoanalyze IS NULL))
            FROM pg_stat_user_tables
        """).fetchone()
        waiting = db.execute("""
            SELECT count(DISTINCT l.pid) FROM pg_locks l JOIN pg_stat_activity a USING(pid)
            WHERE NOT l.granted AND a.datname=current_database()
        """).fetchone()[0]
        indexes = db.execute("SELECT count(*) FROM pg_stat_user_indexes").fetchone()[0]
        flagged = len(audit_indexes(db))
        if rows is None:
            rows = recent_history(db)

    events = detect_ml_anomalies(rows)
    alerts = len(events)
    parts = []

    def add(name, penalty, reason):
        parts.append(dict(name=name, score=max(0, min(100, round(100-penalty))), reason=reason))

    miss = reads / max(1, hits+reads)
    add("Query Performance", 50*miss + 50*min(1, alerts/max(1, len(rows))),
        f"{reads}/{hits+reads} blok PostgreSQL önbelleği dışında · {len(rows)} ölçümde {alerts} anomali")
    add("Index Efficiency", 100*flagged/max(1, indexes),
        f"{indexes} indeksten {flagged} tanesi kullanılmıyor veya örtüşüyor")
    add("Lock Management", 15*waiting + min(50, 10000*deadlocks/max(1, transactions)),
        f"{waiting} bekleyen oturum · {transactions} işlemde {deadlocks} deadlock")
    add("Storage Efficiency", 100*dead/max(1, live+dead),
        f"{live} canlı, {dead} ölü satır (tahmini)")
    add("Maintenance", 100*stale/max(1, populated),
        f"{populated} aktif tabloda {stale} eksik veya eski istatistik")
    return {"score": round(sum(p["score"] for p in parts)/len(parts)), "breakdown": parts, "alerts": events}
