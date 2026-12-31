"""Bounded, read-only evidence collection for a research job."""
from __future__ import annotations

import asyncio
import ipaddress
import os
import re
import socket
import stat
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from fnmatch import fnmatchcase
from pathlib import Path
from urllib.parse import urljoin

import httpx

PAGE_BYTES = 448 * 1024
EXCERPT_CHARS = 1500
FILE_BYTES = 256 * 1024
FILE_LINES = 120
FILE_EXTENSIONS = set(".md .txt .rst .py .js .ts .tsx .jsx .html .css .json .toml .yaml .yml .rs .go .java .c .h .cpp .hpp .sh .sql .rb .php .xml".split())
SKIP_DIRS = {"node_modules", "__pycache__", "runtime", "models", "vendor", "build", "dist"}
WORD = re.compile(r"[^\W_]{3,}", re.UNICODE)
STOP_WORDS = set("the and for that how what which from this with into about are you can does not have will show its please research inspect summarize".split())
ARTICLE_NOISE = re.compile(r"[ \t]*\[\s*(?:edit|citation\s+needed|\d+(?:\s*[,–-]\s*\d+)*)\s*\]", re.I)
LIST_REQUEST = re.compile(r"\b(?:trend(?:s|ing)?|top \d+|most popular|list (?:of|the|all|me)|which items)\b", re.I)
TREND_LIST = re.compile(r"\b(?:what(?:'s| is| are) (?:currently )?trending|current trends|trends (?:right )?(?:now|today)|"
                        r"trending (?:topics|items|hashtags|searches|products|videos|songs))\b", re.I)
BROAD_TRENDS = re.compile(r"(?:so[,:]? )?what(?:'s| is| are) (?:currently )?trending(?: right now| now| today)?[?.! ]*", re.I)
RANKING_HEADING = re.compile(r"\b(?:trending|top|most (?:searched|popular)|rising|viral)\b", re.I)
GUIDE_HEADING = re.compile(r"^(?:how|why|where|what (?:is|are)|ways to|steps?|tips?)\b", re.I)
PAGE_CHROME = "not(ancestor::nav or ancestor::footer or ancestor::header or ancestor::aside or ancestor::noscript)"
PYTHON_LATEST = "https://www.python.org/downloads/latest/"
GOOGLE_TRENDS_US = "https://trends.google.com/trending/rss?geo=US"


@dataclass(frozen=True)
class Page:
    url: str
    title: str
    text: str
    links: list[tuple[str, str]]
    mode: str = "article"
    has_list_items: bool = False


def web_target(value: str) -> httpx.URL:
    if not value or len(value) > 2048 or re.search(r"[\\\x00-\x20\x7f]", value):
        raise ValueError("Invalid web URL.")
    url = httpx.URL(value)
    port = {"http": 80, "https": 443}.get(url.scheme)
    if not port or not url.host or url.userinfo or url.port not in {None, port} or "%" in url.host:
        raise ValueError("Only public HTTP(S) destinations without credentials are supported.")
    if url.host == "gsor56.github.io" and re.fullmatch(
        r"/openlens/(?:architecture|chat|live|topics/[a-z0-9-]+)\.html", url.path
    ):
        url = url.copy_with(path=url.path.removesuffix(".html") + "/")
    return url.copy_with(fragment=None)


def github_raw(url: httpx.URL) -> httpx.URL:
    if url.host.lower() == "github.com":
        path = url.raw_path.split(b"?", 1)[0].decode("ascii")
        match = re.fullmatch(r"/([^/]+/[^/]+)/blob/(.+/.+)", path)
        if match:
            return web_target(f"https://raw.githubusercontent.com/{match[1]}/{match[2]}")
    return url


async def public_address(url: httpx.URL) -> str:
    records = await asyncio.get_running_loop().getaddrinfo(
        url.raw_host.decode("ascii"), url.port or (443 if url.scheme == "https" else 80),
        type=socket.SOCK_STREAM,
    )
    addresses = {ipaddress.ip_address(record[4][0]) for record in records}
    if not addresses or any(
        not address.is_global or address.is_multicast or address.is_reserved
        or (address.version == 6 and (address.ipv4_mapped or address.sixtofour or address.teredo))
        for address in addresses
    ):
        raise ValueError("Destination is not public.")
    return str(min(addresses, key=lambda address: (address.version, int(address))))


async def fetch_public(client: httpx.AsyncClient, url: httpx.URL, *,
                       redirects: int = 3, limit: int = PAGE_BYTES):
    for _ in range(redirects + 1):
        address = await public_address(url)
        async with client.stream(
            "GET", url.copy_with(host=address), follow_redirects=False,
            headers={"Host": url.netloc.decode("ascii"), "Accept-Encoding": "identity", "Cookie": "",
                     "User-Agent": "OpenLens/1.0 (read-only research)"},
            extensions={"sni_hostname": url.raw_host.decode("ascii")},
        ) as response:
            if response.status_code in {301, 302, 303, 307, 308} and response.headers.get("location"):
                url = web_target(urljoin(str(url), response.headers["location"]))
                continue
            response.raise_for_status()
            if response.headers.get("content-encoding", "identity").lower() not in {"identity", ""}:
                raise ValueError("Unsupported page encoding.")
            body = bytearray()
            async for chunk in response.aiter_raw(chunk_size=16384):
                body.extend(chunk[:limit - len(body)])
                if len(body) >= limit:
                    break
            content_type = response.headers.get("content-type", "").split(";", 1)[0].lower()
            return url, content_type, bytes(body), response.encoding or "utf-8"
    raise ValueError("Too many redirects.")


def keywords(text: str) -> set[str]:
    return set(WORD.findall(text.lower())) - STOP_WORDS


def detail_is_thin(text: str, question: str) -> bool:
    if len(" ".join(text.split())) < 300:
        return True
    return bool(LIST_REQUEST.search(question) and not re.search(r"(?:^|\n)\s*(?:[-*•]|\d+[.)])\s+\w", text))


def reader_root(tree):
    return (tree.xpath("(//main | //*[@role='main'])[1]")
            or tree.xpath("//article[count(//article)=1]") or tree.xpath("//body") or [tree])[0]


def node_text(node) -> str:
    return " ".join(ARTICLE_NOISE.sub("", " ".join(node.xpath(".//text()[not(ancestor::style or ancestor::script)]"))).split())


def structured_items(root, question: str) -> str:
    wanted = keywords(question)
    trend_list = TREND_LIST.search(question)
    choices = []
    for index, group in enumerate(root.xpath(f".//*[self::ol or self::ul or self::table][{PAGE_CHROME}]")[:36]):
        heading_nodes = group.xpath("preceding::*[self::h2 or self::h3][1]")
        heading = node_text(heading_nodes[0]) if heading_nodes else ""
        if trend_list and (not RANKING_HEADING.search(heading) or GUIDE_HEADING.search(heading)):
            continue
        if group.tag == "table":
            rows = [[node_text(cell) for cell in row.xpath("./td")] for row in group.xpath("./tr | ./tbody/tr")[:9]]
            items = [" | ".join(cells) for cells in rows if len(cells) >= 2 and cells[0].casefold() not in {"#", "rank", "position"}]
        else:
            items = [node_text(item) for item in group.xpath("./li")[:8]]
        items = list(dict.fromkeys(item for item in items if len(item) >= 4 and any(char.isalpha() for char in item)))[:8]
        if len(items) >= 2:
            score = (len(wanted & keywords(heading)), {"ul": 0, "ol": 1, "table": 2}[group.tag], len(items), -index)
            choices.append((score, heading, items))
    headings = [node_text(node) for node in root.xpath(f".//*[self::h2 or self::h3][{PAGE_CHROME}]")[:40]]
    numbered = [heading for heading in headings if re.match(r"^#?\d{1,3}[.): -]+\S", heading)][:8]
    if len(numbered) >= 3:
        choices.append(((len(wanted & keywords(" ".join(headings[:4]))), 1, len(numbered), 0), "", numbered))
    if not choices:
        return ""
    _, heading, items = max(choices)
    return "\n".join(([trim_paragraph(heading, 110)] if heading else []) + [f"- {trim_paragraph(item, 128)}" for item in items])


def excerpts(text: str, question: str, limit: int = EXCERPT_CHARS) -> str:
    if limit <= 0:
        return ""
    words = list(re.finditer(r"\S+", text[:PAGE_BYTES]))
    wanted = keywords(question)
    if len(text.strip()) <= limit:
        return text.strip()
    count = min(3, (len(words) + 189) // 190, max(1, (limit + 150) // 440))
    if not count:
        return ""
    window_chars = min(490, (limit - 2 * (count - 1)) // count)
    ranked = []
    for offset in range(0, len(words), 190):
        windows = []
        for start in range(offset, min(offset + 190, len(words)), 38):
            stop = min(start + 63, offset + 190, len(words))
            left, right = words[start].start(), words[stop - 1].end()
            sample = text[left:right]
            hit = next((word for word in WORD.finditer(sample.lower()) if word[0] in wanted), None)
            if hit:
                left = max(0, left + hit.start() - min(110, window_chars // 3))
            clip = text[left:left + window_chars].strip()
            windows.append((len(wanted & keywords(clip)), -left, clip))
        ranked.append(max(windows))
    selected = sorted(sorted(ranked, reverse=True)[:count], key=lambda item: -item[1])
    return "\n\n".join(item[2] for item in selected)[:limit].strip()


def section_excerpts(tree, question: str, limit: int = EXCERPT_CHARS, lead_text: str = "") -> str:
    wanted = keywords(question)
    ranked = []
    for index, section in enumerate(tree.xpath("//main//section[@id] | //article//section[@id]")[:40]):
        if section.xpath(".//section[@id]"):
            continue
        heading = section.xpath("string((.//h2 | .//h3 | .//h4)[1])")
        matches = wanted & keywords(section.get("id").replace("-", " ") + " " + heading)
        if matches:
            nodes = section.xpath(".//text()[not(ancestor::script or ancestor::style or ancestor::nav)]")
            text = " ".join(ARTICLE_NOISE.sub("", " ".join(nodes)).split())
            lead = " ".join(ARTICLE_NOISE.sub("", section.xpath("string((.//p)[1])")).split())
            if lead and lead in lead_text:
                text = text.replace(lead, "", 1)
                if len(text.split()) <= len(heading.split()) + 3:
                    continue
                text = " ".join(text.split())
            elif len(matches) > 1 and 80 <= len(lead) <= 350 and re.search(r"\b\d[\d,.]*\s*(?:[KMGT]i?B\b|%|cores?\b)", lead):
                text = f"{heading} {lead}".strip()
            ranked.append((len(matches), index, text))
    chosen = sorted(sorted(ranked, key=lambda item: (-item[0], item[1]))[:2], key=lambda item: item[1])
    if not chosen or limit <= 0:
        return ""
    share = min(540, (limit - 2 * (len(chosen) - 1)) // len(chosen))
    return "\n\n".join(trim_paragraph(text, share) for _, _, text in chosen)


def trim_paragraph(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    fragment, _, _ = text[:limit].rpartition(" ")
    return (fragment or text[:limit - 1]) + "…"


def article_excerpts(tree, article: str, question: str) -> str:
    paragraphs = tree.xpath("(//main | //article | //*[@id='mw-content-text'])//p["
                            "not(ancestor::nav or ancestor::aside or ancestor::table or ancestor::footer)]")
    lead = ""
    for paragraph in paragraphs[:24]:
        text = " ".join(ARTICLE_NOISE.sub("", paragraph.text_content()).split())
        if len(text) >= 55 and len(keywords(text)) >= 6:
            lead = text
            break
    if not lead and article:
        lead = next((line.strip() for line in article.splitlines() if len(line.strip()) >= 55), "")
    if not lead:
        return section_excerpts(tree, question) or excerpts(article, question)
    introduction = trim_paragraph(lead, 495)
    remaining = EXCERPT_CHARS - len(introduction) - 2
    ranked = section_excerpts(tree, question, remaining, lead)
    if not ranked:
        start = article.find(lead)
        if 0 <= start < 600:
            article = article[start + len(lead):].lstrip()
        if article.strip() != introduction:
            ranked = excerpts(article, question, remaining)
    return "\n\n".join(part for part in (introduction, ranked) if part)


def parse_python_release(url: httpx.URL, page: str, today: date) -> dict | None:
    if url.scheme != "https" or url.host not in {"www.python.org", "python.org"}:
        return None
    release = re.fullmatch(r"/downloads/release/python-([0-9]+)/", url.path)
    heading = re.search(r"<h1\b[^>]*>\s*Python\s+([0-9]+\.[0-9]+\.[0-9]+)\s*</h1>", page, re.I)
    dated = re.search(r"Release\s+date:\s*(?:</strong>\s*)?([A-Za-z]+)\.?\s+(\d{1,2}),\s+(\d{4})", page, re.I)
    if not (release and heading and dated and release[1] == heading[1].replace(".", "")):
        return None
    try:
        released = datetime.strptime(f"{dated[1][:3]} {dated[2]} {dated[3]}", "%b %d %Y").date()
    except ValueError:
        return None
    if released > today:
        return None
    version = heading[1]
    return {"index": 1, "title": f"Python {version} release | Python.org", "url": str(url),
            "text": f"Python {version}; release date {released.isoformat()}.",
            "read_mode": "official_release", "version": version, "release_date": released.isoformat()}


async def python_latest_release(today: date) -> list[dict]:
    async with httpx.AsyncClient(timeout=4, trust_env=False) as client:
        url, mime, body, encoding = await fetch_public(client, web_target(PYTHON_LATEST), limit=160 * 1024)
    if mime != "text/html":
        return []
    source = parse_python_release(url, body.decode(encoding, errors="replace"), today)
    return [source] if source else []


def trend_feed_items(body: bytes, now: datetime) -> list[str]:
    from lxml import etree

    try:
        root = etree.fromstring(body, parser=etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False))
    except etree.XMLSyntaxError:
        return []
    seen = {}
    for item in root.findall("./channel/item")[:20]:
        try:
            published = parsedate_to_datetime(item.findtext("pubDate", ""))
        except (TypeError, ValueError, OverflowError):
            continue
        if published.tzinfo is None or not now - timedelta(days=1) <= published <= now + timedelta(minutes=10):
            continue
        title = " ".join(item.findtext("title", "").split())
        if 1 < len(title) <= 120:
            seen.setdefault(title.casefold(), title)
    return list(seen.values())[:6]


async def google_trend_feed(now: datetime) -> Page | None:
    async with httpx.AsyncClient(trust_env=False, timeout=httpx.Timeout(3, connect=2)) as client:
        target, _, body, _ = await fetch_public(client, web_target(GOOGLE_TRENDS_US), limit=96 * 1024)
    items = await asyncio.to_thread(trend_feed_items, body, now.astimezone(timezone.utc))
    if len(items) < 2:
        return None
    heading = "Trending Google searches in the United States"
    return Page(str(target), "Google Trends · United States", "\n".join([heading, *(f"- {item}" for item in items)]),
                [], "web_text", has_list_items=True)


def page_links(tree, url: httpx.URL, question: str) -> list[tuple[str, str]]:
    wanted = keywords(question)
    candidates = {}
    home = url.host.lower()
    repo = url.path.strip("/").split("/")[:2]
    same_repo = home == "github.com" and len(repo) == 2
    for position, anchor in enumerate(tree.iter("a")):
        if position >= 600:
            break
        href = (anchor.get("href") or "").strip()
        if not href or href.startswith("#"):
            continue
        try:
            target = web_target(urljoin(str(url), href))
        except (ValueError, httpx.InvalidURL):
            continue
        if target == url or str(target) in candidates:
            continue
        if re.search(r"/(?:login|logout|sign[-_]?in|sign[-_]?up|settings|edit|delete)(?:/|$)", target.path, re.I):
            continue
        label = " ".join(ARTICLE_NOISE.sub("", anchor.text_content()).split())[:120]
        if not label:
            continue
        relevant = len(wanted & keywords(label + " " + target.path))
        internal = (target.host == home if not same_repo else
                    target.host in {home, "raw.githubusercontent.com"} and target.path.strip("/").split("/")[:2] == repo)
        if not internal and not relevant:
            continue
        useful = bool(re.search(r"/(?:blob|tree|docs?|guide|reference)(?:/|$)", target.path, re.I))
        candidates[str(target)] = (relevant, useful, internal, -position, label)
    best = sorted(candidates, key=candidates.get, reverse=True)[:10]
    return [(candidates[link][-1], link) for link in best]


def parse_page(url: httpx.URL, content_type: str, body: bytes, encoding: str, question: str) -> Page:
    title = (url.path.rstrip("/").rsplit("/", 1)[-1] if url.host == "raw.githubusercontent.com" else url.host) or url.host
    if not body:
        return Page(str(url), title, "", [])
    if content_type not in {"text/html", "application/xhtml+xml", ""}:
        textual = content_type.startswith("text/") or content_type in {"application/json", "application/xml"}
        text = body.decode(encoding, errors="replace") if textual and b"\0" not in body else ""
        return Page(str(url), title, excerpts(text, question), [], "web_text")
    import trafilatura
    from lxml import etree, html

    try:
        tree = html.fromstring(body.decode(encoding, errors="replace"), parser=html.HTMLParser(no_network=True))
    except (ValueError, etree.ParserError):
        return Page(str(url), title, "", [])
    title = " ".join(tree.xpath("string(//title)").split())[:120] or title
    links = page_links(tree, url, question)
    article = trafilatura.extract(tree, include_comments=False, include_tables=True,
                                  include_formatting=True, favor_recall=True)
    if article and len(article) < 400 and re.search(r"(?:enable|requires?) javascript|javascript is required", article, re.I):
        article = ""
    cleaned = ARTICLE_NOISE.sub("", article or "")
    root = reader_root(tree)
    list_question = LIST_REQUEST.search(question)
    if len(cleaned.strip()) < 300 or (list_question and not re.search(r"(?m)^\s*[-*\d]+[.)]?\s+\w", cleaned)):
        nodes = root.xpath(f".//*[self::h2 or self::h3 or self::li or self::p][{PAGE_CHROME}]")[:120]
        fallback = "\n".join(dict.fromkeys(node_text(node) for node in nodes))[:24000]
        if len(fallback) > len(cleaned):
            cleaned = fallback
    text = article_excerpts(tree, cleaned, question)
    items = structured_items(root, question) if list_question else ""
    if items:
        lead = "" if TREND_LIST.search(question) else trim_paragraph(text.split("\n\n", 1)[0], 270)
        text = "\n\n".join(part for part in (lead, items) if part)[:EXCERPT_CHARS]
    return Page(str(url), title, text, links, has_list_items=bool(items))


def chromium_has_headroom() -> bool:
    for usage_file, limit_file in (
        ("/sys/fs/cgroup/memory.current", "/sys/fs/cgroup/memory.max"),
        ("/sys/fs/cgroup/memory/memory.usage_in_bytes", "/sys/fs/cgroup/memory/memory.limit_in_bytes"),
    ):
        try:
            usage = int(Path(usage_file).read_text().strip())
            limit = int(Path(limit_file).read_text().strip())
        except (OSError, ValueError):
            continue
        return min(limit, 4 * 1024**3) - usage >= 1024**3
    return False


async def chromium_html(client, url: httpx.URL, document: bytes, browser_lock) -> str:
    from playwright.async_api import async_playwright

    async with browser_lock:
        if not chromium_has_headroom():
            return ""
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch(
                headless=True, chromium_sandbox=True, timeout=2500,
                args=["--disable-dev-shm-usage", "--disable-gpu", "--disable-quic", "--disable-background-networking", "--renderer-process-limit=1",
                      "--proxy-server=http://127.0.0.1:1", "--proxy-bypass-list=<-loopback>",
                      "--host-resolver-rules=MAP * ~NOTFOUND", "--force-webrtc-ip-handling-policy=disable_non_proxied_udp"],
            )
            try:
                context = await browser.new_context(service_workers="block", accept_downloads=False)
                page = await context.new_page()
                remaining = 5
                served_document = False

                async def serve(route):
                    nonlocal remaining, served_document
                    request = route.request
                    try:
                        candidate = web_target(request.url)
                        if request.method == "GET" and candidate == url and request.resource_type == "document" and not served_document:
                            served_document = True
                            await route.fulfill(body=document, content_type="text/html")
                            return
                        if (request.method == "GET" and request.resource_type == "script" and remaining
                                and (candidate.scheme, candidate.netloc) == (url.scheme, url.netloc)):
                            remaining -= 1
                            _, mime, script, _ = await fetch_public(client, candidate, redirects=0, limit=96 * 1024)
                            if mime in {"text/javascript", "application/javascript", "application/x-javascript"}:
                                await route.fulfill(body=script, content_type=mime)
                                return
                    except (ValueError, OSError, httpx.HTTPError, httpx.InvalidURL):
                        pass
                    await route.abort()

                async def block_socket(websocket):
                    await websocket.close()

                await context.route("**/*", serve)
                await context.route_web_socket("**/*", block_socket)
                await page.goto(str(url), wait_until="domcontentloaded", timeout=2500)
                return await page.evaluate("limit => document.documentElement.outerHTML.slice(0, limit)", PAGE_BYTES)
            finally:
                await browser.close()


async def browse_page(url: str, question: str, *, browser_lock, allow_chromium, on_scan=None) -> Page:
    selected = github_raw(web_target(url))
    async with httpx.AsyncClient(trust_env=False, timeout=httpx.Timeout(3, connect=2),
                                 limits=httpx.Limits(max_keepalive_connections=0, max_connections=1)) as client:
        target, content_type, body, encoding = await fetch_public(client, selected)
        if on_scan is not None:
            await on_scan()
        page = await asyncio.to_thread(parse_page, target, content_type, body, encoding, question)
        if not page.text and body and content_type == "text/html" and allow_chromium():
            try:
                document = await chromium_html(client, target, body, browser_lock)
                if document:
                    rendered = await asyncio.to_thread(parse_page, target, content_type, document.encode(), "utf-8", question)
                    if rendered.text or rendered.links:
                        return Page(rendered.url, rendered.title, rendered.text, rendered.links, "rendered_article", rendered.has_list_items)
            except Exception:
                pass
        return page


def workspace_root(authenticated: bool) -> Path | None:
    directory = os.getenv("AGENT_WORKSPACE_DIR")
    if authenticated and directory:
        try:
            root = Path(directory).resolve(strict=True)
            if root.is_dir() and root != root.parent and root != Path.home().resolve():
                return root
        except (OSError, ValueError, RuntimeError):
            pass
    return None


def workspace_parts(path: str) -> list[str]:
    parts = path.split("/")
    if (len(path) > 240 or re.search(r'[\\:\x00-\x1f*?"<>|]', path)
            or any(not part or part.startswith(".") or part.endswith((".", " "))
                   or part.lower() in SKIP_DIRS for part in parts)):
        raise ValueError("Path must be a visible file inside the workspace.")
    leaf = Path(parts[-1])
    if (leaf.stem.lower() in {"secrets", "credentials", "passwords", "id_rsa", "id_ed25519"}
            or (leaf.suffix.lower() not in FILE_EXTENSIONS and leaf.name not in {"README", "LICENSE", "Makefile", "Dockerfile"})):
        raise ValueError("Only workspace text files are supported.")
    return parts


def find_workspace_files(root: Path, pattern: str) -> list[str]:
    if (not pattern or len(pattern) > 100 or re.search(r"[\\:\x00-\x1f]", pattern)
            or any(not part or part in {".", ".."} for part in pattern.split("/"))):
        raise ValueError("Use a relative filename or glob.")
    remaining = 1500
    pending = [(root, 0)]
    results = []
    while pending and remaining and len(results) < 10:
        directory, depth = pending.pop()
        try:
            if directory.resolve(strict=True) != directory:
                continue
            with os.scandir(directory) as entries:
                for entry in entries:
                    remaining -= 1
                    if not entry.name.startswith(".") and not entry.is_symlink():
                        if depth < 6 and entry.name.lower() not in SKIP_DIRS and entry.is_dir(follow_symlinks=False):
                            pending.append((Path(entry.path), depth + 1))
                        elif entry.is_file(follow_symlinks=False):
                            location = Path(entry.path).relative_to(root).as_posix()
                            if fnmatchcase(location, pattern) or fnmatchcase(location, pattern.removeprefix("**/")) or ("/" not in pattern and fnmatchcase(entry.name, pattern)):
                                try:
                                    workspace_parts(location)
                                    results.append(location)
                                except ValueError:
                                    pass
                    if not remaining or len(results) == 10:
                        break
        except OSError:
            continue
    return sorted(results)


def read_workspace_file(root: Path, path: str, start: int, end: int | None) -> tuple[str, int, int]:
    parts = workspace_parts(path)
    end = min(end if end is not None else start + FILE_LINES - 1, start + FILE_LINES - 1)
    if not 1 <= start <= end <= 10000:
        raise ValueError("Invalid workspace line range.")
    filename = root.joinpath(*parts)
    resolved = filename.resolve(strict=True)
    if resolved != filename or not resolved.is_relative_to(root) or not stat.S_ISREG(resolved.stat().st_mode):
        raise ValueError("Only regular, non-symlink workspace files are readable.")
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NONBLOCK", 0)
    if os.open in os.supports_dir_fd and hasattr(os, "O_NOFOLLOW"):
        directory_flags = flags | os.O_DIRECTORY | os.O_NOFOLLOW
        directory = os.open(root, directory_flags)
        try:
            for part in parts[:-1]:
                child = os.open(part, directory_flags, dir_fd=directory)
                os.close(directory)
                directory = child
            descriptor = os.open(parts[-1], flags | os.O_NOFOLLOW, dir_fd=directory)
        finally:
            os.close(directory)
    else:
        descriptor = os.open(resolved, flags)
    with os.fdopen(descriptor, "rb") as handle:
        if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
            raise ValueError("Only regular workspace files are readable.")
        content = handle.read(FILE_BYTES + 1)
    if b"\x00" in content:
        raise ValueError("Not a text file.")
    lines = content[:FILE_BYTES].decode("utf-8-sig", errors="replace").splitlines()
    excerpt = []
    size = 0
    for line in lines[start - 1:end]:
        if size >= EXCERPT_CHARS - 1:
            break
        excerpt.append(line[:EXCERPT_CHARS - size])
        size += len(excerpt[-1]) + 1
    return "\n".join(excerpt), start, start + len(excerpt) - 1
