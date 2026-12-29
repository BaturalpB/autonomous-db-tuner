"""Stable, SQL-free join keys. Fingerprints detect drift, they do not grant trust."""
from hashlib import sha256
import json

POLICY = "observed-43.1"
MODEL = "uncalibrated-1"


def digest(value):
    return sha256(json.dumps(value,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()


def schema_id(tables, relationships):
    rows = []
    for t in tables:
        item = {k:t[k] for k in ("schema","table","columns","types","primary_key")}
        item["indexes"] = sorted(t["indexes"],key=digest)
        rows.append(item)
    return digest([sorted(rows,key=digest),sorted(relationships,key=digest)])


def design(item):
    return dict(schema=item["schema"],table=item["table"],columns=list(item["columns"]),method="btree")


def source(report, target_id, database_id):
    return dict(target_id=target_id,database_id=database_id,schema_id=schema_id(report["tables"],report["relationships"]),
                model=MODEL,policy=POLICY,
                candidates=[dict(candidate=design(x),queryids=sorted(set(x.get("queryids",[]))))
                            for x in report["suggestions"] if x.get("queryids")])


def records(period, previous, current):
    if (period["status"]!="complete" or not previous or not current or
            any(previous[k]!=current[k] for k in ("schema_id","target_id","database_id","policy","model"))):
        return []
    active = {r["queryid"] for r in period["queries"] if r["status"]=="measured"}
    results = []
    for entry in current["candidates"]:
        ids = sorted(active.intersection(entry["queryids"]))
        if not ids:
            continue
        candidate = entry["candidate"]
        row = {k:current[k] for k in ("schema_id","target_id","database_id","model","policy")}
        row.update({k:period[k] for k in ("start","end","previous_run","current_run")})
        row.update(candidate=candidate,candidate_id=digest(candidate),queryids=ids,
                   expected_gain_pct=None,uncertainty="unmeasured")
        results.append(dict(row,record_id=digest(row)))
    return results
