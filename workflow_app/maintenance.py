import os
import shutil
import sqlite3
from pathlib import Path


def backup_state(state_dir, destination):
    source = Path(state_dir)
    destination = Path(destination)
    if destination.exists():
        raise ValueError("Backup destination already exists; choose a new path")
    if not (source / "library.sqlite3").is_file():
        raise ValueError("No library database exists")
    destination.mkdir(parents=True, mode=0o700)
    with sqlite3.connect(source / "library.sqlite3") as live, sqlite3.connect(destination / "library.sqlite3") as snapshot:
        live.backup(snapshot)
        if snapshot.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise ValueError("Database backup failed its integrity check")
    (destination / "library.sqlite3").chmod(0o600)
    assets = destination / "uploads"
    assets.mkdir(mode=0o700)
    for file in (source / "uploads").iterdir():
        if file.is_file() and not file.is_symlink():
            shutil.copy2(file, assets / file.name)
            (assets / file.name).chmod(0o600)
    return destination


def restore_state(backup_dir, destination):
    backup = Path(backup_dir)
    destination = Path(destination)
    if destination.exists() and any(destination.iterdir()):
        raise ValueError("Restore only into a new or empty directory")
    database = backup / "library.sqlite3"
    if not database.is_file() or database.is_symlink():
        raise ValueError("Missing database backup")
    with sqlite3.connect(database) as source:
        if source.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise ValueError("Backup database is not valid")
    destination.mkdir(parents=True, exist_ok=True, mode=0o700)
    shutil.copy2(database, destination / "library.sqlite3")
    (destination / "library.sqlite3").chmod(0o600)
    (destination / "uploads").mkdir(mode=0o700, exist_ok=True)
    for file in (backup / "uploads").iterdir():
        if file.is_symlink() or not file.is_file():
            raise ValueError("Unexpected asset in backup")
        shutil.copy2(file, destination / "uploads" / file.name)
        (destination / "uploads" / file.name).chmod(0o600)
    with sqlite3.connect(destination / "library.sqlite3") as db:
        db.execute("DELETE FROM sessions")
        db.execute("DELETE FROM login_attempts")
    return destination
