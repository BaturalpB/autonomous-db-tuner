"""Log only fixed operation names and categories. Never serialize exception text."""
import json
import logging
import sqlite3

import psycopg

logger = logging.getLogger("tuner.operations")


class TunerError(Exception):
    pass


class BusyError(TunerError):
    pass


def failure(operation, exc):
    if isinstance(exc, psycopg.errors.LockNotAvailable):
        category = "lock_timeout"
    elif isinstance(exc, psycopg.errors.QueryCanceled):
        category = "query_cancelled"
    elif isinstance(exc, psycopg.Error):
        category = "database_error"
    elif isinstance(exc, sqlite3.Error):
        category = "policy_store_error"
    elif isinstance(exc, OSError):
        category = "io_error"
    else:
        category = "invalid_input"
    logger.warning(json.dumps(dict(operation=operation, category=category)))
    return category
