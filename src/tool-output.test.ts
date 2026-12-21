import assert from "node:assert/strict";
import { test } from "node:test";
import { createFakeOutputRuntime } from "./test-support.ts";
import {
  capText,
  formatContentForModel,
  formatUtcTimestamp,
  OUTPUT_MAX_BYTES,
  OUTPUT_MAX_LINES,
  truncateUtf8ToBytes,
} from "./tool-output.ts";

const MOMENT = new Date(Date.UTC(2026, 11, 19, 1, 2, 3, 4));

interface CapCase {
  caseName: string;
  text: string;
  truncated: boolean;
  expectedPreview: string;
  expectedTotalLines: number;
}

interface TruncateCase {
  caseName: string;
  text: string;
  maxBytes: number;
  expected: string;
}

function lineBoundaryText(lineCount: number): string {
  return Array.from({ length: lineCount }, (_entry, index) => `line ${index}`).join("\n");
}

test("capText handles boundary cases", async (testContext) => {
  const cases: CapCase[] = [
    {
      caseName: "within limits",
      text: "small output",
      truncated: false,
      expectedPreview: "small output",
      expectedTotalLines: 1,
    },
    {
      caseName: "exactly 500 lines with trailing newline",
      text: `${lineBoundaryText(OUTPUT_MAX_LINES)}\n`,
      truncated: false,
      expectedPreview: `${lineBoundaryText(OUTPUT_MAX_LINES)}\n`,
      expectedTotalLines: OUTPUT_MAX_LINES,
    },
    {
      caseName: "501 lines with trailing newline",
      text: `${lineBoundaryText(OUTPUT_MAX_LINES + 1)}\n`,
      truncated: true,
      expectedPreview: lineBoundaryText(OUTPUT_MAX_LINES),
      expectedTotalLines: OUTPUT_MAX_LINES + 1,
    },
    {
      caseName: "over 500 lines",
      text: lineBoundaryText(OUTPUT_MAX_LINES + 10),
      truncated: true,
      expectedPreview: lineBoundaryText(OUTPUT_MAX_LINES),
      expectedTotalLines: OUTPUT_MAX_LINES + 10,
    },
    {
      caseName: "over 10 KB with one line",
      text: "x".repeat(OUTPUT_MAX_BYTES + 1),
      truncated: true,
      expectedPreview: "x".repeat(OUTPUT_MAX_BYTES),
      expectedTotalLines: 1,
    },
    {
      caseName: "multibyte boundary is not split",
      text: "é".repeat(OUTPUT_MAX_BYTES),
      truncated: true,
      expectedPreview: "é".repeat(OUTPUT_MAX_BYTES / 2),
      expectedTotalLines: 1,
    },
  ];
  for (const testCase of cases) {
    await testContext.test(testCase.caseName, () => {
      const capped = capText(testCase.text);
      assert.equal(capped.truncated, testCase.truncated);
      assert.equal(capped.preview, testCase.expectedPreview);
      assert.equal(capped.totalLines, testCase.expectedTotalLines);
      assert.equal(capped.totalBytes, Buffer.byteLength(testCase.text, "utf8"));
      assert.equal(capped.preview.includes("\uFFFD"), false);
    });
  }
});

test("truncateUtf8ToBytes handles boundary cases", async (testContext) => {
  const cases: TruncateCase[] = [
    { caseName: "short text is kept", text: "short", maxBytes: 100, expected: "short" },
    { caseName: "multibyte cut on a boundary", text: "€€", maxBytes: 4, expected: "€" },
    { caseName: "zero budget", text: "abc", maxBytes: 0, expected: "" },
  ];
  for (const testCase of cases) {
    await testContext.test(testCase.caseName, () => {
      assert.equal(truncateUtf8ToBytes(testCase.text, testCase.maxBytes), testCase.expected);
    });
  }
});

test("formatUtcTimestamp renders YYYYMMDDHHMMSS.NNNNNN", () => {
  const moment = new Date(Date.UTC(2026, 11, 19, 13, 4, 5, 123));
  assert.equal(formatUtcTimestamp(moment), "20261219130405.123000");
});

test("formatContentForModel returns small content without writing files", async () => {
  const fake = createFakeOutputRuntime(MOMENT, ["one"]);
  const formatted = await formatContentForModel(
    { outDir: "/tmp/out", toolName: "browser_get_markdown", text: "small content" },
    fake.runtime,
  );
  assert.equal(formatted, "small content");
  assert.equal(fake.files.size, 0);
  assert.deepEqual(fake.directories, []);
});

test("formatContentForModel saves oversized content and returns a preview with the path", async () => {
  const fake = createFakeOutputRuntime(MOMENT, ["abcd1234"]);
  const text = Array.from({ length: OUTPUT_MAX_LINES + 5 }, (_entry, index) => `row ${index}`).join(
    "\n",
  );
  const formatted = await formatContentForModel(
    { outDir: "/tmp/out", toolName: "browser_get_html", text },
    fake.runtime,
  );
  const savedPath = "/tmp/out/20261219010203.004000-browser_get_html-abcd1234.txt";
  assert.ok(formatted.startsWith("row 0\n"));
  assert.ok(formatted.includes(`Full output saved to: ${savedPath}`));
  assert.ok(formatted.includes(`showing ${OUTPUT_MAX_LINES} of ${OUTPUT_MAX_LINES + 5} lines`));
  assert.equal(fake.files.get(savedPath), text);
  assert.deepEqual(fake.directories, ["/tmp/out"]);
});

test("formatContentForModel retries a colliding output file name", async () => {
  const fake = createFakeOutputRuntime(MOMENT, ["dup", "dup", "unique"]);
  const existingPath = "/tmp/out/20261219010203.004000-browser_eval_js-dup.txt";
  fake.files.set(existingPath, "first");
  const text = "x".repeat(OUTPUT_MAX_BYTES + 10);
  const formatted = await formatContentForModel(
    { outDir: "/tmp/out", toolName: "browser_eval_js", text },
    fake.runtime,
  );
  const savedPath = "/tmp/out/20261219010203.004000-browser_eval_js-unique.txt";
  assert.ok(formatted.includes(`Full output saved to: ${savedPath}`));
  assert.equal(fake.files.get(existingPath), "first");
  assert.equal(fake.files.get(savedPath), text);
});
