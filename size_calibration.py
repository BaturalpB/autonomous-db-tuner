"""PG16 single integer B-tree size calibration. Unknown shape keeps raw estimate."""
from math import ceil, isfinite
from statistics import median


def bucket(rows, distinct):
    if not rows or rows < 10000 or not distinct:
        return None
    ratio = -distinct if distinct < 0 else distinct/rows
    return "dense" if ratio <= .02 else "repeated" if ratio <= .25 else "sparse"


def fit(rows):
    groups = {}
    for row in rows:
        if row["split"] != "train" or min(row["actual"],row["raw"]) <= 0:
            raise ValueError("Training measurements required")
        groups.setdefault(row["bucket"],[]).append(row["actual"]/row["raw"])
    return {key:median(values) for key,values in groups.items() if key and len(values)>=3}


def calibrated(raw, key, factors):
    if not key or key not in factors:
        return raw
    factor = factors[key]
    if type(factor) not in (int,float) or not isfinite(factor) or not .1<=factor<=3:
        raise ValueError("Invalid size factor")
    return max(8192,ceil(raw*factor/8192)*8192)


def apply_size(db, item, factors):
    if not factors or len(item["columns"])!=1 or not 160000<=db.info.server_version<170000:
        return
    row = db.execute("""
        SELECT c.reltuples,s.n_distinct FROM pg_catalog.pg_stats s
        JOIN pg_catalog.pg_namespace n ON n.nspname=s.schemaname
        JOIN pg_catalog.pg_class c ON c.relnamespace=n.oid AND c.relname=s.tablename
        JOIN pg_catalog.pg_attribute a ON a.attrelid=c.oid AND a.attname=s.attname
        WHERE NOT s.inherited AND c.relkind='r' AND s.null_frac=0 AND a.atttypid='int4'::regtype
          AND current_setting('block_size')='8192'
          AND (s.schemaname,s.tablename,s.attname)=(%s,%s,%s)
    """,(item["schema"],item["table"],item["columns"][0])).fetchone()
    if row:
        key = bucket(*row)
        item["raw_bytes"] = item["size_bytes"]
        item["size_bucket"] = key
        item["size_bytes"] = calibrated(item["raw_bytes"],key,factors)
