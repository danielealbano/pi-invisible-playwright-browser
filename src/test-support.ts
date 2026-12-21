import type { OutputFileSystem } from "./extension-runtime.ts";
import type { OutputRuntime } from "./tool-output.ts";

export interface FakeOutputRuntime {
  runtime: OutputRuntime;
  files: Map<string, string>;
  directories: string[];
}

export function createFakeOutputRuntime(moment: Date, suffixes: string[]): FakeOutputRuntime {
  const files = new Map<string, string>();
  const directories: string[] = [];
  let suffixIndex = 0;
  const fileSystem: OutputFileSystem = {
    ensureDirectory: async (directoryPath: string): Promise<void> => {
      directories.push(directoryPath);
    },
    writeNewTextFile: async (filePath: string, contents: string): Promise<void> => {
      if (files.has(filePath)) {
        const duplicateError = Object.assign(new Error("file already exists"), {
          code: "EEXIST",
        });
        throw duplicateError;
      }
      files.set(filePath, contents);
    },
    isFileExistsError: (error: unknown): boolean =>
      error instanceof Error && "code" in error && error.code === "EEXIST",
  };
  const runtime: OutputRuntime = {
    now: () => moment,
    newFileSuffix: () => {
      const suffix = suffixes[suffixIndex] ?? `s${suffixIndex}`;
      suffixIndex += 1;
      return suffix;
    },
    fileSystem,
  };
  return { runtime, files, directories };
}
