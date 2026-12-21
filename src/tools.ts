import type { ToolDefinition } from "@earendil-works/pi-coding-agent";
import { type Static, type TSchema, Type } from "typebox";
import {
  parseContentResult,
  parseEmptyResult,
  parseNavigateResult,
  parseOpenedTabResult,
  parsePathResult,
  parseReservationResult,
  parseTabListResult,
} from "./protocol.ts";
import type { ProjectRuntimePaths } from "./runtime-paths.ts";
import { formatContentForModel, type OutputRuntime } from "./tool-output.ts";

export interface BrowserRequestClient {
  request(method: string, params: Record<string, unknown>, signal?: AbortSignal): Promise<unknown>;
  runtimePaths(): ProjectRuntimePaths;
}

export type ProjectClientResolver = (projectRoot: string) => BrowserRequestClient;

export interface BrowserToolHost {
  registerTool(tool: ToolDefinition<TSchema, undefined, unknown>): void;
}

export interface BrowserToolExecutionContext {
  readonly cwd: string;
}

interface ToolTextResult {
  content: { type: "text"; text: string }[];
  details: undefined;
}

export interface BrowserToolSpec<TParams extends TSchema> {
  name: string;
  label: string;
  description: string;
  promptSnippet: string;
  promptGuidelines: string[];
  parameters: TParams;
  execute(
    params: Static<TParams>,
    signal: AbortSignal | undefined,
    context: BrowserToolExecutionContext,
  ): Promise<ToolTextResult>;
}

function browserToolSpec<TParams extends TSchema>(
  spec: BrowserToolSpec<TParams>,
): BrowserToolSpec<TSchema> {
  return spec;
}

function toToolDefinition(
  spec: BrowserToolSpec<TSchema>,
): ToolDefinition<TSchema, undefined, unknown> {
  return {
    name: spec.name,
    label: spec.label,
    description: spec.description,
    promptSnippet: spec.promptSnippet,
    promptGuidelines: spec.promptGuidelines,
    parameters: spec.parameters,
    async execute(_toolCallId, params, signal, _onUpdate, ctx) {
      return spec.execute(params, signal, ctx);
    },
  };
}

export const BROWSER_CONTROL_TOOL_NAMES = [
  "browser_list_tabs",
  "browser_open_tab",
  "browser_reserve_tab",
  "browser_unreserve_tab",
  "browser_close_tab",
  "browser_resize_tab",
  "browser_navigate",
  "browser_get_markdown",
  "browser_get_html",
  "browser_eval_js",
  "browser_screenshot_selector",
  "browser_screenshot_full",
  "browser_watch",
  "browser_snapshot",
  "browser_click",
  "browser_click_at",
  "browser_drag",
  "browser_type",
  "browser_select_option",
  "browser_press_key",
  "browser_upload_files",
  "browser_shutdown_server",
] as const;

const RESERVATION_DESCRIPTION =
  "Reservation token returned by browser_open_tab or browser_reserve_tab";
const SELECTOR_DESCRIPTION =
  "CSS selector; pierces open shadow roots. Pass selectors reported by browser_snapshot verbatim";
const FRAME_DESCRIPTION =
  "Optional iframe selector chain reported by browser_snapshot, outermost first";

function textResult(text: string): ToolTextResult {
  return { content: [{ type: "text", text }], details: undefined };
}

function reservationSchema() {
  return Type.String({ description: RESERVATION_DESCRIPTION });
}

function selectorSchema() {
  return Type.String({ description: SELECTOR_DESCRIPTION });
}

function optionalSelectorSchema() {
  return Type.Optional(Type.String({ description: SELECTOR_DESCRIPTION }));
}

function frameSchema() {
  return Type.Optional(Type.Array(Type.String(), { description: FRAME_DESCRIPTION }));
}

function screenshotNameSchema() {
  return Type.String({
    description:
      "Short descriptive name for the screenshot; slugified (lowercase a-z0-9 and dashes, at most 50 chars) and placed before the timestamp in the file name",
  });
}

function viewportSizeSchema() {
  return Type.String({
    description:
      "Per-tab viewport size as WxH in CSS pixels with positive integers and a lowercase x, for example 1280x720; changes only this tab's viewport, not the browser window or screen dimensions",
  });
}

function addOptional(
  target: Record<string, unknown>,
  fieldName: string,
  fieldValue: unknown,
): void {
  if (fieldValue !== undefined) {
    target[fieldName] = fieldValue;
  }
}

export async function requestContentForTool(
  client: BrowserRequestClient,
  toolName: string,
  method: string,
  serverParams: Record<string, unknown>,
  signal: AbortSignal | undefined,
  outputRuntime: OutputRuntime,
): Promise<string> {
  const serverResult = await client.request(method, serverParams, signal);
  const content = parseContentResult(serverResult);
  return formatContentForModel(
    { outDir: client.runtimePaths().outDir, toolName, text: content },
    outputRuntime,
  );
}

export async function requestPathForTool(
  client: BrowserRequestClient,
  method: string,
  serverParams: Record<string, unknown>,
  signal: AbortSignal | undefined,
): Promise<string> {
  const serverResult = await client.request(method, serverParams, signal);
  return parsePathResult(serverResult);
}

export async function requestActionForTool(
  client: BrowserRequestClient,
  toolName: string,
  method: string,
  serverParams: Record<string, unknown>,
  signal: AbortSignal | undefined,
  confirmationMessage: string,
  outputRuntime: OutputRuntime,
): Promise<string> {
  const serverResult = await client.request(method, serverParams, signal);
  parseEmptyResult(serverResult);
  return formatContentForModel(
    { outDir: client.runtimePaths().outDir, toolName, text: confirmationMessage },
    outputRuntime,
  );
}

export async function requestTabList(
  client: BrowserRequestClient,
  signal: AbortSignal | undefined,
  outputRuntime: OutputRuntime,
): Promise<string> {
  const serverResult = await client.request("list_tabs", {}, signal);
  const tabs = parseTabListResult(serverResult);
  const payload = tabs.map((tab) => ({
    tab_id: tab.tabId,
    url: tab.url,
    title: tab.title,
    reserved: tab.reserved,
  }));
  return formatContentForModel(
    {
      outDir: client.runtimePaths().outDir,
      toolName: "browser_list_tabs",
      text: JSON.stringify(payload),
    },
    outputRuntime,
  );
}

export async function requestOpenTab(
  client: BrowserRequestClient,
  serverParams: Record<string, unknown>,
  signal: AbortSignal | undefined,
): Promise<string> {
  const serverResult = await client.request("open_tab", serverParams, signal);
  const opened = parseOpenedTabResult(serverResult);
  return JSON.stringify({ tab_id: opened.tabId, reservation: opened.reservation });
}

export async function requestReservation(
  client: BrowserRequestClient,
  serverParams: Record<string, unknown>,
  signal: AbortSignal | undefined,
): Promise<string> {
  const serverResult = await client.request("reserve_tab", serverParams, signal);
  const reservation = parseReservationResult(serverResult);
  return JSON.stringify({ reservation });
}

export async function requestNavigate(
  client: BrowserRequestClient,
  serverParams: Record<string, unknown>,
  signal: AbortSignal | undefined,
  outputRuntime: OutputRuntime,
): Promise<string> {
  const serverResult = await client.request("navigate", serverParams, signal);
  const navigated = parseNavigateResult(serverResult);
  return formatContentForModel(
    {
      outDir: client.runtimePaths().outDir,
      toolName: "browser_navigate",
      text: JSON.stringify({ url: navigated.url, title: navigated.title }),
    },
    outputRuntime,
  );
}

export function buildBrowserToolSpecs(
  resolveProjectClient: ProjectClientResolver,
  outputRuntime: OutputRuntime,
  configDirName: string,
): BrowserToolSpec<TSchema>[] {
  const outDirLabel = `${configDirName}/pi-invisible-playwright-browser/out/`;
  const screenshotsLabel = `${configDirName}/pi-invisible-playwright-browser/screenshots/`;
  const specs: BrowserToolSpec<TSchema>[] = [];
  specs.push(
    browserToolSpec({
      name: "browser_list_tabs",
      label: "Browser: List tabs",
      description:
        "List the open browser tabs of this project: tab id, url, title and whether each tab is reserved. " +
        "The reservation tokens themselves are never shown.",
      promptSnippet: "List the open browser tabs of this project",
      promptGuidelines: [
        "Use browser_list_tabs after a long pause to check whether a previously reserved tab is still open; " +
          "re-reserve it with browser_reserve_tab instead of opening a new tab with browser_open_tab when it exists.",
      ],
      parameters: Type.Object({}),
      async execute(_params, signal, context) {
        const client = resolveProjectClient(context.cwd);
        return textResult(await requestTabList(client, signal, outputRuntime));
      },
    }),
  );

  specs.push(
    browserToolSpec({
      name: "browser_open_tab",
      label: "Browser: Open tab",
      description:
        "Open a new browser tab and reserve it automatically. Returns JSON with the tab_id and the reservation " +
        "token that every operation on that tab must carry. An optional url is loaded before returning. " +
        "Set closed_shadow_root_capture to install an init script that exposes closed shadow roots (off by default). " +
        "Set tab_viewport_size (WxH, for example 1280x720) to give this tab its own viewport size before the first load.",
      promptSnippet: "Open a browser tab and get its reservation token",
      promptGuidelines: [
        "Use browser_open_tab to start a browsing task; keep the returned reservation token for every operation on that tab, " +
          "and use browser_close_tab when the task no longer needs the tab.",
        "Use browser_open_tab with closed_shadow_root_capture when closed shadow roots must be reached: the init script exposes each closed root to browser_eval_js as its host element's __piClosedShadowRoot property.",
        "Use browser_open_tab with tab_viewport_size when the new tab must render its first page at a specific per-tab viewport size (WxH, for example 1280x720).",
      ],
      parameters: Type.Object({
        tab_url: Type.Optional(
          Type.String({ description: "Optional URL to load in the new tab before returning" }),
        ),
        closed_shadow_root_capture: Type.Optional(
          Type.Boolean({
            description:
              "Install a page init script that retains closed shadow roots on each host element as the non-enumerable __piClosedShadowRoot property, so browser_snapshot and browser_eval_js can reach them",
          }),
        ),
        tab_viewport_size: Type.Optional(viewportSizeSchema()),
      }),
      async execute(params, signal, context) {
        const client = resolveProjectClient(context.cwd);
        const serverParams: Record<string, unknown> = {};
        addOptional(serverParams, "url", params.tab_url);
        addOptional(serverParams, "capture_closed_shadow_roots", params.closed_shadow_root_capture);
        addOptional(serverParams, "viewport_size", params.tab_viewport_size);
        return textResult(await requestOpenTab(client, serverParams, signal));
      },
    }),
  );

  specs.push(
    browserToolSpec({
      name: "browser_reserve_tab",
      label: "Browser: Reserve tab",
      description:
        "Reserve an existing free tab by tab id and get a reservation token. Fails when the tab is still " +
        "actively reserved by someone else. Reservations expire after 30 minutes without use.",
      promptSnippet: "Reserve an existing free browser tab",
      promptGuidelines: [
        "Use browser_reserve_tab on a tab id from browser_list_tabs when a reservation expired but the tab is still open.",
      ],
      parameters: Type.Object({
        tab_id: Type.String({ description: "Tab identifier reported by browser_list_tabs" }),
      }),
      async execute(params, signal, context) {
        const client = resolveProjectClient(context.cwd);
        return textResult(await requestReservation(client, { tab_id: params.tab_id }, signal));
      },
    }),
  );

  specs.push(
    browserToolSpec({
      name: "browser_unreserve_tab",
      label: "Browser: Release reservation",
      description:
        "Release a reservation without closing the tab, so someone else can reserve the tab again. " +
        "The tab stays open until it is closed or garbage collected after an hour without actions.",
      promptSnippet: "Release a tab reservation while keeping the tab open",
      promptGuidelines: [
        "Use browser_unreserve_tab when another session may need the tab or the task is paused but the tab should stay open.",
      ],
      parameters: Type.Object({ tab_reservation: reservationSchema() }),
      async execute(params, signal, context) {
        const client = resolveProjectClient(context.cwd);
        return textResult(
          await requestActionForTool(
            client,
            "browser_unreserve_tab",
            "unreserve_tab",
            { reservation: params.tab_reservation },
            signal,
            "reservation released; the tab stays open",
            outputRuntime,
          ),
        );
      },
    }),
  );

  specs.push(
    browserToolSpec({
      name: "browser_close_tab",
      label: "Browser: Close tab",
      description: "Close a reserved tab. Requires the reservation token of that tab.",
      promptSnippet: "Close a reserved browser tab",
      promptGuidelines: [
        "Use browser_close_tab when a browsing task is finished with a tab instead of leaving it open until garbage collection.",
      ],
      parameters: Type.Object({ tab_reservation: reservationSchema() }),
      async execute(params, signal, context) {
        const client = resolveProjectClient(context.cwd);
        return textResult(
          await requestActionForTool(
            client,
            "browser_close_tab",
            "close_tab",
            { reservation: params.tab_reservation },
            signal,
            "tab closed",
            outputRuntime,
          ),
        );
      },
    }),
  );

  specs.push(
    browserToolSpec({
      name: "browser_resize_tab",
      label: "Browser: Resize tab",
      description:
        "Resize the viewport of a reserved tab. tab_viewport_size is WxH in CSS pixels with positive integers " +
        "and a lowercase x (for example 1280x720). Applies only to this tab: other tabs keep their own sizes, " +
        "and the browser window and screen dimensions do not change.",
      promptSnippet: "Resize a reserved browser tab's viewport",
      promptGuidelines: [
        "Use browser_resize_tab to change one tab's viewport size in place; tab_viewport_size is WxH (for example 1280x720) and does not affect other tabs.",
      ],
      parameters: Type.Object({
        tab_reservation: reservationSchema(),
        tab_viewport_size: viewportSizeSchema(),
      }),
      async execute(params, signal, context) {
        const client = resolveProjectClient(context.cwd);
        return textResult(
          await requestActionForTool(
            client,
            "browser_resize_tab",
            "resize_tab",
            {
              reservation: params.tab_reservation,
              viewport_size: params.tab_viewport_size,
            },
            signal,
            "tab viewport resized",
            outputRuntime,
          ),
        );
      },
    }),
  );

  specs.push(
    browserToolSpec({
      name: "browser_navigate",
      label: "Browser: Navigate",
      description:
        "Navigate a reserved tab to a URL. navigation_wait_until defaults to domcontentloaded; use load when images and " +
        "stylesheets matter, or networkidle for single-page apps that fetch content after load. " +
        "Returns JSON with the landed url and the title.",
      promptSnippet: "Navigate a browser tab to a URL",
      promptGuidelines: [
        "Use browser_navigate to load a URL in a reserved tab and read the landed url and title before trusting the page.",
      ],
      parameters: Type.Object({
        tab_reservation: reservationSchema(),
        navigation_url: Type.String({ description: "Destination URL" }),
        navigation_wait_until: Type.Optional(
          Type.Union(
            [
              Type.Literal("domcontentloaded"),
              Type.Literal("load"),
              Type.Literal("networkidle"),
              Type.Literal("commit"),
            ],
            { description: "When navigation counts as finished; default domcontentloaded" },
          ),
        ),
      }),
      async execute(params, signal, context) {
        const client = resolveProjectClient(context.cwd);
        const serverParams: Record<string, unknown> = {
          reservation: params.tab_reservation,
          url: params.navigation_url,
        };
        addOptional(serverParams, "wait_until", params.navigation_wait_until);
        return textResult(await requestNavigate(client, serverParams, signal, outputRuntime));
      },
    }),
  );

  specs.push(
    browserToolSpec({
      name: "browser_get_markdown",
      label: "Browser: Read as Markdown",
      description:
        "Return the page or element content converted to Markdown. An optional element_selector and frame_selector_chain narrow the " +
        "scope; without a selector the whole document is converted. Script and style content is stripped. " +
        `Output over 10 KB or 500 lines is saved to a file in ${outDirLabel} and a preview plus path is returned.`,
      promptSnippet: "Read page text as Markdown (preferred way to read a page)",
      promptGuidelines: [
        "Use browser_get_markdown to read the text of a page or element; use browser_get_html only when the markup structure is needed, " +
          "and browser_eval_js to read specific attributes such as classes instead of dumping HTML.",
      ],
      parameters: Type.Object({
        tab_reservation: reservationSchema(),
        element_selector: optionalSelectorSchema(),
        frame_selector_chain: frameSchema(),
      }),
      async execute(params, signal, context) {
        const client = resolveProjectClient(context.cwd);
        const serverParams: Record<string, unknown> = { reservation: params.tab_reservation };
        addOptional(serverParams, "selector", params.element_selector);
        addOptional(serverParams, "frame", params.frame_selector_chain);
        return textResult(
          await requestContentForTool(
            client,
            "browser_get_markdown",
            "get_markdown",
            serverParams,
            signal,
            outputRuntime,
          ),
        );
      },
    }),
  );

  specs.push(
    browserToolSpec({
      name: "browser_get_html",
      label: "Browser: Read as HTML",
      description:
        "Return the outerHTML of an element, or of document.documentElement when no element_selector is given, optionally " +
        "inside a frame. Prefer browser_get_markdown for reading text. Output over 10 KB or 500 lines is saved to a file " +
        `in ${outDirLabel} and a preview plus path is returned.`,
      promptSnippet: "Read element or page HTML when the structure matters",
      promptGuidelines: [
        "Use browser_get_html only when the markup structure is needed; browser_get_markdown is cheaper for reading text " +
          "and browser_eval_js can read individual attributes or classes.",
      ],
      parameters: Type.Object({
        tab_reservation: reservationSchema(),
        element_selector: optionalSelectorSchema(),
        frame_selector_chain: frameSchema(),
      }),
      async execute(params, signal, context) {
        const client = resolveProjectClient(context.cwd);
        const serverParams: Record<string, unknown> = { reservation: params.tab_reservation };
        addOptional(serverParams, "selector", params.element_selector);
        addOptional(serverParams, "frame", params.frame_selector_chain);
        return textResult(
          await requestContentForTool(
            client,
            "browser_get_html",
            "get_html",
            serverParams,
            signal,
            outputRuntime,
          ),
        );
      },
    }),
  );

  specs.push(
    browserToolSpec({
      name: "browser_eval_js",
      label: "Browser: Evaluate JavaScript",
      description:
        "Evaluate a JavaScript expression in the page, or in a frame, and return the result JSON-encoded. " +
        "Use it to read values, attributes or computed state; use the interaction tools to act on the page. " +
        `Output over 10 KB or 500 lines is saved to a file in ${outDirLabel} and a preview plus path is returned.`,
      promptSnippet: "Evaluate a JavaScript expression in a browser tab",
      promptGuidelines: [
        "Use browser_eval_js to read specific values or attributes such as element classes; use browser_click, browser_type, " +
          "browser_select_option and browser_press_key for interactions instead of script-driven clicks or property assignments.",
      ],
      parameters: Type.Object({
        tab_reservation: reservationSchema(),
        script_expression: Type.String({
          description: "JavaScript expression evaluated in the page or frame",
        }),
        frame_selector_chain: frameSchema(),
      }),
      async execute(params, signal, context) {
        const client = resolveProjectClient(context.cwd);
        const serverParams: Record<string, unknown> = {
          reservation: params.tab_reservation,
          expression: params.script_expression,
        };
        addOptional(serverParams, "frame", params.frame_selector_chain);
        return textResult(
          await requestContentForTool(
            client,
            "browser_eval_js",
            "eval_js",
            serverParams,
            signal,
            outputRuntime,
          ),
        );
      },
    }),
  );

  specs.push(
    browserToolSpec({
      name: "browser_screenshot_selector",
      label: "Browser: Screenshot element",
      description:
        "Save a PNG screenshot of the first element matching an element_selector, optionally inside a frame, under " +
        `${screenshotsLabel}<url-slug>/<slugified screenshot_name>-<UTC timestamp>.png and return the absolute path. ` +
        "The image is not returned inline.",
      promptSnippet: "Screenshot a single element and return the image path",
      promptGuidelines: [
        "Use browser_screenshot_selector before browser_screenshot_full; full-page screenshots burn many tokens.",
        "Give browser_screenshot_selector a short descriptive screenshot_name so the saved file name says what the screenshot shows.",
      ],
      parameters: Type.Object({
        tab_reservation: reservationSchema(),
        element_selector: selectorSchema(),
        frame_selector_chain: frameSchema(),
        screenshot_name: screenshotNameSchema(),
      }),
      async execute(params, signal, context) {
        const client = resolveProjectClient(context.cwd);
        const serverParams: Record<string, unknown> = {
          reservation: params.tab_reservation,
          selector: params.element_selector,
          screenshot_name: params.screenshot_name,
        };
        addOptional(serverParams, "frame", params.frame_selector_chain);
        return textResult(
          await requestPathForTool(client, "screenshot_selector", serverParams, signal),
        );
      },
    }),
  );

  specs.push(
    browserToolSpec({
      name: "browser_screenshot_full",
      label: "Browser: Full-page screenshot",
      description:
        `Save a PNG screenshot of the whole page under ${screenshotsLabel}<url-slug>/<slugified screenshot_name>-<UTC timestamp>.png and return the ` +
        "absolute path. The image is not returned inline.",
      promptSnippet: "Full-page screenshot path (only when an element screenshot is not enough)",
      promptGuidelines: [
        "Use browser_screenshot_full only when browser_screenshot_selector cannot show what is needed; " +
          "a full-page screenshot burns many tokens.",
        "Give browser_screenshot_full a short descriptive screenshot_name so the saved file name says what the screenshot shows.",
      ],
      parameters: Type.Object({
        tab_reservation: reservationSchema(),
        screenshot_name: screenshotNameSchema(),
      }),
      async execute(params, signal, context) {
        const client = resolveProjectClient(context.cwd);
        return textResult(
          await requestPathForTool(
            client,
            "screenshot_full",
            {
              reservation: params.tab_reservation,
              screenshot_name: params.screenshot_name,
            },
            signal,
          ),
        );
      },
    }),
  );

  specs.push(
    browserToolSpec({
      name: "browser_watch",
      label: "Browser: Viewport screenshot",
      description:
        `Save a PNG screenshot of the visible viewport (not the full page) under ${screenshotsLabel} ` +
        "<url-slug>/<slugified screenshot_name>-<UTC timestamp>.png and return the absolute path. The image is not returned inline.",
      promptSnippet: "Viewport screenshot path of the current browser tab",
      promptGuidelines: [
        "Use browser_watch when what is visible without scrolling matters; it returns an image path, not inline pixels.",
        "Give browser_watch a short descriptive screenshot_name so the saved file name says what the screenshot shows.",
      ],
      parameters: Type.Object({
        tab_reservation: reservationSchema(),
        screenshot_name: screenshotNameSchema(),
      }),
      async execute(params, signal, context) {
        const client = resolveProjectClient(context.cwd);
        return textResult(
          await requestPathForTool(
            client,
            "watch",
            {
              reservation: params.tab_reservation,
              screenshot_name: params.screenshot_name,
            },
            signal,
          ),
        );
      },
    }),
  );

  specs.push(
    browserToolSpec({
      name: "browser_snapshot",
      label: "Browser: Snapshot page",
      description:
        "Return a compact JSON inventory of the page title, url, visible interactive elements with their selectors " +
        "and viewport coordinates, and any iframes. Elements with a selector can be passed verbatim to selector " +
        "tools; elements without one (for example inside closed shadow roots) carry coordinates for browser_click_at. " +
        "An optional frame narrows the snapshot to that frame.",
      promptSnippet: "List interactive elements with selectors and coordinates",
      promptGuidelines: [
        "Use browser_snapshot to get selectors and coordinates before browser_click, browser_type or browser_click_at; " +
          "re-run browser_snapshot after anything that may have scrolled or changed the page.",
      ],
      parameters: Type.Object({
        tab_reservation: reservationSchema(),
        frame_selector_chain: frameSchema(),
      }),
      async execute(params, signal, context) {
        const client = resolveProjectClient(context.cwd);
        const serverParams: Record<string, unknown> = { reservation: params.tab_reservation };
        addOptional(serverParams, "frame", params.frame_selector_chain);
        return textResult(
          await requestContentForTool(
            client,
            "browser_snapshot",
            "snapshot",
            serverParams,
            signal,
            outputRuntime,
          ),
        );
      },
    }),
  );

  specs.push(
    browserToolSpec({
      name: "browser_click",
      label: "Browser: Click element",
      description:
        "Click the first element matching an element_selector, optionally inside a frame_selector_chain. Scrolls the element into view " +
        "and waits until it is clickable; the pointer moves with the browser's humanized motion.",
      promptSnippet: "Click an element by selector",
      promptGuidelines: [
        "Use browser_click for interaction instead of browser_eval_js script clicks so events stay trusted and humanized; " +
          "use browser_click_at when no selector reaches the target.",
      ],
      parameters: Type.Object({
        tab_reservation: reservationSchema(),
        element_selector: selectorSchema(),
        frame_selector_chain: frameSchema(),
      }),
      async execute(params, signal, context) {
        const client = resolveProjectClient(context.cwd);
        const serverParams: Record<string, unknown> = {
          reservation: params.tab_reservation,
          selector: params.element_selector,
        };
        addOptional(serverParams, "frame", params.frame_selector_chain);
        return textResult(
          await requestActionForTool(
            client,
            "browser_click",
            "click",
            serverParams,
            signal,
            `clicked ${params.element_selector}`,
            outputRuntime,
          ),
        );
      },
    }),
  );

  specs.push(
    browserToolSpec({
      name: "browser_click_at",
      label: "Browser: Click coordinates",
      description:
        "Click a viewport coordinate instead of an element_selector, for targets that selectors cannot reach reliably. " +
        "Coordinates come from browser_snapshot and go stale when the page scrolls. pointer_hold_seconds holds the button " +
        "down before release.",
      promptSnippet: "Click at viewport coordinates",
      promptGuidelines: [
        "Use browser_click_at with coordinates from a fresh browser_snapshot when no selector describes the target; " +
          "take a new browser_snapshot after anything that could have moved the page.",
      ],
      parameters: Type.Object({
        tab_reservation: reservationSchema(),
        x: Type.Number({ description: "Viewport x coordinate in pixels" }),
        y: Type.Number({ description: "Viewport y coordinate in pixels" }),
        pointer_hold_seconds: Type.Optional(
          Type.Number({
            description: "Seconds to hold the button down before releasing; default 0",
          }),
        ),
      }),
      async execute(params, signal, context) {
        const client = resolveProjectClient(context.cwd);
        const serverParams: Record<string, unknown> = {
          reservation: params.tab_reservation,
          x: params.x,
          y: params.y,
        };
        addOptional(serverParams, "hold_seconds", params.pointer_hold_seconds);
        return textResult(
          await requestActionForTool(
            client,
            "browser_click_at",
            "click_at",
            serverParams,
            signal,
            `clicked at (${params.x}, ${params.y})`,
            outputRuntime,
          ),
        );
      },
    }),
  );

  specs.push(
    browserToolSpec({
      name: "browser_drag",
      label: "Browser: Drag pointer",
      description:
        "Press, move through waypoints and release the pointer along one or more strokes. Each stroke is a list of " +
        "at least two [x, y] viewport-coordinate waypoints; multiple strokes lift between each. Use it for sliders, " +
        "signature pads or multi-segment drags.",
      promptSnippet: "Drag the pointer along coordinate strokes",
      promptGuidelines: [
        "Use browser_drag with viewport-coordinate strokes from browser_snapshot or element bounding boxes for sliders, signature pads and multi-segment drags.",
      ],
      parameters: Type.Object({
        tab_reservation: reservationSchema(),
        pointer_strokes: Type.Array(Type.Array(Type.Array(Type.Number())), {
          description: "List of strokes; each stroke is a list of at least two [x, y] waypoints",
        }),
      }),
      async execute(params, signal, context) {
        const client = resolveProjectClient(context.cwd);
        return textResult(
          await requestActionForTool(
            client,
            "browser_drag",
            "drag",
            { reservation: params.tab_reservation, strokes: params.pointer_strokes },
            signal,
            `dragged ${params.pointer_strokes.length} stroke(s)`,
            outputRuntime,
          ),
        );
      },
    }),
  );

  specs.push(
    browserToolSpec({
      name: "browser_type",
      label: "Browser: Type into field",
      description:
        "Type field_text into a field matching an element_selector, replacing its current content, optionally inside a frame. " +
        "Characters are typed through the keyboard at the browser's human pace.",
      promptSnippet: "Type into a form field by selector",
      promptGuidelines: [
        "Use browser_type to fill fields instead of assigning values with browser_eval_js.",
      ],
      parameters: Type.Object({
        tab_reservation: reservationSchema(),
        element_selector: selectorSchema(),
        field_text: Type.String({ description: "Text to type into the field" }),
        frame_selector_chain: frameSchema(),
      }),
      async execute(params, signal, context) {
        const client = resolveProjectClient(context.cwd);
        const serverParams: Record<string, unknown> = {
          reservation: params.tab_reservation,
          selector: params.element_selector,
          text: params.field_text,
        };
        addOptional(serverParams, "frame", params.frame_selector_chain);
        return textResult(
          await requestActionForTool(
            client,
            "browser_type",
            "type",
            serverParams,
            signal,
            `typed into ${params.element_selector}`,
            outputRuntime,
          ),
        );
      },
    }),
  );

  specs.push(
    browserToolSpec({
      name: "browser_select_option",
      label: "Browser: Select option",
      description:
        "Choose an option in a select element by its option_value (value attribute) or by its visible label, optionally inside a frame.",
      promptSnippet: "Choose a dropdown option by value or label",
      promptGuidelines: [
        "Use browser_select_option for dropdowns instead of clicking and pressing arrow keys or assigning the value with browser_eval_js.",
      ],
      parameters: Type.Object({
        tab_reservation: reservationSchema(),
        element_selector: selectorSchema(),
        option_value: Type.String({
          description: "Option value attribute or visible option label to select",
        }),
        frame_selector_chain: frameSchema(),
      }),
      async execute(params, signal, context) {
        const client = resolveProjectClient(context.cwd);
        const serverParams: Record<string, unknown> = {
          reservation: params.tab_reservation,
          selector: params.element_selector,
          option_value: params.option_value,
        };
        addOptional(serverParams, "frame", params.frame_selector_chain);
        return textResult(
          await requestActionForTool(
            client,
            "browser_select_option",
            "select_option",
            serverParams,
            signal,
            `selected ${params.option_value} in ${params.element_selector}`,
            outputRuntime,
          ),
        );
      },
    }),
  );

  specs.push(
    browserToolSpec({
      name: "browser_press_key",
      label: "Browser: Press key",
      description:
        'Press a key on whatever has focus, for example "Enter", "Tab", "Escape", "ArrowDown", "Control+a".',
      promptSnippet: "Press a keyboard key in the focused tab",
      promptGuidelines: [
        "Use browser_press_key for keyboard input such as Enter, Tab, Escape or arrow keys on the focused element.",
      ],
      parameters: Type.Object({
        tab_reservation: reservationSchema(),
        keyboard_key: Type.String({ description: "Key or key combination to press" }),
      }),
      async execute(params, signal, context) {
        const client = resolveProjectClient(context.cwd);
        return textResult(
          await requestActionForTool(
            client,
            "browser_press_key",
            "press_key",
            { reservation: params.tab_reservation, key: params.keyboard_key },
            signal,
            `pressed ${params.keyboard_key}`,
            outputRuntime,
          ),
        );
      },
    }),
  );

  specs.push(
    browserToolSpec({
      name: "browser_upload_files",
      label: "Browser: Upload files",
      description:
        "Attach local files to a file input. The element_selector names the input itself or the button or label that " +
        "opens its file chooser, optionally inside a frame_selector_chain. Every upload_file_paths entry must be an absolute path to an existing " +
        "regular file on this machine.",
      promptSnippet: "Attach local files to a file input",
      promptGuidelines: [
        "Use browser_upload_files for file inputs instead of building DataTransfer objects in browser_eval_js.",
      ],
      parameters: Type.Object({
        tab_reservation: reservationSchema(),
        element_selector: selectorSchema(),
        upload_file_paths: Type.Array(Type.String(), {
          description: "Absolute paths of the files to attach",
        }),
        frame_selector_chain: frameSchema(),
      }),
      async execute(params, signal, context) {
        const client = resolveProjectClient(context.cwd);
        const serverParams: Record<string, unknown> = {
          reservation: params.tab_reservation,
          selector: params.element_selector,
          paths: params.upload_file_paths,
        };
        addOptional(serverParams, "frame", params.frame_selector_chain);
        return textResult(
          await requestActionForTool(
            client,
            "browser_upload_files",
            "upload_files",
            serverParams,
            signal,
            `attached ${params.upload_file_paths.length} file(s) to ${params.element_selector}`,
            outputRuntime,
          ),
        );
      },
    }),
  );

  specs.push(
    browserToolSpec({
      name: "browser_shutdown_server",
      label: "Browser: Shutdown server",
      description:
        "Shut down this project's browser server gracefully: closes every tab and the browser, stops the watchdog " +
        "and hidden Xvfb display, removes the project socket and exits. The next browser tool call starts a fresh " +
        "server and browser; all existing tabs and reservations are gone.",
      promptSnippet: "Shut down the project's browser server",
      promptGuidelines: [
        "Use browser_shutdown_server only when finished with the browser or when a clean browser restart is needed; it closes every tab and invalidates all reservations, and the next browser tool call starts a new server.",
      ],
      parameters: Type.Object({}),
      async execute(_params, signal, context) {
        const client = resolveProjectClient(context.cwd);
        return textResult(
          await requestActionForTool(
            client,
            "browser_shutdown_server",
            "shutdown",
            {},
            signal,
            "browser server shut down; all tabs closed and reservations invalidated",
            outputRuntime,
          ),
        );
      },
    }),
  );
  return specs;
}

export function registerBrowserControlTools(
  host: BrowserToolHost,
  resolveProjectClient: ProjectClientResolver,
  outputRuntime: OutputRuntime,
  configDirName: string,
): void {
  for (const spec of buildBrowserToolSpecs(resolveProjectClient, outputRuntime, configDirName)) {
    host.registerTool(toToolDefinition(spec));
  }
}
