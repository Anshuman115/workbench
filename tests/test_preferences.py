from tests.test_auth import login, make_app

DEFAULT = {"mode": "dark", "hue": 270, "tint": "soft"}


def test_default_appearance_is_rendered_server_side(tmp_path):
    client = make_app(tmp_path).test_client()
    login(client)
    assert client.get("/api/preferences").json["appearance"] == DEFAULT
    assert 'data-mode="dark" data-hue="270" data-tint="soft"' in client.get("/").get_data(as_text=True)


def test_appearance_survives_a_restart_and_applies_to_every_page(tmp_path):
    client = make_app(tmp_path).test_client()
    csrf = login(client)
    saved = client.put("/api/preferences", json={"mode": "light", "hue": 0}, headers={"X-CSRF-Token": csrf})
    assert saved.status_code == 200
    assert saved.json["appearance"] == {"mode": "light", "hue": 0, "tint": "soft"}
    fresh = make_app(tmp_path).test_client()
    login(fresh)
    signed_out = make_app(tmp_path).test_client()
    for page in (fresh.get("/"), signed_out.get("/")):
        assert 'data-mode="light" data-hue="0" data-tint="soft"' in page.get_data(as_text=True)


def test_appearance_rejects_unknown_values(tmp_path):
    client = make_app(tmp_path).test_client()
    csrf = login(client)
    for body in ({"mode": "midnight"}, {"hue": 45}, {"hue": "30"}, {"hue": False}, {"tint": None}, {"mode": "dark", "accent": "red"}):
        assert client.put("/api/preferences", json=body, headers={"X-CSRF-Token": csrf}).status_code == 400
    assert client.get("/api/preferences").json["appearance"] == DEFAULT


def test_an_appearance_saved_by_an_older_version_falls_back_to_the_default(tmp_path):
    app = make_app(tmp_path)
    client = app.test_client()
    login(client)
    with app.app_context():
        from workflow_app.storage import get_db
        with get_db() as db:
            db.execute("INSERT INTO settings(key, value) VALUES ('appearance', ?)", ('{"canvas": "ink", "sidebar": "dim"}',))
    assert client.get("/api/preferences").json["appearance"] == DEFAULT


def test_appearance_requires_a_session(tmp_path):
    client = make_app(tmp_path).test_client()
    assert client.get("/api/preferences").status_code == 401
    assert client.put("/api/preferences", json={"mode": "light"}).status_code == 401
