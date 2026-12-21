import { ProtocolError } from "./errors.ts";

export interface ServerErrorPayload {
  code: string;
  message: string;
}

export type ServerResponse =
  { ok: true; payload: unknown } | { ok: false; error: ServerErrorPayload };

export interface OpenedTabResult {
  tabId: string;
  reservation: string;
}

export interface TabSummary {
  tabId: string;
  url: string;
  title: string;
  reserved: boolean;
}

export interface NavigateResult {
  url: string;
  title: string;
}

export function isRecord(candidate: unknown): candidate is Record<string, unknown> {
  return typeof candidate === "object" && candidate !== null && !Array.isArray(candidate);
}

export function parseServerResponseLine(line: string, expectedRequestId: string): ServerResponse {
  let raw: unknown;
  try {
    raw = JSON.parse(line);
  } catch (error) {
    throw new ProtocolError("the browser server response is not valid JSON", { cause: error });
  }
  if (!isRecord(raw)) {
    throw new ProtocolError("the browser server response must be a JSON object");
  }
  if (raw.ok === true) {
    if (raw.id !== expectedRequestId) {
      throw new ProtocolError("the browser server response carries an unexpected request id");
    }
    return { ok: true, payload: raw.payload };
  }
  if (raw.ok === false) {
    if (raw.id !== expectedRequestId && raw.id !== "") {
      throw new ProtocolError("the browser server response carries an unexpected request id");
    }
    const errorPayload = raw.error;
    if (
      !isRecord(errorPayload) ||
      typeof errorPayload.code !== "string" ||
      typeof errorPayload.message !== "string"
    ) {
      throw new ProtocolError("the browser server error response is malformed");
    }
    return {
      ok: false,
      error: { code: errorPayload.code, message: errorPayload.message },
    };
  }
  throw new ProtocolError("the browser server response must carry ok true or false");
}

export function parseOpenedTabResult(serverResult: unknown): OpenedTabResult {
  if (!isRecord(serverResult)) {
    throw new ProtocolError("open_tab payload must be an object");
  }
  const tabId = serverResult.tab_id;
  const reservation = serverResult.reservation;
  if (typeof tabId !== "string" || typeof reservation !== "string") {
    throw new ProtocolError("open_tab payload must carry tab_id and reservation strings");
  }
  return { tabId, reservation };
}

export function parseReservationResult(serverResult: unknown): string {
  if (!isRecord(serverResult) || typeof serverResult.reservation !== "string") {
    throw new ProtocolError("reserve_tab payload must carry a reservation string");
  }
  return serverResult.reservation;
}

export function parseTabListResult(serverResult: unknown): TabSummary[] {
  if (!Array.isArray(serverResult)) {
    throw new ProtocolError("list_tabs payload must be a list");
  }
  const tabs: TabSummary[] = [];
  for (const tabEntry of serverResult) {
    if (!isRecord(tabEntry)) {
      throw new ProtocolError("list_tabs entry must be an object");
    }
    const tabId = tabEntry.tab_id;
    const url = tabEntry.url;
    const title = tabEntry.title;
    const reserved = tabEntry.reserved;
    if (
      typeof tabId !== "string" ||
      typeof url !== "string" ||
      typeof title !== "string" ||
      typeof reserved !== "boolean"
    ) {
      throw new ProtocolError("list_tabs entry is malformed");
    }
    tabs.push({ tabId, url, title, reserved });
  }
  return tabs;
}

export function parseNavigateResult(serverResult: unknown): NavigateResult {
  if (
    !isRecord(serverResult) ||
    typeof serverResult.url !== "string" ||
    typeof serverResult.title !== "string"
  ) {
    throw new ProtocolError("navigate payload must carry url and title strings");
  }
  return { url: serverResult.url, title: serverResult.title };
}

export function parseContentResult(serverResult: unknown): string {
  if (!isRecord(serverResult) || typeof serverResult.content !== "string") {
    throw new ProtocolError("the browser server payload must carry a content string");
  }
  return serverResult.content;
}

export function parsePathResult(serverResult: unknown): string {
  if (!isRecord(serverResult) || typeof serverResult.path !== "string") {
    throw new ProtocolError("the browser server payload must carry a path string");
  }
  return serverResult.path;
}

export function parseEmptyResult(serverResult: unknown): void {
  if (!isRecord(serverResult)) {
    throw new ProtocolError("the browser server payload must be an object");
  }
}
