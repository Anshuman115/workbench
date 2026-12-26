from tests.test_auth import login, make_app


def test_default_appearance_is_neutral_and_rendered_server_side(tmp_path):
    client = make_app(tmp_path).test_client()
    login(client)
    assert client.get("/api/preferences").json["appearance"] == {"canvas": "ink", "sidebar": "dim"}
    html = client.get("/").get_data(as_text=True)
    assert 'data-canvas="ink"' in html
    assert 'data-sidebar="dim"' in html


def test_appearance_survives_a_restart_and_applies_to_every_page(tmp_path):
    client = make_app(tmp_path).test_client()
    csrf = login(client)
    saved = client.put("/api/preferences", json={"canvas": "graphite", "sidebar": "charcoal"}, headers={"X-CSRF-Token": csrf})
    assert saved.status_code == 200
    assert saved.json["appearance"] == {"canvas": "graphite", "sidebar": "charcoal"}
    fresh = make_app(tmp_path).test_client()
    login(fresh)
    assert 'data-canvas="graphite"' in fresh.get("/").get_data(as_text=True)
    anonymous = make_app(tmp_path).test_client().get("/").get_data(as_text=True)
    assert 'data-canvas="graphite"' in anonymous


def test_appearance_rejects_unknown_tones(tmp_path):
    client = make_app(tmp_path).test_client()
    csrf = login(client)
    for body in ({"canvas": "midnight"}, {"sidebar": "blue"}, {"canvas": "ink", "accent": "red"}):
        assert client.put("/api/preferences", json=body, headers={"X-CSRF-Token": csrf}).status_code == 400
    assert client.get("/api/preferences").json["appearance"] == {"canvas": "ink", "sidebar": "dim"}


def test_appearance_requires_a_session(tmp_path):
    client = make_app(tmp_path).test_client()
    assert client.get("/api/preferences").status_code == 401
    assert client.put("/api/preferences", json={"canvas": "slate"}).status_code == 401
