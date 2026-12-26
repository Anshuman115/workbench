import uuid

from flask import abort, jsonify, request

from .library import text, timestamp
from .security import json_body
from .storage import get_db

COLLECTION_KINDS = {"list": "Collection", "moodboard": "Mood board", "workflow": "Ordered workflow"}


def get_collection(collection_id):
    db = get_db()
    row = db.execute("SELECT * FROM collections WHERE id=?", (collection_id,)).fetchone()
    if row is None:
        abort(404, description="Collection not found")
    data = dict(row)
    data["archived"] = bool(data["archived"])
    data["entry_ids"] = [r[0] for r in db.execute("SELECT entry_id FROM collection_entries WHERE collection_id=? ORDER BY position, entry_id", (collection_id,))]
    data["count"] = db.execute("SELECT count(*) FROM collection_entries ce JOIN entries e ON e.id=ce.entry_id WHERE ce.collection_id=? AND e.archived=0", (collection_id,)).fetchone()[0]
    return data


def validate_collection(data):
    name = text(data.get("name", ""), "collection name", 160).strip()
    kind = data.get("kind", "list")
    if not name or not isinstance(kind, str) or kind not in COLLECTION_KINDS:
        abort(400, description="Add a name and choose a recognised collection type")
    archived = data.get("archived", False)
    if type(archived) is not bool:
        abort(400, description="Invalid archive state")
    return {"name": name, "kind": kind, "description": text(data.get("description", ""), "collection description", 4000), "archived": archived}


def register(app):
    @app.get("/api/collections")
    def collection_list():
        ids = get_db().execute("SELECT id FROM collections WHERE archived=? ORDER BY name COLLATE NOCASE", (int(request.args.get("archived") == "1"),)).fetchall()
        return jsonify(collections=[get_collection(r[0]) for r in ids], kinds=COLLECTION_KINDS)

    @app.post("/api/collections")
    def create_collection():
        body = json_body()
        if set(body) - {"name", "kind", "description"}:
            abort(400, description="Unrecognised collection fields")
        data = validate_collection(body)
        collection_id = uuid.uuid4().hex
        now = timestamp()
        with get_db() as db:
            db.execute("INSERT INTO collections(id, name, kind, description, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)", (collection_id, data["name"], data["kind"], data["description"], now, now))
        return jsonify(get_collection(collection_id)), 201

    @app.get("/api/collections/<collection_id>")
    def collection_detail(collection_id):
        return jsonify(get_collection(collection_id))

    @app.patch("/api/collections/<collection_id>")
    def edit_collection(collection_id):
        body = json_body()
        if set(body) - {"version", "name", "kind", "description", "archived", "entry_ids"}:
            abort(400, description="Unrecognised collection fields")
        db = get_db()
        with db:
            db.execute("BEGIN IMMEDIATE")
            current = get_collection(collection_id)
            if type(body.get("version")) is not int:
                abort(400, description="The collection version is required")
            if body["version"] != current["version"]:
                abort(409, description="This collection changed. Reload it before saving again.")
            data = validate_collection({**current, **body})
            if "entry_ids" in body:
                ids = body["entry_ids"]
                if not isinstance(ids, list) or any(not isinstance(i, str) for i in ids) or len(ids) != len(set(ids)) or set(ids) != set(current["entry_ids"]):
                    abort(400, description="Reordering must include every current entry exactly once")
                for position, entry_id in enumerate(ids):
                    db.execute("UPDATE collection_entries SET position=? WHERE collection_id=? AND entry_id=?", (position, collection_id, entry_id))
            db.execute("UPDATE collections SET name=?, kind=?, description=?, archived=?, version=version+1, updated_at=? WHERE id=?", (data["name"], data["kind"], data["description"], int(data["archived"]), timestamp(), collection_id))
        return jsonify(get_collection(collection_id))
