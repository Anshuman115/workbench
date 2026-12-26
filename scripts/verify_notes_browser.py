"""Exercise note Markdown preview and file import in Chromium against an isolated QA server.

Writes are restricted to loopback origins. --read-only permits deployed shape checks.
Supply a temporary operator-created session file, never a password on the command line.
"""
import argparse
import json
import time
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright


def write_fixtures(directory, run):
    document = directory / f"qa-note-{run}.md"
    document.write_text(f"# Imported {run}\n\nBody written by the verifier.\n\n- alpha\n- beta\n", encoding="utf-8")
    rejected = directory / f"qa-note-{run}.pdf"
    rejected.write_bytes(b"%PDF-1.4 not a note\n")
    return document, rejected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", required=True)
    parser.add_argument("--auth-file", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--browser")
    parser.add_argument("--read-only", action="store_true")
    args = parser.parse_args()
    if not args.read_only and urlsplit(args.origin).hostname not in ("localhost", "127.0.0.1", "::1"):
        parser.error("Write tests may run only against an isolated loopback QA origin")
    args.output_dir.mkdir(parents=True, exist_ok=True)
    auth = json.loads(args.auth_file.read_text())
    contract = (Path(__file__).resolve().parents[1] / "tests" / "browser_notes_markdown.js").read_text()
    evidence = {"origin": args.origin, "read_only": args.read_only, "runs": [], "page_errors": []}
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=args.browser, headless=True, args=["--no-sandbox"])
        context = browser.new_context(viewport={"width": 1280, "height": 900})
        context.add_cookies([{"name": auth["name"], "value": auth["value"], "url": args.origin, "httpOnly": True, "sameSite": "Lax", "secure": args.origin.startswith("https:")}])
        page = context.new_page()
        page.on("pageerror", lambda error: evidence["page_errors"].append(str(error)))
        for width, height in ((1280, 900), (820, 900), (390, 844)):
            page.set_viewport_size({"width": width, "height": height})
            page.goto(args.origin)
            page.wait_for_function("() => typeof showView === 'function' && state.csrf !== '' && Boolean(document.querySelector('#page h1'))")
            rows = page.evaluate("async () => { " + contract + "; return await notesMarkdownContract(); }")
            evidence["runs"].append({"width": width, "contract": "notesMarkdownContract", "results": rows})
            failed = [row for row in rows if not row["pass"]]
            print(f"{width}px notesMarkdownContract: {len(rows) - len(failed)}/{len(rows)} passed", flush=True)
            if failed:
                raise AssertionError(json.dumps(failed))
            if not args.read_only:
                run = str(int(time.time() * 1000))
                document, rejected = write_fixtures(args.output_dir, run)
                page.evaluate("async () => { document.querySelectorAll('dialog[open]').forEach(node => node.close()); await showView('notes'); }")
                page.set_input_files("#note-import", [str(document), str(rejected)])
                page.wait_for_function("(title) => [...document.querySelectorAll('.entry-row strong')].some(node => node.textContent === title)", arg=f"Imported {run}")
                saved = page.evaluate("async (title) => { const found = await api('/api/entries?kind=note&q=' + encodeURIComponent(title.split(' ').pop())); const note = await api('/api/entries/' + found.entries[0].id); return { total: found.total, title: note.title, content: note.content }; }", f"Imported {run}")
                assert saved["total"] == 1, saved
                assert saved["title"] == f"Imported {run}", saved
                assert saved["content"] == "Body written by the verifier.\n\n- alpha\n- beta", saved
                notice = page.evaluate("document.querySelector('#toast').textContent")
                assert "Skipped" in notice and ".pdf" in notice, notice
                evidence["runs"][-1]["import"] = saved
                print(f"{width}px .md import: 1 saved, unsupported file reported", flush=True)
            page.evaluate("async () => { document.querySelectorAll('dialog[open]').forEach(node => node.close()); prepareEntryForm(null, 'note'); document.querySelector('#entry-content').value = '# Preview check\\n\\nSome **bold** text and a list.\\n\\n- one\\n- two\\n\\n```sh\\nverify.sh\\n```'; setNotePane('preview'); }")
            page.wait_for_function("() => Boolean(document.querySelector('#entry-preview h1'))")
            page.evaluate("document.fonts.ready")
            page.wait_for_timeout(240)
            page.screenshot(path=str(args.output_dir / f"{width}-note-preview.png"))
            page.evaluate("document.querySelectorAll('dialog[open]').forEach(node => node.close())")
            (args.output_dir / "browser-results.json").write_text(json.dumps(evidence, indent=2))
        browser.close()
    assert not evidence["page_errors"], evidence["page_errors"]
    count = sum(len(run["results"]) for run in evidence["runs"])
    print(f"Notes browser verification passed: {count} assertions; zero page errors.")


if __name__ == "__main__":
    main()
