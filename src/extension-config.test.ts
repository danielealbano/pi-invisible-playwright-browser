import assert from "node:assert/strict";
import { test } from "node:test";
import { loadExtensionConfig } from "./extension-config.ts";

test("loadExtensionConfig derives repo paths and reads the runtime environment once", () => {
  const extensionConfig = loadExtensionConfig(
    "file:///home/user/pi-invisible-playwright-browser/index.ts",
    ".pi",
    {
      XDG_RUNTIME_DIR: "/run/user/1000",
      OTHER: "ignored",
    },
  );
  assert.equal(extensionConfig.repoRoot, "/home/user/pi-invisible-playwright-browser");
  assert.equal(
    extensionConfig.serverPythonPath,
    "/home/user/pi-invisible-playwright-browser/server/.venv/bin/python",
  );
  assert.equal(extensionConfig.configDirName, ".pi");
  assert.equal(extensionConfig.xdgRuntimeDir, "/run/user/1000");
  assert.ok(extensionConfig.serverStartupTimeoutMs > 0);
  assert.ok(extensionConfig.requestTimeoutMs > 0);
  assert.ok(extensionConfig.retryLimit >= 0);
});

test("loadExtensionConfig leaves xdgRuntimeDir undefined when unset", () => {
  const extensionConfig = loadExtensionConfig(
    "file:///home/user/pi-invisible-playwright-browser/index.ts",
    ".pi",
    {},
  );
  assert.equal(extensionConfig.xdgRuntimeDir, undefined);
});
