import type { ServerResponse } from "./protocol.ts";

export interface SocketRequestInput {
  socketPath: string;
  requestId: string;
  method: string;
  params: Record<string, unknown>;
  signal?: AbortSignal;
  timeoutMs?: number;
}

export interface ServerProcessInput {
  repoRoot: string;
  serverPythonPath: string;
  socketPath: string;
  runtimeDir: string;
  logFile: string;
}

export interface WaitForServerInput {
  socketPath: string;
  timeoutMs: number;
  logFile: string;
  process?: SpawnedServerProcess;
}

export interface SpawnedServerProcess {
  hasExited(): boolean;
  describeExit(): string;
  stderrTail(): string;
  releaseDiagnostics(): void;
  terminate(): void;
}

export interface OutputFileSystem {
  ensureDirectory(directoryPath: string): Promise<void>;
  writeNewTextFile(filePath: string, contents: string): Promise<void>;
  isFileExistsError(error: unknown): boolean;
}

export interface ServerLifecycle {
  isSocketConnectable(socketPath: string, timeoutMs?: number): Promise<boolean>;
  spawnServerProcess(input: ServerProcessInput): Promise<SpawnedServerProcess>;
  waitForServerSocket(input: WaitForServerInput): Promise<void>;
}

export interface ExtensionRuntime extends ServerLifecycle {
  now(): Date;
  newRequestId(): string;
  newFileSuffix(): string;
  sendSocketRequest(input: SocketRequestInput): Promise<ServerResponse>;
  fileSystem: OutputFileSystem;
}
