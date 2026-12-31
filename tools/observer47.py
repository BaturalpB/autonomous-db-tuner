"""Test-only observer attached to a disposable approval lab."""
from contextlib import contextmanager
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo

from tools.install47 import install
from tools.lab46 import laboratory


@contextmanager
def observer(dsn):
    role = "observe_"+uuid4().hex
    password = uuid4().hex
    with psycopg.connect(dsn,autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
            sql.Identifier(role),sql.Literal(password)))
        try:
            with laboratory(dsn) as lab:
                install(lab.db,role)
                lab.url = make_conninfo(dsn,dbname=lab.db.info.dbname,user=role,password=password)
                lab.ident = lab.spec["target_id"]
                yield lab
        finally:
            admin.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(role)))
