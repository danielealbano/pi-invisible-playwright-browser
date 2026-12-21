import { randomUUID } from "node:crypto";
import { mkdir, writeFile } from "node:fs/promises";
import type { ExtensionRuntime, OutputFileSystem } from "./extension-runtime.ts";
import { createNodeServerLifecycle } from "./server-lifecycle.ts";
import { createNodeSocketRequester } from "./socket-client.ts";

export function createNodeExtensionRuntime(): ExtensionRuntime {
  const serverLifecycle = createNodeServerLifecycle();
  const fileSystem: OutputFileSystem = {
    ensureDirectory: async (directoryPath: string): Promise<void> => {
      await mkdir(directoryPath, { recursive: true });
    },
    writeNewTextFile: async (filePath: string, contents: string): Promise<void> => {
      await writeFile(filePath, contents, { encoding: "utf8", flag: "wx" });
    },
    isFileExistsError: (error: unknown): boolean => isErrorCode(error, "EEXIST"),
  };
  return {
    now: () => new Date(),
    newRequestId: () => randomUUID(),
    newFileSuffix: () => randomUUID().slice(0, 8),
    sendSocketRequest: createNodeSocketRequester(),
    isSocketConnectable: serverLifecycle.isSocketConnectable,
    spawnServerProcess: serverLifecycle.spawnServerProcess,
    waitForServerSocket: serverLifecycle.waitForServerSocket,
    fileSystem,
  };
}

function isErrorCode(error: unknown, expectedCode: string): boolean {
  return error instanceof Error && "code" in error && error.code === expectedCode;
}
