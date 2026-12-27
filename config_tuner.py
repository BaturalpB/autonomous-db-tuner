"""Small, serial search over transaction-local PostgreSQL settings."""
from itertools import product
from random import Random
from statistics import mean

from psycopg import sql

from workloads.basic import WORKLOAD
from simulator import optimization_session, runtime

try:
    import optuna
except ImportError:
    optuna = None

STARTUP = 5
TPE_BUDGET = STARTUP + 3

SPACE = {"work_mem": ["2MB", "4MB", "8MB", "16MB"],
         "random_page_cost": [1.1, 1.5, 2.0, 4.0],
         "effective_cache_size": ["512MB", "1GB", "2GB"]}


def tune_config(db, trials=10, *, queries=None, strategy="tpe", seed=42):
    if strategy not in ("tpe", "random"):
        raise ValueError("Unknown search strategy")
    use_tpe = strategy == "tpe" and optuna is not None
    workload = tuple(WORKLOAD.values() if queries is None else queries)
    if not 1 <= trials <= 15:
        raise ValueError("Deneme sayısı 1–15 olmalı.")

    def measure(params):
        for key, value in params.items():
            db.execute(sql.SQL("SET LOCAL {} = {}").format(sql.Identifier(key), sql.Literal(value)))
        return mean(runtime(db, q) for q in workload)

    with optimization_session(db):
        baseline = measure({})
        if use_tpe:
            def objective(trial):
                return measure({k: trial.suggest_categorical(k, v) for k, v in SPACE.items()})

            study = optuna.create_study(direction="minimize",
                                        sampler=optuna.samplers.TPESampler(seed=seed, n_startup_trials=STARTUP))
            study.optimize(objective, n_trials=trials, n_jobs=1)
            best, params = study.best_value, study.best_params
        else:
            sample = Random(seed).sample(list(product(*SPACE.values())), trials)
            configs = [dict(zip(SPACE, values)) for values in sample]
            best, params = min(((measure(c), c) for c in configs), key=lambda pair: pair[0])
    return {"method": "optuna" if use_tpe else "random", "trials": trials,
            "tpe_trials": max(0, trials - STARTUP) if use_tpe else 0,
            "baseline_ms": baseline, "best_ms": best, "best_config": params}
