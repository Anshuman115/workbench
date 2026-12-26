"""Public-network-only fetching for untrusted saved links and icons."""
import http.client
import ipaddress
import socket
import ssl
import time
from html.parser import HTMLParser
from urllib.parse import quote, urljoin, urlsplit


MAX_PAGE_BYTES = 750_000


def public_target(url, resolver=None):
    if not isinstance(url, str) or len(url) > 4096 or any(c.isspace() or ord(c) < 32 for c in url):
        raise ValueError('Invalid public link')
    try:
        parsed = urlsplit(url)
        host = (parsed.hostname or '').encode('idna').decode('ascii')
        port = parsed.port or (443 if parsed.scheme == 'https' else 80)
    except (ValueError, UnicodeError) as error:
        raise ValueError('Invalid public link') from error
    if parsed.scheme not in ('http', 'https') or not host or parsed.username is not None or parsed.password is not None or port != (443 if parsed.scheme == 'https' else 80):
        raise ValueError('Only public HTTP/HTTPS links on standard ports can be analysed')
    if host.rstrip('.').lower() == 'localhost' or host.lower().endswith(('.localhost', '.local', '.internal')):
        raise ValueError('Private network links cannot be analysed')
    try:
        addresses = (resolver or socket.getaddrinfo)(host, port, type=socket.SOCK_STREAM)
    except OSError as error:
        raise ValueError('This site could not be resolved') from error
    ips = list(dict.fromkeys(str(row[4][0]) for row in addresses))
    if not ips or any(not ipaddress.ip_address(ip.split('%')[0]).is_global for ip in ips):
        raise ValueError('Private network links cannot be analysed')
    path = quote(parsed.path or '/', safe="/%:@!$&'()*+,;=-._~")
    if parsed.query:
        path += '?' + quote(parsed.query, safe="/%?:@!$&'()*+,;=-._~")
    return parsed.scheme, host, port, path, ips


class PinnedHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, host, port, address, timeout):
        self.ssl_context = ssl.create_default_context()
        super().__init__(host, port=port, timeout=timeout, context=self.ssl_context)
        self.address = address

    def connect(self):
        sock = socket.create_connection((self.address, self.port), self.timeout)
        try:
            self.sock = self.ssl_context.wrap_socket(sock, server_hostname=self.host)
        except BaseException:
            sock.close()
            raise


class PinnedHTTPConnection(http.client.HTTPConnection):
    def __init__(self, host, port, address, timeout):
        super().__init__(host, port=port, timeout=timeout)
        self.address = address

    def connect(self):
        self.sock = socket.create_connection((self.address, self.port), self.timeout)


def safe_get(url, max_bytes=MAX_PAGE_BYTES):
    deadline = time.monotonic() + 30
    for _ in range(5):
        scheme, host, port, path, ips = public_target(url)
        timeout = min(8, deadline - time.monotonic())
        if timeout <= 0:
            raise ValueError('This site took too long to respond')
        cls = PinnedHTTPSConnection if scheme == 'https' else PinnedHTTPConnection
        connection = cls(host, port, ips[0], timeout)
        try:
            # Connect to the validated numeric address; TLS still validates the original hostname.
            connection.request('GET', path, headers={'Host': '[' + host + ']' if ':' in host else host, 'User-Agent': 'Workbench/1.0', 'Accept': 'text/html,image/*;q=0.8,*/*;q=0.5', 'Accept-Encoding': 'identity', 'Connection': 'close'})
            response = connection.getresponse()
            if response.status in (301, 302, 303, 307, 308):
                location = response.getheader('Location')
                if not location:
                    raise ValueError('This site returned an invalid redirect')
                url = urljoin(url, location)
                continue
            if response.status != 200:
                raise ValueError('This site returned HTTP ' + str(response.status))
            if response.getheader('Content-Encoding', 'identity').lower() not in ('identity', ''):
                raise ValueError('This site did not provide a bounded readable response')
            length = response.getheader('Content-Length')
            if length and int(length) > max_bytes:
                raise ValueError('This page or icon is too large to inspect')
            chunks = []
            size = 0
            while True:
                if time.monotonic() > deadline:
                    raise ValueError('This site took too long to read')
                chunk = response.read(min(65536, max_bytes + 1 - size))
                if not chunk:
                    break
                size += len(chunk)
                if size > max_bytes:
                    raise ValueError('This page or icon is too large to inspect')
                chunks.append(chunk)
            return b''.join(chunks), response.getheader('Content-Type', ''), url
        except (OSError, http.client.HTTPException) as error:
            raise ValueError('This site could not be read securely') from error
        finally:
            connection.close()
    raise ValueError('This site redirected too many times')


class PageParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.meta = {}
        self.icons = []
        self.title_parts = []
        self.parts = []
        self.article_parts = []
        self.in_title = False
        self.article_depth = 0
        self.skip = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in ('script', 'style', 'nav', 'noscript', 'template', 'svg'):
            self.skip.append(tag)
        if tag == 'title':
            self.in_title = True
        if tag == 'article':
            self.article_depth += 1
        if tag == 'meta':
            key = (attrs.get('property') or attrs.get('name') or '').lower()
            if key in ('og:title', 'og:description', 'description'):
                self.meta[key] = attrs.get('content', '')
        if tag == 'link' and attrs.get('href'):
            rel = (attrs.get('rel') or '').lower().split()
            if 'icon' in rel or 'apple-touch-icon' in rel:
                self.icons.append(attrs['href'])

    def handle_endtag(self, tag):
        if tag == 'title':
            self.in_title = False
        if tag == 'article':
            self.article_depth = max(0, self.article_depth - 1)
        if tag in self.skip:
            self.skip = self.skip[:self.skip.index(tag)]

    def handle_data(self, data):
        if self.skip:
            return
        if self.in_title:
            self.title_parts.append(data)
        if data.strip():
            self.parts.append(data.strip())
            if self.article_depth:
                self.article_parts.append(data.strip())


def parse_page(html, url):
    parser = PageParser()
    parser.feed(html)
    icons = list(dict.fromkeys(urljoin(url, value) for value in parser.icons))
    icons.sort(key=lambda value: urlsplit(value).path.lower().endswith('.svg'))
    icons.append(urljoin(url, '/favicon.ico'))
    return {'url':url, 'title':(parser.meta.get('og:title') or ' '.join(parser.title_parts))[:500], 'description':(parser.meta.get('og:description') or parser.meta.get('description') or '')[:2000], 'text':' '.join(parser.article_parts or parser.parts)[:20000], 'icons':icons[:6]}


def github_readme(url):
    import json
    import re
    parsed = urlsplit(url)
    parts = parsed.path.strip('/').split('/')
    if parsed.hostname != 'github.com' or len(parts) != 2 or any(not re.fullmatch(r'[A-Za-z0-9_.-]+', part) for part in parts):
        raise ValueError('This GitHub link is not a repository root')
    owner, repo = parts
    payload, _type, _url = safe_get('https://api.github.com/repos/' + owner + '/' + repo)
    metadata = json.loads(payload)
    branch = metadata.get('default_branch')
    if not isinstance(branch, str) or not branch:
        raise ValueError('This repository did not provide a default branch')
    raw_url = 'https://raw.githubusercontent.com/' + owner + '/' + repo + '/' + quote(branch, safe='') + '/'
    for filename in ('README.md','readme.md','README.rst','README'):
        try:
            readme, _type, _url = safe_get(raw_url + filename)
            return {'url':url,'title':str(metadata.get('name') or repo)[:500],'description':str(metadata.get('description') or '')[:2000],'text':readme.decode('utf-8',errors='replace')[:20000],'icons':['https://github.com/favicon.ico']}
        except ValueError:
            continue
    raise ValueError('This repository README could not be read')


def fetch_page(url):
    try:
        payload, content_type, final_url = safe_get(url)
    except ValueError:
        if urlsplit(url).hostname == 'github.com':
            return github_readme(url)
        raise
    if not any(value in content_type.lower() for value in ('text/html', 'application/xhtml+xml', 'text/plain')):
        raise ValueError('This link is not a readable web page. Add a description yourself.')
    encoding = 'utf-8'
    if 'charset=' in content_type.lower():
        encoding = content_type.lower().split('charset=',1)[1].split(';',1)[0].strip(' "\'')
    try:
        html = payload.decode(encoding, errors='replace')
    except LookupError:
        html = payload.decode('utf-8', errors='replace')
    return parse_page(html, final_url)


def prepare_logo(payload, content_type):
    import io
    import re
    import xml.etree.ElementTree as ET
    from PIL import Image
    if not payload or len(payload) > 512_000:
        raise ValueError('Icon is empty or too large')
    if 'svg' in content_type.lower() or payload.lstrip().startswith(b'<'):
        if len(payload) > 100_000 or b'<!DOCTYPE' in payload.upper() or b'<!ENTITY' in payload.upper():
            raise ValueError('Unsafe SVG declaration')
        try:
            root = ET.fromstring(payload)
        except ET.ParseError as error:
            raise ValueError('Invalid SVG icon') from error
        allowed = {'svg','g','path','rect','circle','ellipse','line','polyline','polygon','defs','use','symbol','clipPath','mask','linearGradient','radialGradient','stop','pattern','title','desc','style'}
        nodes = list(root.iter())
        if len(nodes) > 2000 or root.tag.rsplit('}',1)[-1] != 'svg':
            raise ValueError('Unsupported SVG icon')
        for node in nodes:
            if node.tag.rsplit('}',1)[-1] not in allowed:
                raise ValueError('SVG contains active or external content')
            for name, value in node.attrib.items():
                name = name.rsplit('}',1)[-1].lower()
                if name.startswith('on') or name == 'base' or name == 'href' and not value.startswith('#'):
                    raise ValueError('SVG contains active or external content')
            for value in [*node.attrib.values(), node.text or '']:
                if '\\' in value or '@' in value:
                    raise ValueError('Unsupported SVG style')
                if any(not ref.strip(' \"\'').startswith('#') for ref in re.findall(r'url\s*\(([^)]*)\)', value, re.I)):
                    raise ValueError('SVG references an external resource')
        from resvg_py import svg_to_bytes
        payload = svg_to_bytes(svg_string=ET.tostring(root, encoding='unicode'), width=128, height=128, skip_system_fonts=True)
    try:
        with Image.open(io.BytesIO(payload)) as image:
            if image.format not in ('PNG','JPEG','WEBP','ICO','GIF','BMP','TIFF','AVIF') or image.width * image.height > 1_000_000:
                raise ValueError('Unsupported or oversized site icon')
            image.load()
            clean = image.convert('RGBA')
            clean.thumbnail((128,128), Image.Resampling.LANCZOS)
            clean.info.clear()
            output = io.BytesIO()
            clean.save(output, format='PNG')
            return output.getvalue()
    except (OSError, Image.DecompressionBombError, Image.DecompressionBombWarning) as error:
        raise ValueError('Site icon could not be decoded') from error


def fetch_logo(page):
    for url in page['icons'][:3]:
        try:
            payload, content_type, _final_url = safe_get(url, max_bytes=512_000)
            return prepare_logo(payload, content_type)
        except (ValueError, OSError):
            continue
    return None
