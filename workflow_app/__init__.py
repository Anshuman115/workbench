import os
from pathlib import Path

from flask import Flask, jsonify, request
from werkzeug.exceptions import HTTPException
from werkzeug.middleware.proxy_fix import ProxyFix

from . import capture, collections, library, markdown_notes, portability, preferences, resource_enrichment, security, skills, storage, web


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
        app.config["ENRICHMENT_TOKEN"] = Path(token_file).read_text().strip()
    app.config["COOKIE_NAME"] = "__Host-workflow_session" if app.config["COOKIE_SECURE"] else "workflow_session"
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)
    storage.initialise(app)
    security.register(app)
    library.register(app)
    resource_enrichment.register(app)
    capture.register(app)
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
