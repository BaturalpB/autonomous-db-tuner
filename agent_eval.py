"""Controlled action replay for v3.8.1. No application policy or history writes."""
import argparse
import json
from pathlib import Path
from random import Random
from statistics import fmean
from tempfile import TemporaryDirectory
from uuid import uuid4

import psycopg
from dotenv import dotenv_values
from psycopg import sql

from bandit_agent import BanditAgent, Context, Feedback, Recommendation
from config_tuner import TPE_BUDGET
from orchestrator import verify_action
from demo.seed import seed
from workloads.basic import WORKLOAD
from simulator import explain, index_options, optimization_session

BUDGET = 5 * 1024**2
METHODS = ("no_op", "random", "priority", "ucb1", "epsilon_greedy")


def collect():
    name = "eval_" + uuid4().hex
    params = dict(host="127.0.0.1", user="tuner", autocommit=True, prepare_threshold=None,
                  password=dotenv_values(Path(__file__).with_name(".env"))["POSTGRES_PASSWORD"])
    rows = []
    rng = Random(42)
    with psycopg.connect(dbname="tunerdb", **params) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        try:
            with psycopg.connect(dbname=name, **params) as db:
                db.execute("SET search_path=tuner_v03,public")
                seed(db)
                for cycle in range(6):
                    for label in ("Q1", "Q3", "Q5"):
                        query = WORKLOAD[label]
                        spec = next(index_options(query))
                        ctx = Context(source="demo", template=label, cost=explain(db, query)["Total Cost"],
                                      index_type=spec.kind,
                                      column_count_bucket="1" if spec.column_count == 1 else "2+")
                        actions = ctx.available()
                        rng.shuffle(actions)
                        observations = {}
                        for action in actions:
                            with optimization_session(db):
                                m = verify_action(db, action, query, None, spec, BUDGET, config_trials=TPE_BUDGET)
                            observations[action] = dict(before_ms=m["before_ms"], after_ms=m["after_ms"],
                                storage_penalty=m["storage_bytes"]/BUDGET,
                                write_overhead_penalty=min(1, m["write_overhead"]))
                        rows.append(dict(cycle=cycle, context=ctx.model_dump(), outcomes=observations))
        finally:
            admin.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(name)))
    return rows


def score(ctx, action, outcomes):
    arms = ctx.available()
    if action not in arms:
        raise ValueError("Unavailable action")
    obs = {a: Feedback(context=ctx, action=a, **outcomes[a]) for a in arms if a in outcomes}
    if action not in obs:
        raise ValueError("Selected outcome missing")
    selected = obs[action]
    gap = None
    if len(obs) == len(arms):
        gap = max(o.reward() for o in obs.values()) - selected.reward()
    return selected, gap


def replay(rows, method, rng_seed):
    rng = Random(rng_seed)
    train = [r for r in rows if r["cycle"] < 4]
    holdout = [r for r in rows if r["cycle"] >= 4]
    if not train or not holdout or method not in METHODS:
        raise ValueError("Expected known policy and both data splits")
    result = []
    with TemporaryDirectory() as tmp:
        agent = BanditAgent(Path(tmp) / "evaluation.db")
        for epoch in range(9):
            frozen = epoch == 8
            steps = []
            choices = []
            for row in holdout if frozen else train:
                ctx = Context(**row["context"])
                arms = ctx.available()
                if method == "no_op":
                    action = "no_op"
                elif method == "priority":
                    action = arms[0]
                elif method == "random":
                    action = rng.choice(arms)
                else:
                    request = Recommendation(context=ctx, strategy=method, seed=rng_seed)
                    action = agent.recommend(request)["action"]
                selected, gap = score(ctx, action, row["outcomes"])
                if not frozen and method in ("ucb1", "epsilon_greedy"):
                    agent.feedback(selected)
                steps.append((selected.reward(), gap))
                choices.append(action)
            result.append(dict(split="holdout" if frozen else "train", n=len(steps), actions=choices,
                               reward=fmean(r for r, _ in steps),
                               positive_rate=fmean(r > 0 for r, _ in steps),
                               regret=None if any(g is None for _, g in steps)
                               else fmean(g for _, g in steps)))
    return result


def evaluate(rows):
    return {method: [replay(rows, method, s) for s in (7, 42, 101)] for method in METHODS}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--collect", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    path = args.output or Path(__file__).with_name("agent-v381.json")
    rows = collect() if args.collect else json.loads(path.read_text())["rows"]
    results = evaluate(rows)
    if args.collect:
        path.write_text(json.dumps(dict(rows=rows, results=results), indent=2, allow_nan=False))
    for name, runs in results.items():
        print(name, [round(fmean(run[i]["reward"] for run in runs), 4) for i in (0, 7, 8)],
              "holdout regret", None if any(run[-1]["regret"] is None for run in runs)
              else round(fmean(run[-1]["regret"] for run in runs), 4))
