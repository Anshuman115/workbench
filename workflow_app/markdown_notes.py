import json
import re
from pathlib import Path

import markdown
import nh3
from flask import abort, jsonify, request

from .library import insert_entry, text, validate_entry
from .security import json_body
from .storage import get_db

MAX_CONTENT = 200000
MAX_FILES = 20
MAX_UPLOAD_BYTES = 512 * 1024
MAX_FRONTMATTER = 8000
TEXT_SUFFIXES = (".md", ".markdown", ".mdown", ".mkd", ".txt")

FRONTMATTER = re.compile(r"\A---[ \t]*\n(.*?)\n---[ \t]*(?:\n|\Z)", re.DOTALL)
FIELD_LINE = re.compile(r"[A-Za-z0-9_-]+:.*\Z")
HEADING = re.compile(r"#(?!#)[ \t]+(.*)\Z")

EXTENSIONS = ["fenced_code", "tables", "sane_lists", "nl2br"]
ALLOWED_TAGS = {
    "p", "br", "hr", "strong", "em", "del", "code", "pre", "blockquote",
    "ul", "ol", "li", "h1", "h2", "h3", "h4", "h5", "h6", "a",
    "table", "thead", "tbody", "tr", "th", "td",
}
ALLOWED_ATTRIBUTES = {"a": {"href", "title"}, "code": {"class"}, "ol": {"start"}}


def render(source, literal_html=False):
    if not isinstance(source, str) or len(source) > MAX_CONTENT or "\x00" in source:
        abort(400, description="That note text cannot be rendered")
    converter = markdown.Markdown(extensions=EXTENSIONS, output_format="html")
    if literal_html:
        # Prompts use tags such as <rules> as text, so show them instead of dropping them.
        converter.preprocessors.deregister("html_block")
        converter.inlinePatterns.deregister("html")
    html = converter.convert(source)
    return nh3.clean(
        html,
        tags=ALLOWED_TAGS,
        attributes=ALLOWED_ATTRIBUTES,
        url_schemes={"http", "https", "mailto"},
        link_rel="noopener noreferrer nofollow",
        set_tag_attribute_values={"a": {"target": "_blank"}},
        strip_comments=True,
    )


def unquote(value):
    if len(value) > 1 and value[0] == value[-1] == '"':
        try:
            return str(json.loads(value))
        except json.JSONDecodeError:
            return value[1:-1]
    if len(value) > 1 and value[0] == value[-1] == "'":
        return value[1:-1]
    return value


def split_frontmatter(source):
    match = FRONTMATTER.match(source)
    if match is None or len(match.group(1)) > MAX_FRONTMATTER:
        return {}, source
    meta = {}
    for line in match.group(1).split("\n"):
        if not line.strip():
            continue
        if not FIELD_LINE.match(line):
            return {}, source
        key, _, value = line.partition(":")
        meta[key.strip().lower()] = unquote(value.strip())
    return meta, source[match.end():].removeprefix("\n")


def first_heading(source):
    for line in source.split("\n")[:80]:
        heading = HEADING.match(line.rstrip())
        if heading:
            return heading.group(1).strip().rstrip("#").strip()[:240]
    return ""


def document_title(meta, body, fallback):
    title = str(meta.get("title", "")).strip()[:240] or first_heading(body) or fallback.strip()[:240]
    return title or "Untitled note"


def strip_title_heading(body, title):
    lines = body.split("\n")
    for index, line in enumerate(lines[:80]):
        if not line.strip():
            continue
        heading = HEADING.match(line.rstrip())
        if heading is None or heading.group(1).strip().rstrip("#").strip()[:240] != title:
            return body
        rest = lines[index + 1:]
        if rest and not rest[0].strip():
            rest = rest[1:]
        return "\n".join(rest)
    return body


def read_document(upload, project):
    name = (upload.filename or "").replace("\\", "/").rsplit("/", 1)[-1][:200]
    if not name.lower().endswith(TEXT_SUFFIXES):
        return None, {"name": name, "reason": "not a Markdown or text file"}
    payload = upload.read(MAX_UPLOAD_BYTES + 1)
    if len(payload) > MAX_UPLOAD_BYTES:
        return None, {"name": name, "reason": "larger than 512 KiB"}
    try:
        source = payload.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None, {"name": name, "reason": "not UTF-8 text"}
    source = source.replace("\r\n", "\n").replace("\r", "\n")
    if len(source) > MAX_CONTENT:
        return None, {"name": name, "reason": "longer than 200,000 characters"}
    meta, body = split_frontmatter(source)
    title = document_title(meta, body, Path(name).stem)
    body = strip_title_heading(body, title).rstrip("\n")
    if "\x00" in body:
        return None, {"name": name, "reason": "contains a null byte"}
    if not body.strip():
        return None, {"name": name, "reason": "no text after the title"}
    return {"name": name, "title": title, "content": body, "project": project}, None


def register(app):
    @app.post("/api/notes/preview")
    def preview_note():
        body = json_body()
        if set(body) != {"content"}:
            abort(400, description="Send the note text to render")
        return jsonify(html=render(body["content"]))

    @app.post("/api/notes/import")
    def import_markdown_notes():
        uploads = [item for item in request.files.getlist("files") if item and item.filename]
        if not uploads:
            abort(400, description="Choose one or more Markdown files")
        if len(uploads) > MAX_FILES:
            abort(400, description="Import at most 20 files at once")
        project = text(request.form.get("project", ""), "project", 300).strip()
        prepared, skipped = [], []
        for upload in uploads:
            document, problem = read_document(upload, project)
            if problem:
                skipped.append(problem)
            else:
                prepared.append(document)
        cleaned = [validate_entry({"kind": "note", "title": item["title"], "content": item["content"], "project": item["project"]}) for item in prepared]
        created = []
        if cleaned:
            db = get_db()
            with db:
                for item in cleaned:
                    created.append({"id": insert_entry(db, item), "title": item["title"]})
        return jsonify(imported=len(created), notes=created, skipped=skipped)
