"""Plans for a fixed synthetic fixture only. Never executes collected query text."""
import json
import os
from tools.release41 import fixture
from live_advisor import advise
from monitor import inventory


def proof(dsn):
    with fixture(dsn,"sales") as (_,_,db,_), db.transaction(force_rollback=True):
        db.execute("""
            CREATE TABLE sales.contacts AS SELECT i AS customer, 100001-i AS ref,
                'Name'||i::text AS label FROM generate_series(1,100000) AS i;
            CREATE INDEX contact_customer ON sales.contacts(customer);
            CREATE INDEX contact_ref ON sales.contacts(ref);
            CREATE INDEX contact_lower ON sales.contacts(lower(label));
            CREATE INDEX contact_upper ON sales.contacts(upper(label));
            ANALYZE sales.contacts;
        """)
        tables,_ = inventory(db)
        checks = {}
        def walk(plan):
            yield plan
            for child in plan.get("Plans",[]):
                yield from walk(child)
        for expr,kind,indexes in [
            ("customer=51 OR ref=73","bitmap_or",["contact_customer","contact_ref"]),
            ("lower(label)='name1'","lower",["contact_lower"]),
            ("upper(label)='NAME1'","upper",["contact_upper"])]:
            query = "SELECT * FROM sales.contacts WHERE "+expr
            nodes = list(walk(db.execute("EXPLAIN (FORMAT JSON) "+query).fetchone()[0][0]["Plan"]))
            report = advise(tables,[],[(42,query,1,3)])
            review, = report["review_candidates"]
            used = sorted(n["Index Name"] for n in nodes if "Index Name" in n)
            if review["kind"]!=kind or not review["review_only"] or report["suggestions"] or used!=indexes:
                raise ValueError("Review plan mismatch")
            checks[kind] = dict(keys=review["fields"],indexes=used,nodes=[n["Node Type"] for n in nodes])
        return checks


if __name__=="__main__":
    print(json.dumps(proof(os.environ["LAB_A"]),indent=2))
