"""Rebuild a frozen candidate run. A short rehearsal cannot certify a full day."""
from datetime import datetime
from hashlib import sha256
import json
from math import isfinite
from statistics import median

from tools.reliability42 import p95
from tools.soak47 import FAULTS, summarize


def require(condition,reason):
    if not condition:
        raise ValueError(reason)


def continuous(stamps,duration):
    require(stamps and 0<=stamps[0]<=30 and 0<=duration-stamps[-1]<=30
            and all(0<b-a<=30 for a,b in zip(stamps,stamps[1:])),"Instrumentation gap")


def evaluate(start,rows,summary,panel,duration):
    elapsed = summary["elapsed_s"]
    wall = (datetime.fromisoformat(summary["finished"])-datetime.fromisoformat(start["started"])).total_seconds()
    require(duration in (900,3600,7200,86400) and start["duration"]==duration
            and duration<=elapsed<duration+30 and duration<=wall<duration+30
            and start["started"]==summary["started"] and start["control"]=="0b9f16b"
            and start["pace"]==1 and start["windows"]==len(rows)==duration//300
            and summary["final"]==[0]*4 and 0<summary["max_gap_s"]<=30,"Protocol")
    expected = {"active":"AdminShutdown","idle":"idle_replaced","metadata":"OperationalError"}
    arms = {"control":[],"candidate":[]}
    ticks,curve,window_p95 = [],[],[]
    for i,r in enumerate(rows):
        fault = r["fault"]
        end = (i+1)*300
        require(r["window"]==i+1 and end<=r["elapsed"]<end+30 and r["elapsed"]<=elapsed
                and abs((datetime.fromisoformat(r["utc"])-datetime.fromisoformat(start["started"])).total_seconds()-r["elapsed"])<=30
                and fault["kind"]==FAULTS[i%3] and fault["outcome"]==expected[fault["kind"]] and 0<fault["recovery_ms"]<=30000
                and 0<r["max_gap_s"]<=summary["max_gap_s"] and r["resources"]
                and 610>=len(r["candidate"])==len(r["control"])==2*len(r["ticks"])>=540,"Window")
        require(all(end-300<=s["seconds"]<=r["elapsed"] for s in r["resources"]),"Sample window")
        for seq,t in r["ticks"]:
            require(seq==len(ticks) and end-300<=t<=r["elapsed"],"Turn")
            ticks.append(t)
        curve.extend(r["resources"])
        for name in arms:
            arms[name].extend(r[name])
        window_p95.append([p95([v for v in r[k] if valid(v)]) for k in arms])
    continuous(ticks,elapsed)
    # Each window may finish with a shortened turn at its deadline.
    require(all(b-a>=.95 for row in rows for (_,a),(_,b) in
                zip(row["ticks"],row["ticks"][1:-1])),"Pace")
    require(max(b-a for a,b in zip(ticks,ticks[1:]))<=summary["max_gap_s"]+.001,"Gap summary")
    require(all(type(s[k]) is int and s[k]>=0 for s in curve for k in
             ("rss","handles","threads","connections","locks","active","idle")),"Invalid telemetry")
    continuous([s["seconds"] for s in curve],elapsed)
    require(len(ticks)==summary["normal_pairs"] and max(s["connections"] for s in curve)<=4
            and all(s["active"]==s["queued"]==s["rejected"]==s["timeouts"]==0 and s["idle"]<=4 and s["rss"]>0 and s["threads"]>0 for s in curve),"Pool")
    trends = {}
    for key,limit in (("rss",33554432),("handles",8),("threads",4)):
        first = median(s[key] for s in curve if s["seconds"]<300)
        last = median(s[key] for s in curve if s["seconds"]>=duration-300)
        trends[key]=dict(first=first,last=last,peak=max(s[key] for s in curve))
        require(last-first<=limit,"Resource growth")
    result = {}
    for name,values in arms.items():
        ok = [v for v in values if valid(v)]
        require(len(ok)>=.999*len(values),"Availability")
        result[name]=dict(count=len(values),errors=len(values)-len(ok),p95_ms=p95(ok))
    change = 100*(result["candidate"]["p95_ms"]/result["control"]["p95_ms"]-1)
    require(change<=(5 if duration==7200 else 10),"p95")
    continuous([s["t"] for s in panel],elapsed)
    require(all(s["id"]==i and s["events"]>=10000 and s["alarm"] is None
                and s["state"]=="ok" and valid(s["get"]) and valid(s["scan"])
                and s["scan"]<30000 for i,s in enumerate(panel)),"Observer")
    require(all(type(s[k]) is int and s[k]>0 for s in panel for k in
                ("threads","handles","rss","events")),"Invalid panel telemetry")
    posts = [s["post"] for s in panel if s["post"] is not None]
    require(len(posts)>=len(rows) and all((s["post"] is not None)==(s["id"]%25==0) for s in panel) and all(valid(t) for t in posts),"Decision")
    require(all(abs(s["t"]-10*s["id"])<10 for s in panel),"Panel cadence")
    require(all(s["events"]>=prev["events"] for prev,s in zip(panel,panel[1:])),"Audit truncation")
    for key,limit in (("rss",33554432),("handles",8),("threads",4)):
        first = median(s[key] for s in panel if s["t"]<300)
        last = median(s[key] for s in panel if s["t"]>=duration-300)
        trends["panel_"+key]=dict(first=first,last=last,peak=max(s[key] for s in panel))
        require(last-first<=limit,"Panel resource growth")
    http = dict(get=p95([s["get"] for s in panel]),post=p95(posts))
    require(max(http.values())<=1000,"HTTP")
    return dict(passed=True,duration=duration,elapsed=elapsed,wall=wall,windows=len(rows),
                measurements=result,p95_change_pct=change,windows_ms=window_p95,trends=trends,
                samples=len(curve),checks=len(panel),posts=len(posts),http_p95_ms=http,
                final=summary["final"],max_fault_ms=max(r["fault"]["recovery_ms"] for r in rows))


def valid(x):
    return type(x) in (int,float) and isfinite(x) and x>0


def verify(folder,duration):
    files = {k:(folder/k).read_bytes() for k in ("start.json","samples.jsonl","summary.json","panel.jsonl","active.jsonl")}
    def lines(k):
        return [json.loads(x) for x in files[k].splitlines()]
    summary = json.loads(files["summary.json"])
    rows = lines("samples.jsonl")
    result = evaluate(json.loads(files["start.json"]),rows,summary,lines("panel.jsonl"),duration)
    rebuilt = summarize(rows,summary["elapsed_s"],summary["final"],summary["max_gap_s"])
    rebuilt["legacy_8h_gate"] = rebuilt.pop("passed")
    require(all(summary.get(k)==v for k,v in rebuilt.items()),"Summary mismatch")
    active = lines("active.jsonl")
    continuous([s["t"] for s in active],result["elapsed"])
    require(0<=result["samples"]-len(active)<result["windows"],"Sampling count")
    require(all(type(s["active"]) is int and type(s["admitted"]) is int
                and 0<=s["active"]<=4 and 0<=s["admitted"]<=2 for s in active)
            and any(s["active"] for s in active),"Active sampling")
    result.update(sha256={k:sha256(v).hexdigest() for k,v in files.items()},
                  active_samples=len(active),peak_active=max(s["active"] for s in active))
    return result
