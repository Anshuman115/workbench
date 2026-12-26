import datetime
import os
from pathlib import Path

from .maintenance import backup_state


def main():
    root = Path(os.environ.get("WORKFLOW_STATE_DIR", "/var/lib/workbench"))
    folder = root / "backups"
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d_%H%M%S_%f")
    destination = backup_state(root, folder / stamp)
    print("Verified private backup:", destination)


if __name__ == "__main__":
    main()
