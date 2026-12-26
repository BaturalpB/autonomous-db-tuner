"""Correlate historical measurements with separately timestamped current observations."""
from datetime import datetime, timezone

import psycopg
from sqlglot.errors import SqlglotError

from anomaly import detect_ml_anomalies
from cardinality_analyzer import analyze_plan, read_session
from complex_workload import WORKLOAD as COMPLEX
from feedback_analyzer import is_index_measurement
from history import recent_history
from rewrite_advisor import advise
from schema_seed import WORKLOAD

QUERIES = {**WORKLOAD, **COMPLEX}


def now():
    return datetime.now(timezone.utc).isoformat()


def observe(db, label):
    # Only replay bundled templates. History text is never sent to PostgreSQL.
    query = QUERIES.get(label)
    result = dict(at=now(), rewrite={}, cardinality=[], status="ok")
    try:
        result["rewrite"] = advise(query or label)["issues"]
    except (ValueError, SqlglotError, RecursionError):
        result["status"] = "unknown_template"
        return result
    if not query:
        result["status"] = "static_only"
        return result
    try:
        with read_session(db):
            db.execute("SET LOCAL statement_timeout = '1200ms'")
            plan = db.execute("EXPLAIN (ANALYZE, TIMING OFF, FORMAT JSON) " + query).fetchone()[0][0]
            result["planner_cost"] = plan["Plan"]["Total Cost"]
            result["cardinality"] = [n for n in analyze_plan(plan["Plan"]) if n["advice"]]
    except psycopg.Error as exc:
        result.update(status="unavailable", sqlstate=exc.sqlstate)
    return result


def root_cause(db, rows=None):
    if rows is None:
        with read_session(db):
            rows = recent_history(db)
    alerts = detect_ml_anomalies(rows, grouped=True)
    observations = {label: observe(db, label) for label in dict.fromkeys(r[2] for r in rows)}
    timeline = []
    incidents = []
    previous = {}
    for ident, date, label, index, _, _, _, before, after, gain in sorted(rows, key=lambda r: (r[1], r[0])):
        event = dict(id=ident, at=date.isoformat(), query=label, index=index,
                     before_ms=before, after_ms=after, gain_pct=gain, alerts=alerts.get(ident, []))
        timeline.append(event)
        key = label, index
        if event["alerts"]:
            evidence = observations[label]
            causes = []
            if after > before * 1.1 and is_index_measurement(index):
                causes.append("Test edilen indeksle daha yavaş bir plan seçilmiş olabilir.")
            if evidence["cardinality"]:
                causes.append("Güncel satır tahmini sapması plan seçimini etkilemiş olabilir.")
            if evidence["rewrite"]:
                causes.append("Sorgu kalıpları ek tarama maliyeti yaratmış olabilir.")
            incidents.append(dict(type="INCIDENT", at=event["at"], query=label,
                                  alerts=event["alerts"], measurement_id=ident, previous_id=previous.get(key),
                                  conclusion="Olası nedenler" if causes else "Yetersiz kanıt",
                                  possible_causes=causes))
        previous[key] = ident
    return dict(generated_at=now(), timeline=timeline, incidents=incidents,
                observations=observations,
                note="Güncel planlar geçmiş olayların kesin nedenini göstermez.")
