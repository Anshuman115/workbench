import datetime
import json
import re
import uuid
from urllib.parse import urlsplit

from flask import Response, abort, jsonify, request

from .security import json_body
from .storage import get_db, project_path

KINDS = {"inspiration": "Inspirations", "workflow": "Workflows", "skill": "Skills", "resource": "Resources", "tool": "Tools", "prompt": "Prompts", "note": "Notes"}
LEGACY_KINDS = {"software": "tool", "template": "resource"}
STATUSES = {"inbox": "Inbox", "reference": "Reference", "trying": "Trying", "adopted": "Adopted", "rejected": "Not for me"}
FIELDS = ("kind", "title", "url", "summary", "content", "tags", "status", "favorite", "archived", "image_id", "folder", "project", "stages", "trigger")
STAGE_TEXT = (("name", 160), ("purpose", 1000), ("inputs", 1000), ("outputs", 1000), ("instructions", 20000))


def timestamp():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def text(value, name, maximum):
    if not isinstance(value, str) or len(value) > maximum or "\x00" in value:
        abort(400, description=f"Invalid {name}")
    return value


def validate_stages(value):
    if not isinstance(value, list) or len(value) > 60:
        abort(400, description="A workflow keeps at most 60 stages")
    stages = []
    for item in value:
        if not isinstance(item, dict) or set(item) - {"name", "purpose", "inputs", "outputs", "instructions", "refs"}:
            abort(400, description="Invalid workflow stage")
        stage = {}
        for name, limit in STAGE_TEXT:
            stage[name] = text(item.get(name, ""), "stage " + name, limit).strip()
        refs = item.get("refs", [])
        if not isinstance(refs, list) or len(refs) > 20:
            abort(400, description="A stage links at most 20 references")
        clean_refs = []
        for ref in refs:
            ref = text(ref, "stage reference", 160).strip()
            if ref and ref not in clean_refs:
                clean_refs.append(ref)
        stage["refs"] = clean_refs
        if not stage["name"] and not stage["instructions"]:
            continue
        stages.append(stage)
    return stages


def validate_entry(data, require_image=True):
    kind = data.get("kind", "note")
    if isinstance(kind, str):
        kind = LEGACY_KINDS.get(kind, kind)
    status = data.get("status", "inbox")
    if not isinstance(kind, str) or kind not in KINDS or not isinstance(status, str) or status not in STATUSES:
        abort(400, description="Choose a recognised type and status")
    url = text(data.get("url", ""), "URL", 4096).strip()
    if url:
        try:
            parsed = urlsplit(url)
            valid = parsed.scheme in ("http", "https") and parsed.hostname and not parsed.username and not parsed.password and not any(c.isspace() or ord(c) < 32 for c in url)
            _port = parsed.port
        except ValueError:
            valid = False
        if not valid:
            abort(400, description="Use an http or https URL without embedded credentials")
    folder = text(data.get("folder", ""), "folder", 120).strip()
    project = project_path(text(data.get("project", ""), "project", 300).strip(), folder)
    if project:
        existing = get_db().execute("SELECT name FROM projects WHERE name=? COLLATE NOCASE", (project,)).fetchone()
        if existing:
            project = existing[0]
    trigger = text(data.get("trigger", ""), "trigger", 400).strip()
    stages = validate_stages(data.get("stages") or [])
    title = text(data.get("title", ""), "title", 240).strip()
    content = text(data.get("content", ""), "content", 200000)
    if not title:
        first_line = content.strip().split("\n")[0].strip()[:120] if content.strip() else ""
        if first_line and kind == "note":
            first_line = re.sub(r"^#{1,6}[ \t]+", "", first_line).rstrip("#").strip()[:120]
        title = first_line if kind in ("note", "prompt") and first_line else (urlsplit(url).hostname if url else "") or first_line or project[:240]
    if not title and kind != "inspiration":
        abort(400, description="Add a title, note or source")
    if not title:
        title = "Untitled screenshot"
    summary = text(data.get("summary", ""), "summary", 4000)
    tags = data.get("tags", [])
    if not isinstance(tags, list) or len(tags) > 30:
        abort(400, description="Tags must be a list of at most 30 short labels")
    clean_tags = []
    for tag in tags:
        tag = text(tag, "tag", 60).strip()
        if tag and tag not in clean_tags:
            clean_tags.append(tag)
    for name in ("favorite", "archived"):
        if type(data.get(name, False)) is not bool:
            abort(400, description=f"Invalid {name}")
    image_id = data.get("image_id")
    if image_id is not None:
        if not isinstance(image_id, str) or len(image_id) > 80:
            abort(400, description="Invalid image")
        if not get_db().execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='assets'").fetchone() or not get_db().execute("SELECT 1 FROM assets WHERE id=?", (image_id,)).fetchone():
            abort(400, description="Upload an image before attaching it")
    if require_image and kind == "inspiration" and not image_id:
        abort(400, description="An inspiration needs a screenshot, not a website link")
    return {"_title_user": bool(str(data.get("title", "")).strip()), "_description_user": bool((content + summary).strip()), "kind": kind, "status": status, "url": url, "title": title, "summary": summary, "content": content, "tags": clean_tags, "favorite": data.get("favorite", False), "archived": data.get("archived", False), "image_id": image_id, "folder": folder, "project": project, "stages": stages, "trigger": trigger}


def entry_record(row, include_content=True):
    data = dict(row)
    data["tags"] = json.loads(data["tags"])
    data["stages"] = json.loads(data.get("stages") or "[]")
    data["kind"] = LEGACY_KINDS.get(data["kind"], data["kind"])
    data["favorite"] = bool(data["favorite"])
    data["archived"] = bool(data["archived"])
    data["image_url"] = "/assets/" + data["image_id"] if data["image_id"] else None
    data["stage_count"] = len(data["stages"])
    data["collections"] = [r[0] for r in get_db().execute("SELECT collection_id FROM collection_entries WHERE entry_id=? ORDER BY collection_id", (data["id"],))]
    if data["kind"] == "resource":
        description = data["content"] if data["content"].strip() else data["summary"]
        data["description"] = description if include_content else description[:2000]
        data["logo_url"] = "/assets/" + data["logo_id"] if data.get("logo_id") else None
        job = get_db().execute("SELECT state,error FROM enrichment_jobs WHERE entry_id=?", (data["id"],)).fetchone()
        data["enrichment_state"] = job["state"] if job else "idle"
        data["enrichment_error"] = job["error"] if job else ""
    if not include_content:
        data.pop("content", None)
        data.pop("stages", None)
    return data


def fetch_entry(entry_id):
    row = get_db().execute("SELECT * FROM entries WHERE id=?", (entry_id,)).fetchone()
    if row is None:
        abort(404, description="Entry not found")
    return entry_record(row)


def record_revision(db, entry_id):
    data = entry_record(db.execute("SELECT * FROM entries WHERE id=?", (entry_id,)).fetchone())
    data["organisation"] = "projects"
    db.execute("INSERT INTO revisions(entry_id, version, data, created_at) VALUES (?, ?, ?, ?)", (entry_id, data["version"], json.dumps(data), timestamp()))


def replace_memberships(db, entry_id, collection_ids):
    if not isinstance(collection_ids, list) or len(collection_ids) > 100 or any(not isinstance(c, str) for c in collection_ids):
        abort(400, description="Invalid collections")
    ids = list(dict.fromkeys(collection_ids))
    for collection_id in ids:
        if not db.execute("SELECT 1 FROM collections WHERE id=?", (collection_id,)).fetchone():
            abort(400, description="A selected collection no longer exists")
    current = {r[0] for r in db.execute("SELECT collection_id FROM collection_entries WHERE entry_id=?", (entry_id,))}
    for collection_id in current - set(ids):
        db.execute("DELETE FROM collection_entries WHERE collection_id=? AND entry_id=?", (collection_id, entry_id))
    for collection_id in set(ids) - current:
        position = db.execute("SELECT coalesce(max(position), -1)+1 FROM collection_entries WHERE collection_id=?", (collection_id,)).fetchone()[0]
        db.execute("INSERT INTO collection_entries(collection_id, entry_id, position) VALUES (?, ?, ?)", (collection_id, entry_id, position))
    for collection_id in current ^ set(ids):
        db.execute("UPDATE collections SET version=version+1, updated_at=? WHERE id=?", (timestamp(), collection_id))


def insert_entry(db, data, entry_id=None, collections=None):
    entry_id = entry_id or uuid.uuid4().hex
    now = timestamp()
    if data["project"]:
        db.execute("INSERT OR IGNORE INTO projects(name) VALUES (?)", (data["project"],))
    db.execute("INSERT INTO entries(id, kind, title, url, summary, content, tags, status, favorite, archived, image_id, folder, project, stages, trigger, version, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)", (entry_id, data["kind"], data["title"], data["url"], data["summary"], data["content"], json.dumps(data["tags"]), data["status"], int(data["favorite"]), int(data["archived"]), data["image_id"], data["folder"], data["project"], json.dumps(data["stages"]), data["trigger"], now, now))
    if collections is not None:
        replace_memberships(db, entry_id, collections)
    from .resource_enrichment import track_created
    track_created(db, entry_id, data)
    record_revision(db, entry_id)
    return entry_id


def update_entry(db, entry_id, current, patch):
    if type(patch.get("version")) is not int:
        abort(400, description="The entry version is required")
    if patch["version"] != current["version"]:
        abort(409, description="This entry changed in another session. Your changes have not been saved; reload the current version before retrying.")
    merged = {**current, "folder": "", **{k: v for k, v in patch.items() if k in FIELDS}}
    if patch.get("organisation") == "projects":
        merged["folder"] = ""
    data = validate_entry(merged)
    if "folder" not in patch or patch.get("organisation") == "projects":
        data["folder"] = text(patch.get("folder", current["folder"]), "folder", 120)
    if data["project"]:
        db.execute("INSERT OR IGNORE INTO projects(name) VALUES (?)", (data["project"],))
    db.execute("UPDATE entries SET kind=?, title=?, url=?, summary=?, content=?, tags=?, status=?, favorite=?, archived=?, image_id=?, folder=?, project=?, stages=?, trigger=?, version=version+1, updated_at=? WHERE id=? AND version=?", (data["kind"], data["title"], data["url"], data["summary"], data["content"], json.dumps(data["tags"]), data["status"], int(data["favorite"]), int(data["archived"]), data["image_id"], data["folder"], data["project"], json.dumps(data["stages"]), data["trigger"], timestamp(), entry_id, current["version"]))
    if "collections" in patch:
        replace_memberships(db, entry_id, patch["collections"])
    from .resource_enrichment import track_updated
    track_updated(db, entry_id, current, patch)
    record_revision(db, entry_id)


def markdown(data):
    lines = ["---", "title: " + json.dumps(data["title"], ensure_ascii=False), "kind: " + data["kind"], "status: " + data["status"], "tags: " + json.dumps(data["tags"], ensure_ascii=False)]
    if data.get("folder"):
        lines.append("folder: " + json.dumps(data["folder"], ensure_ascii=False))
    if data.get("project"):
        lines.append("project: " + json.dumps(data["project"], ensure_ascii=False))
    lines.extend(["source: " + json.dumps(data["url"], ensure_ascii=False), "---", "", "# " + data["title"], ""])
    if data.get("trigger"):
        lines.extend(["**Use when:** " + data["trigger"], ""])
    if data["summary"]:
        lines.extend([data["summary"], ""])
    if data["url"]:
        lines.extend(["Source: " + data["url"], ""])
    if data.get("stages"):
        for index, stage in enumerate(data["stages"], 1):
            lines.extend(["## " + str(index) + ". " + (stage["name"] or "Stage"), "", stage["purpose"], ""])
            if stage["inputs"]:
                lines.extend(["Inputs: " + stage["inputs"], ""])
            if stage["outputs"]:
                lines.extend(["Expected outputs: " + stage["outputs"], ""])
            if stage["instructions"]:
                lines.extend([stage["instructions"], ""])
            if stage["refs"]:
                lines.extend(["References: " + ", ".join(stage["refs"]), ""])
    if data["content"]:
        lines.extend([data["content"], ""])
    return "\n".join(lines)


def register(app):
    @app.post("/api/projects")
    def create_project():
        body = json_body()
        if set(body) != {"name"}:
            abort(400, description="Give the project a name")
        name = text(body["name"], "project name", 300).strip()
        if not name:
            abort(400, description="Give the project a name")
        db = get_db()
        with db:
            cursor = db.execute("INSERT OR IGNORE INTO projects(name) VALUES (?)", (name,))
            created = bool(cursor.rowcount)
        canonical = db.execute("SELECT name FROM projects WHERE name=? COLLATE NOCASE", (name,)).fetchone()[0]
        return jsonify(name=canonical), 201 if created else 200

    @app.get("/api/entries")
    def entries():
        clauses = ["e.archived=?"]
        args: list[object] = [int(request.args.get("archived") == "1")]
        for name in ("kind", "status", "project"):
            if request.args.get(name):
                clauses.append("e." + name + "=?")
                args.append(request.args[name])
        if request.args.get("favorite") == "1":
            clauses.append("e.favorite=1")
        fuzzy_query = request.args.get("q", "").strip()[:200] if request.args.get("kind") == "resource" else ""
        score_select = ""
        score_args = []
        if fuzzy_query:
            clauses.append("resource_score(?, e.title, e.content || ' ' || e.summary)>0")
            args.append(fuzzy_query)
            score_select = ", resource_score(?, e.title, e.content || ' ' || e.summary) AS match_score"
            score_args = [fuzzy_query]
        elif request.args.get("q"):
            q = request.args["q"][:500].replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            clauses.append("(e.title || ' ' || e.summary || ' ' || e.content || ' ' || e.url || ' ' || e.tags) LIKE ? ESCAPE '\\'")
            args.append("%" + q + "%")
        if request.args.get("tag"):
            clauses.append("EXISTS (SELECT 1 FROM json_each(e.tags) WHERE value=?)")
            args.append(request.args["tag"])
        collection = request.args.get("collection")
        join = ""
        order = "match_score DESC, e.updated_at DESC, e.id" if fuzzy_query else "e.updated_at DESC, e.id"
        if collection:
            join = " JOIN collection_entries ce ON ce.entry_id=e.id"
            clauses.append("ce.collection_id=?")
            args.append(collection)
            order = "ce.position, e.updated_at DESC"
        if request.args.get("sort") == "title":
            order = "e.title COLLATE NOCASE, e.id"
        try:
            offset = max(0, int(request.args.get("offset", 0)))
            limit = min(250, max(1, int(request.args.get("limit", 100))))
        except ValueError:
            abort(400, description="Invalid page")
        where = " AND ".join(clauses)
        db = get_db()
        count = db.execute("SELECT count(*) FROM entries e" + join + " WHERE " + where, args).fetchone()[0]
        rows = db.execute("SELECT e.*" + score_select + " FROM entries e" + join + " WHERE " + where + " ORDER BY " + order + " LIMIT ? OFFSET ?", [*score_args, *args, limit, offset]).fetchall()
        return jsonify(entries=[entry_record(row, False) for row in rows], total=count, has_more=offset + len(rows) < count)

    @app.post("/api/entries")
    def create_entry():
        body = json_body()
        unknown = set(body) - set(FIELDS) - {"collections"}
        if unknown:
            abort(400, description="Unrecognised entry fields")
        data = validate_entry(body)
        db = get_db()
        with db:
            entry_id = insert_entry(db, data, collections=body.get("collections"))
        return jsonify(fetch_entry(entry_id)), 201

    @app.get("/api/entries/<entry_id>")
    def entry_detail(entry_id):
        return jsonify(fetch_entry(entry_id))

    @app.patch("/api/entries/<entry_id>")
    def edit_entry(entry_id):
        body = json_body()
        if set(body) - set(FIELDS) - {"version", "collections"}:
            abort(400, description="Unrecognised entry fields")
        db = get_db()
        with db:
            db.execute("BEGIN IMMEDIATE")
            current = fetch_entry(entry_id)
            update_entry(db, entry_id, current, body)
        return jsonify(fetch_entry(entry_id))

    @app.get("/api/entries/<entry_id>/history")
    def history(entry_id):
        fetch_entry(entry_id)
        rows = get_db().execute("SELECT id, version, created_at FROM revisions WHERE entry_id=? ORDER BY id DESC LIMIT 100", (entry_id,)).fetchall()
        return jsonify(revisions=[dict(r) for r in rows])

    @app.post("/api/entries/<entry_id>/restore")
    def restore(entry_id):
        body = json_body()
        revision = get_db().execute("SELECT data FROM revisions WHERE entry_id=? AND id=?", (entry_id, body.get("revision_id"))).fetchone()
        if revision is None:
            abort(404, description="Revision not found")
        data = json.loads(revision["data"])
        db = get_db()
        with db:
            db.execute("BEGIN IMMEDIATE")
            current = fetch_entry(entry_id)
            update_entry(db, entry_id, current, {**data, "version": body.get("version")})
        return jsonify(fetch_entry(entry_id))

    @app.get("/api/entries/<entry_id>/markdown")
    def download_markdown(entry_id):
        data = fetch_entry(entry_id)
        response = Response(markdown(data), mimetype="text/markdown")
        response.headers["Content-Disposition"] = 'attachment; filename="' + data["id"] + '.md"'
        return response

    @app.get("/api/meta")
    def metadata():
        db = get_db()
        total = db.execute("SELECT count(*) FROM entries WHERE archived=0").fetchone()[0]
        tags = db.execute("SELECT DISTINCT value FROM entries, json_each(entries.tags) WHERE archived=0 ORDER BY value COLLATE NOCASE").fetchall()
        counts = {}
        for row in db.execute("SELECT kind, count(*) FROM entries WHERE archived=0 GROUP BY kind"):
            key = LEGACY_KINDS.get(row[0], row[0])
            counts[key] = counts.get(key, 0) + row[1]
        folders = db.execute("SELECT DISTINCT folder FROM entries WHERE archived=0 AND folder<>'' ORDER BY folder COLLATE NOCASE").fetchall()
        projects = db.execute("SELECT name FROM projects ORDER BY name COLLATE NOCASE").fetchall()
        project_counts = {row[0]: row[1] for row in db.execute("SELECT p.name, count(e.id) FROM projects p LEFT JOIN entries e ON e.project=p.name COLLATE NOCASE AND e.archived=0 GROUP BY p.name")}
        stats = {"total": total, "inbox": db.execute("SELECT count(*) FROM entries WHERE archived=0 AND status='inbox'").fetchone()[0], "favorites": db.execute("SELECT count(*) FROM entries WHERE archived=0 AND favorite=1").fetchone()[0], "archived": db.execute("SELECT count(*) FROM entries WHERE archived=1").fetchone()[0]}
        return jsonify(kinds=KINDS, statuses=STATUSES, stats=stats, tags=[r[0] for r in tags], counts=counts, project_counts=project_counts, folders=[r[0] for r in folders], projects=[r[0] for r in projects], deferred={"project_starters": "Project starters are not built yet. Nothing to save here until the structure exists."})
