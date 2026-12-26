from tests.test_auth import make_app


def test_secure_deployment_redirects_plain_http_to_its_fixed_origin(tmp_path):
    app = make_app(tmp_path)
    app.config.update(COOKIE_SECURE=True, PUBLIC_ORIGIN="https://workbench.example.com")
    client = app.test_client()
    response = client.get("/?q=design")
    assert response.status_code == 308
    assert response.headers["Location"] == "https://workbench.example.com/?q=design"
    assert client.get("/api/entries").status_code == 308
    assert client.get("/api/health").status_code == 200
    assert client.get("/api/entries", headers={"X-Forwarded-Proto": "https"}).status_code == 401
