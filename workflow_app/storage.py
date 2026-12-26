import sqlite3
from pathlib import Path

from flask import current_app, g


def project_path(project, folder):
    if not folder or project == folder or project.endswith(' / ' + folder):
        return project or folder
    return project + ' / ' + folder if project else folder


def get_db():
    if "db" not in g:
        db = sqlite3.connect(Path(current_app.config["STATE_DIR"]) / "library.sqlite3", timeout=15)
        from .resource_search import resource_score
        db.create_function("resource_score", 3, resource_score, deterministic=True)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("PRAGMA busy_timeout = 15000")
        g.db = db
    return g.db


def initialise(app):
    app.teardown_appcontext(close_db)
    root = Path(app.config["STATE_DIR"])
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    (root / "uploads").mkdir(exist_ok=True, mode=0o700)
    (root / "tmp").mkdir(exist_ok=True, mode=0o700)  # The container's TMPDIR. Its /tmp is too small for uploads.
    with app.app_context():
        db = get_db()
        db.execute("PRAGMA journal_mode = WAL")
        db.executescript("""
            CREATE TABLE IF NOT EXISTS entries (
                id TEXT PRIMARY KEY, kind TEXT NOT NULL, title TEXT NOT NULL,
                url TEXT NOT NULL DEFAULT '', summary TEXT NOT NULL DEFAULT '',
                content TEXT NOT NULL DEFAULT '', tags TEXT NOT NULL DEFAULT '[]',
                status TEXT NOT NULL DEFAULT 'inbox', favorite INTEGER NOT NULL DEFAULT 0,
                archived INTEGER NOT NULL DEFAULT 0, image_id TEXT,
                version INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS entries_updated ON entries(updated_at DESC);
            CREATE TABLE IF NOT EXISTS revisions (
                id INTEGER PRIMARY KEY AUTOINCREMENT, entry_id TEXT NOT NULL REFERENCES entries(id),
                version INTEGER NOT NULL, data TEXT NOT NULL, created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS revisions_entry ON revisions(entry_id, id DESC);
            CREATE TABLE IF NOT EXISTS collections (
                id TEXT PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '', archived INTEGER NOT NULL DEFAULT 0,
                version INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS collection_entries (
                collection_id TEXT NOT NULL REFERENCES collections(id),
                entry_id TEXT NOT NULL REFERENCES entries(id), position INTEGER NOT NULL,
                PRIMARY KEY(collection_id, entry_id)
            );
            CREATE TABLE IF NOT EXISTS assets (
                id TEXT PRIMARY KEY, width INTEGER NOT NULL, height INTEGER NOT NULL, created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS enrichment_jobs (entry_id TEXT PRIMARY KEY REFERENCES entries(id), url TEXT NOT NULL, state TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, next_attempt INTEGER NOT NULL DEFAULT 0, lease TEXT NOT NULL DEFAULT '', lease_until INTEGER NOT NULL DEFAULT 0, error TEXT NOT NULL DEFAULT '');
            CREATE TABLE IF NOT EXISTS projects (name TEXT PRIMARY KEY COLLATE NOCASE);
            CREATE TABLE IF NOT EXISTS capture_keys (id TEXT PRIMARY KEY, name TEXT NOT NULL, key_hash TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS sessions (
                token_hash TEXT PRIMARY KEY, csrf TEXT NOT NULL, expires INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS login_attempts (
                client TEXT PRIMARY KEY, failures INTEGER NOT NULL, reset_at INTEGER NOT NULL
            );
        """)
        db.execute("BEGIN IMMEDIATE")
        columns = {row[1] for row in db.execute("PRAGMA table_info(entries)")}
        for name, definition in (("folder", "TEXT NOT NULL DEFAULT ''"), ("project", "TEXT NOT NULL DEFAULT ''"), ("stages", "TEXT NOT NULL DEFAULT '[]'"), ("trigger", "TEXT NOT NULL DEFAULT ''"), ("title_user", "INTEGER NOT NULL DEFAULT 1"), ("description_user", "INTEGER NOT NULL DEFAULT 1"), ("logo_id", "TEXT")):
            if name not in columns:
                db.execute("ALTER TABLE entries ADD COLUMN " + name + " " + definition)
        job_columns = {row[1] for row in db.execute("PRAGMA table_info(enrichment_jobs)")}
        for name, definition in (("capture", "TEXT NOT NULL DEFAULT ''"), ("sort", "INTEGER NOT NULL DEFAULT 0")):
            if name not in job_columns:
                db.execute("ALTER TABLE enrichment_jobs ADD COLUMN " + name + " " + definition)
        if not db.execute("SELECT 1 FROM settings WHERE key='projects_unified_v1'").fetchone():
            for row in db.execute("SELECT id, project, folder FROM entries").fetchall():
                name = project_path(row['project'], row['folder'])
                db.execute("UPDATE entries SET project=? WHERE id=?", (name, row['id']))
            db.execute("INSERT OR IGNORE INTO settings(key, value) VALUES ('projects_unified_v1', '1')")
        if not db.execute("SELECT 1 FROM settings WHERE key='resource_enrichment_v1'").fetchone():
            db.execute("UPDATE entries SET description_user=0 WHERE kind='resource' AND trim(content)='' AND trim(summary)=''")
            db.execute("INSERT OR IGNORE INTO enrichment_jobs(entry_id,url,state) SELECT id,url,'pending' FROM entries WHERE kind='resource' AND archived=0 AND url<>''")
            db.execute("INSERT OR IGNORE INTO settings(key,value) VALUES ('resource_enrichment_v1','1')")
        db.execute("INSERT OR IGNORE INTO projects(name) SELECT DISTINCT project FROM entries WHERE project<>''")
        db.commit()
        if app.config.get("PASSWORD_HASH"):
            db.execute("INSERT OR IGNORE INTO settings(key, value) VALUES ('password_hash', ?)", (app.config["PASSWORD_HASH"],))
            db.commit()
        if not db.execute("SELECT 1 FROM settings WHERE key='password_hash'").fetchone():
            raise RuntimeError("Initialise an operator password before starting the application")


def close_db(_error):
    db = g.pop("db", None)
    if db:
        db.close()
