"""Exercise capture forms in Chromium against an isolated QA server.

Writes are restricted to loopback origins. --read-only permits deployed shape checks.
Supply a temporary operator-created session file, never a password on the command line.
"""
import argparse
import json
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--origin', required=True)
    parser.add_argument('--auth-file', required=True, type=Path)
    parser.add_argument('--output-dir', required=True, type=Path)
    parser.add_argument('--browser')
    parser.add_argument('--read-only', action='store_true')
    args = parser.parse_args()
    if not args.read_only and urlsplit(args.origin).hostname not in ('localhost', '127.0.0.1', '::1'):
        parser.error('Write tests may run only against an isolated loopback QA origin')
    args.output_dir.mkdir(parents=True, exist_ok=True)
    auth = json.loads(args.auth_file.read_text())
    tests = Path(__file__).resolve().parents[1] / 'tests'
    evidence = {'origin': args.origin, 'read_only': args.read_only, 'runs': [], 'page_errors': []}
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=args.browser, headless=True, args=['--no-sandbox'])
        context = browser.new_context(viewport={'width': 1280, 'height': 900})
        context.add_cookies([{'name': auth['name'], 'value': auth['value'], 'url': args.origin, 'httpOnly': True, 'sameSite': 'Lax', 'secure': args.origin.startswith('https:')}])
        page = context.new_page()
        page.on('pageerror', lambda error: evidence['page_errors'].append(str(error)))
        for width, height in [(1280, 900), (820, 900), (390, 844)]:
            page.set_viewport_size({'width': width, 'height': height})
            page.goto(args.origin)
            page.wait_for_function("() => typeof showView === 'function' && state.csrf !== '' && Boolean(document.querySelector('#page h1'))")
            contracts = [('browser_capture_contract.js', 'captureFormContract'), ('browser_image_contract.js', 'screenshotCaptureContract'), ('browser_capture_responsive.js', 'captureResponsiveContract')]
            if not args.read_only and width in (1280, 390):
                contracts.append(('browser_capture_roundtrip.js', 'captureRoundtripContract'))
                contracts.append(('browser_capture_save_guard.js', 'captureSaveGuardContract'))
            for filename, function in contracts:
                source = (tests / filename).read_text()
                result = page.evaluate('async () => { ' + source + '; return await ' + function + '(); }')
                rows = result['results'] if isinstance(result, dict) else result
                evidence['runs'].append({'width': width, 'contract': function, 'results': rows})
                (args.output_dir / 'browser-results.json').write_text(json.dumps(evidence, indent=2))
                failed = [row for row in rows if not row['pass']]
                print(f'{width}px {function}: {len(rows) - len(failed)}/{len(rows)} passed', flush=True)
                if failed:
                    raise AssertionError(json.dumps(failed))
            # Capture actual dialog top layers, not reconstructed DOM screenshots.
            for kind in ('note', 'prompt', 'tool'):
                page.evaluate("document.querySelectorAll('dialog[open]').forEach(n=>n.close())")
                page.evaluate('(kind) => prepareEntryForm(null, kind)', kind)
                page.evaluate('document.fonts.ready')
                page.wait_for_timeout(220)
                page.screenshot(path=str(args.output_dir / f'{width}-{kind}.png'))
            page.evaluate("document.querySelectorAll('dialog[open]').forEach(n=>n.close());openUpload()")
            page.wait_for_timeout(220)
            page.screenshot(path=str(args.output_dir / f'{width}-screenshots.png'))
            page.evaluate("document.querySelectorAll('dialog[open]').forEach(n=>n.close())")
        browser.close()
    assert not evidence['page_errors'], evidence['page_errors']
    count = sum(len(run['results']) for run in evidence['runs'])
    print(f'Browser verification passed: {count} assertions; zero page errors.')


if __name__ == '__main__':
    main()
