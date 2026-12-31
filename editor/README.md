# Workspace editor

The editor lives in Chat → Workspace → Code, beside Pages. It uses the existing workspace overlay so the conversation remains available underneath.

## Run and build

From the application directory:

    npm run dev
    npm run test:editor
    npm run build

Open the local /chat/ route. Set OPENLENS_DEV_PORT to use another port. The build copies static frontend assets into dist/; it does not deploy. URLs are relative so the workspace also works under a path prefix. No packages need installation for these scripts.

## Files and persistence

Explorer supports files, empty folders, inline renaming, duplication, reversible deletion, drag moves, uploads, folder import, and project ZIP download. Folder import skips dependency directories, repository metadata, and environment configuration files. Text imports are limited to 2 MB per file; existing names are preserved.

Projects, tabs, preferences, and panel widths save to private browser storage, with a browser database fallback. A recovery snapshot protects edits on page exit. Clearing browser data removes local projects; download ZIP copies for safekeeping. Storage errors appear in the status bar.

Monaco Editor 0.52.2 (MIT) loads from its pinned distribution on first editor use. Basic text editing remains available if it cannot load. No dependencies were installed for this change. Existing site dependencies are unchanged.

## Layer 3 workspace apps

The workspace has a compact app group beside Notes: **Agents**, **Skills**, and **Connections**. Each app has a matching icon in the Code activity rail and opens the shared Settings surface with progressive disclosure.

- **Connections / MCP** stores local server registrations, exposes mock discovery for the UI flow, and gives every discovered tool an explicit `Allow`, `Ask`, or `Deny` permission. Credentials are not stored by this browser registry.
- **Skills** stores reusable workflows as versioned local `SKILL.md` records. Skills support YAML frontmatter, Markdown instructions, import/export, and `/skill <name>` from Chat or Notes.
- **Custom agents** bind one saved skill to Manual, database-property, or scheduled trigger metadata. Manual runs are recorded in local run history; database and scheduled adapters remain visibly unconnected until their services are available.
- Native mini-tools open from the Notes `/` menu and the Code command palette: API tester, JSON formatter, Regex lab, Diagram source canvas, and HTML sandbox preview.

These surfaces are local-first UI and service contracts. External MCP transport, a scheduler, and autonomous task execution still require the connected server/agent runtime.

## Preview and panels

HTML, linked CSS, and JavaScript preview together in a frame without access to the workspace origin. The preview blocks network connections. Markdown, SVG, JSON, and text have previews; other languages currently support source editing. TypeScript and module imports need compilation or bundling.

Use the panel button for the local file shell, preview Output, and Monaco Problems. The local shell supports help, ls, pwd, cat, touch, and clear. It does not execute operating system commands. A connected terminal backend and terminal emulator remain future work.

## Editor API

window.OpenLensEditor exposes:

- listFiles(): relative file paths
- readFile(path): content, or null
- writeFile(path, content): success boolean; creates or updates a file
- openFile(path): success boolean
- getSelection(): { path, text }, or null
- applyEdit(path, edits): success boolean; edits use UTF-16 { start, end, text } offsets and must not overlap
- proposeEdit(path, content): opens a comparison requiring Accept or Reject; stale suggestions cannot overwrite subsequent changes

Ask in chat places the selected code or current file in the existing composer for the user to send. It does not make an automatic AI request. The comparison hook is ready for a future agent integration.

## Current limits

Basic Git, a WebSocket terminal adapter, a terminal emulator, Python execution, and automatic AI diff generation are not connected. Split and comparison views are available; split state is not restored on reload. Imported binary assets and JavaScript module graphs need a later preview asset pipeline. External MCP transport, scheduled/database agent triggers, and a server-backed skill runner are not connected. There is no standalone editor route or new navbar link in this implementation.


## Implementation files

- assets/js/code-workspace.js: editor integration and file operations
- assets/js/code-project-store.js: project persistence and path validation
- assets/js/code-workspace-tools.js: panels, settings, split/diff, review, and responsive controls
- assets/js/code-search-worker.js: project search
- assets/css/code-workbench.css: workbench appearance and responsive layout
- assets/js/workspace.js: lazy editor entry point
- package.json and scripts/dev-static.mjs, build-static.mjs, test-editor.mjs: local development, build, and checks
