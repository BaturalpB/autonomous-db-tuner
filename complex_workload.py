"""Complex commerce reports for verification and concurrent replay."""

from functools import partial

from analyzer import candidates
from history import ensure_history, record
from demo.seed import seed
from simulator import simulate
from workloads.complex import WORKLOAD


def evaluate(db, workload, verify, predict=None, raw=False):
    rows = []
    # Replay known literals because pg_stat_statements replaces them with $n.
    for label, query in workload.items():
        for table, columns in candidates(query):
            index = f"{table} ({', '.join(columns)})"
            save = partial(record, db, label, index) if verify else None
            metrics = simulate(db, query, table, columns, verify, predict, save, raw=raw)
            rows.append([label, index, *metrics])
    return rows


def run_complex(db, full=False, predict=False):
    db.execute("SET search_path = tuner_v03, public")
    db.execute("SET statement_timeout = '60s'")
    db.execute("SET lock_timeout = '5s'")
    seed(db, full)
    ensure_history(db)
    model = None
    if predict:
        from ml_predictor import load_predictor
        model = load_predictor()
    return evaluate(db, WORKLOAD, True, model)
