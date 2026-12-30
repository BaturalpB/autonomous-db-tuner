"""Independent PG16 projection check. Never execute submitted workload text."""
import json
import os
from psycopg import sql

from tools.manifest44 import generate, fingerprint, CARRIERS
from tools.release41 import fixture

FROZEN = "9302ae9c2d8538ce59cf2fcb8fa6386a04b76b74aac8e4bb7289d70095380a9a"


def validate(dsn):
    rows = generate()
    if fingerprint(rows)!=FROZEN:
        raise ValueError("Manifest changed")
    with fixture(dsn,"sales") as (_,_,db,_), db.transaction(force_rollback=True):
        db.execute("""CREATE SCHEMA north44; CREATE SCHEMA south44; CREATE SCHEMA ref44;
            CREATE TABLE north44.facts(x int,y int,z int);
            CREATE TABLE south44.facts(x int,y int,z int);
            CREATE TABLE ref44.keys(x int,link int,other int);
            INSERT INTO north44.facts VALUES(11,12,13);
            INSERT INTO south44.facts VALUES(21,22,23)""")
        verified = []
        def plan(q):
            return db.execute("EXPLAIN (FORMAT JSON, VERBOSE) "+q).fetchone()[0][0]["Plan"]
        for i,(schema,table,source,mapping,path) in enumerate(CARRIERS):
            db.execute(sql.SQL("SET LOCAL search_path TO {}").format(
                sql.SQL(",").join(map(sql.Identifier,["pg_catalog",*path]))))
            prefix,_,relation = source.rpartition("|")
            root = plan(f"{prefix} SELECT r.x,r.y,r.z FROM {relation}")
            # VERBOSE can retain the exposed alias. Distinct witness values
            # disambiguate physical columns even with a positional alias list.
            values = db.execute(f"{prefix} SELECT r.x,r.y,r.z FROM {relation}").fetchone()
            codes = (11,12,13) if schema=="north44" else (21,22,23)
            fields = "".join(dict(zip(codes,"xyz"))[x] for x in values)
            if (root["Schema"],root["Relation Name"],fields)!=(schema,table,mapping):
                raise ValueError(f"Wrong label in projection {i}")
            verified.append(dict(id=i,schema=schema,fields=fields))
            for row in rows:
                if row["template"][0]==i:
                    plan(row["query"])
        return dict(postgres=db.info.server_version,projections=verified,statements=len(rows),sha256=FROZEN)


if __name__=="__main__":
    print(json.dumps(validate(os.environ["LAB_A"]),indent=2))
