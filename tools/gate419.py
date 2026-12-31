"""Coverage and import rules for all application modules, on Windows and Linux."""
import json
from pathlib import Path
from tools.import_graph import audit

CRITICAL = set("""portfolio query_scope live_advisor decision_budget index_lab approval_lab
size_calibration shadow orchestrator safety bandit_agent analysis_cache review_keys learning45 policy45 executor46
resilience47 watchdog47 policy_backup desk48 review48 operator_api""".split())


def check(report,graph):
    modules = graph["imports"]
    totals = report["totals"]
    failed = []
    if graph["cycles"] or CRITICAL-set(modules):
        failed.append("module graph")
    for hit,total,limit in (("covered_lines","num_statements",93),("covered_branches","num_branches",90)):
        if not totals[total] or totals[hit]*100<limit*totals[total]:
            failed.append(total)
    files = {}
    for name,data in report["files"].items():
        key = name.replace(chr(92),"/").removesuffix(".py").replace("/",".").removesuffix(".__init__")
        if key in modules:
            s = data["summary"]
            n,covered = s["num_branches"],s["covered_branches"]
            limit = 95 if key in CRITICAL else 90
            files[key] = dict(covered=covered,total=n,limit=limit)
            if n and 100*covered<limit*n:
                failed.append(key)
    failed.extend(sorted(set(modules)-set(files)))
    return dict(failed=failed,modules=files,cycles=graph["cycles"],totals=totals)


def release48(report,graph):
    result = check(report,graph)
    sets = {"all":[],"tools":[],"application":[],"auditor":[]}
    for path,data in report["files"].items():
        name = path.replace(chr(92),"/")
        sets["all"].append(data["summary"])
        sets["tools" if name.startswith("tools/") else "application"].append(data["summary"])
        if name=="tools/audit48.py":
            sets["auditor"].append(data["summary"])
    for group,lines,branches in (("all",96,95),("application",98,97),("tools",90,90),("auditor",95,95)):
        for hit,total,limit in (("covered_lines","num_statements",lines),
                                ("covered_branches","num_branches",branches)):
            n=sum(s[total] for s in sets[group])
            covered=sum(s[hit] for s in sets[group])
            result.setdefault("ratios",{}).setdefault(group,{})[hit]=[covered,n]
            if not n or covered*100<n*limit:
                result["failed"].append(group+"."+hit)
    return result


if __name__=="__main__":
    result = release48(json.loads(Path("coverage.json").read_text()), audit(Path.cwd()))
    print(json.dumps(result,indent=2))
    raise SystemExit(bool(result["failed"]))
