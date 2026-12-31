"""Bound concurrent operations per target, including time spent on metadata."""
from contextlib import contextmanager
from threading import Lock
from time import monotonic

import psycopg
from psycopg.conninfo import conninfo_to_dict
from diagnostics import BusyError


def budget(capacity, pool, workers, replicas, cli, admin, metadata=0, reserved=0):
    values = (capacity,pool,workers,replicas,cli,admin,metadata,reserved)
    if any(type(v)!=int or v<0 for v in values) or min(values[:4])<1:
        raise ValueError("Invalid capacity")
    # Conservative per physical server: all pool slots may point at this server.
    clients = workers*replicas
    fixed = cli+admin+metadata+reserved
    peak = clients*pool+fixed
    return dict(peak=peak,headroom=capacity-peak,per_worker=max(0,(capacity-fixed)//clients),
                safe=peak<=capacity)


def endpoint(settings):
    params = conninfo_to_dict(settings.dsn)
    return tuple(params.get(k,"") for k in ("service","hostaddr","host","port","dbname"))


class Isolation:
    """Fixed-size keys at startup, no waiting queue or caller data in telemetry."""
    def __init__(self,targets,limit):
        if not targets or type(limit)!=int or not 1<=limit<=64:
            raise ValueError("Invalid limits")
        self.lock = Lock()
        self.keys = {name:endpoint(t) for name,t in targets.items()}
        self.used = dict.fromkeys(self.keys.values(),0)
        self.limit = min(7,limit-1) if len(self.used)>1 and limit>1 else limit
        # Leave capacity for a third endpoint even if two others saturate.
        if len(self.used)>=3:
            self.limit = min(7,max(1,(limit-1)//2))
        self.stats = {name:dict(active=0,peak=0,rejected=0,completed=0,failures=0,timeouts=0,
                                queued=0,last_success=None) for name in targets}

    def snapshot(self,name):
        with self.lock:
            data = self.stats[name].copy()
            stamp = data.pop("last_success")
            return dict(data,limit=self.limit,group_active=self.used[self.keys[name]],
                        age_s=None if stamp is None else monotonic()-stamp)

    @contextmanager
    def request(self,name):
        key = self.keys[name]
        item = self.stats[name]
        with self.lock:
            if self.used[key]>=self.limit:
                item["rejected"] += 1
                raise BusyError("Target capacity reached")
            self.used[key] += 1
            item["active"] += 1
            item["peak"] = max(item["peak"],item["active"])
        try:
            yield
        except BaseException as exc:
            with self.lock:
                if isinstance(exc,BusyError):
                    item["rejected"] += 1
                else:
                    item["failures"] += 1
                    if isinstance(exc,(TimeoutError,psycopg.errors.QueryCanceled,psycopg.errors.LockNotAvailable)):
                        item["timeouts"] += 1
            raise
        else:
            with self.lock:
                item["completed"] += 1
                item["last_success"] = monotonic()
        finally:
            with self.lock:
                item["active"] -= 1
                self.used[key] -= 1
