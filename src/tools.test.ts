import assert from "node:assert/strict";
import { join } from "node:path";
import { test } from "node:test";
import type { ToolDefinition } from "@earendil-works/pi-coding-agent";
import type { TSchema } from "typebox";
import { ProtocolError, ServerResponseError } from "./errors.ts";
import { isRecord } from "./protocol.ts";
import type { ProjectRuntimePaths } from "./runtime-paths.ts";
import { createFakeOutputRuntime } from "./test-support.ts";
import {
  BROWSER_CONTROL_TOOL_NAMES,
  type BrowserRequestClient,
  type BrowserToolHost,
  buildBrowserToolSpecs,
  registerBrowserControlTools,
  requestActionForTool,
  requestContentForTool,
  requestNavigate,
  requestOpenTab,
  requestPathForTool,
  requestReservation,
  requestTabList,
} from "./tools.ts";

type Responder = (method: string, params: Record<string, unknown>) => unknown;

interface RecordedCall {
  method: string;
  params: Record<string, unknown>;
}

interface FakeClient extends BrowserRequestClient {
  calls: RecordedCall[];
}

function runtimePathsFor(projectRoot: string): ProjectRuntimePaths {
  const runtimeDir = join(projectRoot, ".pi", "pi-invisible-playwright-browser");
  return {
    projectRoot,
    runtimeDir,
    socketPath: join(runtimeDir, "browser.sock"),
    screenshotsDir: join(runtimeDir, "screenshots"),
    outDir: join(runtimeDir, "out"),
    logFile: join(runtimeDir, "server.log"),
  };
}

function createFakeClient(responder: Responder): FakeClient {
  const calls: RecordedCall[] = [];
  return {
    calls,
    runtimePaths: () => runtimePathsFor("/project"),
    request: async (method: string, params: Record<string, unknown>) => {
      calls.push({ method, params });
      return responder(method, params);
    },
  };
}

const MOMENT = new Date(Date.UTC(2026, 11, 19, 1, 2, 3, 4));

test("registerBrowserControlTools registers all browser tools with prompts", () => {
  const capturedTools: unknown[] = [];
  const host: BrowserToolHost = {
    registerTool<TParams extends TSchema, TDetails = unknown, TState = unknown>(
      tool: ToolDefinition<TParams, TDetails, TState>,
    ): void {
      capturedTools.push(tool);
    },
  };
  const fake = createFakeOutputRuntime(MOMENT, []);
  registerBrowserControlTools(host, () => createFakeClient(() => ({})), fake.runtime, ".pi");
  assert.equal(capturedTools.length, BROWSER_CONTROL_TOOL_NAMES.length);
  const names: string[] = [];
  for (const captured of capturedTools) {
    if (!isRecord(captured)) {
      throw new Error("registered tool must be an object");
    }
    const toolName = captured.name;
    const label = captured.label;
    const description = captured.description;
    const promptSnippet = captured.promptSnippet;
    const parameters = captured.parameters;
    if (
      typeof toolName !== "string" ||
      typeof label !== "string" ||
      typeof description !== "string" ||
      typeof promptSnippet !== "string" ||
      !isRecord(parameters)
    ) {
      throw new Error(`registered tool ${String(toolName)} is malformed`);
    }
    names.push(toolName);
    const guidelines = captured.promptGuidelines;
    if (!Array.isArray(guidelines) || guidelines.length === 0) {
      throw new Error(`promptGuidelines of ${toolName} must be a non-empty list`);
    }
    for (const guideline of guidelines) {
      if (typeof guideline !== "string" || !guideline.includes(toolName)) {
        throw new Error(`guideline of ${toolName} must name the tool`);
      }
    }
  }
  assert.deepEqual([...names].sort(), [...BROWSER_CONTROL_TOOL_NAMES].sort());
});

test("requestContentForTool returns small content unchanged and passes server parameters", async () => {
  const fake = createFakeOutputRuntime(MOMENT, ["suffix"]);
  const client = createFakeClient(() => ({ content: "hello" }));
  const text = await requestContentForTool(
    client,
    "browser_get_markdown",
    "get_markdown",
    { reservation: "res_1", selector: "#main" },
    undefined,
    fake.runtime,
  );
  assert.equal(text, "hello");
  assert.deepEqual(client.calls, [
    { method: "get_markdown", params: { reservation: "res_1", selector: "#main" } },
  ]);
});

test("requestContentForTool saves oversized content and returns a preview with the path", async () => {
  const fake = createFakeOutputRuntime(MOMENT, ["abcd1234"]);
  const huge = "x".repeat(20 * 1024);
  const client = createFakeClient(() => ({ content: huge }));
  const text = await requestContentForTool(
    client,
    "browser_get_html",
    "get_html",
    { reservation: "res_1" },
    undefined,
    fake.runtime,
  );
  const savedPath = join(
    "/project",
    ".pi",
    "pi-invisible-playwright-browser",
    "out",
    "20261219010203.004000-browser_get_html-abcd1234.txt",
  );
  assert.ok(text.includes(`Full output saved to: ${savedPath}`));
  assert.equal(fake.files.get(savedPath), huge);
});

test("requestContentForTool rejects malformed server results", async () => {
  const fake = createFakeOutputRuntime(MOMENT, []);
  const client = createFakeClient(() => ({ unexpected: true }));
  await assert.rejects(
    requestContentForTool(
      client,
      "browser_get_html",
      "get_html",
      { reservation: "res_1" },
      undefined,
      fake.runtime,
    ),
    ProtocolError,
  );
});

test("requestPathForTool returns the screenshot path", async () => {
  const client = createFakeClient(() => ({ path: "/project/shot.png" }));
  const path = await requestPathForTool(
    client,
    "screenshot_full",
    { reservation: "res_1" },
    undefined,
  );
  assert.equal(path, "/project/shot.png");
});

test("requestActionForTool returns the confirmation and validates the empty result", async () => {
  const fake = createFakeOutputRuntime(MOMENT, ["s1"]);
  const client = createFakeClient(() => ({}));
  const confirmation = await requestActionForTool(
    client,
    "browser_click",
    "click",
    { reservation: "res_1", selector: "#go" },
    undefined,
    "clicked #go",
    fake.runtime,
  );
  assert.equal(confirmation, "clicked #go");
});

test("requestActionForTool caps oversized confirmations into the out directory", async () => {
  const fake = createFakeOutputRuntime(MOMENT, ["s2"]);
  const client = createFakeClient(() => ({}));
  const hugeConfirmation = `clicked ${"x".repeat(20 * 1024)}`;
  const confirmation = await requestActionForTool(
    client,
    "browser_click",
    "click",
    { reservation: "res_1", selector: "#go" },
    undefined,
    hugeConfirmation,
    fake.runtime,
  );
  const savedPath = join(
    "/project",
    ".pi",
    "pi-invisible-playwright-browser",
    "out",
    "20261219010203.004000-browser_click-s2.txt",
  );
  assert.ok(confirmation.includes(`Full output saved to: ${savedPath}`));
  assert.equal(fake.files.get(savedPath), hugeConfirmation);
});

test("requestTabList serializes the tabs and caps oversized listings", async () => {
  const fake = createFakeOutputRuntime(MOMENT, ["abc"]);
  const tabs = [
    {
      tab_id: "tab_1",
      url: "https://example.com/",
      title: "Example",
      reserved: true,
    },
  ];
  const client = createFakeClient(() => tabs);
  const text = await requestTabList(client, undefined, fake.runtime);
  assert.deepEqual(JSON.parse(text), tabs);

  const hugeTitle = "t".repeat(20 * 1024);
  const hugeClient = createFakeClient(() => [
    { tab_id: "tab_1", url: "https://example.com/", title: hugeTitle, reserved: false },
  ]);
  const capped = await requestTabList(hugeClient, undefined, fake.runtime);
  const savedPath = join(
    "/project",
    ".pi",
    "pi-invisible-playwright-browser",
    "out",
    "20261219010203.004000-browser_list_tabs-abc.txt",
  );
  assert.ok(capped.includes(`Full output saved to: ${savedPath}`));
  assert.ok(fake.files.has(savedPath));
});

test("requestOpenTab and requestReservation format their JSON results", async () => {
  const openClient = createFakeClient(() => ({ tab_id: "tab_1", reservation: "res_1" }));
  assert.equal(
    await requestOpenTab(openClient, { url: "https://example.com" }, undefined),
    JSON.stringify({ tab_id: "tab_1", reservation: "res_1" }),
  );
  const reserveClient = createFakeClient(() => ({ reservation: "res_2" }));
  assert.equal(
    await requestReservation(reserveClient, { tab_id: "tab_1" }, undefined),
    JSON.stringify({ reservation: "res_2" }),
  );
});

test("requestNavigate formats url and title and propagates server errors", async () => {
  const fake = createFakeOutputRuntime(MOMENT, []);
  const navigateClient = createFakeClient(() => ({
    url: "https://example.com/landed",
    title: "Landed",
  }));
  assert.equal(
    await requestNavigate(
      navigateClient,
      { reservation: "res_1", url: "https://example.com" },
      undefined,
      fake.runtime,
    ),
    JSON.stringify({ url: "https://example.com/landed", title: "Landed" }),
  );
  const failingClient: BrowserRequestClient = {
    runtimePaths: () => runtimePathsFor("/project"),
    request: async () => {
      throw new ServerResponseError("invalid_reservation", "expired");
    },
  };
  await assert.rejects(
    requestNavigate(
      failingClient,
      { reservation: "res_1", url: "https://example.com" },
      undefined,
      fake.runtime,
    ),
    ServerResponseError,
  );
});

function cannedPayload(method: string): unknown {
  switch (method) {
    case "list_tabs":
      return [];
    case "open_tab":
      return { tab_id: "tab_1", reservation: "res_1" };
    case "reserve_tab":
      return { reservation: "res_2" };
    case "navigate":
      return { url: "https://example.com/", title: "Example" };
    case "get_markdown":
    case "get_html":
    case "eval_js":
    case "snapshot":
      return { content: "content" };
    case "screenshot_selector":
    case "screenshot_full":
    case "watch":
      return { path: "/project/shot.png" };
    default:
      return {};
  }
}

interface ExecuteCase {
  toolName: string;
  inputParams: Record<string, unknown>;
  expectedMethod: string;
  expectedServerParams: Record<string, unknown>;
}

test("registered tool specs map parameters to server requests", async () => {
  const fake = createFakeOutputRuntime(MOMENT, ["suffix"]);
  const cases: ExecuteCase[] = [
    {
      toolName: "browser_list_tabs",
      inputParams: {},
      expectedMethod: "list_tabs",
      expectedServerParams: {},
    },
    {
      toolName: "browser_open_tab",
      inputParams: {
        tab_url: "https://example.com",
        closed_shadow_root_capture: true,
        tab_viewport_size: "1280x720",
      },
      expectedMethod: "open_tab",
      expectedServerParams: {
        url: "https://example.com",
        capture_closed_shadow_roots: true,
        viewport_size: "1280x720",
      },
    },
    {
      toolName: "browser_open_tab",
      inputParams: {},
      expectedMethod: "open_tab",
      expectedServerParams: {},
    },
    {
      toolName: "browser_reserve_tab",
      inputParams: { tab_id: "tab_1" },
      expectedMethod: "reserve_tab",
      expectedServerParams: { tab_id: "tab_1" },
    },
    {
      toolName: "browser_unreserve_tab",
      inputParams: { tab_reservation: "res_1" },
      expectedMethod: "unreserve_tab",
      expectedServerParams: { reservation: "res_1" },
    },
    {
      toolName: "browser_close_tab",
      inputParams: { tab_reservation: "res_1" },
      expectedMethod: "close_tab",
      expectedServerParams: { reservation: "res_1" },
    },
    {
      toolName: "browser_resize_tab",
      inputParams: { tab_reservation: "res_1", tab_viewport_size: "1024x768" },
      expectedMethod: "resize_tab",
      expectedServerParams: { reservation: "res_1", viewport_size: "1024x768" },
    },
    {
      toolName: "browser_navigate",
      inputParams: {
        tab_reservation: "res_1",
        navigation_url: "https://example.com",
        navigation_wait_until: "load",
      },
      expectedMethod: "navigate",
      expectedServerParams: {
        reservation: "res_1",
        url: "https://example.com",
        wait_until: "load",
      },
    },
    {
      toolName: "browser_get_markdown",
      inputParams: {
        tab_reservation: "res_1",
        element_selector: "#main",
        frame_selector_chain: ["#f"],
      },
      expectedMethod: "get_markdown",
      expectedServerParams: { reservation: "res_1", selector: "#main", frame: ["#f"] },
    },
    {
      toolName: "browser_get_html",
      inputParams: { tab_reservation: "res_1" },
      expectedMethod: "get_html",
      expectedServerParams: { reservation: "res_1" },
    },
    {
      toolName: "browser_eval_js",
      inputParams: { tab_reservation: "res_1", script_expression: "document.title" },
      expectedMethod: "eval_js",
      expectedServerParams: { reservation: "res_1", expression: "document.title" },
    },
    {
      toolName: "browser_screenshot_selector",
      inputParams: {
        tab_reservation: "res_1",
        element_selector: "#main",
        screenshot_name: "Main",
      },
      expectedMethod: "screenshot_selector",
      expectedServerParams: {
        reservation: "res_1",
        selector: "#main",
        screenshot_name: "Main",
      },
    },
    {
      toolName: "browser_screenshot_full",
      inputParams: { tab_reservation: "res_1", screenshot_name: "Full page" },
      expectedMethod: "screenshot_full",
      expectedServerParams: { reservation: "res_1", screenshot_name: "Full page" },
    },
    {
      toolName: "browser_watch",
      inputParams: { tab_reservation: "res_1", screenshot_name: "Viewport" },
      expectedMethod: "watch",
      expectedServerParams: { reservation: "res_1", screenshot_name: "Viewport" },
    },
    {
      toolName: "browser_snapshot",
      inputParams: { tab_reservation: "res_1", frame_selector_chain: ["#f"] },
      expectedMethod: "snapshot",
      expectedServerParams: { reservation: "res_1", frame: ["#f"] },
    },
    {
      toolName: "browser_click",
      inputParams: { tab_reservation: "res_1", element_selector: "#go" },
      expectedMethod: "click",
      expectedServerParams: { reservation: "res_1", selector: "#go" },
    },
    {
      toolName: "browser_click_at",
      inputParams: { tab_reservation: "res_1", x: 10, y: 20, pointer_hold_seconds: 0.5 },
      expectedMethod: "click_at",
      expectedServerParams: { reservation: "res_1", x: 10, y: 20, hold_seconds: 0.5 },
    },
    {
      toolName: "browser_drag",
      inputParams: {
        tab_reservation: "res_1",
        pointer_strokes: [
          [
            [1, 2],
            [3, 4],
          ],
        ],
      },
      expectedMethod: "drag",
      expectedServerParams: {
        reservation: "res_1",
        strokes: [
          [
            [1, 2],
            [3, 4],
          ],
        ],
      },
    },
    {
      toolName: "browser_type",
      inputParams: { tab_reservation: "res_1", element_selector: "#name", field_text: "hi" },
      expectedMethod: "type",
      expectedServerParams: { reservation: "res_1", selector: "#name", text: "hi" },
    },
    {
      toolName: "browser_select_option",
      inputParams: { tab_reservation: "res_1", element_selector: "#pick", option_value: "Two" },
      expectedMethod: "select_option",
      expectedServerParams: { reservation: "res_1", selector: "#pick", option_value: "Two" },
    },
    {
      toolName: "browser_press_key",
      inputParams: { tab_reservation: "res_1", keyboard_key: "Enter" },
      expectedMethod: "press_key",
      expectedServerParams: { reservation: "res_1", key: "Enter" },
    },
    {
      toolName: "browser_upload_files",
      inputParams: {
        tab_reservation: "res_1",
        element_selector: "#file",
        upload_file_paths: ["/tmp/a.txt"],
      },
      expectedMethod: "upload_files",
      expectedServerParams: {
        reservation: "res_1",
        selector: "#file",
        paths: ["/tmp/a.txt"],
      },
    },
    {
      toolName: "browser_shutdown_server",
      inputParams: {},
      expectedMethod: "shutdown",
      expectedServerParams: {},
    },
  ];
  const client = createFakeClient((method) => cannedPayload(method));
  const specs = buildBrowserToolSpecs(() => client, fake.runtime, ".pi");
  for (const testCase of cases) {
    const spec = specs.find((candidate) => candidate.name === testCase.toolName);
    if (spec === undefined) {
      throw new Error(`missing spec for ${testCase.toolName}`);
    }
    const output = await spec.execute(testCase.inputParams, undefined, { cwd: "/project" });
    assert.ok(output.content.length > 0);
    const lastCall = client.calls[client.calls.length - 1];
    assert.ok(lastCall !== undefined);
    assert.equal(lastCall.method, testCase.expectedMethod);
    assert.deepEqual(lastCall.params, testCase.expectedServerParams);
  }
});
