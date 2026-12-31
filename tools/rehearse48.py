"""Three isolated disposable clusters. python -m tools.rehearse48 BASELINE OUT SECONDS"""
from contextlib import ExitStack,closing
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter,sleep
from unittest.mock import patch

from http.client import HTTPConnection
from urllib.parse import urlsplit
from executor46 import act
from tools.audit48 import verify,require
from tools.bench48 import serve
from tools.lab46 import request
from tools.lab48 import desk,settings
from tools.soak47 import run,write


def panel(root):
    import psutil
    proc = psutil.Process()
    with TemporaryDirectory() as tmp,desk(os.environ["LAB_C"],Path(tmp)) as lab:
        lab.db.execute("""INSERT INTO tuner46.audit47(job,state,occurred)
                     SELECT lpad(to_hex(i),64,'0'),'verified',clock_timestamp()
                     FROM generate_series(1,10000) i""")
        env = settings(lab)
        # The polling interval exceeds the default server keepalive. Retain one
        # connection and close each response deterministically, even on errors.
        with patch.dict(os.environ,env),serve(keepalive=20) as url,closing(
                HTTPConnection(urlsplit(url).netloc,timeout=5)) as client:
            headers={"Authorization":"Bearer "+env["TUNER48_KEY_ADMIN"],"Content-Type":"application/json"}
            def send(body=None):
                client.request("POST" if body else "GET","/api/profiles/sales",
                               json.dumps(body) if body else None,headers)
                with client.getresponse() as response:
                    require(response.status==200,"Unexpected HTTP status")
                    return json.loads(response.read())
            lab.scan()
            send()
            print("ready",flush=True)
            start = float(input())
            i = 0
            with (root/"panel.jsonl").open("x") as stream:
                while not (root/"stop").exists():
                    tick = perf_counter()
                    if tick<start+10*i:
                        sleep(.15)
                        continue
                    decision = i%25==0
                    if decision:
                        lab.sample()
                        key = act(lab.witness,"request",request(lab))["id"]
                    before = perf_counter()
                    check = lab.scan()
                    then = perf_counter()
                    data = send()
                    end = perf_counter()
                    require(data["live"] and data["audit"]["status"]=="current","Panel unavailable")
                    post = None
                    if decision:
                        require(key==data["job"]["id"],"Wrong job")
                        body = dict(target=data["target"],generation=data["generation"],job=key,
                                    prior="pending",seq=data["seq"],run=data["source"]["run"],action="reject")
                        t = perf_counter()
                        state = send(body)["state"]
                        post = 1000*(perf_counter()-t)
                        require(state=="rejected","Decision not delivered")
                    write(stream,dict(t=tick-start,id=i,events=check["events"],alarm=check["alarm"],
                          rss=proc.memory_info().rss,threads=proc.num_threads(),
                          handles=proc.num_handles() if os.name=="nt" else proc.num_fds(),
                          state="ok",scan=(then-before)*1000,get=(end-then)*1000,post=post))
                    i+=1


class Observer:
    def __init__(self,root,stack):
        self.root = root
        self.active = stack.enter_context((root/"active.jsonl").open("x"))
        self.proc = stack.enter_context(subprocess.Popen([sys.executable,"-m","tools.rehearse48","panel",str(root)],
                                        text=True,stdin=subprocess.PIPE,stdout=subprocess.PIPE))
        stack.callback(self.finish)
        require(self.proc.stdout.readline().strip()=="ready","Panel startup")

    def start(self,t):
        print(t,file=self.proc.stdin,flush=True)

    def sample(self,pool,gate,start):
        require(self.proc.poll() is None,"Panel exited")
        sleep(.002)
        write(self.active,dict(t=perf_counter()-start,active=pool.active,admitted=gate.snapshot("sales")["active"]))

    def finish(self):
        (self.root/"stop").touch()
        self.proc.stdin.close()
        require(self.proc.wait(timeout=30)==0,"Panel failed")


def launch(baseline,root,seconds):
    root.mkdir()
    with ExitStack() as stack:
        observer = Observer(root,stack)
        run(baseline,root/"raw",seconds,seconds//300,control_id="0b9f16b",observer=observer)
    for name in ("active.jsonl","panel.jsonl"):
        (root/"raw"/name).write_bytes((root/name).read_bytes())
    result = verify(root/"raw",seconds)
    (root/"verified.json").write_text(json.dumps(result,indent=2))
    return result


if __name__=="__main__":
    if sys.argv[1]=="panel":
        panel(Path(sys.argv[2]))
    else:
        print(json.dumps(launch(Path(sys.argv[1]),Path(sys.argv[2]),int(sys.argv[3]))))
