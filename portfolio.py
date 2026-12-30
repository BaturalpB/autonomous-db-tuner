"""Budgeting by joint cost, with an explicit bound on oracle evaluations."""
from itertools import combinations
from math import isfinite


def pair_ranking(available,items,capacity,scores):
    """Second-order approximation only orders proposals. Never return its score."""
    singles = {i:scores[i,][0] for i in available}
    interactions = {pair:score[0]-sum(singles[i] for i in pair)
                    for pair,score in scores.items() if len(pair)==2}
    ranked = []
    for length in range(3,len(available)+1):
        for ids in combinations(available,length):
            size = sum(items[i]["size_bytes"] for i in ids)
            if size<=capacity:
                # Unmeasured interactions are neutral for ranking only.
                prediction = sum(singles[i] for i in ids) + sum(
                    interactions.get(pair,0.) for pair in combinations(ids,2))
                ranked.append((-prediction,size,ids))
    ranked.sort()
    return ranked


def explore_triples(ranked, remaining, trial):
    """Diversify when sampled pairs are additive. Bound work to <=10 items."""
    pool = [(row, set(combinations(row[2],3))) for row in ranked]
    seen, residuals = set(), {}
    novelty = max(0.,-ranked[0][0])/10 if ranked else 0.
    for _ in range(min(len(pool),remaining)):
        def priority(index):
            (negative,_,_), triples = pool[index]
            # A measured excess is a noisy hint, not a valid profit bound.
            return (sum(residuals.get(k,0.) for k in triples)
                    + novelty*len(triples-seen) - negative)
        i = max(range(len(pool)),key=priority)
        (negative,_,ids), triples = pool.pop(i)
        residual = trial(ids)[0]+negative
        seen.update(triples)
        for key in triples:
            residuals[key] = min(residuals.get(key,residual),residual)


def choose(items, capacity, evaluate, *, exact_limit=6, max_evaluations=96):
    if type(capacity) is not int or capacity < 0 or not 0 <= exact_limit <= 8:
        raise ValueError("Invalid capacity or search bound")
    if type(max_evaluations) is not int or max_evaluations<1:
        raise ValueError("Invalid evaluation budget")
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

    strategy = "exact" if exact else "marginal_pairs"
    if exact:
        for length in range(1, len(available) + 1):
            for combo in combinations(available, length):
                trial(combo)
    else:
        # Reserve room to explore longer plans. With a tight oracle
        # budget, evaluating every pair could stop the search at depth 2.
        n = len(available)
        pair_first = n*(n+1)//2+3*n<=max_evaluations
        if not pair_first:
            current = ()
            while len(scores)<=max_evaluations:
                options = []
                for i in available:
                    if i in current:
                        continue
                    score = trial((*current,i))
                    if score and score[0]>scores[current][0]:
                        gain = score[0]-scores[current][0]
                        options.append((gain/items[i]["size_bytes"],gain,i))
                if not options:
                    break
                current = tuple(sorted((*current,max(options)[2])))
        else:
            for i in available:
                trial((i,))
        pairs = list(combinations(available,2)) if pair_first and n<=10 else ()
        explore = False
        # Test two neighbours in each direction before paying for every pair.
        if pairs and len(pairs)>2*n and (1<<n)-1>max_evaluations:
            ring = {tuple(sorted((i,available[(j+step)%n])))
                    for j,i in enumerate(available) for step in (1,2)}
            for pair in sorted(ring):
                trial(pair)
            explore = (len(scores)-1>=3*n and all(
                scores[i,j][0]==scores[i,][0]+scores[j,][0] for i,j in ring))
        if not explore:
            for pair in combinations(available,2):
                if len(scores)>max_evaluations:
                    break
                trial(pair)
        if pair_first and n<=12:
            # Bound CPU as well as planner calls. Preserve a local search reserve.
            ranked = pair_ranking(available,items,capacity,scores)
            remaining = max_evaluations-(len(scores)-1)
            if explore:
                explore_triples(ranked,remaining,trial)
                for pair in pairs:
                    trial(pair)
                strategy = "triple_probe"
            else:
                proposals = remaining if len(ranked)<=remaining else remaining*3//4
                for _,_,group in ranked[:proposals]:
                    trial(group)
                strategy = "pair_ranked"
        frontier = {(),best}
        while frontier and len(scores)<=max_evaluations:
            gains = {}
            for current in sorted(frontier):
                for i in available:
                    if i in current:
                        continue
                    child = tuple(sorted((*current,i)))
                    score = trial(child)
                    if score and score[0]>scores[current][0]:
                        density = (score[0]-scores[current][0])/items[i]["size_bytes"]
                        gains[child] = max(density,gains.get(child,0))
            if not gains:
                break
            frontier = {max(gains,key=gains.get),max(gains,key=scores.get)}
        # Spend any remaining budget on local replacements, including a
        # deletion when two indexes overlap and one has become redundant.
        while best and len(scores)<=max_evaluations:
            previous = best
            for drop in previous:
                rest = tuple(i for i in previous if i!=drop)
                trial(rest)
                for add in available:
                    if add not in previous:
                        trial((*rest,add))
            if previous==best:
                break
    return dict(selected=[items[i] for i in best], used_bytes=-scores[best][1],
                objective=scores[best][0], strategy=strategy,
                evaluations=len(scores)-1)
