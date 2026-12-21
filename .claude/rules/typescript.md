---
paths:
  - "**/*.ts"
  - "**/*.tsx"
  - "**/tsconfig.json"
  - "**/package.json"
---

# TypeScript Rules — ABSOLUTE RULES

These rules apply to ANY TypeScript project where this file is present. They are **VERY STRICT and ABSOLUTELY NON-NEGOTIABLE**!
Project-specific details (build tool, test runner invocation, lint setup, standard commands) live in the project-specific rule file (`project.md`).

## 1) Type Safety — ABSOLUTE RULES

- `strict` MUST be enabled in `tsconfig.json`, together with `noUncheckedIndexedAccess`, `noImplicitOverride` and `exactOptionalPropertyTypes`. You MUST NOT weaken a compiler option to make code compile.
- You MUST NEVER use `any`. Use `unknown` for untrusted input and narrow it with type guards; use generics for reusable code.
- You MUST NEVER suppress type errors: no `@ts-ignore`, no `@ts-nocheck`, no `@ts-expect-error`, no `as any`, no `as unknown as T` casts to force a type. Fix the type; a genuine upstream typing bug MUST be raised with the user.
- Type assertions (`as`) MUST be avoided; when unavoidable, they MUST follow a runtime check or narrowing that makes them provably safe.
- Every `switch` over a union MUST be exhaustive, with a `never` check in the default branch.
- You MUST model states as discriminated unions, never as a bag of optional fields (`isLoading`, `error`, `data`).
- Every API contract type MUST come from the project's contract source of truth (an OpenAPI-described typed client, where the project has one); you MUST NEVER hand-duplicate DTO shapes or call the API with a hand-written untyped fetch.
- You MUST NEVER use `!` (non-null assertion) to silence `undefined`; handle the nullability explicitly.
- Untrusted data (HTTP, files, storage, environment, messages) MUST be validated at the boundary and typed from the validated schema, never cast.

## 2) Idioms and Structure — ABSOLUTE RULES

- You MUST keep modules, functions and files small and cohesive. You MUST NEVER create "util" or "common" mega-modules.
- You MUST export only what consumers need; the public surface of a module MUST be minimal and intentional.
- You MUST prefer pure functions, immutable data and `const`; mutation MUST be local and obvious.
- Dependencies used as boundaries (network, storage, clock, randomness) MUST be injected via parameters or a factory — you MUST NEVER read them as module-level globals, and you MUST NEVER create singletons for them.
- You MUST NEVER rely on module evaluation order or side effects at import time.
- Prefer named exports; default exports are reserved for the module's single entry point where the tooling requires it.

### Names — ABSOLUTE, ZERO EXCEPTIONS
- EVERY name — module, file, type, interface, function, class, component, constant, variable, property, API field, environment variable, configuration key, MCP tool and tool parameter — MUST explain clearly what it is about on its own, without the surrounding file for context.
- You MUST NEVER use generic names: `data`, `info`, `value`, `item`, `result`, `config`, `settings`, `options`, `props` (as a generic bag), `utils`, `helpers`, `common`, `service`, `manager`, `state` alone. Single-letter names are allowed only for loop indexes and coordinates.
- A name MUST carry its domain and its unit where relevant: `agentWorkspaceDownloadTimeoutMs`, not `timeout`; `workItemAssigneeId`, not `owner`; `platformApiBaseUrl`, not `apiUrl`.
- Casing: `camelCase` for variables and functions, `PascalCase` for types, classes and components, `SCREAMING_SNAKE_CASE` for module-level constants that never change, `is`/`has`/`should` prefixes for booleans.
- Environment variables and configuration keys MUST be prefixed with their domain/component and be unambiguous across the whole system.
- Operation names for pi tools, MCP tools and APIs MUST be flat `<object>_<verb>`, and their parameters MUST be fully explicit as `<object>_<property>`, never relying on the enclosing operation for context.
- When a name could be interpreted in more than one way, STOP and ask the user with concrete examples instead of guessing.

## 3) Modules and Imports — ABSOLUTE RULES

- You MUST use the project's module system (ESM) and its configured path aliases, where the project defines them; deep `../../..` climbs across feature boundaries are forbidden.
- You MUST NEVER create circular imports; a cycle is a design defect — split the shared part into its own module.
- Side-effect imports MUST be limited to assets and styles; you MUST NEVER rely on a module executing on import.
- A feature MUST NOT reach into another feature's internals; import from its public entry point.

## 4) Errors and Failure Modes — ABSOLUTE RULES

- You MUST NEVER throw or reject with a string or a plain object; throw `Error` subclasses that carry structured context and a `cause`.
- You MUST handle every rejected promise and every thrown error: no empty `catch {}`, no `.catch(() => {})` swallowing a failure unless the failure is genuinely ignorable and evident from the code; comments are forbidden.
- Errors that callers must branch on MUST be represented explicitly (a typed error or a discriminated result); you MUST NOT parse error message text to decide behavior.
- You MUST NEVER use exceptions for control flow.
- Errors MUST include what failed and the identifiers needed to act on them; they MUST NEVER include secrets or personal data.

## 5) Async and Concurrency — ABSOLUTE RULES

- You MUST NEVER leave a floating promise; every async call is awaited or explicitly handled.
- You MUST use `Promise.all` / `Promise.allSettled` for independent operations that may run concurrently — never a serial `await` loop when concurrency is safe; and you MUST NOT run dependent operations concurrently.
- You MUST pass an `AbortSignal` through async call chains that can be cancelled, and MUST enforce timeouts on external calls.
- You MUST NEVER fire-and-forget work that can leak or that outlives its owner; it MUST be awaited or explicitly owned with a cleanup.
- Shared mutable state accessed concurrently MUST be protected or eliminated by design; you MUST design for parallel execution.

## 6) Configuration — ABSOLUTE RULES

- Configuration MUST be read once at startup into a strongly typed, validated object. `process.env` (or the runtime's equivalent) MUST NOT be read scattered through the codebase.
- Configuration MUST be validated at startup and the process MUST fail fast with a clear message when a required value is missing or invalid; you MUST NEVER hardcode secrets or environment-specific values.
- Public/browser-exposed configuration MUST be explicitly allowed, never a mirror of the whole environment.

## 7) Testing Rules — ABSOLUTE RULES

- The project's configured test framework is defined in `project.md`. Test files MUST live next to the code they test, named `<subject>.test.ts` (or `.spec.ts`); black-box tests MUST exercise the module's public API.
- Tests MUST be small, focused and non-redundant, covering the happy path, edge cases and failure modes.
- Tests MUST follow the Arrange-Act-Assert (Given-When-Then) structure with descriptive `describe`/`it` (or `test`) names that state the scenario and the expectation.
- You MUST use table-driven tests (the framework's parameterized-test facility) for a function with multiple input/output cases.
- Unit tests MUST be fast and MUST NOT perform network, disk or timer waits; dependencies are mocked at the interfaces the code owns (use the framework's mocking helpers) — you MUST NEVER mock what you do not own.
- Integration tests MUST exercise real protocol surfaces (in-process servers, real files, real schemas) and MUST NOT depend on pre-running external infrastructure.
- Tests MUST be deterministic, independent of execution order, clean up after themselves, and be safe to run in parallel.
- You MUST NEVER assert on implementation details; assert on observable behavior. Snapshot tests MUST NOT be the primary assertion.
- Test environment variables and how tests are invoked live ONLY in the project-specific rule file.

## 8) Quality Gates — ABSOLUTE RULES

### Definition of Done
A change MUST be considered DONE **ONLY AND ONLY** if ALL are true:

- ZERO type errors from the type checker.
- ZERO linter or formatting findings.
- All relevant automated tests are written AND passing.
- No TODOs, no commented-out dead code, no `any`, no suppressions, no "temporary hacks".
- Changes are small, readable and aligned with existing TypeScript patterns.

### Fix broken tests and linting — ABSOLUTE RULES
- You MUST fix ANY broken test or linting error, even if unrelated to your changes.
- You MUST NEVER leave the test suite, the type checker or the linting broken. There are ZERO exceptions.
- You MUST NEVER suppress, silence or skip a linting rule to make errors disappear; fix the root cause. The ONE exception is a genuine, unavoidable conflict with the project's documented design decisions, which MUST be explained to the user and explicitly approved before any suppression.

### Tool definitions
What build, typecheck, lint, test and format runs MEAN for TypeScript. HOW each is invoked — the exact commands, flags and scripts — is defined ONLY in the project-specific rule file; THIS file MUST NOT carry command invocations.
- Typecheck: the compiler validates the project in strict mode.
- Lint and format: the project's linter and formatter checks.
- Unit tests: the fast suite, no external infrastructure.
- Integration tests: tests over real protocol surfaces.
- Build: the production bundle (or library output) compiles.
