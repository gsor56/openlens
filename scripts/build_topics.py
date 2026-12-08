"""Build the intentionally brief topic directory. No backend or tracking."""
from html import escape
import json
from pathlib import Path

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


def shell(title, content, nested=False):
    prefix = '../' if nested else ''
    return f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(title)} | OpenLens</title><meta name="description" content="{escape(title)}: an OpenLens guide topic.">
<link rel="icon" href="{prefix}favicon.svg"><link rel="stylesheet" href="{prefix}assets/css/style.css"><link rel="stylesheet" href="{prefix}assets/css/topics.css">
<script src="{prefix}assets/js/site.js" defer></script><script src="{prefix}assets/js/topics.js" defer></script></head>
<body><a class="skip" href="#main">Skip to content</a><header class="nav"><div class="brand-group"><button class="brand-orbit" id="motion-toggle" aria-label="Switch to dark theme" aria-pressed="false" title="Switch theme">&#9673;</button><a class="brand" href="{prefix}index.html">OpenLens</a></div><button class="nav-toggle" aria-label="Open menu" aria-expanded="false">&#9776;</button><nav aria-label="Main"><a href="{prefix}chat.html">Chat</a><a href="{prefix}topics.html" aria-current="{'false' if nested else 'page'}">Topics</a><a href="{prefix}architecture.html">Technical docs</a><a href="https://github.com/gsor56/openlens">GitHub &#8599;</a></nav></header>
<main class="wrap topics-main" id="main">{content}</main>
<footer class="footer wrap"><a class="brand" href="{prefix}index.html">OpenLens</a><div><a href="{prefix}topics.html">All topics</a><a href="{prefix}architecture.html#terms">Usage &amp; privacy</a><a href="https://github.com/gsor56/openlens">Source code</a></div></footer></body></html>'''


def build():
    groups = list(dict.fromkeys(t[2] for t in TOPICS))
    intro = '''<section class="topics-intro"><span class="eyebrow">GUIDE</span><h1>A place to look things up.</h1><p>Using OpenLens, checking answers, and running your own server.</p><p class="topic-note">25 topics. These are page outlines; the full guides are still to be written.</p></section>
<div class="topic-controls"><label for="topic-search">Find a topic</label><input id="topic-search" type="search" placeholder="Search topics" autocomplete="off"><span id="topic-count" role="status">25 topics</span></div>
<nav class="topic-groups" aria-label="Topic groups">''' + ''.join(f'<a href="#{g.lower().replace(" ", "-")}">{g}</a>' for g in groups) + '</nav>'
    sections = []
    for group in groups:
        rows = ''.join(f'<a class="topic-row" data-topic="{escape(title+" "+summary+" "+group)}" href="topics/{slug}.html"><span><h3>{title}</h3><p>{summary}</p></span><span class="topic-arrow" aria-hidden="true">&#8599;</span></a>' for slug, title, kind, summary in TOPICS if kind == group)
        sections.append(f'<section class="topic-section" id="{group.lower().replace(" ", "-")}"><h2>{group}</h2><div>{rows}</div></section>')
    (ROOT / 'topics.html').write_text(shell('Topics', intro + ''.join(sections) + '<p id="no-topics" hidden>No topics match. Try another word.</p>'), encoding='utf-8')
    folder = ROOT / 'topics'
    folder.mkdir(exist_ok=True)
    for i, (slug, title, group, summary) in enumerate(TOPICS):
        previous = TOPICS[(i - 1) % len(TOPICS)]
        following = TOPICS[(i + 1) % len(TOPICS)]
        content = f'''<div class="topic-breadcrumb"><a href="../topics.html">Topics</a> / {group}</div><section class="topic-outline"><span class="eyebrow">{group}</span><h1>{title}</h1><p class="topic-lead">{summary}</p><div class="outline-note"><span class="outline-dot" aria-hidden="true"></span><p>Guide outline. Details have not been written yet.</p></div><a class="text-link" href="../architecture.html">Read the current technical documentation &#8599;</a></section><nav class="topic-pagination" aria-label="Other topics"><a href="{previous[0]}.html"><small>Previous</small>{previous[1]}</a><a href="{following[0]}.html"><small>Next</small>{following[1]} &#8594;</a></nav>'''
        (folder / f'{slug}.html').write_text(shell(title, content, nested=True), encoding='utf-8')
    (ROOT / 'docs' / 'TOPICS.json').write_text(json.dumps([dict(zip(('slug','title','group','summary'), t)) for t in TOPICS], indent=2) + '\n', encoding='utf-8')
    print(f'Built topics index and {len(TOPICS)} topic pages.')


if __name__ == '__main__':
    build()
