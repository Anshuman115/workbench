import datetime
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from workflow_app.backup_job import seconds_until_next
from workflow_app.link_worker import describe
from workflow_app.model import Model

JOB = {"url": "https://example.com/tool", "needs_title": True, "needs_description": True, "about": "I build software."}
PAGE = {"title": "Tool", "description": "", "text": "A tool"}


@pytest.fixture
def provider():
    seen = []

    class Handler(BaseHTTPRequestHandler):
        answer = ""
        status = 200
        text_only = False

        def do_POST(self):
            question = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append((self.path, self.headers["Authorization"], question))
            has_image = isinstance(question["messages"][0]["content"], list)
            body = json.dumps({"choices": [{"message": {"content": Handler.answer}}]}).encode()
            self.send_response(400 if Handler.text_only and has_image else Handler.status)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield Handler, seen, Model(f"http://127.0.0.1:{server.server_port}/v1", "some-model", "key")
    server.shutdown()
    server.server_close()


def test_a_link_is_described_by_the_configured_model(provider):
    handler, seen, model = provider
    handler.answer = '```json\n{"title": "Tool", "description": "Does  one thing."}\n```'
    assert describe(JOB, PAGE, model) == {"title": "Tool", "description": "Does one thing."}
    path, key, body = seen[0]
    assert path == "/v1/chat/completions" and key == "Bearer key" and body["model"] == "some-model"


@pytest.mark.parametrize("answer", ["", "Sorry", '{"title": "Tool"}', '{"title": "example.com", "description": "x"}'])
def test_a_useless_answer_is_refused(provider, answer):
    handler, _, model = provider
    handler.answer = answer
    with pytest.raises(ValueError):
        describe(JOB, PAGE, model)


@pytest.mark.parametrize("now, hours", [("2026-12-26T03:00", 0.5), ("2026-12-26T03:30", 24), ("2026-12-31T23:30", 4)])
def test_the_backup_waits_for_half_past_three(now, hours):
    assert seconds_until_next(datetime.datetime.fromisoformat(now + "+00:00")) == hours * 3600
