import assert from "node:assert/strict";
import { test } from "node:test";
import {
  DEFAULT_REQUEST_TIMEOUT_MS,
  DEFAULT_SERVER_STARTUP_TIMEOUT_MS,
} from "./extension-defaults.ts";

test("extension budgets are larger than the server bounds they wait for", () => {
  assert.ok(DEFAULT_SERVER_STARTUP_TIMEOUT_MS > 180_000);
  assert.ok(DEFAULT_REQUEST_TIMEOUT_MS > 90_000);
  assert.ok(DEFAULT_SERVER_STARTUP_TIMEOUT_MS > DEFAULT_REQUEST_TIMEOUT_MS);
});
