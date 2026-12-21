import { join } from "node:path";
import { BrowserControlError } from "./errors.ts";
import type { OutputFileSystem } from "./extension-runtime.ts";

export const OUTPUT_MAX_BYTES = 10 * 1024;
export const OUTPUT_MAX_LINES = 500;
const OUTPUT_FILE_ATTEMPTS = 5;

export interface CappedText {
  preview: string;
  truncated: boolean;
  totalBytes: number;
  totalLines: number;
}

export interface OversizedOutputInput {
  outDir: string;
  toolName: string;
  text: string;
}

export interface OutputRuntime {
  now(): Date;
  newFileSuffix(): string;
  fileSystem: OutputFileSystem;
}

export function capText(text: string): CappedText {
  const totalBytes = Buffer.byteLength(text, "utf8");
  const lines = text.split("\n");
  const contentLines = text.endsWith("\n") ? lines.slice(0, -1) : lines;
  const totalLines = text.length === 0 ? 0 : contentLines.length;
  const truncated = totalLines > OUTPUT_MAX_LINES || totalBytes > OUTPUT_MAX_BYTES;
  if (!truncated) {
    return { preview: text, truncated, totalBytes, totalLines };
  }
  const linesAllowed = contentLines.slice(0, OUTPUT_MAX_LINES).join("\n");
  return {
    preview: truncateUtf8ToBytes(linesAllowed, OUTPUT_MAX_BYTES),
    truncated,
    totalBytes,
    totalLines,
  };
}

export function truncateUtf8ToBytes(text: string, maxBytes: number): string {
  const buffer = Buffer.from(text, "utf8");
  if (buffer.byteLength <= maxBytes) {
    return text;
  }
  let end = maxBytes;
  while (end > 0) {
    const current = buffer[end];
    if (current === undefined || (current & 0xc0) !== 0x80) {
      break;
    }
    end -= 1;
  }
  return buffer.subarray(0, end).toString("utf8");
}

export function formatUtcTimestamp(moment: Date): string {
  const pad = (timestampPart: number, width: number): string =>
    timestampPart.toString().padStart(width, "0");
  const year = pad(moment.getUTCFullYear(), 4);
  const month = pad(moment.getUTCMonth() + 1, 2);
  const day = pad(moment.getUTCDate(), 2);
  const hours = pad(moment.getUTCHours(), 2);
  const minutes = pad(moment.getUTCMinutes(), 2);
  const seconds = pad(moment.getUTCSeconds(), 2);
  const microseconds = pad(moment.getUTCMilliseconds() * 1000, 6);
  return `${year}${month}${day}${hours}${minutes}${seconds}.${microseconds}`;
}

async function saveOversizedOutput(
  input: OversizedOutputInput,
  outputRuntime: OutputRuntime,
): Promise<string> {
  await outputRuntime.fileSystem.ensureDirectory(input.outDir);
  const timestamp = formatUtcTimestamp(outputRuntime.now());
  for (let attempt = 0; attempt < OUTPUT_FILE_ATTEMPTS; attempt += 1) {
    const fileName = `${timestamp}-${input.toolName}-${outputRuntime.newFileSuffix()}.txt`;
    const filePath = join(input.outDir, fileName);
    try {
      await outputRuntime.fileSystem.writeNewTextFile(filePath, input.text);
      return filePath;
    } catch (error) {
      if (outputRuntime.fileSystem.isFileExistsError(error)) {
        continue;
      }
      throw error;
    }
  }
  throw new BrowserControlError("could not allocate a unique file name for the oversized output");
}

export async function formatContentForModel(
  input: OversizedOutputInput,
  outputRuntime: OutputRuntime,
): Promise<string> {
  const capped = capText(input.text);
  if (!capped.truncated) {
    return input.text;
  }
  const savedPath = await saveOversizedOutput(input, outputRuntime);
  const shownLines = capped.preview.length === 0 ? 0 : capped.preview.split("\n").length;
  const shownBytes = Buffer.byteLength(capped.preview, "utf8");
  return (
    `${capped.preview}\n\n[Output truncated: showing ${shownLines} of ${capped.totalLines} lines ` +
    `and ${shownBytes} of ${capped.totalBytes} bytes. Full output saved to: ${savedPath}]`
  );
}
