"""Profile-bound operator service. No worker or witness credentials."""
from contextlib import closing
from hmac import compare_digest
import json
import os
from pathlib import Path
import sqlite3
from time import time

import psycopg
from pydantic import BaseModel, ConfigDict, Field
from typing import Literal

from monitor_history import delta, history, identity, HistoryUnavailable
from monitor_pool import MonitorPool, profiles
from resilience47 import Isolation
from review48 import decision, safe, number
from shadow_record import digest
from watchdog47 import HEX


class Conflict(Exception):
    pass


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid",strict=True)
    action: Literal["approve","reject","cancel","undo","stop"]
    target: str = Field(pattern="^"+HEX+"$")
    job: str | None = Field(pattern="^"+HEX+"$")
    generation: int = Field(gt=0)
    prior: str | None = Field(pattern="^[a-z_]{1,30}$")
    seq: int = Field(ge=0)
    run: str | None = Field(pattern="^[0-9a-f-]{36}$")


def unique(pairs):
    if len(dict(pairs))!=len(pairs):
        raise ValueError("Repeated binding")
    return dict(pairs)


def copy_status(path,ident,events):
    try:
        with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True,timeout=1)) as db:
            db.execute("BEGIN")
            tick = db.execute("SELECT checked FROM checks48 WHERE target=?",(ident,)).fetchone()
            rows = db.execute("""SELECT seq,job,state,at_us FROM audit WHERE target=?
                                 ORDER BY seq DESC LIMIT 100""",(ident,)).fetchall()
        expected = [(e["seq"],e["job"],e["state"],e["at_us"]) for e in events]
        status = "current"
        if rows!=expected:
            status = "behind" if expected and (not rows or rows[0][0]<expected[0][0]) else "conflict"
        elif not tick or not 0<=time()-tick[0]<=30:
            status = "stale"
        return dict(status=status,checked=tick[0] if tick else None)
    except sqlite3.Error:
        return dict(status="unavailable",checked=None)


def observation(pool,target,name,ident):
    with pool.session(target) as db:
        key = identity(db,name)
    if digest([*key[:3],str(key[3])])!=ident:
        raise Conflict
    try:
        rows = history(pool,target,name,limit=1)
        period = delta(pool,target,name,evidence=True)
    except (HistoryUnavailable,psycopg.Error):
        rows,period = [],{"status":"offline"}
    last = rows[0] if rows else {}
    report = last.get("summary",{})
    coverage,selection = report.get("coverage") or {},report.get("selection") or {}
    if period.get("current_run",last.get("run_id"))!=last.get("run_id"):
        raise Conflict
    alternatives = []
    candidates = []
    for record in period.get("records",[])[:8]:
        x = record["candidate"]
        keys = [x["schema"],x["table"],*x["columns"]]
        if all(v.isidentifier() and len(v)<=63 for v in keys):
            alternatives.append(".".join(keys[:2])+" ("+", ".join(keys[2:])+")")
            candidates.append(dict(design=digest(x),families=sorted({digest(q)[:16] for q in record["queryids"]})))
    return dict(captured_at=last.get("captured_at"),run=last.get("run_id"),
                statistics=safe(report.get("statistics","missing"),"[a-z_]+"),
                period=safe(period["status"],"[a-z_]+"),
                resolved=number(coverage.get("resolved")),sampled=number(coverage.get("sampled")),
                query_pct=number(coverage.get("query_pct")),workload_pct=number(coverage.get("workload_pct")),
                limit=number(selection.get("limit")),excluded=number(selection.get("excluded_by_limit")),
                alternatives=alternatives,candidates=candidates)


class Desk:
    def __init__(self,env=None):
        env = os.environ if env is None else env
        self.path = Path(env["TUNER47_AUDIT"])
        self.targets = profiles(env)
        self.bindings = {}
        bind = json.loads(env["TUNER48_BINDINGS"],object_pairs_hook=unique)
        for name,(ident,key) in bind.items():
            self.bindings[name] = (safe(ident,HEX),env[safe(key,"TUNER48_REVIEW_[A-Z0-9_]+")])
        if set(self.targets)!=set(self.bindings) or len({v[0] for v in self.bindings.values()})!=len(bind):
            raise ValueError("Inconsistent profiles")
        self.rules = {}
        for key,permissions in json.loads(env["TUNER48_ACCESS"],object_pairs_hook=unique).items():
            token = safe(env[safe(key,"TUNER48_KEY_[A-Z0-9_]+")],"[!-~]{32,512}")
            if (token in self.rules or not permissions or not permissions.keys()<=self.targets.keys()
                    or not set(permissions.values())<={"viewer","reviewer"}):
                raise ValueError("Invalid permissions")
            self.rules[token] = permissions
        self.pool = MonitorPool(int(env.get("TUNER_POOL_SIZE","3")))
        self.gate = Isolation(self.targets,self.pool.limit)

    def authorize(self,token):
        for expected,permissions in self.rules.items():
            if compare_digest(expected.encode(),token.encode()):
                return permissions
        return {}

    def run(self,access,name,key=None,command=None):
        if name not in access or (command and access[name]!="reviewer"):
            raise PermissionError
        ident,dsn = self.bindings[name]
        if command and (command.target!=ident or command.job!=key):
            raise Conflict
        with self.gate.request(name):
            if command and command.action=="stop":
                return invoke(dsn,ident,None,command)
            source = observation(self.pool,self.targets[name],name,ident)
            raw = invoke(dsn,ident,key)
            if source["period"]=="complete" and raw["measurement"]!=source["run"]:
                source.update(period="observation_gap",candidates=[],alternatives=[])
            audit = copy_status(self.path,ident,raw["events"] or [])
            with self.pool.lock:
                health = dict(active=self.pool.active,idle=len(self.pool.idle),limit=self.pool.limit)
            model = decision(raw,source,name,ident,access[name],audit,health)
            if not command:
                return model
            if (command.action=="approve" and command.run!=source["run"]):
                raise Conflict
            if (command.action not in model["actions"] or not key or model["job"]["state"]!=command.prior
                    or command.generation!=model["generation"] or command.seq!=model["seq"]):
                raise Conflict
            return invoke(dsn,ident,key,command)


def invoke(dsn,ident,key,command=None):
    args = ("read",None,None,None) if not command else (
        command.action,command.generation,command.prior,command.seq)
    with psycopg.connect(dsn,connect_timeout=3,options="-c statement_timeout=5000 -c lock_timeout=500") as db:
        try:
            return db.execute("SELECT tuner46.console48(%s,%s,%s,%s,%s,%s,%s)",(ident,key,*args,command.run if command else None)).fetchone()[0]
        except psycopg.errors.RaiseException:
            raise Conflict from None
