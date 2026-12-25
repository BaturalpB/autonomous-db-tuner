from collections import defaultdict
from dataclasses import dataclass

from psycopg import sql

import sqlglot
from sqlglot import exp


class LowerKey(str):
    def __new__(cls, column):
        key = super().__new__(cls, f"LOWER({column})")
        key.column = column
        return key


def candidates(query):
    tree = sqlglot.parse_one(query, read="postgres")
    tables = {t.alias_or_name: t.name for t in tree.find_all(exp.Table)}
    groups = defaultdict(lambda: [[], [], []])

    def add(col, kind):
        lower = kind == 0 and isinstance(col, exp.Lower)
        if lower:
            col = col.this
        if not isinstance(col, exp.Column):
            return
        alias = col.table or (next(iter(tables)) if len(tables) == 1 else None)
        if alias in tables:
            groups[alias][kind].append(LowerKey(col.name) if lower else col.name)

    where = tree.args.get("where")
    if where:
        for predicate in where.walk():
            if isinstance(predicate, (exp.EQ, exp.GT, exp.GTE, exp.LT, exp.LTE, exp.Between)):
                if isinstance(predicate.expression, exp.Column) and isinstance(predicate.this, exp.Column):
                    continue
                kind = 0 if isinstance(predicate, exp.EQ) else 1
                add(predicate.this, kind)
                add(predicate.expression, kind)
    order = tree.args.get("order")
    if order:
        for term in order.expressions:
            add(term.this, 2)
    for alias, (equal, ranges, ordering) in groups.items():
        # A B-tree can scan backwards for DESC.
        columns = tuple(dict.fromkeys(equal + ranges + ordering))
        if len(columns) >= 2 or any(isinstance(c, LowerKey) for c in columns):
            yield tables[alias], columns


def single_table(tree):
    tables = list(tree.find_all(exp.Table))
    if (len(tables) == 1 and len(list(tree.find_all(exp.Select))) == 1
            and not tree.args.get("joins") and not tree.args.get("with_")
            and isinstance(tables[0].this, exp.Identifier)):
        return tables[0]


@dataclass(frozen=True)
class IndexSpec:
    table: str
    kind: str
    suffix: str

    def ddl(self, name=None, *, temporary=False):
        target = ("pg_temp", "tuner_copy") if temporary else ("tuner_v03", self.table)
        prefix = sql.SQL("CREATE INDEX")
        if name:
            prefix += sql.SQL(" ") + sql.Identifier(name)
        return (prefix + sql.SQL(" ON ") + sql.Identifier(*target)).as_string() + " " + self.suffix


def advanced_indexes(tree, *, structured=False):
    table = single_table(tree)
    where = tree.args.get("where")
    if table is None or not where:
        return []
    target = table.copy()
    target.set("alias", None)
    name = target.sql(dialect="postgres", comments=False)
    suggestions = []

    def column(node):
        if isinstance(node, exp.Column) and not node.is_star:
            return node.this.sql(dialect="postgres", comments=False)

    equal, ranges, filters = [], [], []
    for term in where.this.flatten() if isinstance(where.this, exp.And) else [where.this]:
        col = column(term.this)
        if not col:
            continue
        if isinstance(term, exp.EQ) and not isinstance(term.expression, exp.Column):
            equal.append(col)
            if isinstance(term.expression, (exp.Literal, exp.Boolean)):
                filters.append((col, term.expression.sql(dialect="postgres", comments=False)))
        elif isinstance(term, (exp.GT, exp.GTE, exp.LT, exp.LTE, exp.Between)):
            ranges.append(col)
    order = tree.args.get("order")
    ordered = [column(t.this) for t in order.expressions] if order else []
    keys = list(dict.fromkeys(k for k in equal + ranges + ordered if k))
    projected = [column(t.unalias()) for t in tree.expressions]

    def suggest(kind, suffix, reason):
        if structured:
            suggestions.append(IndexSpec(table.name, kind, suffix))
            return
        suggestions.append(dict(type=kind, sql=f"CREATE INDEX ON {name} {suffix};", reason=reason))

    for col, value in filters:
        remaining = [k for k in keys if k != col] or [col]
        suggest("partial", f"({', '.join(remaining)}) WHERE {col} = {value}",
                "If this fixed filter matches few rows, a partial index stores only that subset.")
    extra = list(dict.fromkeys(c for c in projected if c not in keys))
    if keys and all(projected) and 0 < len(extra) <= 4 and all(
            column(c) in keys for c in where.find_all(exp.Column)):
        suggest("covering", f"({', '.join(keys)}) INCLUDE ({', '.join(extra)})",
                "Includes projected columns for an Index Only Scan when heap pages are all-visible.")
    for col in dict.fromkeys(ranges):
        if col.strip('"').lower().endswith(("_at", "date", "time", "timestamp", "_id", "sequence", "id")):
            suggest("brin", f"USING BRIN ({col})",
                    "On large tables physically ordered by this column, BRIN skips unrelated page ranges with little storage.")
    return suggestions
