"""DBA tool for trusted private local backups. Use only empty staging stores for restore."""
import argparse
import os

import psycopg

from bandit_agent import BanditAgent
from policy_backup import backup, restore

if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action",choices=["backup","restore"])
    parser.add_argument("archive")
    parser.add_argument("policy_or_new_directory")
    args = parser.parse_args()
    with psycopg.connect(os.environ["TUNER47_HISTORY_DSN"],autocommit=True) as db:
        if args.action=="backup":
            print(backup(db,BanditAgent(args.policy_or_new_directory),args.archive))
        else:
            print(restore(db,args.archive,args.policy_or_new_directory))
