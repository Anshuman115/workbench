import json
import stat

import pytest

from tests.test_background_services import provider  # noqa: F401
from tests.test_capture import ANSWER, JOB, PAGE, claim, send, setup  # noqa: F401
from tests.test_library import auth_client
from workflow_app import worker_token
from workflow_app.link_worker import file_page


@pytest.fixture
def owner(tmp_path):
    _, client, headers = auth_client(tmp_path)
    return client, headers


def save(owner, model, **changes):
    client, headers = owner
    body = {"url": model.url, "name": "some-model", "key": "key", "about": "I build games.", **changes}
    return client.put("/api/model", json=body, headers=headers)


def test_a_tested_model_is_saved_without_ever_showing_its_key(owner, provider):  # noqa: F811
    handler, seen, model = provider
    client, _ = owner
    assert client.get("/api/model").json == {"configured": False} and client.get("/api/meta").json["ai"] is False
    handler.answer = "Orange."
    saved = save(owner, model)
    assert saved.status_code == 200 and saved.json["reads_images"] is True
    assert seen[0][0] == "/v1/chat/completions" and seen[0][1] == "Bearer key"
    shown = client.get("/api/model").json
    assert shown == {"configured": True, "url": model.url.removesuffix("/chat/completions"), "name": "some-model", "about": "I build games.", "has_key": True}
    assert client.get("/api/meta").json["ai"] is True


@pytest.mark.parametrize("text_only, answer", [(True, "Orange"), (False, "I cannot see a picture.")])
def test_a_model_that_only_reads_text_is_accepted(owner, provider, text_only, answer):  # noqa: F811
    handler, _, model = provider
    handler.text_only, handler.answer = text_only, answer
    saved = save(owner, model)
    assert saved.status_code == 200 and saved.json["reads_images"] is False


@pytest.mark.parametrize("status, reason", [(401, "API key"), (404, "address or model"), (429, "limit"), (500, "error 500"), (302, "error 302")])
def test_a_model_that_does_not_work_is_refused_and_changes_nothing(owner, provider, status, reason):  # noqa: F811
    handler, _, model = provider
    handler.answer = "Orange"
    assert save(owner, model).status_code == 200
    handler.status = status
    refused = save(owner, model, name="other-model")
    assert refused.status_code == 400 and reason in refused.json["error"]
    assert owner[0].get("/api/model").json["name"] == "some-model"


def test_the_saved_key_is_kept_but_never_sent_to_a_new_address(owner, provider):  # noqa: F811
    handler, seen, model = provider
    handler.answer = "Orange"
    save(owner, model)
    assert save(owner, model, key="", name="better-model").status_code == 200
    assert seen[-1][1] == "Bearer key"
    count = len(seen)
    assert save(owner, model, key="", url=model.url.replace("/v1/", "/v2/")).status_code == 400
    assert len(seen) == count


@pytest.mark.parametrize("url", ["", "ai.example/v1", "file:///etc/passwd", "https://me:pw@ai.example/v1", "https://ai.example/v1?key=x", "https://ai.example:port/v1"])
def test_an_address_that_is_not_an_api_is_refused(owner, provider, url):  # noqa: F811
    assert save(owner, provider[2], url=url).status_code == 400


def test_the_worker_gets_the_current_model_and_stops_when_ai_is_off(setup):  # noqa: F811
    app, client, headers, worker, wh, key = setup
    client.delete("/api/model", headers=headers)
    assert send(app, key, page=PAGE)["pending"] is False
    assert claim(worker, wh) is None
    assert app.test_client().get("/api/model", headers=key).status_code == 401
    with app.app_context():
        from workflow_app.storage import get_db
        with get_db() as db:
            db.execute("INSERT INTO settings(key,value) VALUES ('model',?)", (json.dumps({"url": "https://new.example/v1", "name": "new", "key": "k", "about": "I build games."}),))
    job = claim(worker, wh)
    assert job["model"] == {"url": "https://new.example/v1", "name": "new", "key": "k"} and job["about"] == "I build games."
    assert "new.example" not in client.get("/api/export").text


def test_a_page_is_still_filed_when_the_model_refuses_the_screenshot(provider):  # noqa: F811
    handler, seen, model = provider
    handler.text_only, handler.answer = True, json.dumps(ANSWER)
    assert file_page({**JOB, "screenshot": "aGk="}, {"title": "Tool", **PAGE}, model) == ANSWER
    assert [type(question["messages"][0]["content"]) for _, _, question in seen] == [list, str]


def test_the_worker_credential_is_made_once_and_is_private(tmp_path):
    path = tmp_path / "worker-token"
    token = worker_token(path)
    assert len(token) >= 32 and worker_token(path) == token
    assert stat.S_IMODE(path.stat().st_mode) == 0o600 and list(tmp_path.iterdir()) == [path]
