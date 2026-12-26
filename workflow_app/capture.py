"""Saves pages sent by the browser extension, a phone's Share menu or an iPhone Shortcut.

Devices outside the signed-in website use their own key. A key can add items and sort the ones
added this way, and nothing else.
"""
import json
import re
import secrets
import uuid
from urllib.parse import urlsplit

from flask import abort, current_app, jsonify, request

from .library import fetch_entry, insert_entry, text, timestamp, update_entry, validate_entry
from .portability import MAX_IMAGE_BYTES, add_asset, normalise_image
from .resource_enrichment import page_choices, word_choices
from .security import digest, json_body
from .storage import get_db

VIEWS = {"inspiration": "inspirations", "resource": "resources", "tool": "tools", "prompt": "prompts", "note": "notes"}
FIELDS = {"url", "title", "text", "selection", "page", "ai"}
LINK = re.compile(r"https?://[^\s<>\"]+", re.I)


def find_link(*values):
    """Share menus often put the link inside the text field, next to other words."""
    for value in values:
        value = value.strip()
        if re.fullmatch(LINK, value):
            return value
        found = LINK.search(value)
        if found:
            return found[0].rstrip(".,;:!?)]}'")
    abort(400, description="No link was found in what you shared")


def read_capture():
    if request.is_json:
        return json_body(), None
    try:
        body = json.loads(request.form.get("data", ""))
    except ValueError:
        body = None
    if not isinstance(body, dict):
        abort(400, description="Expected a JSON object")
    return body, request.files.get("screenshot")


def read_page(page):
    if not isinstance(page, dict) or set(page) - {"description", "text", "icons"}:
        abort(400, description="Invalid page details")
    icons = page.get("icons", [])
    if not isinstance(icons, list) or len(icons) > 6:
        abort(400, description="Invalid page icons")
    return {
        "description": text(page.get("description", ""), "page description", 2000),
        "text": text(page.get("text", ""), "page text", 20000),
        "icons": [text(icon, "page icon", 4096) for icon in icons],
    }


def reply(entry_id):
    row = get_db().execute("SELECT state,capture FROM enrichment_jobs WHERE entry_id=? AND capture<>''", (entry_id,)).fetchone()
    if row is None:
        abort(404, description="Entry not found")
    entry = fetch_entry(entry_id)
    in_inbox = entry["status"] == "inbox"
    words = word_choices() if json.loads(row["capture"])["selection"] else []
    return jsonify(
        id=entry_id,
        title=entry["title"],
        description=entry["summary"] if entry["kind"] in word_choices() else entry["content"],
        tags=entry["tags"],
        project=entry["project"],
        kind=entry["kind"],
        in_inbox=in_inbox,
        pending=bool(current_app.config.get("ENRICHMENT_TOKEN")) and row["state"] in ("pending", "working"),
        described=row["state"] == "ready",
        choices=words + page_choices(entry),
        path="/#" + ("inbox" if in_inbox else VIEWS[entry["kind"]]) + "/" + entry_id,
    )


def register(app):
    @app.get("/api/capture/check")
    def check_key():
        return jsonify(ok=True)

    @app.post("/api/capture")
    def capture():
        body, screenshot = read_capture()
        if set(body) - FIELDS:
            abort(400, description="Unrecognised capture fields")
        if type(body.get("ai", True)) is not bool:
            abort(400, description="Invalid AI choice")
        shared = {name: text(body.get(name, ""), name, 100000) for name in ("url", "text", "title")}
        url = find_link(*shared.values())
        selection = text(body.get("selection", ""), "selected text", 100000).strip()
        page = read_page(body["page"]) if body.get("page") is not None else None
        title = " ".join(shared["title"].split())[:240]
        if LINK.search(title):
            title = ""
        data = validate_entry({"kind": "note" if selection else "resource", "url": url, "title": title or urlsplit(url).hostname or "", "content": selection})
        image = normalise_image(screenshot.read(MAX_IMAGE_BYTES + 1)) if screenshot else None
        data.update(_title_user=False, _description_user=False, _ai_off=not body.get("ai", True))
        # A link sent on its own was not looked at yet, so it stays in the Inbox after the model describes it.
        data["_capture"] = {"selection": bool(selection), "keep_in_inbox": page is None, **({"page": page} if page else {})}
        db = get_db()
        with db:
            if image:
                data["image_id"] = uuid.uuid4().hex + ".webp"
                add_asset(db, data["image_id"], *image)
            entry_id = insert_entry(db, data)
        return reply(entry_id), 201

    @app.get("/api/capture/<entry_id>")
    def capture_state(entry_id):
        return reply(entry_id)

    @app.patch("/api/capture/<entry_id>")
    def choose_kind(entry_id):
        body = json_body()
        if set(body) != {"kind"}:
            abort(400, description="Choose where this belongs")
        db = get_db()
        with db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT 1 FROM enrichment_jobs WHERE entry_id=? AND capture<>''", (entry_id,)).fetchone():
                abort(404, description="Entry not found")
            current = fetch_entry(entry_id)
            update_entry(db, entry_id, current, {"version": current["version"], "kind": body["kind"], "status": "reference"})
        return reply(entry_id)

    @app.get("/api/capture-keys")
    def list_keys():
        return jsonify(keys=[dict(row) for row in get_db().execute("SELECT id,name,created_at FROM capture_keys ORDER BY created_at")])

    @app.post("/api/capture-keys")
    def create_key():
        body = json_body()
        name = text(body.get("name", ""), "device name", 60).strip()
        if set(body) != {"name"} or not name:
            abort(400, description="Name the device this key is for")
        key = secrets.token_urlsafe(32)
        with get_db() as db:
            db.execute("INSERT INTO capture_keys(id,name,key_hash,created_at) VALUES (?,?,?,?)", (uuid.uuid4().hex, name, digest(key), timestamp()))
        return jsonify(key=key), 201

    @app.delete("/api/capture-keys/<key_id>")
    def revoke_key(key_id):
        with get_db() as db:
            if not db.execute("DELETE FROM capture_keys WHERE id=?", (key_id,)).rowcount:
                abort(404, description="Key not found")
        return jsonify(ok=True)
