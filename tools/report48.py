"""Same contract as GET /api/profiles/{profile}. The CLI cannot send actions."""
import argparse
import json
import os

from desk48 import Desk
from review48 import safe
from watchdog47 import HEX


def report(name,key=None):
    desk = Desk()
    try:
        access = desk.authorize(os.environ["TUNER48_TOKEN"])
        return desk.run(access,name,safe(key,HEX) if key else None)
    finally:
        desk.pool.close()


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("profile")
    parser.add_argument("--job")
    args = parser.parse_args()
    try:
        print(json.dumps(report(args.profile,args.job),allow_nan=False,sort_keys=True))
    except Exception:
        raise SystemExit("Operator report unavailable") from None
