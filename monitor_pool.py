"""Operator-defined targets and a shared process-wide budget for monitoring."""
from contextlib import contextmanager
import json
import os
import re
from threading import BoundedSemaphore, Lock

import psycopg

from db_settings import DatabaseSettings
from diagnostics import BusyError


def profiles(env=None):
    env = os.environ if env is None else env

    def unique(items):
        if len(dict(items)) != len(items):
            raise ValueError("Duplicate profile")
        return dict(items)

    try:
        names = json.loads(env["TUNER_PROFILES"], object_pairs_hook=unique)
        if type(names) is not dict or not 1 <= len(names) <= 64:
            raise ValueError
        paths = json.loads(env.get("TUNER_SOURCE_PATHS", "{}"), object_pairs_hook=unique)
        if not isinstance(paths, dict) or paths.keys() - names.keys():
            raise ValueError
        result = {}
        for name, key in names.items():
            if not re.fullmatch(r"[a-z][a-z0-9_-]{0,39}", name):
                raise ValueError
            if not re.fullmatch(r"TUNER_TARGET_[A-Z0-9_]+", key):
                raise ValueError
            path = paths.get(name, [])
            if not isinstance(path, list) or any(
                    not isinstance(x, str) or not x or x in ("$user", "pg_temp") for x in path):
                raise ValueError
            result[name] = DatabaseSettings(env[key], search_path=tuple(path))
        return result
    except (KeyError, TypeError, ValueError):
        raise ValueError("Invalid monitor profiles") from None


class MonitorPool:
    """Only for the fixed monitoring queries. Never lend to demo or HypoPG code."""

    def __init__(self, limit=3):
        if type(limit) is not int or not 1 <= limit <= 64:
            raise ValueError("Invalid pool limit")
        self.limit = limit
        self.slots = BoundedSemaphore(limit)
        self.lock = Lock()
        self.idle = []
        self.closed = False
        self.active = 0

    def _take(self, target):
        with self.lock:
            self.active += 1
            if self.closed:
                raise BusyError("Pool closed")
            for i, (key, db) in enumerate(self.idle):
                if key == target:
                    self.idle.pop(i)
                    return db
            if self.active + len(self.idle) > self.limit:
                self.idle.pop(0)[1].close()
            return None

    @staticmethod
    def _begin(db):
        # Fixed SQL only. Starting the snapshot doubles as the liveness probe.
        db.execute("""
            BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;
            SET LOCAL search_path = pg_catalog;
            SET LOCAL statement_timeout = '4s';
            SET LOCAL lock_timeout = '500ms'
        """)

    @contextmanager
    def session(self, target):
        if not self.slots.acquire(False):
            raise BusyError("Monitor capacity reached")
        db = None
        reusable = False
        try:
            db = self._take(target)
            if db is not None:
                try:
                    self._begin(db)
                except psycopg.OperationalError:
                    db.close()
                    db = None
            if db is None:
                db = target.connect()
                self._begin(db)
            # Never retry after lending a session. Exceptions close the connection
            # in finally and PostgreSQL rolls the read-only transaction back.
            yield db
            db.execute("ROLLBACK")
            db.execute("DISCARD ALL")
            reusable = True
        finally:
            try:
                with self.lock:
                    self.active -= 1
                    if db is not None:
                        if reusable and not self.closed:
                            self.idle.append((target, db))
                        else:
                            db.close()
            finally:
                self.slots.release()

    def close(self):
        with self.lock:
            self.closed = True
            for _, db in self.idle:
                db.close()
            self.idle.clear()
