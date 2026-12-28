"""Select hypothetical indexes using exact byte weights."""
import argparse
import json

import psycopg

from workloads.basic import WORKLOAD
from portfolio import choose
from simulator import simulate_combined, simulate_options, optimization_session
from db_settings import DSN, DatabaseSettings


def knapsack(items, capacity):
    # Sparse states avoid allocating an array for every byte of the budget.
    states = {0: (0.0, [])}
    for item in items:
        for used, (value, selected) in list(states.items()):
            weight = used + item["size_bytes"]
            score = value + item.get("weighted_gain", item["cost_drop"])
            if weight <= capacity and score > states.get(weight, (0,))[0]:
                states[weight] = score, selected + [item]
        # A more expensive state with no extra benefit cannot win.
        best = -1
        for weight in sorted(states):
            if states[weight][0] <= best:
                del states[weight]
            else:
                best = states[weight][0]
    used = max(states, key=lambda w: (states[w][0], -w))
    value, selected = states[used]
    return {"used_bytes": used, "objective": value, "selected": selected}


def plan_budget(db, queries, capacity, weights=None):
    queries = tuple(queries)
    with optimization_session(db):
        db.execute("SET TRANSACTION READ ONLY")
        db.execute("SET LOCAL search_path = pg_catalog, tuner_v03, pg_temp")
        options = list(simulate_options(db, queries))
        items = [item for _, item in options]
        if weights is not None:
            # Observed interval time already includes calls. Scale by relative gain.
            for item in items:
                item["weighted_gain"] = sum(w * pct / 100 for w, pct in
                                            zip(weights, item["query_gains"], strict=True))
            items.sort(key=lambda i: i["weighted_gain"], reverse=True)
        else:
            items.sort(key=lambda i: i["cost_drop"], reverse=True)
        def joint_score(group):
            if len(group) == 1:
                return group[0].get("weighted_gain", group[0]["cost_drop"])
            result = simulate_combined(db, queries, group)
            if weights is None:
                return result["combined_cost_drop"]
            return sum(w * pct / 100 for w, pct in zip(weights, result["joint_gains"], strict=True))

        solution = choose(items, capacity, joint_score, max_evaluations=48)
        combined = simulate_combined(db, queries, solution["selected"])
    specs = {item["index"]: spec for spec, item in options}
    return dict(candidates=items, **solution, **combined,
                total_cost_drop=combined["combined_cost_drop"]), specs


def optimize_budget(db, budget_mb=5):
    if not 0 <= budget_mb <= 1048576:
        raise ValueError("Invalid budget")
    report, _ = plan_budget(db, WORKLOAD.values(), int(budget_mb * 1024**2))
    return dict(budget_mb=budget_mb, **report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--budget-mb", type=float, default=5)
    with DatabaseSettings(DSN).connect() as db:
        print(json.dumps(optimize_budget(db, parser.parse_args().budget_mb), indent=2))
