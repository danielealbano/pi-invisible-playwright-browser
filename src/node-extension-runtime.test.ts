import assert from "node:assert/strict";
import { mkdtemp, readFile, rm, stat } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import { createNodeExtensionRuntime } from "./node-extension-runtime.ts";

test("node extension runtime creates directories and writes new files exclusively", async () => {
  const directory = await mkdtemp(join(tmpdir(), "pibc-runtime-test-"));
  const runtime = createNodeExtensionRuntime();
  const nestedDirectory = join(directory, "out", "nested");
  const filePath = join(nestedDirectory, "result.txt");
  try {
    await runtime.fileSystem.ensureDirectory(nestedDirectory);
    assert.ok((await stat(nestedDirectory)).isDirectory());
    await runtime.fileSystem.writeNewTextFile(filePath, "first content");
    assert.equal(await readFile(filePath, "utf8"), "first content");
    let duplicateError: unknown;
    try {
      await runtime.fileSystem.writeNewTextFile(filePath, "second content");
    } catch (error) {
      duplicateError = error;
    }
    assert.ok(duplicateError !== undefined);
    assert.equal(runtime.fileSystem.isFileExistsError(duplicateError), true);
    assert.equal(runtime.fileSystem.isFileExistsError(new Error("other")), false);
    assert.equal(await readFile(filePath, "utf8"), "first content");
  } finally {
    await rm(directory, { recursive: true, force: true });
  }
});

test("node extension runtime provides a clock, request ids and file suffixes", () => {
  const runtime = createNodeExtensionRuntime();
  assert.ok(runtime.now() instanceof Date);
  const firstRequestId = runtime.newRequestId();
  const secondRequestId = runtime.newRequestId();
  assert.notEqual(firstRequestId, secondRequestId);
  assert.equal(runtime.newFileSuffix().length, 8);
});
