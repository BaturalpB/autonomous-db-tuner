"""Operator-only metadata maintenance, dry run unless --apply is given."""
import argparse
import json
import os
from uuid import UUID

import psycopg

from db_settings import DatabaseSettings


def expire(db,profile,instance,days=30,*,apply=False):
    if (type(days) is not int or not 1<=days<=3650 or type(apply) is not bool
            or not isinstance(instance,UUID)):
        raise ValueError("Invalid retention scope")
    with db.transaction():
        db.execute("SET LOCAL statement_timeout='5s'")
        row = db.execute("""SELECT id FROM tuner_meta.instances
            WHERE profile=%s AND id=%s""",(profile,instance)).fetchone()
        if not row:
            raise ValueError("Unknown retention scope")
        keys = db.execute("""SELECT run_id FROM tuner_meta.runs WHERE instance_id=%s
            AND captured_at < transaction_timestamp() - %s * interval '24 hours'
            ORDER BY captured_at,run_id LIMIT 1000""",(instance,days)).fetchall()
        removed = 0
        if apply and keys:
            removed = db.execute("""DELETE FROM tuner_meta.runs WHERE instance_id=%s
                AND run_id=ANY(%s::uuid[]) AND captured_at < transaction_timestamp() - %s * interval '24 hours'
                """,(instance,[k for k, in keys],days)).rowcount
    return dict(days=days,selected=len(keys),removed=removed,dry_run=not apply)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("profile")
    p.add_argument("instance",type=UUID)
    p.add_argument("--days",default=30,type=int)
    p.add_argument("--apply",action="store_true")
    args = p.parse_args(argv)
    try:
        with DatabaseSettings(os.environ["TUNER_RETENTION_DSN"]).connect() as db:
            print(json.dumps(expire(db,args.profile,args.instance,args.days,apply=args.apply)))
    except (ValueError,KeyError,psycopg.Error):
        p.error("Check maintenance role, metadata and retention scope")


if __name__=="__main__":
    main()
