import hashlib
import secrets
import time
from urllib.parse import urlsplit

from flask import abort, current_app, g, jsonify, redirect, request
from werkzeug.security import check_password_hash, generate_password_hash

from .storage import get_db

SESSION_SECONDS = 7 * 24 * 60 * 60


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def json_body():
    value = request.get_json(silent=True)
    if not isinstance(value, dict):
        abort(400, description="Expected a JSON object")
    return value


def validate_origin():
    origin = request.headers.get("Origin")
    if origin and origin != current_app.config["PUBLIC_ORIGIN"]:
        abort(403, description="This request came from another origin")
    if request.headers.get("Sec-Fetch-Site") == "cross-site":
        abort(403, description="Cross-site requests are not allowed")


def current_session():
    token = request.cookies.get(current_app.config["COOKIE_NAME"], "")
    if not token or len(token) > 200:
        return None
    return get_db().execute("SELECT * FROM sessions WHERE token_hash=? AND expires>?", (digest(token), int(time.time()))).fetchone()


def session_response():
    token = secrets.token_urlsafe(32)
    csrf = secrets.token_urlsafe(32)
    db = get_db()
    with db:
        db.execute("INSERT INTO sessions(token_hash, csrf, expires) VALUES (?, ?, ?)", (digest(token), csrf, int(time.time()) + SESSION_SECONDS))
    response = jsonify(authenticated=True, csrf=csrf)
    response.set_cookie(current_app.config["COOKIE_NAME"], token, max_age=SESSION_SECONDS, secure=current_app.config["COOKIE_SECURE"], httponly=True, samesite="Lax", path="/")
    return response


def register(app):
    @app.before_request
    def guard():
        if app.config["COOKIE_SECURE"] and not request.is_secure and request.path != "/api/health":
            target = app.config["PUBLIC_ORIGIN"].rstrip("/") + request.full_path.removesuffix("?")
            return redirect(target, code=308)
        g.auth = current_session()
        if (request.path == "/api/capture" or request.path.startswith("/api/capture/")) and "Authorization" in request.headers:
            # No origin check: extensions have their own origin, and no website can know this key.
            supplied = request.headers["Authorization"].removeprefix("Bearer ")
            if not get_db().execute("SELECT 1 FROM capture_keys WHERE key_hash=?", (digest(supplied),)).fetchone():
                return jsonify(error="This capture key was not recognised. Create a new one in Workbench settings."), 401
            return None
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            validate_origin()
        if request.path.startswith("/api/enrichment/worker/"):
            configured = current_app.config.get("ENRICHMENT_TOKEN", "")
            supplied = request.headers.get("Authorization", "")
            if not configured or not secrets.compare_digest(supplied.encode("utf-8"), ("Bearer " + configured).encode("utf-8")):
                return jsonify(error="Worker authorisation required"), 401
            return None
        private = request.path.startswith(("/api/", "/assets/", "/static/app"))
        public_api = request.path in ("/api/auth/login", "/api/health")
        if private and not public_api and not g.auth:
            return jsonify(error="Sign in to continue"), 401
        if private and not public_api and request.method not in ("GET", "HEAD", "OPTIONS"):
            supplied = request.headers.get("X-CSRF-Token", "")
            if not supplied or not secrets.compare_digest(supplied, g.auth["csrf"]):
                abort(403, description="Session verification failed. Reload and try again.")

    @app.after_request
    def headers(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        response.headers["Content-Security-Policy"] = "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
        if app.config["COOKIE_SECURE"] and request.is_secure:
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        return response

    @app.get("/api/health")
    def health():
        return jsonify(status="ok")

    @app.post("/api/auth/login")
    def login():
        body = json_body()
        password = body.get("password", "")
        if not isinstance(password, str) or len(password) > 1024:
            abort(400, description="Invalid password")
        db = get_db()
        client = digest(request.remote_addr or "unknown")
        now = int(time.time())
        row = db.execute("SELECT * FROM login_attempts WHERE client=?", (client,)).fetchone()
        if row and row["reset_at"] > now and row["failures"] >= 8:
            response = jsonify(error="Too many attempts. Try again in a few minutes.")
            response.status_code = 429
            response.headers["Retry-After"] = str(row["reset_at"] - now)
            return response
        stored = db.execute("SELECT value FROM settings WHERE key='password_hash'").fetchone()["value"]
        if not check_password_hash(stored, password):
            failures = row["failures"] + 1 if row and row["reset_at"] > now else 1
            reset = row["reset_at"] if row and row["reset_at"] > now else now + 600
            with db:
                db.execute("INSERT INTO login_attempts(client, failures, reset_at) VALUES (?, ?, ?) ON CONFLICT(client) DO UPDATE SET failures=excluded.failures, reset_at=excluded.reset_at", (client, failures, reset))
            return jsonify(error="That password was not recognised"), 401
        with db:
            db.execute("DELETE FROM login_attempts WHERE client=?", (client,))
        return session_response()

    @app.get("/api/session")
    def session_info():
        return jsonify(authenticated=True, csrf=g.auth["csrf"])

    @app.post("/api/auth/logout")
    def logout():
        with get_db() as db:
            db.execute("DELETE FROM sessions WHERE token_hash=?", (g.auth["token_hash"],))
        response = jsonify(ok=True)
        response.delete_cookie(app.config["COOKIE_NAME"], secure=app.config["COOKIE_SECURE"], httponly=True, samesite="Lax", path="/")
        return response

    @app.post("/api/auth/password")
    def password_change():
        body = json_body()
        old = body.get("current_password", "")
        new = body.get("new_password", "")
        if not isinstance(old, str) or not isinstance(new, str) or not 12 <= len(new) <= 1024:
            abort(400, description="Use a new password of at least 12 characters")
        db = get_db()
        stored = db.execute("SELECT value FROM settings WHERE key='password_hash'").fetchone()["value"]
        if not check_password_hash(stored, old):
            return jsonify(error="Current password was not recognised"), 401
        with db:
            db.execute("UPDATE settings SET value=? WHERE key='password_hash'", (generate_password_hash(new),))
            db.execute("DELETE FROM sessions")
        return session_response()

    app.config["TRUSTED_HOSTS"] = list({urlsplit(app.config["PUBLIC_ORIGIN"]).hostname, "localhost", "127.0.0.1"})
