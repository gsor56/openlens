# OpenLens home audit

Status: audit and story planning only. No homepage code is changed in this pass.

The current homepage at `/` is the working experience. The new story should be built at `/story/` and reviewed there before any homepage promotion. Keep the current root page, its preloader, ocean atmosphere, composer handoff, routes, metadata, sitemap entry, and crawler fallback working until that review is approved.

## Current sections and what to keep

| Current section | Keep | Audit notes for the story version |
| --- | --- | --- |
| Hero: **“Ask anything.”** with composer and chips | Keep the headline, composer handoff, Search and page-reading controls, model selector, starter chips, ocean atmosphere, and truthful support line. | Make the first interaction the story’s opening action. The hero must still work with JavaScript disabled through a visible heading, explanatory copy, and a link to Chat. The ocean video remains decorative and must have its poster and text alternative. |
| **“One workspace. Many ways forward.”**: Chat & thinking, Web research, Live speed, A cloud computer | Keep all four product ideas, their links, their illustrative disclosure, and the statement that animated demos use example content and metrics. | Turn each item into a chapter with one pinned product surface and one clear action. Keep preview data visibly illustrative; never turn a sample speed or status into a live claim. |
| **“The real workspace”** screenshots | Keep the screenshot grid, zoom behavior, light/dark variants, descriptive alt text, and links into the working product. | Expand the grid to include the current Notes and Code workspace states after final captures are approved. Use real captures from the running app; do not use private reference captures as release assets. |
| **“Clarity at every step.”**: Read the web, One flagship at a time, Your history stays yours | Keep the three principles, their factual wording, source/research interaction, route selector disclosure, local-history statement, and no cross-chat memory statement. | Choreograph these as evidence chapters. Preserve the distinction between verified live observations, illustrative examples, and future targets. |
| **“A small client. A system you can inspect.”** | Keep the self-host explanation, architecture link, repository command, browser-first history statement, and bring-your-own-endpoint wording. | Make this the transition from product story to inspectable system. Keep the install command copyable and keep the architecture diagram understandable without animation. |
| System health | Keep the live dashboard link, current availability wording, live rolling-average label, decorative sparkline label, and no-uptime-guarantee FAQ fact. | Pin the health card only long enough to explain what is measured. If the data is unavailable, show the existing waiting/degraded state instead of inventing a number. |
| FAQ | Keep the four factual answers: browser history, own endpoint/model, no uptime guarantee, and separate terms for application/model/hosted dependencies. | Keep semantic `details` elements and make the story chapter link to the same FAQ anchor. Do not replace the answers with marketing claims. |
| Footer | Keep product/project grouping, privacy and accessibility links, license link, feedback link, source link, and the current route coverage. | Update the product navigation plan to include Chat, Notes, Code, Live, Self-host, FAQ, and GitHub. Keep relative URLs in the story route. |

## Current navigation and story navigation plan

The current header already contains Chat, a documentation destination, Live, Self-host, FAQ, and GitHub. The story plan replaces that documentation destination with two product entries and keeps the rest:

1. Chat → `chat/`
2. Notes → `chat/` with the Notes mode selected by the final app deep-link behavior
3. Code → `chat/` with the Code mode selected by the final app deep-link behavior
4. Live → `live/`
5. Self-host → `#self-host`
6. FAQ → `#faq`
7. GitHub → the existing repository URL

The final implementation must use relative paths for local routes so the same story works at the custom domain and the repository subpath. The story should not require a new backend route to render its copy.

## Truth and copy guardrails

- Keep the current factual claims: MIT licensed, free and ad-free, browser-local chat history, no persistent cross-chat memory, optional own endpoint, and no uptime guarantee.
- Keep the current distinction between the application license and the separate terms of models, hosted services, and dependencies.
- Keep the current distinction between illustrative previews and live measurements. Sample animations must say that their content or metrics are examples.
- Do not add testimonials, customer logos, benchmark numbers, uptime promises, model-performance promises, or unverified availability language.
- New story copy uses **Notes** and **Code** for the two workspace modes.

## SEO, fallback, and preservation checks

- Preserve the title, description, canonical URL, Open Graph fields, structured data, `robots.txt`, and `sitemap.xml` behavior.
- Keep the canonical for the homepage at `https://openlens.cv/`; the story route needs its own relative document metadata while the homepage remains unchanged until promotion is approved.
- Give every chapter a semantic heading and landmark. Keep the skip link, keyboard focus, visible controls, alt text, and a text-only fallback containing the complete story copy.
- Keep the existing homepage as the rollback path. Promotion should be one deliberate route/template switch after review, never an implicit replacement during story development.
- Apply reduced-motion behavior before adding scroll effects: no scrub, no parallax, and crossfades only. No WebGL or low-power devices use poster images and CSS transforms.

## Audit decision

The current information architecture is strong enough to preserve. The new work is a presentation layer at `/story/`: clearer chapter order, Notes and Code as first-class product chapters, evidence-led transitions, and explicit fallback states. It should not replace the working homepage until the desktop, tablet, and phone story checks pass.
