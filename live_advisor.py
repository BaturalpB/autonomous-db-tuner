"""Offline analysis only. No statement collected from a target is executed."""
from hashlib import sha256
from collections import defaultdict
import re

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError


def name(identifier):
    return identifier.name if identifier.args.get("quoted") else identifier.name.lower()


def parse_select(text):
    if not re.match(r"(?i)^\s*select\b", text) or ";" in text:
        return None
    query = sqlglot.parse_one(text, read="postgres")
    if not isinstance(query, exp.Select) or query.args.get("into"):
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


def predicates(query, tables):
    if len(list(query.find_all(exp.Select))) != 1 or query.find(exp.Subquery):
        return set()
    aliases = {}
    for ref in query.find_all(exp.Table):
        if ref.catalog or not ref.db or not isinstance(ref.this, exp.Identifier):
            return set()
        key = (name(ref.args["db"]), name(ref.this))
        alias = name(ref.args["alias"].this) if ref.alias else key[1]
        if key not in tables or alias in aliases:
            return set()
        aliases[alias] = key
    result = set()
    clauses = [j.args.get("on") for j in query.find_all(exp.Join)]
    if query.args.get("where"):
        clauses.append(query.args["where"].this)
    for clause in filter(None, clauses):
        for eq in clause.find_all(exp.EQ):
            if eq.find_ancestor(exp.Or, exp.Not):
                continue
            for col, other in ((eq.left, eq.right), (eq.right, eq.left)):
                if not isinstance(col, exp.Column) or not isinstance(
                        other, (exp.Column, exp.Literal, exp.Parameter, exp.Placeholder)):
                    continue
                if col.table:
                    key = aliases.get(name(col.args["table"]))
                elif len(aliases) == 1:
                    key = next(iter(aliases.values()))
                else:
                    continue
                column = name(col.this)
                if key and column in tables[key]["columns"]:
                    result.add((*key, column))
    return result


def advise(tables, edges, rows):
    candidates = {}
    workload = defaultdict(lambda: dict(calls=0, total_ms=0.0))
    skipped = 0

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
        try:
            query = parse_select(text)
            if query is None:
                skipped += 1
                continue
            digest = fingerprint(query)
            matches = predicates(query, tables)
        except (SqlglotError, RecursionError, ValueError, TypeError, AttributeError, IndexError):
            skipped += 1
            continue
        entry = workload[str(queryid), digest]
        entry["calls"] += calls
        entry["total_ms"] += ms
        for schema, table, col in matches:
            item = candidate((schema, table), [col])
            if item:
                item["observed_ms"] += ms
    queries = [dict(queryid=qid, fingerprint=fp, **stats)
               for (qid, fp), stats in workload.items()]
    return dict(workload=sorted(queries, key=lambda x: -x["total_ms"]), skipped=skipped,
                suggestions=sorted(candidates.values(), key=lambda x: (
                    -x["observed_ms"], x["schema"], x["table"], x["columns"])))
