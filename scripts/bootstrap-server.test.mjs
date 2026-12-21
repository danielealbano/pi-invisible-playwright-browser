import assert from "node:assert/strict";
import { test } from "node:test";
import {
  PYTHON_ENV,
  SKIP_BOOTSTRAP_ENV,
  ServerBootstrapError,
  bootstrapServer,
  findPythonInterpreter,
} from "./bootstrap-server.mjs";

function createRunner({ versions = {}, failures = [] } = {}) {
  const calls = [];
  const runCommand = (command, args, options) => {
    calls.push({ command, args, options });
    if (args.includes("-c") && args.some((argument) => argument.includes("sys.version_info"))) {
      const version = versions[command];
      if (version === undefined) {
        return { status: 127, error: new Error(`${command} not found`) };
      }
      return { status: 0, stdout: `${version}\n`, stderr: "" };
    }
    for (const failure of failures) {
      if (failure.command === command && failure.args.every((arg) => args.includes(arg))) {
        return { status: 1, stdout: "", stderr: failure.stderr ?? "" };
      }
    }
    return { status: 0, stdout: "", stderr: "" };
  };
  return { calls, runCommand };
}

test("findPythonInterpreter picks the first Python 3.14 or newer candidate", () => {
  const { calls, runCommand } = createRunner({ versions: { "python3.14": "3.14", python3: "3.12" } });
  const interpreter = findPythonInterpreter({ environment: {}, runCommand });
  assert.deepEqual(interpreter, { command: "python3.14", args: [], version: "3.14" });
  assert.equal(calls.length, 1);
});

test("findPythonInterpreter falls back to python3 when it is 3.14 or newer", () => {
  const { calls, runCommand } = createRunner({ versions: { python3: "3.15", python: "3.14" } });
  const interpreter = findPythonInterpreter({ environment: {}, runCommand });
  assert.deepEqual(interpreter, { command: "python3", args: [], version: "3.15" });
  assert.deepEqual(
    calls.map((call) => call.command),
    ["python3.14", "python3"],
  );
});

test("findPythonInterpreter rejects Python older than 3.14", () => {
  const { runCommand } = createRunner({ versions: { python3: "3.13", python: "3.12" } });
  assert.throws(
    () => findPythonInterpreter({ environment: {}, runCommand }),
    (error) => error instanceof ServerBootstrapError && error.message.includes("3.14"),
  );
});

test("findPythonInterpreter uses the configured interpreter override", () => {
  const { calls, runCommand } = createRunner({ versions: { "/opt/python3.14": "3.14" } });
  const interpreter = findPythonInterpreter({
    environment: { [PYTHON_ENV]: "/opt/python3.14" },
    runCommand,
  });
  assert.deepEqual(interpreter, { command: "/opt/python3.14", args: [], version: "3.14" });
  assert.deepEqual(
    calls.map((call) => call.command),
    ["/opt/python3.14"],
  );
});

test("findPythonInterpreter rejects an unsupported interpreter override with a clear error", () => {
  const { runCommand } = createRunner({ versions: { "/opt/python3.12": "3.12" } });
  assert.throws(
    () =>
      findPythonInterpreter({
        environment: { [PYTHON_ENV]: "/opt/python3.12" },
        runCommand,
      }),
    (error) =>
      error instanceof ServerBootstrapError &&
      error.message.includes(PYTHON_ENV) &&
      error.message.includes("/opt/python3.12"),
  );
});

test("bootstrapServer skips all work when the skip variable is set", () => {
  const { calls, runCommand } = createRunner();
  const messages = [];
  bootstrapServer({
    packageRoot: "/pkg",
    environment: { [SKIP_BOOTSTRAP_ENV]: "1" },
    runCommand,
    pathExists: () => false,
    log: (message) => messages.push(message),
  });
  assert.deepEqual(calls, []);
  assert.equal(messages.length, 1);
  assert.ok(messages[0].includes(SKIP_BOOTSTRAP_ENV));
});

test("bootstrapServer creates the venv, installs the server and fetches the engine", () => {
  const { calls, runCommand } = createRunner({ versions: { "python3.14": "3.14" } });
  const messages = [];
  bootstrapServer({
    packageRoot: "/pkg",
    environment: {},
    runCommand,
    pathExists: () => false,
    log: (message) => messages.push(message),
  });
  assert.deepEqual(
    calls.map((call) => ({ command: call.command, args: call.args })),
    [
      {
        command: "python3.14",
        args: [
          "-c",
          "import sys; print(f'{sys.version_info[0]}.{sys.version_info[1]}')",
        ],
      },
      {
        command: "python3.14",
        args: ["-m", "venv", "/pkg/server/.venv"],
      },
      {
        command: "/pkg/server/.venv/bin/python",
        args: [
          "-m",
          "pip",
          "install",
          "--disable-pip-version-check",
          "--no-input",
          "-e",
          "/pkg/server",
        ],
      },
      {
        command: "/pkg/server/.venv/bin/python",
        args: ["-m", "invisible_playwright", "fetch"],
      },
    ],
  );
  assert.equal(messages.length, 3);
});

test("bootstrapServer reuses an existing venv and still reinstalls and checks the engine", () => {
  const { calls, runCommand } = createRunner();
  bootstrapServer({
    packageRoot: "/pkg",
    environment: {},
    runCommand,
    pathExists: (path) => path === "/pkg/server/.venv/bin/python",
    log: () => undefined,
  });
  assert.deepEqual(
    calls.map((call) => ({ command: call.command, args: call.args })),
    [
      {
        command: "/pkg/server/.venv/bin/python",
        args: [
          "-m",
          "pip",
          "install",
          "--disable-pip-version-check",
          "--no-input",
          "-e",
          "/pkg/server",
        ],
      },
      {
        command: "/pkg/server/.venv/bin/python",
        args: ["-m", "invisible_playwright", "fetch"],
      },
    ],
  );
});

test("bootstrapServer fails with context when a bootstrap command fails", () => {
  const { calls, runCommand } = createRunner({
    versions: { "python3.14": "3.14" },
    failures: [{ command: "/pkg/server/.venv/bin/python", args: ["pip"], stderr: "network down" }],
  });
  assert.throws(
    () =>
      bootstrapServer({
        packageRoot: "/pkg",
        environment: {},
        runCommand,
        pathExists: () => false,
        log: () => undefined,
      }),
    (error) =>
      error instanceof ServerBootstrapError &&
      error.message.includes("installing server dependencies") &&
      error.message.includes("network down"),
  );
  assert.ok(
    calls.every((call) => !call.args.includes("invisible_playwright")),
    "engine fetch must not run after an install failure",
  );
});

test("bootstrapServer fails clearly when no supported Python exists", () => {
  const { runCommand } = createRunner({ versions: { python3: "3.12" } });
  assert.throws(
    () =>
      bootstrapServer({
        packageRoot: "/pkg",
        environment: {},
        runCommand,
        pathExists: () => false,
        log: () => undefined,
      }),
    (error) =>
      error instanceof ServerBootstrapError && error.message.includes("Python 3.14 or newer"),
  );
});
