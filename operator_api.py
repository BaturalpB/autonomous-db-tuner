"""Dedicated reviewer console. The static shell is public. Data requires an explicit scoped token."""
from contextlib import asynccontextmanager
from pathlib import Path

import psycopg
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse

from admission import AdmissionLimit
from desk48 import Command, Conflict, Desk
from diagnostics import BusyError

ROOT = Path(__file__).parent/"operator48"


@asynccontextmanager
async def lifespan(app):
    app.state.desk = Desk()
    try:
        yield
    finally:
        app.state.desk.pool.close()
        app.state.desk.rules.clear()


app = FastAPI(title="Tuner Operator",version="4.8.19",lifespan=lifespan,openapi_url=None)
app.add_middleware(AdmissionLimit,limit=8)


@app.middleware("http")
async def headers(request: Request,call_next):
    response = await call_next(request)
    response.headers.update({"Cache-Control":"no-store","X-Content-Type-Options":"nosniff",
        "Referrer-Policy":"no-referrer","Content-Security-Policy":
        "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'"})
    return response


@app.exception_handler(RequestValidationError)
async def invalid(request,exc):
    return JSONResponse({"detail":"invalid"},status_code=422)


@app.get("/")
def home():
    return FileResponse(ROOT/"index.html")


@app.get("/desk.css")
def stylesheet():
    return FileResponse(ROOT/"desk.css",media_type="text/css")


@app.get("/desk.js")
def javascript():
    return FileResponse(ROOT/"desk.js",media_type="text/javascript")


def permissions(authorization:list[str] | None=Header(None)):
    header = authorization[0] if authorization and len(authorization)==1 else ""
    allowed = app.state.desk.authorize(header[7:]) if header.startswith("Bearer ") else {}
    if not allowed:
        raise HTTPException(401,"unauthorized")
    return allowed


@app.get("/api/profiles")
def profiles(access=Depends(permissions)):
    return access


def handle(*args):
    try:
        return app.state.desk.run(*args)
    except PermissionError:
        raise HTTPException(403,"forbidden") from None
    except Conflict:
        raise HTTPException(409,"refresh") from None
    except (BusyError,psycopg.Error,OSError,ValueError,TypeError,KeyError,OverflowError):
        raise HTTPException(503,"unavailable") from None


@app.get("/api/profiles/{name}")
def detail(name:str,job:str|None=Query(None,pattern="^[0-9a-f]{64}$"),access=Depends(permissions)):
    return handle(access,name,job)


@app.post("/api/profiles/{name}")
def change(name:str,command:Command,access=Depends(permissions)):
    return handle(access,name,command.job,command)
