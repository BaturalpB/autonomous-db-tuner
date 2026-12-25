"""Render the same bounded snapshot as JSON or Markdown."""
from health_score import health_score
from root_cause import root_cause


def dba_report(db):
    analysis = root_cause(db)
    health = health_score(db)
    return build_report(analysis, health)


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
    for title, key in [("Sorgular", "queries"), ("Bulgular", "issues"), ("Analiz eksikleri", "coverage_gaps")]:
        lines.extend(["", "## " + title, ""])
        lines.extend("- " + " ".join(item.splitlines()) for item in report[key] or ["Yok"])
    return "\n".join(lines) + "\n"
