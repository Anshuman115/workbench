from tests.test_library import auth_client


def test_mood_board_and_workflow_membership_is_ordered_and_editable(tmp_path):
    _, client, headers = auth_client(tmp_path)
    collection = client.post("/api/collections", json={"name": "My delivery process", "kind": "workflow", "description": "Grows as I learn"}, headers=headers)
    assert collection.status_code == 201
    collection = collection.json
    first = client.post("/api/entries", json={"title": "Understand the user", "kind": "workflow", "collections": [collection["id"]]}, headers=headers)
    assert first.status_code == 201
    second = client.post("/api/entries", json={"title": "Choose a direction", "kind": "workflow", "collections": [collection["id"]]}, headers=headers).json
    detail = client.get("/api/collections/" + collection["id"]).json
    assert detail["entry_ids"] == [first.json["id"], second["id"]]
    reordered = client.patch("/api/collections/" + collection["id"], json={"version": detail["version"], "entry_ids": [second["id"], first.json["id"]]}, headers=headers)
    assert reordered.status_code == 200
    listed = client.get("/api/entries?collection=" + collection["id"]).json["entries"]
    assert [e["id"] for e in listed] == [second["id"], first.json["id"]]
    stale = client.patch("/api/collections/" + collection["id"], json={"version": 1, "name": "Lost edit"}, headers=headers)
    assert stale.status_code == 409
    board = client.post("/api/collections", json={"name": "Visual references", "kind": "moodboard"}, headers=headers)
    assert board.status_code == 201
    assert len(client.get("/api/collections").json["collections"]) == 2


def test_invalid_membership_rolls_back_entry_creation(tmp_path):
    _, client, headers = auth_client(tmp_path)
    response = client.post("/api/entries", json={"title": "Do not leave half a save", "kind": "note", "collections": ["not-real"]}, headers=headers)
    assert response.status_code == 400
    assert client.get("/api/entries").json["total"] == 0


def test_archiving_a_collection_preserves_its_entries(tmp_path):
    _, client, headers = auth_client(tmp_path)
    collection = client.post("/api/collections", json={"name": "Keep this for later", "kind": "list"}, headers=headers).json
    entry = client.post("/api/entries", json={"title": "Still mine", "kind": "skill", "collections": [collection["id"]]}, headers=headers).json
    current = client.get("/api/collections/" + collection["id"]).json
    response = client.patch("/api/collections/" + collection["id"], json={"version": current["version"], "archived": True}, headers=headers)
    assert response.status_code == 200
    assert client.get("/api/collections").json["collections"] == []
    assert len(client.get("/api/collections?archived=1").json["collections"]) == 1
    assert client.get("/api/entries/" + entry["id"]).status_code == 200
