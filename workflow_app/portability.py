import io
import json
import re
import stat
import uuid
import warnings
import zipfile
from pathlib import Path, PurePosixPath

from flask import Response, abort, current_app, jsonify, request, send_file
from PIL import Image, ImageOps, UnidentifiedImageError
from pillow_heif import register_heif_opener

from .collections import get_collection, validate_collection
from .library import entry_record, insert_entry, markdown, text, timestamp, validate_entry
from .security import json_body
from .storage import get_db

ASSET_ID = re.compile(r"[a-f0-9]{32}\.webp\Z")
RECORD_ID = re.compile(r"[a-f0-9]{32}\Z")
MAX_IMAGE_BYTES = 25 * 1024 * 1024
MAX_IMAGE_PIXELS = 40_000_000
IMAGE_FORMATS = ("PNG", "JPEG", "WEBP", "TIFF", "BMP", "GIF", "AVIF", "HEIF")
register_heif_opener(thumbnails=False)
MAX_BUNDLE_BYTES = 64 * 1024 * 1024
Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS


def normalise_image(payload):
    if not payload or len(payload) > MAX_IMAGE_BYTES:
        abort(400, description="Choose an image up to 25 MiB")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(payload)) as image:
                if image.format not in IMAGE_FORMATS:
                    abort(400, description="Choose a PNG, JPEG, WebP, HEIC, HEIF, TIFF, BMP, GIF or AVIF image")
                if image.width * image.height > MAX_IMAGE_PIXELS:
                    abort(400, description="This image exceeds 40 megapixels. Resize it before uploading.")
                image.load()
                oriented = ImageOps.exif_transpose(image)
                clean = oriented.convert("RGBA" if "A" in oriented.getbands() or "transparency" in oriented.info else "RGB")
                clean.info.clear()
                output = io.BytesIO()
                clean.save(output, format="WEBP", quality=86, method=4)
                return output.getvalue(), clean.width, clean.height
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, Image.DecompressionBombWarning, ValueError):
        abort(400, description="That file is not a supported image")


def add_asset(db, asset_id, payload, width, height):
    path = Path(current_app.config["STATE_DIR"]) / "uploads" / asset_id
    if db.execute("SELECT 1 FROM assets WHERE id=?", (asset_id,)).fetchone():
        return
    if path.exists():
        abort(409, description="An unindexed image already has this identifier")
    with path.open("xb") as handle:
        handle.write(payload)
    path.chmod(0o600)
    db.execute("INSERT INTO assets(id, width, height, created_at) VALUES (?, ?, ?, ?)", (asset_id, width, height, timestamp()))


def export_data(db):
    return {"format": "anshuman-workflows", "version": 1, "exported_at": timestamp(), "organisation": "projects", "projects": [r[0] for r in db.execute("SELECT name FROM projects ORDER BY name COLLATE NOCASE")], "entries": [entry_record(row) for row in db.execute("SELECT * FROM entries ORDER BY created_at, id")], "collections": [get_collection(r[0]) for r in db.execute("SELECT id FROM collections ORDER BY created_at, id")], "assets": [dict(r) for r in db.execute("SELECT * FROM assets ORDER BY id")]}


def read_import():
    blobs = {}
    if request.is_json:
        return json_body(), blobs
    upload = request.files.get("file")
    if not upload:
        abort(400, description="Choose a JSON, ZIP or Markdown file")
    payload = upload.read(MAX_BUNDLE_BYTES + 1)
    if len(payload) > MAX_BUNDLE_BYTES:
        abort(400, description="Import files must be smaller than 64 MiB")
    filename = (upload.filename or "").lower()
    if filename.endswith(".md"):
        try:
            content = payload.decode("utf-8-sig")
        except UnicodeDecodeError:
            abort(400, description="Markdown must use UTF-8 text")
        title = Path(upload.filename).stem
        return {"format": "anshuman-workflows", "version": 1, "entries": [{"title": title, "kind": "note", "content": content}], "collections": []}, blobs
    if filename.endswith(".zip"):
        try:
            with zipfile.ZipFile(io.BytesIO(payload)) as archive:
                names = archive.namelist()
                if len(names) > 10000 or len(names) != len(set(names)) or sum(i.file_size for i in archive.infolist()) > MAX_BUNDLE_BYTES:
                    abort(400, description="This archive is too large or contains duplicate paths")
                for info in archive.infolist():
                    path = PurePosixPath(info.filename)
                    if path.is_absolute() or ".." in path.parts or "\\" in info.filename or stat.S_ISLNK(info.external_attr >> 16) or info.flag_bits & 1:
                        abort(400, description="Unsafe archive path or encrypted file")
                    if info.filename.startswith("images/"):
                        asset_id = path.name
                        if len(path.parts) != 2 or not ASSET_ID.fullmatch(asset_id):
                            abort(400, description="Invalid image path in archive")
                        blobs[asset_id] = archive.read(info)
                data = json.loads(archive.read("library.json"))
                return data, blobs
        except (zipfile.BadZipFile, KeyError, UnicodeDecodeError, json.JSONDecodeError, RuntimeError):
            abort(400, description="The archive must contain a valid library.json")
    try:
        return json.loads(payload), blobs
    except (json.JSONDecodeError, UnicodeDecodeError):
        abort(400, description="Choose an exported JSON or ZIP library")


def valid_id(value):
    if value is None:
        return uuid.uuid4().hex
    if not isinstance(value, str) or not RECORD_ID.fullmatch(value):
        abort(400, description="Invalid record identifier")
    return value


def import_data(data, blobs):
    if not isinstance(data, dict) or data.get("format") != "anshuman-workflows" or data.get("version") != 1:
        abort(400, description="Unsupported library format")
    entries = data.get("entries", [])
    collections = data.get("collections", [])
    projects = data.get("projects", [])
    if not isinstance(projects, list) or len(projects) > 5000 or any(not isinstance(name, str) or not name.strip() or len(name) > 300 or "\x00" in name for name in projects):
        abort(400, description="Invalid projects")
    if not isinstance(entries, list) or not isinstance(collections, list) or len(entries) > 5000 or len(collections) > 1000:
        abort(400, description="Invalid or oversized library")
    db = get_db()
    prepared_collections = []
    ids = set()
    for row in collections:
        if not isinstance(row, dict):
            abort(400, description="Invalid collection")
        collection_id = valid_id(row.get("id"))
        if collection_id in ids:
            abort(400, description="Duplicate collection identifier")
        ids.add(collection_id)
        order = row.get("entry_ids", [])
        if not isinstance(order, list) or any(not isinstance(i, str) or not RECORD_ID.fullmatch(i) for i in order) or len(order) != len(set(order)):
            abort(400, description="Invalid collection order")
        prepared_collections.append((collection_id, validate_collection(row), order))
    known_collections = {r[0] for r in db.execute("SELECT id FROM collections")} | ids
    prepared_assets = {asset_id: normalise_image(blob) for asset_id, blob in blobs.items()}
    prepared_entries = []
    entry_ids = set()
    for row in entries:
        if not isinstance(row, dict):
            abort(400, description="Invalid entry")
        entry_id = valid_id(row.get("id"))
        if entry_id in entry_ids:
            abort(400, description="Duplicate entry identifier")
        entry_ids.add(entry_id)
        memberships = row.get("collections", [])
        if not isinstance(memberships, list) or any(not isinstance(i, str) or i not in known_collections for i in memberships):
            abort(400, description="An entry references an unknown collection")
        image_id = row.get("image_id")
        if image_id is not None and (not isinstance(image_id, str) or not ASSET_ID.fullmatch(image_id) or (image_id not in prepared_assets and not db.execute("SELECT 1 FROM assets WHERE id=?", (image_id,)).fetchone())):
            abort(400, description="This library contains missing images. Import the ZIP export instead.")
        clean = validate_entry({**row, "image_id": None, **({"folder": ""} if data.get("organisation") == "projects" else {})}, require_image=False)
        if data.get("organisation") == "projects":
            clean["folder"] = text(row.get("folder", ""), "folder", 120)
        clean["image_id"] = image_id
        logo_id = row.get("logo_id")
        if logo_id is not None and (not isinstance(logo_id, str) or not ASSET_ID.fullmatch(logo_id) or (logo_id not in prepared_assets and not db.execute("SELECT 1 FROM assets WHERE id=?", (logo_id,)).fetchone())):
            abort(400, description="This library contains missing site icons. Import the ZIP export instead.")
        clean["_logo_id"] = logo_id
        clean["_ai_off"] = row.get("enrichment_state") == "off"
        prepared_entries.append((entry_id, clean, memberships))
    available_entries = {r[0] for r in db.execute("SELECT id FROM entries")} | entry_ids
    if any(any(i not in available_entries for i in order) for _id, _data, order in prepared_collections):
        abort(400, description="A collection references a missing entry")
    imported = skipped = new_collections = 0
    with db:
        db.execute("BEGIN IMMEDIATE")
        for name in projects:
            db.execute("INSERT OR IGNORE INTO projects(name) VALUES (?)", (name.strip(),))
        created_collections = set()
        for collection_id, clean, _order in prepared_collections:
            if not db.execute("SELECT 1 FROM collections WHERE id=?", (collection_id,)).fetchone():
                now = timestamp()
                db.execute("INSERT INTO collections(id, name, kind, description, archived, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)", (collection_id, clean["name"], clean["kind"], clean["description"], int(clean["archived"]), now, now))
                created_collections.add(collection_id)
                new_collections += 1
        for asset_id, (payload, width, height) in prepared_assets.items():
            add_asset(db, asset_id, payload, width, height)
        for entry_id, clean, memberships in prepared_entries:
            if db.execute("SELECT 1 FROM entries WHERE id=?", (entry_id,)).fetchone():
                skipped += 1
            else:
                insert_entry(db, clean, entry_id=entry_id, collections=memberships)
                imported += 1
        for collection_id, _clean, order in prepared_collections:
            if collection_id in created_collections:
                for position, entry_id in enumerate(order):
                    db.execute("INSERT INTO collection_entries(collection_id, entry_id, position) VALUES (?, ?, ?) ON CONFLICT(collection_id, entry_id) DO UPDATE SET position=excluded.position", (collection_id, entry_id, position))
    return {"imported": imported, "skipped": skipped, "collections_imported": new_collections}


def register(app):
    @app.post("/api/assets")
    def upload_image():
        upload = request.files.get("file")
        if upload is None:
            abort(400, description="Choose an image")
        payload, width, height = normalise_image(upload.read(MAX_IMAGE_BYTES + 1))
        asset_id = uuid.uuid4().hex + ".webp"
        with get_db() as db:
            add_asset(db, asset_id, payload, width, height)
        return jsonify(id=asset_id, width=width, height=height, url="/assets/" + asset_id), 201

    @app.get("/assets/<asset_id>")
    def image(asset_id):
        if not ASSET_ID.fullmatch(asset_id) or not get_db().execute("SELECT 1 FROM assets WHERE id=?", (asset_id,)).fetchone():
            abort(404, description="Image not found")
        path = Path(app.config["STATE_DIR"]) / "uploads" / asset_id
        if not path.is_file() or path.is_symlink():
            abort(404, description="Image not found")
        return send_file(path, mimetype="image/webp", conditional=False)

    @app.get("/api/export")
    def export():
        db = get_db()
        with db:
            db.execute("BEGIN")
            data = export_data(db)
        if request.args.get("format") == "zip":
            buffer = io.BytesIO()
            with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
                archive.writestr("library.json", json.dumps(data, indent=2, ensure_ascii=False))
                for entry in data["entries"]:
                    archive.writestr("entries/" + entry["id"] + ".md", markdown(entry))
                for asset in data["assets"]:
                    if ASSET_ID.fullmatch(asset["id"]):
                        path = Path(app.config["STATE_DIR"]) / "uploads" / asset["id"]
                        if path.is_file() and not path.is_symlink():
                            archive.write(path, "images/" + asset["id"])
            buffer.seek(0)
            return send_file(buffer, mimetype="application/zip", as_attachment=True, download_name="workbench.zip")
        response = jsonify(data)
        response.headers["Content-Disposition"] = 'attachment; filename="workbench.json"'
        return response

    @app.post("/api/import")
    def import_library():
        data, blobs = read_import()
        return jsonify(import_data(data, blobs))
