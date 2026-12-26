import importlib
import io
import json
import zipfile

import pytest
from PIL import Image

from tests.test_auth import login, make_app
from tests.test_library import auth_client


def image_bytes():
    output = io.BytesIO()
    Image.new("RGB", (24, 16), (30, 60, 90)).save(output, format="PNG")
    output.seek(0)
    return output


def test_safe_image_upload_is_private_and_can_attach_to_a_moodboard_entry(tmp_path):
    app, client, headers = auth_client(tmp_path)
    response = client.post("/api/assets", data={"file": (image_bytes(), "../../photo.png")}, headers=headers)
    assert response.status_code == 201
    asset = response.json
    assert asset["id"].endswith(".webp")
    assert asset["width"] == 24
    assert client.get(asset["url"]).status_code == 200
    assert app.test_client().get(asset["url"]).status_code == 401
    item = client.post("/api/entries", json={"title": "My visual reference", "kind": "inspiration", "image_id": asset["id"]}, headers=headers)
    assert item.status_code == 201
    assert item.json["image_url"] == asset["url"]
    bad = client.post("/api/assets", data={"file": (io.BytesIO(b"<svg onload=alert(1)></svg>"), "unsafe.svg")}, headers=headers)
    assert bad.status_code == 400
    assert client.get("/assets/../../library.sqlite3").status_code in (400, 404)


def test_json_import_export_roundtrip_and_invalid_batch_is_atomic(tmp_path):
    _, client, headers = auth_client(tmp_path)
    item = client.post("/api/entries", json={"title": "A favourite prompt", "kind": "prompt", "content": "Consider the constraints first"}, headers=headers).json
    exported = client.get("/api/export").json
    assert exported["format"] == "anshuman-workflows"
    assert len(exported["entries"]) == 1
    assert "password_hash" not in json.dumps(exported)
    other = make_app(tmp_path / "other").test_client()
    csrf = login(other)
    response = other.post("/api/import", json=exported, headers={"X-CSRF-Token": csrf})
    assert response.status_code == 200
    assert response.json["imported"] == 1
    assert other.get("/api/entries/" + item["id"]).json["content"] == "Consider the constraints first"
    duplicate = other.post("/api/import", json=exported, headers={"X-CSRF-Token": csrf})
    assert duplicate.json["skipped"] == 1
    bad = {"format": "anshuman-workflows", "version": 1, "entries": [{"title": "Should roll back", "kind": "note"}, {"title": "Bad URL", "kind": "note", "url": "javascript:bad"}], "collections": []}
    assert other.post("/api/import", json=bad, headers={"X-CSRF-Token": csrf}).status_code == 400
    assert other.get("/api/entries").json["total"] == 1


def test_zip_export_preserves_images_collections_and_workflow_order(tmp_path):
    _, client, headers = auth_client(tmp_path)
    asset = client.post("/api/assets", data={"file": (image_bytes(), "picture.png")}, headers=headers).json
    board = client.post("/api/collections", json={"name": "My mood board", "kind": "moodboard"}, headers=headers).json
    item = client.post("/api/entries", json={"title": "Quiet composition", "kind": "inspiration", "image_id": asset["id"], "collections": [board["id"]]}, headers=headers).json
    exported = client.get("/api/export?format=zip")
    assert exported.status_code == 200
    with zipfile.ZipFile(io.BytesIO(exported.data)) as archive:
        assert "library.json" in archive.namelist()
        assert "images/" + asset["id"] in archive.namelist()
        assert any(p.endswith(".md") for p in archive.namelist())
    other = make_app(tmp_path / "other").test_client()
    csrf = login(other)
    response = other.post("/api/import", data={"file": (io.BytesIO(exported.data), "library.zip")}, headers={"X-CSRF-Token": csrf})
    assert response.status_code == 200
    assert other.get("/api/entries/" + item["id"]).json["collections"] == [board["id"]]
    assert other.get("/assets/" + asset["id"]).status_code == 200


def test_zip_path_traversal_is_rejected(tmp_path):
    _, client, headers = auth_client(tmp_path)
    payload = io.BytesIO()
    with zipfile.ZipFile(payload, "w") as archive:
        archive.writestr("../../outside.txt", "do not write")
        archive.writestr("library.json", json.dumps({"format": "anshuman-workflows", "version": 1, "entries": [], "collections": []}))
    payload.seek(0)
    response = client.post("/api/import", data={"file": (payload, "bad.zip")}, headers=headers)
    assert response.status_code == 400
    assert not (tmp_path / "outside.txt").exists()


def test_sqlite_backup_can_restore_into_an_empty_separate_directory(tmp_path):
    app, client, headers = auth_client(tmp_path)
    item = client.post("/api/entries", json={"title": "Survives restore", "kind": "note"}, headers=headers).json
    try:
        maintenance = importlib.import_module("workflow_app.maintenance")
    except ModuleNotFoundError:
        pytest.fail("Backup and restore are not implemented")
    backup = tmp_path / "backup"
    restored = tmp_path / "restored"
    maintenance.backup_state(app.config["STATE_DIR"], backup)
    maintenance.restore_state(backup, restored)
    from workflow_app import create_app
    other = create_app({**app.config, "STATE_DIR": str(restored)}).test_client()
    login(other)
    assert other.get("/api/entries/" + item["id"]).json["title"] == "Survives restore"
    with pytest.raises(ValueError):
        maintenance.restore_state(backup, restored)
