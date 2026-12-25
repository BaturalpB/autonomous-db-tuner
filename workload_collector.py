"""Bounded, read-only PostgreSQL workload sampling."""
from datetime import datetime, timezone

from cardinality_analyzer import read_session
from history import load_snapshot, workload_history

STATS = """
SELECT dbid, userid, queryid, toplevel, left(query, 512),
       calls, total_exec_time, rows, mean_exec_time
FROM public.pg_stat_statements
WHERE dbid = (SELECT oid FROM pg_database WHERE datname = current_database())
  AND queryid IS NOT NULL AND calls > 0 AND query IS NOT NULL
ORDER BY total_exec_time DESC, userid, queryid, toplevel
LIMIT 5000
"""


def snapshot():
    return load_snapshot().get("report", {"captured_at": None, "queries": []})


def collect(db):
    with workload_history() as state, read_session(db):
        source = list(db.execute("""
            SELECT current_database(), current_user, inet_server_addr()::text,
                   inet_server_port(), extract(epoch FROM stats_reset)::text
            FROM public.pg_stat_statements_info
        """).fetchone())
        baseline = state.get("source") != source
        previous = {} if baseline else state["counters"]
        counters, queries = {}, []
        for database, user, qid, top, query, calls, total, rows, mean in db.execute(STATS):
            key = f"{database}:{user}:{qid}:{top}"
            counters[key] = [calls, total, rows]
            old = previous.get(key, (0, 0, 0))
            if baseline or any(a < b for a, b in zip(counters[key], old)):
                continue
            delta = calls - old[0]
            if delta:
                queries.append(dict(queryid=str(qid), userid=user, toplevel=top, query=query,
                                    calls_delta=delta, total_exec_time_delta=total-old[1],
                                    rows_delta=rows-old[2], mean_exec_time=mean,
                                    weighted_cost_ms=delta * mean))
        queries.sort(key=lambda item: item["weighted_cost_ms"], reverse=True)
        report = dict(captured_at=datetime.now(timezone.utc).isoformat(), baseline=baseline,
                      sampled=len(counters), queries=queries[:100])
        state.update(source=source, counters=counters, report=report)
    return report
