"""Application operations with no CLI or HTTP imports."""
from diagnostics import BusyError
from domain import CycleOptions
import orchestrator
from analyzer import candidates
from bandit_agent import BanditAgent, Context, Recommendation
from cardinality_analyzer import read_session
from history import history
from rewrite_advisor import parse_query
from simulator import explain
from workloads.basic import WORKLOAD
from workloads.catalog import QUERIES


def acquire_exclusive(db):
    # The caller owns a dedicated session and closes it at request completion.
    if not db.execute("SELECT pg_try_advisory_lock(603006)").fetchone()[0]:
        raise BusyError("Benchmark already running")


def run_cycle(db, verify, budget_bytes):
    options = CycleOptions(verify=verify, budget_bytes=budget_bytes)
    return orchestrator.run_cycle(db, options.verify, options.budget_bytes)


def recommendations(settings, *, query=None, strategy="ucb1", warm_start=False, agent=None):
    agent = BanditAgent() if agent is None else agent
    queries = {"custom": query} if query is not None else QUERIES
    result = {}
    with settings.connect() as db, read_session(db):
        plans = {**QUERIES, **queries} if warm_start else queries
        costs = {}
        for key, query in plans.items():
            if key == "custom":
                query = parse_query(query).sql(dialect="postgres")
            costs[key] = explain(db, query)["Total Cost"]
        contexts = {key: Context.from_query(q, costs[key]) for key, q in queries.items()}
        if warm_start:
            source = db.execute("""
                SELECT current_database(), oid, inet_server_addr()::text, inet_server_port()
                FROM pg_database WHERE datname = current_database()
            """).fetchone()
            result["imported"] = agent.warm_start(history(db), db_id=str(source), costs=costs)
    result["recommendations"] = {
        key: agent.recommend(Recommendation(context=ctx, strategy=strategy))
        for key, ctx in contexts.items()
    }
    return result


def example_plans(db):
    query = WORKLOAD["Q1"]
    with read_session(db):
        after = explain(db, query)
        db.execute("SET LOCAL enable_indexscan = off")
        db.execute("SET LOCAL enable_indexonlyscan = off")
        db.execute("SET LOCAL enable_bitmapscan = off")
        before = explain(db, query)
    return dict(before=before, after=after, candidates=list(candidates(query)))
