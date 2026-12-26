import json
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path

import pytest

from scripts.skills_editor import Server
from tests.test_auth import login, make_app

SOURCE = '---\nname: tdd\ndescription: "Test first."\n---\n\n# TDD\n\n<rules>\n\n- Say <why>\n\n</rules>\n\n<script>alert(1)</script>\n'


def git(folder, *args):
    return subprocess.run(["git", "-C", str(folder), *args], check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def repo(tmp_path, monkeypatch):
    for role in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{role}_NAME", "Test")
        monkeypatch.setenv(f"GIT_{role}_EMAIL", "test@example.com")
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(tmp_path / "github.git")], check=True)
    folder = tmp_path / "skills-repo"
    subprocess.run(["git", "clone", "-q", str(tmp_path / "github.git"), str(folder)], check=True, capture_output=True)
    skill = folder / "skills" / "tdd"
    skill.mkdir(parents=True)
    (folder / "workflow.json").write_text(json.dumps({"steps": [{"skill": "tdd"}], "groups": []}))
    (skill / "SKILL.md").write_text(SOURCE)
    (skill / "mocking.md").write_text("# Mocking\n")
    (folder / "secret.md").write_text("private")
    (folder / "SKILL.md").write_text("outside")
    git(folder, "checkout", "-q", "-B", "main")
    git(folder, "add", "-A")
    git(folder, "commit", "-qm", "First version")
    git(folder, "push", "-qu", "origin", "main")
    return folder


@pytest.fixture
def client(tmp_path, repo):
    # Unix socket paths are limited to about 100 characters, so this cannot live in tmp_path.
    sockets = Path(tempfile.mkdtemp(dir="/tmp"))
    server = Server(sockets / "s", repo)
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
    app = make_app(tmp_path)
    app.config.update(SKILLS_DIR=str(repo), SKILLS_SOCKET=str(sockets / "s"))
    yield app.test_client()
    server.shutdown()
    server.server_close()
    shutil.rmtree(sockets)


def prompt(client, name="SKILL.md"):
    return next(item for item in client.get("/api/skills/tdd").get_json()["files"] if item["name"] == name)


def on_github(repo, path="skills/tdd/SKILL.md"):
    return subprocess.run(["git", "-C", str(repo.parent / "github.git"), "show", f"main:{path}"], check=True, capture_output=True, text=True).stdout


def test_workflow_needs_a_login(client):
    for path in ("/api/workflow", "/api/skills/tdd", "/api/skills/tdd/SKILL.md/versions"):
        assert client.get(path).status_code == 401
    assert client.put("/api/skills/tdd/SKILL.md", json={}).status_code == 401


def test_prompt_keeps_its_tags_as_text_and_lists_its_other_files(client):
    login(client)
    assert client.get("/api/workflow").get_json()["steps"] == [{"skill": "tdd"}]
    data = client.get("/api/skills/tdd").get_json()
    main, extra = data["files"]
    assert data["description"] == "Test first."
    assert "&lt;rules&gt;" in main["html"] and "Say &lt;why&gt;" in main["html"]
    assert "<script" not in main["html"]
    assert main["source"] == SOURCE
    assert extra["name"] == "mocking.md"


@pytest.mark.parametrize("name", ["missing", "..", "%2e%2e", "..%2f..", "tdd%2f..", "."])
def test_only_steps_in_the_folder_can_be_read(client, name):
    login(client)
    response = client.get("/api/skills/" + name)
    assert response.status_code in (404, 405)
    assert b"private" not in response.data and b"outside" not in response.data


def test_missing_files_give_a_clear_message(client, tmp_path):
    login(client)
    client.application.config["SKILLS_DIR"] = str(tmp_path / "nothing")
    response = client.get("/api/workflow")
    assert response.status_code == 503
    assert "not on this server" in response.get_json()["error"]


def test_save_reaches_github_and_undo_brings_the_old_text_back(client, repo):
    headers = {"X-CSRF-Token": login(client)}
    changed = SOURCE + "\nUnicode stays: é ✓\n"
    saved = client.put("/api/skills/tdd/SKILL.md", json={"content": changed, "base": prompt(client)["base"]}, headers=headers)
    assert saved.status_code == 200, saved.get_data(as_text=True)
    assert prompt(client)["source"] == changed == on_github(repo)

    undone = client.post("/api/skills/tdd/SKILL.md/restore", json={"commit": saved.get_json()["previous"], "base": prompt(client)["base"]}, headers=headers)
    assert undone.status_code == 200
    assert prompt(client)["source"] == SOURCE == on_github(repo)

    versions = client.get("/api/skills/tdd/SKILL.md/versions").get_json()["versions"]
    assert len(versions) == 3 and versions[-1]["subject"] == "First version"
    diff = client.get("/api/skills/tdd/SKILL.md/versions/" + versions[1]["commit"]).get_json()["diff"]
    assert "+Unicode stays: é ✓" in diff
    assert git(repo, "status", "--porcelain") == ""


def test_save_needs_the_csrf_token(client):
    login(client)
    assert client.put("/api/skills/tdd/SKILL.md", json={"content": SOURCE, "base": "x"}).status_code == 403


def test_a_change_made_elsewhere_is_never_overwritten(client, repo, tmp_path):
    headers = {"X-CSRF-Token": login(client)}
    base = prompt(client, "mocking.md")["base"]
    mac = tmp_path / "mac"
    subprocess.run(["git", "clone", "-q", str(tmp_path / "github.git"), str(mac)], check=True)
    (mac / "skills" / "tdd" / "mocking.md").write_text("# From the Mac\n")
    git(mac, "commit", "-qam", "Mac edit")
    git(mac, "push", "-q")
    response = client.put("/api/skills/tdd/mocking.md", json={"content": "# From the website\n", "base": base}, headers=headers)
    assert response.status_code == 409
    assert on_github(repo, "skills/tdd/mocking.md") == "# From the Mac\n"
    assert prompt(client, "mocking.md")["source"] == "# From the Mac\n"


def test_a_refused_push_changes_nothing(client, repo, tmp_path):
    headers = {"X-CSRF-Token": login(client)}
    git(tmp_path / "github.git", "config", "receive.maxInputSize", "1")
    response = client.put("/api/skills/tdd/mocking.md", json={"content": "# New\n", "base": prompt(client, "mocking.md")["base"]}, headers=headers)
    assert response.status_code == 502
    assert prompt(client, "mocking.md")["source"] == "# Mocking\n"
    assert git(repo, "status", "--porcelain", "--branch") == "## main...origin/main"


@pytest.mark.parametrize("content", ["", "   ", "# No header", SOURCE.replace("name: tdd", "name: other"), SOURCE.replace('description: "Test first."\n', ""), "x\x00", None, pytest.param(SOURCE + "x" * 200001, id="too-long")])
def test_a_prompt_agents_could_not_find_is_refused(client, content):
    headers = {"X-CSRF-Token": login(client)}
    response = client.put("/api/skills/tdd/SKILL.md", json={"content": content, "base": prompt(client)["base"]}, headers=headers)
    assert response.status_code == 400
    assert prompt(client)["source"] == SOURCE


@pytest.mark.parametrize("path", ["tdd/new.md", "tdd/..%2f..%2fsecret.md", "..%2f/secret.md", "tdd/.git", "tdd/workflow.json"])
def test_only_existing_prompts_can_be_changed(client, repo, path):
    headers = {"X-CSRF-Token": login(client)}
    assert client.put("/api/skills/" + path, json={"content": "# Text", "base": "x"}, headers=headers, follow_redirects=True).status_code in (404, 405)
    assert git(repo, "status", "--porcelain") == ""


def test_a_link_out_of_the_folder_is_not_followed(client, repo):
    headers = {"X-CSRF-Token": login(client)}
    (repo / "skills" / "tdd" / "link.md").symlink_to(repo / "secret.md")
    assert client.put("/api/skills/tdd/link.md", json={"content": "# Text", "base": "x"}, headers=headers).status_code == 404
    assert (repo / "secret.md").read_text() == "private"


def test_editing_says_so_when_the_helper_is_down(client):
    headers = {"X-CSRF-Token": login(client)}
    client.application.config["SKILLS_SOCKET"] = "/tmp/no-such-socket"
    response = client.put("/api/skills/tdd/SKILL.md", json={"content": SOURCE + "x", "base": "x"}, headers=headers)
    assert response.status_code == 503
    assert "not available" in response.get_json()["error"]
    assert client.get("/api/skills/tdd").status_code == 200
