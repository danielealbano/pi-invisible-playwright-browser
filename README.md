# pi-invisible-playwright-browser

pi-invisible-playwright-browser is an extension for the pi harness, paired with a per-project Python server, that gives the agent one shared anti-detect Firefox browser driven through `invisible-playwright`.

## What it does

The extension exposes 22 `browser_*` tools to manage tabs, navigate, read pages as Markdown or HTML, evaluate JavaScript, take screenshots and snapshots, upload files and interact with elements by selector or by viewport coordinates, including inside iframes and open or closed shadow DOM.
Every pi project gets its own browser, with a server that starts lazily on the first tool call, exits on request or after an hour without requests, and is started again by the next call.
Multiple tabs are handled through reservation tokens with a 30-minute sliding expiry and an hourly garbage collection of the idle tabs, and each tab can get its own viewport size without affecting the browser window or the other tabs.
Screenshots are saved as PNG files and returned as absolute paths, while oversized text results are saved to files and returned as a short preview.

## Setup

Installing the package runs the server bootstrap script through npm's `postinstall` hook: it finds a Python 3.14 or newer interpreter, creates the virtual environment under `server/.venv`, installs the server with its requirements and fetches the engine binary.
The bootstrap needs Python 3.14 or newer, while the TypeScript tooling and pi itself need Node 22 or newer.

```sh
npm install
pi install /path/to/pi-invisible-playwright-browser
```

From the npm registry:

```sh
pi install npm:pi-invisible-playwright-browser
```

The engine binary is fetched only once per machine into `~/.cache/invisible-playwright`, and the fetch has to be done up front since the server never downloads it by itself when it starts.
Set `PI_INVISIBLE_PLAYWRIGHT_BROWSER_PYTHON` to select a specific Python interpreter, or `PI_INVISIBLE_PLAYWRIGHT_BROWSER_SKIP_BOOTSTRAP=1` to skip the hook and set up the server manually with the commands below.

```sh
python3 -m venv server/.venv
server/.venv/bin/pip install -e "server[dev]"
server/.venv/bin/invisible-playwright fetch
```

## Tools

The 22 tools are listed in [TOOLS.md](TOOLS.md) with their parameters, together with the notes on closed shadow roots, frames and per-tab viewport sizing, and their names all start with `browser_`.

## Telling the agent how to use it

Having the tools available is not enough to get the agent to use the browser the way you want, since agents that are not trained for this purpose will not look at screenshots or validate the UI/UX on their own, and when they do it happens rarely.
The suggestion is to write what you expect in the rules of the project, for example in `AGENTS.md`, or in a dedicated skill, describing when the browser has to be opened and what has to be checked before a change counts as done.
The rules below are a starting point to adapt to the project, and they also tell the agent to read the PNG that the screenshot tools save, since the tools only return its path.

```markdown
## Browser

- After every change to the UI, open the page with `browser_open_tab`, take a screenshot with `browser_watch` and read the saved PNG before reporting the work as done.
- Validate the UI/UX on what the screenshot shows, and go through the changed flow with `browser_snapshot` and `browser_click` to check that it works.
- Never state that something looks or works right without having seen it in the browser.
```

## How it works

### Architecture

The extension lives at the root of the repository and is loaded by pi as a local package, while the server lives under `server/` and owns one `InvisiblePlaywright` instance per project.

```mermaid
flowchart LR
  Agent["pi agent"] --> Ext["TypeScript extension<br/>browser_* tools"]
  Ext --> Sock["Unix socket<br/>JSON lines"]
  Sock --> Srv["Python server<br/>single asyncio loop"]
  Srv --> IPW["invisible_playwright"]
  IPW --> FF["Patched Firefox<br/>hidden Xvfb display"]
  Srv --> Watchdog["Watchdog process"]
  Srv --> Files["screenshots/ and out/"]
```

The two sides speak newline-delimited JSON over the Unix socket at `<project>/<CONFIG_DIR_NAME>/pi-invisible-playwright-browser/browser.sock`, where `CONFIG_DIR_NAME` defaults to `.pi`, and the server handles the requests one at a time on a single asyncio loop.
The runtime data of a project lives under that same `pi-invisible-playwright-browser` directory, so next to `browser.sock` there are `.startup.lock`, `server.log` and the two folders `screenshots/` and `out/`.

Screenshots are written to `<runtime>/screenshots/<url-slug>/<name-slug>-YYYYMMDDHHMMSS.NNNNNN.png` with the timestamp in UTC, and the name slug comes from the required `screenshot_name`, which gets lowercased, has every run of characters outside `[a-z0-9]` turned into a dash, and is then trimmed, capped at 50 characters and trimmed again.
Text results above 10 KB or 500 lines are written to `<runtime>/out/`, and the tool returns a preview together with the path of the file.

### Lifecycle

On every tool call the extension checks whether the socket is reachable, and when it isn't the extension spawns the Python server and waits for the socket to be ready before it sends the request.

```mermaid
flowchart TD
  Call["Agent calls a browser_* tool"] --> Present{"Socket reachable?"}
  Present -- "no" --> Spawn["Extension spawns Python server"]
  Spawn --> Ready["Wait for socket readiness"]
  Ready --> Send
  Present -- "yes" --> Send["Send JSON line request"]
  Send --> Handle["Server serializes requests on one loop"]
  Handle --> Reply["JSON line response"]
  Reply --> Result["Tool result returned to agent"]
```

Reservations have a sliding expiry of 30 minutes, so a token stays valid for as long as it keeps being used, and a call that carries a stale token gets back a clear error.
A tab stays open until it gets closed with `browser_close_tab`, until the hourly GC closes it after an hour without actions, or until the browser exits.
The server itself exits after an hour without requests or on `browser_shutdown_server`, which gracefully stops the browser, the hidden Xvfb display, the watchdog and the socket, while in case the server dies it is the detached watchdog that reaps the browser process tree.

More detail lives under `docs/`, with [docs/PROJECT.md](docs/PROJECT.md) describing the project, [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) going through the architecture and [docs/DECISIONS.md](docs/DECISIONS.md) keeping track of the decisions taken so far.

## License

The code in this repository is licensed under the Apache License 2.0, and the full text of the license is available in [LICENSE.md](LICENSE.md).
