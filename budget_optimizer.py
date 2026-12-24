"""Select hypothetical indexes using exact byte weights."""
import argparse
import json

import psycopg
from psycopg import sql

from analyzer import candidates
from schema_seed import WORKLOAD
from simulator import explain, index_target, optimization_session
from tuner_cli import DSN


def knapsack(items, capacity):
    # Sparse states avoid allocating an array for every byte of the budget.
    states = {0: (0.0, [])}
    for item in items:
        for used, (value, selected) in list(states.items()):
            weight = used + item["size_bytes"]
            score = value + item["cost_drop"]
            if weight <= capacity and score > states.get(weight, (0,))[0]:
                states[weight] = score, selected + [item]
    used = max(states, key=lambda w: (states[w][0], -w))
    value, selected = states[used]
    return {"used_bytes": used, "total_cost_drop": value, "selected": selected}


def optimize_budget(db, budget_mb=5):
    if not 0 <= budget_mb <= 1048576:
        raise ValueError("Geçersiz disk bütçesi")
    items = []
    targets = dict.fromkeys(pair for q in WORKLOAD.values() for pair in candidates(q))
    with optimization_session(db):
        db.execute("SELECT public.hypopg_reset()")

        def cost():
            return sum(explain(db, q)["Total Cost"] for q in WORKLOAD.values())

        baseline = cost()
        for table, columns in targets:
            ddl = sql.SQL("CREATE INDEX ON {}").format(index_target(table, columns))
            try:
                oid = db.execute("SELECT indexrelid FROM public.hypopg_create_index(%s)",
                                 (ddl.as_string(db),)).fetchone()[0]
                size = db.execute("SELECT public.hypopg_relation_size(%s::oid)", (oid,)).fetchone()[0]
                if not size or size < 0:
                    raise ValueError("HypoPG indeks boyutunu hesaplayamadı.")
                items.append({"index": f"{table} ({', '.join(columns)})",
                              "size_bytes": size, "cost_drop": round(baseline - cost(), 2)})
            finally:
                db.execute("SELECT public.hypopg_reset()")
    return {"budget_mb": budget_mb, "candidates": items,
            **knapsack(items, int(budget_mb * 1024**2))}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--budget-mb", type=float, default=5)
    with psycopg.connect(DSN, autocommit=True, prepare_threshold=None, connect_timeout=5) as db:
        print(json.dumps(optimize_budget(db, parser.parse_args().budget_mb), indent=2))
