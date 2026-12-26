from tests.test_auth import TEST_PASSWORD, login, make_app
from tests.test_library import auth_client


def test_every_private_surface_refuses_anonymous_access(tmp_path):
    client = make_app(tmp_path).test_client()
    for path in ["/api/entries", "/api/meta", "/api/collections", "/api/export", "/api/export?format=zip", "/api/entries/missing/history", "/assets/missing.webp", "/static/app.js"]:
        assert client.get(path).status_code == 401, path
    for path in ["/api/entries", "/api/collections", "/api/assets", "/api/import"]:
        assert client.post(path, json={}).status_code == 401, path


def test_write_requests_refuse_missing_csrf_and_foreign_origins(tmp_path):
    _, client, headers = auth_client(tmp_path)
    assert client.post("/api/entries", json={"title": "No CSRF"}).status_code == 403
    assert client.post("/api/entries", json={"title": "Wrong origin"}, headers={**headers, "Origin": "https://evil.example"}).status_code == 403
    assert client.get("/api/entries").json["total"] == 0


def test_literal_search_and_quotes_are_not_sql_commands(tmp_path):
    _, client, headers = auth_client(tmp_path)
    title = "100% useful_' OR 1=1; --"
    response = client.post("/api/entries", json={"title": title, "kind": "note"}, headers=headers)
    assert response.status_code == 201
    assert client.get("/api/entries", query_string={"q": "100% useful_"}).json["total"] == 1
    assert client.get("/api/entries", query_string={"q": "' OR 1=1"}).json["total"] == 1
    assert client.get("/api/entries", query_string={"q": "' UNION SELECT password_hash"}).json["total"] == 0


def test_secure_deployment_cookie_has_host_scope_and_expires(tmp_path):
    app = make_app(tmp_path)
    app.config.update(COOKIE_SECURE=True, COOKIE_NAME="__Host-workflow_session", PUBLIC_ORIGIN="https://localhost")
    client = app.test_client()
    response = client.post("/api/auth/login", json={"password": TEST_PASSWORD}, base_url="https://localhost")
    assert response.status_code == 200
    cookie = response.headers["Set-Cookie"]
    assert cookie.startswith("__Host-workflow_session=")
    assert "Secure" in cookie and "HttpOnly" in cookie and "Path=/" in cookie
    assert "Domain=" not in cookie
    assert "Max-Age=" in cookie
    with app.app_context():
        from workflow_app.storage import get_db
        with get_db() as db:
            db.execute("UPDATE sessions SET expires=0")
    assert client.get("/api/session", base_url="https://localhost").status_code == 401


def test_unknown_static_files_and_external_origins_cannot_access_source(tmp_path):
    _, client, _ = auth_client(tmp_path)
    assert client.get("/static/../storage.py").status_code == 404
    assert client.get("/static/requirements.txt").status_code == 404
    response = client.get("/api/entries", headers={"Origin": "https://evil.example"})
    assert "Access-Control-Allow-Origin" not in response.headers


def test_unknown_revision_and_malformed_json_are_rejected(tmp_path):
    _, client, headers = auth_client(tmp_path)
    item = client.post("/api/entries", json={"title": "Keep it"}, headers=headers).json
    assert client.post("/api/entries/" + item["id"] + "/restore", json={"version": 1, "revision_id": 999999}, headers=headers).status_code == 404
    assert client.post("/api/entries", data="[1,2]", headers={**headers, "Content-Type": "application/json"}).status_code == 400
