"""Run each generated statement separately in autocommit mode."""
from uuid import uuid4

from psycopg import sql


def drop_sql(schema, name):
    return sql.SQL("DROP INDEX CONCURRENTLY IF EXISTS {};").format(
        sql.Identifier(schema, name)).as_string()


def index_ddl(table, columns, schema="tuner_v03"):
    if not columns or isinstance(columns, str):
        raise ValueError("Provide index columns")
    name = "tuner_" + uuid4().hex
    create = sql.SQL("CREATE INDEX CONCURRENTLY {} ON {} ({});").format(
        sql.Identifier(name), sql.Identifier(schema, table),
        sql.SQL(", ").join(map(sql.Identifier, columns)))
    return {"create_sql": create.as_string(), "rollback_sql": drop_sql(schema, name)}
