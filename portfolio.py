"""Budgeting by joint cost, with an explicit bound on oracle evaluations."""
from itertools import combinations
from math import isfinite


def choose(items, capacity, evaluate, *, exact_limit=6, max_evaluations=96):
    if type(capacity) is not int or capacity < 0 or not 0 <= exact_limit <= 8:
        raise ValueError("Invalid capacity or search bound")
    if any(type(x["size_bytes"]) is not int or x["size_bytes"] <= 0 for x in items):
        raise ValueError("Invalid candidate size")
    if len({x["index"] for x in items}) != len(items):
        raise ValueError("Duplicate index")
    available = tuple(i for i, x in enumerate(items) if x["size_bytes"] <= capacity)
    exact = len(available) <= exact_limit
    scores = {(): (0.0, 0)}
    best = ()

    def trial(ids):
        nonlocal best
        ids = tuple(sorted(ids))
        if ids in scores:
            return scores[ids]
        size = sum(items[i]["size_bytes"] for i in ids)
        if size > capacity or (not exact and len(scores) > max_evaluations):
            return None
        value = evaluate([items[i] for i in ids])
        if not isfinite(value):
            raise ValueError("Invalid joint score")
        scores[ids] = value, -size
        if scores[ids] > scores[best]:
            best = ids
        return scores[ids]

    if exact:
        for length in range(1, len(available) + 1):
            for combo in combinations(available, length):
                trial(combo)
    else:
        current = ()
        while len(scores) <= max_evaluations:
            options = []
            for i in available:
                if i in current:
                    continue
                score = trial((*current, i))
                if score and score[0] > scores[current][0]:
                    marginal = score[0] - scores[current][0]
                    options.append((marginal / items[i]["size_bytes"], marginal, i))
            if not options:
                break
            current = tuple(sorted((*current, max(options)[2])))
    return dict(selected=[items[i] for i in best], used_bytes=-scores[best][1],
                objective=scores[best][0], strategy="exact" if exact else "marginal",
                evaluations=len(scores)-1)
