import assert from "node:assert/strict";
import { test } from "node:test";
import { ProtocolError } from "./errors.ts";
import {
  parseContentResult,
  parseEmptyResult,
  parseNavigateResult,
  parseOpenedTabResult,
  parsePathResult,
  parseReservationResult,
  parseServerResponseLine,
  parseTabListResult,
} from "./protocol.ts";

interface ValidCase {
  caseName: string;
  run: () => unknown;
  expected: unknown;
}

interface InvalidCase {
  caseName: string;
  run: () => unknown;
}

test("parseServerResponseLine reads a success response", () => {
  const response = parseServerResponseLine(
    JSON.stringify({ id: "r1", ok: true, payload: { content: "hi" } }),
    "r1",
  );
  assert.deepEqual(response, { ok: true, payload: { content: "hi" } });
});

test("parseServerResponseLine reads an error response", () => {
  const response = parseServerResponseLine(
    JSON.stringify({
      id: "r1",
      ok: false,
      error: { code: "unknown_tab", message: "gone" },
    }),
    "r1",
  );
  assert.deepEqual(response, {
    ok: false,
    error: { code: "unknown_tab", message: "gone" },
  });
});

test("parseServerResponseLine rejects malformed payloads and mismatched ids", async (testContext) => {
  const cases: InvalidCase[] = [
    {
      caseName: "invalid json",
      run: () => parseServerResponseLine("not json", "r1"),
    },
    {
      caseName: "mismatched id",
      run: () =>
        parseServerResponseLine(JSON.stringify({ id: "other", ok: true, payload: {} }), "r1"),
    },
    {
      caseName: "non boolean ok",
      run: () => parseServerResponseLine(JSON.stringify({ id: "r1", ok: "yes" }), "r1"),
    },
    {
      caseName: "malformed error payload",
      run: () =>
        parseServerResponseLine(
          JSON.stringify({ id: "r1", ok: false, error: { code: 1, message: "x" } }),
          "r1",
        ),
    },
  ];
  for (const testCase of cases) {
    await testContext.test(testCase.caseName, () => {
      assert.throws(testCase.run, ProtocolError);
    });
  }
});

test("payload validators read valid payloads", async (testContext) => {
  const cases: ValidCase[] = [
    {
      caseName: "opened tab",
      run: () => parseOpenedTabResult({ tab_id: "tab_1", reservation: "res_1" }),
      expected: { tabId: "tab_1", reservation: "res_1" },
    },
    {
      caseName: "reservation",
      run: () => parseReservationResult({ reservation: "res_2" }),
      expected: "res_2",
    },
    {
      caseName: "tab list",
      run: () =>
        parseTabListResult([
          { tab_id: "tab_1", url: "https://example.com/", title: "Example", reserved: true },
        ]),
      expected: [{ tabId: "tab_1", url: "https://example.com/", title: "Example", reserved: true }],
    },
    {
      caseName: "navigate",
      run: () => parseNavigateResult({ url: "https://example.com/", title: "Example" }),
      expected: { url: "https://example.com/", title: "Example" },
    },
    {
      caseName: "content",
      run: () => parseContentResult({ content: "text" }),
      expected: "text",
    },
    {
      caseName: "path",
      run: () => parsePathResult({ path: "/tmp/shot.png" }),
      expected: "/tmp/shot.png",
    },
    {
      caseName: "empty",
      run: () => {
        parseEmptyResult({});
        return "accepted";
      },
      expected: "accepted",
    },
  ];
  for (const testCase of cases) {
    await testContext.test(testCase.caseName, () => {
      assert.deepEqual(testCase.run(), testCase.expected);
    });
  }
});

test("payload validators reject malformed payloads", async (testContext) => {
  const cases: InvalidCase[] = [
    {
      caseName: "opened tab missing reservation",
      run: () => parseOpenedTabResult({ tab_id: "tab_1" }),
    },
    { caseName: "opened tab null", run: () => parseOpenedTabResult(null) },
    { caseName: "reservation wrong type", run: () => parseReservationResult({ reservation: 1 }) },
    { caseName: "tab list not array", run: () => parseTabListResult({}) },
    { caseName: "tab list malformed entry", run: () => parseTabListResult([{ tab_id: "t" }]) },
    { caseName: "navigate missing title", run: () => parseNavigateResult({ url: "u" }) },
    { caseName: "content wrong type", run: () => parseContentResult({ content: 1 }) },
    { caseName: "path wrong type", run: () => parsePathResult({ path: 1 }) },
    { caseName: "empty not object", run: () => parseEmptyResult("nope") },
  ];
  for (const testCase of cases) {
    await testContext.test(testCase.caseName, () => {
      assert.throws(testCase.run, ProtocolError);
    });
  }
});

test("parseServerResponseLine accepts an id-less server parse error", () => {
  const response = parseServerResponseLine(
    JSON.stringify({
      id: "",
      ok: false,
      error: { code: "invalid_request", message: "request line is too long" },
    }),
    "request-id",
  );
  assert.deepEqual(response, {
    ok: false,
    error: { code: "invalid_request", message: "request line is too long" },
  });
  assert.throws(
    () => parseServerResponseLine(JSON.stringify({ id: "", ok: true, payload: {} }), "request-id"),
    ProtocolError,
  );
});
