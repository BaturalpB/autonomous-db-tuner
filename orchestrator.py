"""One bounded observe, simulate, verify and learn cycle."""
import sqlite3
from uuid import uuid4

import psycopg
from psycopg import sql
from sqlglot import exp
from sqlglot.errors import SqlglotError

import workload_collector
from bandit_agent import BanditAgent, Context, Feedback, Recommendation
from cardinality_analyzer import analyze_plan
from budget_optimizer import plan_budget
from config_tuner import tune_config
from repositories import EventRepository, PolicyRepository, PostgresEvents
from domain import CycleOptions
from diagnostics import failure
from rewrite_advisor import equivalent_results, inspect_query, measurable, parse_query
from workloads.catalog import QUERIES
from workloads.basic import WORKLOAD
from simulator import explain, gain, optimization_session, runtime
from write_overhead import measure


TEMPLATES = {parse_query(q).sql(dialect="postgres", comments=False): label
             for label, q in QUERIES.items()}


def targets(db, skipped=None):
    if skipped is None:
        skipped = []
    try:
        rows = workload_collector.collect(db)["queries"]
    except (psycopg.errors.UndefinedTable, psycopg.errors.ObjectNotInPrerequisiteState,
            psycopg.errors.InsufficientPrivilege):
        rows = []
    selected = {}
    for row in rows:
        if not row.get("toplevel", True) or len(row["query"]) >= 512:
            continue
        try:
            tree = parse_query(row["query"])
            if tree.find(exp.Parameter, exp.Placeholder):
                skipped.append(dict(queryid=row.get("queryid"), query=row["query"],
                                    status="skipped_unparameterized"))
                continue
            query = tree.sql(dialect="postgres", comments=False)
            label = TEMPLATES.get(query, query)
            if query not in TEMPLATES and not (measurable(tree) and tree.find(exp.Table)):
                continue
        except (ValueError, SqlglotError, RecursionError):
            continue
        key = label, query
        selected[key] = selected.get(key, 0) + row["weighted_cost_ms"]
    if not selected:
        return "demo", [(k, q, None) for k, q in WORKLOAD.items()]
    return "pg_stat_statements", [(k, q, selected[k, q])
                                  for k, q in sorted(selected, key=selected.get, reverse=True)[:5]]


def verify_action(db, action, query, rewrite, spec, remaining, *, config_trials=3):
    size, overhead, operations = 0, 0.0, {}
    search = None
    after_query = query
    detail = action
    if action == "add_index":
        operations = measure(db, spec.table, (), spec=spec)["operations"]
        overhead = max(0, max(op["slowdown_pct"] for op in operations.values()) / 100)
    before = runtime(db, query, samples=3)
    if action == "add_index":
        name = "cycle_" + uuid4().hex
        db.execute(spec.ddl(name, trial=True))
        size = db.execute("SELECT pg_relation_size(%s::regclass)",
                          ("tuner_v03." + name,)).fetchone()[0]
        if size > remaining:
            raise ValueError("Actual index exceeds remaining budget")
        detail = spec.ddl(trial=True)
    elif action == "rewrite_query":
        if not rewrite or not equivalent_results(db, query, rewrite):
            raise ValueError("Rewrite results differ")
        after_query = rewrite
        detail = rewrite
    elif action == "tune_config":
        search = tune_config(db, trials=config_trials, queries=[query])
        for key, value in search["best_config"].items():
            db.execute("SELECT set_config(%s, %s, true)", (key, str(value)))
        detail = ", ".join(f"{k}={v}" for k, v in search["best_config"].items())
    elif action == "analyze_stats":
        tables = sorted({t.name for t in parse_query(query).find_all(exp.Table)
                         if t.name in {"orders", "order_items", "customers", "products"}})
        for table in tables:
            db.execute(sql.SQL("ANALYZE {}").format(sql.Identifier("tuner_v03", table)))
        detail = "ANALYZE " + ", ".join(tables)
    after = runtime(db, after_query, samples=3)
    return dict(config_search=search, before_ms=before, after_ms=after,
                latency_improvement=gain(before, after)/100,
                storage_bytes=size, write_overhead=overhead, operations=operations, detail=detail)


def validated_feedback(event):
    if not isinstance(event.get("event_id"), str) or not event["event_id"].strip():
        raise ValueError("Missing policy event ID")
    feedback = Feedback.model_validate({k: event[k] for k in Feedback.model_fields if k in event})
    if feedback.context.source is None:
        raise ValueError("Missing policy source")
    return feedback


def apply_policy(events, agent, ident, event, feedback):
    agent.feedback(feedback, event_id=event["event_id"])
    events.acknowledge(ident, event["event_id"])


class InvalidPolicyEvents(ValueError):
    def __init__(self, ids, count):
        self.count = count
        super().__init__(f"Invalid policy history IDs {ids}, replayed {count}")


def replay_pending(db, agent: PolicyRepository, events=None):
    """A crash between SQLite commit and PostgreSQL ack is safe to retry."""
    count = 0
    invalid = []
    events = PostgresEvents(db) if events is None else events
    for ident, event in events.pending():
        try:
            feedback = validated_feedback(event)
        except ValueError:
            # Preserve malformed payloads for inspection without starving later batches.
            events.quarantine(ident, event)
            invalid.append(ident)
            continue
        apply_policy(events, agent, ident, event, feedback)
        count += 1
    if invalid:
        raise InvalidPolicyEvents(invalid, count)
    return count


FAILURES = (psycopg.Error, ValueError, sqlite3.Error, OSError)


def workload_weight(cost, mean_cost):
    """Smoothly scale interval costs into [0.5, 2), with mean cost worth 1."""
    if cost is None or not mean_cost:
        return 1.0
    return 0.5 + 1.5 * cost / (cost + 2 * mean_cost)


def design_features(spec, size_bytes, budget_bytes):
    if spec is None:
        return {}
    ratio = size_bytes / max(1, budget_bytes)
    return dict(index_type=spec.kind,
                column_count_bucket="1" if spec.column_count == 1 else "2+",
                budget_ratio_bucket="high" if ratio >= .5 else "medium" if ratio >= .1 else "low")


def run_cycle(db, verify=True, budget_bytes=5 * 1024**2, *, agent: PolicyRepository | None = None,
              config_trials=3, events: EventRepository | None = None):
    CycleOptions(verify=verify, budget_bytes=budget_bytes, config_trials=config_trials)
    events = PostgresEvents(db) if events is None else events
    skipped = []
    source, workload = targets(db, skipped)
    agent = BanditAgent() if agent is None else agent
    remaining = budget_bytes
    results = []
    report = dict(source=source, verify=verify, budget_bytes=budget_bytes, skipped=skipped,
                  results=results, replayed_count=0)
    valid = []
    if verify:
        try:
            report["replayed_count"] = replay_pending(db, agent, events)
        except FAILURES as exc:
            report["replay_error"] = failure("policy_replay", exc)
            if isinstance(exc, InvalidPolicyEvents):
                report["replayed_count"] = exc.count

    for label, query, weight in workload:
        result = dict(template=label, weighted_cost_ms=weight, verified=False, policy_updated=False)
        results.append(result)
        try:
            with optimization_session(db):
                db.execute("SET TRANSACTION READ ONLY")
                db.execute("SET LOCAL search_path = pg_catalog, tuner_v03, pg_temp")
                db.execute("SELECT public.hypopg_reset()")
                plan = explain(db, query)
            valid.append((result, query, plan))
        except FAILURES as exc:
            result["error"] = failure("cycle", exc)

    if valid:
        weights = ([r["weighted_cost_ms"] for r, _, _ in valid]
                   if source == "pg_stat_statements" else None)
        mean_cost = sum(weights) / len(weights) if weights else None
        try:
            budget, specs = plan_budget(db, [q for _, q, _ in valid], budget_bytes, weights)
            report["budget"] = budget
        except FAILURES as exc:
            for result, _, _ in valid:
                result["error"] = failure("cycle", exc)
            valid = []

    used = set()
    for pos, (result, query, plan) in enumerate(valid):
        label = result["template"]
        try:
            with optimization_session(db):
                db.execute("SET LOCAL search_path = pg_catalog, tuner_v03, pg_temp")
                db.execute("SET LOCAL statement_timeout = '5s'")
                errors = []
                if not verify:
                    db.execute("SET TRANSACTION READ ONLY")
                if verify:
                    plan = db.execute("EXPLAIN (ANALYZE, TIMING OFF, FORMAT JSON) " + query).fetchone()[0][0]["Plan"]
                    errors = [r for r in analyze_plan(plan) if r["advice"]]
                issues, rewrite = inspect_query(parse_query(query), db)
                eligible = [i for i in budget["selected"] if i["query_gains"][pos] > 0
                            and i["index"] not in used and i["size_bytes"] <= remaining]
                candidate = eligible[0] if eligible else None
                candidate_spec = specs[candidate["index"]] if candidate else None
                design = design_features(candidate_spec, candidate["size_bytes"] if candidate else 0,
                                         budget_bytes)
                result["workload_weight"] = workload_weight(result["weighted_cost_ms"], mean_cost)
                ctx = Context(source=source, template=label, cost=plan["Total Cost"],
                              cardinality_error=bool(errors), rewrite_candidate=bool(rewrite),
                              index_candidate=bool(eligible), **design)
                choice = agent.recommend(Recommendation(context=ctx))
                action = choice["action"]
                item = candidate if action == "add_index" else None
                spec = candidate_spec if item else None
                result.update(choice, cardinality=errors, issues=issues, rewritten_sql=rewrite,
                              candidates=eligible, selected_index=item)
                if not verify:
                    if item:
                        remaining -= item["size_bytes"]
                        used.add(item["index"])
                    continue
                metrics = verify_action(db, action, query, rewrite, spec, remaining, config_trials=config_trials)

            feedback = Feedback(context=ctx, action=action, before_ms=metrics["before_ms"],
                                after_ms=metrics["after_ms"],
                                workload_weight=result["workload_weight"],
                                storage_penalty=metrics["storage_bytes"]/max(1, budget_bytes),
                                write_overhead_penalty=min(1, metrics["write_overhead"]))
            event = dict(**feedback.model_dump(), event_id=uuid4().hex, policy_status="pending",
                         reward=feedback.reward(), storage_bytes=metrics["storage_bytes"],
                         write_overhead=metrics["write_overhead"], budget_bytes=budget_bytes,
                         weighted_cost_ms=result["weighted_cost_ms"], source=source)
            ident = events.append(label, f"cycle:{action} {metrics['detail']}",
                               (item["query_gains"][pos] if item else None, None, None,
                                feedback.before_ms, feedback.after_ms,
                                metrics["latency_improvement"] * 100), event)
            remaining -= metrics["storage_bytes"]
            if item:
                used.add(item["index"])
            result.update(metrics, reward=feedback.reward(), verified=True, history_id=ident,
                          policy_status="pending")
            apply_policy(events, agent, ident, event, feedback)
            result.update(policy_updated=True, policy_status="applied")
        except FAILURES as exc:
            result["error"] = failure("cycle", exc)

    failed = sum("error" in r for r in results)
    verified = sum(r["verified"] for r in results)
    status = ("failed" if failed == len(results) else
              "partial_failure" if failed or "replay_error" in report else "success")
    return dict(**report, status=status, verified_count=verified, failed_count=failed,
                policy_updated=bool(verified and status == "success"),
                used_bytes=budget_bytes-remaining)
