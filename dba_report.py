"""Render the same bounded snapshot as JSON or Markdown."""
from datetime import datetime, timedelta, timezone

from cardinality_analyzer import read_session
from history import period_history
from health_score import health_score
from root_cause import root_cause


def utc(value):
    if isinstance(value, str):
        value = datetime.fromisoformat(value)
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def dba_report(db, days: int = 7, since=None, until=None):
    if type(days) is not int or days < 1:
        raise ValueError("days must be positive")
    end = utc(until) if until is not None else datetime.now(timezone.utc)
    start = utc(since) if since is not None else end - timedelta(days=days)
    if start >= end:
        raise ValueError("since must precede until")
    with read_session(db):
        rows = period_history(db, start, end)
    report = build_report(root_cause(db, rows=rows), health_score(db, rows=rows))
    report.update(since=start.isoformat(), until=end.isoformat())
    return report


def build_report(analysis, health):
    rows = analysis["timeline"]
    issues = []
    gaps = []
    for event in rows:
        issues.extend(event["alerts"])
    for label, evidence in analysis["observations"].items():
        if evidence["status"] != "ok":
            gaps.append(f"{label} · {evidence['status']}")
        for kind, advice in evidence["rewrite"].items():
            issues.append(f"{label} · {kind} · {advice}")
        for node in evidence["cardinality"]:
            issues.append(f"{label} · {node['node']} · {node['estimated']} → {node['actual']} · {node['advice']}")
    for part in health["breakdown"]:
        if part["score"] < 100:
            issues.append(f"{part['name']} · {part['reason']}")
    return dict(generated_at=analysis["generated_at"], queries=list(analysis["observations"]),
                query_count=len(analysis["observations"]), measurements=len(rows),
                incident_count=len(analysis["incidents"]), issue_count=len(issues), issues=issues,
                health_score=health["score"], coverage_gaps=gaps,
                average_gain_pct=round(sum(r["gain_pct"] for r in rows)/len(rows), 2) if rows else None)


def markdown(report):
    gain = report["average_gain_pct"]
    value = "Veri yok" if gain is None else f"%{gain:.2f}"
    lines = ["# DBA Performans Raporu", "", report["generated_at"], "",
             f"- Sağlık skoru **{report['health_score']}/100**",
             f"- İncelenen sorgu sayısı **{report['query_count']}**",
             f"- Doğrulama sayısı **{report['measurements']}**",
             f"- Ortalama kazanç **{value}**",
             f"- Olay sayısı **{report['incident_count']}**",
             f"- Bulgu sayısı **{report['issue_count']}**"]
    if "since" in report:
        lines.insert(3, f"Dönem [{report['since']}, {report['until']}) · Sağlık ve planlar güncel.\n")
    for title, key in [("Sorgular", "queries"), ("Bulgular", "issues"), ("Analiz eksikleri", "coverage_gaps")]:
        lines.extend(["", "## " + title, ""])
        lines.extend("- " + " ".join(item.splitlines()) for item in report[key] or ["Yok"])
    return "\n".join(lines) + "\n"
