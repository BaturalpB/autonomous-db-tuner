from collections import defaultdict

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
