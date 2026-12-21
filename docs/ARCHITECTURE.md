# Architecture

## Repository layout

- Repo root — the pi package: `package.json` declaring the extension entry points, the
  TypeScript extension sources, and the Python server under `server/`.
- `server/` — Python 3.14 project with its own `.venv` (created with `python3.14 -m venv`; no
  uv).
  The extension launches `server/.venv/bin/python` with the server entry point; no engine or
  dependency is installed or downloaded at runtime. The `invisible-playwright` launch measures
  the host egress and may refresh its GeoIP database for the default automatic timezone and
  locale.
- Per-project runtime data under `<cwd>/<CONFIG_DIR_NAME>/pi-invisible-playwright-browser/`:
  - `browser.sock` — Unix socket (directory `0700`, socket `0600`).
  - `.startup.lock` — lock file serializing concurrent server startup for the project.
  - `screenshots/<slug>/` — screenshots.
  - `out/` — oversized text results.
  - server log file.

## Components

### pi extension (TypeScript)

- Auto-discovered as a pi package; published to npm with the `pi-package` keyword and
  installable with `pi install npm:pi-invisible-playwright-browser` or from a local path.
- npm `postinstall` runs `scripts/bootstrap-server.mjs`: it locates Python 3.14+, creates
  `server/.venv` when needed, installs the Python server in editable mode and runs
  `invisible-playwright fetch`. `PI_INVISIBLE_PLAYWRIGHT_BROWSER_SKIP_BOOTSTRAP=1` disables
  the hook for manual or CI setups; the TypeScript CI job sets it on `npm ci`.
- Uses `ctx.cwd` and `CONFIG_DIR_NAME` to compute the per-project socket path; never hardcodes
  `.pi`.
- Lazy server start on the first tool call: if the socket is not connectable (absent or
  stale), spawn the server and wait for readiness. A request that fails because the server
  is exiting is retried after restarting the server.
- Transport client: JSON-lines over the Unix socket with Node's built-in `net`.
- Applies the output cap (10 KB or 500 lines): payloads over the limit are written to `out/`
  and the tool returns a preview plus the absolute path. The harness does not truncate custom
  tool output itself.
- Registers `promptGuidelines` for the `browser_*` tools; its `session_shutdown` handler
  clears the cached per-project clients idempotently. The server itself is project-scoped and
  stays alive across pi sessions until the idle timeout or an explicit
  `browser_shutdown_server` call.

### Python server (`server/`)

- Single asyncio event loop using `invisible_playwright.async_api.InvisiblePlaywright`, one
  browser instance, one BrowserContext. Every browser operation runs on that loop, so
  Playwright work is serialized and thread-affinity is never an issue.
- One JSON-lines connection handler per client; requests execute sequentially against the
  browser.
- Owns tab bookkeeping (tab id ↔ Playwright Page), reservation tokens (expiry is evaluated
  lazily on access against the last-activity timestamp), and the hourly GC sweep that closes
  tabs with no action for 1 hour.
- Per-tab viewport sizes use `page.set_viewport_size`; `open_tab` applies an optional
  `viewport_size` before navigation and `resize_tab` resizes a reserved tab in place. This
  changes the layout viewport and viewport screenshots only, never the Xvfb/OS window or the
  profile's `screen.width/height`.
- Signal handling (SIGINT/SIGTERM/SIGHUP) closes the browser and removes the socket. A
  detached watchdog process holds a stdin pipe whose write end is owned by the server; when
  the server dies (closing that pipe) the watchdog terminates every process carrying the
  server's session token environment variable (`PI_BROWSER_CONTROL_SESSION_TOKEN`, inherited
  by the browser tree). This is needed because on POSIX `guard_for()` is a `NullGuard` and
  provides no OS-level guarantee.
- Idle timer: 1 hour without a request closes the browser, unlinks the socket and exits.
- Explicit shutdown: the `shutdown` request replies with an empty result before setting the
  server's stop event, so the client receives its confirmation; the server then runs the same
  graceful teardown (unlink socket, close listener, cancel clients, stop browser session,
  watchdog and Xvfb) and exits.
- A single request is bounded by a server-side deadline (90 s by default,
  `--request-timeout-seconds`) and every engine call has its own explicit timeout; the
  extension's budgets (240 s startup, 120 s request) are larger than the server's own bounds.

### Browser engine

- `invisible-playwright` launches a patched Firefox through the locally cached engine binary.
- `headless=True` runs the browser on a hidden virtual display (Xvfb on Linux); the browser is
  never started with `-headless`.
- No persistent profile; random seed per server start (or a fixed seed passed with `--seed`),
  logged for replay.
- The default page viewport comes from the profile's screen geometry; per-tab resizing is
  viewport emulation and leaves the hidden window, `outerWidth`/`outerHeight` and `screen`
  unchanged.

## Transport protocol

- Unix socket, JSON object per line, UTF-8.
- Request: `{"id": <string>, "method": <string>, "params": {...}}`.
- Response: `{"id": <string>, "ok": true, "payload": ...}` or
  `{"id": <string>, "ok": false, "error": {"code": <string>, "message": <string>}}`.
- Requests are deduplicated by `id` while the response is cached: the cache keeps at most
  the last 256 responses, skips responses larger than 256 KiB, and caps the total cached bytes
  at 4 MiB, evicting the least recently used entries first (a cache hit promotes an entry). A
  repeat of a cached id returns the cached response without executing again.
- Method names match the pi tool names (`list_tabs`, `open_tab`, ...); the extension adds the
  `browser_` prefix for the pi tool names.
- Every tab-scoped method requires the `reservation` token; the server resolves the token to
  the tab it owns and rejects unknown or retired tokens (expired, released or closed) with a
  typed error code (`invalid_reservation` / `reservation_expired`).

## Socket path

- Primary path: `<cwd>/<CONFIG_DIR_NAME>/pi-invisible-playwright-browser/browser.sock`.
- Linux limits `sun_path` to 108 bytes (empirical maximum here: 106 characters). When the
  primary path does not fit, the extension computes a user-specific fallback
  `<base>/pi-invisible-playwright-browser-<uid>/<sha256-of-project-root-prefix>.sock` (`<base>` is
  `$XDG_RUNTIME_DIR` when set, otherwise the temp directory; the hash is shortened to 8 hex
  characters when needed, and a clear error is raised if no path fits) and passes it to the
  server with `--socket`; `$XDG_RUNTIME_DIR` is tried first when set, then the temp directory.
  The server creates and validates the runtime and socket directories (real directory owned by
  the current user, tightened to `0700`) before it logs anything, and the extension only
  connects to a socket it owns with mode `0600`.

## Reservation state machine

- A tab holds at most one active reservation.
- `open_tab` creates the tab and reserves it; `reserve_tab` reserves a free existing tab;
  `unreserve_tab` frees the tab without closing it; `close_tab` closes it (token required).
- Each use of a token refreshes its last-activity time. 30 minutes without activity expires
  the reservation; the tab stays open and can be reserved again by anyone.
- The hourly GC sweep closes tabs whose last action (any operation on the tab) is 1 hour old or
  more.
- The idle-object server exit (1 hour without any request) closes the browser and therefore
  every tab.

## Output and files

- Text results over 10 KB or 500 lines are saved to
  `out/<UTC timestamp>-<tool name>-<unique suffix>.txt` and the response carries the path.
- Screenshots always go to `screenshots/<url-slug>/<name-slug>-<timestamp>.png` and tools
  return the path only.
- `<url-slug>` comes from the current URL's protocol, host, port and path, with no query or
  hash. `<name-slug>` is the required `screenshot_name` lowercased, with runs of non-`[a-z0-9]`
  replaced by `-`, dash-trimmed, capped at 50 characters and dash-trimmed again; a name with no
  `a-z0-9` character is rejected with `invalid_params`.
- Timestamps in filenames are UTC `YYYYMMDDHHMMSS.NNNNNN`, always preceded by a dash after the
  name slug.

## Shadow DOM and frames

- Playwright CSS locators pierce open shadow roots; XPath does not.
- Closed shadow roots are reached only through the opt-in init script wrapping
  `Element.prototype.attachShadow`, which stores each closed root on its host element as the
  non-enumerable `__piClosedShadowRoot` property for `browser_snapshot` and `browser_eval_js`.
- Frames are addressed by the `frame_selector_chain` tool parameter, carrying the `frame`
  path reported by `browser_snapshot`, outermost first.
