"""The AI model the owner chose on the website. The key can be replaced, but the website never shows it again."""
import base64
import io
import json
import re
from urllib.parse import urlsplit

from flask import abort, jsonify
from PIL import Image, ImageDraw

from .library import text
from .model import Model, ModelError
from .security import json_body
from .storage import get_db

ABOUT = "I build software."


def read():
    row = get_db().execute("SELECT value FROM settings WHERE key='model'").fetchone()
    return json.loads(row[0]) if row else None


def public(settings):
    if not settings:
        return {"configured": False}
    return {"configured": True, "url": settings["url"], "name": settings["name"], "about": settings["about"], "has_key": bool(settings["key"])}


def clean_address(value):
    url = re.sub(r"(/chat/completions)?/*$", "", text(value, "API address", 2000).strip())
    try:
        parsed = urlsplit(url)
        valid = parsed.scheme in ("http", "https") and parsed.hostname and not parsed.username and not parsed.password and not parsed.query and not parsed.fragment and not re.search(r"\s", url)
        _port = parsed.port
    except ValueError:
        valid = False
    if not valid:
        abort(400, description="Use an API address such as https://api.example.com/v1")
    return url


def number_picture(number):
    """A number has one right answer. A colour does not: one model called orange something else."""
    picture = Image.new("RGB", (320, 160), "white")
    ImageDraw.Draw(picture).text((160, 80), number, fill="black", anchor="mm", font_size=96)
    output = io.BytesIO()
    picture.save(output, format="JPEG")
    return base64.b64encode(output.getvalue()).decode()


def register(app):
    @app.get("/api/model")
    def show_model():
        return jsonify(public(read()))

    @app.put("/api/model")
    def save_model():
        body = json_body()
        if set(body) - {"url", "name", "key", "about"}:
            abort(400, description="Unrecognised model settings")
        current = read()
        url = clean_address(body.get("url", ""))
        name = text(body.get("name", ""), "model name", 300).strip()
        if not name:
            abort(400, description="Name the model to use")
        key = text(body.get("key", ""), "API key", 4000).strip()
        if re.search(r"[^\x21-\x7e]", key):
            abort(400, description="The API key contains characters a key cannot have")
        if not key and current and current["key"]:
            # Otherwise a changed address would receive the key that was meant for the old one.
            if url != current["url"]:
                abort(400, description="Enter the API key again for the new address")
            key = current["key"]
        about = text(body.get("about", ""), "description of you", 1000).strip()
        model = Model(url, name, key, timeout=45)
        try:
            answer = model.ask("Which number is in this picture? Reply with the number only.", number_picture("7431"))
        except ModelError as error:
            abort(400, description=f"{error} Nothing was changed.")
        settings = {"url": url, "name": name, "key": key, "about": about}
        with get_db() as db:
            db.execute("INSERT INTO settings(key,value) VALUES ('model',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (json.dumps(settings),))
        return jsonify(**public(settings), reads_images=not model.refused_image and "7431" in answer)

    @app.delete("/api/model")
    def remove_model():
        with get_db() as db:
            db.execute("DELETE FROM settings WHERE key='model'")
        return jsonify(public(None))
