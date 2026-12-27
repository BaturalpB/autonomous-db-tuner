"""Evidence-only Turkish DBA assistant."""
import json
import os
import sqlite3

import httpx
import psycopg
import query_assistant
from sqlglot.errors import SqlglotError

from bandit_agent import BanditAgent, Context, Recommendation
from cardinality_analyzer import read_session
from dba_report import build_report
from feedback_analyzer import feedback_summary
from health_score import health_score
from history import recent_history
from root_cause import root_cause
from workloads.catalog import QUERIES

URL = "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent"
TOPICS = {
    "Sağlık": ("sağl", "skor", "puan", "health", "kilit", "bakım"),
    "Olaylar": ("olay", "incident", "neden", "niye", "anomali", "yavaş"),
    "Geri bildirim": ("mae", "başarı", "hata", "tahmin", "geri", "feedback"),
    "Bandit": ("bandit", "ajan", "öner", "aksiyon", "indeks", "yapmalı"),
    "DBA raporu": ("rapor", "kazanç", "ölçüm", "bulgu", "performans"),
}


def recommendation(analysis):
    if not analysis["timeline"]:
        return None
    last = analysis["timeline"][-1]
    label = last["query"]
    if not QUERIES.get(label):
        return None
    try:
        context = Context.from_query(QUERIES[label], analysis["observations"][label].get("planner_cost"))
        context.cardinality_error = bool(analysis["observations"][label]["cardinality"])
        result = BanditAgent().recommend(Recommendation(context=context))
        return dict(measurement_id=last["id"], action=result["action"],
                    confidence=result["confidence"])
    except (ValueError, SqlglotError, sqlite3.Error, OSError):
        return None


def collect_evidence(dsn=None):
    from db_settings import DatabaseSettings

    try:
        with DatabaseSettings.resolve(dsn).connect() as db:
            with read_session(db):
                rows = recent_history(db)
            analysis = root_cause(db, rows=rows)
            health = health_score(db)
    except psycopg.Error:
        return {}

    report = build_report(analysis, health)
    feedback = feedback_summary(rows)
    # Only fixed diagnostic strings and numeric fields. Never forward labels,
    # index definitions, report issues, connection data or exception messages.
    return {
        "health": {"score": health["score"],
                   "components": {p["name"]: p["score"] for p in health["breakdown"]}},
        "incidents": [{k: event[k] for k in ("type", "measurement_id", "possible_causes")}
                      for event in analysis["incidents"][-5:]],
        "feedback": {k: feedback[k] for k in ("count", "mae_pp", "successful_pct")},
        "bandit": recommendation(analysis),
        "report": {k: report[k] for k in ("generated_at", "query_count", "measurements",
                                           "incident_count", "issue_count", "average_gain_pct")},
    }


def fallback(evidence, topics):
    if not evidence:
        return "PostgreSQL ölçümleri alınamadı. Yanıt için yeterli kanıt yok."
    health, report = evidence["health"], evidence["report"]
    feedback, agent = evidence["feedback"], evidence["bandit"]
    lines = {"Sağlık": f"Sağlık puanı {health['score']}/100."}
    for name, score in health["components"].items():
        lines["Sağlık"] += f" {name} {score}/100."
    lines["Olaylar"] = f"{report['measurements']} ölçümde {report['incident_count']} INCIDENT."
    for event in reversed(evidence["incidents"]):
        causes = " ".join(event["possible_causes"]) or "Neden için yeterli kanıt yok."
        lines["Olaylar"] += f"\n#{event['measurement_id']} · {causes}"
    lines["Geri bildirim"] = (
        f"{feedback['count']} doğrulamada MAE {feedback['mae_pp']:.2f} yüzde puan, "
        f"başarı oranı %{feedback['successful_pct']:.2f}."
        if feedback["count"] else "MAE ve başarı oranı için doğrulama yok.")
    lines["Bandit"] = (
        f"Bandit önerisi #{agent['measurement_id']} için {agent['action']} "
        f"(güven %{100 * agent['confidence']:.1f})."
        if agent else "Bandit önerisi için kullanılabilir kanıt yok.")
    lines["DBA raporu"] = f"DBA raporunda {report['query_count']} sorgu ve {report['issue_count']} bulgu var."
    if report["average_gain_pct"] is not None:
        lines["DBA raporu"] += f" Ortalama kazanç %{report['average_gain_pct']:.2f}."
    return "\n".join(lines[t] for t in topics)


def gemini(key, topics, evidence):
    prompt = ("Yalnızca JSON kanıtlarına dayanarak istenen konuları Türkçe, kısa ve teknik "
              "olarak açıkla. Eksik veriyi belirt. Olası nedenleri kesinleştirme. "
              "Önerilerin uygulandığını varsayma. Konular: " + ", ".join(topics)
              + "\n" + json.dumps(evidence, ensure_ascii=False))
    response = httpx.post(URL, headers={"x-goog-api-key": key}, timeout=20,
                          json={"contents": [{"parts": [{"text": prompt}]}]})
    response.raise_for_status()
    parts = response.json()["candidates"][0]["content"]["parts"]
    return "\n".join(part["text"] for part in parts if not part.get("thought")).strip()


def ask(question: str, *, previous=None, dsn=None):
    labels, intent = query_assistant.scope(question, previous)
    if labels:
        return query_assistant.answer(dsn, labels, intent)
    evidence = collect_evidence(dsn)
    normalized = question.lower().replace("\u0307", "")
    topics = [t for t, words in TOPICS.items() if any(w in normalized for w in words)]
    if not topics:
        topics = list(TOPICS)
    from db_settings import ENV_FILE
    from dotenv import dotenv_values
    key = os.getenv("GEMINI_API_KEY")
    if key is None:
        key = dotenv_values(ENV_FILE, interpolate=False).get("GEMINI_API_KEY")
    key = (key or "").strip()
    if key and evidence:
        try:
            answer = gemini(key, topics, evidence)
            if answer:
                return dict(answer=answer, mode="llm", evidence=evidence)
        except (httpx.HTTPError, ValueError, TypeError, KeyError, IndexError, AttributeError):
            pass
    return dict(answer=fallback(evidence, topics), mode="fallback", evidence=evidence)
