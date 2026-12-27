"""Shared demo analysis, independent of presentation code."""
from domain import AnalysisOptions
from complex_workload import evaluate
from history import ensure_history
from demo.seed import seed
from workloads.basic import WORKLOAD, run_workload


def analyze(db, args, *, raw=False, predict=None):
    options = AnalysisOptions.from_args(args)
    db.execute("SET statement_timeout = '60s'")
    db.execute("SET lock_timeout = '5s'")
    db.execute("SELECT 1 FROM public.pg_stat_statements LIMIT 1")
    db.execute("SELECT public.hypopg_reset()")
    db.execute("SET search_path = tuner_v03, public")
    if options.predict and predict is None:
        from ml_predictor import load_predictor
        predict = load_predictor()
    if options.verify:
        ensure_history(db)
    seed(db, options.full)
    run_workload(db)
    return evaluate(db, WORKLOAD, options.verify, predict, raw)
