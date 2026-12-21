import assert from "node:assert/strict";
import { chmod, mkdtemp, rm, symlink } from "node:fs/promises";
import { createServer, type Socket } from "node:net";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import { ConnectionFailureError, ProtocolError, RequestTimeoutError } from "./errors.ts";
import { isRecord } from "./protocol.ts";
import {
  createNodeSocketRequester,
  ResponseChunkAssembler,
  type SocketRequester,
} from "./socket-client.ts";

interface FakeSocketServer {
  socketPath: string;
  close: () => Promise<void>;
}

async function startFakeSocketServer(
  onRequestLine: (requestLine: string, socket: Socket) => void,
): Promise<FakeSocketServer> {
  const directory = await mkdtemp(join(tmpdir(), "pibc-socket-test-"));
  const socketPath = join(directory, "server.sock");
  const sockets = new Set<Socket>();
  const server = createServer((socket) => {
    sockets.add(socket);
    socket.on("close", () => sockets.delete(socket));
    socket.on("error", () => undefined);
    let received = "";
    socket.on("data", (chunk: Buffer) => {
      received += chunk.toString("utf8");
      const newlineIndex = received.indexOf("\n");
      if (newlineIndex === -1) {
        return;
      }
      onRequestLine(received.slice(0, newlineIndex), socket);
    });
  });
  await new Promise<void>((resolveListen, rejectListen) => {
    server.once("error", rejectListen);
    server.listen(socketPath, () => resolveListen());
  });
  await chmod(socketPath, 0o600);
  return {
    socketPath,
    close: async () => {
      for (const socket of sockets) {
        socket.destroy();
      }
      await new Promise<void>((resolveClose) => {
        server.close(() => resolveClose());
      });
      await rm(directory, { recursive: true, force: true });
    },
  };
}

function parseRequestLine(requestLine: string): {
  id: string;
  method: string;
  params: Record<string, unknown>;
} {
  const parsed: unknown = JSON.parse(requestLine);
  if (!isRecord(parsed)) {
    throw new Error("the request line must be a JSON object");
  }
  const id = parsed.id;
  const method = parsed.method;
  const params = parsed.params;
  if (typeof id !== "string" || typeof method !== "string" || !isRecord(params)) {
    throw new Error("the request line is malformed");
  }
  return { id, method, params };
}

function requester(): SocketRequester {
  return createNodeSocketRequester();
}

test("createNodeSocketRequester returns the parsed server response", async () => {
  let capturedMethod = "";
  const server = await startFakeSocketServer((requestLine, socket) => {
    const request = parseRequestLine(requestLine);
    capturedMethod = request.method;
    socket.write(
      `${JSON.stringify({ id: request.id, ok: true, payload: { content: "hello" } })}\n`,
    );
  });
  try {
    const response = await requester()({
      socketPath: server.socketPath,
      requestId: "req-1",
      method: "get_markdown",
      params: { reservation: "res_1" },
    });
    assert.equal(capturedMethod, "get_markdown");
    assert.deepEqual(response, { ok: true, payload: { content: "hello" } });
  } finally {
    await server.close();
  }
});

test("createNodeSocketRequester returns error responses without throwing", async () => {
  const server = await startFakeSocketServer((requestLine, socket) => {
    const request = parseRequestLine(requestLine);
    socket.write(
      `${JSON.stringify({ id: request.id, ok: false, error: { code: "unknown_tab", message: "gone" } })}\n`,
    );
  });
  try {
    const response = await requester()({
      socketPath: server.socketPath,
      requestId: "req-2",
      method: "get_html",
      params: {},
    });
    assert.deepEqual(response, {
      ok: false,
      error: { code: "unknown_tab", message: "gone" },
    });
  } finally {
    await server.close();
  }
});

test("createNodeSocketRequester rejects malformed server responses", async () => {
  const server = await startFakeSocketServer((_requestLine, socket) => {
    socket.write("this is not json\n");
  });
  try {
    await assert.rejects(
      requester()({
        socketPath: server.socketPath,
        requestId: "req-3",
        method: "get_html",
        params: {},
      }),
      ProtocolError,
    );
  } finally {
    await server.close();
  }
});

test("createNodeSocketRequester fails when the socket does not exist", async () => {
  const directory = await mkdtemp(join(tmpdir(), "pibc-socket-missing-"));
  try {
    await assert.rejects(
      requester()({
        socketPath: join(directory, "missing.sock"),
        requestId: "req-4",
        method: "list_tabs",
        params: {},
      }),
      ConnectionFailureError,
    );
  } finally {
    await rm(directory, { recursive: true, force: true });
  }
});

test("createNodeSocketRequester fails when the server closes before answering", async () => {
  const server = await startFakeSocketServer((_requestLine, socket) => {
    socket.destroy();
  });
  try {
    await assert.rejects(
      requester()({
        socketPath: server.socketPath,
        requestId: "req-5",
        method: "list_tabs",
        params: {},
      }),
      ConnectionFailureError,
    );
  } finally {
    await server.close();
  }
});

test("createNodeSocketRequester times out on a silent server", async () => {
  const server = await startFakeSocketServer(() => undefined);
  try {
    await assert.rejects(
      requester()({
        socketPath: server.socketPath,
        requestId: "req-6",
        method: "list_tabs",
        params: {},
        timeoutMs: 50,
      }),
      RequestTimeoutError,
    );
  } finally {
    await server.close();
  }
});

test("createNodeSocketRequester rejects an aborted request", async () => {
  const server = await startFakeSocketServer(() => undefined);
  try {
    const controller = new AbortController();
    controller.abort();
    await assert.rejects(
      requester()({
        socketPath: server.socketPath,
        requestId: "req-7",
        method: "list_tabs",
        params: {},
        signal: controller.signal,
      }),
      ConnectionFailureError,
    );
  } finally {
    await server.close();
  }
});

test("ResponseChunkAssembler reassembles a response split across chunks", async (testContext) => {
  const responseLine = `${JSON.stringify({
    id: "req-8",
    ok: true,
    payload: { content: "héllo" },
  })}\n`;
  const channelBytes = Buffer.from(responseLine, "utf8");
  const multibyteOffset = channelBytes.indexOf(Buffer.from("é", "utf8"));
  const cases: { caseName: string; splitOffsets: number[] }[] = [
    { caseName: "split mid-line", splitOffsets: [5, 20] },
    { caseName: "split mid-multibyte-character", splitOffsets: [multibyteOffset + 1] },
    { caseName: "three chunks with the newline in the last", splitOffsets: [1, 2] },
  ];
  for (const testCase of cases) {
    await testContext.test(testCase.caseName, () => {
      const assembler = new ResponseChunkAssembler();
      const boundaries = [...testCase.splitOffsets, channelBytes.length];
      let start = 0;
      let assembled: string | undefined;
      for (const boundary of boundaries) {
        assembled = assembler.push(channelBytes.subarray(start, boundary));
        start = boundary;
      }
      assert.ok(assembled !== undefined);
      assert.deepEqual(JSON.parse(assembled), {
        id: "req-8",
        ok: true,
        payload: { content: "héllo" },
      });
    });
  }
});

test("createNodeSocketRequester rejects a socket accessible by other users", async () => {
  const server = await startFakeSocketServer((_requestLine, socket) => {
    socket.write("unused\n");
  });
  try {
    await chmod(server.socketPath, 0o666);
    await assert.rejects(
      requester()({
        socketPath: server.socketPath,
        requestId: "req-9",
        method: "list_tabs",
        params: {},
      }),
      ConnectionFailureError,
    );
  } finally {
    await server.close();
  }
});

test("createNodeSocketRequester rejects a symlinked socket path", async () => {
  const server = await startFakeSocketServer((_requestLine, socket) => {
    socket.write("unused\n");
  });
  const linkPath = `${server.socketPath}.link`;
  try {
    await symlink(server.socketPath, linkPath);
    await assert.rejects(
      requester()({
        socketPath: linkPath,
        requestId: "req-10",
        method: "list_tabs",
        params: {},
      }),
      ConnectionFailureError,
    );
  } finally {
    await server.close();
  }
});
