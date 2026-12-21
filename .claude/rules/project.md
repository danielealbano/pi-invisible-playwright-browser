# Project Rules — pi-invisible-playwright-browser

## Rule Map

- `agent.md` — behavior, safety, git discipline, communication.
- `development_pipeline.md` — worklist development pipeline.
- `python.md` — Python code (`server/`).
- `typescript.md` — TypeScript extension code.

## MANDATORY: Read These First

- `docs/PROJECT.md` — scope, tools, reservations, outputs.
- `docs/ARCHITECTURE.md` — components, transport, lifecycle, layout.
- `docs/DECISIONS.md` — the current live decisions.

## Stack

- Python 3.14 is required (`~/.local/bin/python3.14`; `server/pyproject.toml` declares
  `requires-python = ">=3.14"`; no 3.13 fallback, 3.14 syntax is allowed). Standard venv at
  `server/.venv` (no uv). Dependencies are declared in `server/pyproject.toml` (the
  authoritative list) and installed with pip: runtime `invisible-playwright`, `invisible-core`,
  `markdownify`, `beautifulsoup4`, `psutil`; dev `pytest`, `mypy`, `ruff`, `types-psutil`.
- TypeScript extension at the repository root (pi package installed from the local path).
  `@earendil-works/pi-coding-agent` is supplied by the host (peer dependency). Dev tooling:
  `typescript` (`tsc --noEmit`) and `@biomejs/biome` (lint + format); tests run with Node's
  built-in `node --test` on Node 24 native TypeScript type stripping. No Vite, Vitest, ESLint
  or Prettier.
- Engine binary pre-fetched once per machine: `server/.venv/bin/invisible-playwright fetch`
  (shared cache `~/.cache/invisible-playwright`).
- npm `postinstall` (`scripts/bootstrap-server.mjs`) bootstraps `server/.venv`, installs the
  server and fetches the engine; `PI_INVISIBLE_PLAYWRIGHT_BROWSER_SKIP_BOOTSTRAP=1` skips it
  (used by the TypeScript CI job) and `PI_INVISIBLE_PLAYWRIGHT_BROWSER_PYTHON` overrides the
  Python interpreter.

## Directories

- `server/` — Python server package and its `.venv` (gitignored).
- `scripts/bootstrap-server.mjs` — npm postinstall bootstrap for the Python server.
- `docs/` — canonical documentation.
- `<project>/<CONFIG_DIR_NAME>/pi-invisible-playwright-browser/` — per-project runtime data (socket,
  `.startup.lock`, log, `screenshots/`, `out/`); `CONFIG_DIR_NAME` defaults to `.pi`.

## Config Files

- `server/pyproject.toml` — Python dependencies and tool configuration (`mypy` strict,
  `ruff`, `pytest`).
- Root `package.json` — pi package manifest and TypeScript dev dependencies.
- `tsconfig.json` — TypeScript strict config (`strict`, `noUncheckedIndexedAccess`,
  `noImplicitOverride`, `exactOptionalPropertyTypes`).
- `biome.json` — lint and format configuration.
- `.gitignore` — `server/.venv/`, `.pi/`, caches, `node_modules/`.

## Standard Commands

Python (repo root):

- Setup: `~/.local/bin/python3.14 -m venv server/.venv && server/.venv/bin/pip install -e "server[dev]"`
- Lint and format: `server/.venv/bin/ruff check server && server/.venv/bin/ruff format --check server`
- Typecheck: `server/.venv/bin/mypy --config-file server/pyproject.toml --strict server`
- Test: `server/.venv/bin/pytest server`

TypeScript (repo root):

- Setup: `npm install`
- Lint and format: `npx biome check .`
- Typecheck: `npx tsc --noEmit`
- Test: `node --test`

## Commit Scopes

- `server` — Python server.
- `extension` — TypeScript pi extension.
- `rules` — `.claude/` rules and agents.
- `docs` — `docs/` documentation.
- `repo` — repository housekeeping and configuration.
