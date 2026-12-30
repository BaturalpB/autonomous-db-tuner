"""PG16 B-tree calibration. Unknown shapes keep the raw estimate."""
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


def design_bucket(shape, rows, stats):
    """Columns in index order, each described by type, distinct, width, null fraction."""
    types = [s[0] for s in stats]
    if rows<10000 or types!={"multi":["int4","int4"],"text":["text"],
                              "include":["int4","text"],"partial":["int4"]}.get(shape):
        return None
    if any(not d or not w or null is None for _,d,w,null in stats):
        return None
    width = max(w for _,_,w,_ in stats)
    density = max(min(1,-d if d<0 else d/rows) for _,d,_,_ in stats)
    if shape=="text" and density<=.12 and density*rows>64:
        return None
    nulls = max(n for _,_,_,n in stats)
    if width>128 or nulls>.35 or .12<density<.5:
        return None
    return f"44/{shape}/{int(density>=.5)}/{int(nulls>=.1)}/{int(width>36)}"


def classify(db,item):
    cols = item["columns"]+item.get("include",[])
    if item.get("partial"):
        shape = "partial"
    elif item.get("include"):
        shape = "include"
    else:
        shape = "multi" if len(cols)>1 else "text"
    rows = db.execute("""
        SELECT c.reltuples,t.typname,s.n_distinct,s.avg_width,s.null_frac
        FROM unnest(%s::text[]) WITH ORDINALITY col(field,ord)
        JOIN pg_catalog.pg_attribute a ON a.attname=col.field AND a.attnum>0 AND NOT a.attisdropped
        JOIN pg_catalog.pg_class c ON c.oid=a.attrelid
        JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace
        JOIN pg_catalog.pg_type t ON t.oid=a.atttypid
        JOIN pg_catalog.pg_stats s ON (s.schemaname,s.tablename,s.attname)=(n.nspname,c.relname,a.attname)
        WHERE NOT s.inherited AND c.relkind='r' AND current_setting('block_size')='8192'
              AND (n.nspname,c.relname)=(%s,%s)
        ORDER BY col.ord""",(cols,item["schema"],item["table"])).fetchall()
    if len(rows)==len(cols):
        return design_bucket(shape,rows[0][0],[r[1:] for r in rows]),rows[0][0]
    return None,0


def estimate_design(raw,key,rows,factors):
    # For highly repeated text, deduplicated posting lists scale with row
    # count. Do not relax the sanity range for HypoPG size multipliers.
    if key and key.startswith("44/text/0/") and "per_row/"+key in factors:
        rate = factors["per_row/"+key]
        if type(rate) not in (int,float) or not 4<=rate<=32 or not 10000<=rows<=50000:
            return raw
        return 8192*(2+ceil(rows*rate/8192))
    return calibrated(raw,key,factors)


def apply_size(db, item, factors):
    if factors and 160000<=db.info.server_version<170000 and any(
            str(k).startswith(("44/","per_row/44/")) for k in factors):
        key,rows = classify(db,item)
        if key:
            item.update(raw_bytes=item["size_bytes"],size_bucket=key,
                        size_bytes=estimate_design(item["size_bytes"],key,rows,factors))
            return
    if item.get("include") or item.get("partial"):
        return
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
