"""Check Pages assets, clean routes, in-page targets, and the 25-guide graph."""

from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit

from build_topics import TOPICS

ROOT = Path(__file__).resolve().parents[1]
SITE = 'https://pages.example/openlens/'


class Page(HTMLParser):
    def __init__(self, path):
        super().__init__(convert_charrefs=True)
        self.ids = set()
        self.links = []
        self.feed(path.read_text(encoding='utf-8'))

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if 'id' in attributes:
            self.ids.add(attributes['id'])
        for key in ('href', 'src'):
            if attributes.get(key):
                self.links.append((tag, key, attributes[key]))


def main():
    guides = {f'topics/{slug}/' for slug, *_ in TOPICS}
    routes = {'', 'chat/', 'status/', 'live/', 'architecture/', 'third-party-models/'} | guides
    pages = [path for path in sorted(ROOT.rglob('*.html')) if path.parent in {ROOT, ROOT / 'topics'}
             or path.relative_to(ROOT).as_posix().removesuffix('index.html') in routes]
    errors = []
    parsed = {path: Page(path) for path in pages}
    for route in routes:
        path = ROOT / route / 'index.html'
        page = parsed.get(path)
        if not page or not any(tag == 'script' and key == 'src' and
                               urljoin(SITE + route, link).split('?', 1)[0] == SITE + 'assets/js/presence.js'
                               for tag, key, link in page.links):
            errors.append(f'Missing page or shared presence: {route or "home"}')
    hub = parsed[ROOT / 'architecture' / 'index.html']
    hub_guides = {url.removeprefix('../') for tag, key, url in hub.links if tag == 'a' and url.startswith('../topics/')}
    if hub_guides != guides:
        errors.append(f'Architecture topic coverage: {guides ^ hub_guides}')
    count = 0
    for path, page in parsed.items():
        relative = path.relative_to(ROOT).as_posix()
        base = urljoin(SITE, relative.removesuffix('index.html'))
        for tag, field, value in page.links:
            target = urlsplit(urljoin(base, value))
            if target.netloc != 'pages.example' or target.scheme not in ('http', 'https'):
                continue
            count += 1
            if not target.path.startswith('/openlens/'):
                errors.append(f'{relative}: escaped Pages base {value}')
                continue
            route = unquote(target.path.removeprefix('/openlens/'))
            destination = ROOT / route
            if destination.is_dir():
                destination /= 'index.html'
            if field == 'href' and target.path.endswith('.html'):
                errors.append(f'{relative}: legacy visible link {value}')
            if not destination.is_file():
                errors.append(f'{relative}: missing {tag} {field}={value}')
            elif target.fragment and destination in parsed and unquote(target.fragment) not in parsed[destination].ids:
                errors.append(f'{relative}: missing fragment {value}')
    if errors:
        raise SystemExit('\n'.join(errors))
    print(f'{len(routes)} clean routes, {len(guides)} hub guides and {count} relative links/assets/fragments verified.')


if __name__ == '__main__':
    main()
