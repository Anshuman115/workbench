"""Resource UI contracts. Mutating fixtures are restricted to isolated loopback QA."""
import argparse
import json
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--origin',required=True)
    parser.add_argument('--auth-file',required=True,type=Path)
    parser.add_argument('--output-dir',required=True,type=Path)
    parser.add_argument('--browser',required=True)
    parser.add_argument('--read-only',action='store_true')
    args=parser.parse_args()
    if not args.read_only and urlsplit(args.origin).hostname not in ('127.0.0.1','localhost','::1'):
        parser.error('Write tests require an isolated loopback QA origin')
    auth=json.loads(args.auth_file.read_text())
    args.output_dir.mkdir(parents=True,exist_ok=True)
    evidence={'origin':args.origin,'read_only':args.read_only,'runs':[],'page_errors':[]}
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=args.browser,args=['--no-sandbox'])
        context=browser.new_context(viewport={'width':1280,'height':900})
        context.add_cookies([{'name':auth['name'],'value':auth['value'],'url':args.origin,'httpOnly':True,'sameSite':'Lax','secure':args.origin.startswith('https:')}])
        page=context.new_page()
        page.on('pageerror',lambda error:evidence['page_errors'].append(str(error)))
        for width,height in [(1280,900),(820,900),(390,844)]:
            page.set_viewport_size({'width':width,'height':height})
            page.goto(args.origin)
            page.wait_for_function("() => typeof showView === 'function' && state.csrf !== '' && Boolean(document.querySelector('#page h1'))")
            page.evaluate("async()=>{await showView('resources');}")
            rows=[]
            if not args.read_only:
                source=(Path(__file__).resolve().parents[1]/'tests/browser_resources.js').read_text()
                rows=page.evaluate('async()=>{'+source+';return await resourceUiContract();}')
            check=page.evaluate('''() => {
              const main=document.querySelector('#main');
              openSearch();
              const searchWidth=document.querySelector('#search').getBoundingClientRect().width;
              document.querySelector('.shell').classList.remove('searching');
              return [
                {name:'Resource search is visible and clearly labelled',pass:searchWidth>80 && document.querySelector('#search').getAttribute('aria-label').includes('description')},
                {name:'Resource groups have accessible headings',pass:[...document.querySelectorAll('.resource-group')].every(n=>Boolean(n.querySelector('h2')))},
                {name:'Every saved resource has a logo or useful fallback',pass:[...document.querySelectorAll('[data-resource-id]')].every(n=>Boolean(n.querySelector('.resource-logo')))},
                {name:'Resource viewport does not overflow horizontally',pass:main.scrollWidth<=main.clientWidth+1 && document.documentElement.scrollWidth<=innerWidth+1},
                {name:'Saved descriptions are text rather than injected markup',pass:[...document.querySelectorAll('.resource-description')].every(n=>n.children.length===0)}
              ];
            }''')
            rows.extend(check)
            page.wait_for_function("() => [...document.querySelectorAll('img.resource-logo')].every(n=>{n.loading='eager';return n.complete;})")
            rows.append({'name':'Cached site logos load as local images','pass':page.evaluate("() => [...document.querySelectorAll('img.resource-logo')].every(n=>n.naturalWidth>0 && new URL(n.src).origin===location.origin)")})
            page.screenshot(path=str(args.output_dir/f'{width}-resources.png'))
            page.evaluate("document.querySelector('#main').focus()")
            page.keyboard.press('Space');page.keyboard.press('Space')
            rows.append({'name':'Physical double-space opens Add link','pass':page.evaluate("() => document.querySelector('#entry-dialog').open && document.querySelector('#entry-form').dataset.kind==='resource'")})
            page.wait_for_timeout(220)
            page.screenshot(path=str(args.output_dir/f'{width}-add-link.png'))
            page.evaluate("document.querySelectorAll('dialog[open]').forEach(n=>n.close())")
            evidence['runs'].append({'width':width,'results':rows})
            (args.output_dir/'resource-browser-results.json').write_text(json.dumps(evidence,indent=2))
            failed=[row for row in rows if not row['pass']]
            print(f'{width}px Resources: {len(rows)-len(failed)}/{len(rows)} passed',flush=True)
            if failed:
                raise AssertionError(json.dumps(failed))
        browser.close()
    assert not evidence['page_errors'],evidence['page_errors']
    print('Resource browser verification passed:',sum(len(run['results']) for run in evidence['runs']),'assertions; zero page errors.')


if __name__=='__main__':
    main()
