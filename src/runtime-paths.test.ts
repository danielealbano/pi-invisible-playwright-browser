import assert from "node:assert/strict";
import { join } from "node:path";
import { test } from "node:test";
import { BrowserControlError } from "./errors.ts";
import { computeProjectRuntimePaths, MAX_UNIX_SOCKET_PATH_BYTES } from "./runtime-paths.ts";

function currentUserId(): string {
  const getuid = process.getuid;
  return typeof getuid === "function" ? String(getuid()) : "user";
}

test("computeProjectRuntimePaths puts the socket under the project config dir", () => {
  const paths = computeProjectRuntimePaths({
    projectRoot: "/home/user/project",
    configDirName: ".pi",
    xdgRuntimeDir: "/run/user/1000",
  });
  assert.equal(paths.projectRoot, "/home/user/project");
  assert.equal(paths.runtimeDir, "/home/user/project/.pi/pi-invisible-playwright-browser");
  assert.equal(
    paths.socketPath,
    "/home/user/project/.pi/pi-invisible-playwright-browser/browser.sock",
  );
  assert.equal(
    paths.screenshotsDir,
    "/home/user/project/.pi/pi-invisible-playwright-browser/screenshots",
  );
  assert.equal(paths.outDir, "/home/user/project/.pi/pi-invisible-playwright-browser/out");
  assert.equal(paths.logFile, "/home/user/project/.pi/pi-invisible-playwright-browser/server.log");
  assert.ok(Buffer.byteLength(paths.socketPath, "utf8") <= MAX_UNIX_SOCKET_PATH_BYTES);
});

test("computeProjectRuntimePaths uses the configured directory name", () => {
  const paths = computeProjectRuntimePaths({
    projectRoot: "/home/user/project",
    configDirName: ".config-pi",
    xdgRuntimeDir: undefined,
  });
  assert.equal(paths.runtimeDir, "/home/user/project/.config-pi/pi-invisible-playwright-browser");
});

test("computeProjectRuntimePaths falls back to a user-specific XDG socket path for long paths", () => {
  const deepRoot = `/home/user/${"segment/".repeat(20)}project`;
  const paths = computeProjectRuntimePaths({
    projectRoot: deepRoot,
    configDirName: ".pi",
    xdgRuntimeDir: "/run/user/1000",
  });
  assert.ok(Buffer.byteLength(paths.socketPath, "utf8") <= MAX_UNIX_SOCKET_PATH_BYTES);
  const expectedPrefix = `/run/user/1000/pi-invisible-playwright-browser-${currentUserId()}/`;
  assert.ok(paths.socketPath.startsWith(expectedPrefix));
  assert.match(paths.socketPath, /\/[0-9a-f]{16}\.sock$/);
  assert.equal(paths.runtimeDir, join(deepRoot, ".pi", "pi-invisible-playwright-browser"));
  assert.equal(
    paths.screenshotsDir,
    join(deepRoot, ".pi", "pi-invisible-playwright-browser", "screenshots"),
  );
});

test("computeProjectRuntimePaths shortens the fallback hash when the base directory is long", () => {
  const deepRoot = `/home/user/${"segment/".repeat(20)}project`;
  const directoryName = `pi-invisible-playwright-browser-${currentUserId()}`;
  const targetBaseLength = MAX_UNIX_SOCKET_PATH_BYTES - directoryName.length - 15;
  const longBase = `/${"x".repeat(targetBaseLength - 1)}`;
  const paths = computeProjectRuntimePaths({
    projectRoot: deepRoot,
    configDirName: ".pi",
    xdgRuntimeDir: longBase,
  });
  assert.ok(Buffer.byteLength(paths.socketPath, "utf8") <= MAX_UNIX_SOCKET_PATH_BYTES);
  assert.equal(paths.socketPath, join(longBase, directoryName, `${pathsHash(paths.socketPath)}`));
  assert.match(paths.socketPath, /\/[0-9a-f]{8}\.sock$/);
});

function pathsHash(socketPath: string): string {
  const fileName = socketPath.slice(socketPath.lastIndexOf("/") + 1);
  return fileName;
}

test("computeProjectRuntimePaths fallback is deterministic per project and distinct across projects", () => {
  const deepRoot = `/home/user/${"segment/".repeat(20)}project`;
  const first = computeProjectRuntimePaths({
    projectRoot: deepRoot,
    configDirName: ".pi",
    xdgRuntimeDir: "/run/user/1000",
  });
  const second = computeProjectRuntimePaths({
    projectRoot: deepRoot,
    configDirName: ".pi",
    xdgRuntimeDir: "/run/user/1000",
  });
  const other = computeProjectRuntimePaths({
    projectRoot: `${deepRoot}-other`,
    configDirName: ".pi",
    xdgRuntimeDir: "/run/user/1000",
  });
  assert.equal(first.socketPath, second.socketPath);
  assert.notEqual(first.socketPath, other.socketPath);
});

test("computeProjectRuntimePaths falls back to the temp directory without XDG_RUNTIME_DIR", () => {
  const deepRoot = `/home/user/${"segment/".repeat(20)}project`;
  const paths = computeProjectRuntimePaths({
    projectRoot: deepRoot,
    configDirName: ".pi",
    xdgRuntimeDir: undefined,
  });
  assert.ok(Buffer.byteLength(paths.socketPath, "utf8") <= MAX_UNIX_SOCKET_PATH_BYTES);
  assert.ok(paths.socketPath.includes(`pi-invisible-playwright-browser-${currentUserId()}/`));
  assert.ok(paths.socketPath.endsWith(".sock"));
});

test("computeProjectRuntimePaths refuses when no fallback directory fits the socket limit", () => {
  const deepRoot = `/home/user/${"segment/".repeat(20)}project`;
  const longBase = `/${"y".repeat(MAX_UNIX_SOCKET_PATH_BYTES)}`;
  assert.throws(
    () =>
      computeProjectRuntimePaths({
        projectRoot: deepRoot,
        configDirName: ".pi",
        xdgRuntimeDir: longBase,
        tempDirectory: longBase,
      }),
    BrowserControlError,
  );
});
