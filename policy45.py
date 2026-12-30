"""Offline binary actions. No SQL, database connection or execution capability."""
from collections import defaultdict
from math import isfinite, log, sqrt
from random import Random
from statistics import fmean

SEEDS = (17,43,89,137,211)
REFERENCES = ("no_op","random","priority","guarded")
LEARNERS = ("ucb1","epsilon_greedy")
ARM_FIELDS = ("projected_pct","writes","estimated_bytes","plans","columns")
MIN_SUPPORT = 4


def context(r):
    return (r["columns"],r["projected_pct"]>=50,r["writes"]>=32)


def feasible(r, budget):
    return (0<r["estimated_bytes"]<=budget["bytes"] and 0<r["plans"]<=budget["plans"]
            and isfinite(r["projected_pct"]) and 0<=r["writes"]<float("inf"))


def utility(r, arm):
    """Incremental reward. Common planning effort cancels against the no-op."""
    base = r["outcomes"]["-"]
    trial = r["outcomes"][arm]
    read = r["calls"]*(base["ms"]-trial["ms"])
    write = r["calls"]*r["writes"]*(trial["write_ms"]-base["write_ms"])/32
    space = trial["bytes"]/1048576  # one ms per MiB per horizon
    net = read-write-trial["build_ms"]-space
    return max(-1.,min(1.,net/(r["calls"]*base["ms"])))


def feedback(r):
    arm = r["columns"]
    if not {"-",arm}<=r["outcomes"].keys():
        return None
    return utility(r,arm)


def train(rows, budget, method, seed):
    if method not in LEARNERS:
        raise ValueError("Unknown learner")
    state = defaultdict(lambda:[[0,0.],[0,0.]])
    rng = Random(seed)
    for r in rows:
        if r["split"]!="train":
            raise ValueError("Training split required")
        if not feasible(r,budget):
            continue
        arms = state[context(r)]
        n = sum(a[0] for a in arms)
        if n<2:
            action = n
        elif method=="ucb1":
            action = max(range(2),key=lambda i:arms[i][1]/arms[i][0]+sqrt(2*log(n)/arms[i][0]))
        elif rng.random()<.1:
            action = rng.randrange(2)
        else:
            action = int(arms[1][1]>0)
        # Never read the counterfactual or validation/test labels here.
        value = utility(r,r["columns"]) if action else 0.
        arms[action][0] += 1
        arms[action][1] += value
    return dict(state)


def guarded(rows,budget):
    values = [feedback(r) for r in rows if feasible(r,budget) and r["projected_pct"]>=50]
    return len(values)>=10 and fmean(values)>0


def decide(r,budget,method,state,rng,enabled,limits):
    if set(r)!=set(ARM_FIELDS) or method not in REFERENCES+LEARNERS:
        raise ValueError("Invalid decision inputs")
    if not feasible(r,budget):
        return False,"budget"
    if method=="no_op":
        return False,"reference"
    if method=="random":
        return bool(rng.randrange(2)),"reference"
    if method=="priority":
        return True,"reference"
    if method=="guarded":
        return enabled and r["projected_pct"]>=50,"reference"
    if any(not low<=r[k]<=high for k,(low,high) in limits.items()):
        return False,"drift"
    arms = state.get(context(r))
    if not arms or min(a[0] for a in arms)<MIN_SUPPORT:
        return False,"support"
    return arms[1][1]/arms[1][0]>arms[0][1]/arms[0][0],"frozen"


def replay(rows,budget,method,state,seed,enabled,limits):
    rng = Random(seed)
    actions, reasons, rewards, regrets = [],[],[],[]
    violations = 0
    for r in rows:
        choice,why = decide({k:r[k] for k in ARM_FIELDS},budget,method,state,rng,enabled,limits)
        actions.append(int(choice))
        reasons.append(why)
        arm = r["columns"] if choice else "-"
        violations += int(r["plans"]>budget["plans"] or r["outcomes"][arm]["bytes"]>budget["bytes"])
        value = utility(r,arm)
        rewards.append(value)
        other = feedback(r)
        if other is not None:
            regrets.append(max(0,other)-value)
    return dict(actions=actions,reasons=reasons,rewards=rewards,violations=violations,
                reward=fmean(rewards),regret=fmean(regrets) if len(regrets)==len(rows) else None)
