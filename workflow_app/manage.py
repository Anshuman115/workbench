import argparse
import json
import os
import secrets
import sqlite3
from pathlib import Path

from werkzeug.security import generate_password_hash

from . import create_app
from .maintenance import backup_state, restore_state


def credential_file(path, password):
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w") as stream:
        stream.write(password + "\n")
    return target


def main():
    parser = argparse.ArgumentParser(description="Private library operations. Password values are never printed.")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("init", "reset-password"):
        command = commands.add_parser(name)
        command.add_argument("--state-dir", required=True)
        command.add_argument("--credential-file", required=True)
    backup = commands.add_parser("backup")
    backup.add_argument("--state-dir", required=True)
    backup.add_argument("--destination", required=True)
    restore = commands.add_parser("restore")
    restore.add_argument("--backup", required=True)
    restore.add_argument("--destination", required=True)
    args = parser.parse_args()
    if args.command in ("init", "reset-password"):
        root = Path(args.state_dir)
        database = root / "library.sqlite3"
        if Path(args.credential_file).exists():
            raise SystemExit("Credential destination already exists; choose a new path")
        if args.command == "init" and database.exists():
            raise SystemExit("Database already exists; not replacing its password")
        if args.command == "reset-password" and not database.exists():
            raise SystemExit("Database does not exist")
        password = secrets.token_urlsafe(24)
        hashed = generate_password_hash(password)
        if args.command == "init":
            create_app({"STATE_DIR": str(root), "PASSWORD_HASH": hashed})
        else:
            with sqlite3.connect(database) as db:
                db.execute("UPDATE settings SET value=? WHERE key='password_hash'", (hashed,))
                db.execute("DELETE FROM sessions")
                db.execute("DELETE FROM login_attempts")
        destination = credential_file(args.credential_file, password)
        print(json.dumps({"status": "initialised" if args.command == "init" else "password reset", "credential_file": str(destination), "password_printed": False}))
    elif args.command == "backup":
        destination = backup_state(args.state_dir, args.destination)
        print(json.dumps({"status": "backup verified", "destination": str(destination)}))
    else:
        destination = restore_state(args.backup, args.destination)
        print(json.dumps({"status": "restored into separate directory", "destination": str(destination)}))


if __name__ == "__main__":
    main()
