import assert from "node:assert/strict";
import { chmod, mkdir, mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import {
  BrowserControlError,
  ConnectionFailureError,
  ServerResponseError,
  ServerStartupError,
} from "./errors.ts";
import type { ExtensionRuntime } from "./extension-runtime.ts";
import { createNodeExtensionRuntime } from "./node-extension-runtime.ts";
import { ProjectBrowserClient } from "./server-client.ts";

const FAKE_SERVER_SCRIPT = `#!/usr/bin/env node
const net = require("node:net");
const fs = require("node:fs");
const path = require("node:path");
const args = process.argv.slice(2);
const socketPath = args[args.indexOf("--socket") + 1];
fs.mkdirSync(path.dirname(socketPath), { recursive: true });
try { fs.unlinkSync(socketPath); } catch {}
const idsPath = socketPath + ".ids";
let droppedOnce = false;
const server = net.createServer((socket) => {
  socket.on("error", () => {});
  let buffer = "";
  socket.on("data", (chunk) => {
    buffer += chunk.toString("utf8");
    const index = buffer.indexOf("\\n");
    if (index === -1) return;
    const request = JSON.parse(buffer.slice(0, index));
    fs.appendFileSync(idsPath, request.id + "\\n");
    if (request.method === "shutdown") {
      socket.write(JSON.stringify({ id: request.id, ok: true, payload: {} }) + "\\n");
      socket.end();
      setTimeout(() => server.close(() => process.exit(0)), 20);
      return;
    }
    if (request.method === "fail") {
      socket.write(JSON.stringify({ id: request.id, ok: false, error: { code: "unknown_tab", message: "gone" } }) + "\\n");
      return;
    }
    if (request.method === "drop_once" && !droppedOnce) {
      droppedOnce = true;
      socket.destroy();
      return;
    }
    socket.write(JSON.stringify({ id: request.id, ok: true, payload: { content: "from fake" } }) + "\\n");
  });
});
server.listen(socketPath, () => {
  try { fs.chmodSync(socketPath, 0o600); } catch {}
});
`;

async function writeExecutable(directory: string, name: string, contents: string): Promise<string> {
  const path = join(directory, name);
  await writeFile(path, contents, "utf8");
  await chmod(path, 0o755);
  return path;
}

interface ClientOverrides {
  serverStartupTimeoutMs?: number;
  requestTimeoutMs?: number;
  retryLimit?: number;
  runtime?: ExtensionRuntime;
}

function createClient(
  projectRoot: string,
  serverPythonPath: string,
  overrides: ClientOverrides = {},
): ProjectBrowserClient {
  return new ProjectBrowserClient({
    projectRoot,
    configDirName: ".pi",
    xdgRuntimeDir: undefined,
    repoRoot: projectRoot,
    serverPythonPath,
    serverStartupTimeoutMs: overrides.serverStartupTimeoutMs ?? 5000,
    requestTimeoutMs: overrides.requestTimeoutMs ?? 5000,
    retryLimit: overrides.retryLimit ?? 2,
    runtime: overrides.runtime ?? createNodeExtensionRuntime(),
  });
}

test("ProjectBrowserClient spawns the server on demand and retries the request", async () => {
  const projectRoot = await mkdtemp(join(tmpdir(), "pibc-project-"));
  const serverPythonPath = await writeExecutable(
    projectRoot,
    "fake-server.cjs",
    FAKE_SERVER_SCRIPT,
  );
  const client = createClient(projectRoot, serverPythonPath);
  try {
    const serverResult = await client.request("list_tabs", {});
    assert.deepEqual(serverResult, { content: "from fake" });
    await assert.rejects(client.request("fail", {}), (error: unknown) => {
      assert.ok(error instanceof ServerResponseError);
      assert.equal(error.code, "unknown_tab");
      return true;
    });
  } finally {
    await client.request("shutdown", {});
    await rm(projectRoot, { recursive: true, force: true });
  }
});

test("ProjectBrowserClient reuses an already running server", async () => {
  const projectRoot = await mkdtemp(join(tmpdir(), "pibc-project-"));
  const serverPythonPath = await writeExecutable(
    projectRoot,
    "fake-server.cjs",
    FAKE_SERVER_SCRIPT,
  );
  const runtime = createNodeExtensionRuntime();
  const firstClient = createClient(projectRoot, serverPythonPath, { runtime });
  const secondClient = createClient(projectRoot, serverPythonPath, { runtime });
  try {
    assert.deepEqual(await firstClient.request("list_tabs", {}), { content: "from fake" });
    assert.deepEqual(await secondClient.request("list_tabs", {}), { content: "from fake" });
  } finally {
    await firstClient.request("shutdown", {});
    await rm(projectRoot, { recursive: true, force: true });
  }
});

test("ProjectBrowserClient keeps the request id stable across a retried request", async () => {
  const projectRoot = await mkdtemp(join(tmpdir(), "pibc-project-"));
  const serverPythonPath = await writeExecutable(
    projectRoot,
    "fake-server.cjs",
    FAKE_SERVER_SCRIPT,
  );
  const client = createClient(projectRoot, serverPythonPath, { retryLimit: 3 });
  const socketPath = join(projectRoot, ".pi", "pi-invisible-playwright-browser", "browser.sock");
  try {
    assert.deepEqual(await client.request("list_tabs", {}), { content: "from fake" });
    assert.deepEqual(await client.request("drop_once", {}), { content: "from fake" });
    const requestIds = (await readFile(`${socketPath}.ids`, "utf8")).trim().split("\n");
    const dropAttempts = requestIds.slice(-2);
    assert.equal(dropAttempts[0], dropAttempts[1]);
  } finally {
    await client.request("shutdown", {});
    await rm(projectRoot, { recursive: true, force: true });
  }
});

test("ProjectBrowserClient replaces a stale socket file when starting the server", async () => {
  const projectRoot = await mkdtemp(join(tmpdir(), "pibc-project-"));
  const serverPythonPath = await writeExecutable(
    projectRoot,
    "fake-server.cjs",
    FAKE_SERVER_SCRIPT,
  );
  const socketDirectory = join(projectRoot, ".pi", "pi-invisible-playwright-browser");
  const socketPath = join(socketDirectory, "browser.sock");
  const client = createClient(projectRoot, serverPythonPath);
  try {
    await mkdir(socketDirectory, { recursive: true });
    await writeFile(socketPath, "stale socket file", "utf8");
    assert.deepEqual(await client.request("list_tabs", {}), { content: "from fake" });
  } finally {
    await client.request("shutdown", {});
    await rm(projectRoot, { recursive: true, force: true });
  }
});

test("ProjectBrowserClient reports a startup timeout", async () => {
  const projectRoot = await mkdtemp(join(tmpdir(), "pibc-project-"));
  const serverPythonPath = await writeExecutable(
    projectRoot,
    "slow-server.sh",
    "#!/bin/sh\nsleep 0.3\n",
  );
  const client = createClient(projectRoot, serverPythonPath, {
    serverStartupTimeoutMs: 100,
    retryLimit: 1,
  });
  try {
    await assert.rejects(client.request("list_tabs", {}), ServerStartupError);
  } finally {
    await rm(projectRoot, { recursive: true, force: true });
  }
});

test("ProjectBrowserClient reports a server that exits during startup", async () => {
  const projectRoot = await mkdtemp(join(tmpdir(), "pibc-project-"));
  const serverPythonPath = await writeExecutable(
    projectRoot,
    "exit-server.sh",
    "#!/bin/sh\nexit 3\n",
  );
  const client = createClient(projectRoot, serverPythonPath, {
    serverStartupTimeoutMs: 5000,
    retryLimit: 1,
  });
  try {
    await assert.rejects(client.request("list_tabs", {}), (error: unknown) => {
      assert.ok(error instanceof ServerStartupError);
      assert.ok(error.message.includes("exited during startup"));
      assert.ok(error.message.includes("exit code 3"));
      return true;
    });
  } finally {
    await rm(projectRoot, { recursive: true, force: true });
  }
});

test("ProjectBrowserClient reports a missing server interpreter", async () => {
  const projectRoot = await mkdtemp(join(tmpdir(), "pibc-project-"));
  const client = createClient(projectRoot, join(projectRoot, "missing-python"), {
    serverStartupTimeoutMs: 5000,
    retryLimit: 1,
  });
  try {
    await assert.rejects(client.request("list_tabs", {}), ServerStartupError);
  } finally {
    await rm(projectRoot, { recursive: true, force: true });
  }
});

test("ProjectBrowserClient includes the server log tail on a startup timeout", async () => {
  const projectRoot = await mkdtemp(join(tmpdir(), "pibc-project-"));
  const script = `#!/usr/bin/env node
const fs = require("node:fs");
const args = process.argv.slice(2);
const logFile = args[args.indexOf("--log-file") + 1];
fs.mkdirSync(require("node:path").dirname(logFile), { recursive: true });
fs.writeFileSync(logFile, "boom line");
setTimeout(() => process.exit(0), 1000);
`;
  const serverPythonPath = await writeExecutable(projectRoot, "logging-server.cjs", script);
  const client = createClient(projectRoot, serverPythonPath, {
    serverStartupTimeoutMs: 200,
    retryLimit: 1,
  });
  try {
    await assert.rejects(client.request("list_tabs", {}), (error: unknown) => {
      assert.ok(error instanceof ServerStartupError);
      assert.ok(error.message.includes("recent server log"));
      assert.ok(error.message.includes("boom line"));
      return true;
    });
  } finally {
    await rm(projectRoot, { recursive: true, force: true });
  }
});

async function waitForProcessGone(pid: number, timeoutMs: number): Promise<boolean> {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    try {
      process.kill(pid, 0);
    } catch {
      return true;
    }
    await new Promise<void>((resolveWait) => {
      setTimeout(resolveWait, 25);
    });
  }
  return false;
}

const PID_LOGGING_SERVER_SCRIPT = `#!/usr/bin/env node
const fs = require("node:fs");
const path = require("node:path");
const args = process.argv.slice(2);
const logFile = args[args.indexOf("--log-file") + 1];
fs.mkdirSync(path.dirname(logFile), { recursive: true });
fs.writeFileSync(logFile + ".pid", String(process.pid));
setTimeout(() => process.exit(0), 15000);
`;

test("ProjectBrowserClient terminates the server when startup times out", async () => {
  const projectRoot = await mkdtemp(join(tmpdir(), "pibc-project-"));
  const serverPythonPath = await writeExecutable(
    projectRoot,
    "slow-server.cjs",
    PID_LOGGING_SERVER_SCRIPT,
  );
  const client = createClient(projectRoot, serverPythonPath, {
    serverStartupTimeoutMs: 300,
    retryLimit: 1,
  });
  try {
    await assert.rejects(client.request("list_tabs", {}), ServerStartupError);
    const pid = Number(
      await readFile(
        join(projectRoot, ".pi", "pi-invisible-playwright-browser", "server.log.pid"),
        "utf8",
      ),
    );
    assert.ok(Number.isInteger(pid) && pid > 0);
    assert.equal(await waitForProcessGone(pid, 3000), true);
  } finally {
    await rm(projectRoot, { recursive: true, force: true });
  }
});

test("aborting a request does not terminate an in-progress startup for later requests", async () => {
  const projectRoot = await mkdtemp(join(tmpdir(), "pibc-project-"));
  const serverPythonPath = await writeExecutable(
    projectRoot,
    "slow-bind-server.cjs",
    SLOW_BIND_SERVER_SCRIPT,
  );
  const client = createClient(projectRoot, serverPythonPath, {
    serverStartupTimeoutMs: 5000,
    requestTimeoutMs: 5000,
    retryLimit: 2,
  });
  const controller = new AbortController();
  const abortedRequest = client.request("list_tabs", {}, controller.signal);
  setTimeout(() => controller.abort(), 50);
  try {
    await assert.rejects(abortedRequest, ConnectionFailureError);
    assert.deepEqual(await client.request("list_tabs", {}), { content: "from fake" });
  } finally {
    await client.request("shutdown", {});
    await rm(projectRoot, { recursive: true, force: true });
  }
});

const SLOW_BIND_SERVER_SCRIPT = `#!/usr/bin/env node
const net = require("node:net");
const fs = require("node:fs");
const path = require("node:path");
const args = process.argv.slice(2);
const socketPath = args[args.indexOf("--socket") + 1];
fs.mkdirSync(path.dirname(socketPath), { recursive: true });
try { fs.unlinkSync(socketPath); } catch {}
const server = net.createServer((socket) => {
  socket.on("error", () => {});
  let buffer = "";
  socket.on("data", (chunk) => {
    buffer += chunk.toString("utf8");
    const index = buffer.indexOf("\\n");
    if (index === -1) return;
    const request = JSON.parse(buffer.slice(0, index));
    if (request.method === "shutdown") {
      socket.write(JSON.stringify({ id: request.id, ok: true, payload: {} }) + "\\n");
      socket.end();
      setTimeout(() => server.close(() => process.exit(0)), 20);
      return;
    }
    socket.write(JSON.stringify({ id: request.id, ok: true, payload: { content: "from fake" } }) + "\\n");
  });
});
setTimeout(() => {
  server.listen(socketPath, () => {
    try { fs.chmodSync(socketPath, 0o600); } catch {}
  });
}, 250);
`;

test("aborting one concurrent request keeps the shared startup alive for the other", async () => {
  const projectRoot = await mkdtemp(join(tmpdir(), "pibc-project-"));
  const serverPythonPath = await writeExecutable(
    projectRoot,
    "slow-bind-server.cjs",
    SLOW_BIND_SERVER_SCRIPT,
  );
  const client = createClient(projectRoot, serverPythonPath, {
    serverStartupTimeoutMs: 5000,
    requestTimeoutMs: 5000,
    retryLimit: 2,
  });
  const controller = new AbortController();
  const abortedRequest = client.request("list_tabs", {}, controller.signal);
  const healthyRequest = client.request("list_tabs", {});
  setTimeout(() => controller.abort(), 50);
  try {
    await assert.rejects(abortedRequest, ConnectionFailureError);
    assert.deepEqual(await healthyRequest, { content: "from fake" });
  } finally {
    await client.request("shutdown", {});
    await rm(projectRoot, { recursive: true, force: true });
  }
});

test("ProjectBrowserClient surfaces server stderr when startup fails", async () => {
  const projectRoot = await mkdtemp(join(tmpdir(), "pibc-project-"));
  const script = `#!/usr/bin/env node
console.error("validation failed: bad socket directory");
process.exit(4);
`;
  const serverPythonPath = await writeExecutable(projectRoot, "stderr-server.cjs", script);
  const client = createClient(projectRoot, serverPythonPath, {
    serverStartupTimeoutMs: 5000,
    retryLimit: 1,
  });
  try {
    await assert.rejects(client.request("list_tabs", {}), (error: unknown) => {
      assert.ok(error instanceof ServerStartupError);
      assert.ok(error.message.includes("exit code 4"));
      assert.ok(error.message.includes("validation failed: bad socket directory"));
      return true;
    });
  } finally {
    await rm(projectRoot, { recursive: true, force: true });
  }
});

test("an already aborted request does not spawn the server or leak a rejection", async () => {
  const projectRoot = await mkdtemp(join(tmpdir(), "pibc-project-"));
  const counters = { sends: 0, spawns: 0 };
  let unhandled: unknown;
  const onUnhandled = (reason: unknown): void => {
    unhandled = reason;
  };
  process.on("unhandledRejection", onUnhandled);
  const runtime: ExtensionRuntime = {
    now: () => new Date(0),
    newRequestId: () => "request-id",
    newFileSuffix: () => "suffix",
    sendSocketRequest: async () => {
      counters.sends += 1;
      throw new ConnectionFailureError("server unreachable");
    },
    isSocketConnectable: async () => false,
    spawnServerProcess: async () => {
      counters.spawns += 1;
      throw new ServerStartupError("startup boom");
    },
    waitForServerSocket: async () => undefined,
    fileSystem: {
      ensureDirectory: async () => undefined,
      writeNewTextFile: async () => undefined,
      isFileExistsError: () => false,
    },
  };
  const client = createClient(projectRoot, "/missing/python", {
    runtime,
    retryLimit: 1,
  });
  const controller = new AbortController();
  controller.abort();
  try {
    await assert.rejects(
      client.request("list_tabs", {}, controller.signal),
      ConnectionFailureError,
    );
    await new Promise<void>((resolveDelay) => {
      setTimeout(resolveDelay, 25);
    });
    assert.equal(counters.spawns, 0);
    assert.equal(unhandled, undefined);
  } finally {
    process.off("unhandledRejection", onUnhandled);
    await rm(projectRoot, { recursive: true, force: true });
  }
});

test("ProjectBrowserClient does not restart the server after the final failed attempt", async () => {
  const projectRoot = await mkdtemp(join(tmpdir(), "pibc-project-"));
  const counters = { spawns: 0 };
  const runtime: ExtensionRuntime = {
    now: () => new Date(0),
    newRequestId: () => "request-id",
    newFileSuffix: () => "suffix",
    sendSocketRequest: async () => {
      throw new ConnectionFailureError("server unreachable");
    },
    isSocketConnectable: async () => false,
    spawnServerProcess: async () => {
      counters.spawns += 1;
      return {
        hasExited: () => false,
        describeExit: () => "running",
        stderrTail: () => "",
        releaseDiagnostics: () => undefined,
        terminate: () => undefined,
      };
    },
    waitForServerSocket: async () => undefined,
    fileSystem: {
      ensureDirectory: async () => undefined,
      writeNewTextFile: async () => undefined,
      isFileExistsError: () => false,
    },
  };
  const client = createClient(projectRoot, "/missing/python", {
    runtime,
    retryLimit: 0,
  });
  try {
    await assert.rejects(client.request("list_tabs", {}), (error: unknown) => {
      assert.ok(error instanceof BrowserControlError);
      assert.ok(error.message.includes("failed after 1 attempts"));
      return true;
    });
    assert.equal(counters.spawns, 0);
  } finally {
    await rm(projectRoot, { recursive: true, force: true });
  }
});
