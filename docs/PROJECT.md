# pi-invisible-playwright-browser

A pi harness extension plus a per-project Python server that gives the agent one shared
anti-detect Firefox browser (`invisible-playwright`) driven over a Unix socket.

## Parts

- **pi extension** (TypeScript, repo root): exposes `browser_*` tools to the agent, locates the
  per-project socket, starts the Python server on demand, retries when the server is exiting,
  and enforces the tool output cap (oversized text goes to `out/`).
- **server** (`server/`, Python): a per-project asyncio server that owns one
  `InvisiblePlaywright` instance, the tabs, the reservations and the screenshot files.

## Installation and bootstrap

- Published to npm as `pi-invisible-playwright-browser` with the `pi-package` keyword;
  installable with `pi install npm:pi-invisible-playwright-browser` or from a local checkout.
- The npm `postinstall` hook runs `scripts/bootstrap-server.mjs`: it finds Python 3.14 or
  newer (`PI_INVISIBLE_PLAYWRIGHT_BROWSER_PYTHON` overrides the interpreter), creates
  `server/.venv` when missing, installs the server with `pip install -e server` and runs
  `invisible-playwright fetch` to ensure the engine is available.
- `PI_INVISIBLE_PLAYWRIGHT_BROWSER_SKIP_BOOTSTRAP=1` skips the bootstrap for manual or CI
  setups; the TypeScript CI job sets it on `npm ci`.

## Browser defaults

- `headless=True` (hidden Xvfb display; Firefox itself still runs headed), no persistent
  `profile_dir`, random seed (logged so a run can be replayed by passing it with `--seed`).
- Humanized pointer motion stays enabled (package default).
- The engine binary is pre-fetched once per machine (`invisible-playwright fetch`) into the
  shared machine cache (`~/.cache/invisible-playwright`, overridable with
  `INVISIBLE_PLAYWRIGHT_CACHE_DIR` / `INVISIBLE_PLAYWRIGHT_ENGINE_DIR`). The server never
  downloads the engine at start.

## Server lifecycle

- Different instances for different pi projects, one Unix socket and one browser per project:
  `<cwd>/<CONFIG_DIR_NAME>/pi-invisible-playwright-browser/browser.sock`.
- A server with no request for 1 hour closes the browser, removes the socket and exits. The
  next request restarts everything.
- The extension starts the server lazily on the first tool call; if a request fails because
  the server is exiting (connection refused/reset), it retries by restarting the server.
- Closing the server always closes the browser, including when the server is killed (signal
  handlers plus an independent watchdog, because the package's lifetime guard is a no-op on
  POSIX).
- `browser_shutdown_server` explicitly performs a graceful shutdown: it replies to the call,
  then closes every tab and the browser, stops the watchdog and Xvfb, removes the socket and
  exits. The next browser tool call starts a fresh server and browser, so all reservations and
  tabs are gone.

## Tabs and reservations

- `browser_open_tab` creates a tab and auto-reserves it, returning the tab id and the
  reservation token.
- Every operation on an existing tab carries the reservation token. This includes
  `browser_close_tab`. `browser_list_tabs`, `browser_open_tab` and `browser_reserve_tab` need
  no token.
- `browser_reserve_tab(tab_id)` reserves a free tab and returns a token; it fails if the tab
  is already actively reserved.
- A reservation expires 30 minutes after the last activity on that token (sliding: each use
  refreshes it). Expiry leaves the tab open and unreserved, so anyone may reserve it again.
- A dead token from the last 1024 retired reservations produces a clear error naming the tab
  id; the agent is told to call `browser_list_tabs` and re-reserve the tab if it still exists
  before opening a new one. Older evicted tokens get the generic unknown-token guidance.
- A GC sweep runs every hour and closes tabs that have had no action for 1 hour. The 30-minute
  reservation expiry therefore leaves a 30-minute window in which the tab is free and can be
  re-acquired before the GC may close it.

### Tab viewport size

- Each tab has its own viewport. By default it comes from the fingerprint profile's screen
  geometry; the hidden Xvfb/OS window and `screen.width/height` stay at the profile values.
- `browser_open_tab` accepts an optional `tab_viewport_size` (`WxH`, for example `1280x720`),
  applied to the new tab before its `tab_url` navigation.
- `browser_resize_tab` changes the viewport of one reserved tab only; other open tabs and tabs
  opened later keep their own/default size.
- `tab_viewport_size` is a strict `WxH` string: positive integers, lowercase `x`, no spaces;
  malformed or zero sizes fail with `invalid_params` before touching the browser.
- Layout and viewport screenshots (`browser_watch`, `browser_screenshot_full`) reflect the
  tab's viewport size.

## Tools

All pi tool names start with `browser_`. Tab operations take the reservation token.

| Tool | Parameters | Notes |
|---|---|---|
| `browser_list_tabs` | none | tab id, url, title, reserved flag |
| `browser_open_tab` | `tab_url?`, `closed_shadow_root_capture?`, `tab_viewport_size?` | always auto-reserves; returns tab id + reservation token; `tab_viewport_size` applied before navigation |
| `browser_reserve_tab` | `tab_id` | returns reservation token |
| `browser_unreserve_tab` | `tab_reservation` | frees the tab, does not close it |
| `browser_close_tab` | `tab_reservation` | closes the tab |
| `browser_resize_tab` | `tab_reservation`, `tab_viewport_size` | per-tab viewport resize (`WxH`); does not affect other tabs, the window or screen |
| `browser_navigate` | `tab_reservation`, `navigation_url`, `navigation_wait_until?` | default `domcontentloaded` |
| `browser_get_markdown` | `tab_reservation`, `element_selector?`, `frame_selector_chain?` | text reading; preferred over HTML |
| `browser_get_html` | `tab_reservation`, `element_selector?`, `frame_selector_chain?` | `outerHTML`; no selector = `document.documentElement.outerHTML` |
| `browser_eval_js` | `tab_reservation`, `script_expression`, `frame_selector_chain?` | |
| `browser_screenshot_selector` | `tab_reservation`, `element_selector`, `frame_selector_chain?`, `screenshot_name` | returns absolute path |
| `browser_screenshot_full` | `tab_reservation`, `screenshot_name` | full page; returns absolute path |
| `browser_watch` | `tab_reservation`, `screenshot_name` | viewport screenshot; returns absolute path |
| `browser_click` | `tab_reservation`, `element_selector`, `frame_selector_chain?` | |
| `browser_click_at` | `tab_reservation`, `x`, `y`, `pointer_hold_seconds?` | coordinates in viewport pixels |
| `browser_drag` | `tab_reservation`, `pointer_strokes` | mouse drag strokes |
| `browser_type` | `tab_reservation`, `element_selector`, `field_text`, `frame_selector_chain?` | |
| `browser_select_option` | `tab_reservation`, `element_selector`, `option_value`, `frame_selector_chain?` | option value attribute or visible label |
| `browser_press_key` | `tab_reservation`, `keyboard_key` | |
| `browser_upload_files` | `tab_reservation`, `element_selector`, `upload_file_paths`, `frame_selector_chain?` | |
| `browser_snapshot` | `tab_reservation`, `frame_selector_chain?` | compact interactive-element inventory with selectors, coordinates and frame paths |
| `browser_shutdown_server` | none | graceful server shutdown: closes all tabs/browser/Xvfb, stops watchdog, removes socket, exits; next tool call restarts |

### Selectors, frames and shadow DOM

- Selectors are optional for markdown and HTML (absent = whole document/body). Screenshots are
  available as element (`browser_screenshot_selector`, selector required), full page
  (`browser_screenshot_full`) and viewport (`browser_watch`).
- Iframes are in scope: selector-based tools and `browser_eval_js` accept an optional
  `frame_selector_chain` path as reported by `browser_snapshot`.
- Open shadow roots are pierced automatically by Playwright CSS selectors, so ordinary
  selectors work inside them. Closed shadow roots are not reachable by selectors; an opt-in
  per-tab init script (`closed_shadow_root_capture`, default off) wraps
  `Element.prototype.attachShadow` and stores each closed root on its host element as the
  non-enumerable `__piClosedShadowRoot` property, so `browser_snapshot` and `browser_eval_js`
  can reach it; selectors still cannot pierce closed roots, so snapshot omits their selector
  and gives coordinates.

### Agent guidance

`promptGuidelines` push the agent to: read text with `browser_get_markdown` first, use
`browser_get_html` only when structure is needed (or `browser_eval_js` to read classes),
prefer `browser_screenshot_selector` over `browser_screenshot_full`, use
`browser_snapshot` to pick selectors, check tab liveness with `browser_list_tabs` after a
long pause, use `browser_resize_tab` or `tab_viewport_size` for per-tab viewport sizes, and
use `browser_shutdown_server` only when finished or when a clean browser restart is needed.

## Output handling

- Tool text results larger than **10 KB or 500 lines** (whichever is hit first) are written to
  `<CONFIG_DIR_NAME>/pi-invisible-playwright-browser/out/`; the tool returns a short preview plus the absolute path.
- Screenshots are never returned as images. They are written to
  `<CONFIG_DIR_NAME>/pi-invisible-playwright-browser/screenshots/<url-slug>/<name-slug>-YYYYMMDDHHMMSS.NNNNNN.png`.
  `<url-slug>` is built from the current URL's protocol, host, port and path only (no query,
  no hash); `<name-slug>` is the `screenshot_name` parameter lowercased, with runs of
  non-`[a-z0-9]` replaced by `-`, trimmed of dashes, capped at 50 characters and trimmed of
  dashes again; the timestamp is UTC. The tool returns the absolute path. There is no tab-id
  fallback folder.

## Documentation

- `docs/ARCHITECTURE.md` — components, transport, lifecycle, directory layout.
- `docs/DECISIONS.md` — the decision log.
- `.claude/rules/project.md` — stack, directories, standard commands, commit scopes.
