import type { ExtensionConfig } from "./extension-config.ts";
import type { ExtensionRuntime } from "./extension-runtime.ts";
import { ProjectClientCache } from "./project-client-cache.ts";
import { ProjectBrowserClient } from "./server-client.ts";
import { type BrowserToolHost, registerBrowserControlTools } from "./tools.ts";

export interface BrowserControlExtensionHost extends BrowserToolHost {
  onSessionShutdown(handler: () => Promise<void>): void;
}

export function registerBrowserControlExtension(
  host: BrowserControlExtensionHost,
  extensionConfig: ExtensionConfig,
  runtime: ExtensionRuntime,
): void {
  const projectClients = new ProjectClientCache<ProjectBrowserClient>((projectRoot) => {
    return new ProjectBrowserClient({
      projectRoot,
      configDirName: extensionConfig.configDirName,
      xdgRuntimeDir: extensionConfig.xdgRuntimeDir,
      repoRoot: extensionConfig.repoRoot,
      serverPythonPath: extensionConfig.serverPythonPath,
      serverStartupTimeoutMs: extensionConfig.serverStartupTimeoutMs,
      requestTimeoutMs: extensionConfig.requestTimeoutMs,
      retryLimit: extensionConfig.retryLimit,
      runtime,
    });
  });

  registerBrowserControlTools(
    host,
    (projectRoot: string) => projectClients.resolve(projectRoot),
    runtime,
    extensionConfig.configDirName,
  );

  host.onSessionShutdown(async () => {
    projectClients.clear();
  });
}
