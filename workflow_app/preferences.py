import json

from flask import abort, jsonify
from .security import json_body
from .storage import get_db

# style.css has one rule for each of these values.
OPTIONS = {
    "mode": ("system", "light", "dark", "black"),
    "hue": tuple(range(0, 360, 30)),
    "tint": ("none", "soft", "medium", "strong"),
}
DEFAULT = {"mode": "dark", "hue": 270, "tint": "soft"}


def valid(name, value):
    return type(value) is type(DEFAULT[name]) and value in OPTIONS[name]


def read(db=None):
    db = db or get_db()
    row = db.execute("SELECT value FROM settings WHERE key='appearance'").fetchone()
    try:
        stored = json.loads(row[0]) if row else {}
    except ValueError:
        stored = {}
    if not isinstance(stored, dict):
        stored = {}
    return {name: stored[name] if valid(name, stored.get(name)) else default for name, default in DEFAULT.items()}


def register(app):
    @app.get("/api/preferences")
    def read_preferences():
        return jsonify(appearance=read(), options=OPTIONS)

    @app.put("/api/preferences")
    def save_preferences():
        body = json_body()
        for name, value in body.items():
            if name not in OPTIONS or not valid(name, value):
                abort(400, description="Choose one of the listed appearance options")
        data = {**read(), **body}
        db = get_db()
        with db:
            db.execute("INSERT INTO settings(key, value) VALUES ('appearance', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (json.dumps(data),))
        return jsonify(appearance=data)
