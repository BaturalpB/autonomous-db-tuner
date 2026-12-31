"""Rehearse a real base backup and restart inside an isolated, disposable PG16 lab."""
import json
import os
import re
import subprocess
from tempfile import TemporaryDirectory
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from psycopg.conninfo import conninfo_to_dict

from executor46 import act
from tools import lab46 as m
from tools.observer47 import observer
from watchdog47 import check


def run(dsn,cid,path):
    if not re.fullmatch("[a-f0-9]{64}",cid):
        raise ValueError("Expected full disposable container id")
    forwarded = subprocess.check_output(["docker","port",cid,"5432/tcp"],text=True).strip()
    opts = conninfo_to_dict(dsn)
    if (forwarded!="127.0.0.1:"+opts["port"] or opts["host"]!="127.0.0.1" or
            subprocess.check_output(["docker","inspect","--format","{{.HostConfig.AutoRemove}}",cid],
                                    text=True).strip()!="true"):
        raise ValueError("Not a matching disposable server")

    def inside(*args):
        return subprocess.check_output(["docker","exec","-u","postgres",cid,*args],
                                       text=True,timeout=90).strip()

    folder = "/tmp/rehearsal_"+uuid4().hex
    with observer(dsn) as l:
        watch = conninfo_to_dict(l.url)["user"]
        assert check(l.ident,l.url,path,True)["stopped"]
        m.enable(l)
        key = m.ready(l)
        second = m.ready(l)
        before = perf_counter()
        inside("pg_basebackup","-D",folder,"-c","fast","-X","stream")
        backup_ms = 1000*(perf_counter()-before)
        ctl = ["pg_ctl","-D",folder,"-w","-t","30"]
        options = ["-l",folder+"/instance.log","-o",
                   "-k "+folder+" -p 5433 -c listen_addresses='' -c shared_preload_libraries=pg_stat_statements"]

        def query(stmt):
            return inside("psql","-h",folder,"-p","5433","-d",l.db.info.dbname,"-XqAt",
                          "-v","ON_ERROR_STOP=1","-c",stmt)

        inside(*ctl,*options,"start")
        try:
            assert query("SELECT system_id=system_identifier::text AND enabled AND NOT stopped "
                         "FROM tuner46.control,pg_control_system()")=="t"
            still_live = query("SELECT expires>clock_timestamp() FROM tuner46.jobs WHERE id='"+key+"'")
            assert still_live=="t"
            assert query("SET SESSION AUTHORIZATION "+l.roles["worker"]+
                         "; SELECT tuner46.operation('"+key+"','apply','{}')->>'state'")=="denied"
            sweep = "SET SESSION AUTHORIZATION "+watch+"; SELECT tuner46.sweep('"+l.ident+"',true)"
            result = json.loads(query(sweep))
            assert result["quarantine"] and result["changed"]==1
            assert query("SELECT count(*) FROM tuner46.jobs WHERE state='denied'")=="2"
            boot = query("SELECT pg_postmaster_start_time()")
            before = perf_counter()
            inside(*ctl,*options,"restart")
            assert query("SELECT pg_postmaster_start_time()")!=boot
            assert json.loads(query(sweep))["quarantine"]
            assert query("SELECT stopped AND NOT enabled FROM tuner46.control")=="t"
            assert query("SELECT count(*) FROM pg_indexes WHERE schemaname='sales' AND indexname LIKE 't46_%'")=="0"
            restart_ms = 1000*(perf_counter()-before)
        finally:
            inside(*ctl,"stop","-m","fast")
        assert act(l.worker,"inspect",second)["state"]=="approved"
        for job in (key,second):
            assert act(l.reviewer,"cancel",job)["state"]=="cancelled"
        return dict(same_system=True,unexpired=True,clone_denied=2,clone_ddl=0,
                    original_cancelled=2,quarantine_after_restart=True,base_backup_ms=backup_ms,
                    restart_and_probe_ms=restart_ms)


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    with TemporaryDirectory() as tmp:
        print(json.dumps(run(os.environ["LAB_A"],os.environ["TUNER47_LAB_CONTAINER"],Path(tmp)/"audit"),indent=2))
