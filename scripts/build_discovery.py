"""Generate public crawler discovery files for the OpenLens Pages site."""

import argparse
from pathlib import Path
from xml.etree.ElementTree import Element, SubElement, tostring

from build_topics import TOPICS

ROOT = Path(__file__).resolve().parents[1]
BASE = "https://openlens.cv/"
PAGES = [
    ("", "OpenLens developer workspace", "MIT-licensed, free and ad-free workspace for notes, sandboxed cloud tasks, web research, and developer tools."),
    ("chat/", "OpenLens workspace", "Write, research, use cloud tools, and chat in one place."),
    ("architecture/", "How OpenLens works", "One flagship open-weight model, workspace tools, GPU turn scheduling, and privacy."),
    ("live/", "Live activity", "Current OpenLens sessions, model throughput, response latency, and GPU status."),
    ("status/", "Server status", "Live API health checks and recorded service availability."),
    ("third-party-models/", "Hosted AI models and privacy", "Hosted model routing, provider data handling, and privacy information."),
]


def sitemap_xml(urls):
    root = Element("urlset", xmlns="http://www.sitemaps.org/schemas/sitemap/0.9")
    for url in urls:
        SubElement(SubElement(root, "url"), "loc").text = url
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + tostring(root, encoding="unicode") + "\n"


def artifacts():
    pages = [(path, title, description) for path, title, description in PAGES]
    pages.extend((f"topics/{slug}/", title, summary) for slug, title, _, summary in TOPICS)
    urls = [BASE + path for path, _, _ in pages]
    sitemap = sitemap_xml(urls)
    robots = "User-agent: *\nAllow: /\n\nSitemap: https://openlens.cv/sitemap.xml\n"
    human = "OpenLens site map\n==================\n\n" + "\n".join(
        f"{title}\n  {BASE + path}\n  {description}" for path, title, description in pages
    ) + "\n"
    llms = """# OpenLens

> OpenLens is a free, ad-free, MIT-licensed workspace for notes, web research, sandboxed cloud tasks, and modular developer tools. It focuses on one flagship open-weight model at a time. The current grant target is the official Apache-2.0 Qwen/Qwen4-35B-A3B checkpoint; Qwen4 inference is not live. Conversations stay in the browser; the service does not provide persistent cross-chat memory.

## Product
- [Home](https://openlens.cv/): Product overview and entry points.
- [Chat](https://openlens.cv/chat/): Agentic developer workspace, web search, research, and streamed replies.
- [Live activity](https://openlens.cv/live/): Active session estimates, response-speed summaries, and GPU state.
- [Server status](https://openlens.cv/status/): Live health checks and recorded availability.

## Documentation
- [Architecture Hub](https://openlens.cv/architecture/): Product architecture, one flagship model, tool scheduling, and privacy.
- [Public Gradio showcase](https://huggingface.co/spaces/urINSANX/openlens): Feasibility estimates, architecture, and roadmap. It does not claim to serve Qwen4.
- [Hosted model usage and privacy](https://openlens.cv/third-party-models/): Third-party model routing and data handling.
- [Technical guides](https://openlens.cv/sitemap.txt): Human-readable index of all public guides.
- [XML sitemap](https://openlens.cv/sitemap.xml): Canonical public pages for search crawlers.
- [Source code](https://github.com/gsor56/openlens): OpenLens repository.

## Crawl policy
- Public HTML and documentation are available to crawlers.
- User conversations, owner-only VM endpoints, and private runtime data are not public site content.
"""
    humans = """/* TEAM */
Project: OpenLens
Description: Open-source AI workspace for chat, web research, and self-hosting.
Source: https://github.com/gsor56/openlens
Contact: https://github.com/gsor56/openlens/issues

/* SITE */
Standards: HTML5, CSS, JavaScript
Hosting: Static web client
Sitemap: https://openlens.cv/sitemap.xml
Human-readable sitemap: https://openlens.cv/sitemap.txt
LLM guidance: https://openlens.cv/llms.txt
"""
    return {
        "robots.txt": robots,
        "sitemap.xml": sitemap,
        "sitemap.txt": human,
        "llms.txt": llms,
        "humans.txt": humans,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Fail if generated crawler files are stale.")
    args = parser.parse_args()
    files = artifacts()
    for relative, content in files.items():
        path = ROOT / relative
        if args.check:
            if not path.is_file() or path.read_text(encoding="utf-8") != content:
                parser.exit(1, f"Needs regeneration: {relative}\n")
        else:
            path.write_text(content, encoding="utf-8", newline="\n")
    print(f"Checked {len(files)} discovery files." if args.check else f"Built {len(files)} discovery files.")
