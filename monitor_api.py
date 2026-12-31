"""Separate monitoring application. No legacy demo routes."""
from contextlib import asynccontextmanager
from hmac import compare_digest
from uuid import UUID
from shadow import shadow
from monitor_history import capture, delta, history, HistoryUnavailable
import json
import os
import re
import logging

from fastapi import FastAPI, HTTPException, Header, Depends, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
import psycopg

from admission import AdmissionLimit
from diagnostics import BusyError
from monitor import inspect_target
from monitor_pool import MonitorPool, profiles
from resilience47 import Isolation


def access_rules(env, targets):
    """Bind operator-supplied credentials to explicit sets of target names."""
    try:
        if "TUNER_MONITOR_ACCESS" in env:
            if "TUNER_MONITOR_TOKEN" in env:
                raise ValueError
            pairs = json.loads(env["TUNER_MONITOR_ACCESS"], object_pairs_hook=lambda p: tuple(p))
            if not isinstance(pairs, tuple) or not 1 <= len(pairs) <= 64:
                raise ValueError
            if any(not re.fullmatch(r"TUNER_KEY_[A-Z0-9_]+", key) for key, _ in pairs):
                raise ValueError
        else:
            pairs = [("TUNER_MONITOR_TOKEN", list(targets))]
        rules = {}
        for key, names in pairs:
            if not isinstance(names, list) or not names or any(
                    not isinstance(n, str) or n not in targets for n in names):
                raise ValueError
            token = env[key]
            if not 32 <= len(token) <= 512 or not token.isascii() or not token.isprintable() or " " in token:
                raise ValueError
            credential = ("Bearer " + token).encode()
            if credential in rules or len(set(names)) != len(names):
                raise ValueError
            rules[credential] = frozenset(names)
        return rules
    except (KeyError, ValueError, TypeError):
        raise ValueError("Invalid monitor access configuration") from None


def viewer_keys(env,rules):
    """Optional restriction for installations with distinct API keys."""
    try:
        names = json.loads(env.get("TUNER_MONITOR_VIEWERS","[]"))
        if not isinstance(names,list) or any(not isinstance(k,str) or not re.fullmatch(
                "TUNER_KEY_[A-Z0-9_]+",k) for k in names):
            raise ValueError
        viewers = {("Bearer " + env[k]).encode() for k in names}
        if not viewers<=rules.keys() or len(viewers)!=len(names):
            raise ValueError
        return viewers
    except (ValueError,KeyError,TypeError):
        raise ValueError("Invalid monitor viewer configuration") from None


@asynccontextmanager
async def lifespan(app):
    app.state.targets = profiles()
    app.state.rules = access_rules(os.environ, app.state.targets)
    app.state.viewers = viewer_keys(os.environ,app.state.rules)
    app.state.pool = MonitorPool(int(os.environ.get("TUNER_POOL_SIZE", "3")))
    app.state.isolation = Isolation(app.state.targets,app.state.pool.limit)
    try:
        yield
    finally:
        app.state.pool.close()
        app.state.viewers.clear()
        app.state.rules.clear()
        app.state.targets.clear()


def authorize(response: Response, authorization: list[str] | None = Header(None)):
    presented = authorization[0].encode() if authorization and len(authorization) == 1 else b""
    allowed = None
    for credential, names in app.state.rules.items():
        if compare_digest(presented, credential):
            allowed = names
    if allowed is None:
        raise HTTPException(401, "Unauthorized", headers={"WWW-Authenticate": "Bearer"})
    response.headers["Cache-Control"] = "no-store"
    return allowed


app = FastAPI(title="Tuner Monitor", version="4.8.19", lifespan=lifespan,
              dependencies=[Depends(authorize)], openapi_url=None)
app.add_middleware(AdmissionLimit, limit=8)


@app.exception_handler(RequestValidationError)
async def validation_error(request,exc):
    return JSONResponse({"detail":"Invalid monitor request"},status_code=422)


@app.get("/profiles")
def targets(allowed=Depends(authorize)):
    return sorted(allowed)


@app.get("/profiles/{name}")
def report(name: str, allowed=Depends(authorize), full: bool = False):
    return execute(name, allowed, inspect_target, full)


@app.post("/profiles/{name}/runs")
def record_run(name: str, full: bool = False, run_id: UUID | None = Header(None, alias="Idempotency-Key"),
               allowed=Depends(authorize), authorization: list[str] | None = Header(None)):
    if name in allowed and authorization[0].encode() in app.state.viewers:
        raise HTTPException(403,"Viewer cannot capture")
    return execute(name, allowed, capture, name, run_id, full)


@app.get("/profiles/{name}/runs")
def recent_runs(name: str, allowed=Depends(authorize)):
    return execute(name, allowed, history, name)


@app.get("/profiles/{name}/delta")
def recent_delta(name: str, allowed=Depends(authorize)):
    return execute(name, allowed, delta, name)


@app.get("/profiles/{name}/shadow")
def shadow_report(name: str, allowed=Depends(authorize)):
    return execute(name, allowed, shadow, name)


@app.get("/profiles/{name}/health")
def profile_health(name: str, allowed=Depends(authorize)):
    if name not in allowed:
        raise HTTPException(404,"Unknown profile")
    stats = app.state.isolation.snapshot(name)
    pool = app.state.pool
    with pool.lock:
        idle = sum(target==app.state.targets[name] for target,_ in pool.idle)
    return dict(stats,idle_connections=idle,pool_limit=pool.limit)


class PartialTimeout(TimeoutError):
    """Carry the sanitized monitor fallback through the timeout counter."""


def execute(name, allowed, operation, *args):
    if name not in allowed:
        raise HTTPException(404, "Unknown profile")
    try:
        with app.state.isolation.request(name):
            result = operation(app.state.pool, app.state.targets[name], *args)
            if isinstance(result,dict) and "database_timeout" in result.get("warnings",[]):
                raise PartialTimeout(result)
            return result
    except PartialTimeout as exc:
        return exc.args[0]
    except BusyError:
        raise HTTPException(503, "Monitor busy", headers={"Retry-After": "1"}) from None
    except HistoryUnavailable:
        raise HTTPException(503, "Metadata unavailable") from None
    except psycopg.Error:
        # Never log the original exception, request, connection, SQL or headers.
        logging.getLogger("tuner.monitor").warning("monitor_database_unavailable")
        raise HTTPException(503, "Target unavailable") from None
    except ValueError:
        raise HTTPException(422, "Invalid configuration or inventory limit exceeded") from None
