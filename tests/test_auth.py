import importlib

import pytest
from werkzeug.security import generate_password_hash

TEST_PASSWORD = "Test-only-password-not-a-real-secret-2026"


def make_app(tmp_path):
    try:
        module = importlib.import_module("workflow_app")
    except ModuleNotFoundError:
        pytest.fail("The protected application factory has not been implemented")
    return module.create_app({
        "TESTING": True,
        "STATE_DIR": str(tmp_path / "state"),
        "PASSWORD_HASH": generate_password_hash(TEST_PASSWORD),
        "COOKIE_SECURE": False,
        "PUBLIC_ORIGIN": "http://localhost",
    })


def login(client):
    response = client.post("/api/auth/login", json={"password": TEST_PASSWORD})
    assert response.status_code == 200, response.get_data(as_text=True)
    return response.get_json()["csrf"]


def test_private_api_requires_a_session(tmp_path):
    app = make_app(tmp_path)
    client = app.test_client()
    response = client.get("/api/entries")
    assert response.status_code == 401
    assert "entries" not in response.get_json()


def test_login_sets_an_httponly_cookie_and_returns_only_csrf(tmp_path):
    app = make_app(tmp_path)
    client = app.test_client()
    assert client.post("/api/auth/login", json={"password": "wrong"}).status_code == 401
    csrf = login(client)
    response = client.get("/api/session")
    assert response.status_code == 200
    assert response.json["csrf"] == csrf
    assert response.json["authenticated"] is True
    assert "password" not in response.get_data(as_text=True)
    assert "HttpOnly" in client.post("/api/auth/login", json={"password": TEST_PASSWORD}).headers["Set-Cookie"]


def test_writes_require_csrf_and_logout_revokes_the_session(tmp_path):
    client = make_app(tmp_path).test_client()
    csrf = login(client)
    assert client.post("/api/auth/logout", json={}).status_code == 403
    assert client.post("/api/auth/logout", json={}, headers={"X-CSRF-Token": csrf}).status_code == 200
    assert client.get("/api/session").status_code == 401


def test_login_refuses_cross_origin_requests(tmp_path):
    client = make_app(tmp_path).test_client()
    response = client.post("/api/auth/login", json={"password": TEST_PASSWORD}, headers={"Origin": "https://evil.example"})
    assert response.status_code == 403


def test_failed_login_is_rate_limited(tmp_path):
    client = make_app(tmp_path).test_client()
    for _ in range(8):
        client.post("/api/auth/login", json={"password": "wrong"})
    response = client.post("/api/auth/login", json={"password": TEST_PASSWORD})
    assert response.status_code == 429
    assert int(response.headers["Retry-After"]) > 0


def test_password_change_revokes_other_sessions(tmp_path):
    app = make_app(tmp_path)
    client = app.test_client()
    other = app.test_client()
    login(other)
    csrf = login(client)
    response = client.post("/api/auth/password", json={"current_password": TEST_PASSWORD, "new_password": "Another-test-only-password-2026"}, headers={"X-CSRF-Token": csrf})
    assert response.status_code == 200
    assert other.get("/api/session").status_code == 401
    assert other.post("/api/auth/login", json={"password": TEST_PASSWORD}).status_code == 401
    assert other.post("/api/auth/login", json={"password": "Another-test-only-password-2026"}).status_code == 200


def test_security_headers_and_protected_asset_routes(tmp_path):
    client = make_app(tmp_path).test_client()
    response = client.get("/api/session")
    assert response.headers["Cache-Control"] == "no-store"
    assert "default-src 'self'" in response.headers["Content-Security-Policy"]
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert client.get("/assets/not-real.png").status_code == 401
    assert client.get("/static/app.js").status_code == 401
