import { spawn } from "node:child_process";
import { type FileHandle, open } from "node:fs/promises";
import { connect } from "node:net";
import { ServerStartupError } from "./errors.ts";
import type {
  ServerLifecycle,
  ServerProcessInput,
  SpawnedServerProcess,
  WaitForServerInput,
} from "./extension-runtime.ts";
import { socketPathIsTrusted } from "./socket-trust.ts";

const READY_POLL_INTERVAL_MS = 100;
const PROBE_TIMEOUT_MS = 500;
const LOG_TAIL_LINES = 40;
const LOG_TAIL_BYTES = 64 * 1024;
const STDERR_BUFFER_BYTES = 8 * 1024;

export function createNodeServerLifecycle(): ServerLifecycle {
  return {
    isSocketConnectable,
    spawnServerProcess,
    waitForServerSocket,
  };
}

async function isSocketConnectable(
  socketPath: string,
  timeoutMs: number = PROBE_TIMEOUT_MS,
): Promise<boolean> {
  if (!(await socketPathIsTrusted(socketPath))) {
    return false;
  }
  return new Promise<boolean>((resolveProbe) => {
    let settled = false;
    const settle = (reachable: boolean): void => {
      if (settled) {
        return;
      }
      settled = true;
      probe.destroy();
      resolveProbe(reachable);
    };
    const probe = connect({ path: socketPath });
    probe.setTimeout(timeoutMs, () => settle(false));
    probe.once("connect", () => settle(true));
    probe.once("error", () => settle(false));
    probe.once("close", () => settle(false));
  });
}

async function spawnServerProcess(input: ServerProcessInput): Promise<SpawnedServerProcess> {
  return new Promise<SpawnedServerProcess>((resolveSpawn, rejectSpawn) => {
    const child = spawn(
      input.serverPythonPath,
      [
        "-m",
        "pi_invisible_playwright_browser",
        "--socket",
        input.socketPath,
        "--runtime-dir",
        input.runtimeDir,
        "--log-file",
        input.logFile,
      ],
      { cwd: input.repoRoot, detached: true, stdio: ["ignore", "ignore", "pipe"] },
    );
    let hasExited = false;
    let exitCode: number | null = null;
    let exitSignal: NodeJS.Signals | null = null;
    let stderrBuffer = "";
    if (child.stderr !== null) {
      child.stderr.on("data", (chunk: Buffer) => {
        stderrBuffer += chunk.toString("utf8");
        if (Buffer.byteLength(stderrBuffer, "utf8") > STDERR_BUFFER_BYTES) {
          const bytes = Buffer.from(stderrBuffer, "utf8");
          stderrBuffer = bytes.subarray(bytes.length - STDERR_BUFFER_BYTES).toString("utf8");
        }
      });
      child.stderr.on("error", () => {
        return;
      });
    }
    child.once("exit", (code, signal) => {
      hasExited = true;
      exitCode = code;
      exitSignal = signal;
    });
    child.once("error", (error: Error) => {
      rejectSpawn(
        new ServerStartupError(`cannot start the browser server: ${error.message}`, {
          cause: error,
        }),
      );
    });
    child.once("spawn", () => {
      child.unref();
      resolveSpawn({
        hasExited: () => hasExited,
        describeExit: () =>
          exitSignal !== null ? `signal ${exitSignal}` : `exit code ${String(exitCode)}`,
        stderrTail: () => stderrBuffer.trimEnd(),
        releaseDiagnostics: () => {
          if (child.stderr !== null) {
            child.stderr.destroy();
          }
        },
        terminate: () => {
          child.kill("SIGTERM");
        },
      });
    });
  });
}

function formatDiagnostics(logTail: string, stderrTail: string): string {
  const parts: string[] = [];
  if (stderrTail !== "") {
    parts.push(`server stderr:\n${stderrTail}`);
  }
  if (logTail !== "") {
    parts.push(`recent server log:\n${logTail}`);
  }
  return parts.length === 0 ? "" : `\n${parts.join("\n")}`;
}

async function waitForServerSocket(input: WaitForServerInput): Promise<void> {
  const deadline = Date.now() + input.timeoutMs;
  while (Date.now() < deadline) {
    if (await isSocketConnectable(input.socketPath)) {
      input.process?.releaseDiagnostics();
      return;
    }
    if (input.process?.hasExited() === true) {
      const logTail = await readLogTail(input.logFile);
      const stderrTail = input.process.stderrTail();
      input.process.releaseDiagnostics();
      throw new ServerStartupError(
        `the browser server exited during startup (${input.process.describeExit()})` +
          formatDiagnostics(logTail, stderrTail),
      );
    }
    await delay(READY_POLL_INTERVAL_MS);
  }
  const stderrTail = input.process?.stderrTail() ?? "";
  input.process?.terminate();
  input.process?.releaseDiagnostics();
  const logTail = await readLogTail(input.logFile);
  throw new ServerStartupError(
    `the browser server did not become ready within ${input.timeoutMs} ms` +
      formatDiagnostics(logTail, stderrTail),
  );
}

async function closeHandleQuietly(handle: FileHandle): Promise<void> {
  try {
    await handle.close();
  } catch {
    return;
  }
}

async function readLogTail(logFile: string): Promise<string> {
  let handle: FileHandle | undefined;
  try {
    handle = await open(logFile, "r");
    const stats = await handle.stat();
    const start = Math.max(0, stats.size - LOG_TAIL_BYTES);
    const byteCount = stats.size - start;
    const buffer = Buffer.alloc(byteCount);
    const { bytesRead } = await handle.read(buffer, 0, byteCount, start);
    let contents = buffer.subarray(0, bytesRead).toString("utf8");
    if (start > 0) {
      const firstNewline = contents.indexOf("\n");
      contents = firstNewline === -1 ? "" : contents.slice(firstNewline + 1);
    }
    const lines = contents.trimEnd().split("\n");
    return lines.slice(-LOG_TAIL_LINES).join("\n");
  } catch {
    return "";
  } finally {
    if (handle !== undefined) {
      await closeHandleQuietly(handle);
    }
  }
}

function delay(milliseconds: number): Promise<void> {
  return new Promise<void>((resolveDelay) => {
    setTimeout(resolveDelay, milliseconds);
  });
}
