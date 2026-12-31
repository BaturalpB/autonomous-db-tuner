"""Compare the installed observer and a pinned Git export using identical inputs."""
from concurrent.futures import ThreadPoolExecutor
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
from threading import Barrier
from time import perf_counter

import watchdog47
from tools.observer47 import observer


def load(root):
    script=Path(root)/"watchdog47.py"
    spec=importlib.util.spec_from_file_location("control47",script)
    control=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(control)
    return {"control":control,"candidate":watchdog47}


def contention(arms,n,folder):
    rows=[(i,format(i,"064x"),"verified",1790000000000000+i) for i in range(1,n+1)]
    keys=[format(i,"064x") for i in range(8)]
    results=[]
    for label,module in arms.items():
        path=folder/label
        for key in keys:
            if module.mirror(path,key,rows)!=n:
                raise ValueError("Incomplete journal")
    for j,width in enumerate((1,4,8,8,4,1)):
        for label,module in list(arms.items())[::1 if j%2==0 else -1]:
            gate=Barrier(width)
            def test(key):
                gate.wait(timeout=30)
                start=perf_counter()
                try:
                    if module.mirror(folder/label,key,rows):
                        raise ValueError("Repeated journal")
                    error=None
                except sqlite3.Error as exc:
                    error=type(exc).__name__
                return dict(ms=1000*(perf_counter()-start),error=error)
            with ThreadPoolExecutor(width) as pool:
                batch=list(pool.map(test,keys[:width]))
            results.append(dict(n=n,width=width,arm=label,results=batch))
    return results


def scans(arms,n,folder,dsn):
    with observer(dsn) as lab:
        lab.db.execute("""INSERT INTO tuner46.audit47(job,state,occurred)
            SELECT lpad(to_hex(i),64,'0'),'verified',clock_timestamp() FROM generate_series(1,%s::int) i""",(n,))
        output=[]
        for i in range(-1,10):
            for label,module in list(arms.items())[::1 if i%2==0 else -1]:
                start=perf_counter()
                r=module.check(lab.ident,lab.url,folder/label,False)
                elapsed=1000*(perf_counter()-start)
                if r.get("events")!=n or r.get("added")!=(n if i<0 else 0) or r["alarm"]!="stopped":
                    raise ValueError("Unexpected observation")
                output.append(dict(n=n,arm=label,rep=i,ms=elapsed))
        return output


def exercise(root,dsn,sizes=(100,10000,100000,250000)):
    arms=load(root)
    checks,locks=[],[]
    for n in sizes:
        with TemporaryDirectory() as folder:
            checks.extend(scans(arms,n,Path(folder),dsn))
        if n in (sizes[0],10000,250000):
            with TemporaryDirectory() as folder:
                locks.extend(contention(arms,n,Path(folder)))
    return dict(checks=checks,locks=locks)


if __name__=="__main__":
    print(json.dumps(exercise(sys.argv[1],os.environ["LAB_A"])))
