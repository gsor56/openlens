"""Render the Architecture Hub, guides, menu catalog, and legacy redirects."""
import argparse
from html import escape
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
TOPICS = [
    ('getting-started', 'Getting started', 'Using OpenLens', 'Your first conversation, settings, and the basics.'),
    ('writing-prompts', 'Writing prompts', 'Using OpenLens', 'Ask clear questions and give the model useful context.'),
    ('conversation-history', 'Conversation history', 'Using OpenLens', 'Local conversations, exports, and starting over.'),
    ('live-search', 'Live search', 'Using OpenLens', 'When to search the web and how to read the results.'),
    ('reading-sources', 'Reading sources', 'Using OpenLens', 'Check a citation against the original page.'),
    ('deep-reading', 'Deep reading', 'Using OpenLens', 'Optional page reading, its extra wait, and fallback behavior.'),
    ('writing-and-editing', 'Writing and editing', 'Workflows', 'Draft, revise, shorten, and compare versions of text.'),
    ('coding', 'Coding with OpenLens', 'Workflows', 'Ask for code, inspect it, and test it yourself.'),
    ('learning', 'Learning a subject', 'Workflows', 'Work through explanations, examples, and practice questions.'),
    ('research', 'Research workflow', 'Workflows', 'Turn a question into sources and a checkable answer.'),
    ('comparing-options', 'Comparing options', 'Workflows', 'State your criteria and examine the tradeoffs.'),
    ('model-and-identity', 'Model and identity', 'Models', 'The distinction between the OpenLens app and its underlying model.'),
    ('model-limitations', 'Model limitations', 'Models', 'Small-model errors, repetition, and unreliable answers.'),
    ('hallucinations', 'Recognizing hallucinations', 'Models', 'Spot unsupported details and verify important claims.'),
    ('model-licenses', 'Model licenses', 'Models', 'Separate terms for application code, weights, and dependencies.'),
    ('uncensored-models', 'Uncensored models', 'Models', 'Modified refusal behavior and responsible, lawful use.'),
    ('privacy-and-storage', 'Privacy and storage', 'Your data', 'What stays in the browser and what leaves it.'),
    ('export-and-delete', 'Export and delete', 'Your data', 'Keep a copy of conversations or remove local history.'),
    ('account-security', 'Endpoint key security', 'Your data', 'Browser-stored keys, shared computers, and endpoint trust.'),
    ('connect-a-backend', 'Connect a backend', 'Hosting', 'Choose an OpenLens or OpenAI-compatible endpoint.'),
    ('self-hosting', 'Self-hosting', 'Hosting', 'The frontend, API, model server, and tunnel.'),
    ('server-resources', 'Server resources', 'Hosting', 'CPU, memory, queue capacity, and practical limits.'),
    ('slow-responses', 'Slow responses', 'Troubleshooting', 'Separate queue wait, search, page reading, and generation.'),
    ('connection-errors', 'Connection errors', 'Troubleshooting', 'Health checks, changing tunnel URLs, and interrupted streams.'),
    ('accessibility', 'Accessibility', 'Using OpenLens', 'Keyboard controls, reduced motion, and readable layouts.'),
]


def shell(title, content, prefix, canonical_path, description):
    return f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(title)} | OpenLens</title><meta name="description" content="{escape(description)}">
<link rel="canonical" href="https://openlens.cv/{escape(canonical_path)}">
<script>(()=>{{try{{const t=localStorage.getItem('openlens.theme');document.documentElement.dataset.theme=t==='light'?'light':'dark'}}catch{{document.documentElement.dataset.theme='dark'}}}})()</script>
<link rel="icon" href="{prefix}favicon.svg"><link rel="stylesheet" href="{prefix}assets/css/style.css"><link rel="stylesheet" href="{prefix}assets/css/topics.css">
<script src="{prefix}assets/js/site.js" defer></script><script src="{prefix}assets/js/presence.js" defer></script></head>
<body data-page="docs"><a class="skip" href="#main">Skip to content</a><header class="nav"><div class="brand-group"><button class="brand-orbit" id="motion-toggle" aria-label="Switch to dark theme" aria-pressed="false" title="Switch theme">&#9673;</button><a class="brand" href="{prefix}">OpenLens</a></div><button class="nav-toggle" aria-label="Open menu" aria-expanded="false">&#9776;</button><nav aria-label="Main"><a href="{prefix}chat/">Chat</a><a href="{prefix}architecture/">Docs</a><a href="{prefix}live/">Live</a><a href="{prefix}status/">Status</a></nav></header>
<main class="wrap topics-main" id="main">{content}</main>
<footer class="footer wrap"><div class="footer-about"><a class="brand" href="{prefix}"><span class="footer-mark" aria-hidden="true">◉</span> OpenLens</a><p>A small AI workspace.<br>Ask, explore, and check the sources.</p></div><nav class="footer-column" aria-label="Product"><h2>Product</h2><a href="{prefix}chat/">Start a chat</a><button type="button" class="menu-link" data-open-menu>Topics</button><a href="{prefix}architecture/#setup">Self-hosting</a><a href="{prefix}architecture/#api">API</a></nav><nav class="footer-column" aria-label="Project"><h2>Project</h2><a href="{prefix}live/">Live activity</a><a href="{prefix}status/">Server status</a><a href="{prefix}architecture/#terms">Usage &amp; privacy</a><a href="{prefix}topics/accessibility/">Accessibility</a><a href="https://github.com/gsor56/openlens">Source on GitHub</a></nav></footer></body></html>
'''


def inline(text):
    return re.sub(r"`([^`]+)`", r"<code>\1</code>", escape(text))


def prose(body):
    output = []
    for chunk_index, chunk in enumerate(body.strip().split("```")):
        if chunk_index % 2:
            code = chunk.split("\n", 1)[1].rstrip()
            output.append(f'<pre tabindex="0"><code>{escape(code)}</code></pre>')
            continue
        for block in re.split(r"\n\s*\n", chunk.strip()):
            if not block:
                continue
            if block.startswith("| "):
                rows = [[inline(cell.strip()) for cell in line.strip("|").split("|")] for line in block.splitlines()]
                headings = ''.join(f'<th scope="col">{cell}</th>' for cell in rows[0])
                rows_html = ''.join('<tr>' + ''.join(f'<td>{cell}</td>' for cell in row) + '</tr>' for row in rows[1:])
                output.append(f'<div class="guide-table" tabindex="0" role="region" aria-label="Comparison table"><table><thead><tr>{headings}</tr></thead><tbody>{rows_html}</tbody></table></div>')
            else:
                output.append(f'<p>{inline(" ".join(block.splitlines()))}</p>')
    return '\n'.join(output)


BY_SLUG = {item[0]: item for item in TOPICS}


def read_guides():
    guides = {}
    for path in sorted((ROOT / "docs" / "guides").glob("*.txt")):
        for part in re.split(r"(?m)^@@ ", path.read_text(encoding="utf-8"))[1:]:
            slug, body = part.split('\n', 1)
            if slug in guides:
                raise ValueError(f"Duplicate guide: {slug}")
            sections = re.split(r"(?m)^## ", body.strip())
            related = sections.pop(0).strip().removeprefix("Related: ").split()
            if len(sections) < 5 or "```" not in body or "| " not in body or len(body.split()) < 450 or not all(item in BY_SLUG for item in related):
                raise ValueError(f"Incomplete guide: {slug}")
            guides[slug] = (related, [section.split('\n', 1) for section in sections])
    if guides.keys() != BY_SLUG.keys():
        raise ValueError(f"Guide coverage mismatch: {guides.keys() ^ BY_SLUG.keys()}")
    return guides


def topic(index, guide):
    slug, title, group, summary = TOPICS[index]
    previous, following = TOPICS[index - 1], TOPICS[(index + 1) % len(TOPICS)]
    related, sections = guide
    links = []
    body = []
    for heading, text in sections:
        anchor = re.sub(r"[^a-z0-9]+", "-", heading.lower()).strip("-")
        links.append(f'<li><a href="#{anchor}">{escape(heading)}</a></li>')
        body.append(f'<section id="{anchor}"><h2>{escape(heading)}</h2>\n{prose(text)}</section>')
    siblings = ' · '.join(f'<a href="../{link}/">{escape(BY_SLUG[link][1])}</a>' for link in related)
    return shell(title, f'''<nav class="topic-breadcrumb" aria-label="Breadcrumb"><a href="../../architecture/">Architecture Hub</a> / {escape(group)} / {escape(title)}</nav>
<header class="guide-header"><span class="eyebrow">FIELD GUIDE {index + 1:02d} / {len(TOPICS)}</span><h1>{escape(title)}</h1><p class="topic-lead">{escape(summary)}</p></header>
<div class="guide-layout"><nav class="guide-toc" aria-label="On this page"><strong>On this page</strong><ol>{''.join(links)}</ol></nav>
<article class="guide-content">{''.join(body)}<p class="guide-related"><strong>Related:</strong> {siblings}</p></article></div>
<nav class="topic-pagination" aria-label="Adjacent topics"><a href="../{previous[0]}/" rel="prev"><small>Previous</small>{escape(previous[1])}</a><a href="../{following[0]}/" rel="next"><small>Next</small>{escape(following[1])} &#8594;</a></nav>''', '../../', f'topics/{slug}/', summary)


def hub():
    groups = {}
    for slug, title, group, summary in TOPICS:
        groups.setdefault(group, []).append(f'<a class="guide-card" href="../topics/{slug}/"><strong>{escape(title)} <span aria-hidden="true">↗</span></strong><small>{escape(summary)}</small></a>')
    cards = '\n'.join(f'<section class="guide-group"><h3>{escape(group)}</h3><div>{"".join(items)}</div></section>' for group, items in groups.items())
    return shell('Architecture Hub', f'''<header class="guide-header"><span class="eyebrow">OPENLENS / SYSTEM DESIGN</span><h1>Architecture Hub</h1><p class="topic-lead">One static workspace. One router and queue. Local and hosted inference.</p></header>
<section class="hub-overview" id="topology"><h2>Follow a request</h2><ol class="topology-diagram" aria-label="OpenLens request topology"><li><strong>01 · GitHub Pages</strong><span>Chat, history in the browser, discovery config</span></li><li><strong>02 · OpenLens Router</strong><span>Cloudflare Tunnel HTTPS → FastAPI :8000 → one FIFO</span></li><li><strong>03 · Inference</strong><span>Cloud GPU 30B via WebSocket relay, or Fast CPU :8080</span></li></ol><p>The browser receives activity, thinking and answer deltas over WebSockets. SSE and event windows are fallback transports. The router owns web reading, tool permissions, presence, and model selection; GitHub Pages never sees the GPU credential.</p></section>
<section id="deployment-envelope"><h2>Topology and resource budget</h2><p>GitHub Pages serves the browser. A Cloudflare Tunnel reaches OpenLens Router’s FastAPI router on port 8000. The router owns the FIFO queue and calls Fast llama-server on port 8080 or a registered Cloud GPU worker. OpenLens Router has 4,096 MB RAM, 1.25 cores (125% CPU), 15,360 MB disk, and no GPU. The separate 30B worker is designed for two T4s and mounts its weights on Cloud GPU.</p></section>
<section class="hub-quick" aria-label="Architectural entry points">
 <article id="grounding"><h2>Grounding</h2><p>Direct chat avoids retrieval where it adds no value. Research can search, read extracted sections, follow public links, and synthesize with checkable excerpts.</p><a href="../topics/research/">Research loop ↗</a></article>
 <article id="resources"><h2>Resource budget</h2><p>The OpenLens Router and Fast model share 4,096 MB RAM, 125% CPU, and 15,360 MB disk. The separately mounted GPU GGUF is never installed on OpenLens Router.</p><a href="../topics/server-resources/">Resource budgets ↗</a></article>
 <article id="setup"><h2>Self-hosting</h2><p>Start with the CPU fallback, publish only discovery URLs, then configure the private dataset, worker secret, and Cloud GPU prewarm.</p><a href="../topics/self-hosting/">Operator setup ↗</a></article>
 <article id="api"><h2>API &amp; streaming</h2><p><code>/health</code> checks readiness. <code>/enqueue</code> issues a ticket, and <code>/ws/&#123;job_id&#125;</code> streams it. Presence has its own <code>/ws/presence</code> socket.</p><a href="../topics/connect-a-backend/">Endpoint contracts ↗</a></article>
 <article id="hosted-models"><h2>Third-party models</h2><p>The router can use a bounded set of hosted chat routes. Auto can switch a busy route under load only if you opt in.</p><a href="../third-party-models/">Model usage &amp; privacy ↗</a></article>
</section><section id="guides"><h2>All 25 technical guides</h2>{cards}</section>
<section id="terms" class="hub-terms"><h2>Usage &amp; privacy</h2><p>OpenLens is experimental and supplied as-is. Use it lawfully, respect intellectual property and privacy rights, and follow the selected model and hosting provider’s terms. Abliteration changes refusal behavior; it does not guarantee accuracy or suitability. Verify consequential claims and obtain qualified advice when needed.</p><p>Chats, connection settings and acknowledgement are stored in your browser. The selected endpoint receives prompts and limited context; search providers and public sites may receive queries or page requests. The 30B worker sees inference inputs when selected. Network operators and providers may retain their own records. OpenLens has no persistent cross-chat memory or server-side chat database. The MIT code license does not license third-party model weights or remove non-waivable rights.</p><a href="../topics/privacy-and-storage/">Data boundaries ↗</a> · <a href="../topics/model-licenses/">License inventory ↗</a></section>''', '../', 'architecture/', 'Technical overview of OpenLens AI chat, web research, CPU and hosted models, Cloud GPU routing, streaming, and privacy.')


def redirect(title, target):
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{escape(title)} has moved | OpenLens</title><link rel="canonical" href="{target}"><script>location.replace({json.dumps(target)}+location.search+location.hash);</script></head><body><p><a href="{target}">Continue to {escape(title)}</a></p></body></html>
'''


def artifacts():
    guides = read_guides()
    yield 'architecture/index.html', hub()
    yield 'architecture.html', redirect('Architecture Hub', './architecture/')
    for index, (slug, title, _, _) in enumerate(TOPICS):
        yield f'topics/{slug}/index.html', topic(index, guides[slug])
        yield f'topics/{slug}.html', redirect(title, f'./{slug}/')
    yield 'docs/TOPICS.json', json.dumps([dict(zip(('slug', 'title', 'group', 'summary'), item)) for item in TOPICS], indent=2) + '\n'


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='Fail if tracked HTML/catalog is not regenerated.')
    args = parser.parse_args()
    for relative, output in artifacts():
        path = ROOT / relative
        if args.check:
            if not path.is_file() or path.read_text(encoding='utf-8') != output:
                parser.exit(1, f'Needs regeneration: {relative}\n')
        else:
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_text(output, encoding='utf-8')
    print(f'Checked {len(TOPICS)} guides.' if args.check else f'Built the hub and {len(TOPICS)} guides.')
