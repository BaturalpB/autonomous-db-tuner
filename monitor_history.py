"""Explicit snapshot capture. No schema changes on monitored databases."""
from monitor_delta import compare
from shadow_record import digest, records, source
import os
from uuid import UUID, uuid4

from psycopg.types.json import Jsonb
from db_settings import DatabaseSettings
from time import monotonic
from monitor import read_target, render_report, SCAN_SECONDS


class HistoryUnavailable(Exception):
    pass


def identity(db, profile):
    # Preserve the profile boundary even when two profiles point at the same DB.
    cluster, oid = db.execute("""
        SELECT system_identifier::text, d.oid::bigint
        FROM pg_catalog.pg_control_system(), pg_catalog.pg_database d
        WHERE d.datname = current_database()
    """).fetchone()
    lineage = UUID(os.environ.get("TUNER_LINEAGE_" + profile.upper(), str(UUID(int=0))))
    return profile, cluster, oid, lineage


def project(rows, keys):
    return [{key: row[key] for key in keys.split()} for row in rows]


def snapshot(report):
    # Only persisted fields belong here. Never serialize a request or connection.
    summary = {k: report[k] for k in ("server_version", "statistics", "warnings",
                                     "coverage", "selection")}
    summary.update(tables=len(report["tables"]), suggestions=len(report["suggestions"]))
    details = dict(
        tables=project(report["tables"], "schema table columns types primary_key indexes estimated_rows"),
        relationships=project(report["relationships"], "source target columns references validated"),
        workload=project(report["workload"], "queryid fingerprint calls total_ms status"),
        suggestions=project(report["suggestions"], "schema table columns foreign_key observed_ms"))
    return summary, details


def repository():
    dsn = os.environ.get("TUNER_METADATA_DSN")
    if not dsn:
        raise HistoryUnavailable
    return DatabaseSettings(dsn)


def capture(pool, target, profile, run_id=None, full=False):
    # A failed capture or collector restart breaks the observation chain.
    # Store only an opaque generation in the persisted counters.
    chain = vars(pool).setdefault("_capture_chain",{})
    generation = chain.setdefault(profile,str(uuid4()))
    marker = os.getenv("TUNER48_MARKER_"+profile.upper())
    token = uuid4()
    try:
        if marker:
            with DatabaseSettings(marker).connect() as db:
                db.execute("SELECT tuner46.mark48(%s,NULL,NULL,NULL)",(token,))
        saved = _capture(pool,target,profile,run_id,full,generation)
        if marker and saved["created"]:
            span = delta(pool,target,profile)
            previous = span["previous_run"] if (span["status"]=="complete" and
                        span["current_run"]==saved["run_id"]) else None
            with pool.session(target) as db:
                key = identity(db,profile)
            with DatabaseSettings(marker).connect() as db:
                db.execute("SELECT tuner46.mark48(%s,%s,%s,%s)",
                    (token,saved["run_id"],previous,digest([*key[:3],str(key[3])])))
        return saved
    except Exception:
        chain[profile] = str(uuid4())
        raise


def _capture(pool,target,profile,run_id,full,generation):
    store = repository()
    run_id = run_id or uuid4()
    deadline = monotonic()+SCAN_SECONDS
    with pool.session(target) as db:
        key = identity(db, profile)
        counters = {}
        sample_data = read_target(db, counters, full=full,deadline=deadline)
        timestamp = db.execute("SELECT clock_timestamp()").fetchone()[0]
    report = render_report(*sample_data, search_path=target.search_path, link_queries=True,deadline=deadline)
    summary, details = snapshot(report)
    details["counters"] = dict(counters,continuity=generation)
    details["shadow"] = source(report, digest([*key[:3],str(key[3])]),digest(key[1:3]))
    with store.connect() as meta, meta.transaction():
        meta.execute("SET LOCAL statement_timeout = '5s'")
        meta.execute("""
            INSERT INTO tuner_meta.instances(profile,cluster_id,database_oid,lineage)
            VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING
        """, key)
        instance = meta.execute("""
            SELECT id FROM tuner_meta.instances
            WHERE (profile,cluster_id,database_oid,lineage)=(%s,%s,%s,%s)
        """, key).fetchone()[0]
        inserted = meta.execute("""
            INSERT INTO tuner_meta.runs(instance_id,run_id,captured_at,summary,snapshot)
            VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING
        """, (instance, run_id, timestamp, Jsonb(summary), Jsonb(details))).rowcount
        saved, original = meta.execute("""
            SELECT captured_at,summary FROM tuner_meta.runs WHERE instance_id=%s AND run_id=%s
        """, (instance, run_id)).fetchone()
    return dict(instance_id=str(instance), run_id=str(run_id), captured_at=saved.isoformat(),
                created=bool(inserted), summary=original)


def history(pool, target, profile, limit=20):
    if not 1 <= limit <= 100:
        raise ValueError("Invalid history limit")
    store = repository()
    with pool.session(target) as db:
        key = identity(db, profile)
    with store.connect() as meta, meta.transaction():
        meta.execute("SET TRANSACTION READ ONLY")
        meta.execute("SET LOCAL statement_timeout = '5s'")
        rows = meta.execute("""
            SELECT i.id,r.run_id,r.captured_at,r.summary
            FROM tuner_meta.instances i JOIN tuner_meta.runs r ON i.id=r.instance_id
            WHERE (i.profile,i.cluster_id,i.database_oid,i.lineage)=(%s,%s,%s,%s)
            ORDER BY r.captured_at DESC,r.run_id DESC LIMIT %s
        """, (*key, limit)).fetchall()
    return [dict(instance_id=str(i), run_id=str(r), captured_at=t.isoformat(), summary=s)
            for i, r, t, s in rows]


def delta(pool, target, profile, *, evidence=False):
    """Read only the two most recent saved samples. Never trigger another capture."""
    store = repository()
    with pool.session(target) as db:
        key = identity(db, profile)
    with store.connect() as meta, meta.transaction():
        meta.execute("SET TRANSACTION READ ONLY")
        meta.execute("SET LOCAL statement_timeout = '5s'")
        rows = meta.execute("""
            SELECT r.run_id, r.captured_at, r.snapshot->'counters',
                   CASE WHEN %s THEN r.snapshot->'shadow' END
            FROM tuner_meta.instances i JOIN tuner_meta.runs r ON i.id=r.instance_id
            WHERE (i.profile,i.cluster_id,i.database_oid,i.lineage)=(%s,%s,%s,%s)
            ORDER BY r.captured_at DESC,r.run_id DESC LIMIT 2
        """, (evidence,*key)).fetchall()
    if len(rows) < 2:
        return dict(status="baseline" if rows else "no_history", observed=None,
                    queries=[], interval_seconds=None)
    current, previous = rows
    seconds = (current[1] - previous[1]).total_seconds()
    result = compare(previous[2], current[2], seconds)
    active = getattr(pool,"_capture_chain",{}).get(profile)
    if previous[2] and current[2] and (
            previous[2].get("continuity")!=current[2].get("continuity")
            or active and current[2].get("continuity")!=active
            or seconds>900):
        result = dict(status="observation_gap",observed=None,queries=[])
    result.update(previous_run=str(previous[0]), current_run=str(current[0]),
                  start=previous[1].isoformat(), end=current[1].isoformat(),
                  interval_seconds=seconds)
    if evidence:
        result['records'] = records(result,previous[3],current[3])
    return result
