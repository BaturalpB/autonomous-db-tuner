"""Local HTTP operator read latency against disposable PG16 with one real job."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import socket
from statistics import median
from tempfile import TemporaryDirectory
from threading import Thread
from time import perf_counter,sleep
from unittest.mock import patch

import httpx
import uvicorn

from executor46 import act
from operator_api import app
from tools.lab46 import request,p95
from tools.lab48 import desk,settings


@contextmanager
def serve(keepalive=5):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        server = uvicorn.Server(uvicorn.Config(app,log_level="error",ws="none",timeout_keep_alive=keepalive))
        thread = Thread(target=server.run,kwargs={"sockets":[sock]},daemon=True)
        thread.start()
        try:
            deadline = perf_counter()+10
            while not server.started and perf_counter()<deadline:
                sleep(.02)
            if not server.started:
                raise RuntimeError("Server failed")
            yield "http://127.0.0.1:"+str(sock.getsockname()[1])
        finally:
            server.should_exit=True
            thread.join(timeout=10)


def run(url,token,key):
    values = []
    with httpx.Client(base_url=url,trust_env=False,headers={"Authorization":"Bearer "+token}) as client:
        for i in range(-5,100):
            start = perf_counter()
            response = client.get("/api/profiles/sales")
            elapsed = (perf_counter()-start)*1000
            response.raise_for_status()
            job = response.json()["job"]
            if job["id"]!=key or job["state"]!="pending":
                raise ValueError("Unexpected job")
            if i>=0:
                values.append(round(elapsed,3))
    return dict(samples_ms=values,errors=0,p50_ms=median(values),p95_ms=p95(values),
                limit_ms=1000,passed=p95(values)<=1000)


if __name__=="__main__":
    with TemporaryDirectory() as tmp,desk(os.environ["LAB_A"],Path(tmp)) as lab:
        env = settings(lab)
        key = act(lab.witness,"request",request(lab))["id"]
        lab.scan()
        with patch.dict(os.environ,env),serve() as url:
            report = run(url,env["TUNER48_KEY_ADMIN"],key)
            print(json.dumps(report,indent=2))
            raise SystemExit(0 if report["passed"] else 1)
