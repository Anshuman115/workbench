from tests.test_auth import login, make_app


def image_payload():
    import io

    from PIL import Image

    output = io.BytesIO()
    Image.new("RGB", (24, 16), (30, 60, 90)).save(output, format="PNG")
    output.seek(0)
    return output


def auth_client(tmp_path):
    app = make_app(tmp_path)
    client = app.test_client()
    csrf = login(client)
    return app, client, {"X-CSRF-Token": csrf}


def test_capture_edit_search_and_persist_after_restart(tmp_path):
    app, client, headers = auth_client(tmp_path)
    payload = {"title": "A useful design reference", "kind": "note", "url": "https://example.com/design", "summary": "Quiet hierarchy", "content": "# What I noticed\nIntent before decoration", "tags": ["Design", "Reading"]}
    response = client.post("/api/entries", json=payload, headers=headers)
    assert response.status_code == 201
    item = response.json
    assert item["status"] == "inbox" and item["version"] == 1
    edited = client.patch("/api/entries/" + item["id"], json={"version": 1, "status": "adopted", "favorite": True}, headers=headers)
    assert edited.status_code == 200
    assert edited.json["version"] == 2
    assert client.get("/api/entries?q=decoration").json["total"] == 1
    assert client.get("/api/entries?kind=tool").json["total"] == 0
    assert client.get("/api/entries?tag=Design").json["total"] == 1
    assert client.get("/api/entries?favorite=1").json["total"] == 1
    fresh = make_app(tmp_path).test_client()
    login(fresh)
    assert fresh.get("/api/entries/" + item["id"]).json["status"] == "adopted"


def test_a_link_alone_saves_without_demanding_an_extra_field(tmp_path):
    _, client, headers = auth_client(tmp_path)
    response = client.post("/api/entries", json={"kind": "resource", "url": "https://example.com/essay"}, headers=headers)
    assert response.status_code == 201
    assert response.json["title"] == "example.com"


def test_an_inspiration_requires_a_screenshot_not_a_website(tmp_path):
    _, client, headers = auth_client(tmp_path)
    assert client.post("/api/entries", json={"title": "A site", "kind": "inspiration", "url": "https://example.com"}, headers=headers).status_code == 400
    upload = client.post("/api/assets", data={"file": (image_payload(), "shot.png")}, content_type="multipart/form-data", headers=headers)
    assert upload.status_code == 201
    saved = client.post("/api/entries", json={"kind": "inspiration", "image_id": upload.json["id"], "project": "Interface study", "folder": "Navigation", "tags": ["mobile"]}, headers=headers)
    assert saved.status_code == 201
    assert saved.json["image_url"] == upload.json["url"]
    assert saved.json["project"] == "Interface study / Navigation" and saved.json["folder"] == "Navigation"


def test_a_workflow_keeps_ordered_stages_and_a_skill_keeps_its_trigger(tmp_path):
    _, client, headers = auth_client(tmp_path)
    stages = [{"name": "Understand", "purpose": "Agree the outcome", "inputs": "A problem", "outputs": "A decision", "instructions": "Write it down", "refs": ["Review an interface"]}, {"name": "Verify", "purpose": "Check the result", "inputs": "A preview", "outputs": "Evidence", "instructions": "Use real data", "refs": []}]
    flow = client.post("/api/entries", json={"kind": "workflow", "title": "Ship a feature", "stages": stages}, headers=headers)
    assert flow.status_code == 201
    assert [s["name"] for s in flow.json["stages"]] == ["Understand", "Verify"]
    reordered = client.patch("/api/entries/" + flow.json["id"], json={"version": 1, "stages": list(reversed(stages))}, headers=headers)
    assert [s["name"] for s in reordered.json["stages"]] == ["Verify", "Understand"]
    skill = client.post("/api/entries", json={"kind": "skill", "title": "review-an-interface", "trigger": "Use when reviewing a UI before release.", "content": "## Understand the task"}, headers=headers)
    assert skill.status_code == 201
    assert skill.json["trigger"].startswith("Use when")
    assert "**Use when:** Use when reviewing a UI before release." in client.get("/api/entries/" + skill.json["id"] + "/markdown").get_data(as_text=True)


def test_retired_kinds_map_onto_the_current_model(tmp_path):
    _, client, headers = auth_client(tmp_path)
    assert client.post("/api/entries", json={"kind": "software", "title": "Old tool"}, headers=headers).json["kind"] == "tool"
    assert client.post("/api/entries", json={"kind": "template", "title": "Old starter"}, headers=headers).json["kind"] == "resource"
    assert "template" not in client.get("/api/meta").json["kinds"]


def test_stale_edit_returns_conflict_without_losing_current_data(tmp_path):
    _, client, headers = auth_client(tmp_path)
    item = client.post("/api/entries", json={"title": "Before", "kind": "note"}, headers=headers).json
    assert client.patch("/api/entries/" + item["id"], json={"version": 1, "title": "Current"}, headers=headers).status_code == 200
    stale = client.patch("/api/entries/" + item["id"], json={"version": 1, "title": "Stale"}, headers=headers)
    assert stale.status_code == 409
    assert client.get("/api/entries/" + item["id"]).json["title"] == "Current"


def test_validation_rejects_unsafe_urls_and_malformed_tags(tmp_path):
    _, client, headers = auth_client(tmp_path)
    for bad in [{"title": "Bad", "kind": "note", "url": "javascript:alert(1)"}, {"title": "Bad", "kind": "note", "url": "https://user:password@example.com"}, {"title": "Bad", "kind": "note", "tags": "not a list"}, {"title": "Bad", "kind": "not-a-kind"}]:
        assert client.post("/api/entries", json=bad, headers=headers).status_code == 400
    assert client.get("/api/entries").json["total"] == 0


def test_archive_is_reversible_and_history_can_restore_a_revision(tmp_path):
    _, client, headers = auth_client(tmp_path)
    item = client.post("/api/entries", json={"title": "Original", "kind": "prompt", "content": "Explain the trade-offs"}, headers=headers).json
    entry_url = "/api/entries/" + item["id"]
    edited = client.patch(entry_url, json={"version": 1, "content": "Changed", "archived": True}, headers=headers)
    assert edited.status_code == 200
    assert client.get("/api/entries").json["total"] == 0
    assert client.get("/api/entries?archived=1").json["total"] == 1
    history = client.get(entry_url + "/history").json["revisions"]
    original = next(r for r in history if r["version"] == 1)
    restored = client.post(entry_url + "/restore", json={"version": 2, "revision_id": original["id"]}, headers=headers)
    assert restored.status_code == 200
    assert restored.json["content"] == "Explain the trade-offs"
    assert restored.json["archived"] is False
    assert restored.json["version"] == 3


def test_every_requested_entry_type_can_be_saved_and_downloaded(tmp_path):
    _, client, headers = auth_client(tmp_path)
    for kind in ["resource", "tool", "prompt", "skill", "workflow", "note"]:
        response = client.post("/api/entries", json={"title": kind, "kind": kind, "content": "Useful custom content"}, headers=headers)
        assert response.status_code == 201
        download = client.get("/api/entries/" + response.json["id"] + "/markdown")
        assert download.status_code == 200
        assert "Useful custom content" in download.get_data(as_text=True)
    asset = client.post("/api/assets", data={"file": (image_payload(), "shot.png")}, content_type="multipart/form-data", headers=headers).json
    shot = client.post("/api/entries", json={"kind": "inspiration", "title": "Screenshot", "image_id": asset["id"]}, headers=headers)
    assert shot.status_code == 201
    assert "Screenshot" in client.get("/api/entries/" + shot.json["id"] + "/markdown").get_data(as_text=True)
    meta = client.get("/api/meta").json
    assert meta["stats"]["total"] == 7
    assert set(meta["kinds"]) == {"resource", "tool", "prompt", "skill", "workflow", "note", "inspiration"}


def test_text_capture_uses_the_body_for_its_title_and_keeps_prompt_whitespace(tmp_path):
    _, client, headers = auth_client(tmp_path)
    note = client.post('/api/entries', json={'kind': 'note', 'content': 'The note comes first\nDetails later', 'project': 'Portfolio'}, headers=headers)
    assert note.status_code == 201
    assert note.json['title'] == 'The note comes first'
    wording = '\n  Explain the trade-offs.\n\nKeep indentation.  \n'
    prompt = client.post('/api/entries', json={'kind': 'prompt', 'content': wording}, headers=headers)
    assert prompt.status_code == 201
    assert prompt.json['content'] == wording
    assert prompt.json['title'] == 'Explain the trade-offs.'
    assert prompt.json['url'] == '' and prompt.json['summary'] == '' and prompt.json['tags'] == []

