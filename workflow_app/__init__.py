import os
import secrets
from pathlib import Path

from flask import Flask, jsonify, request
from werkzeug.exceptions import HTTPException
from werkzeug.middleware.proxy_fix import ProxyFix

from . import capture, collections, library, markdown_notes, model_settings, portability, preferences, resource_enrichment, security, skills, storage, web


def worker_token(path):
    """The app makes the worker's credential once and shares it through a volume only those two can read."""
    if not path.exists():
        draft = path.with_name(f"{path.name}.{os.getpid()}")
        draft.touch(mode=0o600)
        draft.write_text(secrets.token_urlsafe(32))
        try:
            os.link(draft, path)
        except FileExistsError:
            pass  # Another web process made it first.
        draft.unlink()
    return path.read_text().strip()


def create_app(config=None):
    app = Flask(__name__, static_folder=None)
    app.config.update(
        STATE_DIR=os.environ.get("WORKFLOW_STATE_DIR", "/var/lib/workbench"),
        SKILL_REPOS=os.environ.get("WORKFLOW_SKILL_REPOS", ""),
        SKILL_KEY_FILE=os.environ.get("WORKFLOW_SKILL_KEY_FILE", "/dev/null"),
        PASSWORD_HASH=None,
        COOKIE_SECURE=True,
        PUBLIC_ORIGIN=os.environ.get("WORKFLOW_PUBLIC_ORIGIN", "https://localhost"),
        MAX_CONTENT_LENGTH=65 * 1024 * 1024,
    )
    if config:
        app.config.update(config)
    token_file = os.environ.get("WORKFLOW_ENRICHMENT_TOKEN_FILE")
    if token_file:
        app.config["ENRICHMENT_TOKEN"] = worker_token(Path(token_file))
    app.config["COOKIE_NAME"] = "__Host-workflow_session" if app.config["COOKIE_SECURE"] else "workflow_session"
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)
    storage.initialise(app)
    security.register(app)
    library.register(app)
    resource_enrichment.register(app)
    capture.register(app)
    model_settings.register(app)
    collections.register(app)
    preferences.register(app)
    portability.register(app)
    markdown_notes.register(app)
    skills.register(app)
    web.register(app)

    @app.errorhandler(HTTPException)
    def http_error(error):
        return jsonify(error=error.description), error.code

    return app
