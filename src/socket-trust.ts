import { lstat } from "node:fs/promises";

export async function socketPathIsTrusted(socketPath: string): Promise<boolean> {
  try {
    const stats = await lstat(socketPath);
    if (!stats.isSocket()) {
      return false;
    }
    if ((stats.mode & 0o077) !== 0) {
      return false;
    }
    const getuid = process.getuid;
    if (typeof getuid === "function" && stats.uid !== getuid()) {
      return false;
    }
    return true;
  } catch {
    return false;
  }
}
