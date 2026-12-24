"""Review suggestions only. Check the statistics window and query plans before dropping."""
from collections import defaultdict

from safety import drop_sql

CATALOG = """
SELECT s.schemaname, s.relname, s.indexrelname, s.idx_scan,
       i.indisunique OR i.indisprimary OR i.indisreplident OR i.indisclustered
       OR EXISTS (SELECT FROM pg_constraint c WHERE c.conindid=i.indexrelid)
       OR EXISTS (SELECT FROM pg_inherits h WHERE h.inhrelid=i.indexrelid)
       OR EXISTS (SELECT FROM pg_depend d WHERE d.classid='pg_class'::regclass
                  AND d.objid=i.indexrelid AND d.deptype='e'),
       i.indkey::smallint[], i.indclass::oid[], i.indcollation::oid[], i.indoption::smallint[],
       (a.amname='btree' AND i.indpred IS NULL AND i.indexprs IS NULL
        AND i.indnkeyatts=i.indnatts)
FROM pg_stat_user_indexes s JOIN pg_index i USING (indexrelid)
JOIN pg_class x ON x.oid=i.indexrelid JOIN pg_am a ON a.oid=x.relam
WHERE i.indisvalid AND i.indisready AND i.indislive AND NOT i.indisexclusion
  AND x.relkind='i'
ORDER BY s.schemaname, s.relname, s.indexrelname
"""


def audit_indexes(db):
    groups = defaultdict(list)
    for schema, table, name, scans, protected, keys, classes, collations, options, comparable in db.execute(CATALOG):
        if not comparable:
            # Only flag inactivity for specialized indexes.
            if not protected and scans == 0:
                groups[schema, table].append(((), False, scans, name))
            continue
        signature = tuple(zip(keys, classes, collations, options, strict=True))
        groups[schema, table].append((signature, protected, scans, name))

    findings = []
    for (schema, table), indexes in groups.items():
        retained = []
        for keys, protected, scans, name in sorted(
                indexes, key=lambda x: (-len(x[0]), not x[1], -x[2], x[3])):
            cover = next(((k, idx) for k, idx in retained if keys and k[:len(keys)] == keys), None)
            if protected or not cover:
                retained.append((keys, name))
            if protected:
                continue
            reasons = ["unused"] if scans == 0 else []
            if cover:
                reasons.append("duplicate" if keys == cover[0] else "redundant_prefix")
            if reasons:
                findings.append(dict(schema=schema, table=table, index=name, scans=scans,
                                     reasons=reasons, covered_by=cover and cover[1],
                                     review_sql=drop_sql(schema, name)))
    return findings
