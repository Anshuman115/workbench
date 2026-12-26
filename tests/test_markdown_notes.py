import io

from tests.test_auth import login, make_app


def auth_client(tmp_path):
    app = make_app(tmp_path)
    client = app.test_client()
    csrf = login(client)
    return app, client, {"X-CSRF-Token": csrf}


def preview(client, headers, content):
    return client.post("/api/notes/preview", json={"content": content}, headers=headers)


def import_notes(client, headers, files, project=""):
    data = {"files": [(io.BytesIO(payload), name) for name, payload in files]}
    if project:
        data["project"] = project
    return client.post("/api/notes/import", data=data, headers=headers, content_type="multipart/form-data")


def notes(client):
    listed = client.get("/api/entries?kind=note&limit=250").json["entries"]
    return [client.get("/api/entries/" + item["id"]).json for item in listed]


def test_preview_requires_a_session_and_csrf(tmp_path):
    app = make_app(tmp_path)
    assert app.test_client().post("/api/notes/preview", json={"content": "# x"}).status_code == 401
    _, client, headers = auth_client(tmp_path)
    assert preview(client, {}, "# x").status_code == 403
    assert preview(client, headers, "# x").status_code == 200


def test_preview_renders_the_structures_notes_use(tmp_path):
    _, client, headers = auth_client(tmp_path)
    source = "# Heading\n\nSome **bold** and *italic* text.\n\n- one\n- two\n\n1. first\n\n```python\ndef f():\n    return 1\n```\n\n> quoted\n\n| a | b |\n|---|---|\n| 1 | 2 |\n"
    html = preview(client, headers, source).json["html"]
    assert "<h1>Heading</h1>" in html
    assert "<strong>bold</strong>" in html and "<em>italic</em>" in html
    assert "<ul>" in html and "<li>one</li>" in html and "<ol>" in html
    assert 'class="language-python"' in html and "def f():" in html and "return 1" in html
    assert "<blockquote>" in html
    assert "<th>a</th>" in html and "<td>1</td>" in html


def test_preview_keeps_single_line_breaks_and_code_indentation(tmp_path):
    _, client, headers = auth_client(tmp_path)
    html = preview(client, headers, "first line\nsecond line").json["html"]
    assert "<br>" in html
    assert "first line" in html and "second line" in html
    code = preview(client, headers, "```\nif x:\n    y()\n```").json["html"]
    assert "    y()" in code


def test_preview_never_returns_executable_html(tmp_path):
    _, client, headers = auth_client(tmp_path)
    source = '<script>alert(1)</script>\n\n<img src=x onerror="alert(1)">\n\n<a href="javascript:alert(1)">bad</a>\n\n<p style="position:fixed">styled</p>\n\n<iframe src="https://example.com"></iframe>'
    html = preview(client, headers, source).json["html"]
    for forbidden in ("<script", "onerror", "javascript:", "style=", "<iframe", "alert(1)"):
        assert forbidden not in html.lower()
    assert "bad" in html


def test_preview_links_open_safely(tmp_path):
    _, client, headers = auth_client(tmp_path)
    html = preview(client, headers, "[example](https://example.com/page)").json["html"]
    assert 'href="https://example.com/page"' in html
    assert 'rel="noopener noreferrer nofollow"' in html
    assert 'target="_blank"' in html


def test_preview_rejects_content_it_cannot_render(tmp_path):
    _, client, headers = auth_client(tmp_path)
    assert preview(client, headers, "x" * 200001).status_code == 400
    assert preview(client, headers, "bad\x00value").status_code == 400
    assert client.post("/api/notes/preview", json={"content": 5}, headers=headers).status_code == 400
    assert client.post("/api/notes/preview", json={"text": "# x"}, headers=headers).status_code == 400


def test_preview_of_an_empty_note_is_empty(tmp_path):
    _, client, headers = auth_client(tmp_path)
    response = preview(client, headers, "")
    assert response.status_code == 200
    assert response.json["html"].strip() == ""


def test_import_uses_the_first_heading_as_the_title(tmp_path):
    _, client, headers = auth_client(tmp_path)
    response = import_notes(client, headers, [("meeting.md", b"# Weekly review\n\nDecisions and owners.\n")])
    assert response.status_code == 200
    assert response.json["imported"] == 1
    saved = notes(client)[0]
    assert saved["kind"] == "note"
    assert saved["title"] == "Weekly review"
    assert saved["content"] == "Decisions and owners."


def test_import_reads_a_frontmatter_title_and_drops_the_block(tmp_path):
    _, client, headers = auth_client(tmp_path)
    payload = b'---\ntitle: "Quoted title"\nstatus: inbox\ntags: []\n---\n\nBody stays here.\n'
    assert import_notes(client, headers, [("note.md", payload)]).json["imported"] == 1
    saved = notes(client)[0]
    assert saved["title"] == "Quoted title"
    assert saved["content"] == "Body stays here."


def test_a_document_that_only_looks_like_frontmatter_keeps_its_text(tmp_path):
    _, client, headers = auth_client(tmp_path)
    payload = b"---\n\nA note that starts with a rule.\n\n---\n\nMore text.\n"
    assert import_notes(client, headers, [("rule.md", payload)]).json["imported"] == 1
    saved = notes(client)[0]
    assert saved["title"] == "rule"
    assert saved["content"].startswith("---\n\nA note that starts with a rule.")


def test_import_falls_back_to_the_file_name(tmp_path):
    _, client, headers = auth_client(tmp_path)
    assert import_notes(client, headers, [("loose-thoughts.md", b"No heading here.\n")]).json["imported"] == 1
    assert notes(client)[0]["title"] == "loose-thoughts"


def test_import_preserves_indentation_and_blank_lines(tmp_path):
    _, client, headers = auth_client(tmp_path)
    payload = b"  indented first line\n\n\n\tsecond block\n\nend"
    import_notes(client, headers, [("kept.md", payload)])
    assert notes(client)[0]["content"] == "  indented first line\n\n\n\tsecond block\n\nend"


def test_import_normalises_windows_line_endings(tmp_path):
    _, client, headers = auth_client(tmp_path)
    import_notes(client, headers, [("crlf.md", b"# Windows\r\n\r\nBody line.\r\n")])
    assert notes(client)[0]["content"] == "Body line."


def test_import_accepts_several_files_and_reports_skipped_ones(tmp_path):
    _, client, headers = auth_client(tmp_path)
    response = import_notes(client, headers, [
        ("one.md", b"# One\n\nFirst.\n"),
        ("two.markdown", b"# Two\n\nSecond.\n"),
        ("plain.txt", b"# Three\n\nThird.\n"),
        ("picture.png", b"\x89PNG\r\n\x1a\n"),
        ("empty.md", b""),
    ])
    assert response.status_code == 200
    assert response.json["imported"] == 3
    assert {entry["title"] for entry in notes(client)} == {"One", "Two", "Three"}
    assert {item["name"] for item in response.json["skipped"]} == {"picture.png", "empty.md"}


def test_import_rejects_unreadable_text_and_oversized_files(tmp_path):
    _, client, headers = auth_client(tmp_path)
    response = import_notes(client, headers, [
        ("broken.md", b"# Broken\n\n\xff\xfe bad bytes\n"),
        ("huge.md", b"# Huge\n\n" + b"x" * 200001),
    ])
    assert response.status_code == 200
    assert response.json["imported"] == 0
    assert {item["name"] for item in response.json["skipped"]} == {"broken.md", "huge.md"}
    assert notes(client) == []


def test_import_needs_at_least_one_file(tmp_path):
    _, client, headers = auth_client(tmp_path)
    assert client.post("/api/notes/import", data={}, headers=headers, content_type="multipart/form-data").status_code == 400


def test_imported_notes_take_the_chosen_project(tmp_path):
    _, client, headers = auth_client(tmp_path)
    import_notes(client, headers, [("scoped.md", b"# Scoped\n\nText.\n")], project="Handbook")
    assert notes(client)[0]["project"] == "Handbook"
    assert "Handbook" in client.get("/api/meta").json["projects"]


def test_import_always_creates_notes(tmp_path):
    _, client, headers = auth_client(tmp_path)
    import_notes(client, headers, [("skill.md", b"---\nname: demo\n---\n\n# Demo\n\nInstructions.\n")])
    assert len(notes(client)) == 1
    assert client.get("/api/entries?kind=skill").json["total"] == 0


def test_an_exported_note_reimports_without_duplicating_its_heading(tmp_path):
    _, client, headers = auth_client(tmp_path)
    created = client.post("/api/entries", json={"kind": "note", "title": "Round trip", "content": "Body text only."}, headers=headers).json
    exported = client.get("/api/entries/" + created["id"] + "/markdown").data
    assert b"# Round trip" in exported
    assert import_notes(client, headers, [("round-trip.md", exported)]).json["imported"] == 1
    saved = [entry for entry in notes(client) if entry["id"] != created["id"]][0]
    assert saved["title"] == "Round trip"
    assert saved["content"] == "Body text only."


def test_import_requires_a_signed_in_session(tmp_path):
    client = make_app(tmp_path).test_client()
    assert client.post("/api/notes/import", data={}, content_type="multipart/form-data").status_code == 401


def test_a_note_titled_from_its_first_line_drops_the_heading_marker(tmp_path):
    _, client, headers = auth_client(tmp_path)
    created = client.post("/api/entries", json={"kind": "note", "content": "# Reading list\n\n- one\n- two"}, headers=headers).json
    assert created["title"] == "Reading list"
    assert created["content"] == "# Reading list\n\n- one\n- two"


def test_a_prompt_keeps_its_first_line_as_the_title(tmp_path):
    _, client, headers = auth_client(tmp_path)
    created = client.post("/api/entries", json={"kind": "prompt", "content": "# stay literal\nSecond line."}, headers=headers).json
    assert created["title"] == "# stay literal"
