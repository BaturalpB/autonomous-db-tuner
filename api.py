"""Autonomous DB Tuner v3.8.7"""
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from types import SimpleNamespace

import psycopg
import workload_collector
from rewrite_advisor import advise
from sqlglot.errors import SqlglotError
from concurrency_bench import benchmark
from fastapi import Body, Depends, FastAPI, HTTPException, Query, Request
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

import dba_assistant
import query_assistant
from analyzer import candidates
from bandit_agent import BanditAgent, Feedback, Recommendation
from cardinality_analyzer import read_session
from schema_seed import WORKLOAD
from simulator import explain
from typing import Literal
from fastapi.responses import PlainTextResponse
from dba_report import dba_report, markdown
from root_cause import root_cause
from health_score import health_score
from plan_diff import plan_diff
from feedback_analyzer import feedback_summary
from anomaly import detect_ml_anomalies
from budget_optimizer import optimize_budget
from orchestrator import run_cycle
from config_tuner import tune_config
from history import MAX_PAGE_SIZE, history, recent_history
from ml_predictor import MODEL, load_predictor, read_model
from index_auditor import audit_indexes
from write_overhead import write_overhead
from tuner_cli import DSN, analyze

app = FastAPI(title="Autonomous DB Tuner", version="3.8.7")
app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")
templates = Jinja2Templates(directory=Path(__file__).parent / "templates")
FIELDS = ("query_template", "suggested_index", "hypopg_gain_pct",
          "ml_pred_before_ms", "ml_pred_after_ms", "actual_before_ms",
          "actual_after_ms", "actual_gain_pct")


agent = BanditAgent()


@app.post("/assistant/ask")
def assistant_ask(question: str = Body(..., min_length=1, max_length=2000),
                  previous: str | None = Body(None, pattern=r"^[CQ][1-5]$")):
    if not question.strip():
        raise HTTPException(422, "Soru boş olamaz.")
    return dba_assistant.ask(question, previous=previous, dsn=DSN)


@app.post("/agent/recommend")
def agent_recommend(payload: Recommendation):
    return agent.recommend(payload)


@app.post("/agent/feedback")
def agent_feedback(payload: Feedback):
    return {"reward": agent.feedback(payload)}


@app.get("/agent/state")
def agent_state():
    return agent.state()


def connect():
    return psycopg.connect(DSN, autocommit=True, prepare_threshold=None, connect_timeout=5)


def database():
    try:
        with connect() as db:
            yield db
    except psycopg.Error as exc:
        raise HTTPException(503, "PostgreSQL işlemi başarısız.") from exc


@lru_cache(maxsize=1)
def cached_model(modified):
    return read_model()


def model():
    if MODEL.is_file():
        return cached_model(MODEL.stat().st_mtime_ns)


@app.get("/root-cause")
def incidents(db=Depends(database)):
    return root_cause(db)


@app.get("/reports/dba")
def performance_report(format: Literal["json", "markdown"] = "json",
                       days: int = Query(7, ge=1), since: datetime | None = None,
                       until: datetime | None = None, db=Depends(database)):
    try:
        report = dba_report(db, days=days, since=since, until=until)
    except (ValueError, OverflowError) as exc:
        raise HTTPException(422, "Invalid report interval") from exc
    if format == "markdown":
        return PlainTextResponse(markdown(report), media_type="text/markdown")
    return report


@app.get("/health-score")
def database_score(db=Depends(database)):
    return health_score(db)


@app.get("/plan-diff/example")
def example_plans(db=Depends(database)):
    query = WORKLOAD["Q1"]
    with read_session(db):
        after = explain(db, query)
        db.execute("SET LOCAL enable_indexscan = off")
        db.execute("SET LOCAL enable_indexonlyscan = off")
        db.execute("SET LOCAL enable_bitmapscan = off")
        before = explain(db, query)
    return dict(before=before, after=after, candidates=list(candidates(query)))


@app.post("/plan-diff")
def compare_plans(before: dict | list = Body(...), after: dict | list = Body(...)):
    try:
        return plan_diff(before, after)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.get("/health")
def health():
    extensions = {"pg_stat_statements": False, "hypopg": False}
    connected = False
    try:
        with connect() as db:
            connected = True
            for name, probe in (
                ("pg_stat_statements", "SELECT 1 FROM public.pg_stat_statements LIMIT 1"),
                ("hypopg", "SELECT public.hypopg_reset()"),
            ):
                try:
                    db.execute(probe)
                    extensions[name] = True
                except psycopg.Error:
                    pass
    except psycopg.Error:
        connected = False
    bundle = model()
    metadata = getattr(bundle[1], "metadata_", {}) if bundle else {}
    planner = getattr(bundle[1], "planner_model_", None) if bundle else None
    grouped = metadata.get("planner_model", {}).get("GroupKFold", {}) if planner else {}
    return {"groupkfold_mae_ms": grouped.get("mae_ms"), "groupkfold_r2": grouped.get("r2"),
            "connected": connected, "extensions": extensions,
            "best_model": type(planner[1]).__name__ if planner else None}


def exclusive_db(db=Depends(database)):
    if not db.execute("SELECT pg_try_advisory_lock(603006)").fetchone()[0]:
        raise HTTPException(409, "Analiz zaten çalışıyor.")
    return db


@app.get("/audit")
def audit(db=Depends(database)):
    return audit_indexes(db)


@app.post("/write-overhead")
def benchmark_writes(threshold: float = Query(30, ge=0), db=Depends(exclusive_db)):
    return write_overhead(db, threshold)


def require_demo(db):
    if not db.execute("""
        SELECT bool_and(to_regclass('tuner_v03.' || name) IS NOT NULL)
        FROM unnest(ARRAY['customers','products','orders','order_items']) AS t(name)
    """).fetchone()[0]:
        raise HTTPException(409, "Demo schema not initialized; run POST /analyze first")


@app.post("/assistant/recheck")
def assistant_recheck(template: str = Body(..., pattern=r"^[CQ][1-5]$"),
                      candidate: int = Body(..., ge=0, strict=True),
                      db=Depends(exclusive_db)):
    require_demo(db)
    try:
        return query_assistant.recheck(db, template, candidate)
    except ValueError as exc:
        raise HTTPException(422, "Geçersiz indeks adayı.") from exc


@app.post("/orchestrate/run")
def orchestrate(verify: bool = True, budget_bytes: int = Query(5 * 1024**2, ge=0, le=2**40),
                db=Depends(exclusive_db)):
    require_demo(db)
    return run_cycle(db, verify, budget_bytes)


@app.post("/optimize-budget")
def budget(budget_mb: float = Query(5, ge=0, le=1048576), db=Depends(exclusive_db)):
    require_demo(db)
    return optimize_budget(db, budget_mb)


@app.post("/tune-config")
def tune(trials: int = Query(10, ge=1, le=15), db=Depends(exclusive_db)):
    require_demo(db)
    return tune_config(db, trials)


@app.post("/analyze/rewrite")
def rewrite_query(query: str = Body(..., embed=True, min_length=1, max_length=8192),
                  cardinality: bool = False, db=Depends(exclusive_db)):
    try:
        return advise(query, db, cardinality=cardinality)
    except (ValueError, SqlglotError, RecursionError) as exc:
        raise HTTPException(422, "Invalid or unsupported SELECT") from exc


@app.post("/analyze")
def run_analysis(verify: bool = False, db=Depends(exclusive_db)):
    bundle = model()
    args = SimpleNamespace(verify=verify, full=False, predict=bool(bundle))
    rows = analyze(db, args, raw=True, predict=load_predictor(bundle) if bundle else None)
    return [dict(zip(FIELDS, row, strict=True)) for row in rows]


def records(db=Depends(database)):
    return recent_history(db)


@app.get("/history")
def get_history(limit: int = Query(100, ge=1, le=MAX_PAGE_SIZE),
                offset: int = Query(0, ge=0), db=Depends(database)):
    rows = history(db, limit=limit, offset=offset)
    return [dict(zip(("id", "created_at", *FIELDS), row, strict=True)) for row in rows]


@app.get("/feedback/summary")
def feedback(rows=Depends(records)):
    return feedback_summary(rows)


@app.get("/anomalies")
def anomalies(rows=Depends(records)):
    return detect_ml_anomalies(rows)


@app.get("/")
def dashboard(request: Request):
    return templates.TemplateResponse(request=request, name="dashboard.html")


@app.post("/benchmark/concurrency")
def concurrency(workers: int = Query(4, ge=1, le=8),
                iterations: int | None = Query(None, ge=1, le=100000),
                duration: float | None = Query(None, gt=0, le=300),
                db=Depends(exclusive_db)):
    return benchmark(db, connect, workers, iterations, duration)


@app.get("/collector/snapshot")
def collector_snapshot():
    return workload_collector.snapshot()


@app.post("/collector/collect")
def collect_workload(db=Depends(database)):
    return workload_collector.collect(db)
