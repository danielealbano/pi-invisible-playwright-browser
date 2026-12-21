import { createConnection } from "node:net";
import { ConnectionFailureError, RequestTimeoutError } from "./errors.ts";
import { DEFAULT_REQUEST_TIMEOUT_MS } from "./extension-defaults.ts";
import type { SocketRequestInput } from "./extension-runtime.ts";
import { parseServerResponseLine, type ServerResponse } from "./protocol.ts";
import { socketPathIsTrusted } from "./socket-trust.ts";

export type SocketRequester = (input: SocketRequestInput) => Promise<ServerResponse>;

export class ResponseChunkAssembler {
  private readonly receivedChunks: Buffer[] = [];

  push(chunk: Buffer): string | undefined {
    const newlineIndex = chunk.indexOf(0x0a);
    if (newlineIndex === -1) {
      this.receivedChunks.push(chunk);
      return undefined;
    }
    this.receivedChunks.push(chunk.subarray(0, newlineIndex));
    return Buffer.concat(this.receivedChunks).toString("utf8");
  }
}

export function createNodeSocketRequester(): SocketRequester {
  return (input: SocketRequestInput): Promise<ServerResponse> => sendNodeSocketRequest(input);
}

async function sendNodeSocketRequest(input: SocketRequestInput): Promise<ServerResponse> {
  if (!(await socketPathIsTrusted(input.socketPath))) {
    throw new ConnectionFailureError(
      `the browser socket at ${input.socketPath} is not a trusted socket owned by the current user with mode 0600`,
    );
  }
  const timeoutMs = input.timeoutMs ?? DEFAULT_REQUEST_TIMEOUT_MS;
  const timeoutSignal = AbortSignal.timeout(timeoutMs);
  const combinedSignal =
    input.signal === undefined ? timeoutSignal : AbortSignal.any([input.signal, timeoutSignal]);

  return new Promise<ServerResponse>((resolveResponse, rejectResponse) => {
    let settled = false;
    const assembler = new ResponseChunkAssembler();
    const socket = createConnection({ path: input.socketPath });

    const cleanup = (): void => {
      combinedSignal.removeEventListener("abort", onAbort);
      socket.removeAllListeners();
    };

    const fail = (error: Error): void => {
      if (settled) {
        return;
      }
      settled = true;
      cleanup();
      socket.destroy();
      rejectResponse(error);
    };

    const succeed = (response: ServerResponse): void => {
      if (settled) {
        return;
      }
      settled = true;
      cleanup();
      socket.destroy();
      resolveResponse(response);
    };

    const onAbort = (): void => {
      if (input.signal?.aborted === true) {
        fail(new ConnectionFailureError(`request ${input.method} was aborted`));
        return;
      }
      fail(new RequestTimeoutError(`request ${input.method} timed out after ${timeoutMs} ms`));
    };

    socket.on("connect", () => {
      const request = { id: input.requestId, method: input.method, params: input.params };
      socket.write(`${JSON.stringify(request)}\n`);
    });

    socket.on("data", (chunk: Buffer) => {
      const line = assembler.push(chunk);
      if (line === undefined) {
        return;
      }
      try {
        succeed(parseServerResponseLine(line, input.requestId));
      } catch (error) {
        fail(error instanceof Error ? error : new Error(String(error)));
      }
    });

    socket.on("error", (error: Error) => {
      fail(
        new ConnectionFailureError(
          `cannot reach the browser server at ${input.socketPath}: ${error.message}`,
          { cause: error },
        ),
      );
    });

    socket.on("close", () => {
      fail(
        new ConnectionFailureError(
          `the browser server closed the connection before answering ${input.method}`,
        ),
      );
    });

    combinedSignal.addEventListener("abort", onAbort, { once: true });
    if (combinedSignal.aborted) {
      onAbort();
    }
  });
}
