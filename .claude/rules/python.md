---
paths:
  - "**/*.py"
  - "**/pyproject.toml"
---

# Python Rules — ABSOLUTE RULES

These rules apply to ALL Python code in this project. They are **VERY STRICT and ABSOLUTELY NON-NEGOTIABLE**!
Project-specific details — Python version, packaging tool, package layout, dependencies, data locations and
standard commands — live in the project-specific rule file (`project.md`). Domain and architecture documents,
and the canonical docs, are listed in `project.md`.

## 1) Language & Environment — ABSOLUTE RULES

- The Python version MUST be the one pinned in `project.md`, managed through the project's declared packaging
  tool. Dependencies are managed EXCLUSIVELY through the project's dependency manifest and tooling — no ad-hoc
  `pip install`, no system-wide installs.
- Dependencies MUST use up-to-date versions unless an in-use package requires an older release;
  check the latest version BEFORE adding anything.
- Code runs through the project environment configured in `project.md`. Any native library or platform
  requirement MUST be documented in `project.md` and in usage strings, never assumed.

## 2) Type Safety — ABSOLUTE RULES

- The project's configured static type checker in strict mode with ZERO errors is a quality gate.
  ALL functions MUST have complete parameter and return annotations.
- You MUST avoid `Any`. Untyped boundary data (JSON, DB rows, API payloads) MUST be narrowed to
  typed structures immediately at the boundary.
- You MUST NEVER use `# type: ignore` (or cast tricks that merely silence the checker) — fix the
  root cause. The ONLY exception is a genuine, unavoidable conflict with a documented design
  decision, which requires EXPLICIT user approval first.
- Structured data MUST use `@dataclass` (or `TypedDict`/`NamedTuple` where more natural) — never
  bare dicts passed around between modules. Types shared across modules live in a focused shared module.
- Use `Literal`/`Enum` for closed sets.

## 3) Structure & Testability — ABSOLUTE RULES

- Repository entrypoints MUST be THIN: argument parsing, env/config loading, and wiring ONLY.
  ALL business logic lives in focused, importable functions in dedicated modules.
- **Business logic MUST be separated from concurrency orchestration** (asyncio event loops,
  `multiprocessing` pools/queues). Orchestration layers only move data between queues and call
  pure importable functions — otherwise the logic is untestable. This is ABSOLUTE.
- Network I/O uses **asyncio + an async HTTP client**; CPU-bound parallelism uses **multiprocessing
  with queues** (worker functions MUST be importable top-level functions). Do NOT wrap a dependency's
  own parallelism in an extra process pool.
- Functions MUST be small and focused; prefer pure functions. One concern per module.
- Use `pathlib.Path` for filesystem paths — never string concatenation.

## 4) Error Handling & External Calls — ABSOLUTE RULES

- Errors MUST be explicit and typed; NEVER swallow exceptions; propagate with context (what
  failed, which identifiers). No bare `except:`.
- EVERY external call (network, database, third-party service) MUST set an explicit timeout and
  handle failure explicitly, with bounded retries and exponential backoff where retrying is sound.
- Transient failures (timeout, 429, 5xx, malformed payload) MUST be distinguished from genuine
  negative results: genuine misses ARE cached/memoized; transient failures are NEVER cached and
  are retried on the next run.
- Rate limits MUST be honored via a shared limiter; concurrency MUST be bounded (semaphore /
  pool size / bounded queues).

## 5) Idempotency & Resumability — ABSOLUTE RULES

- EVERY long-running script MUST be idempotent, resumable, and interruptible: completed work is
  memoized in its persistent store, writes are committed in batches, buffers are flushed on
  cancellation (Ctrl-C), and a rerun of the same command resumes without repeating completed
  work or corrupting state.
- Progress MUST be reported with **tqdm** (counts + ETA) in every long-running script;
  supplementary flushed log lines MAY be added where useful.

## 6) SQLite — ABSOLUTE RULES

- WAL mode on every connection; schema creation idempotent (`CREATE TABLE IF NOT EXISTS`).
- Parameterized queries ONLY — values MUST NEVER be interpolated into SQL strings.
- Batch commits for bulk writes; no per-row commit loops.
- One database per concern; a script writes ONLY to its own database(s). Connections MUST be
  closed (context managers / `finally`).

## 7) Configuration & Secrets — ABSOLUTE RULES

- Configuration files are loaded at startup through the project's configured loader (see `project.md`);
  the REAL environment always wins over configuration files.
- Secrets (API tokens, credentials) come from the environment ONLY — NEVER hardcoded, NEVER
  committed, NEVER logged (not even at debug level).
- No hardcoded environment-specific values (URLs, paths outside the repo layout, caps) — they
  are constants with documented defaults, overridable via env/CLI where the docs say so.

## 8) Naming & Style — ABSOLUTE RULES

- PEP 8 via the project's configured linter/formatter: `snake_case` functions/variables,
  `PascalCase` classes, `UPPER_SNAKE_CASE` module constants. No single-letter names except
  trivial loop/lambda variables.
- Imports ordered: stdlib → third-party → local project modules. No wildcard imports.

## 9) Testing — ABSOLUTE RULES

- The project's configured test runner (see `project.md`) is the ONLY test runner. ALL pure logic in
  importable modules MUST be unit-tested.
- Tests follow arrange-act-assert, are independent (no execution-order dependency), clean up
  after themselves, and cover happy path, edge cases (empty/None/boundary/unicode), and failure
  modes.
- Unit tests MUST NOT hit the network or any external service — external boundaries are
  faked/stubbed. The business/orchestration separation (§3) exists precisely so this is possible.
- Tests MUST NOT require optional native dependencies unless marked and skipped when absent.

## 10) Quality Gates — ABSOLUTE RULES

A change is DONE only if ALL are true (run via the standard commands in `project.md`):

- Linting and formatting checks pass with ZERO errors/warnings.
- The static type checker passes with ZERO errors.
- The FULL test suite passes.
- No TODOs, no commented-out dead code, no placeholders, no stubs.
- **Exception**: during plan workflows, quality gates run ONLY at the end of the entire plan
  (see `development_pipeline.md`).

## 11) No Suppression — ABSOLUTE RULE

- You MUST NEVER disable, silence, or skip linter or type-checker diagnostics (`# noqa`,
  `# type: ignore`, config-level rule disabling) to make violations vanish. Fix the root cause.
- The ONLY exception is a genuine, unavoidable conflict with a documented design decision —
  which requires EXPLICIT user approval first.
