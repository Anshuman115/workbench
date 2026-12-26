"""View of the skills repository. Its files are the only copy; nothing is stored here.

This app can only read them. Changes go through scripts/skills_editor.py on the host.
"""
import hashlib
import json
import socket
from pathlib import Path

from flask import abort, current_app, jsonify

from .markdown_notes import MAX_CONTENT, render, split_frontmatter
from .security import json_body


def root():
    folder = Path(current_app.config["SKILLS_DIR"])
    if not (folder / "workflow.json").is_file():
        abort(503, description="The workflow files are not on this server")
    return folder


def ask_editor(**request):
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as link:
            link.settimeout(80)
            link.connect(current_app.config["SKILLS_SOCKET"])
            link.sendall(json.dumps(request).encode("utf-8") + b"\n")
            with link.makefile("rb") as stream:
                reply = json.loads(stream.readline())
    except (OSError, ValueError):
        abort(503, description="Editing is not available right now. Try again in a minute.")
    status = reply.pop("status")
    if status != 200:
        abort(status, description=reply["error"])
    return reply


def check_prompt(name, file, content):
    if not isinstance(content, str) or not content.strip() or len(content) > MAX_CONTENT or "\x00" in content:
        abort(400, description="The prompt is empty or too long")
    if file == "SKILL.md":
        meta, body = split_frontmatter(content)
        if meta.get("name") != name or not meta.get("description") or not body.strip():
            abort(400, description=f"Keep the first lines between --- with name: {name} and a description. Agents need them to find this prompt.")


def register(app):
    @app.get("/api/workflow")
    def workflow():
        return jsonify(json.loads((root() / "workflow.json").read_text("utf-8")))

    @app.get("/api/skills/<name>")
    def skill(name):
        folders = {item.name: item for item in (root() / "skills").iterdir() if (item / "SKILL.md").is_file()}
        if name not in folders:
            abort(404, description="That step does not exist")
        description, files = "", []
        for path in sorted(folders[name].glob("*.md"), key=lambda item: (item.name != "SKILL.md", item.name)):
            payload = path.read_bytes()
            source = payload.decode("utf-8")
            body = source
            if path.name == "SKILL.md":
                meta, body = split_frontmatter(source)
                description = meta.get("description", "")
            files.append({"name": path.name, "html": render(body, literal_html=True), "source": source, "base": hashlib.sha256(payload).hexdigest()})
        return jsonify(name=name, description=description, files=files)

    @app.put("/api/skills/<name>/<file>")
    def save_prompt(name, file):
        body = json_body()
        content = body.get("content")
        check_prompt(name, file, content)
        return jsonify(ask_editor(action="save", skill=name, file=file, content=content.replace("\r\n", "\n"), base=body.get("base")))

    @app.get("/api/skills/<name>/<file>/versions")
    def prompt_versions(name, file):
        return jsonify(ask_editor(action="history", skill=name, file=file))

    @app.get("/api/skills/<name>/<file>/versions/<commit>")
    def prompt_version(name, file, commit):
        return jsonify(ask_editor(action="version", skill=name, file=file, commit=commit))

    @app.post("/api/skills/<name>/<file>/restore")
    def restore_prompt(name, file):
        body = json_body()
        return jsonify(ask_editor(action="restore", skill=name, file=file, commit=body.get("commit"), base=body.get("base")))
