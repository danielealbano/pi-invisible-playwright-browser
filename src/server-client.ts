import { BrowserControlError, ConnectionFailureError, ServerResponseError } from "./errors.ts";
import type { ExtensionRuntime } from "./extension-runtime.ts";
import { computeProjectRuntimePaths, type ProjectRuntimePaths } from "./runtime-paths.ts";

export interface ProjectBrowserClientConfig {
  projectRoot: string;
  configDirName: string;
  xdgRuntimeDir: string | undefined;
  repoRoot: string;
  serverPythonPath: string;
  serverStartupTimeoutMs: number;
  requestTimeoutMs: number;
  retryLimit: number;
  runtime: ExtensionRuntime;
}

export class ProjectBrowserClient {
  private readonly clientConfig: ProjectBrowserClientConfig;
  private readonly paths: ProjectRuntimePaths;
  private startupPromise: Promise<void> | undefined;

  constructor(clientConfig: ProjectBrowserClientConfig) {
    this.clientConfig = clientConfig;
    this.paths = computeProjectRuntimePaths({
      projectRoot: clientConfig.projectRoot,
      configDirName: clientConfig.configDirName,
      xdgRuntimeDir: clientConfig.xdgRuntimeDir,
    });
  }

  runtimePaths(): ProjectRuntimePaths {
    return this.paths;
  }

  async request(
    method: string,
    params: Record<string, unknown>,
    signal?: AbortSignal,
  ): Promise<unknown> {
    const requestId = this.clientConfig.runtime.newRequestId();
    let lastError: unknown;
    for (let attempt = 0; attempt <= this.clientConfig.retryLimit; attempt += 1) {
      try {
        const response = await this.clientConfig.runtime.sendSocketRequest({
          socketPath: this.paths.socketPath,
          requestId,
          method,
          params,
          timeoutMs: this.clientConfig.requestTimeoutMs,
          ...(signal === undefined ? {} : { signal }),
        });
        if (!response.ok) {
          throw new ServerResponseError(response.error.code, response.error.message);
        }
        return response.payload;
      } catch (error) {
        if (!(error instanceof ConnectionFailureError)) {
          throw error;
        }
        if (signal?.aborted === true) {
          throw error;
        }
        lastError = error;
        if (attempt === this.clientConfig.retryLimit) {
          break;
        }
        await this.awaitServerStartup(signal);
      }
    }
    const reason = lastError instanceof Error ? lastError.message : String(lastError);
    throw new BrowserControlError(
      `browser request ${method} failed after ${this.clientConfig.retryLimit + 1} attempts: ${reason}`,
      { cause: lastError },
    );
  }

  private async awaitServerStartup(signal?: AbortSignal): Promise<void> {
    if (signal?.aborted === true) {
      throw new ConnectionFailureError("browser request was aborted");
    }
    if (this.startupPromise === undefined) {
      this.startupPromise = this.ensureServer().finally(() => {
        this.startupPromise = undefined;
      });
    }
    const startup = this.startupPromise;
    if (signal === undefined) {
      await startup;
      return;
    }
    await new Promise<void>((resolveStartup, rejectStartup) => {
      const onAbort = (): void => {
        rejectStartup(new ConnectionFailureError("browser request was aborted"));
      };
      signal.addEventListener("abort", onAbort, { once: true });
      startup.then(
        () => {
          signal.removeEventListener("abort", onAbort);
          resolveStartup();
        },
        (error: unknown) => {
          signal.removeEventListener("abort", onAbort);
          rejectStartup(error instanceof Error ? error : new ConnectionFailureError(String(error)));
        },
      );
    });
  }

  private async ensureServer(): Promise<void> {
    const { runtime } = this.clientConfig;
    if (await runtime.isSocketConnectable(this.paths.socketPath)) {
      return;
    }
    const spawnedProcess = await runtime.spawnServerProcess({
      repoRoot: this.clientConfig.repoRoot,
      serverPythonPath: this.clientConfig.serverPythonPath,
      socketPath: this.paths.socketPath,
      runtimeDir: this.paths.runtimeDir,
      logFile: this.paths.logFile,
    });
    await runtime.waitForServerSocket({
      socketPath: this.paths.socketPath,
      timeoutMs: this.clientConfig.serverStartupTimeoutMs,
      logFile: this.paths.logFile,
      process: spawnedProcess,
    });
  }
}
