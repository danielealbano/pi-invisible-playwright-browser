import assert from "node:assert/strict";
import { test } from "node:test";
import { type BrowserControlExtensionHost, registerBrowserControlExtension } from "./extension.ts";
import type { ExtensionConfig } from "./extension-config.ts";
import type { ExtensionRuntime } from "./extension-runtime.ts";
import { BROWSER_CONTROL_TOOL_NAMES } from "./tools.ts";

function createFakeRuntime(): ExtensionRuntime {
  return {
    now: () => new Date(0),
    newRequestId: () => "request-id",
    newFileSuffix: () => "suffix",
    sendSocketRequest: async () => ({ ok: true, payload: {} }),
    isSocketConnectable: async () => false,
    spawnServerProcess: async () => ({
      hasExited: () => false,
      describeExit: () => "running",
      stderrTail: () => "",
      releaseDiagnostics: () => undefined,
      terminate: () => undefined,
    }),
    waitForServerSocket: async () => undefined,
    fileSystem: {
      ensureDirectory: async () => undefined,
      writeNewTextFile: async () => undefined,
      isFileExistsError: () => false,
    },
  };
}

const EXTENSION_CONFIG: ExtensionConfig = {
  repoRoot: "/repo",
  serverPythonPath: "/repo/server/.venv/bin/python",
  configDirName: ".pi",
  xdgRuntimeDir: undefined,
  serverStartupTimeoutMs: 240_000,
  requestTimeoutMs: 120_000,
  retryLimit: 3,
};

test("registerBrowserControlExtension registers all tools and an idempotent shutdown handler", async () => {
  const registeredTools: { name: string; description: string }[] = [];
  const shutdownHandlers: (() => Promise<void>)[] = [];
  const host: BrowserControlExtensionHost = {
    registerTool(tool) {
      registeredTools.push({ name: tool.name, description: tool.description });
    },
    onSessionShutdown(handler) {
      shutdownHandlers.push(handler);
    },
  };
  registerBrowserControlExtension(host, EXTENSION_CONFIG, createFakeRuntime());
  assert.equal(registeredTools.length, BROWSER_CONTROL_TOOL_NAMES.length);
  assert.deepEqual(
    registeredTools.map((entry) => entry.name).sort(),
    [...BROWSER_CONTROL_TOOL_NAMES].sort(),
  );
  const getHtmlTool = registeredTools.find((entry) => entry.name === "browser_get_html");
  assert.ok(getHtmlTool !== undefined);
  assert.ok(getHtmlTool.description.includes(".pi/pi-invisible-playwright-browser/out/"));
  assert.equal(shutdownHandlers.length, 1);
  const shutdownHandler = shutdownHandlers[0];
  assert.ok(shutdownHandler !== undefined);
  await shutdownHandler();
  await shutdownHandler();
});
