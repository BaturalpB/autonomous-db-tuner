"""Offline analysis only. No statement collected from a target is executed."""
from hashlib import sha256
from collections import Counter, defaultdict
import re
from time import monotonic

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError


from query_scope import analyze, name
from analysis_cache import context, lookup, clear_analysis_cache, flat_projection
from review_keys import inspect_predicate


MAX_CANDIDATES = 64


def parse_select(text):
    if not re.match(r"(?i)^\s*(select|with)\b", text):
        return None
    statements = sqlglot.parse(text, read="postgres")
    if len(statements) != 1:
        return None
    query = statements[0]
    if not isinstance(query, exp.Select) or any(
            isinstance(n, (exp.DML, exp.DDL, exp.Into, exp.Lock)) for n in query.walk()):
        return None
    return query


def fingerprint(query):
    def normalize(node):
        if isinstance(node, (exp.Literal, exp.Parameter, exp.Boolean, exp.Placeholder)):
            return exp.Placeholder()
        if isinstance(node, exp.Identifier):
            return exp.to_identifier(name(node), quoted=True)
        return node
    sql = query.transform(normalize).sql(dialect="postgres", comments=False)
    return sha256(sql.encode()).hexdigest()


def analyze_text(text,tables,path):
    flat = flat_projection(text,tables)
    if flat:
        return flat
    query = parse_select(text)
    if query is None:
        return None
    matches, reason = analyze(query,tables,path)
    hints = inspect_predicate(query,tables,path) if not matches and reason=="unsupported" else ()
    return fingerprint(query), tuple(sorted(matches)), reason, hints


def advise(tables, edges, rows, *, search_path=(), link_queries=False, deadline=None):
    scope = context(tables,search_path)
    reviews = {}
    candidates = {}
    workload = defaultdict(lambda: dict(calls=0, total_ms=0.0))
    reasons = Counter()
    total_ms = resolved_ms = 0.0

    def candidate(key, cols):
        if any(idx[:len(cols)] == cols for idx in tables[key]["indexes"]):
            return None
        return candidates.setdefault((*key, *cols), dict(schema=key[0], table=key[1],
                                     columns=cols, foreign_key=False, observed_ms=0.0))

    for edge in edges:
        item = candidate(tuple(edge["source"]), edge["columns"])
        if item:
            item["foreign_key"] = True
    for queryid, text, calls, ms in rows:
        if deadline is not None and monotonic()>=deadline:
            break
        total_ms += ms
        try:
            result = lookup(scope,text,lambda: analyze_text(text,tables,search_path))
            if result is None:
                reasons["rejected"] += 1
                continue
            digest, matches, reason, hints = result
            for kind,schema,table,fields in hints:
                hint = reviews.setdefault((kind,schema,table,fields),dict(
                    kind=kind,schema=schema,table=table,fields=list(fields),
                    review_only=True,observed_ms=0.))
                hint["observed_ms"] += ms
        except (SqlglotError, RecursionError, ValueError, TypeError, AttributeError, IndexError):
            reasons["parse_error"] += 1
            continue
        entry = workload[str(queryid), digest]
        entry["calls"] += calls
        entry["total_ms"] += ms
        suggested = False
        for schema, table, cols in matches:
            item = candidate((schema, table), list(cols))
            if item:
                if link_queries:
                    item.setdefault("queryids",[]).append(str(queryid))
                suggested = True
                item["observed_ms"] += ms
        if not reason:
            resolved_ms += ms
            reason = "suggested" if suggested else "indexed"
        reasons[reason] += 1
        entry["status"] = reason if entry.get("status", reason) == reason else "mixed"
    sampled = sum(reasons.values())
    resolved = reasons["indexed"] + reasons["suggested"]
    skipped = reasons["rejected"] + reasons["parse_error"]
    coverage = dict(sampled=sampled, resolved=resolved, reasons=dict(reasons),
                    sampled_ms=total_ms, resolved_ms=resolved_ms,
                    query_pct=100 * resolved / sampled if sampled else None,
                    workload_pct=100 * resolved_ms / total_ms if total_ms else None)
    queries = [dict(queryid=qid, fingerprint=fp, **stats)
               for (qid, fp), stats in workload.items()]
    ranked = sorted(candidates.values(), key=lambda x: (
        -x["observed_ms"], -len(x["columns"]), x["schema"], x["table"], x["columns"]))
    return dict(coverage=coverage, workload=sorted(queries, key=lambda x: -x["total_ms"]),
                skipped=skipped, candidates_total=len(ranked),
                suggestions=ranked[:MAX_CANDIDATES],
                **({"review_candidates": sorted(reviews.values(),
                    key=lambda x: -x["observed_ms"])[:MAX_CANDIDATES]} if reviews else {}))
