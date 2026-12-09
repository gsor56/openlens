# Bare bone style

The user's design reference is their own [FindFlower website](https://findflower.me/) and [source repository](https://github.com/gsor56/findflower). This replaces the earlier video references. Inspected with Playwright on 2026-12-08, with source cloned separately for comparison.

## Pages inspected

Home, how it works, docs, scanner, directory, pricing, API, about, privacy, terms, species record, and the chat route (which redirected to notifications). Checked the home at 390px and desktop sizes, opened the navigation drawer, and exercised the demonstration control. Some reference services reported unavailable or remained loading; those are observations of FindFlower, not behaviors to reproduce.

## Design contract

- Inter, regular body and medium headings. Body 16px; navigation 14px. Fluid headings around 34–48px, rather than oversized display slogans.
- Near-white `#FCFCFC`, ink `#171717`, secondary `#737373`, rules `#E5E5E5`; limited sage `#5F7A63`. Primary actions are black.
- Generous page spacing, left-aligned headings, short descriptive text, numbered explanatory rows, thin boundaries, small 4–6px radii.
- Plain document sections and readable reference tables. Utility labels can be smaller, but ordinary copy should not become 8–12px.
- Quiet hover/focus transitions; motion must respect reduced-motion preferences. Preserve accessible native controls.
- OpenLens keeps its own content, functional chat, queue, source links, usage consent, and interactive theme circle. Avoid importing FindFlower's botanical content, account flows, analytics claims, or service promises.

## Interface controls

- The hamburger and the footer **Topics** button open the same searchable catalog. Escape closes it and returns focus to the opener. Individual guide pages remain reachable directly.
- In chat, Settings has a brief motion accent; the Send and Stop icons are centered SVGs. The assistant dot beats during generation and responds to a click. Five quick taps trigger the eclipse Easter egg. Reduced-motion mode suppresses the animation without changing the controls.
- The informational pages use a shared footer layout and link to the public status page. The chat keeps connection issues visible without a permanent health or model badge.

## Verification

Use `scripts/capture_screenshots.py` and inspect the resulting desktop/mobile images after every material redesign. Those captures use deterministic API fixtures and must stay labeled as interface previews. A screenshot does not establish live inference or visual equivalence across all viewports.

Run `scripts/check_interactions.py` for the menu, footer, animation, Stop and status flows. The [status screenshot](screenshots/status-desktop.png) shows mocked health and history, not a live reading.

Reference source revision: d89bc757e54ad95b563f9fc3534db5007fbfb330.
