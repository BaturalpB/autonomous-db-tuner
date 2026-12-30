"""Score the frozen suite by exact, ordered, physical candidates and time coverage."""
from collections import defaultdict
import json
from pathlib import Path
import sys
from tools.lineage44 import FROZEN
from tools.manifest44 import generate, fingerprint


def evaluate(advisor, *, final=False):
    if final:
        from tools.holdout44 import corpus, TABLES, LOCK
        rows,tables,frozen = corpus(),TABLES,LOCK
    else:
        rows,frozen = generate(),FROZEN
        tables = {(s,"facts"):dict(columns=list("xyz"),indexes=[]) for s in ("north44","south44")}
        tables["ref44","keys"] = dict(columns=["x","link","other"],indexes=[])
    if fingerprint(rows)!=frozen:
        raise ValueError("Label drift")
    stats = defaultdict(lambda:dict(tp=0,fp=0,fn=0,wrong_table=0,count=0,weight=0,resolved=0,unsupported=0))
    misses = []
    for r in rows:
        result = advisor(tables,[],[(1,r["query"],1,r["weight"])],search_path=r["path"])
        actual = {(x["schema"],x["table"],tuple(x["columns"])) for x in result["suggestions"]}
        expected = {(s,t,tuple(cols)) for s,t,cols in r["expected"]}
        wrong = {x[:2] for x in actual}-{x[:2] for x in expected}
        if actual!=expected:
            misses.append(dict(id=r["id"],missing=sorted(expected-actual),extra=sorted(actual-expected)))
        for group in ("all",r["schema"],r["family"]):
            s = stats[group]
            s["count"]+=1
            s["tp"]+=len(actual & expected)
            s["fp"]+=len(actual-expected)
            s["fn"]+=len(expected-actual)
            s["wrong_table"]+=len(wrong)
            s["weight"]+=r["weight"]
            s["resolved"]+=result["coverage"]["resolved_ms"]
            s["unsupported"]+=int(not r["supported"])
    for s in stats.values():
        for label,k in (("precision","fp"),("recall","fn")):
            n = s["tp"]+s[k]
            s[label] = s["tp"]/n if n else None
        s["time_share"] = s["resolved"]/s["weight"]
    s = stats["all"]
    return dict(stats=stats,misses=misses,manifest=frozen,
                passed=s["count"]>=200 and (s["precision"] or 0)>=.98
                and (s["recall"] or 0)>=.90 and not s["wrong_table"])


if __name__=="__main__":
    sys.path.insert(0,str(Path(sys.argv[1]).resolve()))
    from live_advisor import advise
    print(json.dumps(evaluate(advise,final="--final" in sys.argv),indent=2))
