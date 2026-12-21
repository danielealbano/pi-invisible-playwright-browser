# Decisions

The current live decisions in force. This file tracks what is decided and true NOW, not a
history: when a decision changes, its entry is updated or removed. Decisions first: reviewers
check findings against this file before acting.

## Stack

- Use the Python package `invisible-playwright` for the browser part. There is no Node/npm
  equivalent; Node can only be a Playwright client of its WebSocket server, which still needs
  Python to launch the browser.
- Do not use the official `invisible-playwright-mcp` server; use its source as reference for
  tool behaviour (interactions, snapshot, frames, validation).
- The license restriction (PolyForm Noncommercial) is accepted.
- Python 3.14 as installed locally (`~/.local/bin/python3.14`, 3.14.10) is required
  (`requires-python = ">=3.14"`); there is no 3.13 fallback, and Python 3.14 syntax features are
  allowed. No uv at runtime or setup: create `server/.venv` with `python -m venv` and install
  with pip.

## Repository

- Git repository at the project root, commits on `main`.
- The repo root is the pi package (published to npm with the `pi-package` keyword, also
  installable from a local path) and contains `server/` with the Python project and its
  `.venv`.
- Package metadata declares Apache-2.0, the GitHub repository, and the runtime `files`
  allowlist; the npm `postinstall` hook runs `scripts/bootstrap-server.mjs` to find Python
  3.14+, create `server/.venv`, install the server and fetch the engine.
- `PI_INVISIBLE_PLAYWRIGHT_BROWSER_SKIP_BOOTSTRAP=1` skips the bootstrap for manual/CI
  setups; `PI_INVISIBLE_PLAYWRIGHT_BROWSER_PYTHON` overrides the Python interpreter.
- `.gitignore` excludes `server/.venv/`, `.pi/` (including `.pi/memory`), `__pycache__/`,
  `*.pyc`.

## Server

- JSON-lines over a per-project Unix socket; single asyncio loop in the server using
  `invisible_playwright.async_api`, so all Playwright work is serialized on that loop.
- Socket at `<cwd>/<CONFIG_DIR_NAME>/pi-invisible-playwright-browser/browser.sock` (dir `0700`, socket
  `0600`), with an `$XDG_RUNTIME_DIR` hashed fallback when the path does not fit `sun_path`.
  Logs, `out/` and `screenshots/` live under the same `.pi/pi-invisible-playwright-browser/` directory.
- One browser per pi project; server exits after 1 hour with no request (closes browser,
  removes socket); the next request restarts everything. The extension retries/restarts while
  the server is exiting.
- `browser_shutdown_server` (wire method `shutdown`, no parameters) replies before triggering
  the same graceful server teardown; every tab, reservation, browser, Xvfb and watchdog stops
  and the next tool call starts a fresh server and browser.
- The browser must die with the server (signals plus a reaper because the package's POSIX
  lifetime guard guarantees nothing).
- Defaults: headless, no persistent profile, random seed (a fixed seed can be passed with
  `--seed`, logged for replay).
- Engine binary is pre-fetched once and shared by all instances (`invisible-playwright
  fetch`; machine-wide cache).

## Tabs and reservations

- `open_tab` auto-reserves and returns the reservation token; `reserve_tab` reserves an
  existing free tab by tab id; `unreserve_tab` frees without closing; `close_tab` requires
  the token; `list_tabs` requires no token.
- Every other operation on an existing tab requires the reservation token.
- Reservation expires 30 minutes after the last activity (sliding, refreshed by each use).
  Expiry leaves the tab open and unreserved, re-reservable by anyone; it does not close it.
- GC runs every hour and closes tabs with no action for 1 hour (30 minutes to re-acquire).
- A dead token returns an error naming the tab (for the last 1024 retired reservations); the
  agent is guided to `list_tabs` and re-reserve if still alive before opening a new tab.

## Tools

- Every pi tool name starts with `browser_`: `browser_list_tabs`, `browser_open_tab`,
  `browser_reserve_tab`, `browser_unreserve_tab`, `browser_close_tab`, `browser_resize_tab`,
  `browser_navigate`, `browser_get_markdown`, `browser_get_html`, `browser_eval_js`,
  `browser_screenshot_selector`, `browser_screenshot_full`, `browser_watch`, `browser_click`,
  `browser_click_at`, `browser_drag`, `browser_type`, `browser_select_option`,
  `browser_press_key`, `browser_upload_files`, `browser_snapshot`,
  `browser_shutdown_server`.
- Interactions (navigate, click, click_at, drag, type, select_option, press_key,
  upload_files) are in scope, mirroring the official MCP semantics; navigate is tied to a tab
  and requires the reservation.
- `browser_watch` is a viewport screenshot; `browser_snapshot` is added.
- Selectors are optional for markdown and HTML; screenshots are `browser_screenshot_selector`
  (selector required), `browser_screenshot_full` and `browser_watch` (no selector).
- `browser_get_html` returns `outerHTML`; no selector means
  `document.documentElement.outerHTML`.
- Iframes are in scope (`frame_selector_chain` parameter from the snapshot path).
- Shadow DOM: open roots work through Playwright selectors; closed root capture is offered as
  an opt-in per-tab init script (default off).

## Tab viewports

- Viewport sizing is per tab: `browser_open_tab` accepts an optional `tab_viewport_size`
  (applied to the new tab before any `tab_url` navigation), and `browser_resize_tab` resizes
  a reserved tab in place with `page.set_viewport_size`.
- `tab_viewport_size` is a strict `WxH` string: positive integers joined by a lowercase `x`
  with no spaces; malformed or zero sizes are rejected with `invalid_params` before touching
  the browser.
- Resizing affects only that tab's layout viewport (and viewport screenshots). Other tabs, the
  browser window and `screen.width/height` keep their profile values; the default tab viewport
  comes from the fingerprint profile's screen geometry.

## Output

- Text results over 10 KB or 500 lines (whichever first) go to a file under
  `<CONFIG_DIR_NAME>/pi-invisible-playwright-browser/out/`; the tool returns a preview and the absolute path.
- Screenshots are written to
  `<CONFIG_DIR_NAME>/pi-invisible-playwright-browser/screenshots/<url-slug>/<name-slug>-YYYYMMDDHHMMSS.NNNNNN.png`
  (UTC).
- `<url-slug>` is the current URL's protocol, host, port and path only (no query, no hash); no
  tab-id fallback folder.
- Every screenshot tool requires a `screenshot_name`; `<name-slug>` is that name lowercased,
  non-`[a-z0-9]` runs replaced by `-`, dash-trimmed, capped to 50 characters and dash-trimmed
  again, followed by a dash before the timestamp. Names with no `a-z0-9` character are
  rejected.
- HTML to markdown via an existing Python library (`markdownify`), script/style stripped.
- Agent is pushed to read with markdown first, HTML only when needed, selector screenshots
  before full-page.

## Testing

- Automated tests are hermetic: the browser egress/geo measurement is stubbed in tests, pages
  are local `data:` URLs and local files, and no network is used. Real-website verification is
  done manually with pi runs against real sites.
- The committed socket integration tests exercise all 22 tools through the Unix socket against
  the real browser, plus reservation expiry, garbage collection, shadow DOM, iframes, per-tab
  viewport sizing, explicit shutdown and the SIGKILL watchdog.

## Rules

- `python.md` and `typescript.md` are project-agnostic; project specifics live in
  `.claude/rules/project.md`.
- Code comments and docstrings follow `agent.md` (no comments in code); the Python docstring
  requirement was removed.
- No Vite/Vitest in this repository.
