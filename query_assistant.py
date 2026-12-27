"""Local diagnostics for bundled templates. Never execute question or history text."""
import re
from statistics import median
from uuid import uuid4

import psycopg
from db_settings import DatabaseSettings
from sqlglot import exp

from analyzer import IndexSpec
from anomaly import detect_ml_anomalies
from cardinality_analyzer import read_session
from feedback_analyzer import is_index_measurement
from history import template_history
from rewrite_advisor import parse_query
from workloads.catalog import QUERIES
from simulator import explain, gain, index_options, optimization_session, simulate_options


def scope(question, previous=None):
    text = question.lower().replace("\u0307", "")
    labels = list(dict.fromkeys(re.findall(
        r"\b[CQ]\d+(?=\b|(?:DE|DA|TE|TA|DEKİ|DAKİ|TEKİ|TAKİ|DEKI|DAKI|TEKI|TAKI)\b)", text.upper())))
    if not labels and previous and re.search(
            r"\b(peki|bunu|bunun|bu sorgu|aynı|neden|niye|hangi|nasıl|öner|alternatif|tekrar|plan|tahmin|önceki|indeks)", text):
        labels = [previous]
    if not labels:
        return [], None
    if len(labels) > 1 or any(w in text for w in ("karşılaştır", "kıyas", "önceki", "fark")):
        intent = "compare"
    elif any(w in text for w in ("neden", "niye", "düş", "yavaş", "regresyon")):
        intent = "diagnose"
    elif any(w in text for w in ("tahmin", "hypopg", "sapma")):
        intent = "estimate"
    elif any(w in text for w in ("öner", "indeks", "alternatif", "simül", "ne yap")):
        intent = "recommend"
    else:
        intent = "summary"
    return labels, intent


def designs(label):
    """Augment ordinary candidates with join keys and referenced payload columns."""
    query = QUERIES[label]
    specs = list(index_options(query))
    tree = parse_query(query)
    tables = {t.alias_or_name: t.name for t in tree.find_all(exp.Table)}
    for join in tree.find_all(exp.Join):
        on = join.args.get("on")
        if not isinstance(on, exp.EQ):
            continue
        for key in (on.this, on.expression):
            if not isinstance(key, exp.Column) or key.table not in tables or key.name == "id":
                continue
            table = tables[key.table]
            if table not in {"customers", "products", "orders", "order_items"}:
                continue
            payload = tuple(dict.fromkeys(c.name for c in tree.find_all(exp.Column)
                                          if c.table == key.table and c.name != key.name and not c.is_star))
            specs.append(IndexSpec(table, "btree", (key.name,)))
            if 0 < len(payload) <= 4:
                specs.append(IndexSpec(table, "covering", (key.name,), include=payload))
    return list(dict.fromkeys(specs))


def title(spec):
    name = f"{spec.table} ({', '.join(spec.columns)})"
    if spec.include:
        name += f" INCLUDE ({', '.join(spec.include)})"
    if spec.where:
        name += f" WHERE {spec.where[0]} = {spec.where[1]!r}"
    return ("BRIN " if spec.kind == "brin" else "") + name


def plan_summary(plan):
    nodes = []

    def visit(node, depth):
        nodes.append(dict(node=node["Node Type"], relation=node.get("Relation Name"),
                          index=node.get("Index Name"), rows=node.get("Plan Rows"),
                          actual_rows=node.get("Actual Rows"), cost=node["Total Cost"], depth=depth))
        for child in node.get("Plans", []):
            visit(child, depth + 1)

    visit(plan, 0)
    return dict(cost=plan["Total Cost"], nodes=nodes)


def plans(db, label, specs, pos):
    query = QUERIES[label]
    with read_session(db):
        db.execute("SELECT public.hypopg_reset()")
        before = plan_summary(explain(db, query))
        options = []
        for spec, item in simulate_options(db, [query], specs=specs):
            options.append(dict(candidate=specs.index(spec), name=title(spec), kind=spec.kind,
                                gain_pct=item["gain_pct"], size_bytes=item["size_bytes"]))
        options.sort(key=lambda i: (-i["gain_pct"], i["size_bytes"]))
        after = None
        if pos is not None:
            try:
                with db.transaction():
                    db.execute("SELECT * FROM public.hypopg_create_index(%s)",
                               (specs[pos].ddl(trial=True),))
                    after = plan_summary(explain(db, query))
            finally:
                db.execute("SELECT public.hypopg_reset()")
    return dict(before=before, after=after, options=options)


def recheck(db, label, candidate):
    specs = designs(label)
    if not 0 <= candidate < len(specs):
        raise ValueError("Unknown candidate")
    spec, query = specs[candidate], QUERIES[label]

    def samples():
        statement = "EXPLAIN (ANALYZE, TIMING OFF, FORMAT JSON) " + query
        db.execute(statement)  # warm up each configuration
        runs = [db.execute(statement).fetchone()[0][0] for _ in range(5)]
        times = [run["Execution Time"] for run in runs]
        return dict(ms=median(times), samples_ms=times,
                    plan=plan_summary(runs[times.index(median(times))]["Plan"]))

    with optimization_session(db):
        db.execute("SET LOCAL search_path = pg_catalog, tuner_v03, pg_temp")
        db.execute("SET LOCAL statement_timeout = '5s'")
        db.execute("SET LOCAL lock_timeout = '1s'")
        before = samples()
        db.execute(spec.ddl("assistant_" + uuid4().hex, trial=True))
        after = samples()
    return dict(template=label, index=title(spec), before=before, after=after,
                gain_pct=gain(before["ms"], after["ms"]), rolled_back=True)


def number(value, digits=2):
    return f"{value:.{digits}f}".replace(".", ",")


def diagnose(db, label, intent):
    specs = designs(label)
    with read_session(db):
        rows = template_history(db, label)
    records = [r for r in rows if is_index_measurement(r[3]) and r[4] is not None]
    evidence = dict(template=label, count=len(records), measurements=len(rows), intent=intent)
    findings, advice = [], []
    pos = None
    if records:
        row = records[0]
        same = [r for r in records if r[3] == row[3]]
        for i, spec in enumerate(specs):
            if row[3] in (title(spec), "cycle:add_index " + spec.ddl(trial=True),
                          "cycle:add_index " + spec.ddl(trial=True).rstrip(";")):
                pos = i
                break
        index = title(specs[pos]) if pos is not None else row[3]
        delta = row[8] - row[7]
        gap = row[4] - row[9]
        evidence.update(id=row[0], at=row[1].isoformat(), index=index, candidate=pos,
                        before_ms=row[7], after_ms=row[8], delta_ms=delta, gain_pct=row[9],
                        estimated_pct=row[4], error_pp=gap, comparable_count=len(same),
                        alerts=detect_ml_anomalies(same, grouped=True).get(row[0], []))
        direction = "uzadı" if delta > 0 else "kısaldı" if delta < 0 else "değişmedi"
        summary = (f"{label} · #{row[0]} · {index}\n"
                   f"Süre {number(row[7], 3)} ms → {number(row[8], 3)} ms. "
                   f"Gerçek kazanç %{number(row[9])}.")
        findings.append(f"Ölçülen süre {number(abs(delta), 3)} ms {direction}." if delta else "Süre değişmedi.")
        estimate = (f"HypoPG maliyet kazancı %{number(row[4])}. Tahmin ile ölçüm arasındaki "
                    f"fark {number(abs(gap))} yüzde puan. Plan maliyeti süreyi doğrudan ölçmez.")
        findings.insert(0 if intent == "estimate" else 1, estimate)
        if len(same) > 1:
            previous = same[1]
            evidence["previous"] = dict(id=previous[0], gain_pct=previous[9])
            findings.append(f"Önceki #{previous[0]} ölçümünde aynı adayın kazancı %{number(previous[9])}. "
                            f"Değişim {number(row[9]-previous[9])} yüzde puan.")
        else:
            findings.append("Bu aday için tek ölçüm var. Zaman içinde düşüş eğilimi çıkarılamaz.")
        if row[9] < 0:
            advice.append("Bu indeksi uygulamadan önce ölçümü tekrarlayın ve gerçek planları karşılaştırın.")
        evidence["confidence"] = "Sınırlı" if len(same) == 1 else "Tekrarlı ölçüm"
    else:
        summary = f"{label} için doğrulanmış indeks ölçümü yok. Gerçek kazanç değerlendirilemiyor."
        evidence["confidence"] = "Ölçüm yok"
    try:
        evidence["plans"] = plans(db, label, specs, pos)
    except psycopg.Error:
        findings.append("Güncel plan alınamadı. Demo tablolarını ve HypoPG bağlantısını kontrol edin.")
    else:
        comparison = evidence["plans"]
        before, after = comparison["before"], comparison["after"]
        if after:
            findings.append(f"Güncel plan maliyeti {number(before['cost'])} → {number(after['cost'])} "
                            "(varsayımsal indeksle).")
            retained = list(dict.fromkeys(n["node"] for n in before["nodes"]
                            if n["node"] in {"Hash Join", "Merge Join", "Nested Loop", "Sort", "Aggregate"}
                            and any(other["node"] == n["node"] for other in after["nodes"])))
            if retained:
                findings.append("Her iki planda da görülen işlemler: " + ", ".join(retained) + ".")
            scans = [n for n in before["nodes"] if n["node"] == "Seq Scan" and n["relation"]]
            for scan in sorted(scans, key=lambda n: -n["cost"]):
                if any(n["node"] == "Seq Scan" and n["relation"] == scan["relation"]
                       and n["cost"] == scan["cost"] for n in after["nodes"]):
                    findings.append(f"{scan['relation']} tablosundaki sıralı tarama iki planda da sürüyor "
                                    f"(tahmini {scan['rows']} satır, maliyet {number(scan['cost'])}). "
                                    "Bu, indeksin sağlayabileceği kazancı sınırlayabilir.")
                    break
        elif records:
            findings.append("Geçmiş indeks mevcut adaylarla eşleştirilemedi. Planlar geçmişe atfedilemez.")
        others = [o for o in comparison["options"] if o["candidate"] != pos]
        if others:
            best = others[0]
            if best["gain_pct"] > 0:
                advice.append(f"{best['name']} için tahmini maliyet kazancı %{number(best['gain_pct'])}. "
                              "Gerçek süreyi ayrıca doğrulayın.")
            else:
                advice.append("Denenen diğer indeksler güncel plan maliyetini düşürmedi.")
    if records and (row[9] < 0 or intent == "diagnose"):
        findings.append("Ölçüm anındaki planlar saklanmadığı için kesin neden belirlenemiyor. "
                        "Güncel simülasyon geçmişteki süre farkını kanıtlamaz.")
    if not advice:
        advice.append("Güncel planı inceleyin ve karşılaştırılabilir koşullarda yeniden ölçün.")
    evidence.update(summary=summary, findings=findings, advice=advice)
    return evidence


def answer(dsn, labels, intent):
    if len(labels) > 2 or any(label not in QUERIES for label in labels):
        return dict(mode="local", answer="Q1–Q5 veya C1–C5 arasından bir ya da iki sorgu seçin.", evidence={})
    try:
        with DatabaseSettings.resolve(dsn).connect() as db:
            reports = [diagnose(db, label, intent) for label in labels]
    except psycopg.Error:
        return dict(mode="local", answer="PostgreSQL ölçümleri alınamadı. Bağlantıyı kontrol edin.", evidence={})
    parts = []
    for r in reports:
        lines = r["advice"] + r["findings"] if intent == "recommend" else r["findings"] + r["advice"]
        parts.append("\n".join([r["summary"], *lines, "Kanıt düzeyi · " + r["confidence"]]))
    comparison = None
    if len(reports) == 2 and all("gain_pct" in r for r in reports):
        left, right = reports
        comparison = (f"{left['template']} − {right['template']} gerçek kazanç farkı "
                      f"{number(left['gain_pct']-right['gain_pct'])} yüzde puan. "
                      "Ölçümler farklı sorgulara aittir.")
        parts.insert(0, comparison)
    return dict(mode="local", answer="\n\n".join(parts),
                evidence=dict(intent=intent, queries=reports, comparison=comparison))
