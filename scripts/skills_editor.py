"""The only writer of the skills checkout. Runs on the host, outside the container.

The website sends one JSON line per connection over a Unix socket. A save is a commit that has
reached GitHub: if the push fails, the checkout goes back to how it was. Between requests the
checkout is updated from GitHub once a minute. Requests run one at a time, so saves cannot overlap.
"""
import argparse
import hashlib
import json
import logging
import os
import re
import socketserver
import subprocess
import time
from pathlib import Path

SKILL = re.compile(r"[a-z0-9-]{1,80}")
FILE = re.compile(r"[A-Za-z0-9_-]{1,80}\.md")
COMMIT = re.compile(r"[0-9a-f]{40}")
SYNC_SECONDS = 60
MAX_REQUEST = 2_000_000


class Refused(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


class Editor:
    def __init__(self, repo):
        self.repo = Path(repo).resolve()

    def git(self, *args):
        return subprocess.run(
            ["git", "-C", str(self.repo), *args], check=True, capture_output=True, timeout=30,
            env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
        ).stdout.decode("utf-8")

    def path(self, skill, file):
        if not (isinstance(skill, str) and SKILL.fullmatch(skill) and isinstance(file, str) and FILE.fullmatch(file)):
            raise Refused(404, "That prompt does not exist")
        path = self.repo / "skills" / skill / file
        if not path.is_file() or path.resolve() != path:
            raise Refused(404, "That prompt does not exist")
        return path

    def sync(self):
        self.git("fetch", "--quiet")
        self.git("merge", "--quiet", "--ff-only", "@{upstream}")

    def commits(self, path):
        lines = self.git("log", "-n", "200", "--format=%H%x1f%cI%x1f%s", "--", str(path)).splitlines()
        return [dict(zip(("commit", "date", "subject"), line.split("\x1f", 2))) for line in lines]

    def known(self, path, commit):
        found = next((item for item in self.commits(path) if item["commit"] == commit), None) if isinstance(commit, str) and COMMIT.fullmatch(commit) else None
        if not found:
            raise Refused(404, "That version does not exist")
        return found

    def at(self, path, commit):
        return self.git("show", f"{commit}:{path.relative_to(self.repo)}")

    def write(self, path, content, base, message):
        try:
            self.sync()
        except (subprocess.SubprocessError, OSError):
            raise Refused(502, "GitHub could not be reached, so nothing was saved. Try again.")
        current = path.read_bytes()
        if hashlib.sha256(current).hexdigest() != base:
            raise Refused(409, "This prompt changed since you opened it. Copy your text, then cancel to load the new version.")
        if current == content.encode("utf-8"):
            raise Refused(400, "Nothing changed")
        previous = self.commits(path)[0]["commit"]
        try:
            path.write_text(content, encoding="utf-8", newline="")
            self.git("commit", "--quiet", "-m", message, "--", str(path))
            self.git("push", "--quiet", "origin", "HEAD")
        except (subprocess.SubprocessError, OSError):
            self.git("reset", "--quiet", "--hard", "@{upstream}")
            raise Refused(502, "GitHub did not accept the change, so nothing was saved. Try again.")
        return {"previous": previous}

    def answer(self, request):
        path = self.path(request.get("skill"), request.get("file"))
        label = path.parent.name if path.name == "SKILL.md" else f"{path.parent.name}/{path.name}"
        action = request.get("action")
        if action == "save":
            return self.write(path, request["content"], request["base"], f"Edit {label} on the website")
        if action == "history":
            return {"versions": self.commits(path)}
        if action == "version":
            commit = self.known(path, request.get("commit"))["commit"]
            return {"diff": self.git("show", "--format=", "--no-color", "--no-ext-diff", commit, "--", str(path))}
        if action == "restore":
            old = self.known(path, request.get("commit"))
            return self.write(path, self.at(path, old["commit"]), request["base"], f"Restore {label} to the version of {old['date'][:16].replace('T', ' ')}")
        raise Refused(400, "Unknown request")


class Handler(socketserver.StreamRequestHandler):
    timeout = 10

    def handle(self):
        try:
            reply = {"status": 200, **self.server.editor.answer(json.loads(self.rfile.readline(MAX_REQUEST)))}
        except Refused as error:
            reply = {"status": error.status, "error": str(error)}
        except Exception as error:
            logging.exception("Request failed")
            reply = {"status": 500, "error": f"The change could not be made ({type(error).__name__})"}
        self.wfile.write(json.dumps(reply).encode("utf-8") + b"\n")


class Server(socketserver.UnixStreamServer):
    def __init__(self, socket_path, repo):
        Path(socket_path).unlink(missing_ok=True)
        super().__init__(str(socket_path), Handler)
        # The container runs as another user. Protect the folder that holds this socket instead.
        os.chmod(socket_path, 0o666)
        self.editor = Editor(repo)
        self.next_sync = 0

    def service_actions(self):
        if time.monotonic() < self.next_sync:
            return
        try:
            self.editor.sync()
        except (subprocess.SubprocessError, OSError) as error:
            logging.warning("Could not update from GitHub: %s", getattr(error, "stderr", b"") or error)
        self.next_sync = time.monotonic() + SYNC_SECONDS


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, help="skills checkout, with an upstream branch it can push to")
    parser.add_argument("--socket", required=True, help="path of the Unix socket to create")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    with Server(args.socket, args.repo) as server:
        server.serve_forever()


if __name__ == "__main__":
    main()
