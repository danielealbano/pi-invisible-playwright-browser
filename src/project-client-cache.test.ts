import assert from "node:assert/strict";
import { test } from "node:test";
import { ProjectClientCache } from "./project-client-cache.ts";

test("ProjectClientCache creates one client per project root and reuses it", () => {
  const created: string[] = [];
  const cache = new ProjectClientCache<string>((projectRoot) => {
    created.push(projectRoot);
    return `client:${projectRoot}`;
  });
  assert.equal(cache.resolve("/project/a"), "client:/project/a");
  assert.equal(cache.resolve("/project/a"), "client:/project/a");
  assert.equal(cache.resolve("/project/b"), "client:/project/b");
  assert.deepEqual(created, ["/project/a", "/project/b"]);
});

test("ProjectClientCache clear is idempotent and recreates clients afterwards", () => {
  let createCount = 0;
  const cache = new ProjectClientCache<string>((projectRoot) => {
    createCount += 1;
    return `${projectRoot}#${createCount}`;
  });
  assert.equal(cache.resolve("/project/a"), "/project/a#1");
  cache.clear();
  cache.clear();
  assert.equal(cache.resolve("/project/a"), "/project/a#2");
});
