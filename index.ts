import { CONFIG_DIR_NAME, type ExtensionAPI } from "@earendil-works/pi-coding-agent";
import {
  type BrowserControlExtensionHost,
  registerBrowserControlExtension,
} from "./src/extension.ts";
import { loadExtensionConfig } from "./src/extension-config.ts";
import { createNodeExtensionRuntime } from "./src/node-extension-runtime.ts";

export default function browserControlExtension(pi: ExtensionAPI): void {
  const extensionConfig = loadExtensionConfig(import.meta.url, CONFIG_DIR_NAME, process.env);
  const runtime = createNodeExtensionRuntime();
  const host: BrowserControlExtensionHost = {
    registerTool(tool) {
      pi.registerTool(tool);
    },
    onSessionShutdown(handler) {
      pi.on("session_shutdown", async () => {
        await handler();
      });
    },
  };
  registerBrowserControlExtension(host, extensionConfig, runtime);
}
