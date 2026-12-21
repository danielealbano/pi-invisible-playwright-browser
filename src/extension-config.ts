import {
  DEFAULT_REQUEST_TIMEOUT_MS,
  DEFAULT_RETRY_LIMIT,
  DEFAULT_SERVER_STARTUP_TIMEOUT_MS,
} from "./extension-defaults.ts";
import { resolveRepoLayout } from "./repo-paths.ts";

export interface ExtensionConfig {
  repoRoot: string;
  serverPythonPath: string;
  configDirName: string;
  xdgRuntimeDir: string | undefined;
  serverStartupTimeoutMs: number;
  requestTimeoutMs: number;
  retryLimit: number;
}

export function loadExtensionConfig(
  entryModuleUrl: string,
  configDirName: string,
  environment: Record<string, string | undefined>,
): ExtensionConfig {
  const layout = resolveRepoLayout(entryModuleUrl);
  return {
    repoRoot: layout.repoRoot,
    serverPythonPath: layout.serverPythonPath,
    configDirName,
    xdgRuntimeDir: environment.XDG_RUNTIME_DIR,
    serverStartupTimeoutMs: DEFAULT_SERVER_STARTUP_TIMEOUT_MS,
    requestTimeoutMs: DEFAULT_REQUEST_TIMEOUT_MS,
    retryLimit: DEFAULT_RETRY_LIMIT,
  };
}
