"""Shows the workflow and the skills from Git repositories. Git is the only place to change them.

The page shows the last copy at once, then asks for the newest version with ?fetch and draws itself
again if anything changed. Nothing runs on a schedule. If a repository cannot be reached, the last
copy stays.
"""
import fcntl
import hashlib
import json
import os
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from flask import abort, current_app, jsonify, request

from .markdown_notes import first_heading, render, split_frontmatter

FETCH_AGAIN_AFTER = 10
KNOWN_HOSTS = Path(__file__).with_name("github_known_hosts")


def fetch(url, folder, key_file):
    """Make the folder match the repository's default branch, and note whether that worked."""
    stamp = folder.with_suffix(".checked")
    if stamp.exists() and time.time() - stamp.stat().st_mtime < FETCH_AGAIN_AFTER:
        return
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
        result = "ok"
    except (subprocess.SubprocessError, OSError) as error:
        current_app.logger.warning("Could not fetch a skills repository: %s", (getattr(error, "stderr", None) or b"").decode(errors="replace")[-300:] or type(error).__name__)
        result = "failed"
    stamp.write_text(result)


def load():
    """The copies of all repositories in the configured order, and the state the page compares."""
    urls = current_app.config["SKILL_REPOS"].split()
    if not urls:
        abort(503, description="No skills repository is set up")
    base = Path(current_app.config["STATE_DIR"]) / "skills"
    base.mkdir(mode=0o700, exist_ok=True)
    folders = [base / hashlib.sha256(url.encode()).hexdigest()[:16] for url in urls]
    stamps = [folder.with_suffix(".checked") for folder in folders]
    if "fetch" in request.args or not all(stamp.exists() for stamp in stamps):
        app = current_app._get_current_object()
        key_file = app.config["SKILL_KEY_FILE"]

        def update(url, folder):
            with app.app_context():
                fetch(url, folder, key_file)

        with open(base / "lock", "w") as lock, ThreadPoolExecutor(len(urls)) as pool:
            fcntl.flock(lock, fcntl.LOCK_EX)
            list(pool.map(update, urls, folders))
    repos = [folder for folder in folders if (folder / "skills").is_dir()]
    commits = [subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], check=True, capture_output=True, text=True, timeout=10).stdout.strip() for repo in repos]
    return repos, {"commits": commits, "current": all(stamp.read_text() == "ok" for stamp in stamps)}


def skill_folders(repo):
    """Every skill as (group, folder). skills/<name> has no group, skills/<group>/<name> has one."""
    for item in sorted((repo / "skills").iterdir()):
        if (item / "SKILL.md").is_file():
            yield "", item
        elif item.is_dir():
            for path in sorted(item.glob("*/SKILL.md")):
                yield item.name, path.parent


def workflow_repo(repos):
    return next((repo for repo in repos if (repo / "workflow.json").is_file()), None)


def rule_files(repo):
    """The shared rules that the workflow copies into each project: every Markdown file in rules/."""
    return sorted(path for path in (repo / "rules").glob("*.md") if path.is_file() and not path.name.startswith("."))


def description(folder):
    return split_frontmatter((folder / "SKILL.md").read_text("utf-8"))[0].get("description", "")


def register(app):
    @app.get("/api/workflow")
    def workflow():
        repos, status = load()
        repo = workflow_repo(repos)
        if repo is None:
            abort(503, description="No workflow.json could be read from the skills repositories")
        flow = json.loads((repo / "workflow.json").read_text("utf-8"))
        rules = []
        for path in rule_files(repo):
            meta, body = split_frontmatter(path.read_text("utf-8"))
            rules.append({"skill": path.name, "does": meta.get("description") or first_heading(body)})
        if rules:
            flow["groups"].append({"title": "Shared rules, copied into each project", "skills": rules})
        return jsonify({**flow, **status})

    @app.get("/api/skills")
    def skills():
        repos, status = load()
        groups = {}
        for repo in repos:
            if (repo / "workflow.json").is_file():
                continue
            for group, folder in skill_folders(repo):
                groups.setdefault(group, []).append({"skill": folder.name, "does": description(folder)})
        named = [{"title": group.replace("-", " ").capitalize() or "General", "skills": groups[group]} for group in sorted(groups, key=lambda name: (not name, name))]
        return jsonify(groups=named, **status)

    @app.get("/api/skills/<name>")
    def skill(name):
        repos, _ = load()
        repo = workflow_repo(repos)
        rule = next((path for path in rule_files(repo) if path.name == name), None) if repo else None
        if rule:
            body = split_frontmatter(rule.read_text("utf-8"))[1]
            return jsonify(name=name, description="", files=[{"name": name, "html": render(body, literal_html=True)}])
        folder = next((folder for repo in repos for _, folder in skill_folders(repo) if folder.name == name), None)
        if folder is None:
            abort(404, description="That skill does not exist")
        files = []
        for path in sorted(folder.rglob("*.md"), key=lambda item: (item != folder / "SKILL.md", str(item))):
            source = path.read_text("utf-8")
            body = split_frontmatter(source)[1] if path.name == "SKILL.md" else source
            files.append({"name": path.relative_to(folder).as_posix(), "html": render(body, literal_html=True)})
        return jsonify(name=name, description=description(folder), files=files)
