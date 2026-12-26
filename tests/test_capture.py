import io
import json
import sqlite3

import pytest

from tests.test_background_services import provider  # noqa: F401
from tests.test_library import auth_client, image_payload
from tests.test_resources import worker_setup
from workflow_app.link_worker import Model, file_page

PAGE = {"description": "A test page", "text": "Everything on the page", "icons": ["https://example.com/icon.png"]}


@pytest.fixture
def setup(tmp_path):
    app, client, headers, worker, wh = worker_setup(tmp_path)
    key = client.post("/api/capture-keys", json={"name": "My phone"}, headers=headers).json["key"]
    return app, client, headers, worker, wh, {"Authorization": "Bearer " + key}


def send(app, key, screenshot=False, **data):
    form = {"data": json.dumps({"url": "https://example.com/page", "title": "A page", **data})}
    if screenshot:
        form["screenshot"] = (image_payload(), "page.jpg")
    response = app.test_client().post("/api/capture", data=form, content_type="multipart/form-data", headers=key)
    assert response.status_code == 201, response.json
    return response.json


def claim(worker, wh, **body):
    response = worker.post("/api/enrichment/worker/claim", json=body, headers=wh)
    return response.json if response.status_code == 200 else None


def complete(worker, wh, job, **result):
    body = {"kind": "tool", "sure": True, "tags": [], "project": "", "title": "Sorted title", "description": "Sorted description.", **result}
    return worker.post("/api/enrichment/worker/complete", json={**{name: job[name] for name in ("entry_id", "lease", "url")}, **body}, headers=wh)


def test_a_key_only_reaches_captures_and_stops_working_when_revoked(setup):
    app, client, headers, _, _, key = setup
    device = app.test_client()
    private = client.post("/api/entries", json={"title": "My private note"}, headers=headers).json
    assert device.post("/api/capture", json={"url": "https://example.com"}).status_code == 401
    assert device.post("/api/capture", json={"url": "https://example.com"}, headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert device.get("/api/capture/check", headers={**key, "Origin": "chrome-extension://abc"}).status_code == 200
    for path in ("/api/entries", "/api/export", "/api/capture-keys", "/api/entries/" + private["id"]):
        assert device.get(path, headers=key).status_code == 401, path
    assert device.get("/api/capture/" + private["id"], headers=key).status_code == 404
    assert device.patch("/api/capture/" + private["id"], json={"kind": "prompt"}, headers=key).status_code == 404
    [listed] = client.get("/api/capture-keys").json["keys"]
    assert set(listed) == {"id", "name", "created_at"}
    assert client.delete("/api/capture-keys/" + listed["id"], headers=headers).status_code == 200
    assert device.get("/api/capture/check", headers=key).status_code == 401


def test_the_share_page_saves_with_the_session_and_refuses_other_websites(setup):
    app, client, headers, *_ = setup
    assert client.post("/api/capture", json={"url": "https://example.com"}).status_code == 403
    assert client.post("/api/capture", json={"url": "https://example.com"}, headers=headers).status_code == 201
    assert client.get("/share?url=https://example.com", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert client.get("/share?url=https://example.com", headers={"Sec-Fetch-Site": "none"}).status_code == 200
    visitor = app.test_client()
    manifest = json.loads(visitor.get("/manifest.webmanifest").data)
    assert manifest["share_target"]["action"] == "/share"
    for icon in manifest["icons"]:
        assert visitor.get(icon["src"]).status_code == 200


@pytest.mark.parametrize("shared, url", [
    ({"url": "https://github.com/a/b"}, "https://github.com/a/b"),
    ({"title": "Cool repo", "text": "https://github.com/a/b", "url": ""}, "https://github.com/a/b"),
    ({"text": "Look at this (https://github.com/a/b)."}, "https://github.com/a/b"),
    ({"url": "https://en.wikipedia.org/wiki/Rust_(language)"}, "https://en.wikipedia.org/wiki/Rust_(language)"),
])
def test_the_link_is_found_wherever_the_phone_puts_it(setup, shared, url):
    app, client, _, _, _, key = setup
    saved = app.test_client().post("/api/capture", json=shared, headers=key)
    assert saved.status_code == 201
    assert client.get("/api/entries/" + saved.json["id"]).json["url"] == url


def test_sharing_something_without_a_link_is_refused(setup):
    app, client, _, _, _, key = setup
    for body in ({}, {"text": "no link here"}, {"url": "javascript:alert(1)"}):
        assert app.test_client().post("/api/capture", json=body, headers=key).status_code == 400
    assert client.get("/api/entries").json["total"] == 0


def test_a_link_from_the_phone_is_filed_but_stays_in_the_inbox(setup):
    app, client, headers, worker, wh, key = setup
    client.post("/api/projects", json={"name": "Portfolio"}, headers=headers)
    client.post("/api/entries", json={"title": "Old", "tags": ["CLI"]}, headers=headers)
    saved = app.test_client().post("/api/capture", json={"url": "https://github.com/a/b"}, headers=key).json
    assert saved["in_inbox"] and saved["pending"] and saved["path"] == "/#inbox/" + saved["id"]
    job = claim(worker, wh, images=True)
    assert job["page"] is None and job["choices"] == ["tool", "resource"] and "screenshot" not in job
    assert job["known_tags"] == ["CLI"] and job["projects"] == ["Portfolio"]
    assert complete(worker, wh, job, kind="inspiration").status_code == 400
    assert complete(worker, wh, job, tags=["cli", "terminal"], project="Portfolio").status_code == 200
    entry = client.get("/api/entries/" + saved["id"]).json
    assert (entry["kind"], entry["status"], entry["title"], entry["content"]) == ("tool", "inbox", "Sorted title", "Sorted description.")
    assert entry["tags"] == ["CLI", "terminal"] and entry["project"] == "Portfolio"
    assert app.test_client().patch("/api/capture/" + saved["id"], json={"kind": "inspiration"}, headers=key).status_code == 400
    handled = app.test_client().patch("/api/capture/" + saved["id"], json={"kind": "tool"}, headers=key).json
    assert not handled["in_inbox"] and handled["path"].startswith("/#tools/")


def test_a_page_from_the_extension_is_filed_with_its_screenshot(setup):
    app, client, _, worker, wh, key = setup
    saved = send(app, key, screenshot=True, page=PAGE)
    job = claim(worker, wh, images=True)
    assert job["choices"] == ["inspiration", "tool", "resource"]
    assert job["page"] == {**PAGE, "title": "A page"} and job["screenshot"]
    assert complete(worker, wh, job, kind="inspiration", project="Made up").status_code == 200
    entry = client.get("/api/entries/" + saved["id"]).json
    assert (entry["kind"], entry["status"], entry["project"]) == ("inspiration", "reference", "")
    assert client.get(entry["image_url"]).status_code == 200
    with app.app_context():
        from workflow_app.storage import get_db
        assert "Everything on the page" not in get_db().execute("SELECT capture FROM enrichment_jobs").fetchone()[0]


def test_a_text_only_model_is_not_sent_the_screenshot(setup):
    app, _, _, worker, wh, key = setup
    send(app, key, screenshot=True, page=PAGE)
    assert "screenshot" not in claim(worker, wh)


def test_a_capture_does_not_wait_behind_imported_links(setup):
    app, client, headers, worker, wh, key = setup
    links = [{"kind": "resource", "title": str(n), "url": f"https://example.com/{n}"} for n in range(20)]
    client.post("/api/import", json={"format": "anshuman-workflows", "version": 1, "entries": links}, headers=headers)
    saved = send(app, key, page=PAGE)
    assert claim(worker, wh)["entry_id"] == saved["id"]


def test_an_unsure_model_leaves_its_guess_in_the_inbox(setup):
    app, client, _, worker, wh, key = setup
    saved = send(app, key, page=PAGE)
    complete(worker, wh, claim(worker, wh), sure=False)
    entry = client.get("/api/entries/" + saved["id"]).json
    assert entry["kind"] == "tool" and entry["status"] == "inbox"


def test_selected_text_is_kept_word_for_word(setup):
    app, client, _, worker, wh, key = setup
    prompt = "Act as a reviewer.\n\n  Keep this indentation."
    saved = send(app, key, selection=prompt, page=PAGE)
    job = claim(worker, wh)
    assert job["choices"] == ["prompt", "note"] and job["selection"] == prompt
    complete(worker, wh, job, kind="prompt")
    entry = client.get("/api/entries/" + saved["id"]).json
    assert (entry["kind"], entry["content"], entry["summary"]) == ("prompt", prompt, "Sorted description.")


def test_my_choice_wins_over_a_model_that_is_still_working(setup):
    app, client, headers, worker, wh, key = setup
    saved = send(app, key, screenshot=True, page=PAGE)
    job = claim(worker, wh)
    assert app.test_client().patch("/api/capture/" + saved["id"], json={"kind": "inspiration"}, headers=key).status_code == 200
    current = client.get("/api/entries/" + saved["id"]).json
    client.patch("/api/entries/" + saved["id"], json={"version": current["version"], "tags": ["mine"], "content": "My words"}, headers=headers)
    assert complete(worker, wh, job, tags=["theirs"]).status_code == 200
    entry = client.get("/api/entries/" + saved["id"]).json
    assert (entry["kind"], entry["tags"], entry["content"], entry["title"]) == ("inspiration", ["mine"], "My words", "Sorted title")


def test_moving_a_sorted_item_keeps_its_description(setup):
    app, client, headers, worker, wh, key = setup
    saved = send(app, key, page=PAGE)
    complete(worker, wh, claim(worker, wh))
    current = client.get("/api/entries/" + saved["id"]).json
    moved = client.patch("/api/entries/" + saved["id"], json={"version": current["version"], "kind": "resource"}, headers=headers).json
    assert moved["title"] == "Sorted title" and moved["content"] == "Sorted description."
    assert claim(worker, wh) is None


def test_a_capture_survives_a_model_that_keeps_failing(setup):
    app, client, headers, worker, wh, key = setup
    from workflow_app.storage import get_db
    saved = send(app, key, page=PAGE)
    for _ in range(3):
        job = claim(worker, wh)
        worker.post("/api/enrichment/worker/fail", json={**{name: job[name] for name in ("entry_id", "lease", "url")}, "error": "No answer"}, headers=wh)
        with app.app_context(), get_db() as db:
            db.execute("UPDATE enrichment_jobs SET next_attempt=0")
    assert claim(worker, wh) is None
    state = app.test_client().get("/api/capture/" + saved["id"], headers=key).json
    assert state["in_inbox"] and not state["pending"] and not state["described"] and state["title"] == "A page"
    assert client.post("/api/entries/" + saved["id"] + "/enrich", json={}, headers=headers).status_code == 200
    assert claim(worker, wh)["page"]["text"] == PAGE["text"]


def test_a_page_saved_without_ai_never_reaches_the_model(setup, tmp_path):
    app, client, headers, worker, wh, key = setup
    saved = send(app, key, screenshot=True, ai=False)
    assert claim(worker, wh) is None and not saved["pending"]
    for kind in ("tool", "resource"):
        current = client.get("/api/entries/" + saved["id"]).json
        assert client.patch("/api/entries/" + saved["id"], json={"version": current["version"], "kind": kind}, headers=headers).status_code == 200
        assert claim(worker, wh) is None
    other_app, other, other_headers, other_worker, other_wh = worker_setup(tmp_path / "other")
    exported = client.get("/api/export?format=zip").data
    assert other.post("/api/import", data={"file": (io.BytesIO(exported), "library.zip")}, headers=other_headers).json["imported"] == 1
    assert claim(other_worker, other_wh) is None


def test_a_library_from_before_captures_is_upgraded(tmp_path):
    app, client, headers = auth_client(tmp_path)
    client.post("/api/entries", json={"kind": "resource", "url": "https://example.com"}, headers=headers)
    with sqlite3.connect(tmp_path / "state" / "library.sqlite3") as db:
        db.execute("ALTER TABLE enrichment_jobs DROP COLUMN capture")
        db.execute("ALTER TABLE enrichment_jobs DROP COLUMN sort")
        db.execute("DROP TABLE capture_keys")
    app, client, headers = auth_client(tmp_path)
    assert client.get("/api/entries").json["total"] == 1
    assert client.post("/api/capture", json={"url": "https://example.com/new"}, headers=headers).status_code == 201


JOB = {"url": "https://example.com/tool", "needs_title": True, "needs_description": True, "choices": ["tool", "resource"], "selection": "", "known_tags": ["cli"], "projects": ["Portfolio"]}
ANSWER = {"kind": "tool", "sure": True, "title": "Tool", "description": "Does one thing.", "tags": ["cli"], "project": "Portfolio"}


def test_the_model_sees_the_screenshot_only_when_there_is_one(provider):  # noqa: F811
    handler, seen, model = provider
    handler.answer = "```json\n" + json.dumps(ANSWER) + "\n```"
    page = {"title": "Tool", **PAGE}
    assert file_page(JOB, page, model) == ANSWER
    assert isinstance(seen[0][2]["messages"][0]["content"], str)
    assert file_page({**JOB, "screenshot": "aGk="}, page, model) == ANSWER
    words, image = seen[1][2]["messages"][0]["content"]
    assert words["type"] == "text" and image["image_url"]["url"] == "data:image/jpeg;base64,aGk="


@pytest.mark.parametrize("change", [{"kind": "inspiration"}, {"kind": None}, {"title": ""}, {"title": "example.com"}, {"tags": "cli"}])
def test_a_useless_filing_is_refused(provider, change):  # noqa: F811
    handler, _, model = provider
    handler.answer = json.dumps({**ANSWER, **change})
    with pytest.raises(ValueError):
        file_page(JOB, {"title": "Tool", **PAGE}, model)


def test_an_invented_project_is_dropped(provider):  # noqa: F811
    handler, _, model = provider
    handler.answer = json.dumps({**ANSWER, "project": "Made up"})
    assert file_page(JOB, {"title": "Tool", **PAGE}, model)["project"] == ""
