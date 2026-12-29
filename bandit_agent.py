"""v3.5 tabular contextual bandit. Each context has independent arm estimates."""
import math
import random
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Literal, get_args

from pydantic import BaseModel, ConfigDict, Field
from sqlglot.errors import SqlglotError

from analyzer import candidates
from decision_budget import Contract, Limits, Window, assess
from config_tuner import SPACE
from feedback_analyzer import feedback_summary
from rewrite_advisor import inspect_query, parse_query
from workloads.catalog import QUERIES

LABELS = {sql: label for label, sql in QUERIES.items()}

Action = Literal["add_index", "rewrite_query", "tune_config", "analyze_stats", "no_op"]
ACTIONS = get_args(Action)
Strategy = Literal["ucb1", "epsilon_greedy"]
POLICY = Path(__file__).with_name("data") / "bandit.sqlite3"


class Inputs(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Context(Inputs):
    source: Literal["demo", "pg_stat_statements"] | None = None
    query_type: Literal["select", "insert", "update", "delete", "mixed"] = "select"
    cost: float | None = Field(default=None, ge=0)
    template: str | None = None
    cardinality_error: bool = False
    rewrite_candidate: bool = False
    index_candidate: bool = True
    index_type: Literal["none", "btree", "partial", "covering", "brin", "expression"] = "none"
    column_count_bucket: Literal["0", "1", "2+"] = "0"
    budget_ratio_bucket: Literal["low", "medium", "high"] = "low"

    @classmethod
    def from_query(cls, query, cost):
        issues, alternative = inspect_query(parse_query(query))
        return cls(cost=cost, template=LABELS.get(query),
                   rewrite_candidate=bool(issues or alternative),
                   index_candidate=any(candidates(query)))

    def key(self):
        bucket = ("unknown" if self.cost is None else "high" if self.cost >= 1000
                  else "medium" if self.cost >= 100 else "low")
        if self.template:
            bucket += ":" + self.template
        prefix = self.source + ":" if self.source else ""
        base = (f"{prefix}{self.query_type}:{bucket}:{int(self.cardinality_error)}:"
                f"{int(self.rewrite_candidate)}:{int(self.index_candidate)}")
        design = (self.index_type, self.column_count_bucket, self.budget_ratio_bucket)
        # Legacy observations without design information keep their original arm.
        return base if design == ("none", "0", "low") else base + ":" + ":".join(design)

    def available(self):
        # Domain priority breaks ties, including the first untried UCB arm.
        arms = []
        if self.cardinality_error:
            arms.append("analyze_stats")
        if self.rewrite_candidate:
            arms.append("rewrite_query")
        if self.index_candidate and self.query_type != "insert":
            arms.append("add_index")
        arms.extend(["tune_config", "no_op"] if self.cost is not None and self.cost >= 1000 else ["no_op", "tune_config"])
        return arms


class PriorWindow(Contract):
    write_ratio: float = Field(ge=0,le=1)
    selectivity: float = Field(ge=0,le=1)
    table_bytes: int = Field(gt=0)
    remaining_bytes: int = Field(ge=0)


class MixedContext(Contract):
    """Offline only. Separate feature and reward vocabulary from legacy API."""
    prior: PriorWindow
    limits: Limits
    omit_write: bool = False

    def key(self):
        w = self.prior
        writes = "-" if self.omit_write else str(int(w.write_ratio*4))
        return "/".join(("context-43.1",self.limits.key(),writes,
                         str(int(w.selectivity*100)),str(w.table_bytes.bit_length()),
                         str(w.remaining_bytes.bit_length())))


class Recommendation(Inputs):
    context: Context
    strategy: Strategy = "ucb1"
    epsilon: float = Field(default=0.1, ge=0, le=1)
    seed: int = 42


class Feedback(Inputs):
    context: Context
    action: Action
    before_ms: float = Field(gt=0)
    after_ms: float = Field(ge=0)
    storage_penalty: float = Field(default=0, ge=0, le=1)
    write_overhead_penalty: float = Field(default=0, ge=0, le=1)
    workload_weight: float = Field(default=1.0, ge=0.5, le=2.0)

    def reward(self):
        gain = self.workload_weight * (1 - self.after_ms / self.before_ms)
        return max(-1.0, min(1.0, gain - self.storage_penalty - self.write_overhead_penalty))


class BanditAgent:
    def __init__(self, path=None):
        self.path = POLICY if path is None else Path(path)

    @contextmanager
    def store(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=10)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE TABLE IF NOT EXISTS arms (
                context TEXT, action TEXT, n INTEGER, mean REAL,
                PRIMARY KEY(context, action))""")
            columns = [c[1] for c in db.execute("PRAGMA table_info(imported)")]
            if columns == ["id"]:
                # Legacy IDs have no source or timestamp. Preserve them for audit.
                db.execute("ALTER TABLE imported RENAME TO imported_legacy")
            db.execute("""CREATE TABLE IF NOT EXISTS imported (
                db_id TEXT NOT NULL, id INTEGER NOT NULL, created_at TEXT NOT NULL,
                PRIMARY KEY(db_id, id, created_at))""")
            db.execute("""CREATE TABLE IF NOT EXISTS policy_events (
                event_id TEXT PRIMARY KEY, source TEXT NOT NULL)""")
            yield db

    @staticmethod
    def update(db, observation):
        reward = observation.reward()
        # Running means are the weights for one-hot context features.
        db.execute("""INSERT INTO arms VALUES (?, ?, 1, ?)
            ON CONFLICT(context, action) DO UPDATE SET
            n=n+1, mean=mean+(excluded.mean-mean)/(n+1)""",
                   (observation.context.key(), observation.action, reward))
        return reward

    def feedback(self, observation: Feedback, *, event_id=None):
        with self.store() as db:
            if event_id is not None:
                inserted = db.execute("""INSERT INTO policy_events VALUES (?, ?)
                    ON CONFLICT(event_id) DO NOTHING""", (event_id, observation.context.source))
                if not inserted.rowcount:
                    return observation.reward()
            return self.update(db, observation)

    def state(self):
        arms = {a: {"count": 0, "mean_reward": 0.0, "context_weights": {}} for a in ACTIONS}
        with self.store() as db:
            for key, action, n, mean in db.execute("SELECT * FROM arms"):
                arm = arms[action]
                arm["count"] += n
                arm["mean_reward"] += n * mean
                arm["context_weights"][key] = {"count": n, "weight": mean}
        for arm in arms.values():
            arm["mean_reward"] /= max(1, arm["count"])
        return {"arms": arms}

    def recommend(self, request: Recommendation):
        ctx = request.context
        arms = ctx.available()
        with self.store() as db:
            stats = {a: (n, mean) for a, n, mean in db.execute(
                "SELECT action,n,mean FROM arms WHERE context=?", (ctx.key(),))}
        total = sum(stats.get(a, (0, 0))[0] for a in arms)
        rng = random.Random(request.seed + total)
        if request.strategy == "ucb1":
            def score(action):
                n, mean = stats.get(action, (0, 0))
                # UCB1 assumes rewards scaled to [0,1].
                return (mean + 1) / 2 + math.sqrt(2 * math.log(total) / n) if n else math.inf

            chosen = max(arms, key=score)
            reason = "UCB1" if chosen in stats else "UCB1 ilk deneme"
        elif rng.random() < request.epsilon:
            chosen = rng.choice(arms)
            reason = "Epsilon keşfi"
        else:
            chosen = max(arms, key=lambda a: stats.get(a, (0, 0))[1])
            reason = "En yüksek tahmini ödül"
        n, mean = stats.get(chosen, (0, 0))
        reason += f" · {ctx.key()} · {n} gözlem, ortalama {mean:.3f} · güven n/(n+5)"
        if chosen == "tune_config":
            reason += " · " + ", ".join(SPACE)
        return {"action": chosen, "confidence": n / (n + 5), "reason": reason,
                "context": ctx.model_dump(), "mean_reward": mean}

    @staticmethod
    def mixed_table(db):
        db.execute("""CREATE TABLE IF NOT EXISTS mixed_events (
            context TEXT NOT NULL, workload TEXT NOT NULL, reward REAL NOT NULL,
            breakdown TEXT NOT NULL, PRIMARY KEY(context,workload))""")

    def learn_mixed(self, ctx: MixedContext, before: Window, after: Window):
        import json
        if ctx.prior.remaining_bytes < ctx.limits.index_bytes:
            raise ValueError("Capacity below profile budget")
        result = assess(before,after,ctx.limits)
        with self.store() as db:
            self.mixed_table(db)
            db.execute("""INSERT INTO mixed_events VALUES (?,?,?,?)
                ON CONFLICT(context,workload) DO NOTHING""",
                       (ctx.key(),before.workload,result["reward"],json.dumps(result)))
        return result

    def choose_mixed(self, ctx: MixedContext):
        # Greedy replay of paired rewards. No-op is observed by construction (zero).
        with self.store() as db:
            self.mixed_table(db)
            # SQLite AVG accumulation varies across builds. Replay the persisted
            # doubles with the same compensated sum and order on every platform.
            rewards = [r for r, in db.execute(
                "SELECT reward FROM mixed_events WHERE context=? ORDER BY workload",(ctx.key(),))]
        n = len(rewards)
        mean = math.fsum(rewards)/n if n else None
        use = n>=4 and mean>0 and ctx.prior.remaining_bytes>=ctx.limits.index_bytes
        return dict(action="add_index" if use else "no_op", support=n, mean=mean, applied=False)

    def warm_start(self, rows, *, db_id="local", costs=None):
        """Import verified indexes once per source and measurement. Unmeasured penalties default to zero."""
        added = []
        with self.store() as db:
            for row in sorted(rows, key=lambda r: r[0]):
                if row[3].startswith("cycle:"):
                    continue
                identity = (db_id, row[0], str(row[1]))
                if db.execute("SELECT 1 FROM imported WHERE db_id=? AND id=? AND created_at=?",
                              identity).fetchone():
                    continue
                try:
                    query = QUERIES.get(row[2], row[2])
                    # Offline legacy rows have no planner cost. Keep them out of low.
                    ctx = Context.from_query(query, (costs or {}).get(LABELS.get(query)))
                except (SqlglotError, ValueError):
                    continue
                try:
                    observation = Feedback(context=ctx, action="add_index",
                                           before_ms=row[7], after_ms=row[8])
                except ValueError:
                    continue
                self.update(db, observation)
                db.execute("INSERT INTO imported VALUES (?, ?, ?)", identity)
                added.append(row)
        return feedback_summary(added)
