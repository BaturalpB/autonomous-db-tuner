"""Read-only PostgreSQL 16 inventory and workload report."""
from psycopg import sql, errors
from live_advisor import advise

TABLES = """
SELECT c.oid, n.nspname, c.relname, c.reltuples::bigint,
       ARRAY(SELECT a.attname FROM pg_attribute a
             WHERE a.attrelid=c.oid AND a.attnum>0 AND NOT a.attisdropped ORDER BY a.attnum),
       ARRAY(SELECT format_type(a.atttypid,a.atttypmod) FROM pg_attribute a
             WHERE a.attrelid=c.oid AND a.attnum>0 AND NOT a.attisdropped ORDER BY a.attnum),
       has_table_privilege(c.oid,'INSERT,UPDATE,DELETE,TRUNCATE')
FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
WHERE c.relkind IN ('r','p') AND n.nspname !~ '^pg_' AND n.nspname <> 'information_schema'
  AND has_schema_privilege(n.oid,'USAGE')
ORDER BY n.nspname,c.relname LIMIT 501
"""

INDEXES = """
SELECT i.indrelid, i.indisprimary,
       ARRAY(SELECT a.attname FROM unnest(i.indkey) WITH ORDINALITY k(num,pos)
             LEFT JOIN pg_attribute a ON a.attrelid=i.indrelid AND a.attnum=k.num
             WHERE k.pos<=i.indnkeyatts ORDER BY k.pos)
FROM pg_index i JOIN pg_class c ON c.oid=i.indexrelid
JOIN pg_am m ON m.oid=c.relam
WHERE i.indrelid=ANY(%s::oid[]) AND i.indisvalid AND i.indisready
  AND i.indpred IS NULL AND m.amname='btree' ORDER BY i.indexrelid
"""

FOREIGN_KEYS = """
SELECT conrelid, confrelid, convalidated,
       ARRAY(SELECT attname FROM unnest(conkey) WITH ORDINALITY k(num,pos)
             JOIN pg_attribute ON attrelid=conrelid AND attnum=k.num ORDER BY pos),
       ARRAY(SELECT attname FROM unnest(confkey) WITH ORDINALITY k(num,pos)
             JOIN pg_attribute ON attrelid=confrelid AND attnum=k.num ORDER BY pos)
FROM pg_constraint WHERE contype='f' AND conrelid=ANY(%s::oid[]) ORDER BY oid
"""

STATEMENTS = r"""
SELECT queryid,query,calls,total_exec_time FROM {}.pg_stat_statements
WHERE dbid=(SELECT oid FROM pg_database WHERE datname=current_database())
AND toplevel AND calls>0 AND queryid IS NOT NULL AND length(query)<=4096
AND query ~* '^\s*select\M' AND userid<>(SELECT oid FROM pg_roles WHERE rolname=current_user)
ORDER BY total_exec_time DESC,queryid,userid LIMIT 100
"""


def inventory(db):
    names, tables = {}, {}
    for oid, schema, table, estimate, cols, types, writable in db.execute(TABLES):
        names[oid] = key = (schema, table)
        tables[key] = dict(schema=schema, table=table, estimated_rows=estimate,
                           columns=cols, types=types, writable=writable,
                           indexes=[], primary_key=[])
    if len(names) > 500:
        raise ValueError("Inventory exceeds 500 tables")
    for oid, primary, cols in db.execute(INDEXES, (list(names),)):
        table = tables[names[oid]]
        table["indexes"].append(cols)
        if primary:
            table["primary_key"] = cols
    edges = []
    for src, dst, valid, cols, refs in db.execute(FOREIGN_KEYS, (list(names),)):
        if dst in names:
            edges.append(dict(source=list(names[src]), target=list(names[dst]),
                              validated=valid, columns=cols, references=refs))
    return tables, edges


def sample(db):
    ext = db.execute("""
        SELECT n.nspname FROM pg_extension e JOIN pg_namespace n ON n.oid=e.extnamespace
        WHERE e.extname='pg_stat_statements'
    """).fetchone()
    if not ext:
        return "not_installed", []
    try:
        with db.transaction():
            rows = db.execute(sql.SQL(STATEMENTS).format(sql.Identifier(ext[0]))).fetchall()
    except (errors.InsufficientPrivilege, errors.ObjectNotInPrerequisiteState,
            errors.UndefinedTable, errors.UndefinedColumn):
        return "unavailable", []
    return "available", rows


def inspect_target(pool, settings):
    with pool.session(settings) as db:
        version, readonly, privileged, stats, create = db.execute("""
            SELECT current_setting('server_version_num')::int,
                   current_setting('transaction_read_only')::boolean,
                   rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls,
                   pg_has_role('pg_read_all_stats','USAGE'),
                   has_database_privilege(current_database(),'CREATE')
                   OR EXISTS(SELECT FROM pg_namespace WHERE nspname !~ '^pg_'
                             AND has_schema_privilege(oid,'CREATE'))
            FROM pg_roles WHERE rolname=current_user
        """).fetchone()
        if not readonly:
            raise RuntimeError("Read-only transaction required")
        tables, edges = inventory(db)
        status, rows = sample(db)
    warnings = []
    if privileged or create or any(t["writable"] for t in tables.values()):
        warnings.append("excess_privileges")
    if not stats:
        warnings.append("limited_statistics")
    if status != "available":
        warnings.append(status)
    return dict(server_version=version, read_only=readonly, warnings=warnings,
                statistics=status, tables=list(tables.values()), relationships=edges,
                **advise(tables, edges, rows))
