import re

import sqlglot
from sqlglot import exp

from analyzer import LowerKey, candidates, advanced_indexes, single_table
from cardinality_analyzer import analyze_plan, read_session
from simulator import index_target, runtime

ALLOWED = set("""
select from table identifier column tablealias alias star where and or not paren
eq neq lt lte gt gte between like ilike in subquery exists is null boolean
literal extract var lower upper order ordered limit offset join currentdate sub
count group having distinct
""".split())


def parse_query(query):
    trees = sqlglot.parse(query, read="postgres")
    if len(trees) != 1 or not isinstance(trees[0], exp.Select):
        raise ValueError("Expected one SELECT")
    tree = trees[0]
    if any(isinstance(n, (exp.DML, exp.DDL, exp.Into, exp.Lock)) for n in tree.walk()):
        raise ValueError("Only read-only SELECT queries are supported")
    return tree


def measurable(tree):
    for node in tree.walk():
        if node.key not in ALLOWED:
            return False
        if isinstance(node, exp.Table) and (
            node.catalog or node.db not in ("", "tuner_v03") or
            node.name not in {"orders", "customers", "products", "order_items"}
        ):
            return False
        if isinstance(node, exp.Var) and node.name.upper() != "YEAR":
            return False
        if isinstance(node, exp.Identifier) and not re.fullmatch("[a-z_][a-z0-9_]*", node.name):
            return False
        if isinstance(node, exp.Literal) and not node.is_string and not re.fullmatch(
                r"[0-9]+(?:\.[0-9]+)?", node.this):
            return False
    return True


def projected_key(db, table, projections):
    # Offline advice is limited to keys declared in schema_seed.
    if db is None:
        if table.db not in ("", "tuner_v03") or table.name not in {
                "customers", "orders", "products", "order_items"}:
            return False
        keys = [["id"]]
        if table.name == "customers":
            keys.append(["email"])
    else:
        with read_session(db):
            rows = db.execute("""
                SELECT array_agg(a.attname::text)
                FROM pg_constraint c
                JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = ANY(c.conkey)
                WHERE c.conrelid = to_regclass(format('%%I.%%I', %s::text, %s::text))
                  AND c.contype IN ('p','u') AND NOT c.condeferrable
                GROUP BY c.oid HAVING bool_and(a.attnotnull)
            """, (table.db or "tuner_v03", table.name)).fetchall()
            keys = [row[0] for row in rows]
    columns = {c.name for c in projections}
    return any("*" in columns or set(key) <= columns for key in keys)


def equivalent_results(db, original, alternative):
    # One MVCC snapshot. EXCEPT ALL retains duplicate multiplicities and handles NULL.
    return db.execute(f"""
        WITH lhs AS ({original}), rhs AS ({alternative})
        SELECT NOT EXISTS (
            (SELECT * FROM lhs EXCEPT ALL SELECT * FROM rhs)
            UNION ALL
            (SELECT * FROM rhs EXCEPT ALL SELECT * FROM lhs)
        )
    """).fetchone()[0] is True


def inspect_query(tree, db=None):
    issues = {}
    table = single_table(tree)
    distinct = tree.args.get("distinct")
    projections = [item.unalias() for item in tree.expressions]
    if (table is not None and not table.catalog and distinct and not distinct.args.get("on")
            and not tree.args.get("group") and not table.args.get("only")
            and all(isinstance(c, (exp.Column, exp.Star)) for c in projections)
            and projected_key(db, table, projections)):
        issues["redundant_distinct"] = "Projection contains a non-null unique key."
    rewritten = tree.copy()
    for node in list(rewritten.walk()):
        if isinstance(node, exp.Select) and any(c.is_star for c in node.expressions):
            issues["select_star"] = "List only the required columns."
        if isinstance(node, (exp.Like, exp.ILike)) and isinstance(node.expression, exp.Literal):
            if node.expression.this.startswith(("%", "_")):
                issues["leading_wildcard"] = "Consider pg_trgm with a GIN index (gin_trgm_ops)."
        if isinstance(node, exp.Offset) and isinstance(node.expression, exp.Literal):
            if node.expression.is_int and int(node.expression.this) >= 1000:
                issues["high_offset"] = "Use keyset pagination with a unique cursor, e.g. WHERE id > :last_id ORDER BY id."
        if isinstance(node, exp.Not) and isinstance(node.this, exp.In) and node.this.args.get("query"):
            issues["not_in"] = "Consider correlated NOT EXISTS (SELECT 1 FROM ... WHERE inner_key = outer_key). Check NULL semantics on both sides."
        if node.find_ancestor(exp.Where, exp.Having, exp.Join) and node.find(exp.Column):
            if isinstance(node, (exp.Lower, exp.Upper, exp.Coalesce)):
                expr = node.sql(dialect="postgres", comments=False)
                issues["non_sargable_" + node.key] = (
                    f"Consider an expression index matching {expr} if immutable. "
                    "Preserve NULL and collation semantics.")
            if isinstance(node, (exp.Date, exp.TimestampTrunc, exp.DateTrunc, exp.Extract)) or (
                    isinstance(node, exp.Cast) and node.is_type("date")):
                expr = node.sql(dialect="postgres", comments=False)
                issues["non_sargable_date"] = (
                    f"For {expr}, use half-open bounds on the original column for a single "
                    "calendar period, respecting time zones, or an immutable expression index.")
        if isinstance(node, exp.EQ):
            left, right = node.this, node.expression
            if isinstance(right, exp.Extract):
                left, right = right, left
            if (isinstance(left, exp.Extract) and left.this.name.upper() == "YEAR"
                    and isinstance(left.expression, exp.Column)
                    and isinstance(right, exp.Literal) and right.is_int
                    and 1 <= int(right.this) <= 9998):
                year = int(right.this)
                col = left.expression
                bounds = [exp.cast(exp.Literal.string(f"{y:04d}-01-01"), "date")
                          for y in (year, year+1)]
                node.replace(exp.Paren(this=exp.and_(
                    exp.GTE(this=col.copy(), expression=bounds[0]),
                    exp.LT(this=col.copy(), expression=bounds[1]))))
                issues["extract_year"] = "Use a half-open range for date/timestamp columns."
    return issues, rewritten.sql(dialect="postgres", comments=False) if "extract_year" in issues else None


def advise(query, db=None, *, rewrite=True, cardinality=False):
    tree = parse_query(query)
    original = tree.sql(dialect="postgres", comments=False)
    result = {"query": query}
    alternative = None
    if rewrite:
        issues, alternative = inspect_query(tree, db)
        indexes = []
        if measurable(tree) and len(list(tree.find_all(exp.Select))) == 1:
            for table, keys in candidates(original):
                if any(isinstance(k, LowerKey) for k in keys):
                    indexes.append("CREATE INDEX ON " + index_target(table, keys).as_string() + ";")
        result.update(index_recommendations=advanced_indexes(tree), issues=issues, rewritten_sql=alternative, expression_indexes=indexes,
                      timing=None)
    if db is not None and (alternative or cardinality):
        if not measurable(tree):
            result["skipped"] = "Execution limited to supported SELECTs on tuner_v03 demo tables."
            return result
        with read_session(db):
            if cardinality:
                plan = db.execute("EXPLAIN (ANALYZE, TIMING OFF, FORMAT JSON) " + original).fetchone()[0][0]
                result["cardinality"] = analyze_plan(plan["Plan"])
            if alternative:
                result["equivalent"] = equivalent_results(db, original, alternative)
                if not result["equivalent"]:
                    result.update(rewritten_sql=None, skipped="Rewrite results differ.")
                    return result
                before = runtime(db, original, samples=3)
                after = runtime(db, alternative, samples=3)
                result["timing"] = dict(original_ms=before, rewritten_ms=after,
                                        gain_ms=round(before-after, 6))
    return result
