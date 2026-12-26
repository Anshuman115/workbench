import argparse
import datetime
import os
import time
from pathlib import Path

from .maintenance import backup_state

DAILY_AT = datetime.time(3, 30, tzinfo=datetime.timezone.utc)


def backup():
    root = Path(os.environ.get("WORKFLOW_STATE_DIR", "/var/lib/workbench"))
    folder = root / "backups"
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d_%H%M%S_%f")
    destination = backup_state(root, folder / stamp)
    print("Verified private backup:", destination, flush=True)


def seconds_until_next(now):
    due = datetime.datetime.combine(now.date(), DAILY_AT)
    if due <= now:
        due += datetime.timedelta(days=1)
    return (due - now).total_seconds()


def main():
    parser = argparse.ArgumentParser(description="Back up the library")
    parser.add_argument("--daily", action="store_true", help="keep running and back up every day at 03:30 UTC")
    if not parser.parse_args().daily:
        backup()
        return
    while True:
        time.sleep(seconds_until_next(datetime.datetime.now(datetime.timezone.utc)))
        try:
            backup()
        except Exception as error:
            print("Backup failed:", type(error).__name__, error, flush=True)


if __name__ == "__main__":
    main()
