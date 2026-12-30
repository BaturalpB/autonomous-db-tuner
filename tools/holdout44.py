"""Final synthetic holdout: compiler-independent physical labels and PG16 witnesses."""
import json
import os
from tools.manifest44 import fingerprint
from tools.release41 import fixture

LOCK = "d85d0703a2375c58574dd3bffb5b5e49b52baa6d52a5b94ff2babe56cbcd0ee7"
NAMES = ["rack","lane","zone","slot"]
TABLES = {(s,"queue"):dict(columns=NAMES,indexes=[["rack","lane"]]) for s in ("west44","east44")}
TABLES["map44","routes"] = dict(columns=["lane","hub","route"],indexes=[])
# Relation templates project the same named columns in different orders.
SOURCES = [
    ("west44","west44.queue q","abcd"),
    ("east44","queue q(lane,slot,rack,zone)","cadb"),
    ("east44","(SELECT lane,zone,slot,rack FROM east44.queue) q(rack,lane,zone,slot)","bcda"),
    ("west44","WITH inbox(lane,zone,slot,rack) AS (SELECT * FROM queue)|inbox q","dabc"),
    ("east44","WITH ring AS (SELECT * FROM east44.queue) |(SELECT ring.* FROM ring) q(slot,lane,zone,rack)","dbca"),
    ("west44","WITH work AS (SELECT slot AS rack,zone AS lane,lane AS zone,rack AS slot FROM west44.queue)|work q","dcba"),
    ("west44","(SELECT slot,lane,rack,zone FROM (SELECT * FROM queue) p) q(rack,lane,zone,slot)","dbac"),
    ("east44","WITH queue AS (SELECT lane,zone,rack,slot FROM east44.queue)|queue q(rack,lane,zone,slot)","bcad"),
    ("east44","WITH t AS (SELECT zone,lane,slot,rack FROM queue), u AS (SELECT t.* FROM t)|u q(rack,lane,zone,slot)","cbda"),
    ("west44","WITH t AS (SELECT * FROM east44.queue), u AS (WITH t AS (SELECT * FROM west44.queue) SELECT lane,rack,slot,zone FROM t)|u q(rack,lane,zone,slot)","badc"),
]

# Letter labels denote output positions. Colon labels denote map44.routes.
CASES = [
    ("null","WHERE q.slot IS NULL AND q.lane IS NULL","d b db"),
    ("null","WHERE q.rack IS NULL AND q.slot=1 ORDER BY q.zone","a d ad adc"),
    ("null","WHERE q.zone IS NULL AND q.rack BETWEEN -8 AND 9","c a ca"),
    ("range","WHERE q.slot>=-2 AND q.zone IN (2,3)","d c cd"),
    ("range","WHERE q.lane=2 AND q.zone=5 AND q.slot BETWEEN 1 AND 9","b c d bc bcd"),
    ("or","WHERE (3=q.slot OR 9=q.slot OR 11=q.slot) AND q.lane=4","d b db"),
    ("or","WHERE q.zone=4 AND (q.rack=8 OR q.rack=10) ORDER BY q.slot","c a ca cad"),
    ("order","WHERE q.lane IN (5,6) ORDER BY q.rack DESC,q.zone DESC LIMIT 8","b bac"),
    ("order","WHERE q.zone IS NULL ORDER BY q.slot,q.rack LIMIT 17","c cda"),
    ("order","WHERE q.slot>1 ORDER BY q.rack,q.lane LIMIT 3","d ab"),
    ("group","WHERE q.slot=6 GROUP BY q.lane,q.rack","d dba"),
    ("group","WHERE q.rack IS NULL GROUP BY q.zone","a ac"),
    ("join","JOIN map44.routes m ON m.hub=q.zone WHERE m.route=7 AND q.slot=3","c d dc :hub :route :route,hub"),
    ("join","LEFT JOIN map44.routes m ON m.route=q.slot WHERE q.rack IS NULL","d a ad :route"),
    ("join","JOIN map44.routes m ON m.hub=q.lane AND m.route=q.slot","b d bd :hub :route :hub,route"),
    ("using","JOIN map44.routes m USING (lane) WHERE q.slot IS NULL","b d bd :lane"),
    ("mixed_or","WHERE q.slot=6 AND (q.zone=8 OR q.lane IS NULL)",""),
    ("expression","WHERE (q.slot*2)+q.rack=1",""),
    ("expression","WHERE abs(q.zone+1) > 5",""),
    ("null_logic","WHERE NOT (q.slot IS NULL)",""),
    ("order_mixed","ORDER BY q.slot DESC, q.lane ASC LIMIT 2",""),
    ("null_logic","WHERE q.rack IS NOT NULL",""),
]


def corpus():
    rows = []
    for i,(schema,source,mapping) in enumerate(SOURCES):
        prefix,_,relation = source.rpartition("|")
        for j,(family,tail,labels) in enumerate(CASES):
            expected = []
            for key in labels.split():
                if key.startswith(":"):
                    expected.append(["map44","routes",key[1:].split(",")])
                else:
                    cols = [NAMES[ord(mapping[ord(k)-97])-97] for k in key]
                    if cols!=["rack","lane"][:len(cols)]:
                        expected.append([schema,"queue",cols])
            rows.append(dict(id=f"sealed-{i}-{j}",family=family,schema=schema,path=[schema],
                             version=2,template=[i,j],expected=expected,supported=bool(labels),
                             abstain=None if labels else family,weight=1+(13*i+7*j)%37,
                             query=f"{prefix} SELECT 1 AS result FROM {relation} {tail}".strip()))
    return rows


def verify(dsn):
    rows = corpus()
    if fingerprint(rows)!=LOCK:
        raise ValueError("Holdout changed")
    with fixture(dsn,"sales") as (_,_,db,_),db.transaction(force_rollback=True):
        db.execute("""CREATE SCHEMA east44; CREATE SCHEMA west44; CREATE SCHEMA map44;
            CREATE TABLE map44.routes(lane int,hub int,route int)""")
        for base,schema in enumerate(("west44","east44"),1):
            db.execute(f"""CREATE TABLE {schema}.queue(rack int,lane int,zone int,slot int);
                CREATE INDEX ON {schema}.queue(rack,lane);
                INSERT INTO {schema}.queue VALUES({base}1,{base}2,{base}3,{base}4)""")
        for i,(schema,source,mapping) in enumerate(SOURCES):
            db.execute(f"SET LOCAL search_path TO pg_catalog,{schema}")
            prefix,_,relation = source.rpartition("|")
            actual = db.execute(f"{prefix} SELECT q.rack,q.lane,q.zone,q.slot FROM {relation}").fetchone()
            offset = 10 if schema=="west44" else 20
            if tuple(offset+ord(c)-96 for c in mapping)!=actual:
                raise ValueError(f"Projection or schema mismatch at {i}")
            for row in rows:
                if row["template"][0]==i:
                    db.execute("EXPLAIN (VERBOSE,FORMAT JSON) "+row["query"]).fetchone()
        return dict(postgres=db.info.server_version,sha256=LOCK,templates=len(rows),sources=len(SOURCES))


if __name__=="__main__":
    print(json.dumps(verify(os.environ["LAB_A"])))
