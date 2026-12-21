import { createHash } from "node:crypto";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { BrowserControlError } from "./errors.ts";

export const MAX_UNIX_SOCKET_PATH_BYTES = 106;
const FALLBACK_DIRECTORY_PREFIX = "pi-invisible-playwright-browser";

export interface ProjectRuntimePaths {
  projectRoot: string;
  runtimeDir: string;
  socketPath: string;
  screenshotsDir: string;
  outDir: string;
  logFile: string;
}

export interface ProjectRuntimePathsInput {
  projectRoot: string;
  configDirName: string;
  xdgRuntimeDir: string | undefined;
  tempDirectory?: string | undefined;
}

export function computeProjectRuntimePaths(input: ProjectRuntimePathsInput): ProjectRuntimePaths {
  const projectRoot = resolve(input.projectRoot);
  const runtimeDir = join(projectRoot, input.configDirName, "pi-invisible-playwright-browser");
  const primarySocketPath = join(runtimeDir, "browser.sock");
  const socketPath =
    Buffer.byteLength(primarySocketPath, "utf8") <= MAX_UNIX_SOCKET_PATH_BYTES
      ? primarySocketPath
      : fallbackSocketPath(projectRoot, input.xdgRuntimeDir, input.tempDirectory);
  return {
    projectRoot,
    runtimeDir,
    socketPath,
    screenshotsDir: join(runtimeDir, "screenshots"),
    outDir: join(runtimeDir, "out"),
    logFile: join(runtimeDir, "server.log"),
  };
}

function fallbackSocketPath(
  projectRoot: string,
  xdgRuntimeDir: string | undefined,
  tempDirectory: string | undefined,
): string {
  const digest = createHash("sha256").update(projectRoot).digest("hex");
  const directoryName = `${FALLBACK_DIRECTORY_PREFIX}-${currentUserId()}`;
  const bases: string[] = [];
  if (xdgRuntimeDir !== undefined && xdgRuntimeDir !== "") {
    bases.push(xdgRuntimeDir);
  }
  bases.push(tempDirectory ?? tmpdir());
  for (const base of bases) {
    for (const hash of [digest.slice(0, 16), digest.slice(0, 8)]) {
      const candidate = join(base, directoryName, `${hash}.sock`);
      if (Buffer.byteLength(candidate, "utf8") <= MAX_UNIX_SOCKET_PATH_BYTES) {
        return candidate;
      }
    }
  }
  throw new BrowserControlError(
    `cannot build a Unix socket path within ${MAX_UNIX_SOCKET_PATH_BYTES} bytes for ${projectRoot}: ` +
      "the project path and the fallback directories are too long",
  );
}

function currentUserId(): string {
  const getuid = process.getuid;
  if (typeof getuid === "function") {
    return String(getuid());
  }
  return "user";
}
