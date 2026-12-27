from tests.test_auth import login, make_app


def test_login_page_is_public_but_application_bundle_and_data_are_private(tmp_path):
    app = make_app(tmp_path)
    client = app.test_client()
    response = client.get("/")
    assert response.status_code == 200
    assert b"Sign in" in response.data
    assert client.get("/static/style.css").status_code == 200
    assert client.get("/static/login.js").status_code == 200
    assert client.get("/static/app.js").status_code == 401
    login(client)
    response = client.get("/")
    assert b"Add to Workbench" in response.data
    assert b"Settings" in response.data
    assert "Inspirations" in response.get_data(as_text=True)
    assert b'id="confirm-dialog"' in response.data
    assert client.get("/static/app.js").status_code == 200


def test_no_library_content_is_interpolated_into_the_application_html(tmp_path):
    client = make_app(tmp_path).test_client()
    csrf = login(client)
    client.post("/api/entries", json={"title": "<script>private-token-not-executable</script>", "kind": "note"}, headers={"X-CSRF-Token": csrf})
    assert b"private-token-not-executable" not in client.get("/").data
    assert client.get("/api/export").status_code == 200

def test_favicons_are_public_images(tmp_path):
    import io
    import xml.etree.ElementTree as ET
    from PIL import Image

    client = make_app(tmp_path).test_client()
    icon = client.get("/favicon.ico")
    assert icon.status_code == 200
    assert icon.mimetype == "image/vnd.microsoft.icon"
    with Image.open(io.BytesIO(icon.data)) as image:
        assert image.format == "ICO"
        assert {(16, 16), (32, 32), (48, 48)} <= image.info["sizes"]
    vector = client.get("/static/favicon.svg")
    assert vector.status_code == 200
    assert vector.mimetype == "image/svg+xml"
    assert ET.fromstring(vector.data).tag == "{http://www.w3.org/2000/svg}svg"
    assert client.get("/static/app.js").status_code == 401


def test_login_and_library_pages_reference_the_favicons(tmp_path):
    client = make_app(tmp_path).test_client()
    for authenticated in (False, True):
        if authenticated:
            login(client)
        html = client.get("/").data
        assert b'href="/static/favicon.svg?v=2"' in html
        assert b'href="/favicon.ico?v=2"' in html

