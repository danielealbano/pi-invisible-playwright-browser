import assert from "node:assert/strict";
import { test } from "node:test";
import { resolveRepoLayout } from "./repo-paths.ts";

test("resolveRepoLayout derives the server python from the entry module path", () => {
  const layout = resolveRepoLayout("file:///home/user/pi-invisible-playwright-browser/index.ts");
  assert.equal(layout.repoRoot, "/home/user/pi-invisible-playwright-browser");
  assert.equal(
    layout.serverPythonPath,
    "/home/user/pi-invisible-playwright-browser/server/.venv/bin/python",
  );
});
