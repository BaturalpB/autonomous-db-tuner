"""Persistence ports. Each event is committed before delivery to the policy."""
from typing import Protocol

from psycopg.types.json import Jsonb
import history
from bandit_agent import Feedback, Recommendation


class PolicyRepository(Protocol):
    def recommend(self, request: Recommendation) -> dict: ...
    def feedback(self, observation: Feedback, *, event_id: str) -> float: ...


class EventRepository(Protocol):
    def append(self, label, description, metrics, event) -> int: ...
    def pending(self) -> list: ...
    def acknowledge(self, ident, event_id) -> None: ...
    def quarantine(self, ident, event) -> None: ...


class PostgresEvents:
    def __init__(self, db):
        self.db = db

    def append(self, label, description, metrics, event):
        with self.db.transaction():
            history.ensure_history(self.db)
            return history.record(self.db, label, description, metrics, cycle=event)

    def pending(self):
        return history.pending_policy(self.db)

    def acknowledge(self, ident, event_id):
        history.acknowledge_policy(self.db, ident, event_id)

    def quarantine(self, ident, event):
        updated = self.db.execute("""UPDATE public.tuning_history
            SET cycle_metrics = cycle_metrics || '{"policy_status":"invalid"}'::jsonb
            WHERE id=%s AND cycle_metrics=%s""", (ident, Jsonb(event)))
        if updated.rowcount != 1:
            raise ValueError("Policy event changed during quarantine")
