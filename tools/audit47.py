"""Rebuild the release report from flushed windows. Never promote a compressed run."""
from datetime import datetime
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path
import sys

from tools.soak47 import DURATION, FAULTS, WINDOWS, summarize


def verify(folder):
    raw = (folder/"samples.jsonl").read_bytes()
    samples = [json.loads(line) for line in raw.splitlines()]
    report = json.loads((folder/"summary.json").read_bytes())
    setup = json.loads((folder/"start.json").read_bytes())
    if (setup["duration"]!=DURATION or setup["pace"]!=1 or setup["windows"]!=WINDOWS
            or setup["control"]!="340dfd9" or setup["started"]!=report["started"]):
        raise ValueError("Unexpected protocol")
    begin,end = (datetime.fromisoformat(report[k]) for k in ("started","finished"))
    actual = (end-begin).total_seconds()
    if (actual<DURATION or abs(actual-report["elapsed_s"])>30 or len(samples)!=WINDOWS
            or report["final"]!=[0,0,0,0] or
            sum(len(r["candidate"]) for r in samples)!=report["normal_pairs"]*2):
        raise ValueError("Incomplete run")
    for i,r in enumerate(samples,1):
        target = i*DURATION/WINDOWS
        f = r["fault"]
        if (not target<=r["elapsed"]<target+30
                or abs((datetime.fromisoformat(r["utc"])-begin).total_seconds()-r["elapsed"])>30
                or len(r["candidate"])%2 or len(r["candidate"])*r["max_gap_s"]/2+30<DURATION/WINDOWS
                or not isfinite(f["recovery_ms"]) or f["kind"]!=FAULTS[(i-1)%3]
                or not f["outcome"] or not 0<r["max_gap_s"]<=report["max_gap_s"]
                or any(row["locks"] for row in r["resources"])):
            raise ValueError(f"Invalid window {i}")
    times = [s["seconds"] for r in samples for s in r["resources"]]
    gaps = [b-a for a,b in zip([0]+times,times+[report["elapsed_s"]])]
    if not gaps or min(gaps)<0 or max(gaps)>30:
        raise ValueError("Instrumentation gap")
    rebuilt = summarize(samples,report["elapsed_s"],report["final"],report["max_gap_s"])
    if any(report[k]!=v for k,v in rebuilt.items()) or not rebuilt["passed"]:
        raise ValueError("Release gate failed")
    return dict(verified=True,wall_s=actual,resources=len(times),max_sampling_gap_s=max(gaps),
                sha256=sha256(raw).hexdigest())


if __name__=="__main__":
    print(json.dumps(verify(Path(sys.argv[1])),indent=2))
