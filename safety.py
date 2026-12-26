"""Run each generated statement separately in autocommit mode."""
from decimal import Decimal
import re
from uuid import uuid4

import sqlglot
from sqlglot import exp

from psycopg import sql


def drop_sql(schema, name):
    return sql.SQL("DROP INDEX CONCURRENTLY IF EXISTS {};").format(
        sql.Identifier(schema, name)).as_string()


class LowerKey(str):
    def __new__(cls, column):
        key = super().__new__(cls, f"LOWER({column})")
        key.column = column
        return key


def index_keys(columns):
    def key(col):
        if isinstance(col, LowerKey):
            return sql.SQL("LOWER({})").format(sql.Identifier(col.column))
        lower = re.fullmatch(r"LOWER\(([a-z_][a-z_0-9]*)\)", col, re.I)
        if lower:
            return sql.SQL("LOWER({})").format(sql.Identifier(lower[1]))
        return sql.Identifier(col)
    return sql.SQL(", ").join(key(col) for col in columns)


def predicate(where):
    # Accept a structured equality or a single parsed column/literal comparison.
    if isinstance(where, tuple):
        column, value = where
        return sql.SQL("{} = {}").format(sql.Identifier(column), sql.Literal(value))
    expressions = sqlglot.parse(where, read="postgres")
    operators = {exp.EQ: "=", exp.NEQ: "<>", exp.GT: ">", exp.GTE: ">=", exp.LT: "<", exp.LTE: "<="}
    term = expressions[0]
    if (len(expressions) != 1 or type(term) not in operators
            or not isinstance(term.this, exp.Column) or term.this.table
            or not isinstance(term.expression, (exp.Literal, exp.Boolean))):
        raise ValueError("Expected one column compared to a literal")
    value = term.expression
    literal = Decimal(value.this) if value.is_number else value.this
    return sql.SQL("{} {} {}").format(sql.Identifier(term.this.name),
                                      sql.SQL(operators[type(term)]), sql.Literal(literal))


def index_ddl(table, columns, schema="tuner_v03", *, where=None, include=(),
              method="btree", concurrent=True, name=None):
    """Concurrent deployment by default. HypoPG and rollback trials use plain CREATE."""
    if not columns or isinstance(columns, str) or isinstance(include, str):
        raise ValueError("Provide index columns as sequences")
    method = method.lower()
    if method not in ("btree", "brin") or (method == "brin" and include):
        raise ValueError("Unsupported index method or INCLUDE combination")
    create = sql.SQL("CREATE INDEX")
    if concurrent:
        name = name or "tuner_" + uuid4().hex
        create += sql.SQL(" CONCURRENTLY")
    if name:
        create += sql.SQL(" ") + sql.Identifier(name)
    create += sql.SQL(" ON ") + sql.Identifier(schema, table)
    if method == "brin":
        create += sql.SQL(" USING BRIN")
    create += sql.SQL(" ({})").format(index_keys(columns))
    if include:
        create += sql.SQL(" INCLUDE ({})").format(sql.SQL(", ").join(map(sql.Identifier, include)))
    if where is not None:
        create += sql.SQL(" WHERE ") + predicate(where)
    return dict(create_sql=create.as_string() + ";",
                rollback_sql=drop_sql(schema, name) if concurrent else None)
