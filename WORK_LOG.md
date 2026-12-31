

## Workspace editor foundation — 2026-12-18

The Code view now lives inside the existing workspace beside Pages. Monaco loads on first use with a basic-editing fallback. The Explorer supports empty folders, inline rename, duplicate, drag moves, upload/folder import, delete with Undo, and ZIP export. Projects use private browser storage with database fallback and exit recovery. Tabs, project preferences, and sidebar/preview widths restore. Added quick open and commands, worker search/replace with Windows line offsets, split and comparison views, reviewed edits, settings, and local Terminal/Output/Problems panels. Ask in chat prepares the existing composer for the user to send.

Validation: fresh installed Chrome passed interactive sandbox preview, search, rename with children, delete/Undo, upload, ZIP download, split, diff acceptance, reload, palette Escape, Pages switching, and a 390px layout with an explicit Explorer drawer and no document overflow. No editor page errors were observed. Muted text contrast measured 7.08:1 in dark mode and 5.78:1 in light mode; body text measured 15.73:1 and 17.47:1. Editor tests, static build, JS syntax, 25 guide checks, 31 routes/907 links, and whitespace checks passed. Existing live-backend health/presence errors in the attached localhost session are separate; live inference was not validated. Earlier attached-browser iframe input checks were inconsistent; the fresh Chrome run confirmed actual pointer interaction.

Remaining: Git, connected terminal backend/emulator, Python runtime, automatic AI edit generation, split-layout restore, and binary preview assets. The terminal is explicitly a local file shell. No packages were installed; Monaco 0.52.2 uses its MIT distribution. Backend runtime flags and endpoints were not changed. No push, deployment, paid service, or model download occurred. Local review server: http://127.0.0.1:4175/chat/. See editor/README.md and .qa/editor-final-results.json.

Build and local-server hardening: public root files are explicitly limited, private root text files are denied by the development server, and existing root HTML aliases remain in the build.

## Layer 3 app surfaces — 2026-12-18

Added the first Layer 3 product slices while preserving the Notes + Code architecture: a Notion-style workspace app group with Agents, Skills, and Connections icons; a local MCP registry with per-tool Allow/Ask/Deny permissions and mock discovery; versioned local SKILL.md creation, editing, import/export, and `/skill` invocation; custom agents bound to skills with Manual/database/scheduled trigger metadata and run history; and focused `/` mini-tool drawers for API, JSON, Regex, Diagram, and HTML sandbox work.

Playwright verified the MCP registration/discovery/permission flow, Skills creation and version increment, `/skill release` opening the saved skill, the app group navigation, and the API tester drawer. `npm run test:editor`, JavaScript checks, and `npm run build` pass. Server-backed MCP calls, scheduler/database triggers, and autonomous agent execution remain explicitly unconnected.
