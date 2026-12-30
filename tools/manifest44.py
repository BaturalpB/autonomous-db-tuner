"""Synthetic acceptance specification. No imports from the candidate engine."""
from hashlib import sha256
import json
from pathlib import Path

# Start from the expected physical fields. Apply a reversible projection to
# the SQL, keeping the original labels. Keys are ordered, never sets of fields.
PATTERNS = [
    ("null", "WHERE r.x IS NULL", "x"),
    ("null", "WHERE r.x IS NULL AND r.y >= 7", "x y xy"),
    ("null", "WHERE r.z IS NULL ORDER BY r.x DESC", "z zx"),
    ("range", "WHERE r.z=4 AND r.x BETWEEN 3 AND 8", "z x zx"),
    ("range", "WHERE -9 < r.z AND r.y = -2", "y z yz"),
    ("range", "WHERE r.x IN (1, 2, 5) AND r.y<4", "x y xy"),
    ("or", "WHERE (r.y=3 OR r.y=4) AND r.z>=7", "y z yz"),
    ("composite", "WHERE r.z=2 AND r.y=3 AND r.x<20", "z y x zy zyx"),
    ("order", "WHERE r.y=1 ORDER BY r.z, r.x", "y yzx"),
    ("order", "ORDER BY r.z DESC, r.y DESC", "zy"),
    ("group", "GROUP BY r.y, r.x", "yx"),
    ("join", "JOIN ref44.keys k ON k.link=r.x WHERE r.z=3", "x z zx @link"),
    ("join", "LEFT JOIN ref44.keys k ON r.y=k.link AND r.x=k.other", "x y xy @link @other @link,other"),
    ("join", "JOIN ref44.keys k ON r.z=k.other WHERE k.link>4", "z @other @link @other,link"),
    ("using", "JOIN ref44.keys k USING (x)", "x @x"),
    ("unsafe_or", "WHERE r.x=5 OR r.y=6", ""),
    ("expression", "WHERE coalesce(r.z,0)=1", ""),
    ("expression", "WHERE r.x + r.y = 0", ""),
    ("ordering", "ORDER BY r.x DESC, r.y ASC", ""),
    ("null_logic", "WHERE r.y IS NOT NULL", ""),
    ("expression", "ORDER BY abs(r.z)", ""),
]

# One different relational form per carrier, including shadowing and position aliases.
CARRIERS = [
    ("north44", "facts", "facts r", "xyz", ["north44","south44"]),
    ("south44", "facts", "south44.facts r(y,z,x)", "zxy", ["north44"]),
    ("north44", "facts", "(SELECT y AS x,z AS y,x AS z FROM north44.facts) r", "yzx", []),
    ("south44", "facts", "(SELECT z,x,y FROM south44.facts) r(x,y,z)", "zxy", []),
    ("north44", "facts", "WITH f(z,x,y) AS (SELECT x,y,z FROM north44.facts)|f r", "yzx", []),
    ("south44", "facts", "WITH facts AS (SELECT * FROM south44.facts)|facts r", "xyz", ["north44"]),
    ("north44", "facts", "WITH f AS (SELECT z,y,x FROM north44.facts), g AS (SELECT * FROM f)|g r(x,y,z)", "zyx", []),
    ("south44", "facts", "WITH f AS (SELECT * FROM south44.facts)|(SELECT y,z,x FROM f) r(x,y,z)", "yzx", []),
    ("north44", "facts", "(SELECT d.* FROM (SELECT * FROM north44.facts) d) r", "xyz", []),
    ("south44", "facts", "WITH f AS (SELECT x AS z,y AS x,z AS y FROM south44.facts)|f r", "yzx", []),
    ("north44", "facts", "(WITH facts AS (SELECT * FROM north44.facts) SELECT z,y,x FROM facts) r(x,y,z)", "zyx", ["south44"]),
    ("south44", "facts", "WITH f AS (SELECT * FROM north44.facts), g AS (WITH f AS (SELECT * FROM south44.facts) SELECT * FROM f)|g r", "xyz", []),
]


def generate():
    rows = []
    for i,(schema,table,source,mapping,path) in enumerate(CARRIERS):
        prefix,_,relation = source.rpartition("|")
        for j,(family,clause,keys) in enumerate(PATTERNS):
            labels = []
            for item in keys.split():
                if item.startswith("@"):
                    labels.append(["ref44","keys",item[1:].split(",")])
                else:
                    labels.append([schema,table,[mapping["xyz".index(x)] for x in item]])
            query = f"{prefix} SELECT 1 AS marker FROM {relation} {clause}".strip()
            rows.append(dict(id=f"f{i:02d}-{j:02d}",schema=schema,version=1,template=[i,j],
                             family=family,path=path,query=query,expected=labels,supported=bool(keys),
                             abstain=None if keys else family,weight=1+(7*j+3*i)%19))
    return rows


def fingerprint(rows):
    return sha256(json.dumps(rows,sort_keys=True,separators=(",",":")).encode()).hexdigest()


if __name__=="__main__":
    rows = generate()
    print(len(rows),fingerprint(rows))
