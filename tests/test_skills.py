import json
import os
import subprocess

import pytest

from tests.test_auth import login, make_app

SOURCE = '---\nname: tdd\ndescription: "Test first."\n---\n\n# TDD\n\n<rules>\n\n- Say <why>\n\n</rules>\n\n<script>alert(1)</script>\n'
WORKFLOW = {"steps": [{"skill": "tdd"}], "groups": []}


def push(folder, files):
    for name, text in files.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(text)
    for args in (["init", "-q", "-b", "main"], ["add", "-A"], ["-c", "user.name=Test", "-c", "user.email=test@example.com", "commit", "-qm", "Change"]):
        subprocess.run(["git", "-C", str(folder), *args], check=True, capture_output=True)


@pytest.fixture
def repos(tmp_path):
    main, own = tmp_path / "main", tmp_path / "own"
    push(main, {"workflow.json": json.dumps(WORKFLOW), "skills/tdd/SKILL.md": SOURCE, "skills/tdd/mocking.md": "# Mocking\n", "secret.md": "private", "SKILL.md": "outside"})
    push(own, {"skills/writing/plain/SKILL.md": "---\nname: plain\ndescription: Short words.\n---\nBe brief.", "skills/writing/plain/notes/more.md": "More", "skills/solo/SKILL.md": "Alone"})
    return main, own


@pytest.fixture
def client(tmp_path, repos, monkeypatch):
    monkeypatch.setattr("workflow_app.skills.FETCH_AGAIN_AFTER", 0)
    app = make_app(tmp_path)
    app.config["SKILL_REPOS"] = " ".join(map(str, repos))
    return app.test_client()


def test_skills_need_a_login(client):
    for path in ("/api/workflow", "/api/skills", "/api/skills/tdd"):
        assert client.get(path).status_code == 401


def test_prompt_keeps_its_tags_as_text_and_lists_its_other_files(client):
    login(client)
    answer = client.get("/api/workflow").json
    assert answer.pop("current") and len(answer.pop("commits")) == 2 and answer == WORKFLOW
    data = client.get("/api/skills/tdd").json
    main, extra = data["files"]
    assert data["description"] == "Test first."
    assert "&lt;rules&gt;" in main["html"] and "Say &lt;why&gt;" in main["html"]
    assert "<script>" not in main["html"] and "description:" not in main["html"]
    assert extra["name"] == "mocking.md"


def test_other_repositories_are_listed_by_folder(client):
    login(client)
    assert client.get("/api/skills").json["groups"] == [
        {"title": "Writing", "skills": [{"skill": "plain", "does": "Short words."}]},
        {"title": "General", "skills": [{"skill": "solo", "does": ""}]},
    ]
    assert [file["name"] for file in client.get("/api/skills/plain").json["files"]] == ["SKILL.md", "notes/more.md"]


def test_a_push_shows_up_when_the_page_asks_for_the_newest_version(client, repos):
    login(client)
    before = client.get("/api/skills").json
    push(repos[1], {"skills/writing/plain/SKILL.md": "New text"})
    assert client.get("/api/skills").json == before
    assert client.get("/api/skills?fetch").json["commits"] != before["commits"]
    assert "New text" in client.get("/api/skills/plain").json["files"][0]["html"]


def test_a_newly_pushed_rule_file_shows_up_on_my_workflow(client, repos):
    login(client)
    assert client.get("/api/workflow").json["groups"] == []
    push(repos[0], {"rules/agent rules.md": "# How agents behave\n\n<b>Ask</b> first.", "research/compare-notes.md": "# Unrelated", "rules/data.json": "{}", "rules/old/draft.md": "# Draft"})
    assert client.get("/api/workflow?fetch").json["groups"] == [
        {"title": "Shared rules, copied into each project", "skills": [{"skill": "agent rules.md", "does": "How agents behave"}]},
    ]
    file = client.get("/api/skills/agent%20rules.md").json["files"][0]
    assert file["name"] == "agent rules.md" and "&lt;b&gt;Ask&lt;/b&gt; first." in file["html"]
    for name in ("compare-notes.md", "data.json", "draft.md", "secret.md", "SKILL.md", "workflow.json"):
        assert client.get("/api/skills/" + name).status_code == 404


def test_rules_of_other_repositories_are_not_shown(client, repos):
    push(repos[1], {"rules/other.md": "# Other"})
    login(client)
    assert client.get("/api/workflow").json["groups"] == []
    assert client.get("/api/skills/other.md").status_code == 404


def test_the_last_copy_stays_when_github_is_down(client, repos):
    login(client)
    client.get("/api/skills")
    repos[1].rename(repos[1].with_name("gone"))
    data = client.get("/api/skills?fetch").json
    assert data["current"] is False and data["groups"][0]["skills"][0]["skill"] == "plain"
    assert client.get("/api/skills/plain").status_code == 200


@pytest.mark.parametrize("name", ["..", "%2e%2e", "missing", "..%2f..", "."])
def test_only_skills_in_the_folder_can_be_read(client, name):
    login(client)
    client.get("/api/skills")
    assert client.get("/api/skills/" + name).status_code in (404, 405)


def test_a_link_out_of_the_repository_is_not_followed(client, repos, tmp_path):
    (tmp_path / "private.md").write_text("server secret")
    link = repos[1] / "skills" / "solo" / "link.md"
    os.symlink(tmp_path / "private.md", link)
    push(repos[1], {"skills/solo/SKILL.md": "Changed"})
    login(client)
    assert "server secret" not in client.get("/api/skills/solo").get_data(as_text=True)


def test_without_repositories_the_page_says_so(tmp_path):
    client = make_app(tmp_path).test_client()
    login(client)
    answer = client.get("/api/skills")
    assert answer.status_code == 503 and "No skills repository" in answer.json["error"]
