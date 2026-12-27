"""Separate monitoring application. No legacy demo routes."""
from contextlib import asynccontextmanager
from hmac import compare_digest
import os

from fastapi import FastAPI, HTTPException, Header, Depends, Response
import psycopg

from admission import AdmissionLimit
from diagnostics import BusyError
from monitor import inspect_target
from monitor_pool import MonitorPool, profiles


@asynccontextmanager
async def lifespan(app):
    token = os.environ.get("TUNER_MONITOR_TOKEN", "")
    if len(token) < 32 or not token.isascii() or not token.isprintable() or " " in token:
        raise ValueError("Provide a strong TUNER_MONITOR_TOKEN")
    app.state.secret = "Bearer " + token
    app.state.targets = profiles()
    app.state.pool = MonitorPool(int(os.environ.get("TUNER_POOL_SIZE", "3")))
    try:
        yield
    finally:
        app.state.pool.close()


def authorize(response: Response, authorization: str = Header("")):
    if not compare_digest(authorization.encode(), app.state.secret.encode()):
        raise HTTPException(401, "Unauthorized", headers={"WWW-Authenticate": "Bearer"})
    response.headers["Cache-Control"] = "no-store"


app = FastAPI(title="Tuner Monitor", version="4.0.9", lifespan=lifespan,
              dependencies=[Depends(authorize)], openapi_url=None)
app.add_middleware(AdmissionLimit, limit=8)


@app.get("/profiles")
def targets():
    return sorted(app.state.targets)


@app.get("/profiles/{name}")
def report(name: str):
    target = app.state.targets.get(name)
    if target is None:
        raise HTTPException(404, "Unknown profile")
    try:
        return inspect_target(app.state.pool, target)
    except BusyError:
        raise HTTPException(503, "Monitor busy", headers={"Retry-After": "1"}) from None
    except psycopg.Error:
        raise HTTPException(503, "Target unavailable") from None
    except ValueError:
        raise HTTPException(422, "Inventory limit exceeded") from None
