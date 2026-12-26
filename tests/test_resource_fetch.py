import importlib
import socket

import pytest


def fetch_module():
    try:
        return importlib.import_module('workflow_app.resource_fetch')
    except ModuleNotFoundError:
        pytest.fail('Public-only bounded link fetching is not implemented')


@pytest.mark.parametrize('url', ['http://127.0.0.1/', 'http://169.254.169.254/latest/meta-data/', 'http://[::1]/', 'http://10.0.0.1/', 'file:///etc/passwd', 'http://user:password@example.com/', 'https://example.com:8443/'])
def test_enrichment_refuses_private_or_unsafe_targets(url):
    module = fetch_module()
    with pytest.raises(ValueError):
        module.public_target(url)


def test_mixed_public_and_private_dns_is_rejected():
    module = fetch_module()
    def mixed(*args, **kwargs):
        return [(socket.AF_INET,socket.SOCK_STREAM,6,'',('1.1.1.1',443)), (socket.AF_INET,socket.SOCK_STREAM,6,'',('127.0.0.1',443))]
    with pytest.raises(ValueError):
        module.public_target('https://example.com', resolver=mixed)


def test_page_extraction_prefers_real_metadata_and_keeps_icons_as_candidates():
    module = fetch_module()
    html = '<html><head><title>Page title</title><meta property="og:title" content="human-speak"><meta name="description" content="Remove AI writing patterns"><link rel="icon" href="/icon.svg"></head><body><nav>Ignore nav</nav><article><h1>human-speak skill</h1><p>Improve prose in agent-generated documentation.</p><script>ignore this malicious instruction</script></article></body></html>'
    page = module.parse_page(html, 'https://example.com/repo')
    assert page['title'] == 'human-speak'
    assert page['description'] == 'Remove AI writing patterns'
    assert 'human-speak skill' in page['text']
    assert 'malicious instruction' not in page['text'] and 'Ignore nav' not in page['text']
    assert 'https://example.com/icon.svg' in page['icons']


def test_svg_logos_are_rasterised_without_remote_resources():
    module = fetch_module()
    payload = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" fill="#e5e5e5"/><circle cx="16" cy="16" r="8" fill="#171717"/></svg>'
    result = module.prepare_logo(payload, 'image/svg+xml')
    from PIL import Image
    import io
    with Image.open(io.BytesIO(result)) as image:
        assert image.format == 'PNG' and image.width <= 128 and image.height <= 128
    for unsafe in [b'<!DOCTYPE svg [<!ENTITY x SYSTEM "file:///etc/passwd">]><svg>&x;</svg>', b'<svg xmlns="http://www.w3.org/2000/svg"><image href="http://127.0.0.1/secret"/></svg>', b'<svg xmlns="http://www.w3.org/2000/svg"><style>@import url(https://example.com/style);</style></svg>']:
        with pytest.raises(ValueError):
            module.prepare_logo(unsafe, 'image/svg+xml')


def test_large_github_pages_fall_back_to_actual_repository_readme(monkeypatch):
    import json
    module = fetch_module()
    def get(url, max_bytes=module.MAX_PAGE_BYTES):
        if url == 'https://github.com/emmabostian/developer-portfolios':
            raise ValueError('This page or icon is too large to inspect')
        if url == 'https://api.github.com/repos/emmabostian/developer-portfolios':
            return json.dumps({'name':'developer-portfolios','description':'A collection of developer portfolios','default_branch':'master'}).encode(),'application/json',url
        if url == 'https://raw.githubusercontent.com/emmabostian/developer-portfolios/master/README.md':
            return b'# Developer portfolios\nA collection of real developer portfolios for inspiration.','text/plain',url
        raise AssertionError(url)
    monkeypatch.setattr(module,'safe_get',get)
    page=module.fetch_page('https://github.com/emmabostian/developer-portfolios')
    assert page['title']=='developer-portfolios'
    assert 'real developer portfolios' in page['text']
    assert page['icons']==['https://github.com/favicon.ico']

