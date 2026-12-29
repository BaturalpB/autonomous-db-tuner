"""Frozen four-profile paired experiment. Run only on a disposable, idle cluster."""
from contextlib import ExitStack
import json
import os
from pathlib import Path
from statistics import fmean
from tempfile import TemporaryDirectory
from time import monotonic

import psycopg

from bandit_agent import BanditAgent, MixedContext, PriorWindow
from decision_budget import Limits
from demo.seed import seed
from mixed_bench import measurement, phase, PROFILES
from shadow import review_mixed
from tools.release41 import fixture

LIMITS = Limits(wal_per_write=400,wal_per_second=200000,write_p95_ms=25,
                min_tps=200,index_bytes=5*1024**2)
SCENARIOS = (*PROFILES, "shift")


def collect(dsn, pairs, batches):
    rows = []
    with fixture(dsn,"sales") as (_,_,db,_), ExitStack() as stack:
        workers = [stack.enter_context(psycopg.connect(dsn,dbname=db.info.dbname,autocommit=True,
                                                       prepare_threshold=None)) for _ in range(4)]
        for conn in [db,*workers]:
            conn.execute("SET search_path=tuner_v03,public")
            conn.execute("SET statement_timeout='30s'")
            conn.execute("SET synchronous_commit=on")
        seed(db)
        start = monotonic()
        for i in range(pairs):
            for profile in SCENARIOS:
                begin = monotonic()-start
                previous = phase(db,workers,"read_heavy" if profile=="shift" else profile,
                                 10000+len(rows),False)
                size,ratio = db.execute("""SELECT pg_relation_size('bench'),
                    count(*) FILTER (WHERE status='paid' AND customer_id BETWEEN 1 AND 500)
                    / (500.0 * count(*)) FROM bench""").fetchone()
                prior = PriorWindow(write_ratio=previous["write_ms"]["n"]/previous["all_ms"]["n"],
                                    selectivity=float(ratio),table_bytes=size,
                                    remaining_bytes=LIMITS.index_bytes-previous["index_bytes"])
                split = monotonic()-start
                pair = [phase(db,workers,profile,i,indexed,batches=batches)
                        for indexed in (bool(i%2),not i%2)]
                a,b = sorted(pair,key=lambda x:x["indexed"])
                rows.append(dict(profile=profile,trial=i,seconds=[begin,split,monotonic()-start],
                                 prior=prior.model_dump(),prior_run=previous,pair=pair,
                                 review=review_mixed(a,b,LIMITS)))
    return rows


def replay(rows, split=4):
    if (len({r["pair"][0]["workload"] for r in rows})!=len(rows)
            or any(a["seconds"][2]>b["seconds"][0] for a,b in zip(rows,rows[1:]))):
        raise ValueError("Overlapping decision windows")
    train, held = rows[:split*len(SCENARIOS)], rows[split*len(SCENARIOS):]
    if not held or any(r["trial"]>=split for r in train) or any(r["trial"]<split for r in held):
        raise ValueError("Invalid split")
    results = {}
    for omit in (False,True):
        def context(row):
            return MixedContext(prior=PriorWindow(**row["prior"]),limits=LIMITS,omit_write=omit)
        with TemporaryDirectory() as temp:
            policy = BanditAgent(Path(temp)/"trial.db")
            for r in train:
                a,b = sorted(r["pair"],key=lambda x:x["indexed"])
                policy.learn_mixed(context(r),measurement(a),measurement(b))
            outcomes = []
            for r in held:
                choice = policy.choose_mixed(context(r))
                selected = choice["action"]=="add_index"
                score = r["review"]["reward"]
                outcomes.append(dict(**choice,workload=r["pair"][0]["workload"],
                                     blocked=selected and bool(r["review"]["reasons"]),
                                     reward=score if selected else 0))
            results["without_writes" if omit else "full"] = dict(
                reward=fmean(x["reward"] for x in outcomes),decisions=outcomes,
                vetoes=sum(x["blocked"] for x in outcomes))
    return dict(train=len(train),held=len(held),**results,no_op=0,
                priority=fmean(r["review"]["reward"] for r in held),
                contribution=results["full"]["reward"]-results["without_writes"]["reward"])


def run(dsn, pairs=8, batches=6):
    rows = collect(dsn,pairs,batches)
    return dict(limits=LIMITS.model_dump(),batches=batches,rows=rows,replay=replay(rows),
                passed=pairs>=8 and pairs%2==0 and batches>=5 and all(
                    r["review"]["reward"] is not None and
                    [w["indexed"] for w in r["pair"]]==[bool(r["trial"]%2),not r["trial"]%2]
                    and all(w["all_ms"]["n"]==400*batches for w in r["pair"]) for r in rows))


if __name__=="__main__":
    result = run(os.environ["LAB_A"])
    print(json.dumps(result,indent=2,allow_nan=False))
    raise SystemExit(0 if result["passed"] else 1)
