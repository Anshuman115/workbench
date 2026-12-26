"""Shows the workflow and the skills from Git repositories. Git is the only place to change them.

Opening the page fetches the newest version, so a push is visible on the next visit. Nothing runs
on a schedule. If a repository cannot be reached, the last fetched copy is shown.
"""
import fcntl
import hashlib
import json
import os
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from flask import abort, current_app, jsonify

from .markdown_notes import render, split_frontmatter

FETCH_AGAIN_AFTER = 10
KNOWN_HOSTS = Path(__file__).with_name("github_known_hosts")


def fetch(url, folder, key_file):
    """Make the folder match the repository's default branch. Returns whether that worked."""
    stamp = folder.with_suffix(".checked")
    if stamp.exists() and time.time() - stamp.stat().st_mtime < FETCH_AGAIN_AFTER:
        return stamp.read_text() == "ok"
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_SSH_COMMAND": f"ssh -i '{key_file}' -o IdentitiesOnly=yes -o BatchMode=yes -o UserKnownHostsFile='{KNOWN_HOSTS}'"}

    def git(*args):
        # Links become plain text files, so a repository cannot point at other files on the server.
        subprocess.run(["git", "-C", str(folder), "-c", "core.symlinks=false", *args], check=True, capture_output=True, timeout=10, env=env)

    try:
        if not (folder / ".git").is_dir():
            folder.mkdir(parents=True, exist_ok=True)
            git("init", "--quiet")
        git("fetch", "--quiet", "--depth", "1", "--", url, "HEAD")
        git("reset", "--quiet", "--hard", "FETCH_HEAD")
        worked = True
    except (subprocess.SubprocessError, OSError) as error:
        current_app.logger.warning("Could not fetch a skills repository: %s", (getattr(error, "stderr", None) or b"").decode(errors="replace")[-300:] or type(error).__name__)
        worked = False
    stamp.write_text("ok" if worked else "failed")
    return worked


def load(refresh):
    """The copies of all repositories, in the configured order, and whether they are up to date."""
    urls = current_app.config["SKILL_REPOS"].split()
    if not urls:
        abort(503, description="No skills repository is set up")
    base = Path(current_app.config["STATE_DIR"]) / "skills"
    base.mkdir(mode=0o700, exist_ok=True)
    folders = [base / hashlib.sha256(url.encode()).hexdigest()[:16] for url in urls]
    current = True
    if refresh:
        app = current_app._get_current_object()
        key_file = app.config["SKILL_KEY_FILE"]

        def update(url, folder):
            with app.app_context():
                return fetch(url, folder, key_file)

        with open(base / "lock", "w") as lock, ThreadPoolExecutor(len(urls)) as pool:
            fcntl.flock(lock, fcntl.LOCK_EX)
            current = all(pool.map(update, urls, folders))
    return [folder for folder in folders if (folder / "skills").is_dir()], current


def skill_folders(repo):
    """Every skill as (group, folder). skills/<name> has no group, skills/<group>/<name> has one."""
    for item in sorted((repo / "skills").iterdir()):
        if (item / "SKILL.md").is_file():
            yield "", item
        elif item.is_dir():
            for path in sorted(item.glob("*/SKILL.md")):
                yield item.name, path.parent


def description(folder):
    return split_frontmatter((folder / "SKILL.md").read_text("utf-8"))[0].get("description", "")


def register(app):
    @app.get("/api/workflow")
    def workflow():
        repos, current = load(refresh=True)
        source = next((repo / "workflow.json" for repo in repos if (repo / "workflow.json").is_file()), None)
        if source is None:
            abort(503, description="No workflow.json could be read from the skills repositories")
        return jsonify({**json.loads(source.read_text("utf-8")), "current": current})

    @app.get("/api/skills")
    def skills():
        repos, current = load(refresh=True)
        groups = {}
        for repo in repos:
            if (repo / "workflow.json").is_file():
                continue
            for group, folder in skill_folders(repo):
                groups.setdefault(group, []).append({"skill": folder.name, "does": description(folder)})
        named = [{"title": group.replace("-", " ").capitalize() or "General", "skills": groups[group]} for group in sorted(groups, key=lambda name: (not name, name))]
        return jsonify(groups=named, current=current)

    @app.get("/api/skills/<name>")
    def skill(name):
        repos, _ = load(refresh=False)
        folder = next((folder for repo in repos for _, folder in skill_folders(repo) if folder.name == name), None)
        if folder is None:
            abort(404, description="That skill does not exist")
        files = []
        for path in sorted(folder.rglob("*.md"), key=lambda item: (item != folder / "SKILL.md", str(item))):
            source = path.read_text("utf-8")
            body = split_frontmatter(source)[1] if path.name == "SKILL.md" else source
            files.append({"name": path.relative_to(folder).as_posix(), "html": render(body, literal_html=True)})
        return jsonify(name=name, description=description(folder), files=files)
