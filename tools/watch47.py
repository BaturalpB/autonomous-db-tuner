"""Run one long-lived observer per set of targets."""
import argparse
import json
import os
import signal
from threading import Event

from watchdog47 import cycle, config


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--once",action="store_true")
    args = parser.parse_args()
    done = Event()
    for sig in (signal.SIGINT,signal.SIGTERM):
        signal.signal(sig,lambda *_:done.set())
    targets = config(os.environ)
    restart = set(targets)
    while not done.is_set():
        statuses = cycle(targets,os.environ["TUNER47_AUDIT"],restart)
        print(json.dumps(statuses),flush=True)
        restart = {s["target"] for s in statuses if "added" not in s}
        if args.once:
            return int(any(s["alarm"] not in (None,"gap") for s in statuses))
        done.wait(5)


if __name__=="__main__":
    try:
        raise SystemExit(main())
    except Exception:
        raise SystemExit("Observer configuration or runtime failure") from None
