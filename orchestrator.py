"""One bounded observe, simulate, verify and learn cycle."""
from uuid import uuid4

import psycopg
from psycopg import sql
from sqlglot import exp
from sqlglot.errors import SqlglotError

import workload_collector
from bandit_agent import BanditAgent, Context, Feedback, Recommendation
from cardinality_analyzer import analyze_plan
from config_tuner import SPACE
from history import ensure_history, record
from rewrite_advisor import equivalent_results, inspect_query, measurable, parse_query
from root_cause import QUERIES
from schema_seed import WORKLOAD
from simulator import gain, optimization_session, runtime, simulate_options
from write_overhead import measure


def shape(tree):
    # pg_stat_statements strips literals. Only bind known shapes to bundled examples.
    return tree.transform(lambda n: exp.Placeholder() if isinstance(
        n, (exp.Literal, exp.Parameter)) else n).sql(dialect="postgres", comments=False)


TEMPLATES = {shape(parse_query(q)): (label, q) for label, q in QUERIES.items()}


def targets(db):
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
            match = TEMPLATES.get(shape(tree))
            if match and tree.find(exp.Parameter):
                label, query = match
            elif measurable(tree) and tree.find(exp.Table):
                query = tree.sql(dialect="postgres", comments=False)
                label = match[0] if match else query
            elif match and tree == parse_query(match[1]):
                label, query = match
            else:
                continue
        except (ValueError, SqlglotError, RecursionError):
            continue
        key = label, query
        selected[key] = selected.get(key, 0) + row["weighted_cost_ms"]
    if not selected:
        return "demo", [(k, q, None) for k, q in WORKLOAD.items()]
    return "pg_stat_statements", [(k, q, selected[k, q])
                                  for k, q in sorted(selected, key=selected.get, reverse=True)[:5]]


def verify_action(db, action, query, rewrite, spec, remaining):
    size, overhead, operations = 0, 0.0, {}
    after_query = query
    detail = action
    if action == "add_index":
        operations = measure(db, spec.table, (), spec=spec)["operations"]
        overhead = max(0, max(op["slowdown_pct"] for op in operations.values()) / 100)
    before = runtime(db, query, samples=3)
    if action == "add_index":
        name = "cycle_" + uuid4().hex
        db.execute(spec.ddl(name))
        size = db.execute("SELECT pg_relation_size(%s::regclass)",
                          ("tuner_v03." + name,)).fetchone()[0]
        if size > remaining:
            raise ValueError("Actual index exceeds remaining budget")
        detail = spec.ddl()
    elif action == "rewrite_query":
        if not rewrite or not equivalent_results(db, query, rewrite):
            raise ValueError("Rewrite results differ")
        after_query = rewrite
        detail = rewrite
    elif action == "tune_config":
        setting = SPACE["work_mem"][-1]
        db.execute("SELECT set_config('work_mem', %s, true)", (setting,))
        detail = "work_mem=" + setting
    elif action == "analyze_stats":
        tables = sorted({t.name for t in parse_query(query).find_all(exp.Table)
                         if t.name in {"orders", "order_items", "customers", "products"}})
        for table in tables:
            db.execute(sql.SQL("ANALYZE {}").format(sql.Identifier("tuner_v03", table)))
        detail = "ANALYZE " + ", ".join(tables)
    after = runtime(db, after_query, samples=3)
    return dict(before_ms=before, after_ms=after, latency_improvement=gain(before, after)/100,
                storage_bytes=size, write_overhead=overhead, operations=operations, detail=detail)


def run_cycle(db, verify=True, budget_bytes=5 * 1024**2):
    if type(budget_bytes) is not int or not 0 <= budget_bytes <= 2**40:
        raise ValueError("Invalid budget_bytes")
    source, workload = targets(db)
    agent = BanditAgent()
    remaining = budget_bytes
    results = []
    for label, query, weight in workload:
        result = dict(template=label, weighted_cost_ms=weight, verified=False)
        results.append(result)
        try:
            with optimization_session(db):
                db.execute("SET LOCAL search_path = pg_catalog, tuner_v03, pg_temp")
                db.execute("SET LOCAL statement_timeout = '5s'")
                db.execute("SELECT public.hypopg_reset()")
                plan = db.execute("EXPLAIN (ANALYZE, TIMING OFF, FORMAT JSON) " + query).fetchone()[0][0]["Plan"]
                errors = [r for r in analyze_plan(plan) if r["advice"]]
                issues, rewrite = inspect_query(parse_query(query))
                options = list(simulate_options(db, [query]))
                best = max(((s, i) for s, i in options if i["size_bytes"] <= remaining
                            and i["cost_drop"] > 0), default=None,
                           key=lambda pair: (pair[1]["cost_drop"], -pair[1]["size_bytes"]))
                ctx = Context(template=label if label in QUERIES else None, cost=plan["Total Cost"],
                              cardinality_error=bool(errors), rewrite_candidate=bool(rewrite),
                              index_candidate=bool(best))
                choice = agent.recommend(Recommendation(context=ctx))
                action = choice["action"]
                result.update(choice, cardinality=errors, issues=issues, rewritten_sql=rewrite,
                              candidates=[i for _, i in options])
                spec, item = best if action == "add_index" else (None, {})
                result["selected_index"] = item or None
                if not verify:
                    remaining -= item.get("size_bytes", 0)
                    continue
                metrics = verify_action(db, action, query, rewrite, spec, remaining)

            feedback = Feedback(context=ctx, action=action, before_ms=metrics["before_ms"],
                                after_ms=metrics["after_ms"],
                                storage_penalty=metrics["storage_bytes"]/max(1, budget_bytes),
                                write_overhead_penalty=min(1, metrics["write_overhead"]))
            with db.transaction():
                ensure_history(db)
                record(db, label, f"cycle:{action} {metrics['detail']}",
                       (item.get("gain_pct", 0), None, None, feedback.before_ms,
                        feedback.after_ms, metrics["latency_improvement"] * 100),
                       cycle={**feedback.model_dump(),
                           "reward": feedback.reward(), "storage_bytes": metrics["storage_bytes"],
                           "write_overhead": metrics["write_overhead"], "budget_bytes": budget_bytes,
                           "weighted_cost_ms": weight, "source": source})
            remaining -= metrics["storage_bytes"]
            result.update(metrics, reward=agent.feedback(feedback), verified=True)
        except (psycopg.Error, ValueError) as exc:
            result["error"] = exc.sqlstate if isinstance(exc, psycopg.Error) else str(exc)
    return dict(source=source, verify=verify, budget_bytes=budget_bytes,
                used_bytes=budget_bytes-remaining, results=results)
