"""Offline hand-labelled structural candidate test. Not a measured speedup."""
from collections import defaultdict
import json
from pathlib import Path
import sys

CASES = [
    ("eq", "select * from s.t where a=3", ["a"]),
    ("eq", "select * from s.t where a=a", []),
    ("eq", "select * from s.t where (a=4) is false", []),
    ("alias", "select * from s.t as x(b,a,c) where x.a=4", ["b"]),
    ("alias", "select * from s.t as x(z) where z=4", ["a"]),
    ("join", "select * from s.t x join s.u y on x.b=y.d", ["b","u.d"]),
    ("join", "select * from s.t x join s.u y on x.b=y.d where a=4", ["b","u.d","a","ab"]),
    ("scope", "with x as (select a as k from s.t) select * from x where k=1", ["a"]),
    ("scope", "select * from (select b from s.t) x where x.b=1", ["b"]),
    ("scope", "select * from t where a=4", []),
    ("range", "select * from s.t where a>3", ["a"]),
    ("range", "select * from s.t where b between 1 and 4", ["b"]),
    ("range", "select * from s.t where c in (1,2,3)", ["c"]),
    ("or", "select * from s.t where a=1 or a=2", ["a"]),
    ("or", "select * from s.t where a=1 or b=2", []),
    ("composite", "select * from s.t where a=4 and b>3", ["a","b","ab"]),
    ("composite", "select * from s.t where a=1 and b=2 and c>3", ["a","b","c","ab","abc"]),
    ("order", "select * from s.t where a=1 order by b desc", ["a","ab"]),
    ("group", "select a,b,count(*) from s.t group by a,b", ["ab"]),
    ("order", "select * from s.t order by a desc,b asc", []),
    ("eq", "select * from s.t where c='a;b'", ["c"]),
    ("scope", "select * from s.t where a in (select d from s.u where d=1)", ["u.d"]),
]


def evaluate(advise):
    tables = {("s","t"):dict(columns=list("abc"), indexes=[]),
              ("s","u"):dict(columns=["d"], indexes=[]),
              ("old","t"):dict(columns=list("abc"), indexes=[])}
    stats = defaultdict(lambda: dict(tp=0,fp=0,fn=0,count=0))
    mismatches = []
    for i,(category,query,expected) in enumerate(CASES):
        report = advise(tables, [], [(i,query,1,1)])
        actual = {(("" if item["table"]=="t" else "u.") if item["schema"]=="s"
                   else item["schema"]+".") + "".join(item["columns"])
                  for item in report["suggestions"]}
        expected = set(expected)
        if actual != expected:
            mismatches.append(dict(case=i,missing=sorted(expected-actual),extra=sorted(actual-expected)))
        for label in ("total",category):
            scores = stats[label]
            scores["tp"] += len(actual & expected)
            scores["fp"] += len(actual - expected)
            scores["fn"] += len(expected - actual)
            scores["count"] += 1
    return dict(counts=stats,mismatches=mismatches)


if __name__ == "__main__":
    sys.path.insert(0,str(Path(sys.argv[1]).resolve()))
    from live_advisor import advise
    print(json.dumps(evaluate(advise),indent=2))
