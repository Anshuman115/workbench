import json

from flask import abort, jsonify
from .security import json_body
from .storage import get_db

CANVAS = ("ink", "charcoal", "graphite", "slate")
SIDEBAR = ("void", "dim", "charcoal", "graphite")
DEFAULT = {"canvas": "ink", "sidebar": "dim"}


def read(db=None):
    db = db or get_db()
    row = db.execute("SELECT value FROM settings WHERE key='appearance'").fetchone()
    data = dict(DEFAULT)
    if row is None:
        return data
    try:
        stored = json.loads(row[0])
    except ValueError:
        return data
    if isinstance(stored, dict):
        if stored.get("canvas") in CANVAS:
            data["canvas"] = stored["canvas"]
        if stored.get("sidebar") in SIDEBAR:
            data["sidebar"] = stored["sidebar"]
    return data


def register(app):
    @app.get("/api/preferences")
    def read_preferences():
        return jsonify(appearance=read(), options={"canvas": list(CANVAS), "sidebar": list(SIDEBAR)})

    @app.put("/api/preferences")
    def save_preferences():
        body = json_body()
        if set(body) - {"canvas", "sidebar"}:
            abort(400, description="Unrecognised preference fields")
        current = read()
        if body.get("canvas") is not None and body["canvas"] not in CANVAS:
            abort(400, description="Choose a known page background")
        if body.get("sidebar") is not None and body["sidebar"] not in SIDEBAR:
            abort(400, description="Choose a known sidebar tone")
        data = {"canvas": body.get("canvas", current["canvas"]), "sidebar": body.get("sidebar", current["sidebar"])}
        db = get_db()
        with db:
            db.execute("INSERT INTO settings(key, value) VALUES ('appearance', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (json.dumps(data),))
        return jsonify(appearance=data)
